"""T29 — final qualification architecture reset adversarial tests.

Every test asserts a user-visible final status (or an explicit public refusal),
not a helper's internal success. The authoritative path is
``ReverseDCFModel.run`` -> current normalized inputs -> six gates -> one
qualification decision. Serialized claims and copied objects are never authority.
"""

from __future__ import annotations

import copy
from dataclasses import replace
from datetime import date, timedelta
from types import SimpleNamespace

import pytest

import analysis.final_qualification as fq
from analysis.evidence_context_builder import (
    build_qualification_context,
    context_provenance_digest,
)
from analysis.final_qualification import (
    FINAL_QUALIFICATION_SCHEMA,
    GateResult,
    TrustedQualification,
    _execute_and_issue,
    attach_result_final_qualification,
    evaluate_final_qualification,
)
from analysis.valuation_input_identity import (
    build_valuation_input_identity,
    fingerprint as identity_fingerprint,
)
from benchmark.report import build_report
from models.reverse_dcf import ReverseDCFModel
from tests.audit import test_t18_a04_valuation_qualification as t18


def _live():
    data = t18._model_data()
    data.market.price_timestamp = t18.CUTOFF
    data.market.as_of = t18.CUTOFF
    context = t18._context(data=data)
    result = ReverseDCFModel().run(
        data,
        t18._profile(),
        valuation_cutoff=t18.CUTOFF,
        qualification_context=context,
    )
    assert result.breakdown["final_status"] == "SOLVED"
    return data, result, context


def _facts(result):
    return dict(result.breakdown["qualification_input_identity"])


def _identity(data, result, context, *, contract=FINAL_QUALIFICATION_SCHEMA):
    return build_valuation_input_identity(
        data,
        result,
        valuation_cutoff=t18.CUTOFF,
        qualification_context=context,
        contract_version=contract,
    )


def _final(result):
    return result.breakdown.get("final_status")


# ---------------------------------------------------------------- authority


def test_public_registration_api_is_gone():
    assert not hasattr(fq, "register_trusted_execution")
    assert not hasattr(fq, "unregister_trusted_execution")
    assert not hasattr(fq, "is_registered_execution")


def test_fake_result_with_copied_identity_is_unqualified():
    data, result, context = _live()
    fake = SimpleNamespace(
        model_name="ReverseDCF",
        status=result.status,
        breakdown=dict(result.breakdown),
        _identity=result._identity,
    )
    q = attach_result_final_qualification(
        fake, data, valuation_cutoff=t18.CUTOFF, qualification_context=context
    )
    assert q is not None
    assert q.final_status != "SOLVED"


def test_shallow_and_deep_copies_are_unqualified():
    data, result, context = _live()
    for clone in (copy.copy(result), copy.deepcopy(result)):
        q = attach_result_final_qualification(
            clone, data, valuation_cutoff=t18.CUTOFF, qualification_context=context
        )
        assert q is not None
        assert q.final_status != "SOLVED"


def test_duck_typed_trusted_and_forged_gates_are_unqualified():
    data, result, context = _live()
    facts = _facts(result)
    identity = facts["valuation_input_identity"]

    class FakeTrusted:
        def __init__(self):
            self.facts = facts
            self.gates = {
                name: GateResult(
                    name=name,
                    passed=True,
                    reason_code="PASS",
                    owner="model-execution",
                    executed=True,
                )
                for name in (
                    "eligibility",
                    "numerical",
                    "economic",
                    "financial",
                    "evidence",
                    "price_basis",
                )
            }
            self.facts_fingerprint = identity_fingerprint(facts)
            self.identity_fingerprint = identity_fingerprint(identity)

        def verify(self):
            return True

    q = evaluate_final_qualification(
        facts, trusted=FakeTrusted(), current_identity=identity
    )
    assert q.final_status != "SOLVED"


def test_direct_issuance_is_refused():
    data, result, context = _live()
    facts = _facts(result)
    identity = _identity(data, result, context)
    with pytest.raises(PermissionError):
        _execute_and_issue(facts, identity, SimpleNamespace())


def test_trusted_qualification_is_not_constructible():
    with pytest.raises(TypeError):
        TrustedQualification({}, {}, {})


# ---------------------------------------------------------------- identity


