"""T27 — trusted qualification boundary adversarial tests.

These tests exercise the production public path: ``ReverseDCFModel.run`` with a
real evidence context, then ``evaluate_final_qualification`` with the
process-local execution record. They assert user-visible final status, not only
helper return values.
"""

from __future__ import annotations

import copy
from dataclasses import replace
from types import SimpleNamespace

import pytest

from analysis.evidence_context_builder import (
    build_qualification_context,
    validate_snapshot_values,
)
from analysis.final_qualification import (
    FINAL_QUALIFICATION_SCHEMA,
    TrustedQualification,
    _execute_and_issue,
    attach_result_final_qualification,
    evaluate_final_qualification,
    verify_final_qualification_dict,
)
from analysis.valuation_input_identity import build_valuation_input_identity
from models.reverse_dcf import ReverseDCFModel
from tests.audit import test_t18_a04_valuation_qualification as t18


def _live():
    cutoff = t18.CUTOFF
    data = t18._model_data()
    data.market.price_timestamp = cutoff
    data.market.as_of = cutoff
    context = t18._context(data=data)
    result = ReverseDCFModel().run(
        data,
        t18._profile(),
        valuation_cutoff=cutoff,
        qualification_context=context,
    )
    return data, result, context, cutoff


def _identity(data, result, context, cutoff, *, contract=FINAL_QUALIFICATION_SCHEMA):
    return build_valuation_input_identity(
        data,
        result,
        valuation_cutoff=cutoff,
        qualification_context=context,
        contract_version=contract,
    )


def _facts(result):
    authority = getattr(result, "_qualification_authority", None)
    exact = getattr(authority, "_facts_object", None)
    if exact is not None:
        return exact
    return dict(result.breakdown["qualification_input_identity"])


def _mutate(data, result, field):
    if field == "ocf":
        data.ttm.operating_cash_flow = float(data.ttm.operating_cash_flow or 0) + 1.0
    elif field == "capex":
        data.ttm.capex = float(data.ttm.capex or 0) + 1.0
    elif field == "capex_sign":
        # Capex is stored as a negative cash outflow, so the old
        # ``-abs(capex)`` was a no-op and the test never mutated anything.
        # Flipping the sign to positive is the mutation this case means.
        data.ttm.capex = abs(float(data.ttm.capex or 1.0))
    elif field == "fcf":
        data.ttm.free_cash_flow = float(data.ttm.free_cash_flow or 0) + 1.0
    elif field == "operating_income":
        data.ttm.operating_income = float(data.ttm.operating_income or 0) + 1.0
    elif field == "debt":
        data.market.total_debt = float(data.market.total_debt or 0) + 1.0
    elif field == "cash":
        data.market.cash_and_equivalents = float(data.market.cash_and_equivalents or 0) + 1.0
    elif field == "revenue":
        data.ttm.revenue = float(data.ttm.revenue or 0) + 1.0
    elif field == "shares":
        data.ttm.shares_outstanding = float(data.ttm.shares_outstanding or 0) + 1.0
    elif field == "price":
        data.market.current_price = float(data.market.current_price or 0) + 1.0
    elif field == "price_timestamp":
        data.market.price_timestamp = data.market.price_timestamp.replace(year=2020)
    elif field == "period":
        data.ttm.period_end = "2020-01-01"
    elif field == "currency":
        data.market.currency = "EUR"
    elif field == "share_basis":
        object.__setattr__(result, "share_count", None)
    elif field == "solver_input":
        result.breakdown["solver_meta"] = dict(
            result.breakdown.get("solver_meta") or {},
            relative_residual=1e-3,
        )
    elif field == "model_version":
        object.__setattr__(result, "model_name", "OtherModel")
    else:
        raise AssertionError(field)


@pytest.mark.parametrize(
    "field",
    [
        "ocf",
        "capex",
        "capex_sign",
        "fcf",
        "operating_income",
        "debt",
        "cash",
        "revenue",
        "shares",
        "price",
        "price_timestamp",
        "period",
        "currency",
        "share_basis",
        "solver_input",
        "model_version",
    ],
)
def test_each_material_input_mutation_invalidates_the_old_proof(field):
    data, result, context, cutoff = _live()
    trusted = result._qualification_authority
    facts = _facts(result)
    old_identity = facts["valuation_input_identity"]
    assert evaluate_final_qualification(
        facts, trusted=trusted, current_identity=old_identity, current_result=result
    ).final_status == "SOLVED"

    _mutate(data, result, field)
    new_identity = _identity(data, result, context, cutoff)
    assert new_identity != old_identity
    assert evaluate_final_qualification(
        facts, trusted=trusted, current_identity=new_identity, current_result=result
    ).final_status != "SOLVED"


