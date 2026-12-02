"""T12.1.4 — immutable model identity, reachable evidence authorization.

Independent audit T12.1.3R returned **FAIL** with five findings. This module
pins the fixes for the four that are code defects (R-5 is a documented
decision, asserted here so a future change is deliberate):

* **R-1 (CRITICAL)** — ``ValuationResult.model_name`` was mutable, so an SOTP
  diagnostic result could be relabelled ``"DCF"`` and escape SOTP's evidence
  policy. Identity is now an immutable :class:`ModelIdentity` established once
  at construction; eligibility reads it and never ``model_name``.
* **R-2** — no production verifier can attest a comparable-company multiple, so
  formal SOTP eligibility is unreachable through supported initialisation. Per
  the mission directive this is *documented and structured*, not papered over:
  ``breakdown["formal_eligibility_capability"]`` states it in machine-readable
  form and the result is forced display-only. No shortcut (own ``ev_to_ebitda``,
  static sector multiples, target-company multiples, synthetic evidence) may
  change that.
* **R-3** — the trusted issuance boundary: a segment assessment authorises only
  the SOTP identity, and only when a verifier issued it.
* **R-4** — no supported interface accepts a security-shaped keyword argument;
  the guard is installed on every model by ``ValuationModel.__init_subclass__``,
  so a model written later cannot omit it.

R-5 (unknown identity) fails closed. Identity is issued only by a registered
model class; an unregistered label (``Bull``, ``ADR``, ``DCF_v999``) or an empty
one carries no standing and can never be formal evidence. Caller-labelled
scenario buckets are ``ScenarioValuation`` records, not ``ValuationResult``, so
this does not affect production reporting. Asserted, not incidental.
"""

from __future__ import annotations

import dataclasses
import inspect
import json
from pathlib import Path

import pytest

from analysis.segment_provenance import (
    MULTIPLE_EVIDENCE_METRIC,
    SourceVerification,
    _assess_with_verifier,
    _attested_metrics_of,
)
from config import SolverStatus
from models.base import (
    ModelIdentity,
    ValuationModel,
    ValuationResult,
    _authorize_result,
    _stamp_identity,
    make_comparability,
)

FIXTURE_DIR = (
    Path(__file__).resolve().parent / "fixtures" / "frozen_20261123" / "yahoo_finance"
)
_ACCESSION = "0000320193-24-000123"
_PERIOD = "2024-09-28"

#: What the stub attests per segment label: revenue only, like production.
_ATTESTED_REVENUE = {"data processing": 1.0e10, "transactions": 8.0e9}

#: The same stub, but it also attests the multiple — the shape a real
#: peer-multiple pipeline would have. Used only for the positive control.
_ATTESTED_MULTIPLE = {"data processing": 30.0, "transactions": 12.5}


class _RevenueOnlyVerifier:
    """Attests revenue, never a multiple. This is the production shape."""

    authority = "test_revenue_only"
    verifiable_metrics = frozenset({"revenue"})

    def verify(self, *, reference, ticker, claimed_period, label=None):
        key = str(label or "").strip().lower()
        revenue = _ATTESTED_REVENUE.get(key)
        return SourceVerification(
            verified=True,
            reference_kind="sec_accession",
            resolved_accession=_ACCESSION,
            resolved_period=_PERIOD,
            resolved_form="10-K",
            segment_associated=revenue is not None,
            verified_values={"revenue": revenue} if revenue is not None else {},
            authority=self.authority,
            reasons=["t12.1.4 revenue-only test evidence"],
        )


class _MultipleAttestingVerifier(_RevenueOnlyVerifier):
    """Attests revenue *and* the applied multiple — the positive control."""

    authority = "test_multiple_attesting"
    verifiable_metrics = frozenset({"revenue", MULTIPLE_EVIDENCE_METRIC})

    def verify(self, *, reference, ticker, claimed_period, label=None):
        base = super().verify(
            reference=reference, ticker=ticker,
            claimed_period=claimed_period, label=label,
        )
        key = str(label or "").strip().lower()
        multiple = _ATTESTED_MULTIPLE.get(key)
        if base.segment_associated and multiple is not None:
            return dataclasses.replace(
                base,
                verified_values=dict(base.verified_values, multiple=multiple),
                verified_multiple_basis="EV/Revenue",
            )
        return base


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


