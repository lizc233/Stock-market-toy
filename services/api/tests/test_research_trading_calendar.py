from datetime import date, datetime

import pandas as pd
import pytest

from quantagent.research.instruments import get_instrument
from quantagent.research.trading_calendar import CalendarUnavailable, NasdaqTradingCalendar, utc_timestamp


@pytest.fixture
def calendar():
    return NasdaqTradingCalendar()


def test_nasdaq_alias_is_disclosed_not_presented_as_independent_verification(calendar):
    assert calendar.metadata()["calendar_id"] == "NASDAQ"
    assert "official_year_by_year_reconciliation_pending" in calendar.metadata()["verification"]


def test_holiday_early_close_and_special_closure(calendar):
    instrument = get_instrument("^NDX")
    schedule = calendar.schedule(instrument, date(2025, 11, 26), date(2025, 11, 30))
    assert schedule.index.strftime("%Y-%m-%d").tolist() == ["2025-11-26", "2025-11-28"]
    assert schedule.iloc[-1]["market_close"] == pd.Timestamp("2025-11-28T18:00:00Z")
    mourning = calendar.schedule(instrument, date(2025, 1, 8), date(2025, 1, 10))
    assert pd.Timestamp("2025-01-09") not in mourning.index


def test_dst_changes_utc_close_without_changing_local_session(calendar):
    schedule = calendar.schedule(get_instrument("^NDX"), date(2025, 3, 7), date(2025, 3, 10))
    assert schedule.iloc[0]["market_close"].hour == 21
    assert schedule.iloc[-1]["market_close"].hour == 20


@pytest.mark.parametrize(("now", "complete"), [
    ("2025-03-10T19:59:59+00:00", False),
    ("2025-03-10T20:00:00+00:00", False),
    ("2025-03-10T20:14:59+00:00", False),
    ("2025-03-10T20:15:00+00:00", True),
])
def test_close_and_publication_buffer_boundaries(calendar, now, complete):
    assert calendar.is_complete(pd.Timestamp("2025-03-10T20:00:00Z"), datetime.fromisoformat(now), 15) is complete


def test_shanghai_cross_date_respects_new_york_close(calendar):
    latest = calendar.latest_complete_session(get_instrument("^NDX"), datetime.fromisoformat("2025-03-11T04:10:00+08:00"), 15)
    assert latest == date(2025, 3, 7)


def test_calendar_out_of_range_and_unknown_time_are_not_assumed_complete(calendar):
    with pytest.raises(CalendarUnavailable, match="calendar_out_of_range"):
        calendar.schedule(get_instrument("^NDX"), date(1999, 1, 1), date(1999, 2, 1))
    with pytest.raises(ValueError, match="时区"):
        utc_timestamp(datetime(2025, 1, 1))


def test_missing_calendar_dependency_does_not_use_fixed_close(monkeypatch):
    import builtins

    original_import = builtins.__import__

    def missing_dependency(name, *args, **kwargs):
        if name == "pandas_market_calendars":
            raise ImportError("fixture missing dependency")
        return original_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", missing_dependency)
    with pytest.raises(CalendarUnavailable, match="calendar_unavailable"):
        NasdaqTradingCalendar()
