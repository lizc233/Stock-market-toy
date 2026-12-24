from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable, Protocol

import pandas as pd

from quantagent.research.instruments import INDEX_VOLUME_SEMANTICS, Instrument


@dataclass
class ProviderHistory:
    provider_id: str
    provider_symbol: str
    requested_start: date
    requested_end: date
    fetched_at: datetime
    raw_rows: pd.DataFrame
    date_semantics: str = "exchange_date"
    source_timezone: str = "America/New_York"
    price_basis: str = "price_index"
    volume_unit: str = "provider_defined"
    volume_semantics: str = INDEX_VOLUME_SEMANTICS
    provider_revision: str | None = None
    provider_issues: list[str] = field(default_factory=list)
    request_params: dict[str, Any] = field(default_factory=dict)


class HistoryProvider(Protocol):
    provider_id: str

    def capabilities(self, instrument: Instrument) -> dict[str, Any]: ...

    def fetch_daily(self, instrument: Instrument, start: date, end: date, price_basis: str) -> ProviderHistory: ...


def _validate_request(instrument: Instrument, start: date, end: date, price_basis: str) -> None:
    if price_basis != instrument.price_basis:
        raise ValueError("指数历史仅支持price_index，不能替换为ETF或总回报")
    if end < start:
        raise ValueError("历史结束日期不得早于开始日期")


class SinaHistoryProvider:
    provider_id = "sina"

    def __init__(self, fetcher: Callable | None = None) -> None:
        self._fetcher = fetcher

    def capabilities(self, instrument: Instrument) -> dict[str, Any]:
        return {"supported": self.provider_id in instrument.provider_symbols,
                "price_bases": ["price_index"], "date_semantics": "exchange_date",
                "timeout_policy": "AKShare HTTP配置；不修改其进程级全局配置"}

    def fetch_daily(self, instrument: Instrument, start: date, end: date, price_basis: str) -> ProviderHistory:
        _validate_request(instrument, start, end, price_basis)
        symbol = instrument.provider_symbol(self.provider_id)
        fetcher = self._fetcher
        if fetcher is None:
            import akshare as ak

            fetcher = ak.index_us_daily_sina
        frame = fetcher(symbol=symbol)
        if frame is None or frame.empty:
            raise ValueError("新浪指数日线为空")
        return ProviderHistory(self.provider_id, symbol, start, end, datetime.now(timezone.utc), frame.copy(),
                               request_params={"symbol": symbol, "range_handling": "upstream_full_history_then_audit_range",
                                               "timeout_policy": "akshare_http_defaults"})


class YahooHistoryProvider:
    provider_id = "yahoo"

    def __init__(self, timeout_seconds: int = 15, fetcher: Callable | None = None) -> None:
        self.timeout_seconds = timeout_seconds
        self._fetcher = fetcher

    def capabilities(self, instrument: Instrument) -> dict[str, Any]:
        return {"supported": self.provider_id in instrument.provider_symbols,
                "price_bases": ["price_index"], "date_semantics": "exchange_date",
                "timeout_seconds": self.timeout_seconds}

    def fetch_daily(self, instrument: Instrument, start: date, end: date, price_basis: str) -> ProviderHistory:
        _validate_request(instrument, start, end, price_basis)
        symbol = instrument.provider_symbol(self.provider_id)
        fetcher = self._fetcher
        if fetcher is None:
            from quantagent.research.yahoo_gateway import yahoo_gateway

            fetcher = lambda **kwargs: yahoo_gateway.download(consumer="index_history", **kwargs)
        params = {"tickers": symbol, "start": start.isoformat(), "end": (end + timedelta(days=1)).isoformat(),
                  "interval": "1d", "auto_adjust": False, "progress": False, "threads": False,
                  "timeout": self.timeout_seconds}
        frame = fetcher(**params)
        if frame is None or frame.empty:
            raise ValueError("Yahoo指数日线为空；底层原因未确认，不能直接认定限流")
        frame = frame.copy()
        if isinstance(frame.columns, pd.MultiIndex):
            matches = [level for level in range(frame.columns.nlevels) if symbol in frame.columns.get_level_values(level)]
            if len(matches) != 1:
                raise ValueError("Yahoo返回标的与请求不匹配")
            frame = frame.xs(symbol, axis=1, level=matches[0]).copy()
        frame.index.name = "date"
        frame = frame.reset_index()
        frame.columns = [str(column).strip().lower() for column in frame.columns]
        return ProviderHistory(self.provider_id, symbol, start, end, datetime.now(timezone.utc), frame,
                               request_params=params)