def _segments():
    from models.sotp import SOTPSegment

    return [
        SOTPSegment(
            label="Data Processing", segment_ev=3.0e11, revenue=1.0e10,
            applied_multiple=30.0, multiple_basis="EV/Revenue",
            source=f"SEC: {_ACCESSION}", as_of=_PERIOD, independent=True,
            activity="Card network data processing",
        ),
        SOTPSegment(
            label="Transactions", segment_ev=1.0e11, revenue=8.0e9,
            applied_multiple=12.5, multiple_basis="EV/Revenue",
            source=f"SEC: {_ACCESSION}", as_of=_PERIOD, independent=True,
            activity="Cross-border money transfer",
        ),
    ]


def _sotp_with(verifier):
    from models.sotp import SOTPModel

    model = SOTPModel()
    model._source_verifier = verifier
    return model


def _run(v_data, profile, verifier=None):
    return _sotp_with(verifier or _RevenueOnlyVerifier()).run(
        v_data, profile, segments=_segments()
    )


def _run_stamped_sotp(v_data, profile):
    """A genuinely issued SOTP result: the model run stamped its identity."""
    return _run(v_data, profile)


def _dcf_identity():
    from config import ModelName

    return ModelIdentity.from_model_class(ModelName.DCF)


# ---------------------------------------------------------------------------
# R-1  Immutable identity cannot be relabelled
# ---------------------------------------------------------------------------


def test_r1_identity_derives_only_for_registered_models():
    assert ModelIdentity.derive("SOTP").canonical == "SOTP"
    assert ModelIdentity.derive("SOTP").known is True
    assert ModelIdentity.derive("sotp").canonical == "SOTP"
    assert ModelIdentity.derive("  SOTP  ").canonical == "SOTP"
    # An unregistered label is NOT an identity: it fails closed, so it can never
    # inherit a known model's standing or claim the generic formal path.
    for label in ("Bull", "ADR", "DCF_v999", "TotallyMadeUp"):
        unknown = ModelIdentity.derive(label)
        assert (unknown.canonical, unknown.known) == ("", False)
        assert unknown.is_trusted is False


def test_r1_identity_fails_closed_on_empty_or_non_string():
    """R-5: a nameless identity has no standing."""
    for bad in ("", "   ", None, 42, object()):
        ident = ModelIdentity.derive(bad)
        assert ident.canonical == "" and ident.known is False
        assert ident.is_trusted is False


def test_r1_identity_cannot_be_reassigned_after_construction():
    result = ValuationResult(model_name="SOTP", status=SolverStatus.APPROXIMATE)
    with pytest.raises(AttributeError, match="immutable"):
        result._identity = ModelIdentity.derive("DCF")


def test_r1_identity_cannot_be_supplied_to_the_constructor():
    """The audit's R-1 exploit: ``_identity`` as an ``init`` field.

    Declaring it ``init=False`` makes both the keyword form and
    ``dataclasses.replace`` raise, so a caller cannot substitute an identity at
    construction or clone time.
    """
    with pytest.raises(TypeError):
        ValuationResult(
            model_name="SOTP",
            status=SolverStatus.SOLVED,
            value_per_share=1.0,
            _identity=_dcf_identity(),
        )


def test_r1_dataclasses_replace_cannot_substitute_an_identity(
    v_data, conglomerate_profile
):
    """``replace(_identity=...)`` is refused, not silently ignored."""
    result = _run_stamped_sotp(v_data, conglomerate_profile)
    with pytest.raises(TypeError, match="init=False"):
        dataclasses.replace(result, _identity=_dcf_identity())


