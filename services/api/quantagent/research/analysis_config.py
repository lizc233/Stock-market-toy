from __future__ import annotations

from dataclasses import asdict, dataclass
import hashlib
import json
import math


@dataclass(frozen=True)
class AnalysisConfig:
    input_sessions: int = 250
    trend_weights: tuple[float, ...] = (0.45, 0.25, 0.15, 0.15)
    slope_scales_pct: tuple[float, ...] = (1.0, 0.5, 0.25)
    return_scales_pct: tuple[float, ...] = (3.0, 6.0, 12.0)
    risk_weights: tuple[float, ...] = (0.35, 0.35, 0.30)
    rsi_heat_floor: float = 60.0
    rsi_heat_range: float = 20.0
    deviation_heat_scale_pct: float = 8.0
    atr_floor_pct: float = 1.0
    atr_range_pct: float = 3.0
    volatility_floor_pct: float = 10.0
    volatility_range_pct: float = 30.0
    drawdown_scale_pct: float = 20.0

    def __post_init__(self) -> None:
        if type(self.input_sessions) is not int or self.input_sessions != 250:
            raise ValueError("indicators-v1 requires exactly 250 input sessions")
        for name, length in (("trend_weights", 4), ("risk_weights", 3), ("slope_scales_pct", 3), ("return_scales_pct", 3)):
            values = getattr(self, name)
            if not isinstance(values, tuple) or len(values) != length or any(isinstance(value, bool) or not math.isfinite(value) or value <= 0 for value in values):
                raise ValueError(f"invalid {name}")
            if name.endswith("weights") and not math.isclose(sum(values), 1.0, abs_tol=1e-12, rel_tol=0):
                raise ValueError(f"{name} must sum to one")
        for name in ("rsi_heat_floor", "rsi_heat_range", "deviation_heat_scale_pct", "atr_floor_pct", "atr_range_pct", "volatility_floor_pct", "volatility_range_pct", "drawdown_scale_pct"):
            value = getattr(self, name)
            if isinstance(value, bool) or not math.isfinite(value) or value <= 0:
                raise ValueError(f"invalid {name}")
        if self.rsi_heat_floor + self.rsi_heat_range > 100:
            raise ValueError("RSI saturation must be at most 100")

    def as_dict(self) -> dict:
        return {**asdict(self), "ma_periods": [20, 60, 120], "slope_sessions": 5,
                "return_periods": [5, 20, 60], "macd_periods": [12, 26, 9],
                "ema_seed": "first_period_sma", "rsi_period": 14, "atr_period": 14,
                "rsi_atr_method": "wilder_first_14_changes_sma_then_recursive",
                "volatility_periods": [20, 60], "volatility_ddof": 1,
                "annualization_sessions": 252, "drawdown_sessions": 120,
                "state_thresholds": {"low": 35, "high": 65}}

    @property
    def config_hash(self) -> str:
        return hashlib.sha256(json.dumps(self.as_dict(), sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()
