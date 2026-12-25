from __future__ import annotations

import argparse
import hashlib
import io
import json
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import requests
from dotenv import load_dotenv

from quantagent.research.config import HistoryConfig
from quantagent.research.data_quality import audit_history
from quantagent.research.providers import ProviderHistory
from quantagent.research.study_store import StudyRepository
from quantagent.research.trading_calendar import NasdaqTradingCalendar


def write_json(path, value):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, default=str, allow_nan=False)


def capture(directory, name, url):
    evidence = {"url": url, "requested_at": datetime.now(timezone.utc).isoformat()}
    try:
        response = requests.get(url, headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json,text/html,*/*"}, timeout=(4, 12))
        path = directory / f"{name}.response"
        with path.open("xb") as stream:
            stream.write(response.content)
        evidence.update(status_code=response.status_code, final_url=response.url,
                        sha256=hashlib.sha256(response.content).hexdigest(), file=path.name,
                        content_type=response.headers.get("Content-Type"), bytes=len(response.content),
                        status="received_pending_semantic_audit" if response.ok else "http_error")
        return evidence, response.content if response.ok else None
    except requests.RequestException as error:
        evidence.update(status="unavailable", error_class=type(error).__name__)
        return evidence, None


def main():
    parser = argparse.ArgumentParser(description="Read-only NDX extension audit; never writes database or approves a new provider")
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--batch-id", default=None)
    parser.add_argument("--network", action="store_true")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    load_dotenv(Path(__file__).resolve().parents[1] / ".env", override=False)
    repository = StudyRepository()
    history = repository.load(args.batch_id or repository.best_batch())
    snapshot = history.provider_snapshots[0]
    raw = pd.read_csv(io.StringIO(snapshot["raw_csv"]))
    raw_dates = pd.to_datetime(raw["date"])
    cutoff = datetime.fromisoformat(snapshot["fetched_at"])
    calendar = NasdaqTradingCalendar()
    report = {"audit_version": "ndx-extension-audit-v1", "computed_at": datetime.now(timezone.utc).isoformat(),
              "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
              "parent_batch_id": history.provenance["batch_id"], "parent_data_hash": history.provenance["data_hash"],
              "source_refs": history.provenance["source_refs"], "calendar": calendar.metadata(),
              "formal_batch_quality": history.audit.quality,
              "raw_range": {"rows": len(raw), "first": str(raw_dates.min().date()), "last": str(raw_dates.max().date())},
              "audits": {}, "network": {}, "promotion": "not_approved_no_database_changes"}
    for years in (5, 10):
        end = raw_dates.max().date()
        start = (pd.Timestamp(end) - pd.DateOffset(years=years)).date()
        candidate = ProviderHistory("sina", ".NDX", start, end, cutoff, raw)
        audit = audit_history(candidate, history.instrument, start, end, calendar, HistoryConfig(enabled=True), cutoff)
        report["audits"][str(years)] = {"start": str(start), "end": str(end), "quality": audit.quality}
    around = raw.loc[raw_dates.between("2019-11-04", "2019-11-12")]
    report["gap_in_archived_raw"] = json.loads(around.to_json(orient="records"))
    if args.network:
        for name, url in (
            ("sina_ndx", "https://finance.sina.com.cn/staticdata/us/.NDX"),
            ("nasdaq_gap", "https://api.nasdaq.com/api/quote/NDX/historical?assetclass=index&fromdate=2019-11-04&todate=2019-11-12&limit=10"),
            ("nasdaq_calendar", "https://www.nasdaq.com/market-activity/stock-market-holiday-schedule"),
            ("nasdaq_methodology", "https://indexes.nasdaq.com/docs/Methodology_NDX.pdf"),
        ):
            evidence, body = capture(args.output, name, url)
            report["network"][name] = evidence
            if name == "sina_ndx" and body is not None:
                try:
                    import akshare as ak
                    import py_mini_racer

                    decoder = ak.index_us_daily_sina.__globals__["zh_js_decode"]
                    runtime = py_mini_racer.MiniRacer()
                    runtime.eval(decoder)
                    decoded = pd.DataFrame(runtime.call("d", body.decode().split("=")[1].split(";")[0].replace('"', "")))
                    decoded["date"] = pd.to_datetime(decoded["date"], utc=True).dt.tz_localize(None).dt.normalize()
                    with (args.output / "sina_decoded.csv").open("x", encoding="utf-8", newline="") as stream:
                        decoded.to_csv(stream, index=False)
                    evidence["decoder_sha256"] = hashlib.sha256(decoder.encode()).hexdigest()
                    evidence["decoded_rows"] = len(decoded)
                    evidence["range"] = [str(decoded.date.min().date()), str(decoded.date.max().date())]
                    evidence["gap_rows"] = json.loads(decoded.loc[decoded.date.between("2019-11-04", "2019-11-12")].to_json(orient="records", date_format="iso"))
                    evidence["missing_2019_11_08"] = not decoded.date.eq(pd.Timestamp("2019-11-08")).any()
                    old = raw.assign(date=raw_dates).set_index("date")["close"].astype(float)
                    new = decoded.set_index("date")["close"].astype(float)
                    common = old.index.intersection(new.index)
                    evidence["archive_comparison"] = {"common_rows": len(common), "max_absolute_close_difference": float((old.loc[common] - new.loc[common]).abs().max()), "new_dates": [str(day.date()) for day in new.index.difference(old.index)]}
                except Exception as error:
                    evidence["decode_status"] = type(error).__name__
    write_json(args.output / "audit.json", report)
    print(json.dumps({"output": str(args.output), "parent_batch_id": report["parent_batch_id"],
                      "audits": {key: {"status": value["quality"]["status"], "sessions": value["quality"]["complete_valid_sessions"], "missing": value["quality"]["missing_sessions"]} for key, value in report["audits"].items()},
                      "network": report["network"]}, ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()
