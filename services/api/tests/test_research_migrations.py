from dataclasses import replace
from datetime import date, datetime, timezone
import os
from pathlib import Path
import re
import uuid

import pandas as pd
import pytest

from quantagent.research.config import HistoryConfig
from quantagent.research.database import MySqlSettings, ResearchRepository
from quantagent.research.history import HistoryService, HistoryUnavailable
from quantagent.research.history_repository import HistoryRepository
from quantagent.research.migrations import apply_migrations, MigrationError, schema_ready
from quantagent.research.providers import SinaHistoryProvider


pytestmark = pytest.mark.integration


@pytest.fixture
def repository():
    name = os.getenv("RESEARCH_TEST_DATABASE", "")
    if not name:
        pytest.skip("未配置独立测试库；未验证真实MySQL迁移")
    settings = MySqlSettings.from_env()
    if not re.fullmatch(r"stock_market_toy_test_[a-z0-9_]+", name) or name == settings.database:
        pytest.fail("仅允许显式独立测试库，禁止对业务库运行迁移测试")
    repository = HistoryRepository(replace(settings, database=name))
    repository.test_config = HistoryConfig(enabled=True, provider_order=("sina",), cache_ttl_seconds=1800 + int(uuid.uuid4().hex[:7], 16))
    apply_migrations(repository)
    return repository


def fixture_result(repository=None, shift=0, clock=None):
    dates = pd.date_range("2025-03-03", "2025-03-07", freq="B")
    frame = pd.DataFrame({"date": dates, "open": range(100 + shift, 105 + shift), "close": range(101 + shift, 106 + shift),
                          "high": range(102 + shift, 107 + shift), "low": range(99 + shift, 104 + shift)})
    reader = HistoryService(getattr(repository, "test_config", HistoryConfig(enabled=True, provider_order=("sina",))),
                            providers={"sina": SinaHistoryProvider(lambda **kwargs: frame)},
                            clock=clock or (lambda: datetime(2025, 3, 8, 12, tzinfo=timezone.utc)), repository=repository)
    return reader.get_history("^NDX", date(2025, 3, 3), date(2025, 3, 7))


def test_real_mysql_migration_is_idempotent_and_legacy_tables_survive(repository):
    repository.ensure_schema()
    assert schema_ready(repository)
    assert apply_migrations(repository)[0]["status"] == "already_applied"
    with repository._connect() as connection, connection.cursor() as cursor:
        cursor.execute("SELECT COUNT(*) AS n FROM watchlist_groups")
        before = cursor.fetchone()["n"]
    apply_migrations(repository)
    with repository._connect() as connection, connection.cursor() as cursor:
        cursor.execute("SELECT COUNT(*) AS n FROM watchlist_groups")
        assert cursor.fetchone()["n"] == before


def test_mysql_archive_preserves_revisions_and_raw_source(repository):
    first = fixture_result(repository, 0)
    second = fixture_result(repository, 10)
    assert first.provenance["batch_id"] != second.provenance["batch_id"]
    restored_first = repository.load(first.provenance["batch_id"])
    restored_second = repository.load(second.provenance["batch_id"])
    assert restored_first.audit.rows.iloc[0]["close"] == 101
    assert restored_second.audit.rows.iloc[0]["close"] == 111
    assert restored_first.audit.quality == first.audit.quality
    assert restored_first.provider_snapshots[0]["raw_csv"].startswith("date,")
    assert restored_first.provenance["first_seen_at"] == first.provenance["first_seen_at"]
    assert restored_first.provenance["data_hash"] != restored_second.provenance["data_hash"]


def test_mysql_transaction_rolls_back_batch_if_bars_fail(repository):
    result = fixture_result()
    result.audit.rows = pd.concat([result.audit.rows, result.audit.rows.iloc[[0]]], ignore_index=True)
    with repository._connect() as connection, connection.cursor() as cursor:
        cursor.execute("SELECT COUNT(*) AS n FROM research_data_batches")
        before = cursor.fetchone()["n"]
    with pytest.raises(Exception):
        repository.save(result)
    with repository._connect() as connection, connection.cursor() as cursor:
        cursor.execute("SELECT COUNT(*) AS n FROM research_data_batches")
        assert cursor.fetchone()["n"] == before


def test_checksum_conflict_fails_before_any_new_ddl(repository, tmp_path):
    original = Path(__file__).parents[1] / "quantagent/sql/research_migrations/001_history_quality.sql"
    changed = tmp_path / original.name
    changed.write_text(original.read_text() + "\n", encoding="utf-8")
    with pytest.raises(MigrationError, match="checksum_conflict"):
        apply_migrations(repository, tmp_path)


