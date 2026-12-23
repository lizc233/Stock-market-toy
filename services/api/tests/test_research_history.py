from datetime import date, datetime, timezone

import pandas as pd
import pytest

from quantagent.research.config import HistoryConfig
from quantagent.research.history import HistoryService, HistoryUnavailable
from quantagent.research.providers import SinaHistoryProvider, YahooHistoryProvider


START = date(2025, 3, 3)
END = date(2025, 3, 7)
NOW = datetime(2025, 3, 8, 12, tzinfo=timezone.utc)


def rows(dates=None):
    dates = dates or ["2025-03-03", "2025-03-04", "2025-03-05", "2025-03-06", "2025-03-07"]
    return pd.DataFrame([{"date": value, "open": 100.0 + index, "high": 102.0 + index, "low": 99.0 + index, "close": 101.0 + index} for index, value in enumerate(dates)])


def service(fetcher, **kwargs):
    return HistoryService(config=HistoryConfig(enabled=True, provider_order=("sina",)),
                          providers={"sina": SinaHistoryProvider(fetcher)}, clock=lambda: NOW, **kwargs)


def test_read_preserves_actual_source_quality_and_no_database_persistence_claim():
    result = service(lambda **kwargs: rows()).get_complete_history("^NDX", START, END)
    payload = result.as_dict()
    assert payload["quality"]["coverage"] == 100
    assert payload["provenance"]["persistence_status"] == "memory_only"
    assert payload["provenance"]["source_refs"][0]["provider_symbol"] == ".NDX"
    assert payload["bars"][0]["trade_date"] == "2025-03-03"
    assert payload["bars"][0]["volume"] is None
    assert payload["provenance"]["published_at"] is None


def test_success_cache_is_shared_but_returned_data_cannot_mutate_cache():
    calls = []

    def fetcher(**kwargs):
        calls.append(kwargs)
        return rows()

    reader = service(fetcher)
    first = reader.get_history("^NDX", START, END)
    first.audit.rows.loc[0, "close"] = 999
    second = reader.get_history("^NDX", START, END)
    assert second.cached is True
    assert second.audit.rows.iloc[0]["close"] == 101
    assert len(calls) == 1


def test_ndx_and_ixic_cache_and_provenance_are_independent():
    calls = []

    def fetcher(**kwargs):
        calls.append(kwargs["symbol"])
        return rows()

    reader = service(fetcher)
    ndx = reader.get_history("^NDX", START, END)
    ixic = reader.get_history("^IXIC", START, END)
    assert calls == [".NDX", ".IXIC"]
    assert ndx.provenance["dataset_id"] != ixic.provenance["dataset_id"]


def test_gap_cannot_enter_strict_research_and_is_not_cached_as_success():
    reader = service(lambda **kwargs: rows(["2025-03-03", "2025-03-07"]))
    audit = reader.get_history("^NDX", START, END)
    assert audit.audit.quality["status"] == "degraded"
    assert pd.isna(audit.audit.aligned_frame().iloc[2]["close"])
    with pytest.raises(HistoryUnavailable, match="门禁"):
        reader.get_complete_history("^NDX", START, END)


def test_degraded_cache_does_not_repeat_failed_quality_requests_or_call_them_reliable():
    calls = []

    def fetcher(**kwargs):
        calls.append(kwargs)
        return rows(["2025-03-03"])

    reader = service(fetcher)
    reader.get_history("^NDX", START, END)
    result = reader.get_history("^NDX", START, END)
    assert result.cached is True
    assert result.audit.quality["status"] == "degraded"
    assert len(calls) == 1


def test_failed_source_is_cooled_down_and_all_failures_are_visible():
    calls = []

    def fail(**kwargs):
        calls.append(kwargs)
        raise TimeoutError("fixture timeout")

    reader = service(fail)
    with pytest.raises(HistoryUnavailable) as first:
        reader.get_history("^NDX", START, END)
    with pytest.raises(HistoryUnavailable) as second:
        reader.get_history("^NDX", START, END)
    assert first.value.attempts[0]["status"] == "failed"
    assert second.value.attempts[0]["status"] == "cooldown"
    assert len(calls) == 1


