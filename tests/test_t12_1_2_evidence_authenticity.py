"""T12.1.2 — evidence authenticity and canonical fingerprint integrity.

The T12.1.1 audit proved that a *sealed* assessment cannot be edited. It did
not prove the sealed assessment was ever *issued*: a caller could construct
``SegmentProvenance`` records with every flag set, wrap them in an assessment
and call the public ``seal()``. Integrity is not authenticity.

This suite pins the boundary between the two:

* §A  public construction cannot manufacture eligibility;
* §B  unauthorized issuance (constructors, duck types, dicts, copies,
      serialization, cross-result reuse, forged identity) all fail closed;
* §C  authorized verifier issuance still reaches formal standing;
* §D  post-issuance mutation of every evidence field fails closed;
* §E  the canonical fingerprint is deterministic and collision-resistant;
* §F  downstream — the formal-evidence API is authoritative and APPROXIMATE
      never enters consensus.
"""
from __future__ import annotations

import copy
import dataclasses
import json
import os
import pickle
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from tests._snapshot_support import snapshot_pinned


@pytest.fixture(scope="module", autouse=True)
def _pin_snapshot_env():
    with snapshot_pinned():
        yield

FIXTURE_DIR = Path(__file__).resolve().parent / "fixtures" / "frozen_20261123" / "yahoo_finance"

_ACCESSION = "0000000000-99-000020"
_MULTIPLE_ACCESSION = "0000000000-99-000777"


# ---------------------------------------------------------------------------
# Fixtures and helpers
# ---------------------------------------------------------------------------
@pytest.fixture(scope="module")
def v_data():
    from data.providers import YahooFinanceProvider

    return YahooFinanceProvider._data_from_jsonable(
        json.loads((FIXTURE_DIR / "V_20261123.json").read_text())
    )


@pytest.fixture(scope="module")
def conglomerate_profile(v_data):
    from classification.classifier import MODELS_BY_TYPE, BusinessType
    from classification.ml_classifier import MLHybridClassifier

    prof = MLHybridClassifier().classify(v_data)
    prof.business_type = "Conglomerate"
    prof.is_hybrid_classification = False
    prof.classification_confidence = 0.90
    prof.classification_status = "confident"
    prof.applicable_models = list(MODELS_BY_TYPE[BusinessType.CONGLOMERATE])
    return prof


class _RevenueOnlyResolver:
    """Attests revenue only — mirrors every production resolver (T11)."""

    authority = "t12_1_2_revenue_only"

    def verify(self, *, reference, ticker, claimed_period, label=None):
        from analysis.segment_provenance import SourceVerification

        if _ACCESSION not in (reference or ""):
            return SourceVerification(reference_kind="sec_accession", reasons=["no accession"])
        return SourceVerification(
            verified=True,
            reference_kind="sec_accession",
            resolved_accession=_ACCESSION,
            resolved_period="2025-09-30",
            resolved_form="10-K",
            segment_associated=True,
            verified_values={"revenue": _STATED.get(str(label or "").strip().lower())},
            authority=self.authority,
            reasons=["revenue attested"],
        )


class _MultipleAttestingResolver:
    """Attests revenue *and* a comparator multiple for one accession.

    This is the positive-control producer. No production resolver does this
    today; the point is to prove the authorized path can reach formal standing
    when a verifier genuinely issues it.
    """

    authority = "t12_1_2_multiple_attesting"
    verifiable_metrics = frozenset({"revenue", "multiple"})

    def verify(self, *, reference, ticker, claimed_period, label=None):
        from analysis.segment_provenance import SourceVerification

        if _MULTIPLE_ACCESSION not in (reference or ""):
            return SourceVerification(reference_kind="sec_accession", reasons=["no accession"])
        stated = _STATED.get(str(label or "").strip().lower())
        if stated is None:
            return SourceVerification(
                verified=True,
                reference_kind="sec_accession",
                resolved_accession=_MULTIPLE_ACCESSION,
                segment_associated=True,
                verified_values={},
                authority=self.authority,
            )
        return SourceVerification(
            verified=True,
            reference_kind="sec_accession",
            resolved_accession=_MULTIPLE_ACCESSION,
            resolved_period="2025-09-30",
            resolved_form="10-K",
            segment_associated=True,
            verified_values={
                "revenue": stated,
                "multiple": _ATTESTED_MULTIPLE[str(label or "").strip().lower()],
            },
            verified_multiple_basis="EV/Revenue",
            authority=self.authority,
            reasons=["revenue and comparator multiple attested"],
        )


