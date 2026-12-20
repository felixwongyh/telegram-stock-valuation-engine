"""T151 — derived four-quarter TTM FCF qualification (additive, fail-closed).

Uses genuine ``FilingFactObservation`` / ``MappingDecision`` objects (synthetic values,
offline) exactly as the M2/M3/M4 code expects, so ``qualify_fact`` runs for real.
"""
from __future__ import annotations

import dataclasses
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

from analysis.fcf_composer import FCFResult
from analysis.fcf_evidence_bundle import ComponentInput, NWCInput, build_fcf_evidence_bundle
from analysis.nwc_derivation import NWCResult
from analysis.quarterly_fact_normalizer import NormalizedQuarter
from analysis.ttm_composer import TTMAggregate
from analysis.valuation_qualification import (
    QualificationStatus,
    qualify_derived_fcf,
    qualify_fact,
    qualify_ttm_fcf_evidence,
)
from data.filing_facts import (
    FilingAvailabilityPolicy,
    FilingFactObservation,
    SecProvenance,
    availability_for,
)
from data.sec_concept_resolver import (
    ConceptDefinition,
    ConceptIdentity,
    MappingEvidence,
    MappingRule,
    resolve_concept,
)

SHA = "a" * 64
NS = "http://fasb.org/us-gaap/2023"
FILED = date(2024, 2, 15)
FLOOR = availability_for(FILED)
FILED_LATE = date(2024, 4, 15)  # after all T155 fiscal-calendar period ends
CUTOFF = datetime(2024, 6, 1, tzinfo=timezone.utc)
CIK = "0000320193"
ACC = "0000320193-24-000006"
FY_START = date(2023, 1, 1)
Q_END = {1: date(2023, 3, 31), 2: date(2023, 6, 30), 3: date(2023, 9, 30), 4: date(2023, 12, 31)}
Q_START = {1: FY_START, 2: date(2023, 4, 1), 3: date(2023, 7, 1), 4: date(2023, 10, 1)}
_FRAC = {1: 0.25, 2: 0.5, 3: 0.75, 4: 1.0}
_METHOD = {1: "reported_standalone", 2: "ytd_difference", 3: "ytd_difference", 4: "annual_minus_ytd"}
CAPEX = "PaymentsToAcquirePropertyPlantAndEquipment"
DA = "DepreciationDepletionAndAmortization"
EBIT = "OperatingIncomeLoss"
TAX = "IncomeTaxExpenseBenefit"
PRETAX = "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest"


def _prov(concept, period_end, period_start, acc, filed=FILED):
    return SecProvenance(
        cik=CIK, accession_number=acc, form="10-K", filed=filed, period_end=period_end,
        concept=concept, unit="USD", source_evidence_id="e", source_sha256=SHA,
        taxonomy="us-gaap", period_start=period_start,
    )


def _raw(concept, value, period_end, period_start, acc, filed=FILED):
    return FilingFactObservation(
        provenance=_prov(concept, period_end, period_start, acc, filed=filed), value=value,
        availability=availability_for(filed), availability_policy=FilingAvailabilityPolicy.CONSERVATIVE_NEXT_UTC_DAY,
    )


def _ident(qname):
    return ConceptIdentity(qname=qname, namespace=NS, taxonomy="us-gaap", taxonomy_version="2023",
                           source_evidence_id="sec:cf:" + CIK, source_sha256=SHA)


def _cdef(qname):
    return ConceptDefinition(qname=qname, namespace=NS, taxonomy="us-gaap", taxonomy_version="2023",
                             period_type="duration", balance="credit", data_type="monetaryItemType", unit="USD")


def _rule(qname):
    return MappingRule(rule_id="r", version="1.0.0", source_qname=qname, target_qname=qname,
                       taxonomy="us-gaap", taxonomy_version="2023")


def _mapping(qname):
    return resolve_concept(MappingEvidence(source_identity=_ident(qname), source_definition=_cdef(qname),
                                           target_candidates=(_cdef(qname),), rules=(_rule(qname),)))


def _mappings():
    return {c: _mapping("us-gaap:" + c) for c in (EBIT, DA, CAPEX, TAX, PRETAX,
                                                  "PaymentsForProceedsFromInvestingActivities",
                                                  "AccountsReceivableNetCurrent", "AccountsPayableCurrent")}