def test_whole_source_fallback_does_not_mix_rows():
    yahoo_frame = rows().set_index("date")
    yahoo_frame.index = pd.to_datetime(yahoo_frame.index)
    yahoo_frame.columns = [column.title() for column in yahoo_frame.columns]
    reader = HistoryService(
        config=HistoryConfig(enabled=True), clock=lambda: NOW,
        providers={"sina": SinaHistoryProvider(lambda **kwargs: rows(["2025-03-03"])),
                   "yahoo": YahooHistoryProvider(fetcher=lambda **kwargs: yahoo_frame)},
    )
    result = reader.get_history("^NDX", START, END)
    assert set(result.audit.rows["source"]) == {"yahoo"}
    assert result.audit.quality["coverage"] == 100
    assert result.attempts[0]["status"] == "degraded"
    assert result.attempts[1]["status"] == "pass"


def test_disabled_path_does_not_fetch_or_require_calendar():
    with pytest.raises(HistoryUnavailable, match="feature_disabled"):
        HistoryService(config=HistoryConfig()).get_history("^NDX", START, END)


def test_as_of_cutoff_excludes_future_rows_even_if_provider_returns_full_history():
    result = service(lambda **kwargs: rows()).get_complete_history("^NDX", START, END, as_of_session=date(2025, 3, 5))
    assert result.audit.rows["trade_date"].max() == pd.Timestamp("2025-03-05")
    assert len(result.audit.rows) == 3


def test_requested_cross_check_does_not_claim_verified_if_second_source_fails():
    reader = HistoryService(config=HistoryConfig(enabled=True), clock=lambda: NOW,
                            providers={"sina": SinaHistoryProvider(lambda **kwargs: rows()),
                                       "yahoo": YahooHistoryProvider(fetcher=lambda **kwargs: pd.DataFrame())})
    result = reader.get_history("^NDX", START, END, cross_check=True)
    assert result.cross_source["status"] == "not_verified"
    assert result.cross_source["reason"] == "second_source_unavailable"


def test_cache_invalidated_when_next_session_becomes_complete():
    times = [datetime.fromisoformat("2025-03-07T21:10:00+00:00")]
    reader = HistoryService(config=HistoryConfig(enabled=True, provider_order=("sina",)),
                            providers={"sina": SinaHistoryProvider(lambda **kwargs: rows())}, clock=lambda: times[0])
    before = reader.get_history("^NDX", START, END)
    times[0] = datetime.fromisoformat("2025-03-07T21:16:00+00:00")
    after = reader.get_history("^NDX", START, END)
    assert before.audit.quality["expected_sessions"] == 4
    assert after.audit.quality["expected_sessions"] == 5
    assert after.cached is False


def test_cross_source_price_disagreement_degrades_quality_without_averaging():
    yahoo_frame = rows().set_index("date")
    yahoo_frame.index = pd.to_datetime(yahoo_frame.index)
    for column in ("open", "high", "low", "close"):
        yahoo_frame[column] += 10
    yahoo_frame.columns = [column.title() for column in yahoo_frame.columns]
    reader = HistoryService(config=HistoryConfig(enabled=True), clock=lambda: NOW,
                            providers={"sina": SinaHistoryProvider(lambda **kwargs: rows()),
                                       "yahoo": YahooHistoryProvider(fetcher=lambda **kwargs: yahoo_frame)})
    result = reader.get_history("^NDX", START, END, cross_check=True)
    assert result.audit.quality["status"] == "degraded"
    assert result.provenance["quality_status"] == "degraded"
    assert result.audit.rows.iloc[0]["close"] == 101
