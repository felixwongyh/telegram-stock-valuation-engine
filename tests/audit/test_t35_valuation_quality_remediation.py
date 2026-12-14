"""T35 — annual/market data binding, authority lifecycle and snapshot fail-closed tests."""

from __future__ import annotations

import copy
import pickle
from dataclasses import replace

import pytest

from analysis.final_qualification import (
    _attach_result_final_qualification,
    _begin_result_execution,
    _new_execution_record,
    validate_current_result_qualification,
)
from models.reverse_dcf import ReverseDCFModel
from tests.audit import test_t18_a04_valuation_qualification as t18


def _data():
    data = t18._model_data()
    data.market.price_timestamp = t18.CUTOFF
    data.market.as_of = t18.CUTOFF
    return data


def _live():
    data = _data()
    context = t18._context(data=data)
    result = ReverseDCFModel().run(
        data, t18._profile(), valuation_cutoff=t18.CUTOFF,
        qualification_context=context,
    )
    return data, context, result


def _run(data, context):
    return ReverseDCFModel().run(
        data, t18._profile(), valuation_cutoff=t18.CUTOFF,
        qualification_context=context,
    )


def test_positive_control_still_solves():
    _, _, result = _live()
    assert result.breakdown["final_status"] == "SOLVED"
    assert result.is_formal_evidence() is True


@pytest.mark.parametrize(
    "field",
    [
        "revenue",
        "gross_profit",
        "operating_income",
        "net_income",
        "operating_cash_flow",
        "capex",
        "free_cash_flow",
        "depreciation_amortization",
        "change_in_nwc",
        "income_tax",
        "interest_expense",
        "shares_outstanding",
    ],
)
def test_annual_observation_mutation_never_solves(field):
    data = _data()
    context = t18._context(data=data)
    statement = data.annual_income[0]
    old = getattr(statement, field, None)
    setattr(statement, field, (float(old) * 1.5) if isinstance(old, (int, float)) else 1.0)
    result = _run(data, context)
    assert result.breakdown.get("final_status") != "SOLVED"
    assert result.status.value != "Solved"


def test_annual_period_and_currency_mutation_never_solves():
    for field, value in (("period_end", "2020-09-30"), ("currency", "EUR")):
        data = _data()
        context = t18._context(data=data)
        setattr(data.annual_income[0], field, value)
        result = _run(data, context)
        assert result.breakdown.get("final_status") != "SOLVED"


def test_annual_history_duplicate_period_never_solves():
    data = _data()
    context = t18._context(data=data)
    data.annual_income[1].period_end = data.annual_income[0].period_end
    result = _run(data, context)
    assert result.breakdown.get("final_status") != "SOLVED"


def test_annual_fcf_reconciliation_break_never_solves():
    data = _data()
    data.annual_income[0].free_cash_flow = (
        float(data.annual_income[0].operating_cash_flow)
        + float(data.annual_income[0].capex)
        + 50_000_000_000.0
    )
    # The digest is rebuilt after the mutation, so this must be caught by the
    # explicit annual-quality validation rather than by a stale digest.
    context = t18._context(data=data)
    result = _run(data, context)
    assert result.breakdown.get("final_status") != "SOLVED"


def test_annual_missing_required_field_never_solves():
    data = _data()
    data.annual_income[0].change_in_nwc = None
    context = t18._context(data=data)
    result = _run(data, context)
    assert result.breakdown.get("final_status") != "SOLVED"


def test_market_cap_inconsistency_is_caught_by_validation():
    data = _data()
    data.market.market_cap = float(data.market.market_cap) * 2.0
    context = t18._context(data=data)
    result = _run(data, context)
    assert result.breakdown.get("final_status") != "SOLVED"


@pytest.mark.parametrize(
    "field, factor",
    [
        ("current_price", 1.10),
        ("beta", 1.10),
        ("risk_free_rate", 1.10),
        ("total_debt", 1.10),
        ("net_debt", 1.10),
        ("market_cap", 1.10),
        ("shares_outstanding", 1.10),
        ("currency", None),
        ("price_timestamp", None),
    ],
)
def test_market_input_mutation_never_solves(field, factor):
    data = _data()
    context = t18._context(data=data)
    old = getattr(data.market, field, None)
    if field == "currency":
        setattr(data.market, field, "EUR")
    elif field == "price_timestamp":
        setattr(data.market, field, t18.CUTOFF.replace(year=2023))
    else:
        setattr(data.market, field, float(old) * factor)
    result = _run(data, context)
    assert result.breakdown.get("final_status") != "SOLVED"


