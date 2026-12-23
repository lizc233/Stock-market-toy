from __future__ import annotations

from datetime import date, datetime, timedelta
from importlib.metadata import version
import json
from pathlib import Path
from typing import Any

import pandas as pd

from quantagent.research.instruments import Instrument


class CalendarUnavailable(ValueError):
    pass


def utc_timestamp(value: datetime) -> pd.Timestamp:
    timestamp = pd.Timestamp(value)
    if timestamp.tzinfo is None:
        raise ValueError("当前时刻必须含时区")
    return timestamp.tz_convert("UTC")


class NasdaqTradingCalendar:
    min_date = date(2000, 1, 1)
    max_date = date(2030, 12, 31)

    def __init__(self) -> None:
        try:
            import pandas_market_calendars as calendars

            self._calendar = calendars.get_calendar("NASDAQ")
            self._version = version("pandas_market_calendars")
        except (ImportError, LookupError, RuntimeError) as exc:
            raise CalendarUnavailable("calendar_unavailable：需安装research可选交易日历依赖") from exc

    def metadata(self) -> dict[str, Any]:
        evidence = json.loads(Path(__file__).with_name("calendar_verification.json").read_text(encoding="utf-8"))
        verified_years = [item["year"] for item in evidence["years"] if not item["differences"]] if self._version == evidence["package_version"] else []
        return {
            "calendar_id": "NASDAQ",
            "package": "pandas_market_calendars",
            "package_version": self._version,
            "implementation": type(self._calendar).__name__,
            "library_calendar_name": self._calendar.name,
            "timezone": "America/New_York",
            "application_supported_range": [self.min_date.isoformat(), self.max_date.isoformat()],
            "verification": "library_boundary_tests; official_year_by_year_reconciliation_pending",
            "official_verified_years": verified_years,
            "official_comparison": evidence,
            "mapping_note": "NASDAQ为NYSEExchangeCalendar别名；已对照的官方年份单列，其余年份未完成官方独立核对。",
        }

    def schedule(self, instrument: Instrument, start: date, end: date) -> pd.DataFrame:
        if instrument.calendar_id != "NASDAQ" or instrument.exchange_timezone != "America/New_York":
            raise CalendarUnavailable("calendar_unavailable：未核验此标的交易日历")
        if start < self.min_date or end > self.max_date:
            raise CalendarUnavailable("calendar_out_of_range：超出应用声明的日历覆盖范围")
        if end < start:
            raise ValueError("日历结束日期不得早于开始日期")
        try:
            schedule = self._calendar.schedule(start_date=start, end_date=end)
        except Exception as exc:
            raise CalendarUnavailable(f"calendar_unavailable：{type(exc).__name__}") from exc
        schedule.index = pd.DatetimeIndex(schedule.index).tz_localize(None).normalize()
        return schedule

    def is_complete(self, close_at: pd.Timestamp, now: datetime, buffer_minutes: int) -> bool:
        return bool(utc_timestamp(now) >= close_at + pd.Timedelta(minutes=buffer_minutes))

    def latest_complete_session(self, instrument: Instrument, now: datetime, buffer_minutes: int) -> date | None:
        local_date = utc_timestamp(now).tz_convert(instrument.exchange_timezone).date()
        schedule = self.schedule(instrument, local_date - timedelta(days=45), local_date)
        complete = schedule[schedule["market_close"] + pd.Timedelta(minutes=buffer_minutes) <= utc_timestamp(now)]
        return complete.index[-1].date() if not complete.empty else None