def test_r1_identity_fields_alone_do_not_grant_trust():
    """Trust is issued, not reconstructed from the data it describes.

    ``ModelIdentity`` is a plain dataclass, so a caller can write the exact
    ``canonical``/``known`` pair a real model would. If trust were a function of
    those fields, ``ModelIdentity("DCF", True)`` would be as good as an issued
    one and identity forgery would be a two-line exploit. Issuance is recorded
    out of band, by object identity, so the written pair stays untrusted.
    """
    forged = ModelIdentity(canonical="DCF", known=True)
    assert forged.canonical == "DCF" and forged.known is True
    assert forged.is_trusted is False

    # Nor does a same-value copy inherit the standing of a genuinely issued one.
    issued = _dcf_identity()
    assert issued.is_trusted is True
    assert ModelIdentity(issued.canonical, issued.known).is_trusted is False


def test_r1_forged_identity_cannot_be_stamped_onto_a_result():
    """End to end: the forged identity never reaches formal standing."""
    forged = ModelIdentity(canonical="DCF", known=True)
    result = ValuationResult(
        model_name="DCF",
        status=SolverStatus.SOLVED,
        value_per_share=999.0,
        breakdown={},
        comparability=make_comparability(
            currency="USD", financial_period="TTM",
            valuation_date="2024-01-01", peer_valid=True,
        ),
    )
    _stamp_identity(result, forged)
    assert result.identity.is_trusted is False
    assert result.is_formal_evidence() is False


def test_r1_genuine_issuance_still_reaches_formal_standing():
    """Positive control: the issuance path must keep working."""
    result = ValuationResult(
        model_name="DCF",
        status=SolverStatus.SOLVED,
        value_per_share=100.0,
        breakdown={},
        comparability=make_comparability(
            currency="USD", financial_period="TTM",
            valuation_date="2024-01-01", peer_valid=True,
        ),
    )
    _authorize_result(_stamp_identity(result, _dcf_identity()))
    assert result.identity.is_trusted is True
    assert result.is_formal_evidence() is True


def test_r1_replace_without_identity_drops_trusted_standing(
    v_data, conglomerate_profile
):
    """A clone loses issuance: ``__post_init__`` resets it to untrusted."""
    result = _run_stamped_sotp(v_data, conglomerate_profile)
    assert result.identity.is_trusted is True
    clone = dataclasses.replace(result, model_name="DCF")
    assert clone.model_name == "DCF"
    assert clone.identity.is_trusted is False
    assert clone.is_formal_evidence() is False


def test_r1_rename_does_not_change_identity_or_eligibility(v_data, conglomerate_profile):
    """The audit's rename attack, end to end."""
    result = _run(v_data, conglomerate_profile)
    assert result.identity.canonical == "SOTP"
    before = result.is_formal_evidence()

    result.model_name = "DCF"

    assert result.model_name == "DCF"                 # display label changed
    assert result.identity.canonical == "SOTP"        # identity did not
    assert result.is_formal_evidence() == before
    assert result.is_formal_evidence() is False


def test_r1_an_sotp_assessment_cannot_authorise_a_non_sotp_identity(
    v_data, conglomerate_profile
):
    """Authority is bound to identity: a transplanted receipt is refused."""
    sotp = _run(v_data, conglomerate_profile)
    assert sotp.evidence_authority is not None

    dcf = ValuationResult(
        model_name="DCF", status=SolverStatus.SOLVED, value_per_share=1.0,
        breakdown=dict(sotp.breakdown),
        evidence_authority=sotp.evidence_authority,
        comparability=make_comparability(currency="USD", peer_valid=True),
    )
    assert dcf.is_formal_evidence() is False


# ---------------------------------------------------------------------------
# R-2  Formal eligibility is unsupported in production, and says so
# ---------------------------------------------------------------------------


def test_r2_production_verifier_declares_no_multiple_capability():
    from analysis.verified_fact import build_production_verifier

    verifier = build_production_verifier()
    attested = _attested_metrics_of(verifier)
    # The SEC adapter asks the source for revenue only.
    assert attested == frozenset({"revenue"})
    assert MULTIPLE_EVIDENCE_METRIC not in attested