def test_deep_copied_result_cannot_be_authorized():
    _, _, result = _live()
    fake = copy.deepcopy(result)
    fake.value_per_share = 999_999.0
    fake.breakdown["final_status"] = "UNQUALIFIED"
    with pytest.raises(PermissionError):
        _begin_result_execution(fake)
    fake._execution_provenance = object()
    with pytest.raises(PermissionError):
        _begin_result_execution(fake)
    with pytest.raises(PermissionError):
        _new_execution_record(fake)
    diagnostic = _attach_result_final_qualification(
        fake, _data(), valuation_cutoff=t18.CUTOFF,
        qualification_context=t18._context(data=_data()),
    )
    assert diagnostic.final_status != "SOLVED"
    assert getattr(fake, "_qualification_authority", None) is None


def test_serialized_result_has_no_qualification_authority():
    _, _, result = _live()
    revived = pickle.loads(pickle.dumps(result))
    assert revived._final_qualification is None
    assert revived._qualification_authority is None
    assert revived._execution_provenance is None
    assert revived.breakdown.get("final_status") != "SOLVED"
    check = validate_current_result_qualification(revived, _data())
    assert check.final_status != "SOLVED"


def test_changed_price_invalidates_current_solved():
    data, _, result = _live()
    data.market.current_price = float(data.market.current_price) * 1.25
    check = validate_current_result_qualification(result, data)
    assert check.final_status != "SOLVED"


def test_forged_snapshot_is_controlled_refusal_not_exception():
    from tests.audit.test_t18_a03_m5_snapshot_composer import _compose

    data = _data()
    result = ReverseDCFModel().run(
        data, t18._profile(), valuation_cutoff=t18.CUTOFF,
        qualified_snapshot=_compose(),
    )
    assert result.status.value != "Solved"
    assert result.breakdown.get("final_status") != "SOLVED"


def test_context_provenance_mutation_never_solves():
    data = _data()
    context = t18._context(data=data)
    observation = context.facts["revenue"]
    changed = replace(
        observation,
        provenance=replace(
            observation.provenance, accession_number="9999999999-99-999999"
        ),
    )
    object.__setattr__(context, "facts", {**context.facts, "revenue": changed})
    result = _run(data, context)
    assert result.breakdown.get("final_status") != "SOLVED"


@pytest.mark.parametrize(
    "field",
    ["exchange", "security_identifier", "listing", "instrument_type"],
)
def test_security_identity_mutation_never_solves(field):
    """T35 §9: a mutated exchange/security identity must invalidate the binding.

    The market identity fields are part of the complete valuation-data digest,
    so changing any of them after the context is built must refuse the solve.
    """
    data = _data()
    context = t18._context(data=data)
    old = getattr(data.market, field, None)
    setattr(data.market, field, "MUTATED" if old is None else f"{old}_X")
    result = _run(data, context)
    assert result.breakdown.get("final_status") != "SOLVED"


def test_shallow_copy_cannot_be_authorized():
    """T35 §9: a shallow copy shares containers but inherits no authority."""
    _, _, result = _live()
    clone = copy.copy(result)
    clone.value_per_share = 999_999.0
    with pytest.raises(PermissionError):
        _begin_result_execution(clone)
    with pytest.raises(PermissionError):
        _new_execution_record(clone)
    assert clone.breakdown.get("final_status") != "SOLVED"


def test_mutated_valuation_result_payload_is_demoted():
    """T35 §9: a mutated live result cannot keep its SOLVED claim.

    ``ValuationResult`` forbids rewriting verdict-bearing fields after
    finalization; even a forced in-process mutation (bypassing the guard) must
    fail revalidation against the current inputs.
    """
    data, _, result = _live()
    with pytest.raises(AttributeError):
        result.value_per_share = 999_999.0
    object.__setattr__(result, "value_per_share", 999_999.0)
    check = validate_current_result_qualification(result, data)
    assert check.final_status != "SOLVED"
