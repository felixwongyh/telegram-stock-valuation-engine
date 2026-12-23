"""T268 — SEC evidence qualification integration tests (A–R).

Offline deterministic fixtures. These validate the *integration/qualification*
mechanics; they do NOT establish SEC-origin authenticity. Live SEC validation is
performed separately (see the T268 report).
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import multiprocessing as mp
from datetime import UTC, date, datetime
from types import SimpleNamespace

import pytest

from analysis import sec_artifact_signer as signer
from analysis.sec_evidence_qualification import (
    EvidenceTrustStatus,
    SecEvidenceRefusal,
    qualify_sec_evidence,
)
from analysis.sec_submission_binding import (
    bind_submission_artifact,
    bind_xbrl_instance,
    verify_submission_artifact_binding,
)
from analysis.valuation_qualification import (
    QualificationStatus,
    qualify_fact_with_sec_evidence,
)

CIK = "320193"
ACC = "0000320193-26-000020"
FORM = "10-Q"
FILED = "2026-07-31"
DOC = "aapl-20260627.htm"
ARTIFACT = b"<html>aapl 10-q</html>"
SHA = hashlib.sha256(ARTIFACT).hexdigest()
SUBMISSIONS = {"cik": CIK, "filings": {"recent": {
    "accessionNumber": [ACC], "form": [FORM], "filingDate": [FILED],
    "primaryDocument": [DOC]}}}
SUB_BYTES = json.dumps(SUBMISSIONS).encode()


def _bind(**over):
    kw = dict(cik=CIK, accession=ACC, form=FORM, filing_date=FILED, primary_document=DOC,
              artifact_sha256=SHA, artifact_bytes=ARTIFACT, submissions_bytes=SUB_BYTES)
    kw.update(over)
    return bind_submission_artifact(**kw).binding


def _obs(cik=CIK, accession=ACC, form=FORM):
    return SimpleNamespace(provenance=SimpleNamespace(cik=cik, accession_number=accession, form=form))


def _real_obs(cik=CIK, accession=ACC, form=FORM):
    from data.filing_facts import FilingFactObservation, SecProvenance
    p = SecProvenance(cik=cik, accession_number=accession, form=form, filed=date(2026, 7, 31),
                      period_end=date(2026, 6, 27), concept="Revenues", unit="USD",
                      source_evidence_id="e", source_sha256="a" * 64, taxonomy="us-gaap",
                      period_start=date(2026, 1, 1))
    return FilingFactObservation(provenance=p, value=100.0,
                                 availability=datetime(2026, 8, 1, 4, 0, tzinfo=UTC))


@pytest.fixture(autouse=True)
def _fresh_signer():
    signer.rotate_signer()
    yield
    signer.rotate_signer()


def test_a_valid_binding_enters_qualification():
    b = _bind()
    q = qualify_sec_evidence(_obs(), binding=b, artifact_bytes=ARTIFACT, fiscal_progression_ok=True)
    assert q.status is EvidenceTrustStatus.PROCESS_ATTESTED and q.qualified


def test_b_fiscal_progression_alone_insufficient():
    q = qualify_sec_evidence(_obs(), binding=None, fiscal_progression_ok=True)
    assert q.status is EvidenceTrustStatus.UNAUTHENTICATED and not q.qualified
    assert q.refusal_code is SecEvidenceRefusal.MISSING_BINDING


def test_c_valid_fiscal_invalid_binding_rejected():
    q = qualify_sec_evidence(_obs(), binding=object(), fiscal_progression_ok=True)
    assert q.status is EvidenceTrustStatus.REJECTED
    assert q.refusal_code is SecEvidenceRefusal.INVALID_BINDING


def test_d_valid_binding_invalid_fiscal_rejected():
    q = qualify_sec_evidence(_obs(), binding=_bind(), artifact_bytes=ARTIFACT,
                             fiscal_progression_ok=False)
    assert q.status is EvidenceTrustStatus.REJECTED
    assert q.refusal_code is SecEvidenceRefusal.FISCAL_PROGRESSION_REQUIRED


def test_e_wrong_observation_accession_rejected():
    q = qualify_sec_evidence(_obs(accession="0000000000-00-000000"), binding=_bind(),
                             artifact_bytes=ARTIFACT, fiscal_progression_ok=True)
    assert q.status is EvidenceTrustStatus.REJECTED
    assert q.refusal_code is SecEvidenceRefusal.ACCESSION_MISMATCH


def test_f_cross_cik_rejected():
    q = qualify_sec_evidence(_obs(cik="789019"), binding=_bind(),
                             artifact_bytes=ARTIFACT, fiscal_progression_ok=True)
    assert q.status is EvidenceTrustStatus.REJECTED
    assert q.refusal_code is SecEvidenceRefusal.CIK_MISMATCH


def test_g_forged_qualification_flag_rejected():
    forged = SimpleNamespace(status="PROCESS_ATTESTED", qualified=True,
                             cik=CIK, accession=ACC, form=FORM)
    q = qualify_sec_evidence(_obs(), binding=forged, fiscal_progression_ok=True)
    assert q.status is EvidenceTrustStatus.REJECTED
    assert q.refusal_code is SecEvidenceRefusal.INVALID_BINDING


def test_h_tampered_binding_rejected():
    b = _bind()
    tampered = dataclasses.replace(b, form="10-K")
    q = qualify_sec_evidence(_obs(), binding=tampered, fiscal_progression_ok=True)
    assert q.status is EvidenceTrustStatus.REJECTED


def test_i_stale_signer_rejected():
    b = _bind()
    signer.rotate_signer()
    q = qualify_sec_evidence(_obs(), binding=b, artifact_bytes=ARTIFACT, fiscal_progression_ok=True)
    assert q.status is EvidenceTrustStatus.REJECTED
    assert q.refusal_code is SecEvidenceRefusal.STALE_ATTESTATION


def _child_verify(payload: bytes) -> bool:
    from analysis.sec_submission_binding import verify_submission_artifact_binding
    import pickle
    binding = pickle.loads(payload)
    return verify_submission_artifact_binding(binding)


def test_j_independent_process_copy_rejected():
    import pickle
    b = _bind()
    assert verify_submission_artifact_binding(b) is True
    ctx = mp.get_context("spawn")
    with ctx.Pool(1) as pool:
        ok = pool.apply(_child_verify, (pickle.dumps(b),))
    assert ok is False  # fresh process -> different secret/epoch


def test_k_historical_shard_lookup_succeeds():
    recent_empty = {"cik": CIK, "filings": {"recent": {
        "accessionNumber": [], "form": [], "filingDate": [], "primaryDocument": []}}}
    shard = {"cik": CIK, "accessionNumber": [ACC], "form": [FORM],
             "filingDate": [FILED], "primaryDocument": [DOC]}
    b = bind_submission_artifact(
        cik=CIK, accession=ACC, form=FORM, filing_date=FILED, primary_document=DOC,
        artifact_sha256=SHA, artifact_bytes=ARTIFACT,
        submissions_bytes=json.dumps(recent_empty).encode(),
        submissions_shards={"CIK-shard-1.json": json.dumps(shard).encode()},
    )
    assert b.ok and b.binding is not None


def test_l_invalid_shard_metadata_rejected():
    recent_empty = {"cik": CIK, "filings": {"recent": {
        "accessionNumber": [], "form": [], "filingDate": [], "primaryDocument": []}}}
    wrong_cik_shard = {"cik": "999999", "accessionNumber": [ACC], "form": [FORM],
                       "filingDate": [FILED], "primaryDocument": [DOC]}
    r = bind_submission_artifact(
        cik=CIK, accession=ACC, form=FORM, filing_date=FILED, primary_document=DOC,
        artifact_sha256=SHA, artifact_bytes=ARTIFACT,
        submissions_bytes=json.dumps(recent_empty).encode(),
        submissions_shards={"s.json": json.dumps(wrong_cik_shard).encode()},
    )
    assert not r.ok and r.refusal_code.value == "ACCESSION_NOT_FOUND"


def test_m_xbrl_instance_binding_succeeds():
    INST = b"<xbrl>instance</xbrl>"
    INST_SHA = hashlib.sha256(INST).hexdigest()
    index = json.dumps({"directory": {"item": [
        {"name": "aapl-20260627_htm.xml", "type": "EX-101.INS"}]}}).encode()
    r = bind_xbrl_instance(
        cik=CIK, accession=ACC, form=FORM, filing_date=FILED,
        instance_document="aapl-20260627_htm.xml", instance_sha256=INST_SHA,
        instance_bytes=INST, submissions_bytes=SUB_BYTES, index_bytes=index,
    )
    assert r.ok and r.binding is not None and r.binding.artifact_kind == "xbrl_instance"
    q = qualify_sec_evidence(_obs(), binding=_bind(), artifact_bytes=ARTIFACT,
                             fiscal_progression_ok=True, instance_binding=r.binding,
                             instance_bytes=INST, require_instance=True)
    assert q.status is EvidenceTrustStatus.PROCESS_ATTESTED


def test_n_wrong_xbrl_instance_content_rejected():
    INST = b"<xbrl>instance</xbrl>"
    index = json.dumps({"directory": {"item": [
        {"name": "i.xml", "type": "EX-101.INS"}]}}).encode()
    r = bind_xbrl_instance(
        cik=CIK, accession=ACC, form=FORM, filing_date=FILED,
        instance_document="i.xml", instance_sha256="0" * 64,
        instance_bytes=INST, submissions_bytes=SUB_BYTES, index_bytes=index,
    )
    assert not r.ok and r.refusal_code.value == "DIGEST_MISMATCH"


def test_missing_instance_binding_rejected():
    q = qualify_sec_evidence(_obs(), binding=_bind(), artifact_bytes=ARTIFACT,
                             fiscal_progression_ok=True, require_instance=True)
    assert q.status is EvidenceTrustStatus.REJECTED
    assert q.refusal_code is SecEvidenceRefusal.MISSING_XBRL_INSTANCE_BINDING


def test_p_qualification_refusals_produce_no_numeric():
    # The SEC qualification layer carries no numeric value on any status.
    for kw in (dict(binding=None), dict(binding=object()), dict(binding=_bind(), fiscal_progression_ok=False)):
        q = qualify_sec_evidence(_obs(), artifact_bytes=ARTIFACT, fiscal_progression_ok=kw.pop("fiscal_progression_ok", True), **kw)
        assert not hasattr(q, "value")


def test_o_integration_qualified_when_both_gates_pass():
    b = _bind()
    res = qualify_fact_with_sec_evidence(
        input_name="revenue", observation=_real_obs(), cutoff=datetime(2027, 1, 1, tzinfo=UTC),
        mapping_decision=None, require_concept_mapping=False,
        sec_binding=b, artifact_bytes=ARTIFACT, fiscal_progression_ok=True,
    )
    assert res.status is QualificationStatus.QUALIFIED
    assert res.sec_evidence is not None and res.sec_evidence.qualified


def test_r_integration_rejected_when_sec_unqualified():
    res = qualify_fact_with_sec_evidence(
        input_name="revenue", observation=_real_obs(), cutoff=datetime(2027, 1, 1, tzinfo=UTC),
        mapping_decision=None, require_concept_mapping=False,
        sec_binding=None, artifact_bytes=None, fiscal_progression_ok=True,
    )
    assert res.status is QualificationStatus.REJECTED
    assert res.sec_evidence.status is EvidenceTrustStatus.UNAUTHENTICATED
