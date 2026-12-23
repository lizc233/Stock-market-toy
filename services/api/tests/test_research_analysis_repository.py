from dataclasses import replace
from datetime import date, datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import uuid

import pandas as pd
import pytest

from quantagent.research.analysis_repository import AnalysisRepository
from quantagent.research.config import HistoryConfig
from quantagent.research.database import MySqlSettings
from quantagent.research.dimensions import calculate_dimensions
from quantagent.research.history import HistoryService
from quantagent.research.instruments import get_instrument
from quantagent.research.migrations import apply_migrations, MigrationError, schema_ready, MIGRATION_DIRECTORY
from quantagent.research.providers import SinaHistoryProvider
from quantagent.research.trading_calendar import NasdaqTradingCalendar


pytestmark = pytest.mark.integration


@pytest.fixture
def repository():
    name = os.getenv("RESEARCH_TEST_DATABASE", "")
    if not name:
        pytest.skip("Independent MySQL test database required")
    settings = MySqlSettings.from_env()
    if not re.fullmatch(r"stock_market_toy_test_[a-z0-9_]+", name) or name == settings.database:
        pytest.fail("Only explicit independent test databases are permitted")
    repository = AnalysisRepository(replace(settings, database=name))
    apply_migrations(repository)
    return repository


def fixture_analysis(repository, shift=0):
    start, end = date(2025, 1, 2), date(2026, 3, 4)
    dates = NasdaqTradingCalendar().schedule(get_instrument("^NDX"), start, end).index
    close = pd.Series([100 + shift + position * 0.1 for position in range(len(dates))])
    rows = pd.DataFrame({"date": dates, "open": close, "high": close + 1, "low": close - 1, "close": close})
    reader = HistoryService(HistoryConfig(enabled=True, persistence_enabled=True, provider_order=("sina",), cache_ttl_seconds=1800 + int(uuid.uuid4().hex[:7], 16)),
                            providers={"sina": SinaHistoryProvider(lambda **kwargs: rows)}, repository=repository,
                            clock=lambda: datetime(2026, 3, 5, tzinfo=timezone.utc))
    history = reader.get_history("^NDX", start, end)
    payload = calculate_dimensions(history, target_date=end)
    root = Path(__file__).parents[1] / "quantagent/research"
    payload["algorithm_sources"] = {name: (root / name).read_bytes().decode() for name in payload["metadata"]["algorithm_manifest"]["source_sha256"]}
    return payload


def test_002_is_idempotent_and_history_readiness_ignores_future_modules(repository, tmp_path, monkeypatch):
    assert repository.ready()
    assert all(item["status"] == "already_applied" for item in apply_migrations(repository))
    for path in MIGRATION_DIRECTORY.glob("*.sql"):
        (tmp_path / path.name).write_bytes(path.read_bytes())
    (tmp_path / "003_future.sql").write_text("SELECT 1;", encoding="utf-8")
    from quantagent.research import migrations

    monkeypatch.setattr(migrations, "MIGRATION_DIRECTORY", tmp_path)
    assert schema_ready(repository)
    assert schema_ready(repository, through_version="002_market_analysis.sql")
    assert schema_ready(repository, through_version="003_future.sql") is False


def test_immutable_analysis_references_real_batch_and_algorithm_sources(repository):
    payload = fixture_analysis(repository)
    first = repository.save_analysis(payload, uuid.uuid4().hex, "a" * 64)
    second = repository.save_analysis(payload, uuid.uuid4().hex, "a" * 64)
    assert first["analysis_id"] != second["analysis_id"]
    assert first["metadata"]["input_batch_id"] == second["metadata"]["input_batch_id"]
    restored = repository.load_analysis(first["analysis_id"])
    assert restored == first
    assert restored["persistence_status"] == "stored_mysql"
    assert restored["breadth"]["score"] is None
    original = repository.load(restored["metadata"]["input_batch_id"])
    assert original.audit.rows.loc[282, "low"] == 127.19999999999999


def test_corrupt_analysis_or_algorithm_cannot_be_silently_loaded(repository):
    payload = fixture_analysis(repository)
    payload["algorithm_sources"]["dimensions.py"] += "\nchanged"
    with pytest.raises(ValueError, match="algorithm_source"):
        repository.save_analysis(payload, "b" * 64, "a" * 64)
    saved = repository.save_analysis(fixture_analysis(repository), "b" * 64, "a" * 64)
    with repository._connect() as connection, connection.cursor() as cursor:
        cursor.execute("UPDATE research_analysis_snapshots SET payload=JSON_SET(payload,'$.tamper_marker',99) WHERE analysis_id=%s", (saved["analysis_id"],))
        connection.commit()
    with pytest.raises(ValueError, match="payload_integrity"):
        repository.load_analysis(saved["analysis_id"])


def test_optional_component_failure_rolls_back_all_analysis_writes(repository):
    payload = fixture_analysis(repository)
    with repository._connect() as connection, connection.cursor() as cursor:
        cursor.execute("SELECT COUNT(*) AS n FROM research_membership_snapshots")
        before = cursor.fetchone()["n"]
    with pytest.raises(ValueError, match="constituent_date"):
        repository.save_analysis(payload, "c" * 64, "a" * 64,
                                 membership={"as_of_trade_date": "2026-03-04", "basis": "fixture"},
                                 constituents={"as_of_trade_date": "2020-01-01"})
    with repository._connect() as connection, connection.cursor() as cursor:
        cursor.execute("SELECT COUNT(*) AS n FROM research_membership_snapshots")
        assert cursor.fetchone()["n"] == before


