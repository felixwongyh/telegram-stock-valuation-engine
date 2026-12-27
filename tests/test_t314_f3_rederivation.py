"""T314 F-3 — Gate-time source re-derivation and nine-field comparison."""

from __future__ import annotations

import dataclasses
import json

import pytest

from analysis.sec_evidence_gate import enforce_production_sec_evidence
import tests.test_t310_issuance_boundary as T310


def _valid_req(data):
    req = T310._requirement(data)
    # The synthetic composition has no real T264 proof; this is a test fixture
    # alignment marker only. F-4 remains an explicit out-of-scope limitation.
    comp = req.composition_with_selection.composition
    object.__setattr__(
        comp, "alignment_evidence",
        ("prior_ytd.end == current_ytd.end - 1 calendar year",),
    )
    object.__setattr__(
        comp.composition, "alignment_evidence",
        ("prior_ytd.end == current_ytd.end - 1 calendar year",),
    )
    return req


def _decision(req, data):
    from analysis.ttm_production_identity import ProductionIssuanceContext
    ctx = getattr(req, "_test_context", None)
    if ctx is None:
        ctx = ProductionIssuanceContext(
            request_identity=req.capability.request_identity,
            nonce="test-nonce", acquirer_token="test-token",
            acquirer_id=id(req.acquirer),
        )
    return enforce_production_sec_evidence(
        req, expected_ttm_value=float(data.ttm.revenue),
        expected_request_identity=req.capability.request_identity,
        request_context=ctx,
    )


def _selected(req, index=1):
    return req.composition_with_selection.selections[index].selected


def _assert_refused(req, data, code):
    decision = _decision(req, data)
    assert decision.qualified is False
    assert decision.refusal == code
    assert decision.ttm_value is None


def test_valid_production_shaped_control_reaches_derivation(msft_data):
    decision = _decision(_valid_req(msft_data), msft_data)
    assert decision.qualified is True
    assert decision.ttm_value == pytest.approx(float(msft_data.ttm.revenue))


def test_mutated_value_is_refused(msft_data):
    req = _valid_req(msft_data)
    object.__setattr__(_selected(req), "value", float(_selected(req).value) + 1.0)
    _assert_refused(req, msft_data, "TTM_SOURCE_OBSERVATION_MISMATCH")


def test_substituted_concept_is_refused(msft_data):
    req = _valid_req(msft_data)
    object.__setattr__(_selected(req).provenance, "concept", "SalesRevenueNet")
    _assert_refused(req, msft_data, "TTM_SOURCE_OBSERVATION_MISMATCH")


def test_substituted_accession_is_refused(msft_data):
    req = _valid_req(msft_data)
    object.__setattr__(_selected(req).provenance, "accession_number", "0000000000-99-000999")
    _assert_refused(req, msft_data, "TTM_SOURCE_OBSERVATION_MISMATCH")


def test_substituted_cik_is_refused(msft_data):
    req = _valid_req(msft_data)
    object.__setattr__(_selected(req).provenance, "cik", "0000000001")
    _assert_refused(req, msft_data, "TTM_SOURCE_OBSERVATION_MISMATCH")


def test_substituted_unit_is_refused(msft_data):
    req = _valid_req(msft_data)
    object.__setattr__(_selected(req).provenance, "unit", "EUR")
    _assert_refused(req, msft_data, "TTM_SOURCE_OBSERVATION_MISMATCH")


def test_substituted_dimensions_are_refused(msft_data):
    req = _valid_req(msft_data)
    object.__setattr__(_selected(req).provenance, "dimensions", (("Axis", "Member"),))
    _assert_refused(req, msft_data, "TTM_SOURCE_OBSERVATION_MISMATCH")


def test_substituted_period_start_is_refused(msft_data):
    req = _valid_req(msft_data)
    import datetime
    current = _selected(req).provenance.period_start
    object.__setattr__(_selected(req).provenance, "period_start", current - datetime.timedelta(days=1))
    _assert_refused(req, msft_data, "TTM_SOURCE_OBSERVATION_MISMATCH")


def test_substituted_period_end_is_refused(msft_data):
    req = _valid_req(msft_data)
    current = _selected(req).provenance.period_end
    object.__setattr__(_selected(req).provenance, "period_end", current.replace(day=1))
    _assert_refused(req, msft_data, "TTM_SOURCE_OBSERVATION_MISMATCH")


