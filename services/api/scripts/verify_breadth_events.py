from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from urllib.parse import urlencode

from bs4 import BeautifulSoup
import pandas as pd

from verify_breadth_sources import capture_get


def main() -> None:
    parser = argparse.ArgumentParser(description="B2 bounded event verification: saved three-symbol evidence, two issuer pages, one Nasdaq window, one Yahoo chart; no bulk download")
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--additional-samples", action="store_true")
    parser.add_argument("--close-definition-check", action="store_true")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    if any(args.output.iterdir()):
        parser.error("Choose an empty output directory to preserve existing evidence")
    report = {"stage": "B2_limited_event_verification", "started_at": datetime.now(timezone.utc).isoformat(),
              "full_constituent_download": False, "yahoo_validation": "not_verified", "input_manifest": {}, "events": {}, "requests": {}}
    windows = {"NVDA": [("2021-07-19", "2021-07-20"), ("2024-06-07", "2024-06-10")],
               "AAPL": [("2020-08-28", "2020-08-31")], "GOOG": [("2022-07-15", "2022-07-18")]}
    for symbol, pairs in windows.items():
        raw_path, factors_path = args.input / f"sina_{symbol}_decoded.csv", args.input / f"sina_{symbol}_factors.csv"
        for path in (raw_path, factors_path):
            report["input_manifest"][path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
        raw = pd.read_csv(raw_path)
        raw["date"] = raw["date"].str[:10]
        factors = pd.read_csv(factors_path).sort_values("d")
        changes = factors.loc[factors.f.ne(factors.f.shift(1)), ["d", "f", "c"]].to_dict("records")
        samples = []
        for before, after in pairs:
            before_factor = factors.loc[factors.d.le(before)].iloc[-1]
            after_factor = factors.loc[factors.d.le(after)].iloc[-1]
            before_close = float(raw.loc[raw.date.eq(before), "close"].iloc[0])
            after_close = float(raw.loc[raw.date.eq(after), "close"].iloc[0])
            samples.append({"before": before, "after": after, "close_before": before_close, "close_after": after_close,
                            "factor_before": float(before_factor.f), "factor_after": float(after_factor.f),
                            "factor_ratio": float(after_factor.f / before_factor.f),
                            "raw_change_pct": (after_close / before_close - 1) * 100,
                            "factor_only_change_pct": (after_close * after_factor.f / (before_close * before_factor.f) - 1) * 100})
        report["events"][symbol] = {"factor_changes": changes, "samples": samples, "approval": "observation_only"}
    documents = {
        "apple_2020_split": ("https://www.apple.com/newsroom/2020/07/apple-reports-third-quarter-results/", ("four-for-one", "August 31")),
        "nvidia_2021_split": ("https://nvidianews.nvidia.com/news/nvidia-announces-four-for-one-stock-split-pending-stockholder-approval-at-annual-meeting-set-for-june-3", ("four-for-one", "July 20")),
    }
    if args.additional_samples or args.close_definition_check:
        documents = {}
    for name, (url, terms) in documents.items():
        evidence, body = capture_get(args.output, name + ".html", url)
        if body:
            page_text = BeautifulSoup(body, "html.parser").get_text(" ", strip=True)
            evidence["snippets"] = []
            for term in terms:
                position = page_text.lower().find(term.lower())
                if position >= 0:
                    evidence["snippets"].append(page_text[max(0, position - 100):position + 350])
        report["requests"][name] = evidence
    params = {"assetclass": "stocks", "fromdate": "2026-11-19" if args.additional_samples else "11/19/2026",
              "todate": "2026-11-24" if args.additional_samples else "11/24/2026", "limit": 10}
    if args.close_definition_check:
        params.update(fromdate="2026-11-26", todate="2026-11-30", limit=3)
    url = "https://api.nasdaq.com/api/quote/NVDA/historical?" + urlencode(params)
    evidence, body = capture_get(args.output, "nasdaq_nvda_november.json", url)
    if body:
        try:
            payload = json.loads(body)
            evidence["rows"] = ((payload.get("data") or {}).get("tradesTable") or {}).get("rows")
            evidence["provider_status"] = payload.get("status")
        except ValueError:
            evidence["payload_status"] = "not_json"
    report["requests"]["nasdaq_nvda_november"] = evidence
    params = {"period1": int(pd.Timestamp("2024-05-01", tz="America/New_York").timestamp()),
              "period2": int((pd.Timestamp.now(tz="America/New_York").normalize() + pd.Timedelta(days=1)).timestamp()),
              "interval": "1d", "events": "div,splits"}
    for symbol in (() if args.close_definition_check else ("AAPL", "GOOG") if args.additional_samples else ("NVDA",)):
        name = f"yahoo_{symbol.lower()}_chart"
        evidence, body = capture_get(args.output, name + ".json", f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?" + urlencode(params))
        if body:
            try:
                chart = json.loads(body).get("chart") or {}
                result = (chart.get("result") or [None])[0]
                evidence["data_points"] = len((result or {}).get("timestamp") or [])
                evidence["chart_error"] = chart.get("error")
            except ValueError:
                evidence["payload_status"] = "not_json"
        report["requests"][name] = evidence
    report["finished_at"] = datetime.now(timezone.utc).isoformat()
    report["decision"] = "manual_review_required_no_automatic_source_approval"
    report["artifact_manifest"] = {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in args.output.iterdir() if path.is_file()}
    (args.output / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