def _component(concept, value, prefix):
    raws = tuple(_raw(concept, value * _FRAC[fq], Q_END[fq], FY_START, ACC) for fq in (1, 2, 3, 4))
    quarters = tuple(
        NormalizedQuarter(cik=CIK, fiscal_year=2023, fiscal_quarter=fq, period_start=Q_START[fq], period_end=Q_END[fq],
                          value=value * (_FRAC[fq] - _FRAC.get(fq - 1, 0.0)), concept=concept, unit="USD",
                          calculation_method=_METHOD[fq], source_accessions=(ACC,), availability=FLOOR,
                          derived=fq > 1)
        for fq in (1, 2, 3, 4)
    )
    ttm = TTMAggregate(cik=CIK, concept=concept, unit="USD", period_start=FY_START, period_end=Q_END[4], value=value,
                       fiscal_quarters=((2023, 1), (2023, 2), (2023, 3), (2023, 4)),
                       source_accessions=(ACC,), availability=FLOOR,
                       aggregation_method="sum_four_consecutive_quarters", derived=True, derived_quarters=())
    return ttm, quarters, raws


def _components(ebit=100.0, da=20.0, capex=15.0, tax=21.0, pretax=100.0, capex_concept=CAPEX):
    out = {}
    for name, concept, val in (("EBIT", EBIT, ebit), ("D_AND_A", DA, da), ("CAPEX", capex_concept, capex),
                               ("INCOME_TAX", TAX, tax), ("PRETAX", PRETAX, pretax)):
        ttm, qs, raws = _component(concept, val, name)
        from analysis.fcf_evidence_bundle import ComponentInput
        out[name] = ComponentInput(ttm=ttm, quarters=qs, raw_observations=raws)
    return out


def _nwc(delta=10.0, included=(("AccountsReceivableNetCurrent", "asset"), ("AccountsPayableCurrent", "liability")),
         cur=(60.0, 30.0), prev=(45.0, 25.0), current_nwc=None, previous_nwc=None, cur_obs_extra=()):
    cur_obs = (_raw("AccountsReceivableNetCurrent", cur[0], Q_END[4], None, ACC),
               _raw("AccountsPayableCurrent", cur[1], Q_END[4], None, ACC)) + tuple(cur_obs_extra)
    prev_obs = (_raw("AccountsReceivableNetCurrent", prev[0], date(2022, 12, 31), None, ACC),
                _raw("AccountsPayableCurrent", prev[1], date(2022, 12, 31), None, ACC))
    res = NWCResult(ok=True,
                    current_nwc=(current_nwc if current_nwc is not None else cur[0] - cur[1]),
                    previous_nwc=(previous_nwc if previous_nwc is not None else prev[0] - prev[1]),
                    delta_nwc=delta,
                    current_period_end=Q_END[4], previous_period_end=date(2022, 12, 31), currency="USD", unit="USD",
                    included_concepts=included,
                    source_accessions=(ACC,), availability=FLOOR, derived=True)
    return NWCInput(result=res, current_observations=cur_obs, previous_observations=prev_obs)


def _fcf(ebit=100.0, da=20.0, capex=15.0, tax=21.0, pretax=100.0, delta=10.0, fcf=74.0):
    return FCFResult(ok=True, ebit=ebit, depreciation_amortization=da, capital_expenditure=capex, tax_expense=tax,
                     pretax_income=pretax, delta_nwc=delta, free_cash_flow=fcf, cik=CIK, period_start=FY_START,
                     period_end=Q_END[4], currency="USD", unit="USD", availability=FLOOR)


def _make(components=None, nwc=None, fcf=None):
    components = components if components is not None else _components()
    nwc = nwc if nwc is not None else _nwc()
    fcf = fcf if fcf is not None else _fcf()
    r = build_fcf_evidence_bundle(fcf=fcf, components=components, nwc=nwc, as_of=CUTOFF)
    assert r.ok is True, r.reasons
    return r.bundle, fcf


def _q(components=None, nwc=None, fcf=None, mappings=None, cutoff=CUTOFF):
    bundle, fcf = _make(components, nwc, fcf)
    return qualify_ttm_fcf_evidence(bundle=bundle, fcf=fcf, cutoff=cutoff, mappings=_mappings() if mappings is None else mappings)


# ---------------------------------------------------------------------------


def test_valid_ttm_qualified():
    r = _q()
    assert r.status is QualificationStatus.QUALIFIED
    assert abs(r.qualified_value - 74.0) < 1e-6
    assert r.components and all(c.qualified for c in r.components)


