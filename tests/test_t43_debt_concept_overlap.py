"""T43 — Role A debt concept overlap remediation (closes T42 RA-1a).

T42 reproduced a false-SOLVED: ``DebtCurrent`` (total current debt) summed with
``ShortTermBorrowings``, and ``LongTermDebt`` (total, incl. current) summed with
``LongTermDebtCurrent``, double-count a liability yet still reconcile to a
double-counted provider ``total_debt`` and yield ``SOLVED``.

The debt selection is now mutually exclusive (``select_mutually_exclusive_debt``):
each concept maps to one semantic family, a total is never added to its own
component, duplicate/ambiguous selections are refused, and only representation A
(total current debt + noncurrent LTD) or B (short-term borrowings + current LTD +
noncurrent LTD) is accepted.

Governing principle: 宁可少一只 SOLVED，也不能多一只错误的 SOLVED.
The test-only signer exercises the model path only; it is NOT production
provenance (RA-2 / RA-4 / M5 remain out of scope).
"""

from __future__ import annotations

import pickle
from datetime import date

import pytest

from analysis.evidence_context_builder import reconcile_balance_sheet_for_context
from analysis.final_qualification import (
    FinalStatus,
    evaluate_final_qualification,
    validate_current_result_qualification,
)
from benchmark import report as bench_report
from config import SolverStatus
from reporting.dashboard import _MODEL_STATUS_LABELS
from tests.audit import test_t18_a04_valuation_qualification as t18
from tests._production_shape import restamp
from tests.test_t41_debt_cash_source_qualification import _codes, _fact, _report


CASH = 50.0


def _bs(entries, cash=CASH):
    """Build balance-sheet facts from ``(key, concept, value)`` entries."""
    facts = {}
    for key, concept, value in entries:
        facts[f"balance_sheet:{key}"] = _fact(concept, value)
    if cash is not None:
        facts["balance_sheet:cash_and_equivalents"] = _fact(
            "CashAndCashEquivalentsAtCarryingValue", cash
        )
    return facts


def _consistent_data(total_debt, cash=CASH):
    """A model snapshot whose net-debt identity matches the provider total."""
    data = t18._model_data()
    data.market.total_debt = float(total_debt)
    data.market.cash_and_equivalents = float(cash)
    data.market.net_debt = float(total_debt) - float(cash)
    # T372: these are provider-supplied figures, so the claim covers them.
    return restamp(data)


def _end_to_end(total_debt, entries, cash=CASH, **data_attrs):
    data = _consistent_data(total_debt, cash)
    for name, value in data_attrs.items():
        setattr(data.market, name, value)
    if data_attrs:
        # T372: `leases_in_debt` and friends are provider flags; the claim must
        # cover them before the model runs.
        restamp(data)
    facts = _bs(entries, cash=cash)
    ctx = t18._context(data=data, balance_sheet_facts=facts)
    return data, facts, t18._run(data, ctx)


# ===========================================================================
# T42 exact reproductions (unit + end-to-end)
# ===========================================================================

