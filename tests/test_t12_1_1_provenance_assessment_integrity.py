"""T12.1.1 — provenance assessment integrity.

T12.1 made ``is_formal_evidence()`` consult the segment-provenance assessment.
The assessment itself was still forgeable: ``models/sotp.py`` stored
``provenance.as_dict()``, a plain mutable dict, and the decision read *that*.
The frozen dataclass was never consulted, so ``frozen=True`` bought nothing.

These tests pin the closed boundary. The verdict is now taken from the
immutable assessment object (stored under ``_segment_assessment``), recomputed
from the segment primitives, sealed against post-hoc edits, and bound to the
recorded segment payload. The reporting dict remains a dict so the breakdown
stays JSON-serializable, but rewriting it changes no decision.

Governing principle: 宁可少一只 Solved，也不能多一只错误的 Solved。
"""
from __future__ import annotations

import copy
import json
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from tests._snapshot_support import snapshot_pinned


@pytest.fixture(scope="module", autouse=True)
def _pin_snapshot_env():
    with snapshot_pinned():
        yield

FIXTURE_DIR = Path(__file__).resolve().parent / "fixtures" / "frozen_20261123" / "yahoo_finance"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
@pytest.fixture(scope="module")
def v_data():
    from data.providers import YahooFinanceProvider

    return YahooFinanceProvider._data_from_jsonable(
        json.loads((FIXTURE_DIR / "V_20261123.json").read_text())
    )


@pytest.fixture
def conglomerate_profile(v_data):
    from classification.classifier import MODELS_BY_TYPE, BusinessType
    from classification.ml_classifier import MLHybridClassifier

    profile = MLHybridClassifier().classify(v_data)
    profile.business_type = "Conglomerate"
    profile.is_hybrid_classification = False
    profile.classification_confidence = 0.90
    profile.classification_status = "confident"
    profile.applicable_models = list(MODELS_BY_TYPE[BusinessType.CONGLOMERATE])
    return profile


def _unverified_sotp(v_data, profile):
    """The hardest attacker: revenue attested, multiple unattested.

    Reconciles in every dimension except multiple evidence, so it is
    APPROXIMATE / display-only and must never be formal evidence.
    """
    from models.sotp import SOTPModel
    from tests.test_sotp_external_multiple_fail_closed import _StatedResolver

    model = SOTPModel()
    model._source_verifier = _StatedResolver()
    segs = [
        {"label": "Data Processing", "segment_ev": 1.0e10 * 18.0,
         "revenue": 1.0e10, "applied_multiple": 18.0,
         "multiple_basis": "EV/Revenue", "source": "SEC: 0000000000-99-000020",
         "as_of": "2025-09-30", "independent": True,
         "activity": "Card network data processing"},
        {"label": "Transactions", "segment_ev": 8.0e9 * 19.8,
         "revenue": 8.0e9, "applied_multiple": 19.8,
         "multiple_basis": "EV/Revenue", "source": "SEC: 0000000000-99-000020",
         "as_of": "2025-09-30", "independent": True,
         "activity": "Cross-border money transfer"},
    ]
    return model.run(v_data, profile, segments=segs)


def _flags_flipped(res):
    """A copy that claims formal standing through every mutable channel.

    Both the convenience flags *and* the reporting dict are rewritten — this is
    the complete pre-fix bypass, so a test starting here fails on the old code.
    """
    forged = copy.deepcopy(res)
    forged.breakdown["display_only"] = False
    forged.breakdown["formal_evidence"] = True
    payload = forged.breakdown.get("segment_provenance")
    if isinstance(payload, dict):
        payload["all_formally_eligible"] = True
        payload["all_validated"] = True
        for seg in payload.get("segments", ()):
            seg["formally_eligible"] = True
            seg["multiple_evidence_valid"] = True
            seg["validated"] = True
    return forged


def _eligible_segment(label, fingerprint):
    from analysis.segment_provenance import SegmentProvenance

    return SegmentProvenance(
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
    )


# ---------------------------------------------------------------------------
# 1. The stored assessment is the immutable object, not a mutable dict
# ---------------------------------------------------------------------------
def test_01_assessment_is_stored_as_the_immutable_object(v_data, conglomerate_profile):
    from analysis.segment_provenance import SegmentProvenanceAssessment

    res = _unverified_sotp(v_data, conglomerate_profile)
    authority = res.evidence_authority
    assert isinstance(authority, SegmentProvenanceAssessment)
    # Deep immutability: a frozen dataclass still allows list mutation, so the
    # collections must be tuples.
    assert isinstance(authority.segments, tuple)
    assert isinstance(authority.reasons, tuple)
    assert not hasattr(authority.segments, "append")