def test_backward_compatible_apis_present():
    assert callable(qualify_fact) and callable(qualify_derived_fcf)


def test_fcf_mismatch_refused():
    r = _q(fcf=_fcf(fcf=999.0))
    assert r.status is QualificationStatus.REJECTED and r.reason_codes == ("FCF_MISMATCH",)


def test_missing_mapping_refused():
    maps = _mappings()
    maps.pop(EBIT)
    r = _q(mappings=maps)
    assert r.status is QualificationStatus.REJECTED and "CONCEPT_MAPPING_MISSING" in r.reason_codes


def test_future_cutoff_refused():
    r = _q(cutoff=datetime(2024, 1, 1, tzinfo=timezone.utc))
    assert r.status is QualificationStatus.REJECTED


def test_pretax_non_positive_refused():
    r = _q(components=_components(pretax=-100.0), fcf=_fcf(pretax=-100.0))
    assert r.status is QualificationStatus.REJECTED and r.reason_codes == ("PRETAX_NON_POSITIVE",)


def test_negative_tax_refused():
    r = _q(components=_components(tax=-21.0), fcf=_fcf(tax=-21.0))
    assert r.status is QualificationStatus.REJECTED and r.reason_codes == ("TAX_BENEFIT_UNSUPPORTED",)


def test_tax_rate_out_of_range_refused():
    r = _q(components=_components(tax=150.0), fcf=_fcf(tax=150.0))
    assert r.status is QualificationStatus.REJECTED and r.reason_codes == ("TAX_RATE_OUT_OF_RANGE",)


def test_capex_concept_unsupported_refused():
    r = _q(components=_components(capex_concept="PaymentsForProceedsFromInvestingActivities"))
    assert r.status is QualificationStatus.REJECTED and r.reason_codes == ("CAPEX_CONCEPT_UNSUPPORTED",)


def test_negative_capex_refused():
    r = _q(components=_components(capex=-15.0), fcf=_fcf(capex=-15.0))
    assert r.status is QualificationStatus.REJECTED and r.reason_codes == ("CAPEX_SIGN_AMBIGUOUS",)


def test_nwc_delta_mismatch_refused():
    r = _q(nwc=_nwc(delta=99.0), fcf=_fcf(delta=99.0))
    assert r.status is QualificationStatus.REJECTED and r.reason_codes == ("NWC_DELTA_MISMATCH",)


def test_nwc_missing_component_refused():
    r = _q(nwc=_nwc(included=(("AccountsReceivableNetCurrent", "asset"), ("InventoryNet", "asset"))))
    assert r.status is QualificationStatus.REJECTED and "MISSING_COMPONENT" in r.reason_codes[0]


def test_cik_mismatch_refused():
    bundle, fcf = _make()
    fake = SimpleNamespace(cik="999", components=bundle.components, nwc=bundle.nwc)
    r = qualify_ttm_fcf_evidence(bundle=fake, fcf=fcf, cutoff=CUTOFF, mappings=_mappings())
    assert r.status is QualificationStatus.REJECTED and r.reason_codes == ("CIK_MISMATCH",)


def test_no_attestation_minted():
    r = _q()
    for a in ("attestation", "signature"):
        assert not hasattr(r, a)
    assert isinstance(r.status, QualificationStatus)


# ---------------------------------------------------------------------------
# T153 — NWC role substitution + T150C lineage bypass repair.
# ---------------------------------------------------------------------------


def _repl_raw(c, idx, **prov):
    raws = list(c.raw_observations)
    raws[idx] = dataclasses.replace(raws[idx], provenance=dataclasses.replace(raws[idx].provenance, **prov))
    return dataclasses.replace(c, raw_observations=tuple(raws))


def _repl_q(c, idx, **kw):
    qs = list(c.quarters)
    qs[idx] = dataclasses.replace(qs[idx], **kw)
    return dataclasses.replace(c, quarters=tuple(qs))


def _direct_qualify(mutate_ebit):
    """Build a valid bundle, then mutate EBIT *after* the builder (bypasses T150C builder)."""
    bundle, fcf = _make()
    comps = {c.name: c for c in bundle.components}
    comps["EBIT"] = mutate_ebit(comps["EBIT"])
    fake = SimpleNamespace(cik=bundle.cik, components=list(comps.values()), nwc=bundle.nwc)
    return qualify_ttm_fcf_evidence(bundle=fake, fcf=fcf, cutoff=CUTOFF, mappings=_mappings())


