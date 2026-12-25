import copy
import gzip
import json
import math
import threading
import time

import pandas as pd
import pytest

from quantagent.research.data_quality import AuditedHistory, QUALITY_VERSION
from quantagent.research.dimensions import calculate_dimensions
from quantagent.research.history import HistoryResult
from quantagent.research.instruments import get_instrument
from quantagent.research.study import bin_name, build_study, digest, distribution, future_outcome, historical_view
from quantagent.research.study_store import StudyService, StudyStore


def fixture_history(count=270):
    sessions = pd.bdate_range("2024-01-02", periods=count)
    close = pd.Series([100 + position * 0.1 + math.sin(position / 7) for position in range(count)])
    rows = pd.DataFrame({"trade_date": sessions, "open": close, "high": close + 1, "low": close - 1,
                         "close": close, "is_complete": True, "quality_status": "pass"})
    quality = {"status": "pass", "quality_version": QUALITY_VERSION, "expected_trade_date": str(sessions[-1].date()),
               "last_complete_trade_date": str(sessions[-1].date())}
    provenance = {"batch_id": "a" * 32, "quality_version": QUALITY_VERSION, "data_hash": "fixture-not-real",
                  "source_refs": [{"source": "test-fixture"}]}
    return HistoryResult(get_instrument("^NDX"), AuditedHistory(rows, sessions, quality, "fixture-not-real"), provenance, [], {})


@pytest.fixture(scope="module")
def study():
    result = build_study(fixture_history(335))
    result["study_id"] = digest(result)
    return result


def test_features_use_fixed_production_window_and_keep_raw_metrics():
    history = fixture_history()
    study = build_study(history)
    expected = calculate_dimensions(history, target_date=history.audit.sessions[-1].date())
    assert study["features"][-1]["trend"] == expected["trend"]["score"]
    assert study["features"][-1]["risk"] == expected["risk"]["score"]
    assert len(study["features"][-1]["metrics"]) >= 21
    assert len(study["features"]) == 21
    assert not study["outcomes"][study["features"][-1]["date"]]["5"]["available"]


def test_future_price_perturbation_does_not_change_features_or_input_hash():
    history = fixture_history(255)
    before = build_study(history)
    history.audit.rows.loc[254, ["open", "close", "high", "low"]] = [200, 205, 210, 190]
    after = build_study(history)
    assert before["features"][:5] == after["features"][:5]
    first_date = before["features"][0]["date"]
    assert before["outcomes"][first_date]["5"] != after["outcomes"][first_date]["5"]


@pytest.mark.parametrize("failure", ["gap", "degraded", "incomplete", "nan", "duplicate", "version"])
def test_unapproved_or_noncontiguous_history_is_rejected(failure):
    history = fixture_history(250)
    if failure == "gap":
        history.audit.rows = history.audit.rows.drop(index=100)
    elif failure == "degraded":
        history.audit.quality["status"] = "degraded"
    elif failure == "incomplete":
        history.audit.rows.loc[249, "is_complete"] = False
    elif failure == "nan":
        history.audit.rows.loc[100, "close"] = float("nan")
    elif failure == "duplicate":
        history.audit.rows.loc[249, "trade_date"] = history.audit.rows.loc[248, "trade_date"]
    else:
        history.provenance["quality_version"] = "unknown"
    with pytest.raises(ValueError):
        build_study(history)


def test_outcomes_have_hand_calculated_excursions_and_path_drawdown():
    frame = pd.DataFrame({"trade_date": pd.bdate_range("2025-01-01", periods=3),
                          "close": [100, 120, 90], "high": [999, 130, 100], "low": [1, 110, 80]})
    result = future_outcome(frame, 0, 2)
    assert result["return_pct"] == pytest.approx(-10)
    assert result["mfe_pct"] == pytest.approx(30)
    assert result["mae_pct"] == pytest.approx(20)
    assert result["max_drawdown_pct"] == pytest.approx(25)
    assert future_outcome(frame, 0, 3)["available"] is False


