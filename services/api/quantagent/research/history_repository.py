from __future__ import annotations

import copy
import hashlib
import json
import re
import uuid
from datetime import datetime, timezone
from typing import TYPE_CHECKING
from types import MappingProxyType

import pandas as pd

from quantagent.research.data_quality import AuditedHistory
from quantagent.research.database import ResearchRepository
from quantagent.research.instruments import Instrument

if TYPE_CHECKING:
    from quantagent.research.history import HistoryResult


def canonical_json(value: dict) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def encode_evidence(value: dict) -> str:
    return canonical_json({"storage_format": "canonical-json-string-v1", "document": canonical_json(value)})


def decode_evidence(body: str, digest: str, error: str = "payload_integrity_error") -> dict:
    value = json.loads(body)
    if not isinstance(value, dict) or hashlib.sha256(canonical_json(value).encode()).hexdigest() != digest:
        raise ValueError(error)
    if value.get("storage_format") == "canonical-json-string-v1":
        document = value.get("document")
        if not isinstance(document, str) or set(value) != {"storage_format", "document"}:
            raise ValueError(error)
        value = json.loads(document)
    if not isinstance(value, dict):
        raise ValueError(error)
    return value


class HistoryRepository(ResearchRepository):
    def save_failure(self, instrument, start, end, config, attempts, snapshots, expected_trade_date, now) -> str:
        batch_id = uuid.uuid4().hex
        evidence = {"failure": True, "instrument": instrument.as_dict(), "attempts": attempts,
                    "provider_snapshots": snapshots, "requested_range": {"start": start.isoformat(), "end": end.isoformat()},
                    "expected_trade_date": expected_trade_date, "computed_at": now.isoformat(), "params": config.as_dict(),
                    "config_hash": config.config_hash, "stored_at": datetime.now(timezone.utc).isoformat(), "batch_id": batch_id}
        body = encode_evidence(evidence)
        digest = hashlib.sha256(body.encode()).hexdigest()
        computed = pd.Timestamp(now).tz_convert("UTC").tz_localize(None).to_pydatetime()
        with self._connect() as connection:
            try:
                with connection.cursor() as cursor:
                    cursor.execute("""INSERT INTO research_instruments(instrument_id,symbol,metadata) VALUES(%s,%s,%s)
                        ON DUPLICATE KEY UPDATE metadata=VALUES(metadata)""", (instrument.instrument_id, instrument.symbol, canonical_json(instrument.as_dict())))
                    cursor.execute("""INSERT INTO research_data_batches
                        (batch_id,instrument_id,dataset_id,data_revision,source,requested_start,requested_end,
                         expected_trade_date,last_complete_trade_date,quality_status,config_hash,computed_at,payload_sha256,payload)
                        VALUES(%s,%s,%s,%s,'none',%s,%s,%s,NULL,'unavailable',%s,%s,%s,%s)""",
                                   (batch_id, instrument.instrument_id, digest, digest, start, end, expected_trade_date, config.config_hash, computed, digest, body))
                connection.commit()
            except Exception:
                connection.rollback()
                raise
        return batch_id

    def save(self, result: "HistoryResult") -> str:
        batch_id = uuid.uuid4().hex
        result = result.clone()
        result.provenance.update({"batch_id": batch_id, "persistence_status": "stored_mysql"})
        payload = result.as_dict(complete_only=False)
        payload["sessions"] = result.audit.sessions.strftime("%Y-%m-%d").tolist()
        payload["provider_snapshots"] = copy.deepcopy(result.provider_snapshots)
        payload["stored_at"] = datetime.now(timezone.utc).isoformat()
        body = encode_evidence(payload)
        digest = hashlib.sha256(body.encode()).hexdigest()
        provenance = result.provenance
        quality = result.audit.quality
        computed_at = pd.Timestamp(provenance["computed_at"]).tz_convert("UTC").tz_localize(None).to_pydatetime()
        with self._connect() as connection:
            try:
                with connection.cursor() as cursor:
                    cursor.execute("""INSERT INTO research_instruments(instrument_id,symbol,metadata) VALUES(%s,%s,%s)
                        ON DUPLICATE KEY UPDATE metadata=VALUES(metadata)""",
                                   (result.instrument.instrument_id, result.instrument.symbol, canonical_json(result.instrument.as_dict())))
                    cursor.execute("""INSERT INTO research_data_batches
                        (batch_id,instrument_id,dataset_id,data_revision,source,requested_start,requested_end,
                         expected_trade_date,last_complete_trade_date,quality_status,config_hash,computed_at,payload_sha256,payload)
                        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                                   (batch_id, result.instrument.instrument_id, provenance["dataset_id"], provenance["data_revision"],
                                    provenance["source_refs"][0]["source"], provenance["requested_range"]["start"], provenance["requested_range"]["end"],
                                    quality["expected_trade_date"], quality["last_complete_trade_date"], quality["status"], provenance["config_hash"], computed_at, digest, body))
                    values = [(batch_id, bar["trade_date"], bar.get("open"), bar.get("high"), bar.get("low"), bar.get("close"), bar.get("volume"),
                               bar["is_complete"], bar["quality_status"], json.dumps(bar["quality_issues"])) for bar in payload["bars"]]
                    if values:
                        cursor.executemany("""INSERT INTO research_daily_bars
                            (batch_id,trade_date,open,high,low,close,volume,is_complete,quality_status,quality_issues)
                            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""", values)
                connection.commit()
            except Exception:
                connection.rollback()
                raise
        return batch_id

    def load_payload(self, batch_id: str) -> dict:
        if not re.fullmatch(r"[a-f0-9]{32}", batch_id):
            raise ValueError("invalid_batch_id")
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute("SELECT payload,payload_sha256 FROM research_data_batches WHERE batch_id=%s", (batch_id,))
            row = cursor.fetchone()
        if not row:
            raise LookupError("history_batch_not_found")
        return decode_evidence(row["payload"], row["payload_sha256"], "history_payload_integrity_error")

    def load(self, batch_id: str) -> "HistoryResult":
        from quantagent.research.history import HistoryResult

        payload = self.load_payload(batch_id)
        if payload.get("failure"):
            raise ValueError("source_failure_archive_has_no_prices")
        frame = pd.DataFrame(payload["bars"])
        if frame.empty:
            raise ValueError("empty_persisted_history")
        frame["trade_date"] = pd.to_datetime(frame["trade_date"])
        frame["session_close_at"] = pd.to_datetime(frame["session_close_at"], utc=True)
        frame["is_complete"] = frame["is_complete"].astype(bool)
        metadata = payload["instrument"]
        instrument_fields = {name: metadata[name] for name in Instrument.__dataclass_fields__}
        instrument_fields["provider_symbols"] = MappingProxyType(instrument_fields["provider_symbols"])
        instrument = Instrument(**instrument_fields)
        audit = AuditedHistory(frame, pd.DatetimeIndex(payload["sessions"]), payload["quality"], payload["provenance"]["data_hash"])
        payload["provenance"]["stored_at"] = payload["stored_at"]
        return HistoryResult(instrument, audit, payload["provenance"], payload["attempts"], payload["cross_source"],
                             False, payload.get("provider_snapshots", []))

    def latest_batch(self, instrument_id: str, start, end, config_hash: str, expected_trade_date: str | None) -> str | None:
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute("""SELECT batch_id FROM research_data_batches
                WHERE instrument_id=%s AND requested_start=%s AND requested_end=%s AND config_hash=%s
                  AND expected_trade_date <=> %s AND quality_status='pass'
                ORDER BY stored_at DESC,batch_id DESC LIMIT 1""", (instrument_id, start, end, config_hash, expected_trade_date))
            row = cursor.fetchone()
        return row["batch_id"] if row else None