class TestT153:
    def test_nwc_ap_role_substitution_refused(self):
        r = _q(nwc=_nwc(included=(("AccountsReceivableNetCurrent", "asset"), ("AccountsPayableCurrent", "asset"))))
        assert r.status is QualificationStatus.REJECTED
        assert r.reason_codes == ("NWC_ROLE_MISMATCH:AccountsPayableCurrent",)

    def test_nwc_ap_omission_refused(self):
        r = _q(nwc=_nwc(included=(("AccountsReceivableNetCurrent", "asset"),), current_nwc=60.0, previous_nwc=45.0, delta=15.0),
               fcf=_fcf(delta=15.0, fcf=69.0))
        assert r.status is QualificationStatus.REJECTED and r.reason_codes == ("NWC_CURRENT_MISMATCH",)

    def test_nwc_unsupported_concept_refused(self):
        r = _q(nwc=_nwc(included=(("AccountsReceivableNetCurrent", "asset"), ("CashAndCashEquivalentsAtCarryingValue", "asset"))))
        assert r.status is QualificationStatus.REJECTED
        assert r.reason_codes == ("NWC_CONCEPT_UNSUPPORTED:CashAndCashEquivalentsAtCarryingValue",)

    def test_nwc_duplicate_component_refused(self):
        dup = _raw("AccountsPayableCurrent", 30.0, Q_END[4], None, ACC)
        r = _q(nwc=_nwc(cur_obs_extra=(dup,)))
        assert r.status is QualificationStatus.REJECTED and r.reason_codes == ("NWC_DUPLICATE_COMPONENT:AccountsPayableCurrent",)

    def test_nwc_declared_unsourced_refused(self):
        r = _q(nwc=_nwc(included=(("AccountsReceivableNetCurrent", "asset"), ("AccountsPayableCurrent", "liability"), ("InventoryNet", "asset"))))
        assert r.status is QualificationStatus.REJECTED and r.reason_codes == ("NWC_MISSING_COMPONENT:InventoryNet",)

    def test_nwc_valid_positive_control(self):
        assert _q().status is QualificationStatus.QUALIFIED

    def test_lineage_wrong_q1_period_start(self):
        r = _direct_qualify(lambda c: _repl_raw(c, 0, period_start=date(2023, 2, 1)))
        assert r.status is QualificationStatus.REJECTED and r.reason_codes == ("EBIT_Q1_PERIOD_START_MISMATCH",)

    def test_lineage_wrong_prior_boundary(self):
        r = _direct_qualify(lambda c: _repl_q(c, 1, period_start=date(2023, 4, 15)))
        assert r.status is QualificationStatus.REJECTED and r.reason_codes == ("EBIT_Q2_MISSING_PRIOR_SOURCE",)

    def test_lineage_unrelated_intervening(self):
        stub = _raw(EBIT, 5.0, date(2023, 5, 15), FY_START, ACC)
        r = _direct_qualify(lambda c: dataclasses.replace(c, raw_observations=c.raw_observations + (stub,)))
        assert r.status is QualificationStatus.REJECTED and r.reason_codes == ("EBIT_UNRELATED_SOURCE",)

    def test_lineage_duplicate_constituent(self):
        r = _direct_qualify(lambda c: dataclasses.replace(c, raw_observations=c.raw_observations + (c.raw_observations[1],)))
        assert r.status is QualificationStatus.REJECTED and r.reason_codes == ("EBIT_DUPLICATE_SOURCE_PERIOD",)

    def test_lineage_wrong_fy_start(self):
        r = _direct_qualify(lambda c: _repl_raw(c, 1, period_start=date(2023, 2, 1)))
        assert r.status is QualificationStatus.REJECTED and r.reason_codes == ("EBIT_Q2_PERIOD_START_MISMATCH",)

    def test_lineage_invalid_duration(self):
        def mut(c):
            return _repl_q(_repl_raw(c, 0, period_start=date(2022, 1, 1)), 0, period_start=date(2022, 1, 1))
        r = _direct_qualify(mut)
        assert r.status is QualificationStatus.REJECTED and r.reason_codes == ("EBIT_Q1_DURATION_MISMATCH",)

    def test_lineage_valid_positive_control(self):
        assert _direct_qualify(lambda c: c).status is QualificationStatus.QUALIFIED


# ---------------------------------------------------------------------------
# T155 — fiscal-calendar positive controls (real qualify_ttm_fcf_evidence) +
# normalized-quarter q.value consistency.
# ---------------------------------------------------------------------------