class TestT42Reproductions:
    def test_case_a_current_debt_overlap_refused(self):
        # ShortTermBorrowings=10, DebtCurrent=15 (=10+5), LongTermDebtNoncurrent=85
        # provider total_debt = 110 (double-counted; true debt = 100).
        entries = [
            ("short_term_borrowings", "ShortTermBorrowings", 10.0),
            ("current_portion_long_term_debt", "DebtCurrent", 15.0),
            ("long_term_debt", "LongTermDebtNoncurrent", 85.0),
        ]
        data, facts, result = _end_to_end(110.0, entries)
        report = _report(data, facts)
        assert not report.ok
        assert "TOTAL_DEBT:CONCEPT_OVERLAP" in _codes(report)
        assert result.status is SolverStatus.DEBT_CASH_SOURCE_UNVERIFIED
        assert result.status is not SolverStatus.SOLVED

    def test_case_b_long_term_debt_overlap_refused(self):
        # ShortTermBorrowings=10, LongTermDebtCurrent=5, LongTermDebt=90 (=5+85)
        # provider total_debt = 105 (double-counted; true debt = 100).
        entries = [
            ("short_term_borrowings", "ShortTermBorrowings", 10.0),
            ("current_portion_long_term_debt", "LongTermDebtCurrent", 5.0),
            ("long_term_debt", "LongTermDebt", 90.0),
        ]
        data, facts, result = _end_to_end(105.0, entries)
        report = _report(data, facts)
        assert not report.ok
        assert "LONG_TERM_DEBT_TOTAL:AMBIGUOUS_SELECTION" in _codes(report)
        assert result.status is SolverStatus.DEBT_CASH_SOURCE_UNVERIFIED
        assert result.status is not SolverStatus.SOLVED


# ===========================================================================
# Additional overlap / duplicate probes
# ===========================================================================

class TestOverlapProbes:
    def _refused(self, entries, provider=100.0):
        data = _consistent_data(provider)
        report = _report(data, _bs(entries))
        assert not report.ok, report.reason_codes()
        return _codes(report)

    def test_duplicate_short_term_debt_concept_refused(self):
        codes = self._refused([
            ("short_term_borrowings", "ShortTermBorrowings", 10.0),
            ("current_portion_long_term_debt", "ShortTermBorrowings", 20.0),
            ("long_term_debt", "LongTermDebtNoncurrent", 85.0),
        ])
        assert "SHORT_TERM_BORROWINGS:AMBIGUOUS_SELECTION" in codes

    def test_duplicate_current_debt_fact_refused(self):
        codes = self._refused([
            ("current_debt_total", "DebtCurrent", 15.0),
            ("current_portion_long_term_debt", "DebtCurrent", 20.0),
            ("long_term_debt", "LongTermDebtNoncurrent", 85.0),
        ])
        assert "CURRENT_DEBT_TOTAL:AMBIGUOUS_SELECTION" in codes

    def test_alias_concepts_in_one_family_refused(self):
        codes = self._refused([
            ("short_term_borrowings", "ShortTermBorrowings", 10.0),
            ("current_portion_long_term_debt", "CommercialPaper", 5.0),
            ("long_term_debt", "LongTermDebtNoncurrent", 85.0),
        ])
        assert "SHORT_TERM_BORROWINGS:CONCEPT_OVERLAP" in codes

    def test_total_current_plus_short_term_component_refused(self):
        codes = self._refused([
            ("current_debt_total", "DebtCurrent", 15.0),
            ("short_term_borrowings", "ShortTermBorrowings", 10.0),
            ("long_term_debt", "LongTermDebtNoncurrent", 85.0),
        ])
        assert "TOTAL_DEBT:CONCEPT_OVERLAP" in codes

    def test_total_current_plus_current_ltd_refused(self):
        codes = self._refused([
            ("current_debt_total", "DebtCurrent", 15.0),
            ("current_portion_long_term_debt", "LongTermDebtCurrent", 5.0),
            ("long_term_debt", "LongTermDebtNoncurrent", 85.0),
        ])
        assert "TOTAL_DEBT:CONCEPT_OVERLAP" in codes

    def test_total_long_term_plus_current_ltd_refused(self):
        codes = self._refused([
            ("short_term_borrowings", "ShortTermBorrowings", 10.0),
            ("current_portion_long_term_debt", "LongTermDebtCurrent", 5.0),
            ("long_term_debt_total", "LongTermDebt", 90.0),
        ])
        assert "LONG_TERM_DEBT_TOTAL:AMBIGUOUS_SELECTION" in codes

    def test_total_debt_incl_current_plus_components_refused(self):
        codes = self._refused([
            ("short_term_borrowings", "ShortTermBorrowings", 10.0),
            ("current_portion_long_term_debt", "LongTermDebtCurrent", 5.0),
            (
                "long_term_debt_total",
                "LongTermDebtAndCapitalLeaseObligationsIncludingCurrentMaturities",
                90.0,
            ),
        ])
        assert "LONG_TERM_DEBT_TOTAL:AMBIGUOUS_SELECTION" in codes

    def test_two_alternative_representations_ambiguous(self):
        # Present families = {CURRENT_TOTAL, SHORT_TERM, CURRENT_LTD, LT_NONCURRENT}:
        # representation A is fully present with an extra SHORT_TERM family.
        codes = self._refused([
            ("current_debt_total", "DebtCurrent", 15.0),
            ("short_term_borrowings", "ShortTermBorrowings", 10.0),
            ("current_portion_long_term_debt", "LongTermDebtCurrent", 5.0),
            ("long_term_debt", "LongTermDebtNoncurrent", 85.0),
        ])
        assert "TOTAL_DEBT:CONCEPT_OVERLAP" in codes

    def test_missing_required_component_refused(self):
        codes = self._refused([
            ("short_term_borrowings", "ShortTermBorrowings", 10.0),
            ("current_portion_long_term_debt", "LongTermDebtCurrent", 5.0),
        ])
        assert "LONG_TERM_DEBT:UNAVAILABLE" in codes

    def test_wrong_period_component_refused(self):
        facts = _bs([
            ("short_term_borrowings", "ShortTermBorrowings", 10.0),
            ("current_portion_long_term_debt", "LongTermDebtCurrent", 5.0),
        ])
        facts["balance_sheet:long_term_debt"] = _fact(
            "LongTermDebtNoncurrent", 85.0, period_end=date(2022, 12, 31)
        )
        data = _consistent_data(100.0)
        report = _report(data, facts)
        assert not report.ok
        assert "LONG_TERM_DEBT:UNAVAILABLE" in _codes(report)

    def test_dimensional_component_refused(self):
        facts = _bs([
            ("short_term_borrowings", "ShortTermBorrowings", 10.0),
            ("current_portion_long_term_debt", "LongTermDebtCurrent", 5.0),
        ])
        facts["balance_sheet:long_term_debt"] = _fact(
            "LongTermDebtNoncurrent", 85.0, frame="CY2023"
        )
        data = _consistent_data(100.0)
        report = _report(data, facts)
        assert not report.ok
        assert "LONG_TERM_DEBT:DIMENSIONAL_CONTEXT_INVALID" in _codes(report)


