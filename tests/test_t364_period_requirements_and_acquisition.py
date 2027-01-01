"""T364 — positive quarterly requirement, trusted acquisition, fail-closed API.

T363 reproduced three false-SOLVED paths. Each is pinned here through the real
production functions, not by reading source strings:

* **F-3.1** four quarter-spaced rows all labelled ``annual`` (or ``unknown``,
  missing, malformed, mixed) recompute arithmetically and used to reach SOLVED.
  A production TTM is a sum of four *quarters*, so every consumed row must carry
  a label that positively identifies one.
* **F-4** ``SyntheticDataProvider`` output with its ``source`` cleared, four
  fabricated quarterly rows and a rebuilt TTM/share count reached SOLVED. A
  mutable source string is not production provenance, so authority now comes
  from the acquisition registry the providers write to.
* **D** ``check_solved_eligibility`` passed when ``ttm_provenance`` /
  ``ttm_integrity`` / ``share_count_audit`` were simply omitted.
* **C** the final gate trusted the serialized ``matches`` / ``verified`` /
  ``blocking_codes`` booleans; it now re-derives each from the evidence's own
  inputs.
"""

from __future__ import annotations

import copy
from datetime import datetime

import pytest

from config import DataSource, SolverStatus
from data import FinancialNormalizer, SyntheticDataProvider
from data.acquisition import (
    ACQUISITION_PROVIDER,
    ACQUISITION_SYNTHETIC,
    AcquisitionRecord,
    acquisition_of,
    is_production_acquisition,
)
from data.ttm_integrity import check_production_ttm, classify_period_type
from models.reverse_dcf import ReverseDCFModel
from models.solved_eligibility import check_solved_eligibility
from tests._production_shape import (
    QUARTER_ENDS,
    as_provider_record,
    genuine_evidence,
    production_shaped,
    quarter_row,
)

QUOTE = datetime(2027, 1, 1)


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def _demo():
    return SyntheticDataProvider().get_financial_data("AAPL")


def _rebuild(data, *, ends=QUARTER_ENDS, period_type="quarterly"):
    """Replace the quarterly window, relabel it, and re-derive the TTM."""
    quarters = [quarter_row(end, data.ttm, period_type=period_type) for end in ends]
    data.quarterly_income = quarters
    rebuilt = FinancialNormalizer.compute_ttm_from_quarters(quarters)
    assert rebuilt is not None
    data.ttm = rebuilt
    return data


def _run(data):
    return ReverseDCFModel().calculate(data, _profile())


def _profile():
    from classification.classifier import BusinessClassifier

    return BusinessClassifier().classify(_demo())


def _eligibility(result):
    return result.breakdown.get("solved_eligibility") or {}


def _blocking_codes(data):
    codes = []
    for finding in check_production_ttm(data)["blocking_codes"]:
        codes.append(finding.get("code") if isinstance(finding, dict) else finding)
    return codes


