"""T372 — the claim-to-seal owner-mutation bypass (T371).

T371 showed that ``finalize`` exempted the *owner* of a pending claim from the
identity comparison: a caller could take the record the provider returned,
rewrite the financial data, and still receive a provider MAC, because the seal
only checked identity for objects that were not the claim owner. Reproduced on
the frozen 20261123 snapshot, the mutated record sealed as ``provider`` and the
model reported ``SOLVED`` with an implied CAGR, i.e. a production false-SOLVED.

The rule now is the same for the owner and for a copy of its data: the claim
seals **the data the provider handed over**, or **its canonical preparation**
(``normalize_all`` + ``validate`` re-run from a claim-time snapshot the caller
cannot supply) - nothing else.

Two invariants are pinned here beyond the attack itself:

* the seal does not depend on the wall clock. ``generated_at`` is the time a
  derivation ran, not a value a valuation reads, so it is outside the identity;
  binding it made an unchanged record stop matching whenever the second ticked
  (the T372 acceptance path, caught by the 50-ticker distribution gate).
* a fixture that rewrites provider-supplied fields must re-issue the claim
  (``restamp``): that is the provider stamping what it vouches for, not the
  caller editing data it has already been given.

Governing principle: 宁可少一只 SOLVED，也不能多一只错误的 SOLVED.
"""

from __future__ import annotations

import copy
from types import SimpleNamespace

import pytest

from config import SolverStatus
from data import SyntheticDataProvider
from data.acquisition import (
    ACQUISITION_PROVIDER,
    acquisition_of,
    data_identity,
    finalize,
    is_production_acquisition,
)
from data._provider_authority import open_claim
from data.normalizer import FinancialNormalizer
from data.validator import DataValidator
from models.reverse_dcf import ReverseDCFModel
from tests._production_shape import production_shaped, restamp


PROFILE = SimpleNamespace(
    business_type="MatureTech",
    is_financial_institution=False,
    is_reit=False,
)


def _model_input():
    """A production-shaped record carrying a pending provider claim."""
    data = SyntheticDataProvider().get_financial_data("AAPL")
    data = production_shaped(data, register=False)
    open_claim(data, provider="test-fixture", detail="t372")
    return data


def _mutate(data, *, factor: float = 1.5):
    """The T371 attack: rewrite consumed data after the claim, before the seal."""
    data.ttm.revenue = float(data.ttm.revenue) * factor
    for stmt in data.annual_income:
        if stmt.revenue is not None:
            stmt.revenue = float(stmt.revenue) * factor
    return data


def _run(data):
    return ReverseDCFModel().calculate(data, PROFILE)


def _checks(result):
    return (result.breakdown.get("solved_eligibility") or {}).get("checks", {})


# ---------------------------------------------------------------------------
# the attack
# ---------------------------------------------------------------------------
class TestOwnerMutationIsRefused:
    def test_mutated_owner_claim_does_not_seal(self):
        data = _mutate(_model_input())
        assert data_identity(data) is not None
        assert finalize(data) is None
        assert not is_production_acquisition(acquisition_of(data))

    def test_mutated_owner_claim_gets_no_production_authority(self):
        data = _mutate(_model_input())
        finalize(data)
        record = acquisition_of(data)
        assert not is_production_acquisition(record)
        assert "could not be sealed" in str(record) or "not acquired" in str(record)

    def test_mutated_owner_claim_cannot_reach_solved(self):
        data = _mutate(_model_input())
        result = _run(data)
        assert result.status is not SolverStatus.SOLVED
        assert result.status is SolverStatus.DATA_AUTHENTICITY_UNVERIFIED
        assert result.breakdown.get("implied_revenue_cagr") is None
        assert result.breakdown.get("rejected_implied_revenue_cagr") is not None
        assert _checks(result).get("trusted_acquisition") is False

    def test_mutation_of_market_price_is_refused(self):
        data = _model_input()
        data.market.current_price = float(data.market.current_price) * 0.5
        assert finalize(data) is None
        assert _run(data).status is SolverStatus.DATA_AUTHENTICITY_UNVERIFIED

    def test_copy_of_a_mutated_owner_claim_is_refused(self):
        data = _mutate(_model_input())
        clone = copy.deepcopy(data)
        assert finalize(clone) is None
        assert not is_production_acquisition(acquisition_of(clone))

    def test_mutation_cannot_be_laundered_with_explicit_facts(self):
        data = _mutate(_model_input())
        assert finalize(data, facts={"revenue": 1.0, "shares": 1.0}) is None
        assert not is_production_acquisition(acquisition_of(data))


