from __future__ import annotations

import copy
import hashlib
import re
import uuid

from quantagent.research.history_repository import HistoryRepository, encode_evidence, decode_evidence
from quantagent.research.migrations import schema_ready


class AnalysisRepository(HistoryRepository):
    @staticmethod
    def validate_sources(payload: dict) -> None:
        for name, digest in payload["metadata"]["algorithm_manifest"]["source_sha256"].items():
            body = payload.get("algorithm_sources", {}).get(name)
            if not isinstance(body, str) or hashlib.sha256(body.encode()).hexdigest() != digest:
                raise ValueError("analysis_algorithm_source_mismatch")

    def ready(self) -> bool:
        if not schema_ready(self, through_version="002_market_analysis.sql"):
            return False
        with self._connect() as connection, connection.cursor() as cursor:
            for table in ("research_membership_snapshots", "research_constituent_batches", "research_analysis_snapshots"):
                cursor.execute(f"SELECT 1 FROM {table} LIMIT 0")
        return True

    def save_analysis(self, result: dict, request_hash: str, algorithm_hash: str, *, membership: dict | None = None,
                      constituents: dict | None = None) -> dict:
        payload = copy.deepcopy(result)
        self.validate_sources(payload)
        batch_id = payload["metadata"].get("input_batch_id")
        if not isinstance(batch_id, str) or not re.fullmatch(r"[a-f0-9]{32}", batch_id):
            raise ValueError("persisted_index_batch_required")
        if constituents is not None and membership is None:
            raise ValueError("constituent_membership_required")
        original = self.load(batch_id)
        if original.provenance["data_hash"] != payload["input_provenance"].get("data_hash") or original.audit.quality["expected_trade_date"] != payload["metadata"]["as_of_trade_date"]:
            raise ValueError("analysis_input_batch_mismatch")
        if original.instrument.instrument_id != "US_INDEX:NDX":
            raise ValueError("analysis_requires_ndx_index_batch")
        analysis_id = uuid.uuid4().hex
        membership_id = uuid.uuid4().hex if membership is not None else None
        constituent_id = uuid.uuid4().hex if constituents is not None else None
        payload.update(analysis_id=analysis_id, persistence_status="stored_mysql", membership_snapshot_id=membership_id,
                       constituent_batch_id=constituent_id, request_hash=request_hash, algorithm_hash=algorithm_hash)
        body = encode_evidence(payload)
        digest = hashlib.sha256(body.encode()).hexdigest()
        with self._connect() as connection:
            try:
                with connection.cursor() as cursor:
                    if membership is not None:
                        if membership.get("as_of_trade_date") != payload["metadata"]["as_of_trade_date"]:
                            raise ValueError("membership_date_mismatch")
                        member_body = encode_evidence(membership)
                        cursor.execute("""INSERT INTO research_membership_snapshots
                            (membership_snapshot_id,universe,as_of_trade_date,payload_sha256,payload) VALUES(%s,%s,%s,%s,%s)""",
                                       (membership_id, "nasdaq100", membership["as_of_trade_date"], hashlib.sha256(member_body.encode()).hexdigest(), member_body))
                    if constituents is not None:
                        if constituents.get("as_of_trade_date") != payload["metadata"]["as_of_trade_date"]:
                            raise ValueError("constituent_date_mismatch")
                        constituent_body = encode_evidence(constituents)
                        cursor.execute("""INSERT INTO research_constituent_batches
                            (constituent_batch_id,membership_snapshot_id,as_of_trade_date,payload_sha256,payload) VALUES(%s,%s,%s,%s,%s)""",
                                       (constituent_id, membership_id, constituents["as_of_trade_date"], hashlib.sha256(constituent_body.encode()).hexdigest(), constituent_body))
                    cursor.execute("""INSERT INTO research_analysis_snapshots
                        (analysis_id,index_batch_id,membership_snapshot_id,constituent_batch_id,as_of_trade_date,status,
                         request_hash,config_hash,algorithm_hash,payload_sha256,payload) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                                   (analysis_id, batch_id, membership_id, constituent_id, payload["metadata"]["as_of_trade_date"], payload["status"],
                                    request_hash, payload["metadata"]["config_hash"], algorithm_hash, digest, body))
                connection.commit()
            except Exception:
                connection.rollback()
                raise
        return decode_evidence(body, digest)

    def load_analysis(self, analysis_id: str) -> dict:
        if not re.fullmatch(r"[a-f0-9]{32}", analysis_id):
            raise ValueError("invalid_analysis_id")
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute("SELECT * FROM research_analysis_snapshots WHERE analysis_id=%s", (analysis_id,))
            row = cursor.fetchone()
            if not row:
                raise LookupError("analysis_not_found")
            payload = decode_evidence(row["payload"], row["payload_sha256"], "analysis_payload_integrity_error")
            if payload.get("analysis_id") != row["analysis_id"] or payload["metadata"].get("input_batch_id") != row["index_batch_id"] or payload.get("request_hash") != row["request_hash"] or payload.get("algorithm_hash") != row["algorithm_hash"]:
                raise ValueError("analysis_reference_integrity_error")
            self.validate_sources(payload)
            for key, table in (("membership_snapshot_id", "research_membership_snapshots"), ("constituent_batch_id", "research_constituent_batches")):
                if row[key]:
                    cursor.execute(f"SELECT payload,payload_sha256 FROM {table} WHERE {key}=%s", (row[key],))
                    component = cursor.fetchone()
                    if not component:
                        raise ValueError("analysis_component_integrity_error")
                    decode_evidence(component["payload"], component["payload_sha256"], "analysis_component_integrity_error")
        original = self.load(row["index_batch_id"])
        if original.provenance["data_hash"] != payload["input_provenance"]["data_hash"] or original.audit.quality["expected_trade_date"] != payload["metadata"]["as_of_trade_date"]:
            raise ValueError("analysis_input_integrity_error")
        return payload

    def latest_analysis(self, request_hash: str) -> dict | None:
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute("SELECT analysis_id FROM research_analysis_snapshots WHERE request_hash=%s ORDER BY stored_at DESC,analysis_id DESC LIMIT 1", (request_hash,))
            row = cursor.fetchone()
        return self.load_analysis(row["analysis_id"]) if row else None

    def latest_for_symbol(self) -> dict | None:
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute("SELECT analysis_id FROM research_analysis_snapshots ORDER BY stored_at DESC,analysis_id DESC LIMIT 1")
            row = cursor.fetchone()
        return self.load_analysis(row["analysis_id"]) if row else None
