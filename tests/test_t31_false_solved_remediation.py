"""T31 — targeted regression tests for the T30 false-SOLVED findings."""

from __future__ import annotations

import gc
from dataclasses import replace

import pytest

from analysis.evidence_context_builder import (
    build_qualification_context,
    context_provenance_digest,
)
from analysis.final_qualification import (
    _begin_result_execution,
    _end_result_execution,
    _finalize_result,
    evaluate_final_qualification,
    validate_current_result_qualification,
)
from models.reverse_dcf import ReverseDCFModel
from reporting.dashboard import ValuationReportBuilder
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
    return data, context, result


def _run(data, context):
    return ReverseDCFModel().run(
        data,
        t18._profile(),
        valuation_cutoff=t18.CUTOFF,
        qualification_context=context,
    )


def _fresh_data():
    data = t18._model_data()
    data.market.price_timestamp = t18.CUTOFF
    data.market.as_of = t18.CUTOFF
    return data


def test_control_case_is_solved():
    _, _, result = _live()
    assert result.breakdown["final_status"] == "SOLVED"


@pytest.mark.parametrize(
    "mutation",
    [
        lambda d: setattr(d.market, "currency", "EUR"),
        lambda d: setattr(d.ttm, "currency", "EUR"),
        lambda d: setattr(d.market, "currency", None),
        lambda d: setattr(d.ttm, "currency", None),
        lambda d: setattr(d.market, "currency", "XYZ"),
    ],
)
def test_currency_mismatch_or_missing_never_solves(mutation):
    data = _fresh_data()
    mutation(data)
    result = _run(data, t18._context())
    assert result.breakdown["final_status"] != "SOLVED"


def test_evidence_currency_mismatch_never_solves():
    context = t18._context()
    object.__setattr__(context, "currency", "EUR")
    result = _run(_fresh_data(), context)
    assert result.breakdown["final_status"] != "SOLVED"


def test_fabricated_accession_with_self_certified_source_is_rejected():
    context = t18._context()
    observation = context.facts["revenue"]
    changed = replace(
        observation,
        provenance=replace(
            observation.provenance, accession_number="9999999999-99-999999"
        ),
    )
    forged = replace(context, facts={**context.facts, "revenue": changed})
    records = dict(forged.source_records)
    records["9999999999-99-999999"] = dict(records[t18.ACC])
    object.__setattr__(forged, "source_records", records)
    object.__setattr__(forged, "provenance_digest", context_provenance_digest(forged))
    result = _run(_fresh_data(), forged)
    assert result.breakdown["final_status"] != "SOLVED"


def test_caller_created_context_without_attestation_is_rejected():
    context = t18._context()
    object.__setattr__(context, "provenance_attestation", None)
    result = _run(_fresh_data(), context)
    assert result.breakdown["final_status"] != "SOLVED"


def test_modified_source_sha_breaks_attestation():
    context = t18._context()
    records = dict(context.source_records)
    records[t18.ACC] = dict(records[t18.ACC])
    records[t18.ACC]["source_sha256"] = "0" * 64
    object.__setattr__(context, "source_records", records)
    result = _run(_fresh_data(), context)
    assert result.breakdown["final_status"] != "SOLVED"


def test_dashboard_revalidates_current_price():
    data, _, result = _live()
    assert validate_current_result_qualification(result, data).final_status == "SOLVED"
    data.market.current_price = float(data.market.current_price) * 2.0
    assert validate_current_result_qualification(result, data).final_status != "SOLVED"
    section = ValuationReportBuilder._valuation_section({"ReverseDCF": result}, data)
    assert "最终资格: **SOLVED**" not in section
    assert "UNQUALIFIED" in section


def test_dashboard_revalidates_currency():
    data, _, result = _live()
    data.market.currency = "EUR"
    section = ValuationReportBuilder._valuation_section({"ReverseDCF": result}, data)
    assert "最终资格: **SOLVED**" not in section


def test_dead_result_record_cannot_authorize():
    _, _, result = _live()
    facts = dict(result.breakdown["qualification_input_identity"])
    identity = facts["valuation_input_identity"]
    authority = result._qualification_authority
    del result
    gc.collect()
    assert (
        evaluate_final_qualification(
            facts, trusted=authority, current_identity=identity
        ).final_status
        != "SOLVED"
    )


def test_repeated_execution_invalidates_previous_record():
    data, context, result = _live()
    old = result._qualification_authority
    # T35: the run provenance is consumed exactly once.  A second lease on the
    # same result must be refused, not re-authorized.
    with pytest.raises(PermissionError):
        _begin_result_execution(result)
    facts = dict(result.breakdown["qualification_input_identity"])
    assert (
        evaluate_final_qualification(
            facts, trusted=old, current_identity=facts["valuation_input_identity"]
        ).final_status
        != "SOLVED"
    )


def test_production_without_evidence_is_unqualified():
    data = _fresh_data()
    result = ReverseDCFModel().run(data, t18._profile(), valuation_cutoff=t18.CUTOFF)
    assert result.breakdown["final_status"] == "UNQUALIFIED"


def test_config_version_is_derived_not_hardcoded():
    _, _, result = _live()
    version = result.breakdown["qualification_input_identity"]["config_version"]
    assert version.startswith("cfg-")
    assert version != "reverse-dcf-config-v1"


def test_builder_observations_path_cannot_self_attest():
    context = t18._context()
    built = build_qualification_context(
        _fresh_data(),
        cutoff=t18.CUTOFF,
        target_cik="0000320193",
        observations=context.facts,
        mappings=context.mappings,
    )
    assert built.ok is False
