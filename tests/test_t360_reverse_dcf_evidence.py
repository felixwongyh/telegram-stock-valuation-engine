"""T360 — the four false-SOLVED findings from the T359 Role-B audit.

F-1  a forged ``period_end`` established four-quarter construction, so an annual
     fallback solved.
F-2  ``ttm.shares_outstanding`` was never value-verified: a substituted
     denominator repriced every per-share figure and still solved.
F-3  a TTM could omit an available newer quarter and still solve.
F-4  the final gate trusted serialized authenticity booleans without validating
     the evidence behind them.

Every test drives the real production path (``ReverseDCFModel.calculate`` /
``run``), the real verifiers (``ttm_construction_provenance``,
``verify_ttm_against_quarters``, ``verify_share_count_value``,
``check_production_ttm``) or the real gate
(``analysis.final_qualification._numerical_gate``). None asserts on source text:
the defect being prevented is a confident number, not a string.
"""

from __future__ import annotations

import copy
from datetime import datetime

import pytest

from analysis.final_qualification import (
    FinalStatus,
    _numerical_gate,
    evaluate_final_qualification,
)
from classification.classifier import BusinessClassifier
from config import DataSource, GrowthBandVerdict, SolverStatus
from data import DataValidator, FinancialNormalizer, SyntheticDataProvider
from data.models import FinancialStatement
from data.ttm_integrity import (
    TTM_ANNUAL_METHODS,
    TTM_PROVENANCE_ANNUAL_FALLBACK,
    TTM_PROVENANCE_QUARTERLY_SUM,
    TTM_PROVENANCE_UNKNOWN,
    check_production_ttm,
    ttm_construction_provenance,
    verify_share_count_value,
    verify_ttm_against_quarters,
)
from data.provenance import DataOriginType, stamp
from models.reverse_dcf import ReverseDCFModel
from tests._production_shape import (
    as_provider_record,
    genuine_evidence,
)
from models.solved_eligibility import (
    AUTHENTICITY_CLAUSES,
    check_solved_eligibility,
)

QUOTE_INSTANT = datetime(2027, 1, 1)
QUARTER_ENDS = ("2025-12-31", "2026-03-31", "2026-06-30", "2026-09-30")
_SUMMED = (
    "revenue", "gross_profit", "operating_income", "ebit", "ebitda", "net_income",
    "depreciation_amortization", "capex", "operating_cash_flow", "free_cash_flow",
    "interest_expense", "income_tax", "stock_based_compensation",
)


# ---------------------------------------------------------------------------
# fixtures / builders
# ---------------------------------------------------------------------------
@pytest.fixture(scope="module")
def base_data():
    raw = SyntheticDataProvider().get_financial_data("AAPL")
    data = FinancialNormalizer().normalize_all(raw)
    DataValidator().validate(data)
    return data


@pytest.fixture(scope="module")
def profile(base_data):
    return BusinessClassifier().classify(base_data)


def _live(data):
    d = copy.deepcopy(data)
    d.source = DataSource.YAHOO_FINANCE
    d.market.price_timestamp = QUOTE_INSTANT
    for stmt in d.annual_income:
        stmt.period_end = "2026-09-30"
    # T366: sealing is bound to the exact data, so it happens at the point of
    # use (``_run``) rather than here - the tests mutate this record afterwards.
    return d


def _quarter(end, ttm, *, scale=0.25, shares=None):
    stmt = FinancialStatement(
        period_end=end,
        period_type="quarterly",
        currency=ttm.currency,
        shares_outstanding=shares if shares is not None else ttm.shares_outstanding,
    )
    for name in _SUMMED:
        value = getattr(ttm, name, None)
        setattr(stmt, name, None if value is None else float(value) * scale)
    return stmt


def _genuine(data, ends=QUARTER_ENDS):
    """A real four-quarter dataset with the TTM the normalizer builds from it."""
    d = _live(data)
    quarters = [_quarter(end, d.ttm) for end in ends]
    d.quarterly_income = quarters
    rebuilt = FinancialNormalizer.compute_ttm_from_quarters(quarters)
    assert rebuilt is not None
    d.ttm = rebuilt
    return d