def test_02_reporting_payload_remains_a_json_serializable_dict(
    v_data, conglomerate_profile
):
    res = _unverified_sotp(v_data, conglomerate_profile)
    payload = res.breakdown["segment_provenance"]
    assert isinstance(payload, dict)
    assert json.loads(json.dumps(payload)) == payload


# ---------------------------------------------------------------------------
# 2. The reporting dict is inert — the three original forgery paths
# ---------------------------------------------------------------------------
def test_03_rewriting_reporting_dict_flags_confers_nothing(v_data, conglomerate_profile):
    res = _unverified_sotp(v_data, conglomerate_profile)
    assert res.is_formal_evidence() is False

    forged = _flags_flipped(res)
    forged.breakdown["segment_provenance"].update(
        all_formally_eligible=True, all_validated=True
    )
    for seg in forged.breakdown["segment_provenance"]["segments"]:
        seg.update(formally_eligible=True, multiple_evidence_valid=True)
    assert forged.is_formal_evidence() is False


def test_04_replacing_the_reporting_dict_wholesale_confers_nothing(
    v_data, conglomerate_profile
):
    forged = _flags_flipped(_unverified_sotp(v_data, conglomerate_profile))
    forged.breakdown["segment_provenance"] = {"all_formally_eligible": True}
    assert forged.is_formal_evidence() is False


def test_05_dropping_the_assessment_fails_closed(v_data, conglomerate_profile):
    """Stripping the authority must not be a way to skip the gate."""
    forged = _flags_flipped(_unverified_sotp(v_data, conglomerate_profile))
    forged.evidence_authority = None
    assert forged.is_formal_evidence() is False


def test_06_null_authority_fails_closed(v_data, conglomerate_profile):
    forged = _flags_flipped(_unverified_sotp(v_data, conglomerate_profile))
    forged.evidence_authority = None
    assert forged.is_formal_evidence() is False


# ---------------------------------------------------------------------------
# 3. Look-alike objects are rejected on type
# ---------------------------------------------------------------------------
def test_07_duck_typed_lookalike_is_rejected(v_data, conglomerate_profile):
    forged = _flags_flipped(_unverified_sotp(v_data, conglomerate_profile))
    forged.evidence_authority = SimpleNamespace(
        formal_eligibility=lambda: True,
        is_intact=lambda: True,
        matches_segment_payload=lambda payload: True,
        segments=(),
    )
    assert forged.is_formal_evidence() is False


# ---------------------------------------------------------------------------
# 4. Post-validation edits are detected by the content seal
# ---------------------------------------------------------------------------
def test_08_object_setattr_on_nested_segment_breaks_the_seal(
    v_data, conglomerate_profile
):
    """``frozen=True`` does not stop ``object.__setattr__``. The seal does."""
    forged = _flags_flipped(_unverified_sotp(v_data, conglomerate_profile))
    authority = forged.evidence_authority
    for seg in authority.segments:
        object.__setattr__(seg, "multiple_evidence_verified", True)
        object.__setattr__(seg, "methodology_validated", True)
        object.__setattr__(seg, "reconciliation_validated", True)
    assert authority.is_intact() is False
    assert forged.is_formal_evidence() is False


def test_09_mutating_the_recorded_payload_breaks_the_binding(
    v_data, conglomerate_profile
):
    forged = _flags_flipped(_unverified_sotp(v_data, conglomerate_profile))
    forged.breakdown["segments_detail"][0]["segment_ev"] *= 50.0
    assert forged.is_formal_evidence() is False


def test_10_editing_a_segment_fingerprint_breaks_the_binding(
    v_data, conglomerate_profile
):
    forged = _flags_flipped(_unverified_sotp(v_data, conglomerate_profile))
    authority = forged.evidence_authority
    object.__setattr__(authority.segments[0], "evidence_fingerprint", "0" * 64)
    assert forged.is_formal_evidence() is False


# ---------------------------------------------------------------------------
# 5. The recomputation is not a blanket refusal
# ---------------------------------------------------------------------------
def test_11_eligible_segments_still_recompute_to_formal_eligibility():
    """A positive control: the rule can say yes.

    No production producer can set ``multiple_evidence_verified``, so a real
    pipeline run cannot reach formal eligibility today. The rule is therefore
    exercised through the *issuance* path — the only path allowed to authorize
    — to prove it is not a blanket refusal. (T12.1.2: public construction plus
    ``seal()`` deliberately no longer reaches ``True``; see
    ``test_t12_1_2`` for that assertion.)
    """
    from analysis.segment_provenance import (
        SegmentProvenanceAssessment,
        _issue,
    )

    assessment = SegmentProvenanceAssessment(
        segments=(
            _eligible_segment("A", "fp-a"),
            _eligible_segment("B", "fp-b"),
        ),
        all_validated=True,
    )
    issued = _issue(replace(assessment, content_seal=assessment.seal()))
    assert issued.formal_eligibility() is True


