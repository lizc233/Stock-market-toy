from __future__ import annotations

import copy
import hashlib
import json
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from functools import lru_cache
from typing import Any, Callable, Mapping

import pandas as pd

from quantagent.research.config import HistoryConfig
from quantagent.research.data_quality import QUALITY_VERSION, AuditedHistory, audit_history, compare_closes
from quantagent.research.instruments import Instrument, get_instrument
from quantagent.research.providers import HistoryProvider, ProviderHistory, SinaHistoryProvider, YahooHistoryProvider
from quantagent.research.trading_calendar import NasdaqTradingCalendar, utc_timestamp


class HistoryUnavailable(RuntimeError):
    def __init__(self, message: str, attempts: list[dict[str, Any]] | None = None, failure_batch_id: str | None = None) -> None:
        super().__init__(message)
        self.attempts = attempts or []
        self.failure_batch_id = failure_batch_id


@dataclass
class HistoryResult:
    instrument: Instrument
    audit: AuditedHistory
    provenance: dict[str, Any]
    attempts: list[dict[str, Any]]
    cross_source: dict[str, Any]
    cached: bool = False
    provider_snapshots: list[dict[str, Any]] = field(default_factory=list)

    def clone(self) -> "HistoryResult":
        rows = self.audit.rows.copy(deep=True)
        rows["quality_issues"] = rows["quality_issues"].map(list)
        audit = AuditedHistory(rows, self.audit.sessions.copy(), copy.deepcopy(self.audit.quality), self.audit.data_hash)
        return HistoryResult(self.instrument, audit, copy.deepcopy(self.provenance), copy.deepcopy(self.attempts), copy.deepcopy(self.cross_source), self.cached, copy.deepcopy(self.provider_snapshots))

    def as_dict(self, complete_only: bool = True) -> dict[str, Any]:
        rows = self.audit.complete_frame() if complete_only else self.audit.rows
        records = json.loads(rows.to_json(orient="records", date_format="iso", double_precision=15))
        for record in records:
            record["trade_date"] = record["trade_date"][:10]
            record.pop("date", None)
            record["batch_id"] = self.provenance.get("batch_id")
        quality = self.audit.quality
        return {
            "instrument": self.instrument.as_dict(),
            "requested_range": self.provenance["requested_range"],
            "available_range": {"start": records[0]["trade_date"] if records else None,
                                "end": records[-1]["trade_date"] if records else None},
            "last_complete_trade_date": quality["last_complete_trade_date"],
            "expected_trade_date": quality["expected_trade_date"],
            "bars": records, "quality": copy.deepcopy(quality),
            "provenance": copy.deepcopy(self.provenance), "attempts": copy.deepcopy(self.attempts),
            "cross_source": copy.deepcopy(self.cross_source), "cached": self.cached,
        }