class TestValidRepresentations:
    def test_representation_a_total_current_plus_noncurrent(self):
        # DebtCurrent=15 (total current) + LongTermDebtNoncurrent=85 → 100.
        entries = [
            ("current_debt_total", "DebtCurrent", 15.0),
            ("long_term_debt", "LongTermDebtNoncurrent", 85.0),
        ]
        data, facts, result = _end_to_end(100.0, entries)
        assert _report(data, facts).ok
        assert result.status is SolverStatus.SOLVED

    def test_representation_b_disjoint_components(self):
        # ShortTermBorrowings=10 + current LTD=5 + noncurrent LTD=85 → 100.
        entries = [
            ("short_term_borrowings", "ShortTermBorrowings", 10.0),
            ("current_portion_long_term_debt", "LongTermDebtCurrent", 5.0),
            ("long_term_debt", "LongTermDebtNoncurrent", 85.0),
        ]
        data, facts, result = _end_to_end(100.0, entries)
        assert _report(data, facts).ok
        assert result.status is SolverStatus.SOLVED


# ===========================================================================
# Lease + cash preservation
# ===========================================================================

class TestLeaseAndCash:
    def test_finance_lease_included_in_debt_passes(self):
        entries = [
            ("short_term_borrowings", "ShortTermBorrowings", 10.0),
            ("current_portion_long_term_debt", "LongTermDebtCurrent", 5.0),
            ("long_term_debt", "LongTermDebtNoncurrent", 85.0),
            ("finance_lease_liability", "FinanceLeaseLiability", 10.0),
        ]
        data, facts, result = _end_to_end(110.0, entries, leases_in_debt=True)
        assert _report(data, facts).ok
        assert result.status is SolverStatus.SOLVED

    def test_finance_lease_separately_deducted_refused(self):
        entries = [
            ("short_term_borrowings", "ShortTermBorrowings", 10.0),
            ("current_portion_long_term_debt", "LongTermDebtCurrent", 5.0),
            ("long_term_debt", "LongTermDebtNoncurrent", 85.0),
            ("finance_lease_liability", "FinanceLeaseLiability", 10.0),
        ]
        data = _consistent_data(100.0)
        # leases_in_debt is not True → including the lease in total debt would
        # double-count against the separate lease deduction.
        report = _report(data, _bs(entries))
        assert not report.ok
        assert "FINANCE_LEASE_LIABILITY:CONCEPT_SUBSTITUTION" in _codes(report)

    def test_restricted_cash_refused(self):
        facts = _bs([
            ("short_term_borrowings", "ShortTermBorrowings", 10.0),
            ("current_portion_long_term_debt", "LongTermDebtCurrent", 5.0),
            ("long_term_debt", "LongTermDebtNoncurrent", 85.0),
        ], cash=None)
        facts["balance_sheet:cash_and_equivalents"] = _fact(
            "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents", CASH
        )
        data = _consistent_data(100.0)
        report = _report(data, facts)
        assert not report.ok
        assert "CASH_AND_EQUIVALENTS:CONCEPT_SUBSTITUTION" in _codes(report)


