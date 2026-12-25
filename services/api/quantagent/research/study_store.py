from __future__ import annotations

import copy
import gzip
import json
import os
import re
import threading
import time
import uuid
from collections import OrderedDict
from pathlib import Path

from quantagent.research.history_repository import HistoryRepository
from quantagent.research.study import build_study, digest, study_manifest


class StudyStore:
    def __init__(self, root: Path | None = None):
        self.root = root or Path(__file__).resolve().parents[4] / "output" / "history-studies"

    def _path(self, study_id):
        if not re.fullmatch(r"[a-f0-9]{64}", study_id):
            raise ValueError("invalid_study_id")
        return self.root / f"{study_id}.json.gz"

    def save(self, study: dict) -> dict:
        payload = copy.deepcopy(study)
        study_id = digest(payload)
        payload["study_id"] = study_id
        path = self._path(study_id)
        self.root.mkdir(parents=True, exist_ok=True)
        if path.exists():
            return self.load(study_id)
        temporary = self.root / f".{uuid.uuid4().hex}.tmp"
        try:
            with temporary.open("xb") as raw:
                with gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as stream:
                    stream.write(json.dumps(payload, ensure_ascii=False, sort_keys=True, allow_nan=False).encode())
                raw.flush()
                os.fsync(raw.fileno())
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)
        return self.load(study_id)

    def load(self, study_id: str) -> dict:
        path = self._path(study_id)
        with gzip.open(path, "rb") as stream:
            body = stream.read(64 * 1024 * 1024 + 1)
        if len(body) > 64 * 1024 * 1024:
            raise ValueError("study_document_too_large")
        payload = json.loads(body)
        actual_id = payload.pop("study_id")
        if actual_id != study_id or digest(payload) != study_id:
            raise ValueError("study_integrity_failed")
        payload["study_id"] = study_id
        return payload

    def latest(self):
        if not self.root.exists():
            raise FileNotFoundError("no_saved_study")
        paths = list(self.root.glob("*.json.gz"))
        if not paths:
            raise FileNotFoundError("no_saved_study")
        return self.load(max(paths, key=lambda path: path.stat().st_mtime_ns).name.removesuffix(".json.gz"))


class StudyRepository(HistoryRepository):
    def best_batch(self):
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute("""SELECT b.batch_id,COUNT(d.trade_date) AS sessions
                FROM research_data_batches b JOIN research_daily_bars d ON b.batch_id=d.batch_id
                WHERE b.instrument_id='US_INDEX:NDX' AND b.quality_status='pass'
                GROUP BY b.batch_id,b.last_complete_trade_date,b.stored_at
                HAVING COUNT(d.trade_date) BETWEEN 250 AND 3000
                ORDER BY sessions DESC,b.last_complete_trade_date DESC,b.stored_at DESC LIMIT 1""")
            row = cursor.fetchone()
        if not row:
            raise LookupError("no_qualified_stored_ndx_batch")
        return row["batch_id"]


class StudyService:
    def __init__(self, repository=None, store=None, builder=None):
        self.repository = repository or StudyRepository()
        self.store = store or StudyStore()
        self.builder = builder or build_study
        self.lock = threading.RLock()
        self.runs = OrderedDict()
        self.active = None

    def start(self, batch_id=None):
        with self.lock:
            key = digest({"batch": batch_id, "manifest": study_manifest()})
            if self.active:
                active = self.runs[self.active]
                if active["key"] != key:
                    raise RuntimeError("study_busy")
                return copy.deepcopy(active)
            for run in reversed(self.runs.values()):
                if run["key"] == key and time.monotonic() - run["updated"] < 60:
                    return copy.deepcopy(run)
            run_id = uuid.uuid4().hex
            self.runs[run_id] = {"run_id": run_id, "key": key, "status": "queued", "stage": "load_archive", "completed": 0, "total": 0, "updated": time.monotonic()}
            self.active = run_id
            while len(self.runs) > 8:
                self.runs.popitem(last=False)
            thread = threading.Thread(target=self._run, args=(run_id, batch_id), daemon=True, name="ndx-study")
            try:
                thread.start()
            except Exception:
                self.active = None
                self.runs[run_id].update(status="failed", error="研究任务未能启动", updated=time.monotonic())
            return copy.deepcopy(self.runs[run_id])

    def _run(self, run_id, batch_id):
        def progress(completed, total):
            with self.lock:
                self.runs[run_id].update(status="running", stage="daily_features", completed=completed, total=total)
        try:
            history = self.repository.load(batch_id or self.repository.best_batch())
            study = self.builder(history, progress)
            with self.lock:
                self.runs[run_id].update(stage="archive")
            saved = self.store.save(study)
            with self.lock:
                self.runs[run_id].update(status="succeeded", stage="done", study_id=saved["study_id"], updated=time.monotonic())
        except Exception as error:
            with self.lock:
                self.runs[run_id].update(status="failed", stage="failed", error="历史批次、计算或研究文件归档失败；未返回成功报告。", error_type=type(error).__name__, updated=time.monotonic())
        finally:
            with self.lock:
                self.active = None

    def progress(self, run_id):
        with self.lock:
            if run_id not in self.runs:
                raise LookupError("study_run_expired_or_restarted")
            return copy.deepcopy(self.runs[run_id])


study_service = StudyService()
