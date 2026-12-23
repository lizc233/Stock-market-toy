from datetime import date, datetime, timedelta, timezone

import pandas as pd
import pytest

from quantagent.research.analysis import AnalysisBusy, AnalysisExpired, AnalysisRuntimeConfig, AnalysisService
from quantagent.research.config import HistoryConfig
from quantagent.research.history import HistoryService
from quantagent.research.instruments import get_instrument
from quantagent.research.providers import ProviderHistory
from quantagent.research.trading_calendar import NasdaqTradingCalendar


NOW = datetime(2026, 3, 5, 12, tzinfo=timezone.utc)


class InlineExecutor:
    def submit(self, function, *args):
        function(*args)


class QueuedExecutor:
    def __init__(self):
        self.tasks = []

    def submit(self, function, *args):
        self.tasks.append((function, args))

    def next(self):
        function, args = self.tasks.pop(0)
        function(*args)


def make_service(*, executor=None, repository=None, fail=False, monotonic=None):
    clock = [NOW]
    calls = []
    calendar = NasdaqTradingCalendar()
    dates = calendar.schedule(get_instrument("^NDX"), date(2024, 1, 2), date(2026, 3, 10)).index
    close = pd.Series([100.0 + position * 0.1 for position in range(len(dates))])
    rows = pd.DataFrame({"date": dates, "open": close, "high": close + 1, "low": close - 1, "close": close})

    class Provider:
        def capabilities(self, instrument):
            return {"supported": True}

        def fetch_daily(self, instrument, start, end, price_basis):
            calls.append((start, end))
            if fail:
                raise RuntimeError("private_transport_or_database_secret")
            return ProviderHistory("sina", ".NDX", start, end, clock[0], rows.copy())

    reader = HistoryService(HistoryConfig(enabled=True, provider_order=("sina",)), providers={"sina": Provider()},
                            calendar=calendar, clock=lambda: clock[0])
    service = AnalysisService(reader, executor=executor or InlineExecutor(), repository=repository, clock=lambda: clock[0],
                              **({"monotonic": monotonic} if monotonic else {}))
    return service, calls, clock


def test_default_run_has_no_breadth_download_or_fake_archive_and_reuses_cache():
    service, calls, _ = make_service()
    first, status = service.start()
    assert status == 202 and first["status"] == "succeeded"
    assert first["snapshot"]["breadth"]["status"] == "not_requested"
    assert first["snapshot"]["analysis_id"] is None
    assert first["snapshot"]["persistence_status"] == "memory_only"
    assert "finished_monotonic" not in first
    second, status = service.start()
    assert status == 200 and second["snapshot"]["cached"] is True
    assert len(calls) == 1
    second["snapshot"]["trend"]["score"] = -999
    assert service.latest()["trend"]["score"] != -999


def test_same_run_deduplicates_other_request_is_busy_and_breadth_stays_partial():
    executor = QueuedExecutor()
    service, calls, _ = make_service(executor=executor)
    run, _ = service.start(True)
    repeated, _ = service.start(True)
    assert repeated["run_id"] == run["run_id"]
    with pytest.raises(AnalysisBusy):
        service.start(False)
    assert not calls
    executor.next()
    finished = service.progress(run["run_id"])
    assert finished["status"] == "partial"
    assert finished["snapshot"]["breadth"]["status"] == "blocked"
    assert len(calls) == 1


def test_source_failure_is_sanitized_and_cooldown_does_not_repeat_fetch():
    service, calls, _ = make_service(fail=True)
    run, _ = service.start()
    assert run["status"] == "failed"
    assert "private_transport" not in str(run)
    second, _ = service.start()
    assert second["run_id"] == run["run_id"]
    assert len(calls) == 1
    with pytest.raises(LookupError):
        service.latest()


def test_storage_failure_cannot_return_a_successful_memory_fallback():
    class BrokenRepository:
        def latest_analysis(self, key):
            return None

        def save_analysis(self, *args):
            raise RuntimeError("private_database_password")

    service, _, _ = make_service(repository=BrokenRepository())
    run, _ = service.start()
    assert run["status"] == "failed"
    assert run["stage"] == "archive"
    assert "snapshot" not in run
    assert "private_database" not in str(run)


def test_new_completed_session_invalidates_the_previous_analysis_cache():
    service, calls, clock = make_service()
    first, _ = service.start()
    clock[0] += timedelta(days=1)
    second, status = service.start()
    assert status == 202
    assert second["snapshot"]["metadata"]["as_of_trade_date"] != first["snapshot"]["metadata"]["as_of_trade_date"]
    assert len(calls) == 2


def test_old_process_run_is_gone_but_unknown_current_run_is_not_found():
    service, _, _ = make_service()
    old, _ = service.start()
    restarted, _, _ = make_service()
    with pytest.raises(AnalysisExpired):
        restarted.progress(old["run_id"])
    with pytest.raises(LookupError):
        restarted.progress(restarted.session_id + "-" + "0" * 32)


def test_deadline_discards_result_instead_of_publishing_late_analysis():
    ticks = iter([0.0, 301.0, 301.0, 301.0])
    service, _, _ = make_service(monotonic=lambda: next(ticks))
    run, _ = service.start()
    assert run["status"] == "failed"
    assert run["error"]["code"] == "analysis_deadline"
    assert "snapshot" not in run


def test_invalid_analysis_flag_is_rejected_without_enabling(monkeypatch):
    monkeypatch.setenv("RESEARCH_ANALYSIS_ENABLED", "maybe")
    with pytest.raises(ValueError):
        AnalysisRuntimeConfig.from_env()