def test_contract_version_mutation_invalidates_the_old_proof():
    data, result, context, cutoff = _live()
    trusted = result._qualification_authority
    facts = _facts(result)
    new_identity = _identity(
        data, result, context, cutoff, contract="t27-different-contract"
    )
    assert new_identity != facts["valuation_input_identity"]
    assert evaluate_final_qualification(
        facts, trusted=trusted, current_identity=new_identity, current_result=result
    ).final_status != "SOLVED"


def test_filing_accession_mutation_invalidates_the_old_proof():
    data, result, context, cutoff = _live()
    trusted = result._qualification_authority
    facts = _facts(result)
    obs = context.facts["revenue"]
    changed_obs = replace(
        obs,
        provenance=replace(obs.provenance, accession_number="0000320193-24-999999"),
    )
    changed_context = replace(
        context,
        facts={**context.facts, "revenue": changed_obs},
    )
    new_identity = _identity(data, result, changed_context, cutoff)
    assert new_identity != facts["valuation_input_identity"]
    assert evaluate_final_qualification(
        facts, trusted=trusted, current_identity=new_identity, current_result=result
    ).final_status != "SOLVED"


def test_cik_mutation_invalidates_the_old_proof():
    data, result, context, cutoff = _live()
    trusted = result._qualification_authority
    facts = _facts(result)
    obs = context.facts["revenue"]
    changed_obs = replace(
        obs,
        provenance=replace(obs.provenance, cik="0000000001"),
    )
    changed_context = replace(
        context,
        facts={**context.facts, "revenue": changed_obs},
    )
    new_identity = _identity(data, result, changed_context, cutoff)
    assert new_identity != facts["valuation_input_identity"]
    assert evaluate_final_qualification(
        facts, trusted=trusted, current_identity=new_identity, current_result=result
    ).final_status != "SOLVED"


def test_valuation_cutoff_mutation_invalidates_the_old_proof():
    data, result, context, cutoff = _live()
    trusted = result._qualification_authority
    facts = _facts(result)
    new_identity = _identity(
        data, result, context, cutoff.replace(year=cutoff.year + 10)
    )
    assert new_identity != facts["valuation_input_identity"]
    assert evaluate_final_qualification(
        facts, trusted=trusted, current_identity=new_identity, current_result=result
    ).final_status != "SOLVED"


def test_issue_and_gate_constructor_are_not_public_authority():
    assert not hasattr(TrustedQualification, "_issue")
    assert not hasattr(TrustedQualification, "_create")
    with pytest.raises(TypeError):
        TrustedQualification({}, {}, {})


def test_direct_issuance_without_registered_result_is_refused():
    data, result, context, cutoff = _live()
    facts = _facts(result)
    identity = _identity(data, result, context, cutoff)
    with pytest.raises(PermissionError):
        _execute_and_issue(facts, identity, SimpleNamespace())


def test_fake_result_with_copied_identity_is_not_authorized():
    data, result, context, cutoff = _live()
    fake = SimpleNamespace(
        model_name="ReverseDCF",
        status=result.status,
        breakdown=dict(result.breakdown),
        _identity=result._identity,
    )
    q = attach_result_final_qualification(
        fake,
        data,
        valuation_cutoff=cutoff,
        qualification_context=context,
    )
    assert q is not None
    assert q.final_status != "SOLVED"


def test_shallow_copy_with_copied_identity_is_not_authorized():
    data, result, context, cutoff = _live()
    try:
        cloned = copy.copy(result)
    except TypeError:
        return
    q = attach_result_final_qualification(
        cloned,
        data,
        valuation_cutoff=cutoff,
        qualification_context=context,
    )
    assert q is not None
    assert q.final_status != "SOLVED"


def test_deep_copy_with_copied_identity_is_not_authorized():
    data, result, context, cutoff = _live()
    try:
        cloned = copy.deepcopy(result)
    except Exception:
        return
    q = attach_result_final_qualification(
        cloned,
        data,
        valuation_cutoff=cutoff,
        qualification_context=context,
    )
    assert q is not None
    assert q.final_status != "SOLVED"