_STATED = {
    "data processing": 1.0e10,
    "transactions": 8.0e9,
}

#: Per-label comparator multiples the attesting resolver issues. They must
#: differ: a uniform multiple collapses the sum-of-parts to a company-wide
#: restatement, which a separate guard already rejects.
_ATTESTED_MULTIPLE = {
    "data processing": 30.0,
    "transactions": 12.5,
}


def _segments(accession=_ACCESSION, multiples=None):
    multiples = multiples or dict(_ATTESTED_MULTIPLE)
    return [
        {
            "label": "Data Processing",
            "segment_ev": 1.0e10 * multiples["data processing"],
            "revenue": 1.0e10,
            "applied_multiple": multiples["data processing"],
            "multiple_basis": "EV/Revenue",
            "source": f"SEC: {accession}",
            "as_of": "2025-09-30",
            "independent": True,
            "activity": "Card network data processing",
        },
        {
            "label": "Transactions",
            "segment_ev": 8.0e9 * multiples["transactions"],
            "revenue": 8.0e9,
            "applied_multiple": multiples["transactions"],
            "multiple_basis": "EV/Revenue",
            "source": f"SEC: {accession}",
            "as_of": "2025-09-30",
            "independent": True,
            "activity": "Cross-border money transfer",
        },
    ]


def _run(v_data, profile, verifier, segments=None):
    from models.sotp import SOTPModel

    model = SOTPModel()
    model._source_verifier = verifier
    return model.run(v_data, profile, segments=segments or _segments())


def _issued_sotp(v_data, profile):
    """A SOTP result whose authority is a genuine, verifier-issued assessment."""
    return _run(v_data, profile, _MultipleAttestingResolver(), _segments(_MULTIPLE_ACCESSION))


def _unverified_sotp(v_data, profile):
    return _run(v_data, profile, _RevenueOnlyResolver())


def _eligible_record(label, fingerprint, **overrides):
    from analysis.segment_provenance import SegmentProvenance

    kwargs = dict(
        label=label,
        source_present=True,
        source_reference_well_formed=True,
        source_authoritatively_verified=True,
        segment_associated=True,
        value_bound=True,
        ev_bound=True,
        period_validated=True,
        methodology_validated=True,
        multiple_evidence_verified=True,
        evidence_fingerprint=fingerprint,
        economic_activity_validated=True,
        valuation_basis_validated=True,
        reconciliation_validated=True,
        verified_value=1.0e10,
        valued_value=1.0e10,
        expected_ev=1.0e10,
        valued_ev=1.0e10,
    )
    kwargs.update(overrides)
    return SegmentProvenance(**kwargs)


def _hand_built_assessment():
    """The attack the audit used: public constructors plus the public seal()."""
    from analysis.segment_provenance import SegmentProvenanceAssessment

    assessment = SegmentProvenanceAssessment(
        segments=(
            _eligible_record("A", "fp-a"),
            _eligible_record("B", "fp-b"),
        )
    )
    return dataclasses.replace(assessment, content_seal=assessment.seal())


# ---------------------------------------------------------------------------
# A. Public construction cannot manufacture formal eligibility
# ---------------------------------------------------------------------------
def test_a1_public_construction_plus_seal_is_not_formally_eligible():
    forged = _hand_built_assessment()
    # Every content-level check passes — it really is intact and really does
    # recompute every segment as eligible...
    assert forged.is_intact() is True
    assert all(s.formally_eligible for s in forged.segments)
    # ...and yet it is not evidence, because no verifier issued it.
    assert forged.formal_eligibility() is False


