"""T273 — amendments required by the independent T272 Role-B audit.

A. XBRL instance subclass-forgery regression (require_instance=True).
B. Explicit signer capability-boundary documentation test (F-2).

These are test/documentation amendments only; no production wiring.
"""

from __future__ import annotations

import hashlib
import json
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
    SubmissionArtifactBinding,
    bind_submission_artifact,
    bind_xbrl_instance,
)
from analysis.valuation_qualification import (
    QualificationStatus,
    qualify_fact_with_sec_evidence,
)

CIK = "320193"
ACC = "0000320193-26-000020"
FORM = "10-Q"
FILED = "2026-07-31"
DOC = "aapl.htm"
ART = b"<html>primary</html>"
INST = "aapl-20260627_htm.xml"
INST_BYTES = b"<xbrl>instance</xbrl>"
INDEX = json.dumps({"directory": {"item": [
    {"name": INST, "type": "EX-101.INS"}]}}).encode()
SUB = json.dumps({"cik": CIK, "filings": {"recent": {
    "accessionNumber": [ACC], "form": [FORM], "filingDate": [FILED],
    "primaryDocument": [DOC]}}}).encode()


@pytest.fixture(autouse=True)
def _fresh_signer():
    signer.rotate_signer()
    yield
    signer.rotate_signer()


def _obs(cik=CIK, accession=ACC, form=FORM):
    return SimpleNamespace(provenance=SimpleNamespace(
        cik=cik, accession_number=accession, form=form))


def _real_obs():
    from data.filing_facts import FilingFactObservation, SecProvenance
    p = SecProvenance(cik=CIK, accession_number=ACC, form=FORM, filed=date(2026, 7, 31),
                      period_end=date(2026, 6, 27), concept="Revenues", unit="USD",
                      source_evidence_id="e", source_sha256="a" * 64, taxonomy="us-gaap",
                      period_start=date(2026, 1, 1))
    return FilingFactObservation(provenance=p, value=100.0,
                                 availability=datetime(2026, 8, 1, 4, 0, tzinfo=UTC))


def _genuine():
    sub = bind_submission_artifact(
        cik=CIK, accession=ACC, form=FORM, filing_date=FILED, primary_document=DOC,
        artifact_sha256=hashlib.sha256(ART).hexdigest(), artifact_bytes=ART,
        submissions_bytes=SUB).binding
    inst = bind_xbrl_instance(
        cik=CIK, accession=ACC, form=FORM, filing_date=FILED,
        instance_document=INST, instance_sha256=hashlib.sha256(INST_BYTES).hexdigest(),
        instance_bytes=INST_BYTES, submissions_bytes=SUB, index_bytes=INDEX).binding
    return sub, inst


def _forged_instance(genuine_instance, victim_cik="789019"):
    class ForgedInstance(SubmissionArtifactBinding):
        def __init__(self):
            object.__setattr__(self, "_g", genuine_instance)

        def canonical_payload(self):
            return self._g.canonical_payload()

        @property
        def cik(self):
            return victim_cik.zfill(10)

        @property
        def accession(self):
            return "0001193125-26-436133"

        @property
        def artifact_kind(self):
            return "xbrl_instance"

        @property
        def signer_epoch(self):
            return self._g.signer_epoch

        @property
        def mac(self):
            return self._g.mac

    return ForgedInstance()


# ---- A: XBRL instance subclass-forgery regression ----

def test_genuine_submission_and_instance_qualify():
    sub, inst = _genuine()
    q = qualify_sec_evidence(_obs(), binding=sub, artifact_bytes=ART,
                             fiscal_progression_ok=True, instance_binding=inst,
                             instance_bytes=INST_BYTES, require_instance=True)
    assert q.status is EvidenceTrustStatus.PROCESS_ATTESTED and q.qualified


def test_instance_subclass_forgery_rejected():
    sub, inst = _genuine()
    forged = _forged_instance(inst)
    q = qualify_sec_evidence(_obs(), binding=sub, artifact_bytes=ART,
                             fiscal_progression_ok=True, instance_binding=forged,
                             instance_bytes=INST_BYTES, require_instance=True)
    assert q.status is EvidenceTrustStatus.REJECTED
    assert q.refusal_code is SecEvidenceRefusal.INVALID_BINDING
    assert not q.qualified


def test_instance_subclass_forgery_rejected_via_composition():
    sub, inst = _genuine()
    forged = _forged_instance(inst)
    res = qualify_fact_with_sec_evidence(
        input_name="revenue", observation=_real_obs(), cutoff=datetime(2027, 1, 1, tzinfo=UTC),
        mapping_decision=None, require_concept_mapping=False,
        sec_binding=sub, artifact_bytes=ART, fiscal_progression_ok=True,
        instance_binding=forged, instance_bytes=INST_BYTES, require_instance=True,
    )
    assert res.status is QualificationStatus.REJECTED
    assert res.sec_evidence is not None and not res.sec_evidence.qualified


def test_instance_identity_mismatch_rejected():
    # A genuine instance binding for a different accession is not accepted for this one.
    sub, inst = _genuine()
    other = _forged_instance(inst)  # overrides accession to a victim filing
    q = qualify_sec_evidence(_obs(), binding=sub, artifact_bytes=ART,
                             fiscal_progression_ok=True, instance_binding=other,
                             instance_bytes=INST_BYTES, require_instance=True)
    assert q.status is EvidenceTrustStatus.REJECTED


# ---- B: signer capability boundary (documented limitation, not a guarantee) ----

def test_sign_capability_boundary_is_a_documented_limitation():
    # _sign and _ISSUER are ordinary module-level names; underscore/__all__ are not
    # a security boundary. Minting works in-process by design; this is a LIMITATION,
    # not a security guarantee, and not an SEC signature / SEC-origin proof.
    assert hasattr(signer, "_sign")
    assert hasattr(signer, "_ISSUER")
    assert "_sign" not in signer.__all__  # not "public API", but still importable

    unsigned = SubmissionArtifactBinding(
        cik="0000000000", accession="0000000000-00-000000", form="10-K",
        filing_date="1999-01-01", primary_document="x.htm", artifact_sha256="0" * 64,
        submissions_sha256="0" * 64, signer_epoch=signer.process_epoch(),
        signer_generation=signer.signer_generation(), mac="")
    mac, epoch = signer._sign(unsigned.canonical_payload())
    minted = SubmissionArtifactBinding(
        cik=unsigned.cik, accession=unsigned.accession, form=unsigned.form,
        filing_date=unsigned.filing_date, primary_document=unsigned.primary_document,
        artifact_sha256=unsigned.artifact_sha256, submissions_sha256=unsigned.submissions_sha256,
        signer_epoch=epoch, signer_generation=unsigned.signer_generation, mac=mac)
    # Within the current process this verifies — the documented capability boundary.
    assert signer.verify_payload(minted.canonical_payload(), minted.mac, minted.signer_epoch)
