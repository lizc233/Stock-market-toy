from __future__ import annotations

from collections import OrderedDict, deque
from concurrent.futures import ThreadPoolExecutor
import copy
from dataclasses import dataclass
from datetime import datetime, timezone
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import threading
import time
import uuid

import pandas as pd

from quantagent.research.analysis_config import AnalysisConfig
from quantagent.research.analysis_repository import AnalysisRepository
from quantagent.research.config import HistoryConfig
from quantagent.research.data_quality import QUALITY_VERSION
from quantagent.research.dimensions import algorithm_manifest, calculate_dimensions
from quantagent.research.history import get_history_service, HistoryUnavailable
from quantagent.research.instruments import get_instrument
from quantagent.research.trading_calendar import NasdaqTradingCalendar


@dataclass(frozen=True)
class AnalysisRuntimeConfig:
    enabled: bool = False
    cache_seconds: int = 3600
    failure_seconds: int = 60
    deadline_seconds: int = 300

    @classmethod
    def from_env(cls):
        value = os.getenv("RESEARCH_ANALYSIS_ENABLED", "false").strip().lower()
        if value not in {"true", "false", "1", "0"}:
            raise ValueError("invalid_analysis_feature_flag")
        return cls(enabled=value in {"true", "1"})


class AnalysisBusy(RuntimeError):
    def __init__(self, run_id):
        self.run_id = run_id


class AnalysisExpired(LookupError):
    pass