def test_a2_hand_built_assessment_does_not_become_evidence_on_a_result():
    from config import SolverStatus
    from models.base import ValuationResult

    forged = _hand_built_assessment()
    result = ValuationResult(
        model_name="SOTP",
        status=SolverStatus.SOLVED,
        value_per_share=100.0,
        breakdown={"segments_detail": []},
        evidence_authority=forged,
    )
    assert result.is_formal_evidence() is False


def test_a3_seal_never_elevates_an_untrusted_assessment():
    """Calling seal() repeatedly must not accumulate authority."""
    forged = _hand_built_assessment()
    for _ in range(3):
        forged = dataclasses.replace(forged, content_seal=forged.seal())
        assert forged.formal_eligibility() is False


# ---------------------------------------------------------------------------
# B. Unauthorized issuance fails closed
# ---------------------------------------------------------------------------
def test_b1_direct_constructor_with_all_flags_true_is_refused():
    forged = _hand_built_assessment()
    assert forged.formal_eligibility() is False


def test_b2_duck_typed_lookalike_is_refused(v_data, conglomerate_profile):
    from config import SolverStatus
    from models.base import ValuationResult

    lookalike = SimpleNamespace(
        formal_eligibility=lambda: True,
        is_intact=lambda: True,
        matches_segment_payload=lambda payload: True,
        segments=(),
    )
    result = ValuationResult(
        model_name="SOTP",
        status=SolverStatus.SOLVED,
        value_per_share=100.0,
        breakdown={"segments_detail": []},
        evidence_authority=lookalike,
    )
    assert result.is_formal_evidence() is False


def test_b3_modified_reporting_dict_confers_nothing(v_data, conglomerate_profile):
    res = _unverified_sotp(v_data, conglomerate_profile)
    res.breakdown["segment_provenance"] = {
        "all_formally_eligible": True,
        "n_formally_eligible": 2,
        "all_validated": True,
        "formal_eligibility": True,
    }
    res.breakdown["multiple_evidence_verified"] = True
    res.breakdown["formal_evidence"] = True
    assert res.is_formal_evidence() is False


def test_b4_replaced_assessment_object_is_refused(v_data, conglomerate_profile):
    res = _unverified_sotp(v_data, conglomerate_profile)
    genuine = res.evidence_authority
    # Ordinary assignment is refused outright on a finalized result, so reach
    # past the ergonomic guard with ``object.__setattr__`` — the arbitrary
    # in-process path the boundary does not claim to stop. The payload
    # fingerprint must still refuse the swap.
    object.__setattr__(res, "evidence_authority", _hand_built_assessment())
    assert res.is_formal_evidence() is False
    # The genuine one is not evidence either — this set has no attested multiple.
    object.__setattr__(res, "evidence_authority", genuine)
    assert res.is_formal_evidence() is False


def test_b5_copy_and_deepcopy_do_not_restore_authorization(v_data, conglomerate_profile):
    res = _issued_sotp(v_data, conglomerate_profile)
    assert res.is_formal_evidence() is True

    for clone in (copy.copy(res.evidence_authority), copy.deepcopy(res.evidence_authority)):
        assert clone.formal_eligibility() is False
        # The seal survives the copy, which is what makes the failure about
        # authenticity rather than integrity.
        assert clone.is_intact() is True

    cloned_result = copy.deepcopy(res)
    assert cloned_result.is_formal_evidence() is False


def test_b6_pickling_does_not_restore_authorization(v_data, conglomerate_profile):
    res = _issued_sotp(v_data, conglomerate_profile)
    assert res.is_formal_evidence() is True
    revived = pickle.loads(pickle.dumps(res.evidence_authority))
    assert revived.formal_eligibility() is False


