"""T41 — Role A debt/cash source qualification and M5 provenance boundary.

Reproduces the T40 RA-1 latent false-SOLVED (a *consistent* provider debt/cash
mutation with the net-debt identity preserved) and pins the T41 amendments:

* RA-1 — the EV→equity bridge inputs (``market.total_debt`` and
  ``market.cash_and_equivalents``) must be independently reconciled to SEC
  balance-sheet facts. Missing/unreconciled inputs are refused
  (``DEBT_CASH_SOURCE_UNVERIFIED``); they never reach a SOLVED result.
* RA-3 — ``EVIDENCE_MISMATCH`` label neutralised; the sub-reason is surfaced.

Governing principle: 宁可少一只 SOLVED，也不能多一只错误的 SOLVED。
The test-only signer is used only to exercise the model path; it is NOT a claim
of production provenance (RA-2 / RA-4).
"""

from __future__ import annotations

from datetime import date

from analysis.evidence_context_builder import reconcile_balance_sheet_for_context
from config import SolverStatus
from data.filing_facts import (
    FilingAvailabilityPolicy,
    FilingFactObservation,
    SecProvenance,
)
from tests.audit import test_t18_a04_valuation_qualification as t18


# ---------------------------------------------------------------------------
# Balance-sheet fact construction (independent of the provider mutation)
# ---------------------------------------------------------------------------

def _fact(
    concept: str,
    value: float,
    *,
    cik: str = "0000320193",
    period_end: date | None = None,
    unit: str = "USD",
    form: str = "10-K",
    frame: str | None = None,
    accession: str = t18.ACC,
) -> FilingFactObservation:
    prov = SecProvenance(
        cik=cik,
        accession_number=accession,
        form=form,
        filed=t18.FILED,
        period_end=period_end or t18.PERIOD_END,
        concept=concept,
        unit=unit,
        source_evidence_id="e",
        source_sha256=t18.SHA,
        taxonomy="us-gaap",
        frame=frame,
    )
    return FilingFactObservation(
        provenance=prov,
        value=value,
        availability=t18.FLOOR,
        availability_policy=FilingAvailabilityPolicy.CONSERVATIVE_NEXT_UTC_DAY,
    )


def _components(data):
    total = float(data.market.total_debt)
    cash = float(data.market.cash_and_equivalents)
    st = round(total * 0.10, 2)
    cp = round(total * 0.05, 2)
    lt = total - st - cp
    return {"st": st, "cp": cp, "lt": lt, "cash": cash}


def _bs_facts(data, **overrides) -> dict:
    c = _components(data)
    facts = {
        "balance_sheet:short_term_borrowings": _fact("ShortTermBorrowings", c["st"]),
        "balance_sheet:current_portion_long_term_debt": _fact("LongTermDebtCurrent", c["cp"]),
        "balance_sheet:long_term_debt": _fact("LongTermDebtNoncurrent", c["lt"]),
        "balance_sheet:cash_and_equivalents": _fact(
            "CashAndCashEquivalentsAtCarryingValue", c["cash"]
        ),
    }
    facts.update(overrides)
    return facts


class _FakeCtx:
    """Minimal context: ``reconcile_balance_sheet_for_context`` reads only facts."""

    def __init__(self, facts):
        self.facts = facts


def _report(data, facts):
    return reconcile_balance_sheet_for_context(data, _FakeCtx(facts))


def _codes(report):
    return set(report.reason_codes())


# ===========================================================================
# Unit level — reconcile_balance_sheet_for_context
# ===========================================================================

class TestPositiveControl:
    def test_reconciled_balance_sheet_passes(self):
        data = t18._model_data()
        report = _report(data, _bs_facts(data))
        assert report.ok, report.reason_codes()

    def test_positive_control_end_to_end_solves(self):
        data = t18._model_data()
        ctx = t18._context(data=data)
        result = t18._run(data, ctx)
        assert result.status is SolverStatus.SOLVED
        assert result.breakdown["evidence_qualification"]["ok"] is True


