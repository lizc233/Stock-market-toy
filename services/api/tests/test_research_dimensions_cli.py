from datetime import date, datetime, timezone
import hashlib
import importlib.util
import json
from pathlib import Path

import pandas as pd
import pytest

from quantagent.research.config import HistoryConfig
from quantagent.research.history import HistoryService
from quantagent.research.instruments import get_instrument
from quantagent.research.providers import SinaHistoryProvider
from quantagent.research.trading_calendar import NasdaqTradingCalendar


@pytest.fixture
def snapshot(tmp_path):
    start, end = date(2025, 1, 2), date(2026, 3, 4)
    dates = NasdaqTradingCalendar().schedule(get_instrument("^NDX"), start, end).index
    close = pd.Series([100.0 + position * 0.1 for position in range(len(dates))])
    rows = pd.DataFrame({"date": dates, "open": close, "high": close + 1, "low": close - 1, "close": close})
    reader = HistoryService(HistoryConfig(enabled=True, provider_order=("sina",)),
                            providers={"sina": SinaHistoryProvider(lambda **kwargs: rows)},
                            clock=lambda: datetime(2026, 3, 5, tzinfo=timezone.utc))
    payload = reader.get_history("^NDX", start, end).as_dict()
    payload["provenance"]["fixture_note"] = "offline fixture, not real source evidence"
    path = tmp_path / "fixture_snapshot.json"
    path.write_text(json.dumps(payload, allow_nan=False), encoding="utf-8")
    spec = importlib.util.spec_from_file_location("dimensions_cli", Path(__file__).parents[1] / "scripts/analyze_index_dimensions.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return path, payload, module


def test_offline_reader_reuses_audited_contract_without_fake_batch_id(snapshot):
    path, payload, module = snapshot
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    result = module.analyze_snapshot(path, digest)
    assert result["status"] == "available"
    assert result["metadata"]["input_batch_id"] is None
    assert result["external_input_evidence"]["sha256"] == digest
    assert result["input_provenance"]["data_hash"] == payload["provenance"]["data_hash"]


def test_reader_refuses_changed_input_bytes(snapshot):
    path, _, module = snapshot
    with pytest.raises(ValueError, match="sha256_mismatch"):
        module.analyze_snapshot(path, "0" * 64)


def test_reader_does_not_silently_recompute_archive_with_changed_calendar(snapshot):
    path, payload, module = snapshot
    payload["provenance"]["calendar"]["package_version"] = "different-version"
    path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ValueError, match="calendar_snapshot_version_mismatch"):
        module.analyze_snapshot(path, hashlib.sha256(path.read_bytes()).hexdigest())