# ===========================================================================
# Post-context mutation (digest) — must not reach SOLVED
# ===========================================================================

class TestPostContextMutation:
    _ENTRIES = [
        ("short_term_borrowings", "ShortTermBorrowings", 10.0),
        ("current_portion_long_term_debt", "LongTermDebtCurrent", 5.0),
        ("long_term_debt", "LongTermDebtNoncurrent", 85.0),
    ]

    def test_post_context_debt_mutation_refused(self):
        data = _consistent_data(100.0)
        ctx = t18._context(data=data, balance_sheet_facts=_bs(self._ENTRIES))
        data.market.total_debt = 150.0
        data.market.net_debt = 100.0
        result = t18._run(data, ctx)
        assert result.status is not SolverStatus.SOLVED

    def test_post_context_cash_mutation_refused(self):
        data = _consistent_data(100.0)
        ctx = t18._context(data=data, balance_sheet_facts=_bs(self._ENTRIES))
        data.market.cash_and_equivalents = 25.0
        data.market.net_debt = 75.0
        result = t18._run(data, ctx)
        assert result.status is not SolverStatus.SOLVED


# ===========================================================================
# Critical acceptance — no T42 overlap may reach final qualified SOLVED
# ===========================================================================

def _final_status(status_value: str) -> str:
    return evaluate_final_qualification({"rd_status": status_value}).final_status