def test_b7_serialization_round_trip_does_not_restore_authorization(
    v_data, conglomerate_profile
):
    from analysis.segment_provenance import SegmentProvenanceAssessment

    res = _issued_sotp(v_data, conglomerate_profile)
    payload = json.loads(json.dumps(res.evidence_authority.as_dict()))
    # ``as_dict`` is a reporting view: its keys are not constructor arguments,
    # which is itself part of the boundary. Rebuilding from the report cannot
    # recreate the object, and the receipt is absent in any case.
    assert "_issuance" not in payload
    with pytest.raises(TypeError):
        SegmentProvenanceAssessment(**payload)


def test_b8_forged_issuance_receipt_is_rejected(v_data, conglomerate_profile):
    forged = _hand_built_assessment()
    for guess in ("", "0" * 64, "deadbeef", forged.content_seal):
        object.__setattr__(forged, "_issuance", guess)
        assert forged.formal_eligibility() is False


def test_b9_cross_result_reuse_of_an_issued_assessment(v_data, conglomerate_profile):
    """An issued assessment is bound to the segments it was computed from."""
    issued = _issued_sotp(v_data, conglomerate_profile)
    other = _unverified_sotp(v_data, conglomerate_profile)

    # The two results have genuinely different evidence (attested multiples vs
    # revenue-only), so the assessment computed for one does not describe the
    # other's payload.
    assert issued.evidence_authority.matches_segment_payload(
        other.breakdown["segments_detail"]
    ) is False

    # Planting it on the other result does not grant standing there either.
    # Ordinary assignment is refused on a finalized result, so bypass the
    # ergonomic guard; the fingerprint still has to refuse the transplant.
    object.__setattr__(other, "evidence_authority", issued.evidence_authority)
    assert other.is_formal_evidence() is False

    # A distinct assessment object carrying the same content has no receipt.
    transplant = dataclasses.replace(issued.evidence_authority)
    assert transplant.formal_eligibility() is False


def test_b10_forged_evidence_identity_breaks_the_binding(v_data, conglomerate_profile):
    res = _unverified_sotp(v_data, conglomerate_profile)
    authority = res.evidence_authority
    # Rewrite the recorded fingerprint of a segment: the payload no longer
    # re-derives to it.
    res.breakdown["segments_detail"][0]["source"] = "SEC: 0000000000-99-999999"
    assert authority.matches_segment_payload(res.breakdown["segments_detail"]) is False


def test_b11_issuance_registry_does_not_leak():
    """The registry must not grow one entry per assessment ever created."""
    import gc

    from analysis.segment_provenance import _ISSUED, _assess_with_verifier
    from models.sotp import SOTPSegment

    def build():
        objects = [
            SOTPSegment(
                label=s["label"],
                segment_ev=s["segment_ev"],
                revenue=s["revenue"],
                applied_multiple=s["applied_multiple"],
                multiple_basis=s["multiple_basis"],
                source=s["source"],
                as_of=s["as_of"],
                independent=True,
                activity=s["activity"],
            )
            for s in _segments(accession=_MULTIPLE_ACCESSION)
        ]
        return _assess_with_verifier(
            objects, ticker="V", verifier=_MultipleAttestingResolver()
        )

    gc.collect()
    baseline = len(_ISSUED)
    issued = build()
    assert len(_ISSUED) == baseline + 1
    assert issued.formal_eligibility() is True
    del issued
    gc.collect()
    assert len(_ISSUED) == baseline


# ---------------------------------------------------------------------------
# C. Authorized issuance still works
# ---------------------------------------------------------------------------
def test_c1_authorized_issuance_reaches_formal_eligibility(v_data, conglomerate_profile):
    res = _issued_sotp(v_data, conglomerate_profile)
    authority = res.evidence_authority

    assert authority.formal_eligibility() is True
    assert authority.is_intact() is True
    assert authority.matches_segment_payload(res.breakdown["segments_detail"]) is True
    assert res.is_formal_evidence() is True


def test_c2_authorized_result_carries_a_valid_seal(v_data, conglomerate_profile):
    res = _issued_sotp(v_data, conglomerate_profile)
    assert res.evidence_authority.content_seal
    assert res.evidence_authority.content_seal == res.evidence_authority.seal()