def test_r2_revenue_only_run_reports_the_capability_boundary(v_data, conglomerate_profile):
    result = _run(v_data, conglomerate_profile, _RevenueOnlyVerifier())
    cap = result.breakdown["formal_eligibility_capability"]
    assert cap["formal_eligibility_supported"] is False
    assert cap["blocking_dimension"] == "multiple_evidence"
    assert cap["unsupported_reason"]
    assert MULTIPLE_EVIDENCE_METRIC not in cap["verifier_metrics"]
    # And the consequence is enforced, not merely reported.
    assert result.breakdown["display_only"] is True
    assert result.breakdown["formal_evidence"] is False
    assert result.is_formal_evidence() is False
    assert (result.comparability or {}).get("peer_valid") is False
    # A diagnostic figure is still produced.
    assert result.value_per_share is not None


def test_r2_forbidden_shortcuts_do_not_flip_the_capability(v_data, conglomerate_profile):
    """``market.ev_to_ebitda`` is present in the fixture and must stay irrelevant."""
    assert getattr(v_data.market, "ev_to_ebitda", None) is not None
    result = _run(v_data, conglomerate_profile, _RevenueOnlyVerifier())
    assert result.breakdown["formal_eligibility_capability"][
        "formal_eligibility_supported"
    ] is False


def test_r2_static_sector_multiples_are_not_used_as_evidence():
    """No static table may be consulted to attest a multiple."""
    from models import multiples as multiples_module
    import analysis.segment_provenance as sp

    assert "SECTOR_PEER_MULTIPLES" in inspect.getsource(multiples_module)
    # ...but it must never be handed to the provenance gate as attestation.
    assert "SECTOR_PEER_MULTIPLES" not in inspect.getsource(sp)


def test_r2_capability_is_derived_not_hardcoded(v_data, conglomerate_profile):
    """A verifier that really attests multiples makes the state reachable."""
    result = _run(v_data, conglomerate_profile, _MultipleAttestingVerifier())
    cap = result.breakdown["formal_eligibility_capability"]
    assert cap["formal_eligibility_supported"] is True
    assert cap["blocking_dimension"] is None
    assert cap["unsupported_reason"] is None
    assert MULTIPLE_EVIDENCE_METRIC in cap["verifier_metrics"]
    # The positive control proves R-2 is a capability gate, not a blanket
    # refusal of SOTP: with genuine multiple evidence the set is formal.
    assert result.breakdown["multiple_evidence_verified"] is True
    assert result.is_formal_evidence() is True


def test_r2_positive_control_reaches_formal_standing(v_data, conglomerate_profile):
    from analysis.model_agreement import ModelAgreementAnalyzer
    from models.router import ModelRouter

    result = _run(v_data, conglomerate_profile, _MultipleAttestingVerifier())
    assert result.is_formal_evidence() is True

    base = {
        k: v for k, v in ModelRouter().run_all(v_data, conglomerate_profile).items()
        if k != "SOTP"
    }
    after = ModelAgreementAnalyzer().analyze(
        dict(base, SOTP=result), v_data.market.current_price,
        data=v_data, profile=conglomerate_profile,
    )
    assert "SOTP" in after.model_weights
    assert "SOTP" not in after.display_only_models


def test_r2_undeclared_capability_cannot_grant_formal_standing(
    v_data, conglomerate_profile
):
    """Attesting a multiple is not the same as declaring that you can.

    ``_capability_report`` previously OR-ed in "it demonstrably attested one",
    so a verifier that declared nothing could still flip the capability gate by
    returning a multiple. An undeclared capability is not a capability: the
    production declaration is the only input.
    """

    class _Undeclared(_MultipleAttestingVerifier):
        verifiable_metrics = None

    result = _run(v_data, conglomerate_profile, _Undeclared())
    cap = result.breakdown["formal_eligibility_capability"]
    assert cap["formal_eligibility_supported"] is False
    assert cap["blocking_dimension"] == "multiple_evidence"
    assert result.breakdown["display_only"] is True
    assert result.is_formal_evidence() is False


def test_r2_attestation_is_bound_to_its_own_methodology(
    v_data, conglomerate_profile
):
    """An attested 30x EV/Revenue does not authorize 30x P/E.

    A multiple is a ratio, not a bare number. Without binding the attestation
    to the methodology it is expressed in, one attested value could be replayed
    under any basis, so the "which quantity did the verifier check?" question
    went unanswered.
    """

    class _WrongBasis(_MultipleAttestingVerifier):
        def verify(self, **kwargs):
            base = super().verify(**kwargs)
            if base.segment_associated:
                return dataclasses.replace(
                    base, verified_multiple_basis="EV/EBITDA"
                )
            return base

    result = _run(v_data, conglomerate_profile, _WrongBasis())
    assert result.breakdown["multiple_evidence_verified"] is False
    assert result.is_formal_evidence() is False