def _run(data, profile, *, live: bool = True):
    """Value ``data``.

    ``live=True`` declares this exact record as the provider's response (sealed
    at the point of use, after the test's own mutations). ``live=False`` keeps a
    demo record's origin, which is what the demo-authority tests exercise.
    """
    if live:
        as_provider_record(data, detail="t360-live")
    return ReverseDCFModel().calculate(data, profile)


def _eligibility(result):
    return result.breakdown.get("solved_eligibility") or {}


def _facts(**over):
    """A fully-qualified serialized record; individual fields are then forged."""
    facts = {
        "ticker": "T",
        "rd_status": "Solved",
        "rd_solver_meta": {
            "converged": True,
            "relative_residual": 1e-12,
            "n_roots_detected": 1,
            "multiple_roots": False,
        },
        "rd_growth_band_verdict": GrowthBandVerdict.WITHIN_BASE_BAND.value,
        "rd_implied_revenue_cagr": 0.08,
        "rd_base_fcf": 100.0,
        "rd_projection_vs_reported_fcf": {"relative_gap": 0.0},
        "rd_fcf_base_quality": {},
        "rd_fcf_source": "reported",
        "price": 100.0,
        "shares_ttm": 100.0,
        "revenue": 1000.0,
        "currency_mismatch": [],
        "rd_economic_validity": {
            "passed": True,
            "failed": [],
            "base_fcf": 100.0,
            "fcf_reconciliation_gap": 0.0,
        },
        "rd_evidence_qualification": {
            "status": "QUALIFIED",
            "ok": True,
            "source": "M1-M4",
            "currency": "USD",
        },
        "rd_financial_qualification": {"passed": True, "ok": True},
        "price_qualification": "qualified",
        "valuation_basis": "per_share",
        "rd_solved_eligibility": {
            "passed": True,
            "checks": {
                "finite_price_and_shares": True,
                "finite_target_wacc_tg": True,
                "projection_inputs_ok": True,
                "model_applicable": True,
                "no_blocking_data_quality": True,
                "solver_converged": True,
                "residual_within_tolerance": True,
                "outputs_finite": True,
                "band_and_root_recorded": True,
                "root_independently_recomputed": True,
                **{name: True for name in AUTHENTICITY_CLAUSES},
            },
            "evidence": _genuine_evidence(),
        },
    }
    facts.update(over)
    return facts


def _genuine_evidence():
    # T364: the gate re-derives its verdicts from the evidence's inputs, so the
    # fixture carries them (four rows, share candidates, acquisition record).
    return genuine_evidence()