def test_c3_authorized_sotp_computes_a_value(v_data, conglomerate_profile):
    res = _issued_sotp(v_data, conglomerate_profile)
    assert res.is_success() is True
    assert res.value_per_share is not None and res.value_per_share > 0


def test_c4_authorized_result_enters_model_agreement(v_data, conglomerate_profile):
    from analysis.model_agreement import ModelAgreementAnalyzer
    from models.router import ModelRouter

    res = _issued_sotp(v_data, conglomerate_profile)
    pool = {
        k: v for k, v in ModelRouter().run_all(v_data, conglomerate_profile).items()
        if k != "SOTP"
    }
    pool["SOTP"] = res
    ma = ModelAgreementAnalyzer().analyze(
        pool, v_data.market.current_price, data=v_data, profile=conglomerate_profile
    )
    assert "SOTP" in ma.model_weights
    assert "SOTP" not in ma.display_only_models


def test_c5_revenue_only_verifier_keeps_the_fail_closed_policy(v_data, conglomerate_profile):
    """The production-shaped resolver cannot reach eligibility — by design."""
    res = _unverified_sotp(v_data, conglomerate_profile)
    assert res.evidence_authority.formal_eligibility() is False
    assert res.is_formal_evidence() is False


# ---------------------------------------------------------------------------
# D. Mutation after issuance fails closed
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "attr,value",
    [
        ("source_authoritatively_verified", False),
        ("segment_associated", False),
        ("value_bound", False),
        ("ev_bound", False),
        ("period_validated", False),
        ("methodology_validated", False),
        ("multiple_evidence_verified", False),
        ("economic_activity_validated", False),
        ("valuation_basis_validated", False),
        ("reconciliation_validated", False),
        ("evidence_fingerprint", "0" * 64),
        ("valued_value", 1.0),
        ("verified_value", 1.0),
        ("expected_ev", 1.0),
        ("valued_ev", 1.0),
    ],
)
def test_d1_segment_mutation_breaks_eligibility(
    v_data, conglomerate_profile, attr, value
):
    res = _issued_sotp(v_data, conglomerate_profile)
    assert res.is_formal_evidence() is True
    object.__setattr__(res.evidence_authority.segments[0], attr, value)
    assert res.is_formal_evidence() is False


def test_d2_swapping_a_segment_record_breaks_eligibility(v_data, conglomerate_profile):
    from models.sotp import SOTPSegment

    res = _issued_sotp(v_data, conglomerate_profile)
    original = res.evidence_authority.segments[0]
    replacement = SOTPSegment(
        label=original.label,
        segment_ev=original.valued_ev,
        revenue=original.valued_value,
        applied_multiple=999.0,
        multiple_basis="EV/Revenue",
        source="SEC: 0000000000-99-000777",
        as_of="2025-09-30",
        independent=True,
        activity="Card network data processing",
    )
    segments = (replacement,) + res.evidence_authority.segments[1:]
    object.__setattr__(res.evidence_authority, "segments", segments)
    assert res.evidence_authority.formal_eligibility() is False


def test_d3_payload_mutation_is_detected(v_data, conglomerate_profile):
    res = _issued_sotp(v_data, conglomerate_profile)
    res.breakdown["segments_detail"][0]["segment_ev"] *= 50.0
    assert res.evidence_authority.matches_segment_payload(
        res.breakdown["segments_detail"]
    ) is False
    assert res.is_formal_evidence() is False


def test_d4_attested_multiple_must_match_the_applied_multiple():
    """A verifier attesting 30× must not authorize a caller-applied 999×."""
    from analysis.segment_provenance import _assess_with_verifier
    from models.sotp import SOTPSegment

    # The resolver attests 30× for this segment; apply a *plausible* but
    # different 25× with a self-consistent EV. The EV identity holds and
    # revenue is verified, so only the attestation binding can catch it.
    inflated = _segments(accession=_MULTIPLE_ACCESSION)
    inflated[0]["segment_ev"] = 1.0e10 * 25.0
    inflated[0]["applied_multiple"] = 25.0
    objects = [
        SOTPSegment(
            label=s["label"],
            segment_ev=s["segment_ev"],
            revenue=s["revenue"],
            applied_multiple=s["applied_multiple"],
            multiple_basis=s["multiple_basis"],
            source=s["source"],
            as_of=s["as_of"],
            independent=True,
            activity=s["activity"],
        )
        for s in inflated
    ]
    assessment = _assess_with_verifier(
        objects, ticker="V", verifier=_MultipleAttestingResolver()
    )
    assert assessment.formal_eligibility() is False
    assert any("attested multiple" in r for r in assessment.segments[0].reasons)


