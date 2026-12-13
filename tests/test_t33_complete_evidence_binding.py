"""T33 — complete evidence identity binding and false-SOLVED remediation.

These tests use the real public ReverseDCFModel.run path and real reporting
paths. The test-support signer is isolated in tests/support; production has no
signing key or issuance helper.
"""

from __future__ import annotations

import copy
import gc
from dataclasses import replace
from datetime import date, datetime, timezone

import pytest

import analysis.evidence_context_builder as evidence_builder
from analysis.evidence_context_builder import (
    ProvenanceAttestation,
    context_provenance_digest,
)
from analysis.final_qualification import (
    _finalize_result,
    evaluate_final_qualification,
)
from benchmark.report import build_report
from models.reverse_dcf import ReverseDCFModel
from reporting.dashboard import ValuationReportBuilder
from tests.audit import test_t18_a04_valuation_qualification as t18


def _live():
    data = t18._model_data()
    data.market.price_timestamp = t18.CUTOFF
    data.market.as_of = t18.CUTOFF
    context = t18._context(data=data)
    result = ReverseDCFModel().run(
        data, t18._profile(), valuation_cutoff=t18.CUTOFF,
        qualification_context=context,
    )
    return data, context, result


def _run(data, context, cutoff=t18.CUTOFF):
    return ReverseDCFModel().run(
        data, t18._profile(), valuation_cutoff=cutoff,
        qualification_context=context,
    )


def _not_solved(result):
    assert result.breakdown.get("final_status") != "SOLVED"


def test_positive_control_still_solves():
    _, _, result = _live()
    assert result.breakdown["final_status"] == "SOLVED"


def test_observation_value_mutation_after_attestation_is_refused():
    _, context, _ = _live()
    new = 400_000_000_000.0
    obs = replace(context.facts["revenue"], value=new)
    forged = replace(context, facts={**context.facts, "revenue": obs})
    object.__setattr__(forged, "provenance_digest", context_provenance_digest(forged))
    object.__setattr__(forged, "provenance_attestation", context.provenance_attestation)
    data = t18._model_data(revenue=new)
    data.market.price_timestamp = t18.CUTOFF
    data.market.as_of = t18.CUTOFF
    _not_solved(_run(data, forged))


def test_ttm_mutation_after_attestation_is_refused():
    data, context, _ = _live()
    data.ttm.revenue = float(data.ttm.revenue or 0) + 1.0
    _not_solved(_run(data, context))


def test_mapping_mutation_after_attestation_is_refused():
    _, context, _ = _live()
    changed = t18._mapping(
        "us-gaap:Revenues", "us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax"
    )
    forged = replace(context, mappings={**context.mappings, "revenue": changed})
    data = t18._model_data()
    data.market.price_timestamp = t18.CUTOFF
    data.market.as_of = t18.CUTOFF
    _not_solved(_run(data, forged))


def test_source_record_mutation_after_attestation_is_refused():
    _, context, _ = _live()
    context.source_records[t18.ACC]["source_sha256"] = "0" * 64
    data = t18._model_data()
    data.market.price_timestamp = t18.CUTOFF
    data.market.as_of = t18.CUTOFF
    _not_solved(_run(data, context))


def test_cross_ticker_same_cik_is_refused():
    data, context, _ = _live()
    data.ticker = "MSFT"
    data.market.ticker = "MSFT"
    object.__setattr__(context, "ticker", "MSFT")
    _not_solved(_run(data, context))


def test_cross_cik_is_refused():
    data, context, _ = _live()
    data.cik = "0000000001"
    _not_solved(_run(data, context))


def test_security_identity_substitution_is_refused():
    data, context, _ = _live()
    data.market.security_identifier = "MSFT"
    _not_solved(_run(data, context))


def test_cutoff_substitution_is_refused():
    data, context, _ = _live()
    new_cutoff = datetime(2024, 3, 1, tzinfo=timezone.utc)
    data.market.as_of = new_cutoff
    data.market.price_timestamp = new_cutoff
    object.__setattr__(context, "cutoff", new_cutoff)
    _not_solved(_run(data, context, new_cutoff))


def test_reporting_period_substitution_is_refused():
    data, context, _ = _live()
    obs = context.facts["revenue"]
    changed = replace(obs, provenance=replace(obs.provenance, period_end=date(2022, 12, 31)))
    forged = replace(context, facts={**context.facts, "revenue": changed})
    data.market.price_timestamp = t18.CUTOFF
    data.market.as_of = t18.CUTOFF
    _not_solved(_run(data, forged))


def test_source_currency_evidence_currency_mismatch_is_refused():
    data, context, _ = _live()
    for obj in [data.market, data.ttm, *data.annual_income, *data.quarterly_income]:
        obj.currency = "EUR"
    object.__setattr__(context, "currency", "EUR")
    _not_solved(_run(data, context))