@pytest.mark.parametrize(("value", "bucket"), [(0, "[0,20)"), (20, "[20,40)"), (80, "[80,100]"), (100, "[80,100]")])
def test_bin_boundaries_are_unambiguous(value, bucket):
    assert bin_name(value) == bucket


def test_empty_single_and_zero_return_samples_are_not_fake_probabilities():
    assert distribution([])["mean"] is None
    result = distribution([{"return_pct": 0, "mae_pct": 1, "mfe_pct": 2, "max_drawdown_pct": 1}])
    assert result["positive_pct"] == 0
    assert result["std"] is None


def test_similarity_uses_no_future_outcomes_or_future_scaling(study):
    anchor_date = study["features"][-1]["date"]
    before = historical_view(study, anchor_date)
    changed = copy.deepcopy(study)
    for outcomes in changed["outcomes"].values():
        for outcome in outcomes.values():
            if outcome["available"]:
                outcome["return_pct"] = -999
    after = historical_view(changed, anchor_date)
    assert [(match["date"], match["distance"]) for match in before["matches"]] == [(match["date"], match["distance"]) for match in after["matches"]]
    earlier = study["features"][40]["date"]
    expected = historical_view(study, earlier)
    changed = copy.deepcopy(study)
    for feature in changed["features"][41:]:
        feature["trend"] = 1e6
    actual = historical_view(changed, earlier)
    assert actual["similarity"] == expected["similarity"]
    assert actual["summary"] == expected["summary"]
    assert not actual["matches"]


def test_matches_are_matured_spaced_and_all_nonoverlap_offsets_are_kept(study):
    view = historical_view(study)
    positions = {feature["date"]: feature["session_position"] for feature in study["features"]}
    for match in view["matches"]:
        assert positions[view["anchor"]["date"]] - positions[match["date"]] >= 60
        assert all(outcome["end_date"] <= view["anchor"]["date"] for outcome in match["outcomes"].values())
    for first in view["matches"]:
        for second in view["matches"]:
            if first != second:
                assert abs(positions[first["date"]] - positions[second["date"]]) >= 60
    baseline = study["summary"]["全样本"]
    for horizon in (5, 20, 60):
        assert len(baseline["horizons"][str(horizon)]["nonoverlap_offsets"]) == horizon
        assert baseline["horizons"][str(horizon)]["count"] == len(study["features"]) - horizon


def test_store_roundtrip_integrity_missing_file_and_path_rejection(tmp_path, study):
    original = copy.deepcopy(study)
    original.pop("study_id")
    store = StudyStore(tmp_path)
    saved = store.save(original)
    assert store.load(saved["study_id"]) == saved
    assert store.save(original)["study_id"] == saved["study_id"]
    with pytest.raises(ValueError):
        store.load("../secret")
    with pytest.raises(FileNotFoundError):
        store.load("0" * 64)
    saved["features"][0]["trend"] = 999
    path = tmp_path / f"{saved['study_id']}.json.gz"
    with gzip.open(path, "wt", encoding="utf-8") as stream:
        json.dump(saved, stream)
    with pytest.raises(ValueError, match="integrity"):
        store.latest()


def test_worker_deduplicates_busy_tasks_and_redacts_failures(tmp_path):
    entered, release = threading.Event(), threading.Event()
    class Repository:
        def load(self, batch_id):
            entered.set()
            release.wait(2)
            raise RuntimeError("private credentials")

    service = StudyService(Repository(), StudyStore(tmp_path))
    run = service.start("a" * 32)
    assert entered.wait(2)
    assert service.start("a" * 32)["run_id"] == run["run_id"]
    with pytest.raises(RuntimeError, match="busy"):
        service.start("b" * 32)
    release.set()
    for attempt in range(100):
        status = service.progress(run["run_id"])
        if status["status"] == "failed":
            break
        time.sleep(0.01)
    assert status["status"] == "failed"
    assert "private" not in json.dumps(status)
    assert not list(tmp_path.glob("*.json.gz"))


def test_deadline_prevents_publishing_partial_success():
    with pytest.raises(TimeoutError):
        build_study(fixture_history(), deadline_seconds=-1)