class TestCash:
    def test_missing_cash_fact_refused(self):
        data = t18._model_data()
        facts = _bs_facts(data)
        facts.pop("balance_sheet:cash_and_equivalents")
        report = _report(data, facts)
        assert not report.ok
        assert "CASH_AND_EQUIVALENTS:UNAVAILABLE" in _codes(report)

    def test_wrong_cik_refused(self):
        data = t18._model_data()
        c = _components(data)
        facts = _bs_facts(
            data,
            **{
                "balance_sheet:cash_and_equivalents": _fact(
                    "CashAndCashEquivalentsAtCarryingValue", c["cash"], cik="0000099999"
                )
            },
        )
        report = _report(data, facts)
        assert not report.ok
        # T183: issuer validation now runs at the single-accession snapshot
        # boundary, so the whole snapshot is refused (stricter than a per-metric
        # cash refusal); a wrong CIK is still refused.
        assert any("ISSUER_MISMATCH" in c for c in _codes(report))

    def test_wrong_period_refused(self):
        data = t18._model_data()
        c = _components(data)
        facts = _bs_facts(
            data,
            **{
                "balance_sheet:cash_and_equivalents": _fact(
                    "CashAndCashEquivalentsAtCarryingValue",
                    c["cash"],
                    period_end=date(2022, 12, 31),
                )
            },
        )
        report = _report(data, facts)
        assert not report.ok
        assert "CASH_AND_EQUIVALENTS:UNAVAILABLE" in _codes(report)

    def test_wrong_currency_refused(self):
        data = t18._model_data()
        c = _components(data)
        facts = _bs_facts(
            data,
            **{
                "balance_sheet:cash_and_equivalents": _fact(
                    "CashAndCashEquivalentsAtCarryingValue", c["cash"], unit="EUR"
                )
            },
        )
        report = _report(data, facts)
        assert not report.ok
        assert "CASH_AND_EQUIVALENTS:CURRENCY_MISMATCH" in _codes(report)

    def test_restricted_cash_concept_refused(self):
        data = t18._model_data()
        c = _components(data)
        facts = _bs_facts(
            data,
            **{
                "balance_sheet:cash_and_equivalents": _fact(
                    "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents",
                    c["cash"],
                )
            },
        )
        report = _report(data, facts)
        assert not report.ok
        assert "CASH_AND_EQUIVALENTS:CONCEPT_SUBSTITUTION" in _codes(report)

    def test_dimensional_cash_fact_refused(self):
        data = t18._model_data()
        c = _components(data)
        facts = _bs_facts(
            data,
            **{
                "balance_sheet:cash_and_equivalents": _fact(
                    "CashAndCashEquivalentsAtCarryingValue", c["cash"], frame="CY2023"
                )
            },
        )
        report = _report(data, facts)
        assert not report.ok
        assert "CASH_AND_EQUIVALENTS:DIMENSIONAL_CONTEXT_INVALID" in _codes(report)


class TestDebt:
    def test_missing_debt_component_refused(self):
        data = t18._model_data()
        facts = _bs_facts(data)
        facts.pop("balance_sheet:long_term_debt")
        report = _report(data, facts)
        assert not report.ok
        assert "LONG_TERM_DEBT:UNAVAILABLE" in _codes(report)

    def test_wrong_debt_concept_refused(self):
        data = t18._model_data()
        c = _components(data)
        # LongTermDebtCurrent denotes CURRENT_PORTION, not LONG_TERM_DEBT.
        facts = _bs_facts(
            data,
            **{"balance_sheet:long_term_debt": _fact("LongTermDebtCurrent", c["lt"])},
        )
        report = _report(data, facts)
        assert not report.ok
        assert any(c.startswith("LONG_TERM_DEBT:") for c in _codes(report))

    def test_inconsistent_debt_components_refused(self):
        data = t18._model_data()
        c = _components(data)
        facts = _bs_facts(
            data,
            **{"balance_sheet:long_term_debt": _fact("LongTermDebtNoncurrent", c["lt"] * 1.5)},
        )
        report = _report(data, facts)
        assert not report.ok
        assert "TOTAL_DEBT:MATERIAL_DIVERGENCE" in _codes(report)

    def test_wrong_unit_refused(self):
        data = t18._model_data()
        c = _components(data)
        facts = _bs_facts(
            data,
            **{"balance_sheet:long_term_debt": _fact("LongTermDebtNoncurrent", c["lt"], unit="shares")},
        )
        report = _report(data, facts)
        assert not report.ok
        assert _codes(report) & {
            "LONG_TERM_DEBT:UNIT_MISMATCH",
            "LONG_TERM_DEBT:CURRENCY_MISMATCH",
        }

    def test_finance_lease_present_without_leases_in_debt_refused(self):
        data = t18._model_data()
        assert getattr(data.market, "leases_in_debt", None) is not True
        facts = _bs_facts(
            data, **{"balance_sheet:finance_lease_liability": _fact("FinanceLeaseLiability", 1e9)}
        )
        report = _report(data, facts)
        assert not report.ok
        assert "FINANCE_LEASE_LIABILITY:CONCEPT_SUBSTITUTION" in _codes(report)

    def test_leases_in_debt_true_requires_lease_fact(self):
        data = t18._model_data()
        data.market.leases_in_debt = True
        report = _report(data, _bs_facts(data))
        assert not report.ok
        assert "FINANCE_LEASE_LIABILITY:UNAVAILABLE" in _codes(report)

    def test_missing_provider_total_debt_refused(self):
        data = t18._model_data()
        facts = _bs_facts(data)
        data.market.total_debt = None
        report = _report(data, facts)
        assert not report.ok

    def test_missing_provider_cash_refused(self):
        data = t18._model_data()
        facts = _bs_facts(data)
        data.market.cash_and_equivalents = None
        report = _report(data, facts)
        assert not report.ok
        assert "CASH_AND_EQUIVALENTS:UNAVAILABLE" in _codes(report)