class TestFinalQualificationAcceptance:
    def _assert_never_final_solved(self, total_debt, entries):
        data, facts, result = _end_to_end(total_debt, entries)

        # 1. The bridge was never fed the ambiguous amount: no valuation produced.
        assert result.status is SolverStatus.DEBT_CASH_SOURCE_UNVERIFIED
        assert result.value_per_share is None
        assert result.breakdown.get("implied_revenue_cagr") is None
        assert result.breakdown.get("base_fcf") is None
        reasons = " ".join(result.breakdown.get("evidence_validation_reasons") or ())
        assert "DEBT_CASH_SOURCE_UNVERIFIED" in reasons

        # 2. Final qualification path is DATA_ERROR, never SOLVED.
        assert _final_status(result.status.value) == FinalStatus.DATA_ERROR.value
        assert _final_status(result.status.value) != FinalStatus.SOLVED.value

        # 3. Revalidation of the executed result cannot restore SOLVED.
        revalidated = validate_current_result_qualification(result, data)
        assert revalidated.final_status != FinalStatus.SOLVED.value

        # 4. Serialization cannot restore SOLVED.
        clone = pickle.loads(pickle.dumps(result))
        assert clone.status is SolverStatus.DEBT_CASH_SOURCE_UNVERIFIED
        assert _final_status(clone.status.value) != FinalStatus.SOLVED.value

        # 5. Report layer maps the status to DATA_ERROR (never SOLVED).
        assert bench_report._STATUS_MAP[result.status.value] == bench_report.DATA_ERROR

        # 6. Dashboard renders a non-SOLVED label.
        label = _MODEL_STATUS_LABELS.get(result.status.value)
        assert label and "SOLVED" not in label.upper()

    def test_case_a_never_final_solved(self):
        self._assert_never_final_solved(110.0, [
            ("short_term_borrowings", "ShortTermBorrowings", 10.0),
            ("current_portion_long_term_debt", "DebtCurrent", 15.0),
            ("long_term_debt", "LongTermDebtNoncurrent", 85.0),
        ])

    def test_case_b_never_final_solved(self):
        self._assert_never_final_solved(105.0, [
            ("short_term_borrowings", "ShortTermBorrowings", 10.0),
            ("current_portion_long_term_debt", "LongTermDebtCurrent", 5.0),
            ("long_term_debt", "LongTermDebt", 90.0),
        ])


# ===========================================================================
# T45 RA-6 — signed debt reconciliation (reject negative / non-finite debt)
# ===========================================================================

_A = [
    ("current_debt_total", "DebtCurrent", 15.0),
    ("long_term_debt", "LongTermDebtNoncurrent", 85.0),
]
_B = [
    ("short_term_borrowings", "ShortTermBorrowings", 10.0),
    ("current_portion_long_term_debt", "LongTermDebtCurrent", 5.0),
    ("long_term_debt", "LongTermDebtNoncurrent", 85.0),
]


