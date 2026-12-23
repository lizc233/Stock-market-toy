import json
from datetime import date
from pathlib import Path

import pandas as pd

from quantagent.research.instruments import get_instrument
from quantagent.research.trading_calendar import NasdaqTradingCalendar


def test_calendar_matches_archived_official_full_year_sessions():
    evidence = json.loads((Path(__file__).parents[1] / "quantagent/research/calendar_verification.json").read_text(encoding="utf-8"))
    calendar = NasdaqTradingCalendar()
    for record in evidence["years"]:
        year = record["year"]
        schedule = calendar.schedule(get_instrument("^NDX"), date(year, 1, 1), date(year, 12, 31))
        expected = pd.bdate_range(f"{year}-01-01", f"{year}-12-31").difference(pd.DatetimeIndex(record["closed"]))
        assert schedule.index.equals(expected)
        assert len(schedule) == record["official_sessions"]
        for session, row in schedule.iterrows():
            expected_close = "13:00" if session.strftime("%Y-%m-%d") in record["early_close_1300"] else "16:00"
            assert row["market_close"].tz_convert("America/New_York").strftime("%H:%M") == expected_close
            assert row["market_open"].tz_convert("America/New_York").strftime("%H:%M") == "09:30"