def test_partial_ddl_failure_records_completed_steps(repository, tmp_path):
    path = tmp_path / "900_test_partial_failure.sql"
    path.write_text("CREATE TABLE IF NOT EXISTS research_test_ddl_probe(id INT PRIMARY KEY); INVALID SQL;", encoding="utf-8")
    with pytest.raises(MigrationError, match="completed_steps=1"):
        apply_migrations(repository, tmp_path)
    with repository._connect() as connection, connection.cursor() as cursor:
        cursor.execute("SELECT status,completed_steps FROM research_schema_migrations WHERE version=%s", (path.name,))
        assert cursor.fetchone() == {"status": "failed", "completed_steps": 1}
        cursor.execute("SELECT COUNT(*) AS n FROM research_test_ddl_probe")
        assert cursor.fetchone()["n"] == 0


def test_persistence_error_is_not_returned_as_success():
    class UnavailableRepository:
        def latest_batch(self, *args):
            return None

        def save(self, result):
            raise RuntimeError("fixture storage failed")

    with pytest.raises(HistoryUnavailable, match="persistence_failed"):
        fixture_result(UnavailableRepository())


def test_new_service_instance_reuses_fresh_archive_without_provider_fetch(repository):
    first = fixture_result(repository, clock=lambda: datetime.now(timezone.utc))

    def unexpected_fetch(**kwargs):
        pytest.fail("新服务应从同区间有效MySQL归档读取，不应重新请求来源")

    reader = HistoryService(repository.test_config,
                            providers={"sina": SinaHistoryProvider(unexpected_fetch)}, repository=repository)
    restored = reader.get_history("^NDX", date(2025, 3, 3), date(2025, 3, 7))
    assert restored.cached is True
    assert restored.provenance["cache_origin"] == "mysql"
    assert restored.provenance["batch_id"] == first.provenance["batch_id"]


def test_archive_rejects_modified_payload(repository):
    result = fixture_result(repository)
    batch_id = result.provenance["batch_id"]
    with repository._connect() as connection, connection.cursor() as cursor:
        cursor.execute("UPDATE research_data_batches SET payload=JSON_SET(payload,'$.tamper_marker',5) WHERE batch_id=%s", (batch_id,))
        connection.commit()
    with pytest.raises(ValueError, match="integrity_error"):
        repository.load(batch_id)


def test_all_sources_failed_are_archived_without_fake_daily_bars(repository):
    def fail(**kwargs):
        raise TimeoutError("fixture network failure")

    reader = HistoryService(repository.test_config,
                            providers={"sina": SinaHistoryProvider(fail)}, repository=repository,
                            clock=lambda: datetime(2025, 3, 8, 12, tzinfo=timezone.utc))
    with pytest.raises(HistoryUnavailable) as unavailable:
        reader.get_history("^NDX", date(2025, 3, 3), date(2025, 3, 7))
    batch_id = unavailable.value.failure_batch_id
    assert batch_id
    assert repository.load_payload(batch_id)["failure"] is True
    with repository._connect() as connection, connection.cursor() as cursor:
        cursor.execute("SELECT COUNT(*) AS n FROM research_daily_bars WHERE batch_id=%s", (batch_id,))
        assert cursor.fetchone()["n"] == 0


def test_archived_instrument_metadata_does_not_follow_future_registry_changes(repository):
    result = fixture_result(repository)
    from dataclasses import replace
    from quantagent.research import instruments

    old_registry = instruments.INSTRUMENTS
    try:
        instruments.INSTRUMENTS = tuple(replace(item, name="fixture changed future name") for item in old_registry)
        restored = repository.load(result.provenance["batch_id"])
        assert restored.instrument.name == "纳斯达克100"
    finally:
        instruments.INSTRUMENTS = old_registry


def test_mysql_batch_read_through_real_http_preserves_archive_identity(repository, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from quantagent.research import history_routes

    result = fixture_result(repository)
    monkeypatch.setenv("RESEARCH_V2_ENABLED", "true")
    monkeypatch.setenv("RESEARCH_HISTORY_PERSISTENCE_ENABLED", "true")
    monkeypatch.setattr(history_routes, "HistoryRepository", lambda: repository)
    app = FastAPI()
    app.include_router(history_routes.router)
    with TestClient(app) as client:
        response = client.get("/api/research/market/history/batches/" + result.provenance["batch_id"])
        assert response.status_code == 200
        assert response.json()["archive_view"] is True
        assert response.json()["provenance"]["batch_id"] == result.provenance["batch_id"]
        assert len(response.json()["bars"]) == 5