def test_12_cached_boolean_is_never_consulted():
    from analysis.segment_provenance import (
        SegmentProvenance,
        SegmentProvenanceAssessment,
        _issue,
    )

    eligible = (_eligible_segment("A", "fp-a"), _eligible_segment("B", "fp-b"))

    # Cached field says False, segments are eligible -> recompute wins.
    issued = _issue(
        replace(
            SegmentProvenanceAssessment(
                segments=eligible, all_formally_eligible=False
            )
        )
    )
    assert issued.formal_eligibility() is True

    # Cached field says True, one segment is not eligible -> recompute wins.
    mixed = _issue(
        replace(
            SegmentProvenanceAssessment(
                segments=(eligible[0], SegmentProvenance(label="C")),
                all_formally_eligible=True,
            )
        )
    )
    assert mixed.formal_eligibility() is False


@pytest.mark.parametrize(
    "segments,set_invalid",
    [
        ((), False),                       # no segments
        (("only-one",), False),            # a single segment is not a sum-of-parts
    ],
)
def test_13_degenerate_sets_are_not_formally_eligible(segments, set_invalid):
    from analysis.segment_provenance import SegmentProvenanceAssessment

    if segments == ("only-one",):
        segments = (_eligible_segment("A", "fp-a"),)
    assessment = SegmentProvenanceAssessment(
        segments=tuple(segments), set_invalid=set_invalid, all_formally_eligible=True
    )
    assert assessment.formal_eligibility() is False


def test_14_set_invalid_vetoes_formal_eligibility():
    from analysis.segment_provenance import SegmentProvenanceAssessment

    assessment = SegmentProvenanceAssessment(
        segments=(_eligible_segment("A", "fp-a"), _eligible_segment("B", "fp-b")),
        set_invalid=True,
        all_formally_eligible=True,
    )
    assert assessment.formal_eligibility() is False


# ---------------------------------------------------------------------------
# 6. The seal is deterministic and the report agrees with the decision
# ---------------------------------------------------------------------------
def test_15_seal_is_deterministic_across_runs(v_data, conglomerate_profile):
    seals = {
        _unverified_sotp(v_data, conglomerate_profile)
        .evidence_authority
        .content_seal
        for _ in range(3)
    }
    assert len(seals) == 1
    assert seals.pop()


def test_16_reported_verdict_agrees_with_the_recomputed_verdict(
    v_data, conglomerate_profile
):
    res = _unverified_sotp(v_data, conglomerate_profile)
    authority = res.evidence_authority
    # Rewriting the cached field must not make the report lie about the verdict.
    object.__setattr__(authority, "all_formally_eligible", True)
    assert res.breakdown["segment_provenance"]["all_formally_eligible"] is False
    assert authority.formal_eligibility() is False


def test_17_intact_assessment_reports_itself_intact(v_data, conglomerate_profile):
    res = _unverified_sotp(v_data, conglomerate_profile)
    authority = res.evidence_authority
    assert authority.is_intact() is True
    assert authority.matches_segment_payload(res.breakdown["segments_detail"]) is True


# ---------------------------------------------------------------------------
# 7. Non-SOTP models are untouched by the provenance gate
# ---------------------------------------------------------------------------
def test_18_non_segment_models_keep_formal_standing():
    from config import SolverStatus
    from models.base import make_comparability
    from tests._identity_support import stamped

    result = stamped(
        "DCF",
        status=SolverStatus.SOLVED,
        value_per_share=100.0,
        breakdown={"some": "detail"},
        comparability=make_comparability(
            currency="USD", financial_period="TTM",
            valuation_date="2024-01-01", peer_valid=True,
        ),
    )
    assert result.is_formal_evidence() is True


def test_19_segment_result_without_any_assessment_fails_closed():
    """A result carrying segment records but no assessment is refused."""
    from config import SolverStatus
    from models.base import ValuationResult

    result = ValuationResult(
        model_name="SOTP",
        status=SolverStatus.SOLVED,
        value_per_share=100.0,
        breakdown={"segments_detail": [{"label": "A"}]},
    )
    assert result.is_formal_evidence() is False
