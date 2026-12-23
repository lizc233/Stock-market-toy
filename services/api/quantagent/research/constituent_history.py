from __future__ import annotations

from dataclasses import dataclass
import copy
from datetime import date
import hashlib
import math
from pathlib import Path

import pandas as pd

from quantagent.research.breadth_analysis import INPUT_QUALITY_VERSION, PRICE_BASIS


CONSTITUENT_QUALITY_VERSION = INPUT_QUALITY_VERSION


@dataclass
class ConstituentHistory:
    closes: pd.Series
    source_record: dict
    quality: dict


def prepare_sina_split_history(raw: pd.DataFrame, factors: pd.DataFrame, sessions: pd.DatetimeIndex, *, symbol: str,
                               target_date: date, adjustment_evidence: dict | None = None) -> ConstituentHistory:
    axis = pd.DatetimeIndex(sessions)
    if axis.tz is not None or axis.hasnans or axis.has_duplicates or not axis.is_monotonic_increasing or not axis.equals(axis.normalize()):
        raise ValueError("invalid_expected_session_axis")
    axis = axis[axis <= pd.Timestamp(target_date)]
    if axis.empty or axis[-1].date() != target_date:
        raise ValueError("target_missing_from_expected_sessions")
    if not {"date", "open", "high", "low", "close"}.issubset(raw.columns) or not {"d", "f", "c"}.issubset(factors.columns):
        raise ValueError("missing_source_columns")
    prices = raw.copy(deep=True)
    dates = pd.to_datetime(prices["date"], utc=True, errors="raise").dt.tz_localize(None)
    if dates.isna().any() or not dates.equals(dates.dt.normalize()):
        raise ValueError("sina_expected_exchange_date_labels")
    prices["trade_date"] = dates
    prices = prices.loc[prices.trade_date.between(axis[0], axis[-1])].sort_values("trade_date")
    if prices.trade_date.duplicated().any():
        raise ValueError("conflicting_or_duplicate_source_dates")
    events = factors.copy(deep=True)
    events["effective_date"] = pd.to_datetime(events["d"], errors="raise")
    if events.effective_date.isna().any() or events.effective_date.dt.tz is not None or not events.effective_date.equals(events.effective_date.dt.normalize()):
        raise ValueError("invalid_factor_dates")
    events = events.loc[events.effective_date.le(pd.Timestamp(target_date))].sort_values("effective_date")
    events["f"] = pd.to_numeric(events["f"], errors="coerce")
    if events.empty or events.effective_date.duplicated().any() or not events.f.map(lambda value: pd.notna(value) and math.isfinite(value) and value > 0).all():
        raise ValueError("missing_duplicate_or_invalid_factors")
    joined = pd.merge_asof(prices, events[["effective_date", "f"]], left_on="trade_date", right_on="effective_date", direction="backward")
    numeric = joined[["open", "high", "low", "close"]].apply(pd.to_numeric, errors="coerce")
    valid = numeric.apply(lambda column: column.map(lambda value: pd.notna(value) and math.isfinite(value) and value > 0)).all(axis=1)
    valid &= numeric.high.ge(numeric.max(axis=1)) & numeric.low.le(numeric.min(axis=1)) & joined.f.notna()
    adjusted = numeric.close * joined.f / events.f.iloc[-1]
    adjusted = adjusted.where(valid)
    adjusted = adjusted.where(adjusted.map(lambda value: pd.notna(value) and math.isfinite(value) and value > 0))
    close = pd.Series(adjusted.to_numpy(), index=pd.DatetimeIndex(joined.trade_date), name=symbol).reindex(axis)
    returns = close.pct_change(fill_method=None) * 100
    extreme = returns[returns.abs() > 25]
    close.loc[extreme.index] = float("nan")
    missing = close[close.isna()].index.strftime("%Y-%m-%d").tolist()
    issues = []
    if missing:
        issues.append("missing_or_invalid_history")
    if len(extreme):
        issues.append("extreme_return_requires_review")
    verified = bool(adjustment_evidence and adjustment_evidence.get("status") == "sample_verified"
                    and adjustment_evidence.get("symbol") == symbol and adjustment_evidence.get("evidence_sha256"))
    if not verified:
        issues.append("adjustment_semantics_unverified")
    quality_status = "unavailable" if not verified else "partial" if issues else "pass"
    quality = {"version": CONSTITUENT_QUALITY_VERSION, "status": quality_status, "issues": issues,
               "expected_trade_date": target_date.isoformat(), "expected_sessions": len(axis), "valid_sessions": int(close.notna().sum()),
               "missing_sessions": missing, "extreme_returns_pct": {day.strftime("%Y-%m-%d"): float(value) for day, value in extreme.items()},
               "factor_policy": "last effective factor at or before each date; no backward factor extrapolation; no price filling",
               "formula": "raw_close * f[date] / f[target]", "additive_cash_adjustment_used": False}
    raw_hash = hashlib.sha256(raw.to_csv(index=False).encode()).hexdigest()
    factor_hash = hashlib.sha256(factors.to_csv(index=False).encode()).hexdigest()
    source_record = {"source": "sina", "symbol": symbol, "price_basis": PRICE_BASIS,
                     "adjustment_status": "sample_verified" if verified else "unverified", "adjustment_evidence": copy.deepcopy(adjustment_evidence),
                     "quality_status": quality["status"], "quality_version": CONSTITUENT_QUALITY_VERSION,
                     "row_quality_checked": True,
                     "complete_through_trade_date": target_date.isoformat() if pd.notna(close.iloc[-1]) else None,
                     "input_hash": hashlib.sha256(f"{raw_hash}:{factor_hash}".encode()).hexdigest(),
                     "raw_hash": raw_hash, "factor_hash": factor_hash, "quality": quality,
                     "fetched_at": (adjustment_evidence or {}).get("primary_fetched_at"),
                     "date_semantics": "exchange_date", "adapter_version": "sina-split-only-v1",
                     "adapter_source_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
    return ConstituentHistory(close, source_record, quality)
