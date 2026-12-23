import hashlib
import json

import pytest

from quantagent.research.history_repository import canonical_json, encode_evidence, decode_evidence


def test_quoted_canonical_document_preserves_full_float_precision():
    payload = {"price": 127.19999999999999, "score": 33.520807216668466}
    body = encode_evidence(payload)
    stored = json.dumps(json.loads(body), ensure_ascii=True)
    assert decode_evidence(stored, hashlib.sha256(body.encode()).hexdigest()) == payload


def test_legacy_object_archive_still_reads_with_its_original_hash():
    body = canonical_json({"legacy": True, "price": 100.25})
    assert decode_evidence(body, hashlib.sha256(body.encode()).hexdigest())["legacy"] is True


def test_tampered_document_and_envelope_are_rejected():
    body = encode_evidence({"price": 100})
    digest = hashlib.sha256(body.encode()).hexdigest()
    for changed in (body.replace("100", "999"), canonical_json({**json.loads(body), "tamper_marker": 1})):
        with pytest.raises(ValueError, match="integrity"):
            decode_evidence(changed, digest)