class AnalysisService:
    def __init__(self, reader, *, repository=None, runtime=None, calculation=None, clock=None, monotonic=time.monotonic, executor=None):
        self.reader = reader
        self.repository = repository
        self.runtime = runtime or AnalysisRuntimeConfig(enabled=True)
        self.calculation = calculation or AnalysisConfig()
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.monotonic = monotonic
        self.executor = executor or ThreadPoolExecutor(max_workers=1, thread_name_prefix="market-analysis")
        self.calendar = getattr(reader, "calendar", None) or NasdaqTradingCalendar()
        self.session_id = uuid.uuid4().hex[:8]
        self.lock = threading.RLock()
        self.runs = OrderedDict()
        self.expired = deque(maxlen=64)
        self.active = None
        self.cache = OrderedDict()
        self.last_result = None

    def target(self):
        target = self.calendar.latest_complete_session(get_instrument("^NDX"), self.clock(), self.reader.config.close_buffer_minutes)
        if target is None:
            raise ValueError("no_complete_market_session")
        return target

    def context(self, include_breadth):
        target = self.target()
        manifest = algorithm_manifest()
        identity = {"target": target.isoformat(), "algorithms": manifest, "calculation": self.calculation.config_hash,
                    "history": self.reader.config.config_hash, "quality_version": QUALITY_VERSION,
                    "calendar": self.calendar.metadata(), "include_breadth": include_breadth,
                    "orchestration": "analysis-service-v1"}
        key = hashlib.sha256(json.dumps(identity, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        algorithm_hash = hashlib.sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()
        return target, key, algorithm_hash

    def decorate(self, payload, *, cached=False, origin="memory"):
        result = copy.deepcopy(payload)
        result.update(cached=cached, cache_origin=origin, is_current_target=result["metadata"]["as_of_trade_date"] == self.target().isoformat())
        return result

    def fresh(self, payload):
        ttl = self.runtime.failure_seconds if payload["status"] == "unavailable" else self.runtime.cache_seconds
        times = [payload["metadata"]["computed_at"]] + [reference["fetched_at"] for reference in payload["input_provenance"].get("source_refs", [])]
        return all(0 <= (pd.Timestamp(self.clock()) - pd.Timestamp(value)).total_seconds() < min(ttl, self.reader.config.cache_ttl_seconds) for value in times)

    def start(self, include_breadth=False):
        target, key, algorithm_hash = self.context(include_breadth)
        with self.lock:
            cached = self.cache.get(key)
            if cached and cached[0] > self.monotonic() and self.fresh(cached[1]):
                return {"snapshot": self.decorate(cached[1], cached=True)}, 200
            if self.active:
                run = self.runs[self.active]
                if run["request_hash"] == key:
                    return self.progress(run["run_id"]), 202
                raise AnalysisBusy(self.active)
            if self.repository is not None:
                stored = self.repository.latest_analysis(key)
                if stored and self.fresh(stored):
                    self.cache[key] = (self.monotonic() + self.runtime.cache_seconds, stored)
                    self.last_result = stored
                    return {"snapshot": self.decorate(stored, cached=True, origin="mysql")}, 200
            for run in reversed(self.runs.values()):
                if run["request_hash"] == key and run["status"] == "failed" and self.monotonic() - run["finished_monotonic"] < self.runtime.failure_seconds:
                    return self.progress(run["run_id"]), 202
            run_id = self.session_id + "-" + uuid.uuid4().hex
            self.runs[run_id] = {"run_id": run_id, "request_hash": key, "status": "queued", "stage": "queued",
                                 "as_of_trade_date": target.isoformat(), "completed": 0, "total": 1,
                                 "analysis_id": None, "include_breadth": include_breadth}
            self.active = run_id
            while len(self.runs) > 32:
                old, _ = self.runs.popitem(last=False)
                self.expired.append(old)
            try:
                self.executor.submit(self.compute, run_id, target, key, algorithm_hash, include_breadth)
            except Exception:
                self.active = None
                self.runs[run_id].update(status="failed", stage="scheduler", error={"code": "scheduler_unavailable", "message": "分析任务未能启动"}, finished_monotonic=self.monotonic())
                raise RuntimeError("analysis_scheduler_unavailable") from None
            return self.progress(run_id), 202

    def compute(self, run_id, target, key, expected_algorithm_hash, include_breadth):
        started = self.monotonic()
        try:
            with self.lock:
                self.runs[run_id].update(status="running", stage="index_history")
            start = (pd.Timestamp(target) - pd.DateOffset(years=min(2, self.reader.config.max_years))).date()
            history = self.reader.get_history("^NDX", start, target)
            with self.lock:
                self.runs[run_id].update(stage="dimensions", input_batch_id=history.provenance.get("batch_id"))
            payload = calculate_dimensions(history, target_date=target, config=self.calculation, computed_at=self.clock())
            payload["schema_version"] = "market-analysis-v1"
            payload["requested_dimensions"] = ["trend", "risk"] + (["breadth"] if include_breadth else [])
            payload["scope"] = "Independent Trend/Risk; full current Nasdaq100 breadth is not source-verified"
            if not include_breadth:
                payload["breadth"].update(status="not_requested", reasons=["not_requested_no_constituent_download"])
            elif payload["status"] == "available":
                payload["status"] = "partial"
            payload["breadth"]["algorithm_version"] = None
            payload["membership_snapshot_id"] = None
            payload["constituent_batch_id"] = None
            payload["request_hash"] = key
            payload["algorithm_hash"] = expected_algorithm_hash
            root = Path(__file__).parent
            payload["algorithm_sources"] = {name: (root / name).read_bytes().decode() for name in payload["metadata"]["algorithm_manifest"]["source_sha256"]}
            AnalysisRepository.validate_sources(payload)
            actual_hash = hashlib.sha256(json.dumps(payload["metadata"]["algorithm_manifest"], sort_keys=True).encode()).hexdigest()
            if actual_hash != expected_algorithm_hash:
                raise ValueError("algorithm_changed_during_run")
            if self.monotonic() - started > self.runtime.deadline_seconds:
                raise TimeoutError("analysis_deadline_exceeded")
            if self.repository is not None:
                with self.lock:
                    self.runs[run_id]["stage"] = "archive"
                payload = self.repository.save_analysis(payload, key, expected_algorithm_hash)
            else:
                payload["persistence_status"] = "memory_only"
            with self.lock:
                ttl = self.runtime.failure_seconds if payload["status"] == "unavailable" else self.runtime.cache_seconds
                self.cache[key] = (self.monotonic() + ttl, copy.deepcopy(payload))
                while len(self.cache) > 8:
                    self.cache.popitem(last=False)
                self.last_result = copy.deepcopy(payload)
                self.runs[run_id].update(status="succeeded" if payload["status"] == "available" else "partial", stage="done", completed=1,
                                         analysis_id=payload["analysis_id"], snapshot=payload, finished_monotonic=self.monotonic())
        except Exception as exc:
            error = {"code": "history_unavailable" if isinstance(exc, HistoryUnavailable) else "analysis_deadline" if isinstance(exc, TimeoutError) else "analysis_or_storage_failed",
                     "message": "行情、计算或归档未完成；未返回分析成功", "error_type": type(exc).__name__}
            if isinstance(exc, HistoryUnavailable):
                error["failure_batch_id"] = exc.failure_batch_id
                error["attempts"] = [{field: attempt[field] for field in ("source", "status", "error_type") if field in attempt} for attempt in exc.attempts]
            with self.lock:
                self.runs[run_id].update(status="failed", error=error, finished_monotonic=self.monotonic())
        finally:
            with self.lock:
                self.active = None

    def progress(self, run_id):
        with self.lock:
            if run_id in self.runs:
                result = copy.deepcopy(self.runs[run_id])
                result.pop("finished_monotonic", None)
                if "snapshot" in result:
                    result["snapshot"] = self.decorate(result["snapshot"])
                return result
            if run_id in self.expired or not run_id.startswith(self.session_id + "-"):
                raise AnalysisExpired("run_expired_or_service_restarted")
        raise LookupError("run_not_found")

    def latest(self):
        with self.lock:
            payload = copy.deepcopy(self.last_result)
        if payload is None and self.repository is not None:
            payload = self.repository.latest_for_symbol()
        if payload is None:
            raise LookupError("analysis_not_found")
        return self.decorate(payload, cached=True, origin="latest_snapshot")

    def close(self):
        if hasattr(self.executor, "shutdown"):
            self.executor.shutdown(wait=False, cancel_futures=True)


@lru_cache(maxsize=4)
def get_analysis_service(runtime: AnalysisRuntimeConfig, history_config: HistoryConfig):
    repository = AnalysisRepository() if history_config.persistence_enabled else None
    if repository is not None and not repository.ready():
        raise RuntimeError("analysis_schema_not_ready")
    return AnalysisService(get_history_service(history_config), repository=repository, runtime=runtime)
