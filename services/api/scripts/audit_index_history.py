from __future__ import annotations

import argparse
import json
from dataclasses import replace
from datetime import datetime, timezone

import pandas as pd

from quantagent.research.config import HistoryConfig
from quantagent.research.history import HistoryService, HistoryUnavailable
from quantagent.research.instruments import get_instrument


def main() -> int:
    parser = argparse.ArgumentParser(description="Read-only real index history audit; no SQL, AI or synthetic fallback.")
    parser.add_argument("--symbol", choices=["^NDX", "^IXIC"], default="^NDX")
    parser.add_argument("--cross-check", action="store_true")
    args = parser.parse_args()
    config = replace(HistoryConfig.from_env(), enabled=True)
    reader = HistoryService(config=config)
    instrument = get_instrument(args.symbol)
    now = datetime.now(timezone.utc)
    end = pd.Timestamp(now).tz_convert(instrument.exchange_timezone).date()
    audit_start = (pd.Timestamp(end) - pd.DateOffset(years=config.audit_years)).date()
    warmup_schedule = reader.calendar.schedule(instrument, (pd.Timestamp(audit_start) - pd.DateOffset(years=2)).date(), audit_start)
    previous = warmup_schedule.index[warmup_schedule.index < pd.Timestamp(audit_start)]
    if len(previous) < config.warmup_sessions:
        raise ValueError("审计预热历史区间不足")
    start = previous[-config.warmup_sessions].date()
    try:
        result = reader.get_history(args.symbol, start, end, cross_check=args.cross_check)
    except HistoryUnavailable as exc:
        print(json.dumps({"status": "unavailable", "error": str(exc), "attempts": exc.attempts}, ensure_ascii=True, indent=2))
        return 2
    payload = result.as_dict()
    payload.pop("bars")
    payload["audit_window"] = {"start": audit_start.isoformat(), "end": end.isoformat(), "warmup_requested": config.warmup_sessions}
    payload["recent_complete_bars"] = result.as_dict()["bars"][-3:]
    print(json.dumps(payload, ensure_ascii=True, indent=2, allow_nan=False))
    return 0 if result.audit.quality["status"] == "pass" else 2


if __name__ == "__main__":
    raise SystemExit(main())