class TestRA6SignedDebt:
    """T44 RA-6: a gross debt is finite and non-negative; the provider is
    compared to the signed SEC sum, never by absolute magnitude."""

    def _refused(self, total_debt, entries):
        data, facts, result = _end_to_end(total_debt, entries)
        report = _report(data, facts)
        assert not report.ok, report.reason_codes()
        assert result.status is SolverStatus.DEBT_CASH_SOURCE_UNVERIFIED
        return _codes(report), result

    def _accepted(self, total_debt, entries):
        data, facts, result = _end_to_end(total_debt, entries)
        assert _report(data, facts).ok
        assert result.status is SolverStatus.SOLVED

    def test_a_negative_provider_debt_refused(self):
        codes, _ = self._refused(-100.0, _A)
        assert "TOTAL_DEBT:IMPLAUSIBLE_VALUE" in codes

    def test_b_negative_short_term_component_refused(self):
        codes, _ = self._refused(80.0, [
            ("short_term_borrowings", "ShortTermBorrowings", -10.0),
            ("current_portion_long_term_debt", "LongTermDebtCurrent", 10.0),
            ("long_term_debt", "LongTermDebtNoncurrent", 80.0),
        ])
        assert "SHORT_TERM_BORROWINGS:IMPLAUSIBLE_VALUE" in codes

    def test_c_negative_current_debt_component_refused(self):
        codes, _ = self._refused(100.0, [
            ("current_debt_total", "DebtCurrent", -15.0),
            ("long_term_debt", "LongTermDebtNoncurrent", 85.0),
        ])
        assert "CURRENT_DEBT_TOTAL:IMPLAUSIBLE_VALUE" in codes

    def test_d_negative_noncurrent_component_refused(self):
        codes, _ = self._refused(0.0, [
            ("current_debt_total", "DebtCurrent", 15.0),
            ("long_term_debt", "LongTermDebtNoncurrent", -85.0),
        ])
        assert "LONG_TERM_DEBT:IMPLAUSIBLE_VALUE" in codes

    def test_e_negative_total_current_debt_refused(self):
        # Representation A with a negative CURRENT_TOTAL component.
        codes, _ = self._refused(70.0, [
            ("current_debt_total", "DebtCurrent", -15.0),
            ("long_term_debt", "LongTermDebtNoncurrent", 85.0),
        ])
        assert "CURRENT_DEBT_TOTAL:IMPLAUSIBLE_VALUE" in codes

    def test_f_negative_values_cannot_cancel(self):
        # -10 + 10 + 90 = 90 matches provider 90, but the negative component
        # must be rejected before aggregation.
        codes, _ = self._refused(90.0, [
            ("short_term_borrowings", "ShortTermBorrowings", -10.0),
            ("current_portion_long_term_debt", "LongTermDebtCurrent", 10.0),
            ("long_term_debt", "LongTermDebtNoncurrent", 90.0),
        ])
        assert "SHORT_TERM_BORROWINGS:IMPLAUSIBLE_VALUE" in codes

    def test_g_zero_component_is_accepted(self):
        # An explicitly reported zero short-term balance is valid.
        self._accepted(90.0, [
            ("short_term_borrowings", "ShortTermBorrowings", 0.0),
            ("current_portion_long_term_debt", "LongTermDebtCurrent", 10.0),
            ("long_term_debt", "LongTermDebtNoncurrent", 80.0),
        ])

    def test_h_signed_comparison_both_directions(self):
        # Positive provider vs a negative SEC aggregate.
        codes, _ = self._refused(100.0, [
            ("current_debt_total", "DebtCurrent", -15.0),
            ("long_term_debt", "LongTermDebtNoncurrent", -85.0),
        ])
        assert "CURRENT_DEBT_TOTAL:IMPLAUSIBLE_VALUE" in codes
        # Negative provider vs a positive SEC aggregate.
        codes, _ = self._refused(-100.0, _A)
        assert "TOTAL_DEBT:IMPLAUSIBLE_VALUE" in codes

    def test_i_valid_positive_controls(self):
        self._accepted(100.0, _A)
        self._accepted(100.0, _B)

    def test_j_t42_overlap_still_refused(self):
        # T42 Case A and Case B remain closed after RA-6.
        for total, entries, expected in (
            (110.0, [
                ("short_term_borrowings", "ShortTermBorrowings", 10.0),
                ("current_portion_long_term_debt", "DebtCurrent", 15.0),
                ("long_term_debt", "LongTermDebtNoncurrent", 85.0),
            ], "TOTAL_DEBT:CONCEPT_OVERLAP"),
            (105.0, [
                ("short_term_borrowings", "ShortTermBorrowings", 10.0),
                ("current_portion_long_term_debt", "LongTermDebtCurrent", 5.0),
                ("long_term_debt", "LongTermDebt", 90.0),
            ], "LONG_TERM_DEBT_TOTAL:AMBIGUOUS_SELECTION"),
        ):
            codes, _ = self._refused(total, entries)
            assert expected in codes

    def test_non_finite_provider_debt_refused(self):
        import math
        for bad in (float("nan"), float("inf"), float("-inf")):
            data = _consistent_data(100.0)
            data.market.total_debt = bad
            data.market.net_debt = 0.0
            report = _report(data, _bs(_A))
            assert not report.ok, (bad, report.reason_codes())
            assert "TOTAL_DEBT:UNAVAILABLE" in _codes(report)


