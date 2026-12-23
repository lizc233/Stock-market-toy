from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timezone
from io import StringIO

import pandas as pd
import requests

from quantagent.research.instruments import get_instrument
from quantagent.research.trading_calendar import NasdaqTradingCalendar


def main() -> None:
    url = "https://www.nasdaq.com/market-activity/stock-market-holiday-schedule"
    response = requests.get(url, timeout=(8, 20), headers={"User-Agent": "Mozilla/5.0"})
    response.raise_for_status()
    tables = [table for table in pd.read_html(StringIO(response.text)) if {"Holiday", "Date", "Market Status"}.issubset(table.columns)]
    if not tables:
        raise ValueError("官方页面未返回可识别的日历表")
    calendar = NasdaqTradingCalendar()
    result = {"source_url": response.url, "retrieved_at": datetime.now(timezone.utc).isoformat(),
              "source_sha256": hashlib.sha256(response.content).hexdigest(), "calendar": calendar.metadata(),
              "scope": "仅官方页面列出的年份；常规交易时段09:30–16:00 ET，不含Global Trading Session",
              "years": [], "historical_years_not_verified": [2020, 2021, 2022, 2023, 2024, 2025]}
    for table in tables:
        exceptions = []
        years = set()
        for _, row in table.iterrows():
            day = pd.Timestamp(row["Date"])
            years.add(day.year)
            status = str(row["Market Status"])
            if status != "Closed" and "1:00 p.m." not in status:
                raise ValueError(f"未知官方时段：{status}")
            exceptions.append({"date": day.strftime("%Y-%m-%d"), "holiday": str(row["Holiday"]),
                               "status": status, "close_local": None if status == "Closed" else "13:00"})
        if len(years) != 1:
            raise ValueError("每张日历表应对应一个完整年份")
        year = years.pop()
        schedule = calendar.schedule(get_instrument("^NDX"), date(year, 1, 1), date(year, 12, 31))
        official = {day: "16:00" for day in pd.bdate_range(f"{year}-01-01", f"{year}-12-31")}
        for exception in exceptions:
            day = pd.Timestamp(exception["date"])
            if exception["close_local"] is None:
                official.pop(day, None)
            else:
                official[day] = exception["close_local"]
        differences = []
        for day in sorted(set(official) | set(schedule.index)):
            expected_close = official.get(day)
            actual_close = schedule.at[day, "market_close"].tz_convert("America/New_York").strftime("%H:%M") if day in schedule.index else None
            actual_open = schedule.at[day, "market_open"].tz_convert("America/New_York").strftime("%H:%M") if day in schedule.index else None
            if expected_close != actual_close or (expected_close is not None and actual_open != "09:30"):
                differences.append({"date": day.strftime("%Y-%m-%d"), "official_close": expected_close,
                                    "library_close": actual_close, "library_open": actual_open})
        result["years"].append({"year": year, "official_exceptions": exceptions,
                                "official_sessions": len(official), "library_sessions": len(schedule),
                                "differences": differences})
    print(json.dumps(result, ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