def test_observation_unit_mismatch_is_refused():
    data, context, _ = _live()
    obs = context.facts["revenue"]
    changed = replace(obs, provenance=replace(obs.provenance, unit="EUR"))
    forged = replace(context, facts={**context.facts, "revenue": changed})
    data.market.price_timestamp = t18.CUTOFF
    data.market.as_of = t18.CUTOFF
    _not_solved(_run(data, forged))


def test_unsupported_fx_conversion_is_refused():
    data, context, _ = _live()
    data.market.currency = "EUR"
    data.ttm.currency = "EUR"
    for stmt in [*data.annual_income, *data.quarterly_income]:
        stmt.currency = "EUR"
    object.__setattr__(context, "currency", "EUR")
    # Source record remains USD; no verified FX provenance is supplied.
    _not_solved(_run(data, context))


def test_test_only_issuance_is_absent_from_production_module():
    assert not hasattr(evidence_builder, "_issue_test_provenance")
    assert not hasattr(evidence_builder, "_PROVENANCE_TOKEN")
    assert not hasattr(evidence_builder, "_PROVENANCE_KEY")
    assert not hasattr(ProvenanceAttestation, "_issue")


def test_caller_cannot_mint_with_arbitrary_signature():
    _, context, _ = _live()
    object.__setattr__(context, "provenance_attestation", ProvenanceAttestation("00"))
    data = t18._model_data()
    data.market.price_timestamp = t18.CUTOFF
    data.market.as_of = t18.CUTOFF
    _not_solved(_run(data, context))


def test_deepcopy_result_cannot_be_finalized():
    data, context, result = _live()
    fake = copy.deepcopy(result)
    with pytest.raises(PermissionError):
        _finalize_result(
            fake, data, valuation_cutoff=t18.CUTOFF,
            qualification_context=context,
        )
    assert fake.breakdown.get("final_status") != "SOLVED"


def test_copied_identity_cannot_authorize():
    _, _, result = _live()
    authority = result._qualification_authority
    facts = authority._facts_object
    copied_identity = copy.deepcopy(facts["valuation_input_identity"])
    assert (
        evaluate_final_qualification(
            facts, trusted=authority, current_identity=copied_identity,
            current_result=result,
        ).final_status
        != "SOLVED"
    )


def test_fx_conversion_payload_is_refused():
    data, context, _ = _live()
    object.__setattr__(context, "fx_conversions", {"USD/EUR": {"rate": 0.9}})
    _not_solved(_run(data, context))


def test_serialized_result_never_carries_solved_snapshot():
    _, _, result = _live()
    state = result.__getstate__()
    assert state["breakdown"].get("final_status") != "SOLVED"
    assert state["_authorized"] is False


def test_copied_facts_and_identity_cannot_authorize():
    _, _, result = _live()
    authority = result._qualification_authority
    facts = dict(result.breakdown["qualification_input_identity"])
    identity = facts["valuation_input_identity"]
    assert (
        evaluate_final_qualification(
            facts, trusted=authority, current_identity=identity,
            current_result=result,
        ).final_status
        != "SOLVED"
    )
    assert (
        evaluate_final_qualification(
            facts, trusted=authority, current_identity=identity,
        ).final_status
        != "SOLVED"
    )


def test_stale_execution_record_is_refused():
    _, _, result = _live()
    authority = result._qualification_authority
    facts = dict(result.breakdown["qualification_input_identity"])
    identity = facts["valuation_input_identity"]
    del result
    gc.collect()
    assert (
        evaluate_final_qualification(
            facts, trusted=authority, current_identity=identity,
        ).final_status
        != "SOLVED"
    )


def test_serialized_solved_status_cannot_restore_authority():
    _, _, result = _live()
    facts = dict(result.breakdown["qualification_input_identity"])
    facts["final_status"] = "SOLVED"
    facts["final_qualification"] = {
        "schema_version": "t25-trusted-final-qualification-v1",
        "final_status": "SOLVED",
    }
    assert evaluate_final_qualification(facts).final_status != "SOLVED"


def test_dashboard_stale_solved_is_demoted():
    data, _, result = _live()
    data.market.current_price = float(data.market.current_price or 0) * 2
    section = ValuationReportBuilder._valuation_section({"ReverseDCF": result}, data)
    assert "最终资格: **SOLVED**" not in section


def test_benchmark_stale_solved_is_demoted():
    _, _, result = _live()
    facts = dict(result.breakdown["qualification_input_identity"])
    report = build_report({result.breakdown.get("ticker", "AAPL"): facts})
    assert report["status_tally"].get("SOLVED", 0) == 0


def test_production_without_evidence_is_unqualified():
    data = t18._model_data()
    data.market.price_timestamp = t18.CUTOFF
    data.market.as_of = t18.CUTOFF
    result = ReverseDCFModel().run(data, t18._profile(), valuation_cutoff=t18.CUTOFF)
    assert result.breakdown.get("final_status") == "UNQUALIFIED"