class TestRA6FinalQualificationAcceptance:
    """T44 RA-6 end-to-end: negative debt cannot reach a final qualified SOLVED."""

    def _assert_never_final_solved(self, total_debt, entries, expected_code):
        data, facts, result = _end_to_end(total_debt, entries)
        assert result.status is SolverStatus.DEBT_CASH_SOURCE_UNVERIFIED
        assert result.value_per_share is None
        assert result.breakdown.get("implied_revenue_cagr") is None
        reasons = " ".join(result.breakdown.get("evidence_validation_reasons") or ())
        assert expected_code in reasons

        assert _final_status(result.status.value) == FinalStatus.DATA_ERROR.value
        assert _final_status(result.status.value) != FinalStatus.SOLVED.value

        revalidated = validate_current_result_qualification(result, data)
        assert revalidated.final_status != FinalStatus.SOLVED.value

        clone = pickle.loads(pickle.dumps(result))
        assert clone.status is SolverStatus.DEBT_CASH_SOURCE_UNVERIFIED
        assert _final_status(clone.status.value) != FinalStatus.SOLVED.value

        assert bench_report._STATUS_MAP[result.status.value] == bench_report.DATA_ERROR
        label = _MODEL_STATUS_LABELS.get(result.status.value)
        assert label and "SOLVED" not in label.upper()

    def test_negative_provider_debt_never_final_solved(self):
        self._assert_never_final_solved(-100.0, _A, "IMPLAUSIBLE_VALUE")

    def test_negative_component_never_final_solved(self):
        self._assert_never_final_solved(80.0, [
            ("short_term_borrowings", "ShortTermBorrowings", -10.0),
            ("current_portion_long_term_debt", "LongTermDebtCurrent", 10.0),
            ("long_term_debt", "LongTermDebtNoncurrent", 80.0),
        ], "IMPLAUSIBLE_VALUE")


class TestRA7UnknownConcepts:
    """T44 RA-7: unknown debt concepts are skipped (deterministic), never added
    as an independent component. A component the provider includes but the SEC
    sum omits still fails the signed reconciliation."""

    def test_unknown_concept_does_not_alter_selected_sum(self):
        # Valid A (sum 100) + an unknown concept that A already covers via the
        # total current debt: skipped, provider still reconciles.
        data, facts, result = _end_to_end(100.0, _A + [
            ("short_term_borrowings", "NotesPayableCurrent", 50.0),
        ])
        report = _report(data, facts)
        assert report.ok, report.reason_codes()
        total = [r for r in report.reconciliations if r.metric.value == "total_debt"]
        assert total and abs(total[0].sec_value - 100.0) < 1e-6
        assert result.status is SolverStatus.SOLVED

    def test_unknown_component_included_by_provider_is_refused(self):
        # Valid B (sum 100) but the provider total (150) includes a component the
        # selected representation omits → signed divergence → refusal.
        # Use realistic magnitudes: the 1% tolerance has a $1M absolute floor,
        # so a small-dollar probe would be dominated by the floor.
        scale = 1_000_000_000.0
        data, facts, result = _end_to_end(150.0 * scale, [
            ("short_term_borrowings", "ShortTermBorrowings", 10.0 * scale),
            ("current_portion_long_term_debt", "LongTermDebtCurrent", 5.0 * scale),
            ("long_term_debt", "LongTermDebtNoncurrent", 85.0 * scale),
            ("current_debt_total", "NotesPayableCurrent", 50.0 * scale),
        ])
        report = _report(data, facts)
        assert not report.ok
        assert "TOTAL_DEBT:MATERIAL_DIVERGENCE" in _codes(report)
        assert result.status is SolverStatus.DEBT_CASH_SOURCE_UNVERIFIED

    def test_unknown_concept_handling_is_deterministic(self):
        entries = _A + [("short_term_borrowings", "NotesPayableCurrent", 50.0)]
        first = _report(*_end_to_end(100.0, entries)[:2]).reason_codes()
        second = _report(*_end_to_end(100.0, entries)[:2]).reason_codes()
        assert first == second == ()