def test_substituted_source_digest_is_refused(msft_data):
    req = _valid_req(msft_data)
    object.__setattr__(_selected(req).provenance, "source_sha256", "f" * 64)
    _assert_refused(req, msft_data, "TTM_SOURCE_OBSERVATION_MISMATCH")


def test_replaced_composition_is_refused(msft_data):
    req = _valid_req(msft_data)
    new = dataclasses.replace(
        req.composition_with_selection.composition.composition,
        value=float(req.composition_with_selection.composition.composition.value) + 1.0,
    )
    replaced = dataclasses.replace(
        req.composition_with_selection.composition, composition=new,
    )
    req = dataclasses.replace(
        req, composition_with_selection=__import__("types").SimpleNamespace(
            composition=replaced,
            selections=req.composition_with_selection.selections,
        ),
    )
    decision = _decision(req, msft_data)
    assert decision.qualified is False
    assert decision.ttm_value is None


def test_replaced_ttm_is_refused(msft_data):
    req = _valid_req(msft_data)
    original = float(req.composition_with_selection.composition.composition.value)
    new = dataclasses.replace(
        req.composition_with_selection.composition.composition, value=original * 2,
    )
    replaced = dataclasses.replace(
        req.composition_with_selection.composition, composition=new,
    )
    req = dataclasses.replace(
        req, composition_with_selection=__import__("types").SimpleNamespace(
            composition=replaced,
            selections=req.composition_with_selection.selections,
        ),
    )
    assert _decision(req, msft_data).ttm_value is None


def test_ambiguous_duplicate_facts_are_refused(msft_data):
    req = _valid_req(msft_data)
    payload = json.loads(req.capability.source_bytes.decode())
    concept = next(iter(payload["facts"]["us-gaap"]))
    unit = next(iter(payload["facts"]["us-gaap"][concept]["units"]))
    rows = payload["facts"]["us-gaap"][concept]["units"][unit]
    payload["facts"]["us-gaap"][concept]["units"][unit] = rows + [dict(rows[0])]
    req2 = T310._requirement(msft_data, source=json.dumps(payload).encode())
    comp = req2.composition_with_selection.composition
    object.__setattr__(
        comp, "alignment_evidence",
        ("prior_ytd.end == current_ytd.end - 1 calendar year",),
    )
    object.__setattr__(
        comp.composition, "alignment_evidence",
        ("prior_ytd.end == current_ytd.end - 1 calendar year",),
    )
    _assert_refused(req2, msft_data, "TTM_SOURCE_AMBIGUOUS_FACT")


def test_missing_fact_is_refused(msft_data):
    req = _valid_req(msft_data)
    payload = json.loads(req.capability.source_bytes.decode())
    facts = payload["facts"]["us-gaap"]
    first = next(iter(facts))
    units = facts[first]["units"]
    unit = next(iter(units))
    units[unit] = units[unit][:1]
    source = json.dumps(payload).encode()
    # Keep the original selected observations; the removed fact must be detected.
    cap = dataclasses.replace(req.capability, source_bytes=source)
    cap = dataclasses.replace(cap, source_sha256=__import__("hashlib").sha256(source).hexdigest())
    req2 = dataclasses.replace(req, capability=cap, fact_source_sha256=cap.source_sha256)
    _assert_refused(req2, msft_data, "TTM_SOURCE_OBSERVATION_MISMATCH")


def test_malformed_source_bytes_are_refused(msft_data):
    req = _valid_req(msft_data)
    bad = b"not-json"
    cap = dataclasses.replace(req.capability, source_bytes=bad)
    cap = dataclasses.replace(cap, source_sha256=__import__("hashlib").sha256(bad).hexdigest())
    req2 = dataclasses.replace(req, capability=cap, fact_source_sha256=cap.source_sha256)
    _assert_refused(req2, msft_data, "TTM_SOURCE_BYTES_INVALID")


def test_source_digest_mismatch_is_refused(msft_data):
    req = _valid_req(msft_data)
    source = b'{"facts":{"us-gaap":{}}}'
    cap = dataclasses.replace(req.capability, source_bytes=source)
    req2 = dataclasses.replace(req, capability=cap)
    _assert_refused(req2, msft_data, "TTM_SOURCE_BYTES_MISMATCH")


