"""T325 — close the T324 F-3 evidence gaps (test-only).

Adds evidence the T324 Role-B audit asked for:

A. A runtime same-total constituent substitution that is *genuinely* a
   substitution (the constituent identity tuples differ), is refused with
   exactly ``TTM_SOURCE_CONSTITUENT_MISMATCH``, and yields no numeric TTM —
   while the unmodified positive control still qualifies.
B. Field-by-field downstream numeric suppression, including nested implied
   anchors and any GVA numeric value reachable from the model breakdown.
"""

from __future__ import annotations

import pytest

from analysis.expectation import ExpectationAnalyzer
from analysis.model_agreement import ModelAgreementAnalyzer  # noqa: F401  (import parity)
from analysis.sec_evidence_gate import enforce_production_sec_evidence
from analysis.ttm_production_identity import _constituent_identity
from classification.classifier import BusinessClassifier
from models.reverse_dcf import ReverseDCFModel

import tests.test_t319_f2_f3_amendments as T319

_GVA_MARKERS = ("gva", "growth_value", "growth_value_attribution", "value_attribution")


def _numeric_under_gva(node, path="breakdown"):
    """Every numeric leaf reachable under a GVA-shaped key."""
    found = []
    if isinstance(node, dict):
        for key, value in node.items():
            child = f"{path}.{key}"
            if any(m in str(key).lower() for m in _GVA_MARKERS) and isinstance(
                value, (int, float)
            ) and not isinstance(value, bool):
                found.append((child, value))
            found.extend(_numeric_under_gva(value, child))
    elif isinstance(node, (list, tuple)):
        for index, value in enumerate(node):
            found.extend(_numeric_under_gva(value, f"{path}[{index}]"))
    return found


def test_same_total_substitution_is_genuine_and_refused(msft_data):
    req = T319._valid_req(msft_data)
    positive = T319._decision(req, msft_data)
    assert positive.qualified is True
    assert positive.ttm_value == pytest.approx(float(msft_data.ttm.revenue))

    bad = T319._same_total_substitution(req)
    good_comp = req.composition_with_selection.composition.composition
    bad_comp = bad.composition_with_selection.composition.composition

    # The aggregate is identical ...
    assert bad_comp.value == pytest.approx(good_comp.value)
    # ... but the constituent identities genuinely differ (not a no-op).
    good_ids = {_constituent_identity(c) for c in good_comp.constituents}
    bad_ids = {_constituent_identity(c) for c in bad_comp.constituents}
    assert good_ids != bad_ids

    decision = T319._decision(bad, msft_data)
    assert decision.qualified is False
    assert decision.refusal == "TTM_SOURCE_CONSTITUENT_MISMATCH"
    assert decision.ttm_value is None


def test_refusal_is_constituent_identity_not_aggregate_equality(msft_data):
    """Mutation sensitivity: aggregate-only comparison would accept this."""
    req = T319._valid_req(msft_data)
    bad = T319._same_total_substitution(req)
    good_value = req.composition_with_selection.composition.composition.value
    bad_value = bad.composition_with_selection.composition.composition.value

    decision = T319._decision(bad, msft_data)
    # Totals match, so the refusal cannot be explained by a changed aggregate.
    assert bad_value == pytest.approx(good_value)
    assert decision.refusal == "TTM_SOURCE_CONSTITUENT_MISMATCH"
    assert decision.refusal not in (
        "TTM_CAPABILITY_TEST_ONLY",
        "TTM_SOURCE_BYTES_INVALID",
        "TTM_SOURCE_FACTS_MISSING",
        "TTM_SOURCE_OBSERVATION_MISMATCH",
    )


def test_field_by_field_downstream_suppression(msft_data):
    req = T319._valid_req(msft_data)
    bad = T319._same_total_substitution(req)

    decision = enforce_production_sec_evidence(
        bad,
        expected_ttm_value=float(msft_data.ttm.revenue),
        request_context=getattr(bad, "_test_context", None),
    )
    assert decision.qualified is False
    assert decision.refusal == "TTM_SOURCE_CONSTITUENT_MISMATCH"
    assert decision.ttm_value is None

    profile = BusinessClassifier().classify(msft_data)
    ctx = getattr(bad, "_test_context", None)

    result = ReverseDCFModel().calculate(
        msft_data, profile, sec_evidence=bad, sec_request_context=ctx
    )
    assert result.value_per_share is None
    assert _numeric_under_gva(result.breakdown) == []

    implied = ExpectationAnalyzer().implied_expectations(
        msft_data,
        profile,
        sec_evidence=bad,
        sec_request_context=ctx,
        expected_ttm_value=float(msft_data.ttm.revenue),
    )
    assert implied.implied_revenue_cagr is None
    assert getattr(implied, "implied_fcf_margin", None) is None
    assert getattr(implied, "implied_fcf_cagr_anchors", None) in (None, (), {})
    assert _numeric_under_gva(getattr(implied, "solver_meta", None) or {}) == []


def test_positive_control_still_qualifies(msft_data):
    req = T319._valid_req(msft_data)
    decision = T319._decision(req, msft_data)
    assert decision.qualified is True
    assert decision.ttm_value == pytest.approx(float(msft_data.ttm.revenue))