def test_cross_ticker_same_cik_is_rejected():
    data = t18._model_data()
    data.market.price_timestamp = t18.CUTOFF
    data.market.as_of = t18.CUTOFF
    data.ticker = "MSFT"
    data.market.ticker = "MSFT"
    built = build_qualification_context(
        data,
        cutoff=t18.CUTOFF,
        target_cik=data.cik,
        qualification_context=t18._context(),
    )
    assert built.ok is False
    assert "CONTEXT_TICKER_MISMATCH" in built.reasons


def test_cross_cik_context_is_rejected():
    built = build_qualification_context(
        t18._model_data(),
        cutoff=t18.CUTOFF,
        target_cik="0000000001",
        qualification_context=t18._context(),
    )
    assert built.ok is False
    # T39 A-4: a caller-supplied CIK conflicting with data.cik is now refused
    # earlier (TARGET_CIK_CONFLICT); a context bound to a different issuer is
    # still refused with CONTEXT_CIK_MISMATCH when no data-level conflict exists.
    assert ("TARGET_CIK_CONFLICT" in built.reasons) or (
        "CONTEXT_CIK_MISMATCH" in built.reasons
    )


def test_cik_mutation_invalidates_old_identity():
    data, result, context = _live()
    old = _facts(result)["valuation_input_identity"]
    data.cik = "0000000001"
    new = _identity(data, result, context)
    assert new != old
    q = evaluate_final_qualification(
        _facts(result), trusted=result._qualification_authority, current_identity=new
    )
    assert q.final_status != "SOLVED"


def test_changed_wacc_tg_currency_and_contract_invalidate():
    data, result, context = _live()
    old = _facts(result)["valuation_input_identity"]
    mutations = []
    for key in ("wacc", "terminal_growth"):
        if key in result.breakdown:
            result.breakdown[key] = float(result.breakdown[key] or 0.0) + 0.001
            mutations.append(key)
    data.market.currency = "EUR"
    assert _identity(data, result, context) != old
    data.market.currency = "USD"
    assert _identity(data, result, context, contract="different-contract") != old
    assert mutations  # the fixture must expose at least one model assumption


# ---------------------------------------------------------------- share basis


def test_wrong_share_concept_is_rejected():
    sh = t18._obs(
        t18.FLOOR,
        concept="WeightedAverageNumberOfDilutedSharesOutstanding",
        value=15_200_000_000.0,
    )
    ctx = t18._context(
        shares=(
            sh,
            t18._mapping("us-gaap:WeightedAverageNumberOfDilutedSharesOutstanding"),
        )
    )
    built = build_qualification_context(
        t18._model_data(),
        cutoff=t18.CUTOFF,
        target_cik="0000320193",
        qualification_context=ctx,
    )
    assert built.ok is False
    assert any("SHARE_CONCEPT" in r for r in built.reasons)


def test_wrong_basic_diluted_basis_is_rejected():
    ctx = t18._context()
    object.__setattr__(ctx, "share_basis", "weighted_average_diluted")
    built = build_qualification_context(
        t18._model_data(),
        cutoff=t18.CUTOFF,
        target_cik="0000320193",
        qualification_context=ctx,
    )
    assert built.ok is False
    assert "CONTEXT_SHARE_BASIS_MISMATCH" in built.reasons


def test_wrong_share_period_is_rejected():
    data = t18._model_data()
    sh = t18._obs(
        t18.FLOOR,
        concept="EntityCommonStockSharesOutstanding",
        value=15_200_000_000.0,
        period_end=date(2022, 12, 31),
    )
    ctx = t18._context(
        shares=(sh, t18._mapping("us-gaap:EntityCommonStockSharesOutstanding"))
    )
    built = build_qualification_context(
        data,
        cutoff=t18.CUTOFF,
        target_cik=data.cik,
        qualification_context=ctx,
    )
    assert built.ok is False
    assert any("SHARE_PERIOD" in r or "SOURCE_PERIOD" in r for r in built.reasons)


# ---------------------------------------------------------------- provenance


def test_forged_filing_accession_is_rejected():
    ctx = t18._context()
    obs = ctx.facts["revenue"]
    changed = replace(
        obs, provenance=replace(obs.provenance, accession_number="9999999999-99-999999")
    )
    forged = replace(ctx, facts={**ctx.facts, "revenue": changed})
    object.__setattr__(forged, "provenance_digest", context_provenance_digest(forged))
    built = build_qualification_context(
        t18._model_data(),
        cutoff=t18.CUTOFF,
        target_cik="0000320193",
        qualification_context=forged,
    )
    assert built.ok is False
    assert any("SOURCE_RECORD" in r for r in built.reasons)