def test_transient_migration_failure_resumes_same_checksum(repository, tmp_path, monkeypatch):
    import pymysql

    suffix = uuid.uuid4().hex[:8]
    name = f"901_resume_{suffix}.sql"
    first_table, second_table = f"research_test_first_{suffix}", f"research_test_second_{suffix}"
    (tmp_path / name).write_text(f"CREATE TABLE {first_table}(id INT PRIMARY KEY); CREATE TABLE {second_table}(id INT PRIMARY KEY);", encoding="utf-8")
    execute = pymysql.cursors.Cursor.execute
    triggered = []

    def flaky(cursor, sql, *args, **kwargs):
        if sql.strip().startswith(f"CREATE TABLE {second_table}") and not triggered:
            triggered.append(True)
            raise pymysql.OperationalError(2013, "fixture transient DDL failure")
        return execute(cursor, sql, *args, **kwargs)

    monkeypatch.setattr(pymysql.cursors.Cursor, "execute", flaky)
    with pytest.raises(MigrationError, match="completed_steps=1"):
        apply_migrations(repository, tmp_path)
    assert apply_migrations(repository, tmp_path)[0]["status"] == "applied"
    with repository._connect() as connection, connection.cursor() as cursor:
        cursor.execute("SELECT status,completed_steps FROM research_schema_migrations WHERE version=%s", (name,))
        assert cursor.fetchone() == {"status": "applied", "completed_steps": 2}


def test_logical_backup_restores_test_schema_batches_and_analysis(repository):
    saved = repository.save_analysis(fixture_analysis(repository, 20), uuid.uuid4().hex, "a" * 64)
    tables = ("research_schema_migrations", "research_instruments", "research_data_batches", "research_daily_bars",
              "research_membership_snapshots", "research_constituent_batches", "research_analysis_snapshots")
    backup = {}
    with repository._connect() as connection, connection.cursor() as cursor:
        for table in tables:
            cursor.execute(f"SHOW CREATE TABLE {table}")
            ddl = cursor.fetchone()["Create Table"]
            cursor.execute(f"SELECT * FROM {table}")
            backup[table] = {"ddl": ddl, "rows": cursor.fetchall()}
    def encode(value):
        if isinstance(value, (date, datetime)):
            return {"datetime_value": value.isoformat(), "is_date": not isinstance(value, datetime)}
        raise TypeError(type(value).__name__)
    restore_name = "stock_market_toy_test_b3_restore_" + uuid.uuid4().hex[:10]
    artifact = Path(__file__).parents[3] / "output/b3" / f"{restore_name}.backup.json"
    artifact.parent.mkdir(parents=True, exist_ok=True)
    artifact.write_text(json.dumps(backup, default=encode), encoding="utf-8")
    def decode(value):
        if "datetime_value" in value:
            return date.fromisoformat(value["datetime_value"]) if value["is_date"] else datetime.fromisoformat(value["datetime_value"])
        return value
    restored_backup = json.loads(artifact.read_text(encoding="utf-8"), object_hook=decode)
    with repository._connect() as connection, connection.cursor() as cursor:
        cursor.execute(f"CREATE DATABASE {restore_name} CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci")
        connection.commit()
    restored = AnalysisRepository(replace(repository.settings, database=restore_name))
    with restored._connect() as connection, connection.cursor() as cursor:
        for table, record in restored_backup.items():
            cursor.execute(record["ddl"])
            for row in record["rows"]:
                columns = list(row)
                cursor.execute(f"INSERT INTO {table} ({','.join(columns)}) VALUES ({','.join(['%s'] * len(columns))})", tuple(row[column] for column in columns))
        connection.commit()
    assert restored.ready()
    assert restored.load_analysis(saved["analysis_id"]) == saved
    assert restored.load(saved["metadata"]["input_batch_id"]).provenance["data_hash"] == saved["input_provenance"]["data_hash"]
    from quantagent.research.analysis_config import AnalysisConfig
    original = restored.load(saved["metadata"]["input_batch_id"])
    params = saved["metadata"]["params"]
    config_values = {name: params[name] for name in AnalysisConfig.__dataclass_fields__}
    for name in ("trend_weights", "risk_weights", "slope_scales_pct", "return_scales_pct"):
        config_values[name] = tuple(config_values[name])
    recomputed = calculate_dimensions(original, target_date=date.fromisoformat(saved["metadata"]["as_of_trade_date"]), config=AnalysisConfig(**config_values))
    assert recomputed["trend"]["score"] == saved["trend"]["score"]
    assert recomputed["risk"]["score"] == saved["risk"]["score"]
    for table in tables:
        with restored._connect() as connection, connection.cursor() as cursor:
            cursor.execute(f"SELECT COUNT(*) AS n FROM {table}")
            assert cursor.fetchone()["n"] == len(backup[table]["rows"])
