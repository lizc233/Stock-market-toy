from __future__ import annotations

import argparse
from datetime import date
import hashlib
import json
from pathlib import Path

import pandas as pd

from quantagent.research.data_quality import AuditedHistory
from quantagent.research.dimensions import calculate_dimensions
from quantagent.research.history import HistoryResult
from quantagent.research.instruments import get_instrument
from quantagent.research.trading_calendar import NasdaqTradingCalendar


def load_history_snapshot(path: Path, expected_sha256: str) -> HistoryResult:
    body = path.read_bytes()
    digest = hashlib.sha256(body).hexdigest()
    if digest != expected_sha256:
        raise ValueError("input_snapshot_sha256_mismatch")
    payload = json.loads(body)
    instrument = get_instrument(payload["instrument"]["instrument_id"])
    if payload["instrument"] != instrument.as_dict():
        raise ValueError("instrument_metadata_changed_or_mismatched")
    calendar = NasdaqTradingCalendar()
    if payload["provenance"]["calendar"] != calendar.metadata() or payload["quality"]["calendar"] != calendar.metadata():
        raise ValueError("calendar_snapshot_version_mismatch")
    target = date.fromisoformat(payload["expected_trade_date"])
    start = date.fromisoformat(payload["requested_range"]["start"])
    sessions = calendar.schedule(instrument, start, target).index
    frame = pd.DataFrame(payload["bars"])
    frame["trade_date"] = pd.to_datetime(frame["trade_date"])
    frame["session_close_at"] = pd.to_datetime(frame["session_close_at"], utc=True)
    result = HistoryResult(instrument, AuditedHistory(frame, sessions, payload["quality"], payload["provenance"]["data_hash"]),
                           payload["provenance"], payload["attempts"], payload["cross_source"])
    return result


def analyze_snapshot(path: Path, expected_sha256: str) -> dict:
    result = load_history_snapshot(path, expected_sha256)
    output = calculate_dimensions(result, target_date=date.fromisoformat(result.audit.quality["expected_trade_date"]))
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    output["external_input_evidence"] = {"file": path.name, "sha256": digest, "mode": "offline_snapshot_no_network_or_database"}
    return output


def main() -> int:
    parser = argparse.ArgumentParser(description="B1 offline Trend/Risk only. No network, database, AI, or historical breadth.")
    parser.add_argument("--input-json", required=True, type=Path)
    parser.add_argument("--expected-sha256", required=True)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Output exists; choose a new path to preserve evidence")
    output = analyze_snapshot(args.input_json, args.expected_sha256)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    for name, digest in output["metadata"]["algorithm_manifest"]["source_sha256"].items():
        source = Path(__file__).resolve().parents[1] / "quantagent/research" / name
        source_body = source.read_bytes()
        if hashlib.sha256(source_body).hexdigest() != digest:
            raise ValueError("algorithm_changed_during_run")
        archive = args.output.parent / f"{digest}_{name}"
        if archive.exists() and archive.read_bytes() != source_body:
            raise ValueError("algorithm_archive_integrity_error")
        if not archive.exists():
            with archive.open("xb") as stream:
                stream.write(source_body)
    serialized = json.dumps(output, ensure_ascii=False, indent=2, allow_nan=False)
    with args.output.open("x", encoding="utf-8") as stream:
        stream.write(serialized)
    print(json.dumps({"output": str(args.output), "data_date": output["metadata"]["as_of_trade_date"],
                      "status": output["status"], "trend": output["trend"]["score"], "risk": output["risk"]["score"],
                      "breadth": output["breadth"]["status"], "persistence": output["persistence_status"]}, ensure_ascii=False))
    return 0 if output["status"] == "available" else 2


if __name__ == "__main__":
    raise SystemExit(main())