def test_d5_nan_and_infinity_are_refused(v_data, conglomerate_profile):
    res = _issued_sotp(v_data, conglomerate_profile)
    for bad in (float("nan"), float("inf"), float("-inf")):
        probe = copy.copy(res.evidence_authority)
        object.__setattr__(probe, "segments", res.evidence_authority.segments)
        object.__setattr__(probe.segments[0], "valued_value", bad)
        assert probe.formal_eligibility() is False
        # restore for the next iteration
        object.__setattr__(res.evidence_authority.segments[0], "valued_value", 1.0e10)


# ---------------------------------------------------------------------------
# E. Canonical fingerprint
# ---------------------------------------------------------------------------
def test_e1_float_representation_noise_collapses():
    from analysis.segment_provenance import _canonical_number

    assert _canonical_number(0.1 + 0.2) == _canonical_number(0.3)
    assert _canonical_number(0.1 + 0.2) == "0.3"


def test_e2_equivalent_numeric_representations_agree():
    from analysis.segment_provenance import _canonical_number

    assert _canonical_number(180_000_000_000) == _canonical_number(1.8e11)
    assert _canonical_number(18) == _canonical_number(18.0)
    assert _canonical_number(-0.0) == _canonical_number(0.0) == "0"


def test_e3_materially_different_values_do_not_collide():
    from analysis.segment_provenance import _canonical_number

    pairs = [
        (1.0e10, 1.0e10 + 1),
        (18.0, 18.001),
        (18.0, 18.0001),
        (1.0e10, 1.0e10 * 1.0001),
        (1.0e14, 1.0e14 + 1.0e6),
    ]
    for a, b in pairs:
        assert _canonical_number(a) != _canonical_number(b), (a, b)


def test_e4_nan_and_infinity_get_a_stable_sentinel_and_are_not_finite():
    from analysis.segment_provenance import _canonical_number, _is_finite_number

    assert _canonical_number(float("nan")) == _canonical_number(float("inf"))
    assert not _is_finite_number(float("nan"))
    assert not _is_finite_number(float("inf"))
    assert not _is_finite_number(True)
    assert not _is_finite_number(None)
    assert _is_finite_number(1.0)


def test_e5_none_is_distinct_from_zero():
    from analysis.segment_provenance import _canonical_number

    assert _canonical_number(None) is None
    assert _canonical_number(0) == "0"


def test_e6_bool_is_rejected_as_a_numeric_input():
    from analysis.segment_provenance import _canonical_number

    with pytest.raises(TypeError):
        _canonical_number(True)


def test_e7_live_and_serialized_fingerprints_agree_precision_edge_cases():
    """The former false-negative: unrounded live value vs rounded payload."""
    from analysis.segment_provenance import (
        _PayloadView,
        segment_evidence_fingerprint,
    )
    from models.sotp import SOTPSegment

    cases = [
        dict(segment_ev=0.1 + 0.2, revenue=0.1, applied_multiple=3.0),
        dict(segment_ev=1.0e10 + 0.987654, revenue=8.0e9 + 0.123456, applied_multiple=18.0),
        dict(segment_ev=100.0000000001, revenue=5.55555555555, applied_multiple=18.0),
    ]
    for c in cases:
        seg = SOTPSegment(
            label="X",
            multiple_basis="EV/Revenue",
            source=f"SEC: {_ACCESSION}",
            as_of="2025-09-30",
            independent=True,
            activity="t",
            **c,
        )
        assert segment_evidence_fingerprint(seg) == segment_evidence_fingerprint(
            _PayloadView(seg.as_dict())
        )