def test_r2_attestation_without_a_basis_authorizes_nothing(
    v_data, conglomerate_profile
):
    """A bare ratio names no methodology, so it cannot authorize one."""

    class _NoBasis(_MultipleAttestingVerifier):
        def verify(self, **kwargs):
            base = super().verify(**kwargs)
            if base.segment_associated:
                return dataclasses.replace(base, verified_multiple_basis=None)
            return base

    result = _run(v_data, conglomerate_profile, _NoBasis())
    assert result.breakdown["multiple_evidence_verified"] is False
    assert result.is_formal_evidence() is False


# ---------------------------------------------------------------------------
# R-3  The trusted issuance boundary
# ---------------------------------------------------------------------------


def test_r3_public_assessment_path_takes_no_verifier():
    from analysis.segment_provenance import assess_segment_set

    params = inspect.signature(assess_segment_set).parameters
    for forbidden in ("verifier", "source_verifier", "resolver"):
        assert forbidden not in params


def test_r3_hand_built_assessment_cannot_be_issued_publicly():
    """Public construction plus ``seal()`` never yields a receipt."""
    from analysis.segment_provenance import (
        SegmentProvenance,
        SegmentProvenanceAssessment,
    )

    seg = SegmentProvenance(
        label="A", source_present=True, source_reference_well_formed=True,
        source_authoritatively_verified=True, segment_associated=True,
        value_bound=True, ev_bound=True, period_validated=True,
        methodology_validated=True, multiple_evidence_verified=True,
        evidence_fingerprint="fp", economic_activity_validated=True,
        valuation_basis_validated=True, reconciliation_validated=True,
    )
    assessment = SegmentProvenanceAssessment(segments=(seg, seg))
    assessment = dataclasses.replace(assessment, content_seal=assessment.seal())
    assert assessment.is_intact() is True
    assert assessment.formal_eligibility() is False


def test_r3_issuance_requires_the_private_verifier_path():
    """Only ``_assess_with_verifier`` mints a receipt."""
    import analysis.segment_provenance as sp

    assert "_assess_with_verifier" not in sp.__all__
    assert "_issue" not in sp.__all__
    assert "_ISSUED" not in sp.__all__
    assert "_ISSUANCE_KEY" not in sp.__all__


def test_r3_segment_assessment_cannot_authorise_a_non_sotp_model():
    issued = _assess_with_verifier(
        _segments(), verifier=_MultipleAttestingVerifier(), ticker="V",
        reporting_currency="USD",
    )
    assert issued.formal_eligibility() is True

    other = ValuationResult(
        model_name="P/E", status=SolverStatus.SOLVED, value_per_share=1.0,
        breakdown=dict(segments_detail=[s.as_dict() for s in _segments()]),
        evidence_authority=issued,
    )
    assert other.is_formal_evidence() is False


# ---------------------------------------------------------------------------
# R-4  No supported interface accepts a security-shaped keyword
# ---------------------------------------------------------------------------

_INJECTION_KWARGS = [
    "verifier", "source_verifier", "segment_verifier", "trusted_verifier",
    "evidence_authority", "evidence_verifier", "issuance", "issuance_receipt",
    "receipt", "signing_key", "signing_authority", "fact_source",
    "verified_fact_source", "provenance_assessment", "segment_provenance",
    "sourceVerifier", "evidence-authority", "Segment_Verifier",
]


@pytest.mark.parametrize("kwarg", _INJECTION_KWARGS)
def test_r4_run_and_calculate_refuse_security_kwargs(
    v_data, conglomerate_profile, kwarg
):
    model = _sotp_with(_RevenueOnlyVerifier())
    for entry in (model.run, model.calculate):
        with pytest.raises(TypeError, match="trusted dependency"):
            entry(v_data, conglomerate_profile, segments=_segments(), **{kwarg: object()})