# ===========================================================================
# A. F-3 — the window must be positively quarterly
# ===========================================================================
class TestPositiveQuarterlyRequirement:
    def test_four_annual_rows_with_quarter_spaced_dates_are_refused(self):
        """The exact T363 F-3.1 fixture: four 'annual' rows that add up."""
        data = production_shaped(_demo())
        _rebuild(data, period_type="annual")

        # The arithmetic is self-consistent: this is not a sum problem.
        recomputed = data.ttm.revenue
        rows = [q.revenue for q in data.quarterly_income]
        assert recomputed == pytest.approx(sum(rows))

        result = _run(data)

        assert result.status is not SolverStatus.SOLVED
        assert result.status is SolverStatus.DATA_AUTHENTICITY_UNVERIFIED
        codes = _blocking_codes(data)
        assert "WINDOW_PERIOD_TYPE_NOT_QUARTERLY" in codes
        assert _eligibility(result)["checks"]["ttm_window_integrity"] is False

    @pytest.mark.parametrize(
        "period_type",
        ["annual", "annually", "year", "yearly", "fy", "12m", "unknown", "", None, "quadratic", 42],
    )
    def test_non_quarterly_labels_are_refused(self, period_type):
        data = production_shaped(_demo())
        _rebuild(data, period_type=period_type)

        assert classify_period_type(period_type) != "quarterly"
        assert "WINDOW_PERIOD_TYPE_NOT_QUARTERLY" in _blocking_codes(data)
        assert _run(data).status is not SolverStatus.SOLVED

    def test_four_unknown_rows_sharing_one_label_are_refused(self):
        """A shared label is not evidence, even when all four agree."""
        data = production_shaped(_demo())
        _rebuild(data, period_type="unknown")
        assert {q.period_type for q in data.quarterly_income} == {"unknown"}
        assert _run(data).status is not SolverStatus.SOLVED

    def test_missing_period_types_are_refused(self):
        data = production_shaped(_demo())
        _rebuild(data, period_type=None)
        assert _run(data).status is not SolverStatus.SOLVED

    def test_mixed_annual_and_quarterly_is_refused(self):
        data = production_shaped(_demo())
        quarters = [quarter_row(end, data.ttm) for end in QUARTER_ENDS]
        quarters[1].period_type = "annual"
        data.quarterly_income = quarters
        data.ttm = FinancialNormalizer.compute_ttm_from_quarters(quarters)

        codes = _blocking_codes(data)
        assert "MIXED_PERIOD_TYPES" in codes
        assert "WINDOW_PERIOD_TYPE_NOT_QUARTERLY" in codes
        assert _run(data).status is not SolverStatus.SOLVED

    def test_valid_four_quarter_window_still_solves(self):
        data = production_shaped(_demo())

        result = _run(data)

        assert result.status is SolverStatus.SOLVED
        assert _blocking_codes(data) == []
        assert _eligibility(result)["checks"]["ttm_window_integrity"] is True

    def test_valid_52_53_week_window_is_preserved(self):
        """13-week spacing (a 52/53-week filer) is still a quarterly window.

        The requirement is a period *label*, never calendar-quarter alignment:
        a retail filer whose quarters end on the Saturday nearest the month end
        is not penalised for it.
        """
        data = production_shaped(_demo(), ends=(
            "2026-01-03", "2026-04-04", "2026-07-04", "2026-10-03",
        ))

        assert _run(data).status is SolverStatus.SOLVED
        assert _blocking_codes(data) == []


# ===========================================================================
# B. F-4 — acquisition is not a label
# ===========================================================================
class TestTrustedAcquisitionBoundary:
    def test_t363_exploit_is_refused_through_the_real_path(self):
        """Synthetic + cleared source + fabricated quarters + rebuilt TTM.

        Every clause is satisfiable by the rewritten data: four quarter rows, a
        matching TTM, a statement-verified share count. The one thing the record
        cannot rewrite is where it came from.
        """
        data = _demo()
        assert acquisition_of(data).kind == ACQUISITION_SYNTHETIC

        data.source = DataSource.YAHOO_FINANCE  # the forged label
        data.market.price_timestamp = QUOTE
        _rebuild(data)

        result = _run(data)

        assert result.status is not SolverStatus.SOLVED
        evidence = _eligibility(result)["evidence"]
        assert evidence["acquisition"]["kind"] == ACQUISITION_SYNTHETIC
        assert evidence["demo_input"] is True
        assert _eligibility(result)["checks"]["trusted_acquisition"] is False

    def test_caller_built_yahoo_labelled_record_cannot_solve(self):
        """A record the registry never saw is not production data."""
        data = production_shaped(_demo(), register=False)
        data.source = DataSource.YAHOO_FINANCE

        result = _run(data)

        assert result.status is not SolverStatus.SOLVED
        assert acquisition_of(data).is_production is False
        assert _eligibility(result)["checks"]["trusted_acquisition"] is False

    def test_copy_of_a_provider_record_keeps_its_acquisition(self):
        """A copy is the same data: provenance travels with it.

        Refusing copies would punish every legitimate caller that snapshots or
        copies a record to mutate one field, while giving an attacker nothing -
        anyone holding a genuine record can use it directly. What must not
        survive a copy is the origin itself: see the synthetic case below.
        """
        original = production_shaped(_demo())
        copied = copy.deepcopy(original)

        assert acquisition_of(copied).is_production is True
        assert _run(copied).status is SolverStatus.SOLVED

    def test_copy_of_a_synthetic_record_is_still_synthetic(self):
        """Copying cannot launder a demo origin, even with every field rewritten.

        This is the T363 exploit plus one step: copy the synthetic record so the
        registry no longer holds it by identity, relabel the source, fabricate the
        quarters. The record still says where it came from.
        """
        data = _demo()
        data.source = DataSource.YAHOO_FINANCE
        data.market.price_timestamp = QUOTE
        _rebuild(data)
        forged = copy.deepcopy(data)

        assert acquisition_of(forged).kind == ACQUISITION_SYNTHETIC
        result = _run(forged)

        assert result.status is not SolverStatus.SOLVED
        assert _eligibility(result)["evidence"]["acquisition"]["kind"] == ACQUISITION_SYNTHETIC

    def test_synthetic_fallback_cannot_solve(self, monkeypatch):
        from data.providers import YahooFinanceProvider

        provider = YahooFinanceProvider(use_fallback=True, cache_enabled=False)
        monkeypatch.setattr(
            provider,
            "_get_financial_data_sync",
            lambda ticker: (_ for _ in ()).throw(RuntimeError("vendor down")),
        )
        import asyncio

        data = asyncio.run(provider.get_financial_data("AAPL"))
        assert acquisition_of(data).kind == ACQUISITION_SYNTHETIC

        result = _run(data)

        assert result.status is not SolverStatus.SOLVED

    def test_registered_provider_record_solves_even_with_the_label_wiped(self):
        """Authority is the registry, not the string - proved from both sides.

        The positive control cannot be passing because of ``source``: this record
        solves with no useful source label at all, while the negative cases above
        keep their (production-looking) label and are refused.
        """
        data = production_shaped(_demo())
        data.source = DataSource.YAHOO_FINANCE

        assert _run(data).status is SolverStatus.SOLVED

        # Same object, label removed: still a provider acquisition, still solves.
        data.source = None
        result = _run(data)

        assert result.status is SolverStatus.SOLVED
        assert _eligibility(result)["evidence"]["acquisition"]["kind"] == ACQUISITION_PROVIDER

    def test_unknown_record_with_a_forged_label_and_fabricated_rows(self):
        """Nothing but a label, no registry entry, fabricated quarters."""
        data = _demo()
        data.source = DataSource.YAHOO_FINANCE
        data.market.price_timestamp = QUOTE
        _rebuild(data)
        # Drop the synthetic record the provider registered by copying the object
        # - the copy has the same (forged) label and none of the provenance.
        forged = copy.deepcopy(data)
        forged.source = DataSource.YAHOO_FINANCE

        result = _run(forged)

        assert result.status is not SolverStatus.SOLVED
        assert not is_production_acquisition(acquisition_of(forged))