# ===========================================================================
# F-1 — TTM provenance must not be label-based
# ===========================================================================
class TestF1ProvenanceIsEvidenceNotLabel:
    def test_annual_only_fallback_is_refused(self, base_data, profile):
        """No quarterly rows at all: nothing can be recomputed, so nothing is proven."""
        d = _live(base_data)
        d.quarterly_income = []
        d.ttm.period_end = "TTM(approx from 2026-09-30)"

        result = _run(d, profile)

        checks = _eligibility(result)["checks"]
        assert checks["ttm_construction_genuine"] is False
        assert result.status is SolverStatus.DATA_AUTHENTICITY_UNVERIFIED

    def test_annual_fallback_with_forged_quarterly_label_is_refused(
        self, base_data, profile
    ):
        """Relabelling the period does not remove the annual derivation stamps."""
        d = _live(base_data)
        d.quarterly_income = []
        d.ttm.period_end = "TTM(2026-09-30)"  # forged: quarterly-looking
        for name in ("revenue", "operating_cash_flow", "capex", "free_cash_flow"):
            if getattr(d.ttm, name, None) is None:
                continue
            stamp(
                d.ttm, name, DataOriginType.ESTIMATED,
                derivation_method="TTM_FROM_LATEST_ANNUAL",
                source_provider="normalizer",
            )

        provenance = ttm_construction_provenance(d.ttm)

        assert provenance["kind"] == TTM_PROVENANCE_ANNUAL_FALLBACK
        assert "derivation_method" in provenance["annual_evidence"]
        assert provenance["label_is_quarterly"] is True
        result = _run(d, profile)
        assert _eligibility(result)["checks"]["ttm_construction_genuine"] is False
        assert result.status is SolverStatus.DATA_AUTHENTICITY_UNVERIFIED

    def test_forged_derivation_methods_still_need_the_arithmetic(
        self, base_data, profile
    ):
        """Forging ``TTM_SUM_4Q`` cannot mint authority: the sum is recomputed."""
        d = _live(base_data)
        d.quarterly_income = []
        d.ttm.period_end = "TTM(2026-09-30)"
        for name in ("revenue", "operating_cash_flow", "capex", "free_cash_flow"):
            if getattr(d.ttm, name, None) is None:
                continue
            stamp(
                d.ttm, name, DataOriginType.DERIVED,
                derivation_method="TTM_SUM_4Q",
                source_provider="normalizer",
            )

        provenance = ttm_construction_provenance(d.ttm)  # no recomputation passed

        assert provenance["kind"] == TTM_PROVENANCE_UNKNOWN
        assert "TTM_SUM_4Q" in provenance["derivation_methods"]  # forged stamp
        assert provenance["construction_evidence"] == "stamp_only"
        result = _run(d, profile)
        assert _eligibility(result)["checks"]["ttm_construction_genuine"] is False
        assert result.status is SolverStatus.DATA_AUTHENTICITY_UNVERIFIED

    def test_quarterly_label_with_wrong_arithmetic_is_refused(
        self, base_data, profile
    ):
        """Four quarters exist and the label says TTM - but the figure is not their sum."""
        d = _genuine(base_data)
        d.ttm.revenue = float(d.ttm.revenue) * 1.4
        d.ttm.period_end = f"TTM({QUARTER_ENDS[-1]})"

        verification = verify_ttm_against_quarters(d, d.ttm)

        assert verification["matches"] is False
        result = _run(d, profile)
        assert _eligibility(result)["checks"]["ttm_construction_genuine"] is False
        assert result.status is SolverStatus.DATA_AUTHENTICITY_UNVERIFIED

    def test_missing_quarterly_source_rows_are_refused(self, base_data, profile):
        """One row short: the TTM cannot be recomputed, so it cannot be claimed."""
        d = _genuine(base_data)
        d.quarterly_income = list(d.quarterly_income)[1:]  # drop a quarter

        assert verify_ttm_against_quarters(d, d.ttm)["matches"] is None
        result = _run(d, profile)

        assert _eligibility(result)["checks"]["ttm_construction_genuine"] is False
        assert result.status is SolverStatus.DATA_AUTHENTICITY_UNVERIFIED

    def test_genuine_four_quarter_construction_is_solved(self, base_data, profile):
        """Positive control: real quarters, real sum, genuinely SOLVED."""
        d = _genuine(base_data)

        verification = verify_ttm_against_quarters(d, d.ttm)
        provenance = ttm_construction_provenance(
            d.ttm, verified_against_quarters=verification["matches"]
        )
        result = _run(d, profile)

        assert verification["matches"] is True
        assert provenance["kind"] == TTM_PROVENANCE_QUARTERLY_SUM
        assert provenance["construction_evidence"] == "derivation_method+recompute"
        checks = _eligibility(result)["checks"]
        assert checks["ttm_construction_genuine"] is True
        assert result.status is SolverStatus.SOLVED

    def test_label_alone_never_establishes_construction(self, base_data):
        """The same record is ``unknown`` with and without a quarterly label."""
        d = _genuine(base_data)
        for label in (f"TTM({QUARTER_ENDS[-1]})", "TTM", ""):
            d.ttm.period_end = label
            assert ttm_construction_provenance(d.ttm)["kind"] == TTM_PROVENANCE_UNKNOWN


