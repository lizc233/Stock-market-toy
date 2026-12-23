from __future__ import annotations

import argparse
import ast
from datetime import datetime, timedelta, timezone
import hashlib
import inspect
import json
from pathlib import Path
import subprocess
import sys

import pandas as pd
import requests


SYMBOLS = ("NVDA", "AAPL", "GOOG")
MEMBERS_URL = "https://api.nasdaq.com/api/quote/list-type/nasdaq100"
SPLIT_URL = "https://nvidianews.nvidia.com/news/nvidia-announces-financial-results-for-first-quarter-fiscal-2025"
START = "2024-05-01"


def save_bytes(directory: Path, name: str, body: bytes) -> dict:
    path = directory / name
    path.write_bytes(body)
    return {"file": name, "sha256": hashlib.sha256(body).hexdigest(), "bytes": len(body)}


def capture_get(directory: Path, name: str, url: str) -> tuple[dict, bytes | None]:
    started = datetime.now(timezone.utc)
    try:
        response = requests.get(url, timeout=(10, 25), headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json,text/html,*/*"})
        evidence = {"url": url, "fetched_at": started.isoformat(), "status_code": response.status_code,
                    **save_bytes(directory, name, response.content)}
        evidence["status"] = "received" if response.ok else "http_error"
        return evidence, response.content if response.ok else None
    except requests.RequestException as exc:
        return {"url": url, "fetched_at": started.isoformat(), "status": "request_failed", "error_class": type(exc).__name__}, None


def membership_contract(payload: dict) -> dict:
    data = payload.get("data") or {}
    rows = (data.get("data") or {}).get("rows") or []
    symbols = [str(row.get("symbol", "")).strip() for row in rows]
    valid = [symbol for symbol in symbols if symbol]
    reported = int(data.get("totalrecords") or 0)
    return {"reported_count": reported, "row_count": len(rows), "unique_security_count": len(set(valid)),
            "complete": reported >= 90 and len(rows) == reported and len(valid) == len(set(valid)) == len(rows),
            "source_date": data.get("date"), "row_fields": sorted({key for row in rows for key in row}),
            "sample_membership": {symbol: symbol in valid for symbol in SYMBOLS},
            "issuer_count": None, "multiple_class_issuer_count": None, "multiple_class_security_count": None,
            "issuer_mapping_status": "unknown_without_verified_identifier_mapping",
            "membership_basis": "current_snapshot", "effective_from": None,
            "symbols": valid}


def frame_contract(frame: pd.DataFrame, expected: pd.DatetimeIndex) -> dict:
    result = {"rows": len(frame), "columns": [str(column) for column in frame.columns]}
    if frame.empty or not {"date", "open", "high", "low", "close"}.issubset(frame.columns):
        return {**result, "status": "missing_required_columns_or_empty"}
    dates = pd.to_datetime(frame["date"], errors="coerce")
    if getattr(dates.dt, "tz", None) is not None:
        dates = dates.dt.tz_localize(None)
    dates = dates.dt.normalize()
    numeric = frame[["open", "high", "low", "close"]].apply(pd.to_numeric, errors="coerce")
    finite = numeric.notna().all(axis=1) & numeric.gt(0).all(axis=1) & ~numeric.isin([float("inf"), -float("inf")]).any(axis=1)
    valid = finite & numeric["high"].ge(numeric[["open", "close", "low"]].max(axis=1)) & numeric["low"].le(numeric[["open", "close", "high"]].min(axis=1))
    duplicate_dates = dates[dates.duplicated(keep=False)].dropna().unique()
    valid &= ~dates.isin(duplicate_dates)
    indexed = pd.Series(numeric["close"].to_numpy(), index=dates)
    indexed = indexed[valid.to_numpy() & dates.notna().to_numpy()]
    indexed = indexed.reindex(expected)
    missing = indexed[indexed.isna()].index
    tail = 0
    for value in reversed(indexed.tolist()):
        if pd.isna(value):
            break
        tail += 1
    returns = indexed.pct_change(fill_method=None) * 100
    extreme = returns[returns.abs() > 25]
    return {**result, "status": "observed_only_not_source_approval", "date_semantics": "exchange_date",
            "first_raw_date": str(dates.min().date()),
            "last_raw_date": str(dates.max().date()), "invalid_date_count": int(dates.isna().sum()),
            "duplicate_date_count": len(duplicate_dates), "invalid_ohlc_count": int((~valid).sum()),
            "expected_trade_date": expected[-1].strftime("%Y-%m-%d"),
            "expected_sessions": len(expected), "valid_sessions": int(indexed.notna().sum()),
            "missing_sessions": missing.strftime("%Y-%m-%d").tolist(), "continuous_tail_sessions": tail,
            "extreme_return_observations": {date.strftime("%Y-%m-%d"): float(value) for date, value in extreme.items()},
            "after_target_rows_excluded": int((dates > expected[-1]).sum())}


def event_window(frame: pd.DataFrame) -> list[dict]:
    if frame.empty or "date" not in frame:
        return []
    dates = pd.to_datetime(frame["date"], errors="coerce", utc=True).dt.strftime("%Y-%m-%d")
    selected = frame.loc[dates.between("2024-05-08", "2024-05-14") | dates.between("2024-06-05", "2024-06-12")].copy()
    return json.loads(selected.to_json(orient="records", date_format="iso", double_precision=15))


def yahoo_worker(directory: Path) -> None:
    import yfinance as yf

    end = (pd.Timestamp.now(tz="America/New_York").date() + timedelta(days=1)).isoformat()
    params = {"tickers": "NVDA", "start": START, "end": end, "auto_adjust": False, "actions": True,
              "repair": False, "keepna": True, "rounding": False, "interval": "1d", "threads": False,
              "progress": False, "timeout": 15}
    try:
        frame = yf.download(**params)
        if isinstance(frame.columns, pd.MultiIndex):
            frame = frame.xs("NVDA", axis=1, level=1)
        frame.index.name = "date"
        frame = frame.reset_index()
        frame.columns = [str(column).lower() for column in frame.columns]
        record = {"status": "received" if not frame.empty else "empty_or_failed", "params": params,
                  **save_bytes(directory, "yahoo_NVDA.csv", frame.to_csv(index=False).encode())}
    except Exception as exc:
        record = {"status": "failed", "params": params, "error_class": type(exc).__name__}
    (directory / "yahoo_attempt.json").write_text(json.dumps(record, indent=2), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="B0 only: one official list, three Sina symbols and one Yahoo symbol; no database or application changes")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--yahoo-worker", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--review-evidence", action="store_true", help="Re-audit saved CSV with exchange-date semantics; no network")
    parser.add_argument("--supplement-evidence", action="store_true", help="One NDX read-only audit and two issuer documents; no additional constituent histories")
    args = parser.parse_args()
    directory = args.output.resolve()
    directory.mkdir(parents=True, exist_ok=True)
    if args.yahoo_worker:
        yahoo_worker(directory)
        return
    if args.review_evidence:
        review_evidence(directory)
        return
    if args.supplement_evidence:
        if (directory / "supplement.json").exists():
            parser.error("Supplement already exists; use a new output directory to preserve evidence")
        supplement_evidence(directory)
        return
    if (directory / "report.json").exists():
        parser.error("Report already exists; review saved evidence or use a new output directory")
    import akshare as ak
    import yfinance as yf
    import yfinance.utils as yahoo_utils
    from quantagent.research.instruments import get_instrument
    from quantagent.research.trading_calendar import NasdaqTradingCalendar

    now = datetime.now(timezone.utc)
    calendar = NasdaqTradingCalendar()
    instrument = get_instrument("^NDX")
    target = calendar.latest_complete_session(instrument, now, 15)
    expected = calendar.schedule(instrument, pd.Timestamp(START).date(), target).index
    report = {"stage": "B0", "started_at": now.isoformat(), "target_trade_date": target.isoformat(),
              "samples": list(SYMBOLS), "full_constituent_history_download": False,
              "versions": {"akshare": ak.__version__, "yfinance": yf.__version__, "pandas": pd.__version__},
              "yahoo_validation": "not_verified", "calendar": calendar.metadata(), "source_checks": {}}
    impl = ak.stock_us_hist_sina.__globals__["_stock_us_daily_sina"]
    report["implementation_evidence"] = {
        "sina": save_bytes(directory, "installed_sina_implementation.txt", inspect.getsource(impl).encode()),
        "yahoo_auto_adjust": save_bytes(directory, "installed_yahoo_auto_adjust.txt", inspect.getsource(yahoo_utils.auto_adjust).encode()),
        "sina_qfq_imputes_entire_joined_frame": "temp_df.ffill() and temp_df.bfill() in installed source",
        "yahoo_auto_adjust_basis": "Adj Close / Close scales all OHLC; not proof of split-only semantics"}
    evidence, body = capture_get(directory, "nasdaq_members.json", MEMBERS_URL)
    if body:
        try:
            evidence["contract"] = membership_contract(json.loads(body))
        except (ValueError, TypeError, AttributeError) as exc:
            evidence.update(status="invalid_payload", error_class=type(exc).__name__)
    report["source_checks"]["nasdaq_members"] = evidence
    evidence, body = capture_get(directory, "nvidia_official.html", SPLIT_URL)
    if body:
        from bs4 import BeautifulSoup

        page_text = BeautifulSoup(body, "html.parser").get_text(" ", strip=True)
        snippets = []
        for term in ("ten-for-one", "June 10", "split-adjusted"):
            position = page_text.lower().find(term.lower())
            if position >= 0:
                snippets.append(page_text[max(0, position - 120):position + 360])
        evidence["text_snippets_for_manual_review"] = snippets
    report["source_checks"]["nvidia_official_split"] = evidence
    for symbol in SYMBOLS:
        entry = {"adjustment_validation": "not_verified", "eligible_for_breadth": False}
        quote, raw = capture_get(directory, f"sina_{symbol}_raw.txt", f"https://finance.sina.com.cn/staticdata/us/{symbol}")
        entry["quote_request"] = quote
        if raw:
            try:
                engine = impl.__globals__["py_mini_racer"].MiniRacer()
                engine.eval(impl.__globals__["zh_js_decode"])
                decoded = engine.call("d", raw.decode().split("=")[1].split(";")[0].replace('"', ""))
                frame = pd.DataFrame(decoded)
                entry["decoded_csv"] = save_bytes(directory, f"sina_{symbol}_decoded.csv", frame.to_csv(index=False).encode())
                entry["contract"] = frame_contract(frame, expected)
                entry["event_window"] = event_window(frame)
                factor_url = impl.__globals__["us_sina_stock_hist_qfq_url"].format(symbol)
                factors, factor_raw = capture_get(directory, f"sina_{symbol}_factors.txt", factor_url)
                entry["factor_request"] = factors
                if factor_raw:
                    factor_data = ast.literal_eval(factor_raw.decode().split("=", 1)[1].split("\n")[0])["data"]
                    factor_frame = pd.DataFrame(factor_data)
                    entry["factor_csv"] = save_bytes(directory, f"sina_{symbol}_factors.csv", factor_frame.to_csv(index=False).encode())
                    dates = pd.to_datetime(factor_frame["d"], errors="coerce")
                    entry["event_factors"] = factor_frame.loc[dates.between("2024-05-01", "2024-06-20")].to_dict("records")
                    entry["nonzero_additive_factor_rows"] = int(pd.to_numeric(factor_frame["c"], errors="coerce").ne(0).sum())
                    entry["adjustment_validation"] = "vendor_affine_qfq_not_approved_as_split_only"
            except Exception as exc:
                entry["decode_error_class"] = type(exc).__name__
        report["source_checks"][f"sina_{symbol}"] = entry
        print(f"Sina {symbol}: {entry.get('contract', {}).get('status', quote['status'])}", flush=True)
    try:
        completed = subprocess.run([sys.executable, str(Path(__file__).resolve()), "--output", str(directory), "--yahoo-worker"],
                                   timeout=90, capture_output=True)
        report["source_checks"]["yahoo_worker"] = {"exit_code": completed.returncode, "hard_timeout_seconds": 90}
        diagnostic = completed.stderr.decode(errors="replace")
        report["source_checks"]["yahoo_worker"]["diagnostic_categories"] = [
            token for token in ("429", "YFRateLimitError", "YFPricesMissingError", "Timeout", "ProxyError", "SSLError", "JSONDecodeError")
            if token in diagnostic]
        attempt_path = directory / "yahoo_attempt.json"
        if attempt_path.exists():
            attempt = json.loads(attempt_path.read_text(encoding="utf-8"))
            if attempt["status"] == "received":
                frame = pd.read_csv(directory / "yahoo_NVDA.csv")
                attempt["contract"] = frame_contract(frame, expected)
                attempt["event_window"] = event_window(frame)
            report["source_checks"]["yahoo_NVDA"] = attempt
    except subprocess.TimeoutExpired:
        report["source_checks"]["yahoo_worker"] = {"status": "hard_timeout", "hard_timeout_seconds": 90}
    report["finished_at"] = datetime.now(timezone.utc).isoformat()
    report["decision"] = "manual_review_required_no_source_automatically_approved"
    manifest = {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in directory.iterdir() if path.is_file()}
    report["artifact_manifest"] = manifest
    (directory / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps({"report": str(directory / "report.json"), "target": target.isoformat(), "yahoo_validation": report["yahoo_validation"]}), flush=True)


def review_evidence(directory: Path) -> None:
    from quantagent.research.instruments import get_instrument
    from quantagent.research.trading_calendar import NasdaqTradingCalendar

    original = directory / "report.json"
    report = json.loads(original.read_text(encoding="utf-8"))
    expected = NasdaqTradingCalendar().schedule(get_instrument("^NDX"), pd.Timestamp(START).date(), pd.Timestamp(report["target_trade_date"]).date()).index
    review = {"reviewed_at": datetime.now(timezone.utc).isoformat(), "original_report_sha256": hashlib.sha256(original.read_bytes()).hexdigest(),
              "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(), "no_network": True,
              "correction": "Sina JavaScript UTC-midnight date is an exchange-date label, matching AKShare dt.date. Strip its encoding timezone without shifting to the previous New York date.",
              "yahoo_validation": "not_verified", "source_checks": {}}
    review["script_evidence"] = save_bytes(directory, f"probe_{review['script_sha256'][:12]}.py", Path(__file__).read_bytes())
    for symbol in SYMBOLS:
        path = directory / f"sina_{symbol}_decoded.csv"
        if not path.exists():
            continue
        frame = pd.read_csv(path)
        review["source_checks"][symbol] = {"contract": frame_contract(frame, expected), "event_window": event_window(frame),
                                                 "eligible_for_breadth": False, "adjustment_validation": "not_approved_as_split_only"}
        factors_path = directory / f"sina_{symbol}_factors.csv"
        if factors_path.exists():
            factors = pd.read_csv(factors_path).sort_values("d")
            review["source_checks"][symbol]["factor_context"] = factors.loc[factors.d.between("2023-12-01", "2024-07-01")].to_dict("records")
    (directory / "review.json").write_text(json.dumps(review, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps(review, ensure_ascii=False, indent=2, allow_nan=False))


def supplement_evidence(directory: Path) -> None:
    from bs4 import BeautifulSoup
    from quantagent.research.config import HistoryConfig
    from quantagent.research.history import HistoryService, HistoryUnavailable

    output = {"started_at": datetime.now(timezone.utc).isoformat(), "additional_constituent_history_downloads": 0,
              "yahoo_validation": "not_verified", "issuer_count": None}
    for key, url, terms in (
        ("apple_dividend", "https://www.apple.com/newsroom/2024/05/apple-reports-second-quarter-results/", ("0.25", "May 13")),
        ("alphabet_stock", "https://abc.xyz/investor/stock/", ("GOOGL", "Class C", "Class A")),
    ):
        evidence, body = capture_get(directory, f"{key}.html", url)
        if body:
            page_text = BeautifulSoup(body, "html.parser").get_text(" ", strip=True)
            snippets = []
            for term in terms:
                position = page_text.lower().find(term.lower())
                if position >= 0:
                    snippets.append(page_text[max(0, position - 100):position + 300])
            evidence["text_snippets_for_manual_review"] = snippets
        output[key] = evidence
    reader = HistoryService(HistoryConfig(enabled=True, provider_order=("sina",)))
    now = datetime.now(timezone.utc)
    end = pd.Timestamp(now).tz_convert("America/New_York").date()
    start = (pd.Timestamp(end) - pd.DateOffset(years=2)).date()
    try:
        result = reader.get_history("^NDX", start, end)
        payload = result.as_dict()
        output["ndx"] = {"quality": payload["quality"], "provenance": payload["provenance"],
                         "bars": len(payload["bars"]), "attempts": payload["attempts"],
                         "evidence": save_bytes(directory, "ndx_history.json", json.dumps({**payload, "provider_snapshots": result.provider_snapshots}, ensure_ascii=False, allow_nan=False).encode())}
    except HistoryUnavailable as exc:
        output["ndx"] = {"status": "unavailable", "attempts": exc.attempts}
    output["finished_at"] = datetime.now(timezone.utc).isoformat()
    (directory / "supplement.json").write_text(json.dumps(output, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps(output, ensure_ascii=False, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