# ===========================================================================
# C. Public eligibility API — fail closed
# ===========================================================================
def _eligibility_kwargs():
    return dict(
        price=100.0,
        shares=100.0,
        target_ev=1000.0,
        wacc=0.09,
        terminal_growth=0.02,
        solver_meta={"converged": True, "relative_residual": 1e-12,
                     "search_bounds": [-0.5, 1.5], "solver_method": "brentq"},
        implied_revenue_cagr=0.05,
        value_per_share=10.0,
        growth_band_verdict="SOLVED_WITHIN_BASE_BAND",
        recompute_ev=lambda g: 1000.0,
        valuation_date="2027-01-01",
        latest_period_end="2026-09-30",
        market_cap=10000.0,
    )


class TestPublicApiFailsClosed:
    def _genuine_kwargs(self):
        kwargs = _eligibility_kwargs()
        kwargs.update(
            ttm_provenance={"kind": "quarterly_sum", "verified_against_quarters": True,
                            "annual_evidence": [], "imputed_fields": []},
            ttm_integrity={"quarters_available": 4, "usable": True,
                           "blocking_codes": [], "omitted_quarters": [],
                           "ambiguous_period_rows": [], "lags_latest_quarter": False},
            share_count_audit={"verified": True},
            acquisition=AcquisitionRecord(kind=ACQUISITION_PROVIDER, provider="test"),
        )
        return kwargs

    def test_genuine_evidence_passes(self):
        """The baseline: with real evidence objects the gate is satisfied."""
        assert check_solved_eligibility(**self._genuine_kwargs()).ok is True

    @pytest.mark.parametrize(
        "omitted,clause",
        [
            ("ttm_provenance", "ttm_construction_genuine"),
            ("ttm_integrity", "ttm_window_integrity"),
            ("share_count_audit", "share_count_value_verified"),
            ("acquisition", "trusted_acquisition"),
        ],
    )
    def test_each_omitted_argument_fails_its_clause(self, omitted, clause):
        kwargs = self._genuine_kwargs()
        kwargs.pop(omitted)

        result = check_solved_eligibility(**kwargs)

        assert result.ok is False
        assert result.checks[clause] is False

    def test_all_evidence_omitted_fails_every_authenticity_clause(self):
        result = check_solved_eligibility(**_eligibility_kwargs())

        assert result.ok is False
        for clause in (
            "ttm_construction_genuine",
            "ttm_window_integrity",
            "share_count_value_verified",
            "trusted_acquisition",
        ):
            assert result.checks[clause] is False

    def test_empty_evidence_mappings_are_not_a_pass(self):
        kwargs = self._genuine_kwargs()
        kwargs.update(ttm_provenance={}, ttm_integrity={}, share_count_audit={})

        result = check_solved_eligibility(**kwargs)

        assert result.ok is False


