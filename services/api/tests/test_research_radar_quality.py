from datetime import datetime, timezone

import pandas as pd

from quantagent.research.config import HistoryConfig
from quantagent.research.history import HistoryService
from quantagent.research.providers import SinaHistoryProvider
from quantagent.research import radar


def test_verified_radar_indices_use_independent_source_and_preserve_legacy_contract(monkeypatch):
    from quantagent.research.instruments import get_instrument
    from quantagent.research.trading_calendar import NasdaqTradingCalendar

    dates = NasdaqTradingCalendar().schedule(get_instrument("^NDX"), pd.Timestamp("2023-03-08").date(), pd.Timestamp("2025-03-07").date()).index
    calls = []

    def fetcher(**kwargs):
        calls.append(kwargs["symbol"])
        return pd.DataFrame({"date": dates, "open": range(100, 100 + len(dates)),
                             "high": range(102, 102 + len(dates)), "low": range(99, 99 + len(dates)),
                             "close": range(101, 101 + len(dates))})

    reader = HistoryService(config=HistoryConfig(enabled=True, provider_order=("sina",)),
                            providers={"sina": SinaHistoryProvider(fetcher)},
                            clock=lambda: datetime(2025, 3, 8, 12, tzinfo=timezone.utc))
    monkeypatch.setenv("RESEARCH_V2_ENABLED", "true")
    monkeypatch.setattr(radar, "get_history_service", lambda config: reader)
    monkeypatch.setattr(radar, "GLOBAL_MARKETS", tuple(market for market in radar.GLOBAL_MARKETS if market["symbol"] in {"^NDX", "^IXIC"}))
    errors = []
    results = radar.MarketRadarService._load_global_markets(errors)
    assert not errors
    assert calls == [".IXIC", ".NDX"]
    assert {row["symbol"] for row in results} == {"^NDX", "^IXIC"}
    assert all(row["is_complete"] for row in results)
    assert all("price" in row and "change_percent" in row and "state" in row for row in results)
    assert all("not-three-dimensional" in row["rule_version"] for row in results)
    assert all("资金净流入" in row["volume_semantics"] for row in results)


def test_disabled_quality_path_preserves_previous_index_scope(monkeypatch):
    import akshare as ak
    import yfinance as yf

    monkeypatch.setenv("RESEARCH_V2_ENABLED", "false")
    monkeypatch.setattr(radar, "GLOBAL_MARKETS", tuple(market for market in radar.GLOBAL_MARKETS if market["symbol"] in {"^NDX", "^IXIC"}))
    monkeypatch.setattr(yf, "download", lambda **kwargs: pd.DataFrame())
    history = pd.DataFrame({"date": pd.date_range("2025-01-01", periods=40), "close": range(100, 140)})
    monkeypatch.setattr(ak, "index_us_daily_sina", lambda **kwargs: history)
    errors = []
    results = radar.MarketRadarService._load_global_markets(errors)
    assert not errors
    assert [row["symbol"] for row in results] == ["^IXIC"]