# ===========================================================================
# F-2 — share count value integrity
# ===========================================================================
class TestF2ShareCountValueIntegrity:
    def test_consumed_shares_are_verified_against_the_source_statement(self, base_data):
        d = _genuine(base_data)

        audit = verify_share_count_value(d, d.ttm)

        assert audit["verified"] is True
        assert audit["matched_source"] == "quarterly_income[newest]"
        assert audit["max_relative_deviation"] == pytest.approx(0.0)

    def test_ten_percent_substitution_cannot_solve(self, base_data, profile):
        """Only ``ttm.shares_outstanding`` moves; the statements do not."""
        d = _genuine(base_data)
        d.ttm.shares_outstanding = float(d.ttm.shares_outstanding) * 1.10

        audit = verify_share_count_value(d, d.ttm)
        result = _run(d, profile)

        assert audit["verified"] is False
        assert audit["max_relative_deviation"] == pytest.approx(0.10, abs=5e-3)
        checks = _eligibility(result)["checks"]
        assert checks["share_count_value_verified"] is False
        assert result.status is not SolverStatus.SOLVED
        assert result.status is SolverStatus.DATA_AUTHENTICITY_UNVERIFIED

    def test_market_cap_check_alone_would_have_passed_the_substitution(
        self, base_data, profile
    ):
        """Why the old guard was insufficient: 10% sits inside the 25% band."""
        d = _genuine(base_data)
        d.ttm.shares_outstanding = float(d.ttm.shares_outstanding) * 1.10
        # The provider's market cap is unchanged, so price x shares deviates by
        # 10% - inside ``SHARE_CALIBER_TOL`` (25%).
        price = float(d.market.current_price)
        shares = float(d.ttm.shares_outstanding)
        if d.market.market_cap:
            deviation = abs(price * shares - float(d.market.market_cap)) / float(
                d.market.market_cap
            )
            assert deviation < 0.25
        result = _run(d, profile)
        assert _eligibility(result)["checks"]["share_caliber_consistent"] is True
        assert _eligibility(result)["checks"]["share_count_value_verified"] is False

    def test_summed_quarterly_shares_are_not_accepted(self, base_data, profile):
        """Shares are a stock: four quarters summed is a different number."""
        d = _genuine(base_data)
        quarter_total = sum(
            float(q.shares_outstanding) for q in d.quarterly_income
        )
        d.ttm.shares_outstanding = quarter_total

        audit = verify_share_count_value(d, d.ttm)
        result = _run(d, profile)

        assert audit["verified"] is False
        assert result.status is not SolverStatus.SOLVED

    def test_weighted_average_caliber_is_recorded_not_enforced(self, base_data):
        """A legitimate diluted-weighted difference is not a failure."""
        d = _genuine(base_data)
        d.market.sec_weighted_avg_diluted = float(d.ttm.shares_outstanding) * 1.03

        audit = verify_share_count_value(d, d.ttm)

        assert audit["verified"] is True
        calibers = {c["caliber"] for c in audit["non_comparable"]}
        assert "weighted_avg_diluted" in calibers

    def test_no_authoritative_evidence_refuses(self, base_data, profile):
        """An unverifiable denominator is not a pass."""
        d = _genuine(base_data)
        d.quarterly_income = []
        d.annual_income = []

        audit = verify_share_count_value(d, d.ttm)
        result = _run(d, profile)

        assert audit["verified"] is None
        assert _eligibility(result)["checks"]["share_count_value_verified"] is False
        assert result.status is not SolverStatus.SOLVED

    def test_genuine_shares_are_solved(self, base_data, profile):
        """Positive control for the share-count clause."""
        d = _genuine(base_data)
        result = _run(d, profile)
        assert _eligibility(result)["checks"]["share_count_value_verified"] is True
        assert result.status is SolverStatus.SOLVED