class TestShortTermInvestments:
    def test_short_term_investment_inclusion_refused(self):
        data = t18._model_data()
        facts = _bs_facts(
            data, **{"balance_sheet:short_term_investments": _fact("ShortTermInvestments", 5e9)}
        )
        report = _report(data, facts)
        assert not report.ok
        assert "SHORT_TERM_INVESTMENTS:CONCEPT_SUBSTITUTION" in _codes(report)


# ===========================================================================
# End to end — the T40 latent false-SOLVED (consistent, forgery-free)
# ===========================================================================

class TestConsistentProviderMutation:
    """The context is bound to the *mutated* data (digest matches); only the
    independent SEC balance-sheet facts can catch the divergence."""

    def test_debt_x1_5_refused(self):
        data = t18._model_data()
        original_bs = _bs_facts(data)
        data.market.total_debt *= 1.5
        data.market.net_debt = data.market.total_debt - data.market.cash_and_equivalents
        ctx = t18._context(data=data, balance_sheet_facts=original_bs)
        result = t18._run(data, ctx)
        assert result.status is SolverStatus.DEBT_CASH_SOURCE_UNVERIFIED, (
            result.status,
            result.breakdown.get("evidence_validation_reasons"),
        )
        assert result.breakdown.get("final_status") != "SOLVED"

    def test_cash_x0_5_refused(self):
        data = t18._model_data()
        original_bs = _bs_facts(data)
        data.market.cash_and_equivalents *= 0.5
        data.market.net_debt = data.market.total_debt - data.market.cash_and_equivalents
        ctx = t18._context(data=data, balance_sheet_facts=original_bs)
        result = t18._run(data, ctx)
        assert result.status is SolverStatus.DEBT_CASH_SOURCE_UNVERIFIED

    def test_debt_and_cash_changed_preserving_identity_refused(self):
        data = t18._model_data()
        original_bs = _bs_facts(data)
        data.market.total_debt *= 1.5
        data.market.cash_and_equivalents *= 0.5
        data.market.net_debt = data.market.total_debt - data.market.cash_and_equivalents
        ctx = t18._context(data=data, balance_sheet_facts=original_bs)
        result = t18._run(data, ctx)
        assert result.status is SolverStatus.DEBT_CASH_SOURCE_UNVERIFIED

    def test_missing_balance_sheet_facts_refused(self):
        data = t18._model_data()
        ctx = t18._context(data=data, balance_sheet_facts={})
        result = t18._run(data, ctx)
        assert result.status is SolverStatus.DEBT_CASH_SOURCE_UNVERIFIED
        reasons = result.breakdown.get("evidence_validation_reasons") or []
        assert any(r.startswith("DEBT_CASH_SOURCE_UNVERIFIED") for r in reasons)

    def test_high_leverage_company_debt_mutation_refused(self):
        data = t18._model_data()
        # A heavily levered name (debt >> cash) where the implied CAGR is more
        # sensitive to a debt error.
        data.market.total_debt = 500e9
        data.market.cash_and_equivalents = 50e9
        data.market.net_debt = 450e9
        original_bs = _bs_facts(data)
        data.market.total_debt = 750e9
        data.market.net_debt = 750e9 - 50e9
        ctx = t18._context(data=data, balance_sheet_facts=original_bs)
        result = t18._run(data, ctx)
        assert result.status is SolverStatus.DEBT_CASH_SOURCE_UNVERIFIED