class HistoryService:
    def __init__(
        self,
        config: HistoryConfig | None = None,
        providers: Mapping[str, HistoryProvider] | None = None,
        calendar: NasdaqTradingCalendar | None = None,
        clock: Callable[[], datetime] | None = None,
        monotonic: Callable[[], float] = time.monotonic,
        repository=None,
    ) -> None:
        self.config = config or HistoryConfig.from_env()
        self.providers = dict(providers) if providers is not None else {
            "sina": SinaHistoryProvider(), "yahoo": YahooHistoryProvider(self.config.request_timeout_seconds),
        }
        self._calendar = calendar
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._monotonic = monotonic
        self._cache: OrderedDict[tuple, tuple[float, HistoryResult]] = OrderedDict()
        self._failed_until: dict[str, float] = {}
        self._lock = threading.Lock()
        self.repository = repository

    @property
    def calendar(self) -> NasdaqTradingCalendar:
        if self._calendar is None:
            self._calendar = NasdaqTradingCalendar()
        return self._calendar

    def _candidate(self, provider_result: ProviderHistory, instrument: Instrument, start: date, end: date, now: datetime) -> HistoryResult:
        audit = audit_history(provider_result, instrument, start, end, self.calendar, self.config, now)
        audit_identity = json.dumps({"quality": audit.quality, "calendar": self.calendar.metadata()}, sort_keys=True)
        identity = f"{instrument.instrument_id}:{provider_result.provider_id}:{start}:{end}:{audit.data_hash}:{QUALITY_VERSION}:{self.config.config_hash}:{audit_identity}"
        dataset_id = hashlib.sha256(identity.encode("utf-8")).hexdigest()
        provenance = {
            "dataset_id": dataset_id, "data_hash": audit.data_hash,
            "data_revision": audit.data_hash, "provider_revision": provider_result.provider_revision,
            "computed_at": self._clock().isoformat(), "observation_cutoff_at": now.isoformat(),
            "first_seen_at": provider_result.fetched_at.isoformat(),
            "as_of_trade_date": audit.quality["last_complete_trade_date"],
            "requested_range": {"start": start.isoformat(), "end": end.isoformat()},
            "source_refs": [{"source": provider_result.provider_id, "provider_symbol": provider_result.provider_symbol,
                             "price_basis": provider_result.price_basis, "volume_unit": provider_result.volume_unit,
                             "volume_semantics": provider_result.volume_semantics,
                             "fetched_at": provider_result.fetched_at.isoformat(),
                             "request_params": provider_result.request_params}],
            "params": self.config.as_dict(), "config_hash": self.config.config_hash,
            "quality_version": QUALITY_VERSION, "quality_status": audit.quality["status"],
            "calendar": self.calendar.metadata(),
            "availability_basis": "assumed_session_close_plus_buffer",
            "published_at": None, "persistence_status": "memory_only",
        }
        return HistoryResult(instrument, audit, provenance, [], {"status": "not_verified", "reason": "second_source_not_requested"})

    def get_history(self, identifier: str, start: date, end: date, *, cross_check: bool = False) -> HistoryResult:
        if not self.config.enabled:
            raise HistoryUnavailable("feature_disabled：NDX/IXIC质量读取路径未启用")
        instrument = get_instrument(identifier)
        now = self._clock()
        local_today = utc_timestamp(now).tz_convert(instrument.exchange_timezone).date()
        if end < start or end > local_today:
            raise ValueError("历史区间逆序或包含未来纽约交易日")
        if pd.Timestamp(start) < pd.Timestamp(end) - pd.DateOffset(years=self.config.max_years):
            raise ValueError("历史区间超过配置上限")
        schedule = self.calendar.schedule(instrument, start, end)
        complete = schedule[schedule["market_close"] + pd.Timedelta(minutes=self.config.close_buffer_minutes) <= utc_timestamp(now)]
        expected_date = complete.index[-1].strftime("%Y-%m-%d") if not complete.empty else None
        key = (instrument.instrument_id, start, end, instrument.price_basis, QUALITY_VERSION, self.config.config_hash, cross_check)
        with self._lock:
            cached = self._cache.get(key)
            if cached and cached[0] > self._monotonic() and cached[1].audit.quality["expected_trade_date"] == expected_date:
                result = cached[1].clone()
                result.cached = True
                return result
            if self.repository is not None and not cross_check:
                try:
                    batch_id = self.repository.latest_batch(instrument.instrument_id, start, end, self.config.config_hash, expected_date)
                    if batch_id:
                        result = self.repository.load(batch_id)
                        fetched_at = utc_timestamp(pd.Timestamp(result.provenance["source_refs"][0]["fetched_at"]).to_pydatetime())
                        age = (utc_timestamp(now) - fetched_at).total_seconds()
                        if 0 <= age < self.config.cache_ttl_seconds and result.provenance["quality_version"] == QUALITY_VERSION and result.provenance["calendar"] == self.calendar.metadata():
                            result.cached = True
                            result.provenance["cache_origin"] = "mysql"
                            self._cache[key] = (self._monotonic() + self.config.cache_ttl_seconds - age, result.clone())
                            return result
                except Exception as exc:
                    raise HistoryUnavailable("history_archive_read_failed：归档读取失败，未静默忽略") from exc
            attempts = []
            candidates = []
            snapshots = []
            for provider_id in self.config.provider_order:
                if self._failed_until.get(provider_id, 0) > self._monotonic():
                    attempts.append({"source": provider_id, "status": "cooldown"})
                    continue
                try:
                    provider = self.providers[provider_id]
                    if not provider.capabilities(instrument)["supported"]:
                        raise ValueError("provider_unsupported")
                    raw = provider.fetch_daily(instrument, start, end, instrument.price_basis)
                    snapshots.append({"source": raw.provider_id, "provider_symbol": raw.provider_symbol,
                                      "fetched_at": raw.fetched_at.isoformat(), "price_basis": raw.price_basis,
                                      "date_semantics": raw.date_semantics, "source_timezone": raw.source_timezone,
                                      "request_params": raw.request_params, "provider_revision": raw.provider_revision,
                                      "raw_csv": raw.raw_rows.to_csv(index=False), "provider_issues": raw.provider_issues})
                    candidate = self._candidate(raw, instrument, start, end, now)
                    snapshots[-1]["quality"] = copy.deepcopy(candidate.audit.quality)
                    candidates.append(candidate)
                    attempts.append({"source": provider_id, "status": candidate.audit.quality["status"],
                                     "complete_valid_sessions": candidate.audit.quality["complete_valid_sessions"],
                                     "issues": candidate.audit.quality["issues"]})
                    if candidate.audit.quality["status"] == "pass" and not cross_check:
                        break
                except Exception as exc:
                    attempts.append({"source": provider_id, "status": "failed", "error": f"{type(exc).__name__}: {exc}"})
                    self._failed_until[provider_id] = self._monotonic() + self.config.failure_cooldown_seconds
            valid = [candidate for candidate in candidates if candidate.audit.quality["complete_valid_sessions"] > 0]
            if not valid:
                failure_batch_id = None
                if self.repository is not None:
                    try:
                        failure_batch_id = self.repository.save_failure(instrument, start, end, self.config, attempts, snapshots, expected_date, now)
                    except Exception as exc:
                        raise HistoryUnavailable("来源全部失败且失败记录未能归档", attempts) from exc
                raise HistoryUnavailable("所有来源均未提供可用完整指数日线", attempts, failure_batch_id)
            result = max(valid, key=lambda candidate: (
                candidate.audit.quality["stale_sessions"] == 0,
                candidate.audit.quality["status"] == "pass",
                candidate.audit.quality["complete_valid_sessions"],
            ))
            result.attempts = attempts
            result.provider_snapshots = snapshots
            if len(valid) >= 2:
                other = next(candidate for candidate in valid if candidate is not result)
                result.cross_source = compare_closes(result.audit, other.audit, self.config.cross_source_close_tolerance_pct)
                result.cross_source["sources"] = [result.provenance["source_refs"][0]["source"], other.provenance["source_refs"][0]["source"]]
                if result.cross_source["status"] == "difference_pending_review":
                    result.audit.quality["status"] = "degraded"
                    result.audit.quality["issues"].append("cross_source_difference_pending_review")
                    result.provenance["quality_status"] = "degraded"
            elif cross_check:
                result.cross_source = {"status": "not_verified", "reason": "second_source_unavailable"}
            if self.repository is not None:
                try:
                    batch_id = self.repository.save(result)
                    result.provenance.update({"batch_id": batch_id, "persistence_status": "stored_mysql"})
                except Exception as exc:
                    raise HistoryUnavailable("history_persistence_failed：质量结果未能归档，本次不作为可追溯研究返回", attempts) from exc
            ttl = self.config.cache_ttl_seconds if result.audit.quality["status"] == "pass" else self.config.failure_cooldown_seconds
            self._cache[key] = (self._monotonic() + ttl, result.clone())
            self._cache.move_to_end(key)
            while len(self._cache) > 16:
                self._cache.popitem(last=False)
            return result

    def get_complete_history(self, identifier: str, start: date, end: date, *, as_of_session: date | None = None) -> HistoryResult:
        cutoff = min(end, as_of_session) if as_of_session is not None else end
        result = self.get_history(identifier, start, cutoff)
        if result.audit.quality["stale_sessions"] or result.audit.quality["status"] != "pass":
            raise HistoryUnavailable("研究历史未通过完整性门禁；请查看质量报告，不填补缺口", result.attempts)
        result.audit.rows = result.audit.complete_frame()
        return result

    def recent_history(self, identifier: str) -> HistoryResult:
        instrument = get_instrument(identifier)
        end = utc_timestamp(self._clock()).tz_convert(instrument.exchange_timezone).date()
        start = (pd.Timestamp(end) - pd.DateOffset(years=min(2, self.config.max_years))).date()
        return self.get_history(identifier, start, end)


@lru_cache(maxsize=2)
def get_history_service(config: HistoryConfig) -> HistoryService:
    if config.persistence_enabled:
        from quantagent.research.history_repository import HistoryRepository
        from quantagent.research.migrations import schema_ready

        repository = HistoryRepository()
        try:
            if not schema_ready(repository):
                raise HistoryUnavailable("history_schema_not_ready：请先验证并执行显式迁移")
        except HistoryUnavailable:
            raise
        except Exception as exc:
            raise HistoryUnavailable("history_schema_unavailable：持久化尚未就绪，无自动DDL") from exc
        return HistoryService(config=config, repository=repository)
    return HistoryService(config=config)