def test_r4_guard_is_installed_on_every_concrete_model():
    """A model written later cannot omit the guard."""
    from models.router import NAME_TO_MODEL

    assert NAME_TO_MODEL
    for name, model in NAME_TO_MODEL.items():
        assert getattr(type(model).calculate, "_uv_guarded", False), name


def test_r4_guard_is_installed_by_the_base_class_not_by_hand():
    """Subclassing the base is sufficient — no per-model registration."""

    class _Probe(ValuationModel):
        NAME = None

        def applicability_check(self, data, profile):
            return True, []

        def calculate(self, data, profile, **kwargs):
            return ValuationResult(model_name="Probe", status=SolverStatus.SOLVED)

    with pytest.raises(TypeError, match="trusted dependency"):
        _Probe().calculate(None, None, verifier=object())


def test_r4_legitimate_driver_kwargs_still_pass(v_data, conglomerate_profile):
    """The guard must not catch valuation drivers."""
    from models.multiples import PEModel

    ok = PEModel().calculate(v_data, conglomerate_profile, multiple=25.0)
    assert ok.status is SolverStatus.SOLVED
    sotp = _sotp_with(_RevenueOnlyVerifier()).calculate(
        v_data, conglomerate_profile, segments=_segments(), conglomerate_discount=0.15
    )
    assert sotp.breakdown["conglomerate_discount"] == pytest.approx(0.15)


def test_r4_unknown_but_security_shaped_kwarg_is_refused(v_data, conglomerate_profile):
    model = _sotp_with(_RevenueOnlyVerifier())
    with pytest.raises(TypeError, match="trusted dependency"):
        model.calculate(v_data, conglomerate_profile, my_custom_verifier=object())


# ---------------------------------------------------------------------------
# R-5  Unknown identity: fail closed
# ---------------------------------------------------------------------------


def test_r5_unknown_identity_has_no_standing():
    """An unregistered label is not a model identity and is never formal.

    This previously asserted the label was "usable", which let an arbitrary
    bucket reach the median. Identity is now issued only by a registered model
    class, so an unregistered name fails closed.
    """
    bucket = ValuationResult(
        model_name="Bull", status=SolverStatus.SOLVED, value_per_share=1.0
    )
    assert bucket.identity.known is False
    assert bucket.identity.is_trusted is False
    assert bucket.is_formal_evidence() is False
    assert bucket.identity.is_sotp is False


def test_r5_registered_sotp_name_is_still_subject_to_sotp_policy(
    v_data, conglomerate_profile
):
    """A case variant must not dodge the SOTP policy."""
    result = _run(v_data, conglomerate_profile)
    assert result.identity.is_sotp is True
    # No attested multiple => fail closed, exactly as for the canonical name.
    assert result.is_formal_evidence() is False


def test_r5_empty_identity_fails_closed():
    for name in ("", "   ", None):
        result = ValuationResult(
            model_name=name, status=SolverStatus.SOLVED, value_per_share=1.0
        )
        assert result.identity.canonical == ""
        assert result.identity.is_trusted is False
        assert result.is_formal_evidence() is False


def test_r5_unregistered_buckets_do_not_enter_the_median(
    v_data, conglomerate_profile
):
    """The R-5 consequence: an unissued label cannot contribute to consensus."""
    from analysis.model_agreement import ModelAgreementAnalyzer
    from tests._identity_support import stamped

    results = {
        "DCF": stamped("DCF", status=SolverStatus.SOLVED, value_per_share=100.0),
        "Bull": ValuationResult(model_name="Bull", status=SolverStatus.SOLVED,
                                value_per_share=130.0),
        "Bear": ValuationResult(model_name="Bear", status=SolverStatus.SOLVED,
                                value_per_share=70.0),
    }
    report = ModelAgreementAnalyzer().analyze(
        results, v_data.market.current_price, data=v_data, profile=conglomerate_profile
    )
    assert report.n_solved == 1
    assert "Bull" not in report.model_weights
    assert "Bear" not in report.model_weights
    assert report.median_value == 100.0