def _mk_component(concept, q_specs, fy_starts, b):
    """Build a component from (fy,fq,ps,pe,method) specs with equal per-quarter value b."""
    pe_to = {}
    for fy, fq, ps, pe, method in q_specs:
        pe_to[pe] = (fy_starts[fy], fq)
        if fq != 1:
            pe_to[ps - timedelta(days=1)] = (fy_starts[fy], fq - 1)
    raws = tuple(_raw(concept, n * b, pe, psf, ACC, filed=FILED_LATE) for pe, (psf, n) in pe_to.items())
    quarters = tuple(
        NormalizedQuarter(cik=CIK, fiscal_year=fy, fiscal_quarter=fq, period_start=ps, period_end=pe, value=b,
                          concept=concept, unit="USD", calculation_method=method, source_accessions=(ACC,),
                          availability=FLOOR, derived=fq > 1)
        for fy, fq, ps, pe, method in q_specs
    )
    ttm = TTMAggregate(cik=CIK, concept=concept, unit="USD", period_start=q_specs[0][2], period_end=q_specs[-1][3],
                       value=b * len(q_specs), fiscal_quarters=tuple((fy, fq) for fy, fq, _, _, _ in q_specs),
                       source_accessions=(ACC,), availability=FLOOR,
                       aggregation_method="sum_four_consecutive_quarters", derived=True, derived_quarters=())
    return ComponentInput(ttm=ttm, quarters=quarters, raw_observations=raws)


def _nwc_cal(cur_end, prev_end):
    cur_obs = (_raw("AccountsReceivableNetCurrent", 60.0, cur_end, None, ACC, filed=FILED_LATE),
               _raw("AccountsPayableCurrent", 30.0, cur_end, None, ACC, filed=FILED_LATE))
    prev_obs = (_raw("AccountsReceivableNetCurrent", 45.0, prev_end, None, ACC, filed=FILED_LATE),
                _raw("AccountsPayableCurrent", 25.0, prev_end, None, ACC, filed=FILED_LATE))
    res = NWCResult(ok=True, current_nwc=30.0, previous_nwc=20.0, delta_nwc=10.0, current_period_end=cur_end,
                    previous_period_end=prev_end, currency="USD", unit="USD",
                    included_concepts=(("AccountsReceivableNetCurrent", "asset"), ("AccountsPayableCurrent", "liability")),
                    source_accessions=(ACC,), availability=availability_for(FILED_LATE), derived=True)
    return NWCInput(result=res, current_observations=cur_obs, previous_observations=prev_obs)


def _fcf_cal(ps, pe):
    return FCFResult(ok=True, ebit=100.0, depreciation_amortization=20.0, capital_expenditure=15.0, tax_expense=21.0,
                     pretax_income=100.0, delta_nwc=10.0, free_cash_flow=74.0, cik=CIK, period_start=ps,
                     period_end=pe, currency="USD", unit="USD", availability=FLOOR)


def _qualify_calendar(q_specs, fy_starts):
    comps = {"EBIT": _mk_component(EBIT, q_specs, fy_starts, 25.0),
             "D_AND_A": _mk_component(DA, q_specs, fy_starts, 5.0),
             "CAPEX": _mk_component(CAPEX, q_specs, fy_starts, 3.75),
             "INCOME_TAX": _mk_component(TAX, q_specs, fy_starts, 5.25),
             "PRETAX": _mk_component(PRETAX, q_specs, fy_starts, 25.0)}
    ttm_ps, ttm_pe = q_specs[0][2], q_specs[-1][3]
    nwc = _nwc_cal(ttm_pe, ttm_ps - timedelta(days=1))
    fcf = _fcf_cal(ttm_ps, ttm_pe)
    r = build_fcf_evidence_bundle(fcf=fcf, components=comps, nwc=nwc, as_of=CUTOFF)
    assert r.ok is True, r.reasons
    return qualify_ttm_fcf_evidence(bundle=r.bundle, fcf=fcf, cutoff=CUTOFF, mappings=_mappings())