def test_e8_fingerprint_is_deterministic_across_processes_and_hashseeds():
    """Different PYTHONHASHSEED values must not change the digest."""
    script = (
        "import sys; sys.path.insert(0,'.');"
        "from analysis.segment_provenance import segment_evidence_fingerprint;"
        "from models.sotp import SOTPSegment;"
        "s=SOTPSegment(label='X',segment_ev=1.8e11,revenue=1.0e10,applied_multiple=18.0,"
        "multiple_basis='EV/Revenue',source='SEC: 0000000000-99-000020',"
        "as_of='2025-09-30',independent=True,activity='t');"
        "print(segment_evidence_fingerprint(s))"
    )
    digests = set()
    for seed in ("0", "1", "12345", "random"):
        env = dict(os.environ, PYTHONHASHSEED=seed)
        out = subprocess.run(
            [sys.executable, "-c", script],
            cwd=str(Path(__file__).resolve().parent.parent),
            env=env,
            capture_output=True,
            text=True,
            check=True,
        )
        digests.add(out.stdout.strip())
    assert len(digests) == 1
    assert digests.pop()


def test_e9_precision_fix_does_not_admit_a_mutated_value(v_data, conglomerate_profile):
    """The fix must not turn a real difference into a false acceptance."""
    res = _issued_sotp(v_data, conglomerate_profile)
    res.breakdown["segments_detail"][0]["revenue"] = 1.0e10 * 1.0001
    assert res.is_formal_evidence() is False


# ---------------------------------------------------------------------------
# F. Downstream behaviour
# ---------------------------------------------------------------------------
def test_f1_formal_evidence_api_is_the_authoritative_check(v_data, conglomerate_profile):
    """Eligibility must be answered by is_formal_evidence(), not by a dict."""
    issued = _issued_sotp(v_data, conglomerate_profile)
    unverified = _unverified_sotp(v_data, conglomerate_profile)
    assert issued.is_formal_evidence() is True
    assert unverified.is_formal_evidence() is False
    # The reporting dict can claim anything; it is not consulted.
    assert unverified.breakdown["segment_provenance"]["all_formally_eligible"] is False


def test_f2_approximate_sotp_never_enters_formal_consensus(v_data, conglomerate_profile):
    from analysis.model_agreement import ModelAgreementAnalyzer
    from models.router import ModelRouter

    res = _unverified_sotp(v_data, conglomerate_profile)
    assert res.status.name == "APPROXIMATE"
    base = {
        k: v for k, v in ModelRouter().run_all(v_data, conglomerate_profile).items()
        if k != "SOTP"
    }
    with_sotp = dict(base, SOTP=res)
    ma = ModelAgreementAnalyzer().analyze(
        with_sotp, v_data.market.current_price, data=v_data, profile=conglomerate_profile
    )
    assert "SOTP" in ma.display_only_models
    assert "SOTP" not in ma.model_weights


def test_f3_excluded_models_never_retain_weights(v_data, conglomerate_profile):
    from analysis.model_agreement import ModelAgreementAnalyzer

    res = _unverified_sotp(v_data, conglomerate_profile)
    ma = ModelAgreementAnalyzer().analyze(
        {"SOTP": res}, v_data.market.current_price, data=v_data, profile=conglomerate_profile
    )
    for name in ma.display_only_models:
        assert name not in ma.model_weights