# ---------------------------------------------------------------------------
# the legitimate paths still seal
# ---------------------------------------------------------------------------
class TestLegitimateSealsStillWork:
    def test_unchanged_owner_claim_seals(self):
        data = _model_input()
        record = finalize(data)
        assert record is not None and not record.pending
        assert is_production_acquisition(record)
        assert is_production_acquisition(acquisition_of(data))

    def test_canonical_preparation_of_the_snapshot_seals(self):
        """The production path: the provider's record is normalised then validated."""
        raw = SyntheticDataProvider().get_financial_data("AAPL")
        raw = production_shaped(raw, register=False)
        open_claim(raw, provider="test-fixture", detail="t372-prepare")
        prepared = DataValidator.validate(FinancialNormalizer.normalize_all(raw))
        record = finalize(prepared)
        assert record is not None and not record.pending
        assert is_production_acquisition(record)

    def test_restamped_fixture_seals(self):
        """A fixture that rewrites provider fields re-issues the claim."""
        data = _mutate(_model_input(), factor=1.1)
        restamp(data)
        record = finalize(data)
        assert record is not None and not record.pending

    def test_sealed_record_still_revokes_on_later_mutation(self):
        data = _model_input()
        assert finalize(data) is not None
        data.ttm.revenue = float(data.ttm.revenue) * 2.0
        assert not is_production_acquisition(acquisition_of(data))
        assert _run(data).status is not SolverStatus.SOLVED


# ---------------------------------------------------------------------------
# the seal must not depend on the wall clock
# ---------------------------------------------------------------------------
class TestPreparationIsClockIndependent:
    def test_derivation_timestamp_is_outside_the_identity(self):
        """``generated_at`` is the clock of the derivation, not data (T372)."""
        from data.models import FinancialStatement
        from data.provenance import FieldProvenance

        data = _model_input()
        stmt = FinancialStatement(period_end="2026-09-30", period_type="annual")
        stmt.revenue = 1000.0
        stmt.field_provenance = {
            "revenue": FieldProvenance(
                origin_type="reported",
                source_provider="test-fixture",
                source_field="revenue",
                output_value=1000.0,
                generated_at="2027-01-02T00:00:00+00:00",
            )
        }
        data.annual_income[0] = stmt
        strict_first = data_identity(data)
        sealed_first = data_identity(data, bind_clock=False)
        stmt.field_provenance["revenue"].generated_at = "2027-01-02T00:00:01+00:00"
        # The record still binds the clock (a fingerprint change would move the
        # declared-snapshot decisions), but the seal comparison does not.
        assert data_identity(data) != strict_first
        assert data_identity(data, bind_clock=False) == sealed_first
        # The derived value the record describes is still bound either way.
        stmt.field_provenance["revenue"].output_value = 1001.0
        assert data_identity(data, bind_clock=False) != sealed_first

    def test_repreparing_the_snapshot_is_stable_across_the_clock(self):
        """Two preparations of one snapshot agree, whatever the second is."""
        raw = SyntheticDataProvider().get_financial_data("AAPL")
        raw = production_shaped(raw, register=False)
        open_claim(raw, provider="test-fixture", detail="t372-clock")
        first = DataValidator.validate(FinancialNormalizer.normalize_all(raw))
        second = DataValidator.validate(FinancialNormalizer.normalize_all(raw))
        assert data_identity(first) == data_identity(second)

    def test_value_change_is_still_bound(self):
        data = _model_input()
        assert finalize(data) is not None
        before = data_identity(data)
        data.annual_income[0].revenue = float(data.annual_income[0].revenue) + 1.0
        assert data_identity(data) != before
        assert not is_production_acquisition(acquisition_of(data))


# ---------------------------------------------------------------------------
# the boundary stays where T370 put it
# ---------------------------------------------------------------------------
class TestIssuanceBoundaryUnchanged:
    def test_unclaimed_data_cannot_seal(self):
        """T370: without a provider issuance there is no production authority.

        The demo provider records its own *synthetic* provenance, which may
        seal; what it must never do is become a production acquisition.
        """
        data = SyntheticDataProvider().get_financial_data("AAPL")
        data = production_shaped(data, register=False)
        record = finalize(data)
        assert record is None or not is_production_acquisition(record)
        assert not is_production_acquisition(acquisition_of(data))

    def test_provider_kind_is_what_the_seal_records(self):
        data = _model_input()
        record = finalize(data)
        assert record is not None
        assert record.kind == ACQUISITION_PROVIDER
        assert record.pending is False
        assert record.data_fingerprint and record.identity_json


@pytest.mark.parametrize("factor", [0.5, 0.9, 1.1, 3.0])
def test_scaled_revenue_never_seals(factor: float):
    data = _mutate(_model_input(), factor=factor)
    assert finalize(data) is None
    assert not is_production_acquisition(acquisition_of(data))
