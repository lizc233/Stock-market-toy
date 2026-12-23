from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Mapping


INDEX_VOLUME_SEMANTICS = (
    "供应商定义的指数成交量；不等于纳斯达克100成分股总成交量，"
    "不能解释为资金净流入，也不用于股票式量能结论。"
)


@dataclass(frozen=True)
class Instrument:
    instrument_id: str
    symbol: str
    name: str
    provider_symbols: Mapping[str, str]
    asset_type: str = "index"
    currency: str = "USD"
    price_unit: str = "index_point"
    price_basis: str = "price_index"
    exchange: str = "NASDAQ"
    exchange_timezone: str = "America/New_York"
    calendar_id: str = "NASDAQ"

    def provider_symbol(self, provider: str) -> str:
        try:
            return self.provider_symbols[provider]
        except KeyError as exc:
            raise ValueError(f"{self.symbol} 不支持数据源 {provider}") from exc

    def as_dict(self) -> dict[str, Any]:
        return {
            "instrument_id": self.instrument_id,
            "symbol": self.symbol,
            "name": self.name,
            "asset_type": self.asset_type,
            "currency": self.currency,
            "price_unit": self.price_unit,
            "price_basis": self.price_basis,
            "exchange": self.exchange,
            "exchange_timezone": self.exchange_timezone,
            "calendar_id": self.calendar_id,
            "provider_symbols": dict(self.provider_symbols),
            "volume_semantics": INDEX_VOLUME_SEMANTICS,
        }


INSTRUMENTS = (
    Instrument("US_INDEX:NDX", "^NDX", "纳斯达克100", MappingProxyType({"sina": ".NDX", "yahoo": "^NDX"})),
    Instrument("US_INDEX:IXIC", "^IXIC", "纳斯达克综合指数", MappingProxyType({"sina": ".IXIC", "yahoo": "^IXIC"})),
)


def get_instrument(identifier: str) -> Instrument:
    normalized = identifier.strip().upper()
    for instrument in INSTRUMENTS:
        if normalized in (instrument.instrument_id, instrument.symbol):
            return instrument
    raise ValueError(f"不支持的研究指数：{identifier}")