def test_stale_context_is_rejected_by_builder_and_run():
    data, _, context, cutoff = _live()
    later = cutoff.replace(year=cutoff.year + 10)
    built = build_qualification_context(
        data,
        cutoff=later,
        target_cik=data.cik,
        qualification_context=context,
    )
    assert built.ok is False
    assert "CONTEXT_CUTOFF_MISMATCH" in built.reasons

    data.market.price_timestamp = later
    data.market.as_of = later
    result = ReverseDCFModel().run(
        data,
        t18._profile(),
        valuation_cutoff=later,
        qualification_context=context,
    )
    assert result.breakdown["final_status"] != "SOLVED"


def test_cross_ticker_context_is_rejected():
    data, _, context, cutoff = _live()
    data.cik = "0000000001"
    built = build_qualification_context(
        data,
        cutoff=cutoff,
        target_cik=data.cik,
        qualification_context=context,
    )
    assert built.ok is False
    assert "CONTEXT_CIK_MISMATCH" in built.reasons


def test_snapshot_must_bind_to_external_target():
    from tests.audit.test_t18_a03_m5_snapshot_composer import _compose

    data, _, _, cutoff = _live()
    snap = _compose().qualified
    assert snap is not None
    assert validate_snapshot_values(
        snap, data, target_cik="0000000001", cutoff=cutoff
    )[0] == "SNAPSHOT_ENTITY_MISMATCH"
    assert validate_snapshot_values(
        snap, data, target_cik="0000320193", cutoff=cutoff.replace(year=cutoff.year + 10)
    )[0] == "SNAPSHOT_CUTOFF_MISMATCH"
    assert validate_snapshot_values(snap, data)[0] == "SNAPSHOT_TARGET_CIK_MISSING"


def test_missing_evidence_is_unqualified_not_solved():
    data = t18._model_data()
    result = ReverseDCFModel().run(data, t18._profile())
    assert result.breakdown["final_status"] != "SOLVED"
    assert result.breakdown["evidence_qualification"]["status"] == "UNAVAILABLE_NO_EVIDENCE"


def test_malformed_context_is_unqualified_not_solved():
    data = t18._model_data()
    result = ReverseDCFModel().run(
        data, t18._profile(), qualification_context={"not": "a context"}
    )
    assert result.breakdown["final_status"] != "SOLVED"


def test_serialized_proof_does_not_authorize_solved():
    _, result, _, _ = _live()
    payload = dict(result.breakdown["final_qualification"])
    assert verify_final_qualification_dict(payload) is True
    facts = _facts(result)
    q = evaluate_final_qualification(facts)
    assert q.final_status != "SOLVED"
    assert "UNTRUSTED_SERIALIZED_QUALIFICATION" in q.blocking_reasons


def test_cached_historical_solved_does_not_authorize():
    facts = {
        "ticker": "T",
        "rd_status": "Solved",
        "final_qualification": {
            "schema_version": FINAL_QUALIFICATION_SCHEMA,
            "final_status": "SOLVED",
            "trusted": True,
            "proof": "0" * 64,
            "gates": {},
        },
        "qualification_contract_version": FINAL_QUALIFICATION_SCHEMA,
    }
    assert evaluate_final_qualification(facts).final_status != "SOLVED"


def test_benchmark_report_agrees_with_serialized_qualification():
    from benchmark.report import build_report

    _, result, _, _ = _live()
    report = build_report({"T": _facts(result)})
    row = report["entries"][0]
    assert row["final_status"] != "SOLVED"
    assert row["qualified_outputs"] is False
    assert row["final_status"] == row["qualification"]["final_status"]


def test_gate_exception_fails_closed(monkeypatch):
    import analysis.final_qualification as fq

    data = t18._model_data()
    data.market.price_timestamp = t18.CUTOFF
    data.market.as_of = t18.CUTOFF

    def boom(*args, **kwargs):
        raise RuntimeError("gate failure")

    monkeypatch.setattr(fq, "_economic_gate", boom)
    result = ReverseDCFModel().run(
        data,
        t18._profile(),
        valuation_cutoff=t18.CUTOFF,
        qualification_context=t18._context(),
    )
    assert result.breakdown["final_status"] != "SOLVED"
