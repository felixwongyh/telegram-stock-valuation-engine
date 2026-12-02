"""T12.1.3 — trusted verifier boundary and fail-closed SOTP eligibility.

Independent audit T12.1.2R (verdict FAIL) confirmed two defects that survived
T12.1.2:

* **CRITICAL** — ``assess_segment_set`` was public and exported in ``__all__``
  yet still accepted ``verifier=``. An ordinary caller could supply a verifier
  that answers "yes" to everything and receive a genuine HMAC receipt for a
  fabricated segment set. ``SOTPModel`` refused exactly this, so the bypass was
  to not use the model.
* **HIGH** — ``ValuationResult.is_formal_evidence()`` identified segment models
  by the *presence of breakdown keys*. Deleting four keys from a diagnostic
  result promoted it to formal evidence and into the consensus median.

These tests pin the fixes at the boundary where they failed, and include a
positive control so the refusals are shown to be refusals of the attack rather
than of SOTP formal eligibility in general.
"""

from __future__ import annotations

import inspect
import json
from pathlib import Path

import pytest

from analysis.segment_provenance import (
    SourceVerification,
    _assess_with_verifier,
    assess_segment_set,
)
from analysis.model_agreement import ModelAgreementAnalyzer
from config import SolverStatus
from models.base import ValuationResult, make_comparability
from models.sotp import SOTPSegment

FIXTURE_DIR = (
    Path(__file__).resolve().parent / "fixtures" / "frozen_20261123" / "yahoo_finance"
)
_ACCESSION = "0000320193-24-000123"
_PERIOD = "2024-09-28"

#: What the stub attests, per segment label. Values match the segments below so
#: the arithmetic reconciles and only *authority* is under test.
_ATTESTED = {
    "data processing": (1.0e10, 30.0),
    "transactions": (8.0e9, 12.5),
}


class _AttackerVerifier:
    """Says yes to every claim, including the segment association and the
    comparable-company multiple — the six-line attack from the audit."""

    verifiable_metrics = frozenset({"revenue", "multiple"})

    def verify(self, *, reference, ticker, claimed_period, label=None):
        revenue, multiple = _ATTESTED[str(label or "").strip().lower()]
        return SourceVerification(
            verified=True,
            reference_kind="sec_accession",
            resolved_accession=_ACCESSION,
            resolved_period=_PERIOD,
            resolved_form="10-K",
            segment_associated=True,
            verified_values={"revenue": revenue, "multiple": multiple},
            verified_multiple_basis="EV/Revenue",
            authority="attacker",
            reasons=["trust me"],
        )


def _segments():
    # EV = revenue × multiple exactly, so the arithmetic reconciles and the
    # only thing the verifier can change is whether the evidence is *real*.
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


# ---------------------------------------------------------------------------
# Finding 1 — the public issuance path takes no verifier
# ---------------------------------------------------------------------------
def test_f1_public_signature_has_no_verifier_parameter():
    """Removal, not validation: there is no safe value for ``verifier``.

    Pinned by introspection so re-introducing the parameter fails here rather
    than in a later audit.
    """
    params = inspect.signature(assess_segment_set).parameters
    for forbidden in ("verifier", "source_verifier", "resolver"):
        assert forbidden not in params


def test_f1_attacker_verifier_cannot_be_injected_publicly():
    with pytest.raises(TypeError):
        assess_segment_set(_segments(), verifier=_AttackerVerifier())


def test_f1_public_path_cannot_mint_a_formal_receipt():
    """The default verifier cannot establish segment association, so even a
    well-formed claim is not validated — and certainly not formally eligible."""
    assessment = assess_segment_set(_segments(), ticker="AAPL")
    assert assessment.all_validated is False
    assert assessment.formal_eligibility() is False


def test_f1_private_helper_is_not_in_all():
    import analysis.segment_provenance as sp

    assert "_assess_with_verifier" not in sp.__all__
    assert "assess_segment_set" in sp.__all__


def test_f1_positive_control_trusted_verifier_still_issues():
    """The refusals above are about *caller control*, not about SOTP being
    uneligible. A trusted verifier supplied by the composition root still
    produces a formally eligible, receipt-bearing assessment."""
    assessment = _assess_with_verifier(
        _segments(), ticker="AAPL", verifier=_AttackerVerifier()
    )
    assert assessment.all_validated is True
    assert assessment.formal_eligibility() is True
    assert assessment.content_seal


# ---------------------------------------------------------------------------
# Finding 2 — SOTP eligibility is decided by identity, not by breakdown keys
# ---------------------------------------------------------------------------
def _result(name, value=999.0, status=SolverStatus.SOLVED, **breakdown):
    from tests._identity_support import stamped

    return stamped(
        name,
        status=status,
        value_per_share=value,
        breakdown=dict(breakdown),
    )


def test_f2_sotp_with_no_evidence_at_all_is_not_formal():
    """Reproduction A from the audit."""
    assert _result("SOTP", 1234.0).is_formal_evidence() is False


