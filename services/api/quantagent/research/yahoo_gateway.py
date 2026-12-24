from __future__ import annotations

from collections import OrderedDict, deque
import copy
from datetime import datetime, timezone
import hashlib
import json
import logging
import threading
import time
import uuid

import pandas as pd


class YahooRequestError(RuntimeError):
    def __init__(self, category: str):
        self.category = category
        super().__init__(f"Yahoo request unavailable: {category}")


class LibraryErrorCapture(logging.Handler):
    def __init__(self):
        super().__init__(logging.ERROR)
        self.thread_id = threading.get_ident()
        self.categories = set()

    def emit(self, record):
        if record.thread != self.thread_id:
            return
        message = record.getMessage()
        for token, category in (("YFRateLimitError", "http_429"), ("YFPricesMissingError", "prices_missing"),
                                ("YFTzMissingError", "timezone_missing"), ("TimeoutError", "timeout"),
                                ("SSLError", "tls"), ("NameResolutionError", "dns")):
            if token in message:
                self.categories.add(category)


def failure_category(error: Exception) -> str:
    response = getattr(error, "response", None)
    status = getattr(response, "status_code", None)
    if status in (401, 403, 429):
        return f"http_{status}"
    if isinstance(status, int) and status >= 500:
        return "http_5xx"
    name = type(error).__name__.lower()
    if "ratelimit" in name:
        return "http_429"
    if "timeout" in name:
        return "timeout"
    if "ssl" in name or "certificate" in name:
        return "tls"
    if "nameresolution" in name or "dns" in name:
        return "dns"
    return "unknown"


class YahooGateway:
    def __init__(self, *, clock=time.monotonic, sleep=time.sleep, minimum_interval=0.5, queue_timeout=5.0):
        self.clock, self.sleep = clock, sleep
        self.minimum_interval, self.queue_timeout = minimum_interval, queue_timeout
        self.gate = threading.Lock()
        self.state_lock = threading.Lock()
        self.cache = OrderedDict()
        self.failures = {}
        self.events = deque(maxlen=200)
        self.next_request_at = 0.0
        self.blocked_until = 0.0
        self.transient_failures = 0

    def download_one(self, symbol, params, consumer, fetcher):
        request_params = {**params, "tickers": symbol, "threads": False}
        request_params.pop("group_by", None)
        key = hashlib.sha256(json.dumps(request_params, sort_keys=True, default=str).encode()).hexdigest()
        if not self.gate.acquire(timeout=self.queue_timeout):
            raise YahooRequestError("local_queue_timeout")
        event = {"request_id": uuid.uuid4().hex, "consumer": consumer, "symbol": symbol, "category": "unknown",
                 "started_at": datetime.now(timezone.utc).isoformat(), "attempt": 1,
                 "client": "yfinance_managed_session", "params_hash": key, "http_status": None,
                 "note": "one library call may include cookie/crumb traffic; no transport-level rate guarantee"}
        started = self.clock()
        try:
            self.failures = {name: value for name, value in self.failures.items() if value[0] > started}
            cached = self.cache.get(key)
            if cached and cached[0] > started:
                event["category"] = "cache_hit"
                return cached[1].copy(deep=True)
            if self.blocked_until > started:
                raise YahooRequestError("provider_cooldown")
            failure = self.failures.get(key)
            if failure and failure[0] > started:
                raise YahooRequestError("request_cooldown_" + failure[1])
            delay = self.next_request_at - self.clock()
            if delay > 0:
                self.sleep(delay)
            self.next_request_at = self.clock() + self.minimum_interval
            logger = logging.getLogger("yfinance")
            capture = LibraryErrorCapture()
            logger.addHandler(capture)
            try:
                frame = fetcher(**request_params)
            except Exception as exc:
                category = failure_category(exc)
                self.failures[key] = (self.clock() + 60, category)
                if category == "http_429":
                    self.blocked_until = self.clock() + 60
                elif category in {"timeout", "http_5xx", "dns", "tls"}:
                    self.transient_failures += 1
                    if self.transient_failures >= 3:
                        self.blocked_until = self.clock() + 60
                raise YahooRequestError(category) from None
            finally:
                logger.removeHandler(capture)
                event["library_reported_categories"] = sorted(capture.categories)
            if frame is None or frame.empty or not frame.notna().any().any():
                category = "http_429" if "http_429" in capture.categories else "empty_data"
                self.failures[key] = (self.clock() + 60, category)
                if category == "http_429":
                    self.blocked_until = self.clock() + 60
                    event["classification_evidence"] = "yfinance_reported_YFRateLimitError_not_direct_http_capture"
                raise YahooRequestError(category)
            if isinstance(frame.columns, pd.MultiIndex):
                levels = [index for index in range(frame.columns.nlevels) if symbol in frame.columns.get_level_values(index)]
                if len(levels) != 1:
                    self.failures[key] = (self.clock() + 60, "mapping_error")
                    raise YahooRequestError("mapping_error")
                frame = frame.xs(symbol, axis=1, level=levels[0]).copy()
            self.cache[key] = (self.clock() + 300, frame.copy(deep=True))
            self.cache.move_to_end(key)
            self.failures.pop(key, None)
            self.transient_failures = 0
            while len(self.cache) > 128:
                self.cache.popitem(last=False)
            event.update(category="received_pending_quality_audit", rows=len(frame))
            return frame.copy(deep=True)
        except YahooRequestError as exc:
            event["category"] = exc.category
            raise
        finally:
            event["elapsed_seconds"] = round(self.clock() - started, 4)
            with self.state_lock:
                self.events.append(event)
            self.gate.release()

    def download(self, *, consumer, fetcher=None, **params):
        if fetcher is None:
            import yfinance as yf

            fetcher = yf.download
        symbols = params.pop("tickers")
        symbols = [symbols] if isinstance(symbols, str) else list(symbols)
        symbols = list(dict.fromkeys(symbols))
        group_by = params.get("group_by", "column")
        frames = {}
        for symbol in symbols:
            try:
                frames[symbol] = self.download_one(symbol, params, consumer, fetcher)
            except YahooRequestError:
                if len(symbols) == 1:
                    raise
        if not frames:
            return pd.DataFrame()
        if len(symbols) == 1:
            return next(iter(frames.values()))
        combined = pd.concat(frames, axis=1)
        return combined if group_by == "ticker" else combined.swaplevel(0, 1, axis=1)

    def diagnostics(self):
        with self.state_lock:
            events = copy.deepcopy(list(self.events))
        return {"scope": "current_process_recent_200_library_calls_not_all_http_requests", "max_concurrent_library_calls": 1,
                "minimum_library_call_interval_seconds": self.minimum_interval, "additional_application_retries": 0,
                "cache_ttl_seconds": 300, "failure_cooldown_seconds": 60,
                "global_cooldown": self.clock() < self.blocked_until, "events": events,
                "transient_failure_breaker_threshold": 3,
                "limitations": ["yfinance may suppress underlying exceptions into empty frames", "cookie/crumb remains library-managed", "timeout cannot forcibly terminate a blocked native call"]}


yahoo_gateway = YahooGateway()
