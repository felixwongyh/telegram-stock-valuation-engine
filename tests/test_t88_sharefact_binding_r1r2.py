"""T88 — R-1 (dimensions in the fact binding) and R-2 (full-dimension matching).

The R-2 matcher tests use *pure matching probes* (duck-typed observation stand-ins)
— they are NOT provenance and do NOT create a trusted capability. The real M3
``ComposedObservation`` cannot express the share dimensions, so it never matches.
"""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace

import pytest

from analysis.sec_evidence_ingestion import _composition_digest
from analysis.share_count_evidence import (
    ShareBasis,
    ShareScope,
    _composition_has_matching_share_obs,
    _fact_digest,
    _mint_share_fact_provenance,
    _observation_matches_share_fact,
    build_share_count_evidence,
)
from data.share_count_engine import ShareFact

CIK = "0000320193"
ACC = "0000320193-25-000001"


def _fact(**over) -> ShareFact:
    base = dict(
        value=100.0, unit="shares",
        concept="dei:EntityCommonStockSharesOutstanding", caliber="period_end",
        period_end="2025-09-30", period_start=None, period_type="instant",
        filing_date="2025-10-30", form_type="10-K", accession_number=ACC,
        source="SEC", dimensions="",
    )
    base.update(over)
    return ShareFact(**base)


_TK = dict(
    basis=ShareBasis.POINT_IN_TIME_OUTSTANDING, scope=ShareScope.ISSUER_WIDE,
    cik=CIK, availability="2025-10-30", target_ticker="AAPL",
    target_share_class="Common",
)


# ---------------------------------------------------------------------------
# R-1 — dimensions are bound into the canonical payload
# ---------------------------------------------------------------------------
class TestR1DimensionsBinding:
    def test_class_a_vs_class_b_differ(self):
        assert _fact_digest(_fact(dimensions="ClassA"), **_TK) != \
            _fact_digest(_fact(dimensions="ClassB"), **_TK)

    def test_missing_vs_class_differ(self):
        assert _fact_digest(_fact(dimensions=None), **_TK) != \
            _fact_digest(_fact(dimensions="ClassA"), **_TK)

    def test_missing_vs_empty_are_distinct(self):
        assert _fact_digest(_fact(dimensions=None), **_TK) != \
            _fact_digest(_fact(dimensions=""), **_TK)

    def test_empty_vs_class_differ(self):
        assert _fact_digest(_fact(dimensions=""), **_TK) != \
            _fact_digest(_fact(dimensions="ClassA"), **_TK)

    def test_semantically_different_strings_not_collapsed(self):
        # No whitespace/case normalisation — different strings → different digests.
        assert _fact_digest(_fact(dimensions="ClassA"), **_TK) != \
            _fact_digest(_fact(dimensions="Class A"), **_TK)

    def test_non_string_dimensions_fail_closed(self):
        assert _fact_digest(_fact(dimensions=123), **_TK) is None

    def test_changing_dimensions_invalidates_bound_digest(self):
        base = _fact_digest(_fact(dimensions="ClassA"), **_TK)
        assert _fact_digest(_fact(dimensions="ClassB"), **_TK) != base


# ---------------------------------------------------------------------------
# R-2 — full-dimension accepted-observation matching (pure matching probes)
# ---------------------------------------------------------------------------
def _decision(accepted=True):
    return SimpleNamespace(accepted=accepted, fingerprint=lambda: "fp1")


def _obs(**over):
    base = dict(
        metric="shares_outstanding",
        concept="dei:EntityCommonStockSharesOutstanding",
        unit="shares", period_end="2025-09-30", period_start=None,
        accession_number=ACC, cik=CIK, dimensions="ClassA",
        caliber="period_end", scope="issuer_wide", availability="2025-10-30",
        target_ticker="AAPL", target_share_class="Common",
        decision=_decision(), fact=SimpleNamespace(value=100.0),
    )
    base.update(over)
    return SimpleNamespace(**base)