# ===========================================================================
# D. Final gate re-derives from evidence inputs
# ===========================================================================
def _gate(evidence, facts=None):
    from analysis.final_qualification import _authenticity_evidence_problem

    return _authenticity_evidence_problem({"evidence": evidence}, facts)


class TestFinalGateRederivesEvidence:
    def test_genuine_evidence_passes(self):
        assert _gate(genuine_evidence()) is None

    def test_forged_matches_flag_with_contradictory_rows_is_refused(self):
        evidence = genuine_evidence()
        evidence["ttm_recompute"]["reported"]["revenue"] = 900.0  # rows say 1000

        problem = _gate(evidence)

        assert problem is not None and problem[0] == "TTM_RECOMPUTE_CONTRADICTED"

    def test_forged_matches_flag_without_rows_is_refused(self):
        evidence = genuine_evidence()
        evidence["ttm_recompute"].pop("rows")

        problem = _gate(evidence)

        assert problem is not None and problem[0] == "TTM_RECOMPUTE_UNVERIFIABLE"

    def test_forged_verified_flag_with_contradictory_share_value_is_refused(self):
        evidence = genuine_evidence()
        for candidate in evidence["share_count"]["candidates"]:
            if candidate["authoritative"]:
                candidate["value"] = 900.0  # consumed is 100

        problem = _gate(evidence)

        assert problem is not None and problem[0] == "SHARE_COUNT_EVIDENCE_CONTRADICTED"

    def test_empty_blocking_codes_cannot_hide_non_quarterly_rows(self):
        evidence = genuine_evidence()
        for row in evidence["ttm_window"]["window_rows"]:
            row["period_type"] = "annual"
        evidence["ttm_window"]["blocking_codes"] = []

        problem = _gate(evidence)

        assert problem is not None and problem[0] == "TTM_WINDOW_PERIOD_TYPE_NOT_QUARTERLY"

    def test_window_rows_missing_is_refused(self):
        evidence = genuine_evidence()
        evidence["ttm_window"].pop("window_rows")

        problem = _gate(evidence)

        assert problem is not None and problem[0] == "TTM_WINDOW_PERIOD_TYPE_UNVERIFIED"

    def test_missing_acquisition_is_refused(self):
        evidence = genuine_evidence()
        evidence.pop("acquisition")

        problem = _gate(evidence)

        assert problem is not None and problem[0] == "ACQUISITION_EVIDENCE_MISSING"

    def test_synthetic_acquisition_is_refused(self):
        problem = _gate(genuine_evidence(acquisition_kind=ACQUISITION_SYNTHETIC))

        assert problem is not None and problem[0] == "ACQUISITION_NOT_PRODUCTION"

    def test_facts_that_disagree_with_the_rows_are_refused(self):
        facts = {"revenue": 1234.0, "shares_ttm": 100.0}

        problem = _gate(genuine_evidence(), facts)

        assert problem is not None and problem[0] == "TTM_RECOMPUTE_CONTRADICTED"

    def test_facts_shares_disagreeing_with_the_audit_are_refused(self):
        facts = {"revenue": 1000.0, "shares_ttm": 500.0}

        problem = _gate(genuine_evidence(), facts)

        assert problem is not None and problem[0] == "SHARE_COUNT_EVIDENCE_CONTRADICTED"


# ===========================================================================
# E. Regression preservation
# ===========================================================================
class TestRegressionPreserved:
    def test_annual_fallback_still_refused(self):
        data = production_shaped(_demo())
        data.quarterly_income = []
        data.ttm.period_end = "TTM(approx from 2025-09-30)"

        result = _run(data)

        assert result.status is SolverStatus.DATA_AUTHENTICITY_UNVERIFIED
        assert _eligibility(result)["checks"]["ttm_construction_genuine"] is False

    def test_forged_ttm_label_still_refused(self):
        data = production_shaped(_demo())
        data.ttm.period_end = "TTM(2027-03-31)"  # later than any source row

        result = _run(data)

        assert result.status is not SolverStatus.SOLVED

    def test_synthetic_display_is_still_supported(self):
        """Demo runs still produce a number - capped, never SOLVED."""
        data = _demo()

        result = _run(data)

        assert result.status is SolverStatus.APPROXIMATE
        assert result.value_per_share is not None

    def test_registering_is_the_only_way_in(self):
        data = production_shaped(_demo(), register=False)
        assert not acquisition_of(data).is_production

        as_provider_record(data)

        assert acquisition_of(data).is_production is True