def _with_constituents(req, constituents):
    comp = dataclasses.replace(
        req.composition_with_selection.composition.composition,
        constituents=tuple(constituents),
    )
    result = dataclasses.replace(req.composition_with_selection.composition, composition=comp)
    return dataclasses.replace(
        req, composition_with_selection=__import__("types").SimpleNamespace(
            composition=result,
            selections=req.composition_with_selection.selections,
        ),
    )


def test_same_total_constituent_substitution_is_refused(msft_data):
    req = _valid_req(msft_data)
    parts = list(req.composition_with_selection.composition.composition.constituents)
    a, b = parts[0], parts[1]
    parts[0] = dataclasses.replace(a, value=a.value + 1.0, accession_number="0000320193-99-000001")
    parts[1] = dataclasses.replace(b, value=b.value - 1.0)
    _assert_refused(_with_constituents(req, parts), msft_data, "TTM_SOURCE_CONSTITUENT_MISMATCH")


def test_constituent_removal_is_refused(msft_data):
    req = _valid_req(msft_data)
    parts = list(req.composition_with_selection.composition.composition.constituents)
    _assert_refused(_with_constituents(req, parts[:-1]), msft_data, "TTM_SOURCE_CONSTITUENT_MISMATCH")


def test_constituent_duplication_is_refused(msft_data):
    req = _valid_req(msft_data)
    parts = list(req.composition_with_selection.composition.composition.constituents)
    _assert_refused(_with_constituents(req, parts + [parts[0]]), msft_data, "TTM_SOURCE_CONSTITUENT_MISMATCH")


def test_constituent_reordering_is_refused(msft_data):
    req = _valid_req(msft_data)
    parts = list(req.composition_with_selection.composition.composition.constituents)
    _assert_refused(_with_constituents(req, [parts[1], parts[0], parts[2]]), msft_data, "TTM_SOURCE_CONSTITUENT_MISMATCH")


def test_equal_value_different_accession_is_refused(msft_data):
    req = _valid_req(msft_data)
    parts = list(req.composition_with_selection.composition.composition.constituents)
    parts[0] = dataclasses.replace(parts[0], accession_number="0000320193-99-000123")
    _assert_refused(_with_constituents(req, parts), msft_data, "TTM_SOURCE_CONSTITUENT_MISMATCH")


def test_equal_value_different_concept_is_refused(msft_data):
    req = _valid_req(msft_data)
    parts = list(req.composition_with_selection.composition.composition.constituents)
    parts[0] = dataclasses.replace(parts[0], concept="SalesRevenueNet")
    _assert_refused(_with_constituents(req, parts), msft_data, "TTM_SOURCE_CONSTITUENT_MISMATCH")


def test_equal_value_different_period_is_refused(msft_data):
    req = _valid_req(msft_data)
    parts = list(req.composition_with_selection.composition.composition.constituents)
    parts[0] = dataclasses.replace(
        parts[0], period_start=parts[0].period_start.replace(day=2),
    )
    _assert_refused(_with_constituents(req, parts), msft_data, "TTM_SOURCE_CONSTITUENT_MISMATCH")


def test_different_metric_is_refused(msft_data):
    req = _valid_req(msft_data)
    from analysis.metric_reconciliation import CanonicalMetric
    comp = dataclasses.replace(
        req.composition_with_selection.composition.composition,
        metric=CanonicalMetric.NET_INCOME,
    )
    result = dataclasses.replace(req.composition_with_selection.composition, composition=comp)
    req2 = dataclasses.replace(req, composition_with_selection=__import__("types").SimpleNamespace(
        composition=result, selections=req.composition_with_selection.selections,
    ))
    assert _decision(req2, msft_data).qualified is False or _decision(req2, msft_data).refusal


def test_different_cutoff_is_refused(msft_data):
    req = _valid_req(msft_data)
    comp = dataclasses.replace(
        req.composition_with_selection.composition.composition,
        cutoff=req.composition_with_selection.composition.composition.cutoff.replace(year=2025),
    )
    result = dataclasses.replace(req.composition_with_selection.composition, composition=comp)
    req2 = dataclasses.replace(req, composition_with_selection=__import__("types").SimpleNamespace(
        composition=result, selections=req.composition_with_selection.selections,
    ))
    decision = _decision(req2, msft_data)
    assert decision.qualified is False or decision.refusal