class TestT155:
    def test_valid_cross_fiscal_year(self):
        q_specs = [(2023, 2, date(2023, 4, 1), date(2023, 6, 30), "ytd_difference"),
                   (2023, 3, date(2023, 7, 1), date(2023, 9, 30), "ytd_difference"),
                   (2023, 4, date(2023, 10, 1), date(2023, 12, 31), "annual_minus_ytd"),
                   (2024, 1, date(2024, 1, 1), date(2024, 3, 31), "reported_standalone")]
        r = _qualify_calendar(q_specs, {2023: date(2023, 1, 1), 2024: date(2024, 1, 1)})
        assert r.status is QualificationStatus.QUALIFIED

    def test_valid_non_calendar_fiscal_year(self):
        q_specs = [(2023, 1, date(2023, 2, 1), date(2023, 4, 30), "reported_standalone"),
                   (2023, 2, date(2023, 5, 1), date(2023, 7, 31), "ytd_difference"),
                   (2023, 3, date(2023, 8, 1), date(2023, 10, 31), "ytd_difference"),
                   (2023, 4, date(2023, 11, 1), date(2024, 1, 31), "annual_minus_ytd")]
        r = _qualify_calendar(q_specs, {2023: date(2023, 2, 1)})
        assert r.status is QualificationStatus.QUALIFIED

    def test_valid_52_week_fiscal_year(self):
        q_specs = [(2023, 1, date(2023, 1, 1), date(2023, 4, 1), "reported_standalone"),
                   (2023, 2, date(2023, 4, 2), date(2023, 7, 1), "ytd_difference"),
                   (2023, 3, date(2023, 7, 2), date(2023, 9, 30), "ytd_difference"),
                   (2023, 4, date(2023, 10, 1), date(2023, 12, 30), "annual_minus_ytd")]
        r = _qualify_calendar(q_specs, {2023: date(2023, 1, 1)})
        assert r.status is QualificationStatus.QUALIFIED

    def test_valid_53_week_fiscal_year(self):
        q_specs = [(2023, 1, date(2023, 1, 1), date(2023, 4, 8), "reported_standalone"),
                   (2023, 2, date(2023, 4, 9), date(2023, 7, 8), "ytd_difference"),
                   (2023, 3, date(2023, 7, 9), date(2023, 10, 7), "ytd_difference"),
                   (2023, 4, date(2023, 10, 8), date(2024, 1, 6), "annual_minus_ytd")]
        r = _qualify_calendar(q_specs, {2023: date(2023, 1, 1)})
        assert r.status is QualificationStatus.QUALIFIED

    def test_valid_exact_371_day_fiscal_year(self):
        fy_start, fy_end = date(2023, 1, 1), date(2024, 1, 7)
        assert (fy_end - fy_start).days == 371  # exact 371-day annual period
        q_specs = [(2023, 1, date(2023, 1, 1), date(2023, 4, 9), "reported_standalone"),
                   (2023, 2, date(2023, 4, 10), date(2023, 7, 16), "ytd_difference"),
                   (2023, 3, date(2023, 7, 17), date(2023, 10, 22), "ytd_difference"),
                   (2023, 4, date(2023, 10, 23), date(2024, 1, 7), "annual_minus_ytd")]
        r = _qualify_calendar(q_specs, {2023: fy_start})
        assert r.status is QualificationStatus.QUALIFIED

    def test_q1_normalized_value_mismatch(self):
        r = _direct_qualify(lambda c: _repl_q(c, 0, value=c.quarters[0].value + 1.0))
        assert r.status is QualificationStatus.REJECTED
        assert r.reason_codes == ("EBIT_Q1_NORMALIZED_QUARTER_VALUE_MISMATCH",)

    def test_q2_normalized_value_mismatch(self):
        r = _direct_qualify(lambda c: _repl_q(c, 1, value=c.quarters[1].value + 1.0))
        assert r.status is QualificationStatus.REJECTED
        assert r.reason_codes == ("EBIT_Q2_NORMALIZED_QUARTER_VALUE_MISMATCH",)

    def test_q3_normalized_value_mismatch(self):
        r = _direct_qualify(lambda c: _repl_q(c, 2, value=c.quarters[2].value + 1.0))
        assert r.status is QualificationStatus.REJECTED
        assert r.reason_codes == ("EBIT_Q3_NORMALIZED_QUARTER_VALUE_MISMATCH",)

    def test_q4_normalized_value_mismatch(self):
        r = _direct_qualify(lambda c: _repl_q(c, 3, value=c.quarters[3].value + 1.0))
        assert r.status is QualificationStatus.REJECTED
        assert r.reason_codes == ("EBIT_Q4_NORMALIZED_QUARTER_VALUE_MISMATCH",)