class TestPostContextMutation:
    def test_debt_mutation_after_context_is_evidence_mismatch(self):
        data = t18._model_data()
        ctx = t18._context(data=data)
        data.market.total_debt *= 1.5
        result = t18._run(data, ctx)
        assert result.status is SolverStatus.EVIDENCE_MISMATCH
        reasons = result.breakdown.get("evidence_validation_reasons") or []
        assert any(r.startswith("VALUATION_INPUT_DIGEST") for r in reasons)
        assert result.breakdown.get("final_status") != "SOLVED"


# ===========================================================================
# Status taxonomy (RA-1) + wording (RA-3)
# ===========================================================================

class TestStatusTaxonomy:
    def test_debt_cash_status_is_distinct_and_maps_to_data_error(self):
        from analysis.final_qualification import _DATA_ERROR_SOLVER_STATUSES
        from benchmark import report as bench_report

        status = SolverStatus.DEBT_CASH_SOURCE_UNVERIFIED.value
        assert status not in {
            SolverStatus.EVIDENCE_MISMATCH.value,
            SolverStatus.HISTORICAL_INPUT_UNVERIFIED.value,
            SolverStatus.NON_FINITE_PROJECTION.value,
        }
        assert status in _DATA_ERROR_SOLVER_STATUSES
        assert bench_report._STATUS_MAP[status] == bench_report.DATA_ERROR

    def test_evidence_mismatch_label_is_neutral(self):
        # RA-3: the parenthetical no longer claims "Bound Input Changed" only.
        assert "Bound Input Changed" not in SolverStatus.EVIDENCE_MISMATCH.value
        assert "Digest" in SolverStatus.EVIDENCE_MISMATCH.value

    def test_attestation_failure_kind(self):
        data = t18._model_data()
        ctx = t18._context(data=data)
        object.__setattr__(ctx, "provenance_attestation", None)
        result = t18._run(data, ctx)
        assert result.status is SolverStatus.EVIDENCE_MISMATCH
        assert result.breakdown.get("evidence_mismatch_kind") == "ATTESTATION"

    def test_source_identity_mismatch_kind(self):
        data = t18._model_data()
        ctx = t18._context(data=data)
        object.__setattr__(ctx, "ticker", "MSFT")
        result = t18._run(data, ctx)
        assert result.status is SolverStatus.EVIDENCE_MISMATCH
        assert result.breakdown.get("evidence_mismatch_kind") == "SOURCE_IDENTITY"

    def test_digest_mismatch_kind(self):
        data = t18._model_data()
        ctx = t18._context(data=data)
        # A market field in the digest that no earlier gate compares to the
        # context (a 1% price move stays inside the market-cap consistency band).
        data.market.current_price = data.market.current_price * 1.01
        result = t18._run(data, ctx)
        assert result.status is SolverStatus.EVIDENCE_MISMATCH
        assert result.breakdown.get("evidence_mismatch_kind") == "DIGEST"

    def test_bound_input_mismatch_kind(self):
        data = t18._model_data()
        data.market.net_debt = data.market.total_debt - data.market.cash_and_equivalents + 5e9
        ctx = t18._context(data=data)
        result = t18._run(data, ctx)
        assert result.status is SolverStatus.EVIDENCE_MISMATCH
        assert result.breakdown.get("evidence_mismatch_kind") == "BOUND_INPUT"


# ===========================================================================
# Production fail-closed (RA-4): no context -> UNAVAILABLE_NO_EVIDENCE
# ===========================================================================

class TestProductionFailClosed:
    def test_no_context_is_unqualified(self):
        from analysis.evidence_context_builder import build_qualification_context

        data = t18._model_data()
        result = build_qualification_context(
            data,
            cutoff=t18.CUTOFF,
            target_cik="0000320193",
            target_ticker="AAPL",
        )
        assert result.status != "QUALIFIED"
