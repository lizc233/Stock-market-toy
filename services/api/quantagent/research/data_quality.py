from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

import pandas as pd

from quantagent.research.config import HistoryConfig
from quantagent.research.instruments import Instrument
from quantagent.research.providers import ProviderHistory
from quantagent.research.trading_calendar import NasdaqTradingCalendar, utc_timestamp


QUALITY_VERSION = "index-history-quality-v1"
PRICE_COLUMNS = ("open", "high", "low", "close")


@dataclass
class AuditedHistory:
    rows: pd.DataFrame
    sessions: pd.DatetimeIndex
    quality: dict[str, Any]
    data_hash: str

    def complete_frame(self) -> pd.DataFrame:
        return self.rows[self.rows["is_complete"] & self.rows["quality_status"].ne("rejected")].copy()

    def aligned_frame(self) -> pd.DataFrame:
        frame = self.complete_frame().drop(columns=["date"], errors="ignore").set_index("trade_date")
        frame.index = pd.to_datetime(frame.index)
        return frame.reindex(self.sessions).rename_axis("date").reset_index()


def _date_value(value: Any, semantics: str, instrument: Instrument) -> pd.Timestamp:
    try:
        timestamp = pd.Timestamp(value)
        if pd.isna(timestamp):
            return pd.NaT
        if semantics == "exchange_date":
            if timestamp.tzinfo is not None:
                timestamp = timestamp.tz_convert(instrument.exchange_timezone).tz_localize(None)
            return timestamp.normalize()
        if semantics == "timestamp" and timestamp.tzinfo is not None:
            return timestamp.tz_convert(instrument.exchange_timezone).tz_localize(None).normalize()
    except (TypeError, ValueError, OverflowError):
        pass
    return pd.NaT


def _date_list(index) -> list[str]:
    return [pd.Timestamp(value).strftime("%Y-%m-%d") for value in index]


