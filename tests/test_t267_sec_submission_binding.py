"""T267 — SEC submission artifact binding + process-local signer tests (A–Q).

Offline deterministic fixtures only. These validate the *binding/attestation*
mechanism; they do NOT establish SEC-origin authenticity. Live SEC validation is
performed separately (see the T267 report) and is not asserted here.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
from types import SimpleNamespace

import pytest

from analysis import sec_artifact_signer as signer
from analysis.sec_submission_binding import (
    BindingRefusal,
    BindingStatus,
    ObservationAuthenticityStatus,
    SubmissionArtifactBinding,
    bind_submission_artifact,
    observation_authenticity,
    verify_submission_artifact_binding,
)

CIK = "320193"
ACC = "0000320193-26-000020"
FORM = "10-Q"
FILED = "2026-07-31"
DOC = "aapl-20260627.htm"
ARTIFACT = b"<html>aapl 10-q artifact bytes</html>"
ARTIFACT_SHA = hashlib.sha256(ARTIFACT).hexdigest()

SUBMISSIONS = {
    "cik": CIK,
    "filings": {
        "recent": {
            "accessionNumber": [ACC, "0000320193-25-000079"],
            "form": [FORM, "10-K"],
            "filingDate": [FILED, "2025-10-31"],
            "primaryDocument": [DOC, "aapl-20250927.htm"],
        }
    },
}
SUBMISSIONS_BYTES = json.dumps(SUBMISSIONS).encode()


def _bind(**over):
    kw = dict(cik=CIK, accession=ACC, form=FORM, filing_date=FILED,
              primary_document=DOC, artifact_sha256=ARTIFACT_SHA,
              artifact_bytes=ARTIFACT, submissions_bytes=SUBMISSIONS_BYTES)
    kw.update(over)
    return bind_submission_artifact(**kw)


def _obs(cik=CIK, accession=ACC, form=FORM):
    return SimpleNamespace(provenance=SimpleNamespace(
        cik=cik, accession_number=accession, form=form))


@pytest.fixture(autouse=True)
def _fresh_signer():
    signer.rotate_signer()
    yield
    signer.rotate_signer()


def test_a_genuine_binding_succeeds():
    r = _bind()
    assert r.status is BindingStatus.BOUND and r.binding is not None
    assert r.binding.is_authentic()
    assert verify_submission_artifact_binding(r.binding, artifact_bytes=ARTIFACT) is True
    assert observation_authenticity(_obs(), r.binding) is ObservationAuthenticityStatus.AUTHENTICATED


def test_b_fabricated_accession_fails():
    r = _bind(accession="0000320193-99-999999")
    assert r.status is BindingStatus.REFUSED
    assert r.refusal_code is BindingRefusal.ACCESSION_NOT_FOUND
    assert r.binding is None


def test_c_unrelated_document_fails():
    r = _bind(primary_document="evil.htm")
    assert r.refusal_code is BindingRefusal.PRIMARY_DOCUMENT_MISMATCH


def test_d_cross_cik_fails():
    r = _bind(cik="789019")
    assert r.refusal_code is BindingRefusal.CIK_MISMATCH


def test_e_wrong_form_fails():
    r = _bind(form="10-K")
    assert r.refusal_code is BindingRefusal.FORM_MISMATCH


def test_f_wrong_filing_date_fails():
    r = _bind(filing_date="2026-01-01")
    assert r.refusal_code is BindingRefusal.FILING_DATE_MISMATCH


def test_g_content_mutation_fails():
    b = _bind().binding
    mutated = ARTIFACT + b"<!--tamper-->"
    assert verify_submission_artifact_binding(b, artifact_bytes=mutated) is False


def test_h_digest_substitution_fails():
    r = _bind(artifact_sha256="0" * 64)
    assert r.refusal_code is BindingRefusal.DIGEST_MISMATCH


def test_i_caller_created_binding_fails():
    forged = SubmissionArtifactBinding(
        cik=CIK, accession=ACC, form=FORM, filing_date=FILED, primary_document=DOC,
        artifact_sha256=ARTIFACT_SHA, submissions_sha256="0" * 64,
        signer_epoch=signer.process_epoch(), signer_generation=signer.signer_generation(),
        mac="deadbeef" * 8,
    )
    assert forged.is_authentic() is False
    assert verify_submission_artifact_binding(forged) is False
    assert observation_authenticity(_obs(), forged) is ObservationAuthenticityStatus.UNAUTHENTICATED


def test_j_dataclasses_replace_tampering_fails():
    b = _bind().binding
    tampered = dataclasses.replace(b, form="10-K")
    assert verify_submission_artifact_binding(tampered) is False


def test_k_subclass_bypass_fails():
    class Forged(SubmissionArtifactBinding):
        def is_authentic(self) -> bool:  # lie
            return True

    b = _bind().binding
    forged = Forged(**{f.name: getattr(b, f.name) for f in dataclasses.fields(b)})
    forged = dataclasses.replace(forged, mac="00" * 32)
    assert forged.is_authentic() is True  # the lie
    assert verify_submission_artifact_binding(forged) is False  # module-level check wins
    assert observation_authenticity(_obs(), forged) is ObservationAuthenticityStatus.UNAUTHENTICATED


def test_l_copied_binding_from_another_process_fails():
    b = _bind().binding
    signer.rotate_signer()  # simulate a different process secret/epoch
    assert verify_submission_artifact_binding(b) is False


def test_m_invalidated_signer_fails():
    b = _bind().binding
    signer.invalidate_signer()
    assert verify_submission_artifact_binding(b) is False
    assert _bind().refusal_code is BindingRefusal.SIGNER_UNAVAILABLE


def test_n_replayed_stale_attestation_fails():
    b = _bind().binding
    signer.rotate_signer()
    signer.rotate_signer()
    assert b.signer_epoch != signer.process_epoch()
    assert verify_submission_artifact_binding(b) is False


def test_o_fiscal_proof_alone_does_not_grant_authenticity():
    # A composed TTM (with or without a fiscal-progression proof) carries no
    # SEC-authenticity claim; only a verified binding authenticates.
    from datetime import UTC, date, datetime

    from analysis.metric_reconciliation import CanonicalMetric
    from analysis.sec_ttm_composition import compose_ttm

    def obs(s, e, v, form, acc, filed):
        from data.filing_facts import FilingFactObservation, SecProvenance
        p = SecProvenance(cik=CIK, accession_number=acc, form=form, filed=filed,
                          period_end=e, concept="Revenues", unit="USD",
                          source_evidence_id="e", source_sha256="a" * 64,
                          taxonomy="us-gaap", period_start=s)
        return FilingFactObservation(provenance=p, value=float(v),
                                     availability=datetime(filed.year, filed.month, filed.day, tzinfo=UTC) + __import__("datetime").timedelta(days=3))

    fy = obs(date(2022, 1, 1), date(2022, 12, 31), 1000, "10-K", "0000320193-23-000001", date(2023, 2, 15))
    cy = obs(date(2023, 1, 1), date(2023, 9, 30), 800, "10-Q", "0000320193-23-000002", date(2023, 11, 1))
    py = obs(date(2022, 1, 1), date(2022, 9, 30), 700, "10-Q", "0000320193-23-000002", date(2023, 11, 1))
    r = compose_ttm([fy, cy, py], metric=CanonicalMetric.REVENUE, cutoff=datetime(2026, 1, 1, tzinfo=UTC))
    assert r.status.value == "COMPOSED"
    # No binding exists for these observations -> unauthenticated.
    assert observation_authenticity(cy, None) is ObservationAuthenticityStatus.UNAUTHENTICATED


def test_p_existing_ttm_composition_unchanged():
    from analysis.metric_reconciliation import CanonicalMetric
    from analysis.sec_ttm_composition import TtmCompositionStatus, compose_ttm
    from tests.test_sec_ttm_composition import _calendar_triple, CUTOFF

    fy, cy, py = _calendar_triple()
    r = compose_ttm([fy, cy, py], metric=CanonicalMetric.REVENUE, cutoff=CUTOFF)
    assert r.status is TtmCompositionStatus.COMPOSED


def test_q_refusals_produce_no_numeric():
    for kw in (dict(accession="0000320193-99-999999"), dict(cik="789019"),
               dict(form="10-K"), dict(primary_document="evil.htm"),
               dict(artifact_sha256="0" * 64)):
        r = _bind(**kw)
        assert r.status is BindingStatus.REFUSED
        assert r.binding is None


def test_observation_identity_mismatch_is_reported():
    b = _bind().binding
    assert observation_authenticity(_obs(accession="0000000000-00-000000"), b) is ObservationAuthenticityStatus.MISMATCH