class _FixedMultipleResolver:
    """Attests a caller-supplied revenue/multiple table for one accession."""

    authority = "t12_1_2_fixed_multiple"
    verifiable_metrics = frozenset({"revenue", "multiple"})

    def __init__(self, table):
        self._table = table

    def verify(self, *, reference, ticker, claimed_period, label=None):
        from analysis.segment_provenance import SourceVerification

        if _MULTIPLE_ACCESSION not in (reference or ""):
            return SourceVerification(reference_kind="sec_accession", reasons=["no accession"])
        entry = self._table.get(str(label or "").strip().lower())
        if entry is None:
            return SourceVerification(
                verified=True,
                reference_kind="sec_accession",
                resolved_accession=_MULTIPLE_ACCESSION,
                segment_associated=True,
                verified_values={},
                authority=self.authority,
            )
        revenue, multiple = entry
        return SourceVerification(
            verified=True,
            reference_kind="sec_accession",
            resolved_accession=_MULTIPLE_ACCESSION,
            resolved_period="2025-09-30",
            resolved_form="10-K",
            segment_associated=True,
            verified_values={"revenue": revenue, "multiple": multiple},
            verified_multiple_basis="EV/Revenue",
            authority=self.authority,
            reasons=["revenue and comparator multiple attested"],
        )


def test_e10_precision_false_negative_is_gone_end_to_end(v_data, conglomerate_profile):
    """T12.1.1R Finding 1: a valid result was refused because the fingerprint
    was taken from the unrounded live segment but re-derived from a rounded
    payload. Values that do not survive 2dp/3dp rounding must now round-trip."""
    # The old payload rounded ``applied_multiple`` to 3dp, so a peer-median
    # multiple with more precision than that re-derived to a different digest.
    m_a, m_b = 30.123456789, 12.678901234
    noisy = _segments(accession=_MULTIPLE_ACCESSION, multiples={
        "data processing": m_a,
        "transactions": m_b,
    })
    noisy[0]["segment_ev"] = 1.0e10 * m_a
    resolver = _FixedMultipleResolver({
        "data processing": (1.0e10, m_a),
        "transactions": (8.0e9, m_b),
    })
    res = _run(v_data, conglomerate_profile, resolver, noisy)
    authority = res.evidence_authority
    assert authority.matches_segment_payload(res.breakdown["segments_detail"]) is True
    assert authority.formal_eligibility() is True
    assert res.is_formal_evidence() is True


def test_f4_non_sotp_models_keep_formal_standing():
    from config import SolverStatus
    from models.base import make_comparability
    from tests._identity_support import stamped

    result = stamped(
        "DCF",
        status=SolverStatus.SOLVED,
        value_per_share=100.0,
        breakdown={"some": "detail"},
        comparability=make_comparability(
            currency="USD",
            financial_period="TTM",
            valuation_date="2024-01-01",
            peer_valid=True,
        ),
    )
    assert result.is_formal_evidence() is True


# ---------------------------------------------------------------------------
# Serialization boundary (T12.1.2 §4)
# ---------------------------------------------------------------------------
def test_s1_whole_breakdown_is_json_serializable(v_data, conglomerate_profile):
    for res in (
        _issued_sotp(v_data, conglomerate_profile),
        _unverified_sotp(v_data, conglomerate_profile),
    ):
        json.dumps(res.breakdown)  # must not raise


def test_s2_report_dict_does_not_carry_the_authority(v_data, conglomerate_profile):
    res = _issued_sotp(v_data, conglomerate_profile)
    blob = json.dumps(res.breakdown)
    assert "_segment_assessment" not in blob
    assert "content_seal" not in blob
    assert "evidence_authority" not in blob
    assert "_issuance" not in blob


def test_s3_deserialization_cannot_recreate_eligibility(v_data, conglomerate_profile):
    from config import SolverStatus
    from models.base import ValuationResult

    res = _issued_sotp(v_data, conglomerate_profile)
    payload = json.loads(json.dumps(res.breakdown))
    rebuilt = ValuationResult(
        model_name="SOTP",
        status=SolverStatus.SOLVED,
        value_per_share=res.value_per_share,
        breakdown=payload,
    )
    assert rebuilt.is_formal_evidence() is False


def test_s4_serialization_does_not_export_a_reusable_credential(
    v_data, conglomerate_profile
):
    res = _issued_sotp(v_data, conglomerate_profile)
    authority = res.evidence_authority
    exported = json.dumps(authority.as_dict())
    assert "_issuance" not in exported
    assert authority._issuance  # it exists in memory...
    assert authority._issuance not in exported  # ...but is not exported