# ===========================================================================
# F-3 — the TTM window must be current
# ===========================================================================
class TestF3CurrentTtmWindow:
    def test_latest_available_quarter_is_included(self, base_data, profile):
        d = _genuine(base_data)

        report = check_production_ttm(d, d.ttm)
        result = _run(d, profile)

        assert report["window_end"] == QUARTER_ENDS[-1]
        assert report["lags_latest_quarter"] is False
        assert report["omitted_quarters"] == []
        assert _eligibility(result)["checks"]["ttm_window_integrity"] is True
        assert result.status is SolverStatus.SOLVED

    def test_newer_eligible_quarter_omitted_is_refused(self, base_data, profile):
        """A genuine window that stops short of data the dataset already carries."""
        d = _genuine(base_data)
        newer = _quarter("2026-12-31", d.ttm)
        d.quarterly_income = list(d.quarterly_income) + [newer]

        report = check_production_ttm(d, d.ttm)
        result = _run(d, profile)

        assert report["lags_latest_quarter"] is True
        assert report["omitted_quarters"] == ["2026-12-31"]
        assert "TTM_STALE_WINDOW" in report["blocking_codes"]
        assert report["usable"] is False
        assert _eligibility(result)["checks"]["ttm_window_integrity"] is False
        assert result.status is SolverStatus.DATA_AUTHENTICITY_UNVERIFIED

    def test_newer_quarter_without_values_is_unavailable_not_omitted(
        self, base_data, profile
    ):
        """A row that cannot be summed is unavailable; its absence is arithmetic."""
        d = _genuine(base_data)
        empty = FinancialStatement(
            period_end="2026-12-31", period_type="quarterly",
            currency=d.ttm.currency,
        )
        d.quarterly_income = list(d.quarterly_income) + [empty]

        report = check_production_ttm(d, d.ttm)
        result = _run(d, profile)

        assert report["omitted_quarters"] == []
        assert report["unavailable_quarters"] == ["2026-12-31"]
        assert report["lags_latest_quarter"] is False
        assert "TTM_STALE_WINDOW" not in report["blocking_codes"]
        assert _eligibility(result)["checks"]["ttm_window_integrity"] is True
        assert result.status is SolverStatus.SOLVED

    def test_fiscal_year_end_transition_window_is_still_audited(
        self, base_data, profile
    ):
        """A shifted (52/53-week style) but contiguous window remains usable."""
        ends = ("2026-01-03", "2026-04-04", "2026-07-04", "2026-10-03")
        d = _genuine(base_data, ends=ends)

        report = check_production_ttm(d, d.ttm)
        result = _run(d, profile)

        assert report["window_end"] == ends[-1]
        assert report["omitted_quarters"] == []
        assert _eligibility(result)["checks"]["ttm_window_integrity"] is True
        assert result.status is SolverStatus.SOLVED

    def test_older_source_with_no_newer_quarter_is_current(self, base_data, profile):
        """No newer eligible quarter exists: the window is as current as the data."""
        d = _genuine(base_data)

        report = check_production_ttm(d, d.ttm)
        result = _run(d, profile)

        assert report["latest_quarter_end"] == report["window_end"]
        assert report["lags_latest_quarter"] is False
        assert result.status is SolverStatus.SOLVED

    def test_window_end_is_disclosed(self, base_data, profile):
        d = _genuine(base_data)
        result = _run(d, profile)
        window = result.breakdown["data_authenticity"]["ttm_window"]
        assert window["window_end"] == QUARTER_ENDS[-1]
        assert "omitted_quarters" in window