def _comp(*obs):
    return SimpleNamespace(accepted=tuple(obs))


class TestR2FullDimensionMatching:
    def test_correct_observation_matches(self):
        assert _observation_matches_share_fact(_obs(), _fact(dimensions="ClassA"), **_TK) is True
        assert _composition_has_matching_share_obs(
            _comp(_obs()), _fact(dimensions="ClassA"), **_TK) is True

    @pytest.mark.parametrize("field,value", [
        ("concept", "us-gaap:CommonStockSharesOutstanding"),
        ("unit", "thousand_shares"),
        ("caliber", "weighted_basic"),
        ("scope", "class_specific"),
        ("dimensions", "ClassB"),
        ("cik", "0000789019"),
        ("accession_number", "9999-99-999999"),
        ("period_start", "2025-01-01"),
        ("period_end", "2025-06-30"),
        ("availability", "2025-12-31"),
        ("target_ticker", "MSFT"),
        ("target_share_class", "ClassA"),
    ])
    def test_field_mismatch_no_match(self, field, value):
        obs = _obs(**{field: value})
        assert _observation_matches_share_fact(obs, _fact(dimensions="ClassA"), **_TK) is False

    def test_wrong_value_no_match(self):
        obs = _obs(fact=SimpleNamespace(value=101.0))
        assert _observation_matches_share_fact(obs, _fact(dimensions="ClassA"), **_TK) is False

    def test_rejected_mapping_decision_no_match(self):
        obs = _obs(decision=_decision(accepted=False))
        assert _observation_matches_share_fact(obs, _fact(dimensions="ClassA"), **_TK) is False

    @pytest.mark.parametrize("missing", [
        "period_start", "dimensions", "caliber", "scope", "availability",
        "target_ticker", "target_share_class",
    ])
    def test_missing_required_observation_field_no_match(self, missing):
        base = _obs().__dict__.copy()
        del base[missing]
        obs = SimpleNamespace(**base)
        assert _observation_matches_share_fact(obs, _fact(dimensions="ClassA"), **_TK) is False

    def test_non_share_observation_no_match(self):
        # A real-like ComposedObservation (no share dimensions) must never match.
        obs = SimpleNamespace(
            metric="revenue", concept="dei:EntityCommonStockSharesOutstanding",
            unit="shares", period_end="2025-09-30", accession_number=ACC, cik=CIK,
            decision=_decision(), fact=SimpleNamespace(value=100.0),
        )
        assert _observation_matches_share_fact(obs, _fact(dimensions="ClassA"), **_TK) is False
        assert _composition_has_matching_share_obs(
            _comp(obs), _fact(dimensions="ClassA"), **_TK) is False

    def test_duplicate_candidates_no_match(self):
        assert _composition_has_matching_share_obs(
            _comp(_obs(), _obs()), _fact(dimensions="ClassA"), **_TK) is False

    def test_empty_composition_no_match(self):
        assert _composition_has_matching_share_obs(_comp(), _fact(dimensions="ClassA"), **_TK) is False
        assert _composition_has_matching_share_obs(None, _fact(dimensions="ClassA"), **_TK) is False

    def test_wrong_composition_digest_changes_fact_digest(self):
        # Composition identity is part of the fact binding (checked in verify()).
        assert _fact_digest(_fact(dimensions="ClassA"), **{**_TK, "composition_digest": "D1"}) != \
            _fact_digest(_fact(dimensions="ClassA"), **{**_TK, "composition_digest": "D2"})


# ---------------------------------------------------------------------------
# Fail-closed behaviour is preserved (no genuine SEC ShareFact producer)
# ---------------------------------------------------------------------------
class TestFailClosedPreserved:
    def test_mint_refuses_without_genuine_upstream(self):
        with pytest.raises(ValueError):
            _mint_share_fact_provenance(_fact(dimensions="ClassA"), upstream=None, **_TK)

    def test_builder_unqualified_for_semantically_valid_fact(self):
        ev = build_share_count_evidence(
            _fact(dimensions=""),
            basis=ShareBasis.POINT_IN_TIME_OUTSTANDING, scope=ShareScope.ISSUER_WIDE,
            cik=CIK, target_ticker="AAPL", target_share_class="Common",
        )
        assert ev.qualified is False
        assert "UNTRUSTED_PROVENANCE" in ev.reasons


