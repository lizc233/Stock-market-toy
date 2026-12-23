from __future__ import annotations

import argparse
from dataclasses import replace
from datetime import date
import hashlib
import json
from pathlib import Path
import re

from fastapi import FastAPI
from fastapi.testclient import TestClient

from analyze_index_dimensions import load_history_snapshot
from quantagent.research import analysis_routes
from quantagent.research.analysis_repository import AnalysisRepository
from quantagent.research.database import MySqlSettings
from quantagent.research.dimensions import algorithm_manifest, calculate_dimensions
from quantagent.research.migrations import apply_migrations


def main() -> None:
    parser = argparse.ArgumentParser(description="Real input archive/API verification in an explicit independent test database only")
    parser.add_argument("--database", required=True)
    parser.add_argument("--input-json", type=Path, required=True)
    parser.add_argument("--expected-sha256", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    settings = MySqlSettings.from_env()
    if not re.fullmatch(r"stock_market_toy_test_[a-z0-9_]+", args.database) or args.database == settings.database or args.output.exists():
        parser.error("Independent test database and unused output path required")
    repository = AnalysisRepository(replace(settings, database=args.database))
    apply_migrations(repository)
    history = load_history_snapshot(args.input_json, args.expected_sha256)
    batch = repository.save(history)
    history = repository.load(batch)
    payload = calculate_dimensions(history, target_date=date.fromisoformat(history.audit.quality["expected_trade_date"]))
    root = Path(__file__).resolve().parents[1] / "quantagent/research"
    payload["algorithm_sources"] = {name: (root / name).read_bytes().decode() for name in algorithm_manifest()["source_sha256"]}
    payload["status"] = "partial"
    saved = repository.save_analysis(payload, hashlib.sha256(args.expected_sha256.encode()).hexdigest(),
                                     hashlib.sha256(json.dumps(algorithm_manifest(), sort_keys=True).encode()).hexdigest())
    restored = AnalysisRepository(repository.settings).load_analysis(saved["analysis_id"])
    app = FastAPI()
    app.include_router(analysis_routes.router)
    old_configuration, old_repository = analysis_routes.configuration, analysis_routes.AnalysisRepository
    analysis_routes.configuration = lambda: (None, type("Settings", (), {"persistence_enabled": True})())
    analysis_routes.AnalysisRepository = lambda: AnalysisRepository(repository.settings)
    try:
        with TestClient(app) as client:
            response = client.get("/api/research/analysis/snapshots/" + saved["analysis_id"])
            assert response.status_code == 200
            assert response.json()["trend"]["score"] == restored["trend"]["score"]
            assert response.json()["archive_view"] is True
    finally:
        analysis_routes.configuration, analysis_routes.AnalysisRepository = old_configuration, old_repository
    summary = {"database": args.database, "input_sha256": args.expected_sha256, "index_batch_id": batch,
               "analysis_id": saved["analysis_id"], "trend": restored["trend"]["score"], "risk": restored["risk"]["score"],
               "as_of_trade_date": restored["metadata"]["as_of_trade_date"], "cross_instance_equal": restored == saved,
               "api_archive_status": response.status_code, "bars": len(history.audit.rows),
               "note": "Real B0 source snapshot; injected test database configuration, not a live business API request"}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as stream:
        stream.write(json.dumps(summary, ensure_ascii=False, indent=2))
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    main()