# ===========================================================================
# F-4 — the final gate validates evidence, not booleans
# ===========================================================================
class TestF4FinalQualificationEvidence:
    def test_consistent_genuine_record_passes(self):
        gate = _numerical_gate(_facts())
        assert gate.passed is True, gate.detail
        # The record is a serialized snapshot, so the *process-local* trusted
        # qualification is still required for a final SOLVED - that invariant is
        # untouched here (T23). What must hold is that the numerical gate itself
        # raised no objection.
        evaluated = evaluate_final_qualification(_facts())
        assert evaluated.gates["numerical"].passed is True
        assert evaluated.final_status != FinalStatus.DATA_ERROR.value

    def test_all_booleans_true_with_annual_provenance_is_refused(self):
        facts = _facts()
        facts["rd_solved_eligibility"]["evidence"]["ttm_provenance"].update(
            {"kind": TTM_PROVENANCE_ANNUAL_FALLBACK, "annual_evidence": ["period_label"]}
        )

        gate = _numerical_gate(facts)

        assert gate.passed is False
        assert gate.reason_code == "TTM_EVIDENCE_CONTRADICTED"
        assert evaluate_final_qualification(facts).final_status != FinalStatus.SOLVED.value

    def test_all_booleans_true_with_no_verification_is_refused(self):
        facts = _facts()
        facts["rd_solved_eligibility"]["evidence"]["ttm_provenance"][
            "verified_against_quarters"
        ] = None

        gate = _numerical_gate(facts)

        assert gate.passed is False
        assert gate.reason_code == "TTM_EVIDENCE_CONTRADICTED"

    def test_all_booleans_true_with_unknown_but_undeclared_provenance_is_refused(self):
        facts = _facts()
        facts["rd_solved_eligibility"]["evidence"]["ttm_provenance"].update(
            {"kind": TTM_PROVENANCE_UNKNOWN, "verified_against_quarters": None}
        )

        gate = _numerical_gate(facts)

        assert gate.passed is False
        assert gate.reason_code == "TTM_EVIDENCE_CONTRADICTED"

    def test_all_booleans_true_with_blocking_window_is_refused(self):
        facts = _facts()
        facts["rd_solved_eligibility"]["evidence"]["ttm_window"][
            "blocking_codes"
        ] = ["MISSING_QUARTER"]

        gate = _numerical_gate(facts)

        assert gate.passed is False
        assert gate.reason_code == "TTM_WINDOW_BLOCKING"

    def test_all_booleans_true_with_omitted_quarter_is_refused(self):
        facts = _facts()
        facts["rd_solved_eligibility"]["evidence"]["ttm_window"].update(
            {"omitted_quarters": ["2026-12-31"], "lags_latest_quarter": True}
        )

        gate = _numerical_gate(facts)

        assert gate.passed is False
        assert gate.reason_code == "TTM_WINDOW_STALE"

    def test_missing_provenance_is_refused(self):
        facts = _facts()
        del facts["rd_solved_eligibility"]["evidence"]["ttm_provenance"]

        gate = _numerical_gate(facts)

        assert gate.passed is False
        assert gate.reason_code == "TTM_EVIDENCE_MISSING"

    def test_missing_evidence_block_is_refused(self):
        facts = _facts()
        del facts["rd_solved_eligibility"]["evidence"]

        gate = _numerical_gate(facts)

        assert gate.passed is False
        assert gate.reason_code == "TTM_EVIDENCE_MISSING"

    def test_malformed_provenance_is_refused(self):
        facts = _facts()
        facts["rd_solved_eligibility"]["evidence"]["ttm_provenance"] = "quarterly_sum"

        gate = _numerical_gate(facts)

        assert gate.passed is False
        assert gate.reason_code == "TTM_EVIDENCE_MISSING"

    def test_share_evidence_contradiction_is_refused(self):
        facts = _facts()
        facts["rd_solved_eligibility"]["evidence"]["share_count"] = {
            "verified": False,
            "consumed": 110.0,
        }

        gate = _numerical_gate(facts)

        assert gate.passed is False
        assert gate.reason_code == "SHARE_COUNT_EVIDENCE_CONTRADICTED"

    def test_missing_share_evidence_is_refused(self):
        facts = _facts()
        del facts["rd_solved_eligibility"]["evidence"]["share_count"]

        gate = _numerical_gate(facts)

        assert gate.passed is False
        assert gate.reason_code == "SHARE_COUNT_EVIDENCE_MISSING"

    def test_window_end_disagreeing_with_provenance_is_refused(self):
        facts = _facts()
        facts["rd_solved_eligibility"]["evidence"]["ttm_window"]["window_end"] = "2026-06-30"

        gate = _numerical_gate(facts)

        assert gate.passed is False
        assert gate.reason_code == "TTM_EVIDENCE_CONTRADICTED"

    def test_four_quarter_claim_with_too_few_quarters_is_refused(self):
        facts = _facts()
        facts["rd_solved_eligibility"]["evidence"]["ttm_window"]["quarters_available"] = 3

        gate = _numerical_gate(facts)

        assert gate.passed is False
        assert gate.reason_code == "TTM_EVIDENCE_CONTRADICTED"

    def test_real_model_evidence_is_accepted_end_to_end(self, base_data, profile):
        """The production record carries evidence the gate accepts unchanged."""
        d = _genuine(base_data)
        result = _run(d, profile)
        eligibility = _eligibility(result)

        assert eligibility["checks"]["ttm_construction_genuine"] is True
        assert eligibility["checks"]["share_count_value_verified"] is True
        evidence = eligibility["evidence"]
        assert evidence["ttm_provenance"]["kind"] == TTM_PROVENANCE_QUARTERLY_SUM
        assert evidence["ttm_provenance"]["verified_against_quarters"] is True
        assert evidence["ttm_window"]["blocking_codes"] == []
        assert evidence["share_count"]["verified"] is True