# ---------------------------------------------------------------------------
# T90 / G1 — dimensions are preserved EXACTLY (no case-folding, no strip).
# Each test fails if ``_canonical_dimensions`` gains ``.strip()``/``.lower()``/
# ``.casefold()`` or any equivalent normalisation.
# ---------------------------------------------------------------------------
class TestR1DimensionsExactness:
    def test_case_folding_is_not_applied(self):
        assert _fact_digest(_fact(dimensions="ClassA"), **_TK) != \
            _fact_digest(_fact(dimensions="classa"), **_TK)

    def test_leading_whitespace_is_not_stripped(self):
        assert _fact_digest(_fact(dimensions="ClassA"), **_TK) != \
            _fact_digest(_fact(dimensions=" ClassA"), **_TK)

    def test_trailing_whitespace_is_not_stripped(self):
        assert _fact_digest(_fact(dimensions="ClassA"), **_TK) != \
            _fact_digest(_fact(dimensions="ClassA "), **_TK)

    def test_surrounding_whitespace_preserved_exactly(self):
        assert _fact_digest(_fact(dimensions="  ClassA "), **_TK) != \
            _fact_digest(_fact(dimensions="ClassA"), **_TK)
        assert _fact_digest(_fact(dimensions="  ClassA "), **_TK) != \
            _fact_digest(_fact(dimensions="ClassA  "), **_TK)

    def test_case_and_whitespace_are_distinct(self):
        assert _fact_digest(_fact(dimensions=" ClassA"), **_TK) != \
            _fact_digest(_fact(dimensions="classa"), **_TK)


# ---------------------------------------------------------------------------
# T90 / G2 — the decision fingerprint VALUE is bound by the composition digest.
#
# The matcher ``_observation_matches_share_fact`` only requires a callable
# ``decision.fingerprint`` (it does NOT compare the fingerprint value), so the
# fingerprint-value binding lives in ``_composition_digest`` (T66). These tests
# assert that boundary. They prove digest sensitivity — NOT a genuine T66
# provenance path (no genuine upstream producer exists; see the audit doc).
# ---------------------------------------------------------------------------
def _obs_for_digest(fingerprint_value: str) -> SimpleNamespace:
    return SimpleNamespace(
        metric="shares_outstanding",
        concept="dei:EntityCommonStockSharesOutstanding",
        unit="shares",
        period_end=date(2025, 9, 30),
        accession_number=ACC,
        cik=CIK,
        fact=SimpleNamespace(
            value=100.0,
            provenance=SimpleNamespace(as_dict=lambda: {"source": "sec"}),
        ),
        decision=SimpleNamespace(fingerprint=lambda: fingerprint_value),
    )


def _comp_for_digest(fingerprint_value: str) -> SimpleNamespace:
    return SimpleNamespace(
        accepted=(_obs_for_digest(fingerprint_value),),
        annual={},
        refusals=(),
        debt_selection_ok=None,
    )


class TestG2DecisionFingerprintBinding:
    def test_fingerprint_value_changes_composition_digest(self):
        assert _composition_digest(_comp_for_digest("fp1")) != \
            _composition_digest(_comp_for_digest("fp2"))

    def test_composition_digest_is_deterministic(self):
        assert _composition_digest(_comp_for_digest("fp1")) == \
            _composition_digest(_comp_for_digest("fp1"))

    def test_replacing_fingerprint_invalidates_composition_identity(self):
        comp = _comp_for_digest("fp1")
        before = _composition_digest(comp)
        comp.accepted[0].decision.fingerprint = lambda: "fp2"
        assert _composition_digest(comp) != before