def test_wrong_filing_cik_and_future_filing_are_rejected():
    ctx = t18._context()
    obs = ctx.facts["revenue"]
    wrong_cik = replace(
        ctx,
        facts={
            **ctx.facts,
            "revenue": replace(obs, provenance=replace(obs.provenance, cik="0000000001")),
        },
    )
    object.__setattr__(wrong_cik, "provenance_digest", context_provenance_digest(wrong_cik))
    built = build_qualification_context(
        t18._model_data(),
        cutoff=t18.CUTOFF,
        target_cik="0000320193",
        qualification_context=wrong_cik,
    )
    assert built.ok is False

    future = t18._context(
        revenue=(
            t18._obs(t18.FLOOR, filed=t18.FILED + timedelta(days=400)),
            t18._mapping("us-gaap:Revenues"),
        )
    )
    built = build_qualification_context(
        t18._model_data(),
        cutoff=t18.CUTOFF,
        target_cik="0000320193",
        qualification_context=future,
    )
    assert built.ok is False


# ---------------------------------------------------------------- FCF inputs


def test_ocf_capex_and_sign_mismatches_are_rejected():
    data = t18._model_data()
    ocf = t18._obs(
        t18.FLOOR,
        concept="NetCashProvidedByUsedInOperatingActivities",
        value=100_000_000_000.0,
    )
    capex = t18._obs(
        t18.FLOOR,
        concept="PaymentsToAcquirePropertyPlantAndEquipment",
        value=-541_000_000.0,
    )
    maps = {
        "operating_cash_flow": t18._mapping("us-gaap:NetCashProvidedByUsedInOperatingActivities"),
        "capex": t18._mapping("us-gaap:PaymentsToAcquirePropertyPlantAndEquipment"),
    }
    ctx = t18._context(fcf=({"operating_cash_flow": ocf, "capex": capex}, maps))
    built = build_qualification_context(
        data,
        cutoff=t18.CUTOFF,
        target_cik=data.cik,
        qualification_context=ctx,
    )
    assert built.ok is False
    assert any("COMPONENT_MISMATCH" in r for r in built.reasons)


def test_missing_economic_and_numerical_inputs_fail_closed():
    facts = dict(_facts(_live()[1]))
    facts.pop("rd_base_fcf", None)
    assert evaluate_final_qualification(facts).final_status != "SOLVED"
    facts = dict(_facts(_live()[1]))
    facts.pop("rd_projection_vs_reported_fcf", None)
    assert evaluate_final_qualification(facts).final_status != "SOLVED"
    facts = dict(_facts(_live()[1]))
    facts.pop("price", None)
    assert evaluate_final_qualification(facts).final_status != "SOLVED"


def test_forged_economic_and_numerical_claims_do_not_authorize():
    facts = dict(_facts(_live()[1]))
    facts["rd_economic_validity"] = {"passed": True, "failed": []}
    facts.pop("rd_base_fcf", None)
    facts.pop("rd_projection_vs_reported_fcf", None)
    assert evaluate_final_qualification(facts).final_status != "SOLVED"
    facts = dict(_facts(_live()[1]))
    facts["rd_solved_eligibility"] = {"passed": True, "checks": {}}
    assert evaluate_final_qualification(facts).final_status != "SOLVED"


# ---------------------------------------------------------------- serialized


def test_cached_and_replayed_serialized_solved_are_unqualified():
    data, result, _ = _live()
    facts = _facts(result)
    facts["final_qualification"] = {
        "schema_version": FINAL_QUALIFICATION_SCHEMA,
        "final_status": "SOLVED",
    }
    assert evaluate_final_qualification(facts).final_status != "SOLVED"
    # A serialized proof is integrity evidence only; it is not a trusted record.
    proof = result.breakdown["final_qualification"]
    assert evaluate_final_qualification(facts, trusted=proof).final_status != "SOLVED"


def test_benchmark_report_never_restores_solved_authority():
    data, result, _ = _live()
    report = build_report({data.ticker: _facts(result)})
    assert report["status_tally"].get("SOLVED", 0) == 0