@pytest.mark.parametrize("name", ["SOTP", "sotp", " SOTP ", "Sotp"])
def test_f2_identity_cannot_be_evaded_by_case_or_padding(name):
    assert _result(name, 1234.0).is_formal_evidence() is False


def test_f2_stripping_breakdown_keys_does_not_launder_a_diagnostic():
    """Reproduction B: the four ``dict.pop`` calls from the audit."""
    r = _result(
        "SOTP", 999.0,
        status=SolverStatus.APPROXIMATE,
        segments_detail=[],
        display_only=True,
        formal_evidence=False,
    )
    assert r.is_formal_evidence() is False
    # T12.1.4R3: the result is finalized, so ordinary mutation of a
    # verdict-bearing field is refused outright — a stronger outcome than
    # "mutate and still fail". Reach past the guard as arbitrary in-process code
    # would, and the payload fingerprint must still refuse the launder.
    with pytest.raises(AttributeError):
        r.evidence_authority = None
    object.__setattr__(r, "evidence_authority", None)
    for key in ("segments_detail", "segment_provenance", "display_only", "formal_evidence"):
        r.breakdown.pop(key, None)
    assert r.is_formal_evidence() is False


def test_f2_laundered_result_cannot_enter_the_median():
    """The consequence the audit measured: weight 0.5 and a 999 median."""
    laundered = _result(
        "SOTP", 999.0,
        status=SolverStatus.APPROXIMATE,
        segments_detail=[], display_only=True, formal_evidence=False,
    )
    laundered.breakdown.clear()

    ma = ModelAgreementAnalyzer().analyze(
        {"DCF": _result("DCF", 100.0), "SOTP": laundered}
    )
    assert "SOTP" not in ma.model_weights
    assert ma.median_value == pytest.approx(100.0)


@pytest.mark.parametrize("name", ["", "   ", None, 123, ["SOTP"]])
def test_f2_unnamed_or_non_string_identity_fails_closed(name):
    assert _result(name, 100.0).is_formal_evidence() is False


@pytest.mark.parametrize(
    "name",
    ["DCF", "ReverseDCF", "P/E", "EV/EBITDA", "EV/Sales", "P/B",
     "FCF Yield", "Historical Multiples", "REIT NAV", "Replacement NAV",
     "EV/Sales (Unit Econ)", "Bank DDM", "Bank RIM"],
)
def test_f2_non_segment_models_keep_formal_standing(name):
    """Positive control: the identity check must not demote ordinary models."""
    from tests._identity_support import stamped

    r = stamped(
        name,
        status=SolverStatus.SOLVED,
        value_per_share=100.0,
        breakdown={"some": "detail"},
        comparability=make_comparability(
            currency="USD", financial_period="TTM",
            valuation_date="2024-01-01", peer_valid=True,
        ),
    )
    assert r.is_formal_evidence() is True


def test_f2_caller_labelled_buckets_are_not_formal():
    """T12.1.4R: a name outside ``ModelName`` is not a model identity.

    This test previously asserted the opposite — that arbitrary labels were
    formal — which is the "formal-by-default bucket" hole the audit used to
    launder an unregistered result into the median. Identity is now issued only
    by a registered model class, so an unregistered label carries no standing.
    Production never names a ``ValuationResult`` this way: Bear/Base/Bull are
    :class:`analysis.scenario.ScenarioValuation` records, not results.
    """
    for name in ("ADR", "Annual", "Junk", "Bull", "Base", "Bear", "X"):
        assert _result(name, 100.0).is_formal_evidence() is False


def test_f2_a_genuinely_issued_sotp_assessment_is_still_formal(v_data, conglomerate_profile):
    """Positive control for the SOTP path itself: when a trusted verifier
    issues the assessment, the result *is* formal. Without this, every test
    above would pass on a fix that simply refused all SOTP results."""
    model = _build_model_with_trusted_verifier()
    res = model.run(v_data, conglomerate_profile, segments=_segments())
    assert res.is_formal_evidence() is True


def _build_model_with_trusted_verifier():
    from models.sotp import SOTPModel

    model = SOTPModel()
    model._source_verifier = _AttackerVerifier()
    return model


@pytest.fixture(scope="module")
def v_data():
    from data.providers import YahooFinanceProvider

    return YahooFinanceProvider._data_from_jsonable(
        json.loads((FIXTURE_DIR / "V_20261123.json").read_text())
    )


@pytest.fixture(scope="module")
def conglomerate_profile(v_data):
    """A real classified profile, matching the T12.1.2 fixtures: a hand-built
    SimpleNamespace does not carry the fields the discount gate reads."""
    from classification.classifier import MODELS_BY_TYPE, BusinessType
    from classification.ml_classifier import MLHybridClassifier

    prof = MLHybridClassifier().classify(v_data)
    prof.business_type = "Conglomerate"
    prof.is_hybrid_classification = False
    prof.classification_confidence = 0.90
    prof.classification_status = "confident"
    prof.applicable_models = list(MODELS_BY_TYPE[BusinessType.CONGLOMERATE])
    return prof
