from __future__ import annotations

import hashlib
import json
import math
import os
from dataclasses import asdict, dataclass
from typing import Mapping


@dataclass(frozen=True)
class HistoryConfig:
    enabled: bool = False
    persistence_enabled: bool = False
    provider_order: tuple[str, ...] = ("sina", "yahoo")
    cache_ttl_seconds: int = 1800
    failure_cooldown_seconds: int = 60
    close_buffer_minutes: int = 15
    max_years: int = 10
    audit_years: int = 5
    warmup_sessions: int = 250
    outlier_return_abs_pct: float = 25.0
    cross_source_close_tolerance_pct: float = 0.5
    repeated_close_sessions: int = 5
    request_timeout_seconds: int = 15

    def __post_init__(self) -> None:
        if not isinstance(self.enabled, bool) or not isinstance(self.persistence_enabled, bool):
            raise ValueError("功能与持久化开关必须是布尔值")
        if not self.provider_order or len(set(self.provider_order)) != len(self.provider_order):
            raise ValueError("数据源顺序不得为空或重复")
        if any(provider not in {"sina", "yahoo"} for provider in self.provider_order):
            raise ValueError("数据源仅支持 sina、yahoo")
        for name in ("cache_ttl_seconds", "failure_cooldown_seconds", "max_years", "audit_years", "warmup_sessions", "request_timeout_seconds"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
                raise ValueError(f"{name} 必须是正整数")
        if self.max_years > 30 or self.audit_years > self.max_years:
            raise ValueError("审计年数不得超过区间上限，上限不得超过30年")
        if not isinstance(self.close_buffer_minutes, int) or isinstance(self.close_buffer_minutes, bool) or not 0 <= self.close_buffer_minutes <= 1440:
            raise ValueError("close_buffer_minutes 必须在0至1440之间")
        if not isinstance(self.repeated_close_sessions, int) or isinstance(self.repeated_close_sessions, bool) or self.repeated_close_sessions < 2:
            raise ValueError("repeated_close_sessions 必须至少为2")
        for name in ("outlier_return_abs_pct", "cross_source_close_tolerance_pct"):
            value = getattr(self, name)
            if isinstance(value, bool) or not math.isfinite(value) or value <= 0:
                raise ValueError(f"{name} 必须是正有限数值")

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> "HistoryConfig":
        values = os.environ if environ is None else environ
        enabled = values.get("RESEARCH_V2_ENABLED", "false").strip().lower()
        if enabled not in {"true", "false", "1", "0"}:
            raise ValueError("RESEARCH_V2_ENABLED 必须是true/false/1/0")
        kwargs = {"enabled": enabled in {"true", "1"}}
        persistence = values.get("RESEARCH_HISTORY_PERSISTENCE_ENABLED", "false").strip().lower()
        if persistence not in {"true", "false", "1", "0"}:
            raise ValueError("RESEARCH_HISTORY_PERSISTENCE_ENABLED 必须是true/false/1/0")
        kwargs["persistence_enabled"] = persistence in {"true", "1"}
        order = values.get("RESEARCH_HISTORY_PROVIDERS", "sina,yahoo")
        kwargs["provider_order"] = tuple(provider.strip().lower() for provider in order.split(","))
        for field_name in (
            "cache_ttl_seconds", "failure_cooldown_seconds", "close_buffer_minutes", "max_years",
            "audit_years", "warmup_sessions", "repeated_close_sessions", "request_timeout_seconds",
        ):
            key = f"RESEARCH_HISTORY_{field_name.upper()}"
            if key in values:
                kwargs[field_name] = int(values[key])
        for field_name in ("outlier_return_abs_pct", "cross_source_close_tolerance_pct"):
            key = f"RESEARCH_HISTORY_{field_name.upper()}"
            if key in values:
                kwargs[field_name] = float(values[key])
        return cls(**kwargs)

    def as_dict(self) -> dict:
        return asdict(self)

    @property
    def config_hash(self) -> str:
        payload = json.dumps(self.as_dict(), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()