def test_missing_malformed_and_exception_paths_are_unqualified(monkeypatch):
    data = t18._model_data()
    data.market.price_timestamp = t18.CUTOFF
    data.market.as_of = t18.CUTOFF
    # no evidence -> unqualified
    r = ReverseDCFModel().run(data, t18._profile(), valuation_cutoff=t18.CUTOFF)
    assert _final(r) != "SOLVED"
    # malformed evidence -> unqualified
    r = ReverseDCFModel().run(
        data,
        t18._profile(),
        valuation_cutoff=t18.CUTOFF,
        qualification_context="not-a-context",
    )
    assert _final(r) != "SOLVED"

    def boom(*args, **kwargs):
        raise RuntimeError("builder exploded")

    monkeypatch.setattr(
        "analysis.evidence_context_builder.build_qualification_context", boom
    )
    r = ReverseDCFModel().run(
        data,
        t18._profile(),
        valuation_cutoff=t18.CUTOFF,
        qualification_context=t18._context(),
    )
    assert _final(r) != "SOLVED"


def test_public_attach_without_execution_cannot_authorize():
    data, result, context = _live()
    q = attach_result_final_qualification(
        result,
        data,
        valuation_cutoff=t18.CUTOFF,
        qualification_context=context,
    )
    assert q is not None
    assert q.final_status != "SOLVED"


def test_configuration_and_contract_mutations_invalidate_identity():
    from config import DEFAULT_REVERSE_DCF_CONFIG

    data, result, context = _live()
    old = _facts(result)["valuation_input_identity"]
    original = DEFAULT_REVERSE_DCF_CONFIG.solved_fcf_reconciliation_tol
    try:
        DEFAULT_REVERSE_DCF_CONFIG.solved_fcf_reconciliation_tol = original + 0.01
        assert _identity(data, result, context) != old
    finally:
        DEFAULT_REVERSE_DCF_CONFIG.solved_fcf_reconciliation_tol = original
    assert _identity(data, result, context, contract="t29-different-contract") != old


def test_model_execution_exception_cannot_produce_solved(monkeypatch):
    data = t18._model_data()
    data.market.price_timestamp = t18.CUTOFF
    data.market.as_of = t18.CUTOFF

    def boom(*args, **kwargs):
        raise RuntimeError("model exploded")

    monkeypatch.setattr(ReverseDCFModel, "calculate", boom)
    with pytest.raises(RuntimeError):
        ReverseDCFModel().run(
            data,
            t18._profile(),
            valuation_cutoff=t18.CUTOFF,
            qualification_context=t18._context(),
        )


def test_serialized_report_and_dashboard_do_not_upgrade_authority():
    data, result, _ = _live()
    facts = _facts(result)
    # A serialized report consumes facts, never a live capability.
    report = build_report({data.ticker: facts})
    assert report["status_tally"].get("SOLVED", 0) == 0
    assert all(row.get("final_status") != "SOLVED" for row in report["entries"])


def test_wrong_currency_and_scaling_are_not_qualified():
    data, result, context = _live()
    old = _facts(result)["valuation_input_identity"]
    data.market.currency = "EUR"
    assert _identity(data, result, context) != old
    data.market.currency = "USD"
    # A unit/scale error changes the value; the builder must reject it.
    ocf = t18._obs(
        t18.FLOOR,
        concept="NetCashProvidedByUsedInOperatingActivities",
        value=110_543_000_000_000.0,
    )
    capex = t18._obs(
        t18.FLOOR,
        concept="PaymentsToAcquirePropertyPlantAndEquipment",
        value=-11_084_000_000.0,
    )
    maps = {
        "operating_cash_flow": t18._mapping("us-gaap:NetCashProvidedByUsedInOperatingActivities"),
        "capex": t18._mapping("us-gaap:PaymentsToAcquirePropertyPlantAndEquipment"),
    }
    built = build_qualification_context(
        t18._model_data(),
        cutoff=t18.CUTOFF,
        target_cik="0000320193",
        qualification_context=t18._context(fcf=({"operating_cash_flow": ocf, "capex": capex}, maps)),
    )
    assert built.ok is False


def test_partial_and_exception_gate_paths_fail_closed(monkeypatch):
    data, result, context = _live()
    # T35: a record may only be created while the one-shot run provenance is
    # live.  After the run has finalized, no record can be minted at all.
    with pytest.raises(PermissionError):
        fq._new_execution_record(result)

    def boom(*args, **kwargs):
        raise RuntimeError("gate exploded")

    monkeypatch.setattr("analysis.final_qualification._economic_gate", boom)
    r = ReverseDCFModel().run(
        data,
        t18._profile(),
        valuation_cutoff=t18.CUTOFF,
        qualification_context=context,
    )
    assert _final(r) != "SOLVED"
