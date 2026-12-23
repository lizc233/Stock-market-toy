from __future__ import annotations

import argparse
from datetime import date
import hashlib
import json
from pathlib import Path

import pandas as pd

from analyze_index_dimensions import load_history_snapshot
from quantagent.research.breadth_analysis import calculate_current_breadth
from quantagent.research.constituent_history import prepare_sina_split_history
from quantagent.research.instruments import get_instrument
from quantagent.research.trading_calendar import NasdaqTradingCalendar


ANCHORS = {"b0": "c2bf7d055dca3bb9b993de16c0cf61479e913a8e5505efaf233bcabb6f5c1a89",
           "events": "5831a2f8592538fbde9c23877e0d1e6028b47e9e86e0ebc9295cf4d5363a4381",
           "additional": "046666597a50e69c1ad6cbe55def6e7d9a5a853c28e52ce4192a4bea7872b37b"}


def verified_report(directory: Path, expected: str) -> dict:
    body = (directory / "report.json").read_bytes()
    if hashlib.sha256(body).hexdigest() != expected:
        raise ValueError("source_report_hash_mismatch")
    report = json.loads(body)
    for name, digest in report["artifact_manifest"].items():
        if Path(name).name != name or hashlib.sha256((directory / name).read_bytes()).hexdigest() != digest:
            raise ValueError("source_artifact_hash_mismatch")
    return report


def yahoo_closes(body: dict, symbol: str) -> pd.Series:
    chart = body["chart"]
    if chart.get("error") or len(chart.get("result") or []) != 1:
        raise ValueError("yahoo_chart_error")
    result = chart["result"][0]
    if result["meta"]["symbol"] != symbol or result["meta"]["exchangeTimezoneName"] != "America/New_York":
        raise ValueError("yahoo_identity_or_timezone_mismatch")
    dates = pd.to_datetime(result["timestamp"], unit="s", utc=True).tz_convert("America/New_York").tz_localize(None).normalize()
    if dates.has_duplicates:
        raise ValueError("duplicate_yahoo_dates")
    return pd.Series(result["indicators"]["quote"][0]["close"], index=dates, dtype=float)


def main() -> None:
    parser = argparse.ArgumentParser(description="Offline B2 three-symbol validation against all 101 official members; never a complete market snapshot")
    parser.add_argument("--b0-dir", type=Path, required=True)
    parser.add_argument("--event-dir", type=Path, required=True)
    parser.add_argument("--additional-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Choose a new output path to preserve results")
    original = verified_report(args.b0_dir, ANCHORS["b0"])
    events = verified_report(args.event_dir, ANCHORS["events"])
    additional = verified_report(args.additional_dir, ANCHORS["additional"])
    members = original["source_checks"]["nasdaq_members"]["contract"]
    target = date.fromisoformat(original["target_trade_date"])
    axis = NasdaqTradingCalendar().schedule(get_instrument("^NDX"), date(2024, 5, 1), target).index
    records, comparisons, series = {}, {}, []
    for symbol in ("NVDA", "AAPL", "GOOG"):
        raw = pd.read_csv(args.b0_dir / f"sina_{symbol}_decoded.csv")
        factors = pd.read_csv(args.b0_dir / f"sina_{symbol}_factors.csv")
        provisional = prepare_sina_split_history(raw, factors, axis, symbol=symbol, target_date=target)
        directory = args.event_dir if symbol == "NVDA" else args.additional_dir
        report = events if symbol == "NVDA" else additional
        key = f"yahoo_{symbol.lower()}_chart"
        independent = yahoo_closes(json.loads((directory / f"{key}.json").read_text()), symbol).reindex(axis)
        common = provisional.closes.notna() & independent.notna() & independent.gt(0)
        errors = (provisional.closes[common] / independent[common] - 1).abs() * 100
        maximum = float(errors.max()) if len(errors) else None
        verified = len(errors) >= 252 and maximum is not None and maximum <= 0.01
        comparison = {"symbol": symbol, "compared_sessions": len(errors), "max_close_difference_pct": maximum,
                      "tolerance_pct": 0.01, "target_close_available": bool(pd.notna(independent.iloc[-1])),
                      "last_valid_yahoo_date": independent.last_valid_index().strftime("%Y-%m-%d") if independent.notna().any() else None,
                      "adjustment_basis_status": "sample_verified" if verified else "unverified",
                      "yahoo_current_status": "incomplete" if pd.isna(independent.iloc[-1]) else "sample_available"}
        comparison["largest_differences"] = [{"trade_date": day.strftime("%Y-%m-%d"), "sina_factor_only_close": float(provisional.closes.loc[day]),
                                              "yahoo_close": float(independent.loc[day]), "difference_pct": float(error)}
                                             for day, error in errors.nlargest(3).items()]
        evidence = {"status": "sample_verified" if verified else "unverified", "symbol": symbol,
                    "evidence_sha256": report["requests"][key]["sha256"], "comparison": comparison,
                    "primary_fetched_at": original["source_checks"][f"sina_{symbol}"]["quote_request"]["fetched_at"],
                    "scope": "three-symbol historical split-only semantics; not universal source approval or current Yahoo validation"}
        prepared = prepare_sina_split_history(raw, factors, axis, symbol=symbol, target_date=target, adjustment_evidence=evidence)
        records[symbol] = prepared.source_record
        comparisons[symbol] = comparison
        series.append(prepared.closes)
    membership = {"basis": "current_snapshot", "as_of_trade_date": target.isoformat(), "complete": members["complete"],
                  "reported_count": members["reported_count"], "source": "Nasdaq official current list",
                  "source_date": members["source_date"], "snapshot_id": None,
                  "source_sha256": original["source_checks"]["nasdaq_members"]["sha256"]}
    ndx = load_history_snapshot(args.b0_dir / "ndx_history.json", "0754bb3e04a0793b356cec58a17e0663d684ae19844b3f6d7d4165cbde84288b")
    result = calculate_current_breadth(pd.concat(series, axis=1), axis, members["symbols"], target_date=target,
                                      membership=membership, source_records=records, ndx_history=ndx)
    result["sample_validation"] = comparisons
    result["sample_scope"] = "Only three securities were loaded; total_count remains the full 101-member universe"
    result["source_report_anchors"] = ANCHORS
    result["yahoo_validation"] = "historical_samples_received_current_target_incomplete_index_adapter_not_verified"
    args.output.parent.mkdir(parents=True, exist_ok=True)
    for name in ("breadth_analysis.py", "constituent_history.py"):
        path = Path(__file__).resolve().parents[1] / "quantagent/research" / name
        body = path.read_bytes()
        archive = args.output.parent / f"{hashlib.sha256(body).hexdigest()}_{name}"
        if not archive.exists():
            with archive.open("xb") as stream:
                stream.write(body)
    with args.output.open("x", encoding="utf-8") as stream:
        stream.write(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
    print(json.dumps({"output": str(args.output), "score": result["score"], "status": result["status"],
                      "sample_validation": comparisons,
                      "coverage": {key: result["metrics"][key]["coverage_pct"] for key in ("ma20", "ma60", "ma120")}}, indent=2))


if __name__ == "__main__":
    main()