def audit_history(
    result: ProviderHistory,
    instrument: Instrument,
    start: date,
    end: date,
    calendar: NasdaqTradingCalendar,
    config: HistoryConfig,
    now: datetime,
) -> AuditedHistory:
    if result.provider_symbol != instrument.provider_symbol(result.provider_id):
        raise ValueError("provider_symbol_mismatch：来源标的与请求不一致")
    if result.price_basis != instrument.price_basis:
        raise ValueError("price_basis_mismatch：价格指数与其他基准不得混用")
    if result.date_semantics not in {"exchange_date", "timestamp"} or result.source_timezone != instrument.exchange_timezone:
        raise ValueError("unknown_date_semantics：不能确认来源交易日语义")
    schedule = calendar.schedule(instrument, start, end)
    completed = schedule[schedule["market_close"] + pd.Timedelta(minutes=config.close_buffer_minutes) <= utc_timestamp(now)]
    expected = completed.index
    frame = result.raw_rows.copy()
    if isinstance(frame.columns, pd.MultiIndex):
        raise ValueError("invalid_columns：适配器未归一化复合列")
    frame.columns = [str(column).strip().lower() for column in frame.columns]
    if frame.columns.duplicated().any():
        raise ValueError("duplicate_columns：来源存在重名字段")
    if not {"date", *PRICE_COLUMNS}.issubset(frame.columns):
        raise ValueError("missing_ohlc_columns：来源缺少日期或OHLC字段")
    raw_hash = hashlib.sha256(frame.to_csv(index=False).encode("utf-8")).hexdigest()
    raw_count = len(frame)
    frame["trade_date"] = frame["date"].map(lambda value: _date_value(value, result.date_semantics, instrument))
    invalid_date_count = int(frame["trade_date"].isna().sum())
    frame = frame[frame["trade_date"].between(pd.Timestamp(start), pd.Timestamp(end))].copy()
    was_sorted = frame["trade_date"].is_monotonic_increasing
    for column in (*PRICE_COLUMNS, "volume"):
        if column not in frame:
            frame[column] = float("nan")
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
    comparison = ["trade_date", *PRICE_COLUMNS, "volume"]
    exact_count = int(frame.duplicated(subset=comparison).sum())
    frame = frame.drop_duplicates(subset=comparison)
    conflicts = frame.loc[frame["trade_date"].duplicated(keep=False), "trade_date"].unique()
    frame = frame.drop_duplicates(subset=["trade_date"], keep="first").sort_values("trade_date").reset_index(drop=True)
    unexpected = frame.loc[~frame["trade_date"].isin(schedule.index), "trade_date"]
    invalid_prices = ~frame[list(PRICE_COLUMNS)].apply(lambda column: column.map(lambda value: pd.notna(value) and math.isfinite(float(value)) and value > 0)).all(axis=1)
    invalid_prices |= frame["high"].lt(frame["low"]) | frame["open"].gt(frame["high"]) | frame["open"].lt(frame["low"])
    invalid_prices |= frame["close"].gt(frame["high"]) | frame["close"].lt(frame["low"])
    invalid_dates = frame.loc[invalid_prices, "trade_date"]
    frame["session_close_at"] = frame["trade_date"].map(schedule["market_close"])
    frame["is_complete"] = frame["trade_date"].isin(expected)
    frame["quality_issues"] = [[] for _ in range(len(frame))]
    for row_index, row in frame.iterrows():
        issues = frame.at[row_index, "quality_issues"]
        if row["trade_date"] in conflicts:
            issues.append("conflicting_duplicate")
        if invalid_prices.loc[row_index]:
            issues.append("invalid_ohlc")
        if row["trade_date"] not in schedule.index:
            issues.append("unexpected_session")
        volume = row["volume"]
        if pd.isna(volume) or not math.isfinite(float(volume)) or volume < 0:
            issues.append("volume_unknown_or_invalid")
            frame.at[row_index, "volume"] = float("nan")
    rejected_codes = {"conflicting_duplicate", "invalid_ohlc", "unexpected_session"}
    frame["quality_status"] = frame["quality_issues"].map(lambda issues: "rejected" if rejected_codes.intersection(issues) else "warning" if issues else "pass")
    usable = frame[frame["is_complete"] & frame["quality_status"].ne("rejected")].set_index("trade_date")
    aligned_close = usable["close"].reindex(expected)
    returns = aligned_close.pct_change(fill_method=None) * 100
    outliers = returns[returns.abs() > config.outlier_return_abs_pct].index
    same_close = aligned_close.eq(aligned_close.shift(1)) & aligned_close.notna()
    repeated = same_close.rolling(config.repeated_close_sessions - 1, min_periods=config.repeated_close_sessions - 1).sum().eq(config.repeated_close_sessions - 1)
    repeated_dates = repeated[repeated].index
    for row_index, row in frame.iterrows():
        for dates, code in ((outliers, "extreme_return_pending_review"), (repeated_dates, "repeated_close_pending_review")):
            if row["trade_date"] in dates:
                frame.at[row_index, "quality_issues"].append(code)
                if frame.at[row_index, "quality_status"] != "rejected":
                    frame.at[row_index, "quality_status"] = "warning"
    missing = expected.difference(usable.index)
    present = expected.intersection(usable.index)
    segments = []
    current = []
    for session in expected:
        if session in usable.index:
            current.append(session)
        elif current:
            segments.append({"start": current[0].strftime("%Y-%m-%d"), "end": current[-1].strftime("%Y-%m-%d"), "sessions": len(current)})
            current = []
    if current:
        segments.append({"start": current[0].strftime("%Y-%m-%d"), "end": current[-1].strftime("%Y-%m-%d"), "sessions": len(current)})
    latest = present[-1] if len(present) else None
    tail_sessions = segments[-1]["sessions"] if segments and latest == (expected[-1] if len(expected) else None) else 0
    stale_sessions = int((expected > latest).sum()) if latest is not None else len(expected)
    report_issues = []
    for condition, code in (
        (invalid_date_count, "invalid_dates"), (len(missing), "missing_sessions"),
        (len(conflicts), "conflicting_duplicates"), (len(invalid_dates), "invalid_ohlc"),
        (len(unexpected), "unexpected_sessions"), (len(outliers), "extreme_return_pending_review"),
        (len(repeated_dates), "repeated_close_pending_review"), (stale_sessions, "stale_history"),
    ):
        if condition:
            report_issues.append(code)
    if not len(expected):
        report_issues.append("no_completed_sessions_in_range")
    status = "unavailable" if not len(present) else "degraded" if report_issues else "pass"
    frame["instrument_id"] = instrument.instrument_id
    frame["symbol"] = instrument.symbol
    frame["source"] = result.provider_id
    frame["provider_symbol"] = result.provider_symbol
    frame["price_basis"] = result.price_basis
    frame["completion_basis"] = frame["session_close_at"].map(lambda value: "calendar_and_buffer" if pd.notna(value) else "unknown")
    frame["volume_unit"] = result.volume_unit
    frame["volume_semantics"] = result.volume_semantics
    frame["fetched_at"] = result.fetched_at.isoformat()
    frame["first_seen_at"] = result.fetched_at.isoformat()
    frame["data_revision"] = raw_hash
    quality = {
        "status": status, "issues": report_issues, "quality_version": QUALITY_VERSION,
        "expected_sessions": len(expected), "complete_valid_sessions": len(present),
        "coverage": round(len(present) / len(expected) * 100, 4) if len(expected) else None,
        "raw_rows_received": raw_count, "invalid_date_count": invalid_date_count,
        "input_was_sorted": bool(was_sorted), "exact_duplicate_count": exact_count,
        "conflicting_duplicate_dates": _date_list(conflicts), "missing_sessions": _date_list(missing),
        "unexpected_sessions": _date_list(unexpected), "invalid_ohlc_dates": _date_list(invalid_dates),
        "outlier_dates": _date_list(outliers), "repeated_close_dates": _date_list(repeated_dates),
        "excluded_incomplete_dates": _date_list(frame.loc[frame["trade_date"].isin(schedule.index) & ~frame["is_complete"], "trade_date"]),
        "stale_sessions": stale_sessions, "eligible_segments": segments,
        "tail_contiguous_sessions": tail_sessions,
        "warmup_required": config.warmup_sessions, "warmup_satisfied": tail_sessions >= config.warmup_sessions,
        "ma120_sufficient": tail_sessions >= 120,
        "window_readiness": {str(period): {"required_sessions": period, "contiguous_valid_sessions": tail_sessions,
                                           "sufficient": tail_sessions >= period} for period in (5, 10, 20, 30, 60, 120, config.warmup_sessions)},
        "last_complete_trade_date": latest.strftime("%Y-%m-%d") if latest is not None else None,
        "expected_trade_date": expected[-1].strftime("%Y-%m-%d") if len(expected) else None,
        "calendar": calendar.metadata(),
    }
    return AuditedHistory(frame, expected, quality, raw_hash)


def compare_closes(first: AuditedHistory, second: AuditedHistory, tolerance_pct: float) -> dict[str, Any]:
    for column in ("instrument_id", "price_basis"):
        left_values = set(first.rows[column].dropna())
        right_values = set(second.rows[column].dropna())
        if left_values != right_values or len(left_values) != 1:
            raise ValueError("跨源核对必须使用同一指数和价格基准")
    left = first.complete_frame().set_index("trade_date")["close"]
    right = second.complete_frame().set_index("trade_date")["close"]
    common = left.index.intersection(right.index)
    if not len(common):
        return {"status": "not_verified", "reason": "no_common_complete_sessions", "compared_sessions": 0}
    differences = (left.loc[common] / right.loc[common] - 1).abs() * 100
    return {"status": "difference_pending_review" if (differences > tolerance_pct).any() else "matched_within_tolerance",
            "compared_sessions": len(common), "tolerance_pct": tolerance_pct,
            "max_difference_pct": float(differences.max()),
            "difference_dates": _date_list(differences[differences > tolerance_pct].index)}