# ===========================================================================
# Cross-boundary: caller-controlled requirements cannot authorize production
# ===========================================================================
class TestRequirementBoundary:
    def test_caller_supplied_requirement_boolean_cannot_authorize(self):
        """A requirement claiming a fiscal dimension cannot make an annual TTM genuine."""
        annual = {
            "kind": TTM_PROVENANCE_ANNUAL_FALLBACK,
            "verified_against_quarters": False,
            "imputed_fields": [],
        }
        result = check_solved_eligibility(
            price=100.0,
            shares=100.0,
            target_ev=1000.0,
            wacc=0.09,
            terminal_growth=0.02,
            solver_meta={"converged": True, "relative_residual": 1e-12},
            implied_revenue_cagr=0.05,
            value_per_share=100.0,
            growth_band_verdict=GrowthBandVerdict.WITHIN_BASE_BAND.value,
            ttm_provenance=annual,
            ttm_integrity={"quarters_available": 0},
            share_count_audit={"verified": True},
        )
        assert result.checks["ttm_construction_genuine"] is False
        assert result.ok is False

    def test_share_audit_is_not_caller_assertable(self):
        """A hand-built audit dict with ``verified=None`` refuses the clause."""
        result = check_solved_eligibility(
            price=100.0,
            shares=100.0,
            target_ev=1000.0,
            wacc=0.09,
            terminal_growth=0.02,
            solver_meta={"converged": True, "relative_residual": 1e-12},
            implied_revenue_cagr=0.05,
            value_per_share=100.0,
            growth_band_verdict=GrowthBandVerdict.WITHIN_BASE_BAND.value,
            ttm_provenance={"kind": TTM_PROVENANCE_QUARTERLY_SUM,
                            "verified_against_quarters": True,
                            "imputed_fields": []},
            ttm_integrity={"quarters_available": 4, "usable": True,
                           "omitted_quarters": []},
            share_count_audit={"verified": None},
        )
        assert result.checks["share_count_value_verified"] is False
        assert result.ok is False

    def test_requirement_replacement_between_acquisition_and_gate_fails_closed(
        self, base_data, profile
    ):
        """Replacing the serialized eligibility block after the run is refused."""
        d = _genuine(base_data)
        result = _run(d, profile)
        facts = _facts()
        facts["rd_solved_eligibility"] = copy.deepcopy(
            result.breakdown["solved_eligibility"]
        )
        # A forger flips every authenticity boolean to True and drops the
        # evidence - the gate must not accept the record on the booleans.
        for name in AUTHENTICITY_CLAUSES:
            facts["rd_solved_eligibility"]["checks"][name] = True
        facts["rd_solved_eligibility"]["evidence"]["ttm_provenance"][
            "verified_against_quarters"
        ] = None

        gate = _numerical_gate(facts)

        assert gate.passed is False
        assert gate.reason_code == "TTM_EVIDENCE_CONTRADICTED"

    def test_annual_derivation_methods_are_the_annual_set(self):
        """The annual evidence list is a closed set, not a heuristic on the label."""
        assert "TTM_FROM_LATEST_ANNUAL" in TTM_ANNUAL_METHODS
        assert "TTM_SUM_4Q" not in TTM_ANNUAL_METHODS
