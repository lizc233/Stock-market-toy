from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys

from quantagent.research.yahoo_gateway import YahooRequestError, yahoo_gateway


def main() -> int:
    parser = argparse.ArgumentParser(description="One bounded real Yahoo NVDA historical sample; no database, AI, or breadth approval")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Choose a new evidence path; existing reports are never overwritten")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    if not args.worker:
        try:
            process = subprocess.run([sys.executable, str(Path(__file__).resolve()), "--output", str(args.output.resolve()), "--worker"],
                                     capture_output=True, timeout=90)
            if args.output.exists():
                print(args.output.read_text(encoding="utf-8"))
                return process.returncode
            result = {"status": "worker_failed", "exit_code": process.returncode, "real_data_verified": False}
        except subprocess.TimeoutExpired:
            result = {"status": "worker_terminated_after_90_seconds", "real_data_verified": False,
                      "note": "Standalone probe child terminated; this is not production task hard cancellation"}
    else:
        result = {"started_at": datetime.now(timezone.utc).isoformat(), "symbol": "NVDA", "requested_range": ["2024-06-01", "2024-06-13"],
                  "scope": "one historical sample only; index adapter and full breadth remain unverified"}
        try:
            frame = yahoo_gateway.download(consumer="one_sample_diagnostic", tickers="NVDA", start="2024-06-01", end="2024-06-13",
                                           auto_adjust=False, actions=True, repair=False, keepna=True, rounding=False,
                                           progress=False, interval="1d", timeout=10, threads=False)
            result.update(status="received_pending_independent_quality_audit", rows=len(frame), real_data_verified=False,
                          raw_csv=frame.to_csv(), columns=[str(column) for column in frame.columns])
        except YahooRequestError as exc:
            result.update(status="unavailable", category=exc.category, real_data_verified=False)
        result["diagnostics"] = yahoo_gateway.diagnostics()
        result["finished_at"] = datetime.now(timezone.utc).isoformat()
    with args.output.open("x", encoding="utf-8") as stream:
        stream.write(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
