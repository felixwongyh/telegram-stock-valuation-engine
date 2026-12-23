"""T271 — regression tests for the T270 F-1 subclass/object forgery + F-4/F-5.

Reproduces the exact T270 attack: a subclass of SubmissionArtifactBinding that
delegates canonical_payload/mac/epoch to a genuine binding while overriding
cik/accession/form/artifact_sha256 must be rejected at every affected public
qualification boundary.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
from datetime import UTC, date, datetime
from types import SimpleNamespace

import pytest

from analysis import sec_artifact_signer as signer
from analysis.sec_evidence_acquisition import (
    AcquisitionRefusal,
    SecEvidenceAcquirer,
)
from analysis.sec_evidence_qualification import (
    EvidenceTrustStatus,
    SecEvidenceRefusal,
    qualify_sec_evidence,
)
from analysis.sec_submission_binding import (
    SubmissionArtifactBinding,
    bind_submission_artifact,
    observation_authenticity,
    verify_submission_artifact_binding,
)
from analysis.valuation_qualification import (
    QualificationStatus,
    qualify_fact_with_sec_evidence,
)

G_CIK = "320193"
G_ACC = "0000320193-26-000020"
G_FORM = "10-Q"
G_FILED = "2026-07-31"
G_DOC = "aapl.htm"
G_ART = b"<html>genuine</html>"
G_SUB = json.dumps({"cik": G_CIK, "filings": {"recent": {
    "accessionNumber": [G_ACC], "form": [G_FORM], "filingDate": [G_FILED],
    "primaryDocument": [G_DOC]}}}).encode()

V_CIK = "789019"
V_ACC = "0001193125-26-436133"
V_FORM = "10-Q"
V_ART = b"<html>victim forged bytes</html>"


@pytest.fixture(autouse=True)
def _fresh_signer():
    signer.rotate_signer()
    yield
    signer.rotate_signer()


def _genuine():
    return bind_submission_artifact(
        cik=G_CIK, accession=G_ACC, form=G_FORM, filing_date=G_FILED,
        primary_document=G_DOC, artifact_sha256=hashlib.sha256(G_ART).hexdigest(),
        artifact_bytes=G_ART, submissions_bytes=G_SUB,
    ).binding


def _forged(genuine):
    class Forged(SubmissionArtifactBinding):
        def __init__(self):
            object.__setattr__(self, "_g", genuine)
            object.__setattr__(self, "_art", hashlib.sha256(V_ART).hexdigest())

        def canonical_payload(self):
            return self._g.canonical_payload()

        @property
        def cik(self):
            return V_CIK.zfill(10)

        @property
        def accession(self):
            return V_ACC

        @property
        def form(self):
            return V_FORM

        @property
        def artifact_sha256(self):
            return self._art

        @property
        def signer_epoch(self):
            return self._g.signer_epoch

        @property
        def mac(self):
            return self._g.mac

    return Forged()


def _victim_obs():
    return SimpleNamespace(provenance=SimpleNamespace(
        cik=V_CIK, accession_number=V_ACC, form=V_FORM))


def _victim_real_obs():
    from data.filing_facts import FilingFactObservation, SecProvenance
    p = SecProvenance(cik=V_CIK, accession_number=V_ACC, form=V_FORM, filed=date(2026, 7, 31),
                      period_end=date(2026, 6, 27), concept="Revenues", unit="USD",
                      source_evidence_id="e", source_sha256="a" * 64, taxonomy="us-gaap",
                      period_start=date(2026, 1, 1))
    return FilingFactObservation(provenance=p, value=100.0,
                                 availability=datetime(2026, 8, 1, 4, 0, tzinfo=UTC))


def test_subclass_forgery_rejected_at_every_boundary():
    genuine = _genuine()
    assert verify_submission_artifact_binding(genuine, artifact_bytes=G_ART) is True
    forged = _forged(genuine)

    assert verify_submission_artifact_binding(forged, artifact_bytes=V_ART) is False
    assert observation_authenticity(_victim_obs(), forged).value == "UNAUTHENTICATED"

    q = qualify_sec_evidence(_victim_obs(), binding=forged, artifact_bytes=V_ART,
                             fiscal_progression_ok=True)
    assert q.status is EvidenceTrustStatus.REJECTED
    assert q.refusal_code is SecEvidenceRefusal.INVALID_BINDING
    assert not q.qualified

    res = qualify_fact_with_sec_evidence(
        input_name="revenue", observation=_victim_real_obs(),
        cutoff=datetime(2027, 1, 1, tzinfo=UTC), mapping_decision=None,
        require_concept_mapping=False, sec_binding=forged, artifact_bytes=V_ART,
        fiscal_progression_ok=True,
    )
    assert res.status is QualificationStatus.REJECTED
    assert res.sec_evidence is not None and not res.sec_evidence.qualified


def test_genuine_exact_binding_still_qualifies():
    genuine = _genuine()
    obs = SimpleNamespace(provenance=SimpleNamespace(
        cik=G_CIK, accession_number=G_ACC, form=G_FORM))
    assert observation_authenticity(obs, genuine).value == "AUTHENTICATED"
    q = qualify_sec_evidence(obs, binding=genuine, artifact_bytes=G_ART,
                             fiscal_progression_ok=True)
    assert q.status is EvidenceTrustStatus.PROCESS_ATTESTED and q.qualified


def test_dataclasses_replace_tamper_rejected():
    genuine = _genuine()
    tampered = dataclasses.replace(genuine, form="10-K")
    assert verify_submission_artifact_binding(tampered) is False
    q = qualify_sec_evidence(_victim_obs(), binding=tampered, fiscal_progression_ok=True)
    assert q.status is EvidenceTrustStatus.REJECTED


def test_malformed_object_rejected():
    assert verify_submission_artifact_binding(object()) is False
    q = qualify_sec_evidence(_victim_obs(), binding=object(), fiscal_progression_ok=True)
    assert q.status is EvidenceTrustStatus.REJECTED


# ---- F-4: instance selection zero / one / multiple ----

def _acq_fetch(index_items):
    def fetch(url):
        if url.endswith("CIK0000320193.json"):
            return json.dumps({"cik": "320193", "filings": {"recent": {
                "accessionNumber": ["0000320193-26-000020"], "form": ["10-Q"],
                "filingDate": ["2026-07-31"], "primaryDocument": ["aapl.htm"]}}}).encode()
        if url.endswith("index.json"):
            return json.dumps({"directory": {"item": index_items}}).encode()
        if url.endswith("aapl.htm"):
            return b"<html>p</html>"
        if url.endswith("i1_htm.xml"):
            return b"<xbrl>1</xbrl>"
        if url.endswith("i2_htm.xml"):
            return b"<xbrl>2</xbrl>"
        raise RuntimeError("404")
    return fetch


def test_instance_zero_candidates_refused():
    ev = SecEvidenceAcquirer(_acq_fetch([{"name": "a.txt", "type": "text.gif"}])).acquire("320193", "0000320193-26-000020")
    assert ev.refusal_code is AcquisitionRefusal.INSTANCE_NOT_IN_INDEX


def test_instance_one_candidate_ok():
    ev = SecEvidenceAcquirer(_acq_fetch([{"name": "i1_htm.xml", "type": "text.gif"}])).acquire("320193", "0000320193-26-000020")
    assert ev.status.value == "ACQUIRED"


def test_instance_multiple_candidates_refused():
    ev = SecEvidenceAcquirer(_acq_fetch([
        {"name": "i1_htm.xml", "type": "text.gif"},
        {"name": "i2_htm.xml", "type": "text.gif"}])).acquire("320193", "0000320193-26-000020")
    assert ev.refusal_code is AcquisitionRefusal.AMBIGUOUS_INSTANCE


# ---- F-5: ambiguous / order-dependent shard rows ----

def _bind_with_shards(shards):
    recent_empty = {"cik": G_CIK, "filings": {"recent": {
        "accessionNumber": [], "form": [], "filingDate": [], "primaryDocument": []}}}
    return bind_submission_artifact(
        cik=G_CIK, accession=G_ACC, form=G_FORM, filing_date=G_FILED, primary_document=G_DOC,
        artifact_sha256=hashlib.sha256(G_ART).hexdigest(), artifact_bytes=G_ART,
        submissions_bytes=json.dumps(recent_empty).encode(), submissions_shards=shards)


def test_ambiguous_shard_rows_refused():
    a = json.dumps({"cik": G_CIK, "accessionNumber": [G_ACC], "form": [G_FORM],
                    "filingDate": [G_FILED], "primaryDocument": [G_DOC]}).encode()
    b = json.dumps({"cik": G_CIK, "accessionNumber": [G_ACC], "form": [G_FORM],
                    "filingDate": ["2026-01-01"], "primaryDocument": [G_DOC]}).encode()
    r = _bind_with_shards({"s1.json": a, "s2.json": b})
    assert not r.ok and r.refusal_code.value == "AMBIGUOUS_SUBMISSION"


def test_shard_order_does_not_change_result():
    a = json.dumps({"cik": G_CIK, "accessionNumber": [G_ACC], "form": [G_FORM],
                    "filingDate": [G_FILED], "primaryDocument": [G_DOC]}).encode()
    b = json.dumps({"cik": G_CIK, "accessionNumber": [G_ACC], "form": [G_FORM],
                    "filingDate": [G_FILED], "primaryDocument": [G_DOC]}).encode()
    r1 = _bind_with_shards({"s1.json": a, "s2.json": b})
    r2 = _bind_with_shards({"s2.json": b, "s1.json": a})
    assert r1.ok and r2.ok  # identical rows -> not ambiguous
