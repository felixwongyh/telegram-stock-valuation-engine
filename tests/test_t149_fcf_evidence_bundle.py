"""T149 — immutable FCF evidence bundle tests (synthetic fixtures; not production evidence)."""
from __future__ import annotations

import dataclasses
from datetime import date, datetime, timedelta, timezone

import pytest

from analysis.fcf_composer import FCFResult
from analysis.fcf_evidence_bundle import (
    ComponentInput,
    NWCInput,
    build_fcf_evidence_bundle,
)
from analysis.nwc_derivation import NWCResult
from analysis.quarterly_fact_normalizer import NormalizedQuarter
from analysis.ttm_composer import TTMAggregate
from data.filing_facts import FilingFactObservation, SecProvenance

_UTC = timezone.utc
_CIK = "320193"
_PS = date(2023, 9, 30)
_PE = date(2024, 9, 28)
_AS_OF = datetime(2024, 11, 1, tzinfo=_UTC)
_ACC = ("acc-3m", "acc-6m", "acc-9m", "acc-annual")
_FQS = ((2024, 1), (2024, 2), (2024, 3), (2024, 4))
_END = {1: date(2023, 12, 30), 2: date(2024, 3, 30), 3: date(2024, 6, 29), 4: _PE}
_ACC_BY_Q = {1: "acc-3m", 2: "acc-6m", 3: "acc-9m", 4: "acc-annual"}


def _raw(concept, value, *, cik=_CIK, unit="USD", pe=_PE, acc="acc-x", avail=None, period_start=None):
    prov = SecProvenance(
        cik=cik, accession_number=acc, form="10-K", filed=pe, period_end=pe,
        concept=concept, unit=unit, source_evidence_id="syn", source_sha256="deadbeef", period_start=period_start,
    )
    return FilingFactObservation(provenance=prov, value=value, availability=avail or datetime(pe.year, pe.month, pe.day, tzinfo=_UTC))


def _quarter(concept, fy, fq, value, method, *, fy_start=_PS, ends=_END):
    ps = fy_start if fq == 1 else ends[fq - 1] + timedelta(days=1)
    return NormalizedQuarter(
        cik=_CIK, fiscal_year=fy, fiscal_quarter=fq, period_start=ps, period_end=ends[fq],
        value=value, concept=concept, unit="USD", calculation_method=method,
        source_accessions=("qacc",), availability=datetime(ends[fq].year, ends[fq].month, ends[fq].day, tzinfo=_UTC), derived=fq > 1,
    )


_METHOD = {1: "reported_standalone", 2: "ytd_difference", 3: "ytd_difference", 4: "annual_minus_ytd"}
_FRAC = {1: 0.2, 2: 0.5, 3: 0.75, 4: 1.0}


def _component(concept, value, *, fqs=_FQS, ends=None):
    ends = ends or _END
    raws = tuple(_raw(concept, value * _FRAC[fq], pe=ends[fq], acc=_ACC_BY_Q[fq], period_start=_PS) for _, fq in fqs)
    quarters = []
    prev_frac = 0.0
    for fy, fq in fqs:
        quarters.append(_quarter(concept, fy, fq, value * (_FRAC[fq] - prev_frac), _METHOD[fq]))
        prev_frac = _FRAC[fq]
    ttm = TTMAggregate(cik=_CIK, concept=concept, unit="USD", period_start=_PS, period_end=ends[fqs[-1][1]], value=value,
                       fiscal_quarters=tuple(fqs), source_accessions=_ACC,
                       availability=datetime(_PE.year, _PE.month, _PE.day, tzinfo=_UTC),
                       aggregation_method="sum_four_consecutive_quarters", derived=True, derived_quarters=())
    return ComponentInput(ttm=ttm, quarters=tuple(quarters), raw_observations=raws)


def _nwc_input(*, delta=50.0, cur_end=_PE, prev_end=None, cik=_CIK, cur_pe=_PE, prev_pe=None, obs=True):
    prev_end = prev_end if prev_end is not None else _PS - timedelta(days=1)
    cur = (_raw("AccountsReceivableNetCurrent", 1050.0, pe=cur_pe, acc="nwc-cur"),) if obs else ()
    prev = (_raw("AccountsReceivableNetCurrent", 1000.0, pe=(prev_pe if prev_pe is not None else prev_end), acc="nwc-prev"),) if obs else ()
    res = NWCResult(ok=True, current_nwc=1050.0, previous_nwc=1000.0, delta_nwc=delta, current_period_end=cur_end,
                    previous_period_end=prev_end, currency="USD", unit="USD", source_accessions=("nwc-cur", "nwc-prev"),
                    availability=datetime(_PE.year, _PE.month, _PE.day, tzinfo=_UTC), derived=True)
    return NWCInput(result=res, current_observations=cur, previous_observations=prev)


def _fcf(**over):
    base = dict(ok=True, ebit=1000.0, depreciation_amortization=200.0, capital_expenditure=150.0,
                tax_expense=210.0, pretax_income=1000.0, delta_nwc=50.0, cik=_CIK, period_start=_PS,
                period_end=_PE, currency="USD", unit="USD", source_accessions=_ACC,
                availability=datetime(_PE.year, _PE.month, _PE.day, tzinfo=_UTC))
    base.update(over)
    return FCFResult(**base)


def _components(**over):
    base = {
        "EBIT": _component("OperatingIncomeLoss", 1000.0),
        "D_AND_A": _component("DepreciationDepletionAndAmortization", 200.0),
        "CAPEX": _component("PaymentsToAcquirePropertyPlantAndEquipment", 150.0),
        "INCOME_TAX": _component("IncomeTaxExpenseBenefit", 210.0),
        "PRETAX": _component("IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest", 1000.0),
    }
    base.update(over)
    return base


def _build(**over):
    kw = dict(fcf=_fcf(), components=_components(), nwc=_nwc_input(), as_of=_AS_OF)
    kw.update(over)
    return build_fcf_evidence_bundle(**kw)


class TestValid:
    def test_valid_bundle(self):
        r = _build()
        assert r.ok is True and r.reasons == ()
        b = r.bundle
        assert b.cik == _CIK and b.period_start == _PS and b.period_end == _PE
        assert [c.name for c in b.components] == ["EBIT", "D_AND_A", "CAPEX", "INCOME_TAX", "PRETAX"]
        assert all(len(c.raw_observations) == 4 for c in b.components)

    def test_derivation_distinguishes_reported_vs_derived(self):
        b = _build().bundle
        ebit = b.components[0]
        assert ebit.derivation == ("reported_standalone", "ytd_difference", "ytd_difference", "annual_minus_ytd")

    def test_nwc_snapshots_preserved(self):
        b = _build().bundle
        assert b.nwc.current.period_end == _PE
        assert b.nwc.previous.period_end == _PS - timedelta(days=1)
        assert len(b.nwc.current.observations) == 1 and len(b.nwc.previous.observations) == 1

    def test_no_synthetic_creation(self):
        comps = _components()
        b = _build(components=comps).bundle
        assert b.components[0].raw_observations[0] is comps["EBIT"].raw_observations[0]

    def test_immutability(self):
        b = _build().bundle
        with pytest.raises(dataclasses.FrozenInstanceError):
            b.cik = "x"  # type: ignore[misc]

    def test_no_trust_minted(self):
        b = _build().bundle
        for a in ("attestation", "signature", "qualification", "solved"):
            assert not hasattr(b, a)


class TestComponentRefusals:
    def test_missing_component(self):
        r = _build(components=_components(EBIT=None))
        assert r.ok is False and r.reasons == ("MISSING_EBIT",)

    def test_missing_quarter(self):
        bad = _component("OperatingIncomeLoss", 1000.0)
        bad = ComponentInput(ttm=bad.ttm, quarters=bad.quarters[:3], raw_observations=bad.raw_observations)
        r = _build(components=_components(EBIT=bad))
        assert r.ok is False and r.reasons == ("EBIT_QUARTER_COUNT",)

    def test_wrong_cik(self):
        bad = _component("OperatingIncomeLoss", 1000.0)
        bad = dataclasses.replace(bad, ttm=dataclasses.replace(bad.ttm, cik="999"))
        r = _build(components=_components(EBIT=bad))
        assert r.ok is False and r.reasons == ("EBIT_CIK_MISMATCH",)

    def test_wrong_concept(self):
        bad = _component("OperatingIncomeLoss", 1000.0)
        bad = dataclasses.replace(bad, raw_observations=tuple(
            dataclasses.replace(o, provenance=dataclasses.replace(o.provenance, concept="WrongConcept"))
            for o in bad.raw_observations))
        r = _build(components=_components(EBIT=bad))
        assert r.ok is False and r.reasons == ("EBIT_RAW_CONCEPT_MISMATCH",)

    def test_wrong_unit(self):
        bad = _component("OperatingIncomeLoss", 1000.0)
        bad = dataclasses.replace(bad, ttm=dataclasses.replace(bad.ttm, unit="EUR"))
        r = _build(components=_components(EBIT=bad))
        assert r.ok is False and r.reasons == ("EBIT_UNIT_MISMATCH",)

    def test_wrong_ttm_period(self):
        bad = _component("OperatingIncomeLoss", 1000.0)
        bad = dataclasses.replace(bad, ttm=dataclasses.replace(bad.ttm, period_end=date(2024, 6, 29)))
        r = _build(components=_components(EBIT=bad))
        assert r.ok is False and r.reasons == ("EBIT_PERIOD_MISMATCH",)

    def test_missing_raw_observation(self):
        bad = _component("OperatingIncomeLoss", 1000.0)
        bad = dataclasses.replace(bad, raw_observations=())
        r = _build(components=_components(EBIT=bad))
        assert r.ok is False and r.reasons == ("MISSING_EBIT_RAW",)

    def test_incorrect_accession(self):
        bad = _component("OperatingIncomeLoss", 1000.0)
        bad = dataclasses.replace(bad, raw_observations=tuple(
            dataclasses.replace(o, provenance=dataclasses.replace(o.provenance, accession_number="nope"))
            for o in bad.raw_observations))
        r = _build(components=_components(EBIT=bad))
        assert r.ok is False and r.reasons == ("EBIT_ACCESSION_NOT_LINKED",)

    def test_future_availability(self):
        bad = _component("OperatingIncomeLoss", 1000.0)
        bad = dataclasses.replace(bad, raw_observations=tuple(
            dataclasses.replace(o, availability=datetime(2024, 12, 15, tzinfo=_UTC))
            for o in bad.raw_observations))
        r = _build(components=_components(EBIT=bad))
        assert r.ok is False and r.reasons == ("EBIT_RAW_AVAILABILITY",)

    def test_fcf_value_mismatch(self):
        r = _build(fcf=_fcf(ebit=1111.0))
        assert r.ok is False and r.reasons == ("EBIT_FCF_VALUE_MISMATCH",)


class TestNWCRefusals:
    def test_current_snapshot_mismatch(self):
        r = _build(nwc=_nwc_input(cur_end=date(2024, 6, 29)))
        assert r.ok is False and r.reasons == ("NWC_CURRENT_PERIOD_MISMATCH",)

    def test_previous_snapshot_mismatch(self):
        r = _build(nwc=_nwc_input(prev_end=date(2024, 6, 29)))
        assert r.ok is False and r.reasons == ("NWC_PREVIOUS_PERIOD_MISMATCH",)

    def test_missing_nwc_evidence(self):
        r = _build(nwc=_nwc_input(obs=False))
        assert r.ok is False and r.reasons == ("MISSING_NWC_CURRENT_EVIDENCE",)

    def test_nwc_delta_mismatch(self):
        r = _build(fcf=_fcf(delta_nwc=999.0))
        assert r.ok is False and r.reasons == ("NWC_DELTA_MISMATCH",)


def _ebit(raw_idx=None, q_idx=None, methods=None, drop_raw=None, dup_raw=None, ps_idx=None, q_ps=None, stub=None):
    c = _component("OperatingIncomeLoss", 1000.0)
    raws = list(c.raw_observations)
    if raw_idx:
        for i, v in raw_idx.items():
            raws[i] = dataclasses.replace(raws[i], value=v)
    if ps_idx:
        for i, ps in ps_idx.items():
            raws[i] = dataclasses.replace(raws[i], provenance=dataclasses.replace(raws[i].provenance, period_start=ps))
    if drop_raw is not None:
        raws.pop(drop_raw)
    if dup_raw is not None:
        raws.append(raws[dup_raw])
    if stub is not None:
        raws.append(stub)
    qs = list(c.quarters)
    for i in (q_idx or {}):
        qs[i] = dataclasses.replace(qs[i], value=q_idx[i])
    for i in (methods or {}):
        qs[i] = dataclasses.replace(qs[i], calculation_method=methods[i])
    for i in (q_ps or {}):
        qs[i] = dataclasses.replace(qs[i], period_start=q_ps[i])
    return dataclasses.replace(c, raw_observations=tuple(raws), quarters=tuple(qs))


class TestT150ALineage:
    def test_q_relationships(self):
        b = _build().bundle
        ebit = b.components[0]
        assert [o.provenance.period_end for o in ebit.raw_observations] == [_END[1], _END[2], _END[3], _END[4]]
        assert [q.value for q in ebit.quarters] == [200.0, 300.0, 250.0, 250.0]

    def test_q1_arithmetic_mismatch(self):
        r = _build(components=_components(EBIT=_ebit(q_idx={0: 999.0})))
        assert r.reasons == ("EBIT_Q1_ARITHMETIC_MISMATCH",)

    def test_q2_arithmetic_mismatch(self):
        r = _build(components=_components(EBIT=_ebit(raw_idx={1: 900.0})))
        assert r.reasons == ("EBIT_Q2_ARITHMETIC_MISMATCH",)

    def test_q3_arithmetic_mismatch(self):
        r = _build(components=_components(EBIT=_ebit(raw_idx={2: 900.0})))
        assert r.reasons == ("EBIT_Q3_ARITHMETIC_MISMATCH",)

    def test_q4_arithmetic_mismatch(self):
        r = _build(components=_components(EBIT=_ebit(raw_idx={3: 900.0})))
        assert r.reasons == ("EBIT_Q4_ARITHMETIC_MISMATCH",)

    def test_method_mismatch(self):
        r = _build(components=_components(EBIT=_ebit(methods={1: "reported_standalone"})))
        assert r.reasons == ("EBIT_Q2_METHOD_MISMATCH",)

    def test_missing_source(self):
        r = _build(components=_components(EBIT=_ebit(drop_raw=1)))
        assert r.reasons == ("EBIT_Q2_MISSING_SOURCE",)

    def test_duplicate_source_period(self):
        r = _build(components=_components(EBIT=_ebit(dup_raw=1)))
        assert r.reasons == ("EBIT_DUPLICATE_SOURCE_PERIOD",)


_CEND = {2: date(2025, 3, 29), 3: date(2025, 6, 28), 4: date(2025, 9, 27), 1: date(2025, 12, 27)}
_CQ1END = date(2024, 12, 28)
_CACC = ("acc-3m", "acc-6m", "acc-9m", "acc-annual", "acc-3m2")
_FYASTART = date(2024, 9, 28)
_FYBSTART = date(2025, 9, 28)


def _crossfy(concept, value):
    v = value / 1000.0
    raws = (
        _raw(concept, 100 * v, pe=_CQ1END, acc="acc-3m", period_start=_FYASTART),
        _raw(concept, 400 * v, pe=_CEND[2], acc="acc-6m", period_start=_FYASTART),
        _raw(concept, 650 * v, pe=_CEND[3], acc="acc-9m", period_start=_FYASTART),
        _raw(concept, 1000 * v, pe=_CEND[4], acc="acc-annual", period_start=_FYASTART),
        _raw(concept, 100 * v, pe=_CEND[1], acc="acc-3m2", period_start=_FYBSTART),
    )
    fqs = ((2025, 2), (2025, 3), (2025, 4), (2026, 1))
    specs = ((2025, 2, _CQ1END + timedelta(days=1), _CEND[2], 300 * v, "ytd_difference"),
             (2025, 3, _CEND[2] + timedelta(days=1), _CEND[3], 250 * v, "ytd_difference"),
             (2025, 4, _CEND[3] + timedelta(days=1), _CEND[4], 350 * v, "annual_minus_ytd"),
             (2026, 1, _FYBSTART, _CEND[1], 100 * v, "reported_standalone"))
    quarters = tuple(
        NormalizedQuarter(cik=_CIK, fiscal_year=fy, fiscal_quarter=fq, period_start=ps, period_end=pe,
                          value=val, concept=concept, unit="USD", calculation_method=m,
                          source_accessions=("qacc",), availability=datetime(pe.year, pe.month, pe.day, tzinfo=_UTC),
                          derived=fq != 2)
        for fy, fq, ps, pe, val, m in specs
    )
    ttm = TTMAggregate(cik=_CIK, concept=concept, unit="USD", period_start=_CQ1END + timedelta(days=1), period_end=_CEND[1],
                       value=value, fiscal_quarters=fqs, source_accessions=_CACC,
                       availability=datetime(2026, 1, 15, tzinfo=_UTC), aggregation_method="sum_four_consecutive_quarters",
                       derived=True, derived_quarters=())
    return ComponentInput(ttm=ttm, quarters=quarters, raw_observations=raws)


def _crossfy_build(ebit=None):
    comps = {
        "EBIT": ebit or _crossfy("OperatingIncomeLoss", 1000.0),
        "D_AND_A": _crossfy("DepreciationDepletionAndAmortization", 200.0),
        "CAPEX": _crossfy("PaymentsToAcquirePropertyPlantAndEquipment", 150.0),
        "INCOME_TAX": _crossfy("IncomeTaxExpenseBenefit", 210.0),
        "PRETAX": _crossfy("IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest", 1000.0),
    }
    ps = _CQ1END + timedelta(days=1)
    nwc = NWCInput(
        result=NWCResult(ok=True, current_nwc=1050.0, previous_nwc=1000.0, delta_nwc=50.0, current_period_end=_CEND[1],
                         previous_period_end=_CQ1END, currency="USD", unit="USD", source_accessions=("nwc-cur", "nwc-prev"),
                         availability=datetime(2026, 1, 15, tzinfo=_UTC), derived=True),
        current_observations=(_raw("AccountsReceivableNetCurrent", 1050.0, pe=_CEND[1], acc="nwc-cur"),),
        previous_observations=(_raw("AccountsReceivableNetCurrent", 1000.0, pe=_CQ1END, acc="nwc-prev"),),
    )
    fcf = _fcf(period_start=ps, period_end=_CEND[1], availability=datetime(2026, 1, 15, tzinfo=_UTC))
    return build_fcf_evidence_bundle(fcf=fcf, components=comps, nwc=nwc, as_of=datetime(2026, 2, 1, tzinfo=_UTC))


def test_cross_fiscal_year_ttm():
    r = _crossfy_build()
    assert r.ok is True and r.reasons == ()
    assert r.bundle.period_end == _CEND[1]
    assert r.bundle.components[0].quarters[3].fiscal_year == 2026


def _crossfy_mutate(ps_end, new_ps):
    c = _crossfy("OperatingIncomeLoss", 1000.0)
    raws = tuple(
        dataclasses.replace(o, provenance=dataclasses.replace(o.provenance, period_start=new_ps))
        if o.provenance.period_end == ps_end else o
        for o in c.raw_observations
    )
    return dataclasses.replace(c, raw_observations=raws)


class TestT150C:
    """T150C — false-accept repair: period_start validation + exact prior pairing."""

    def test_p1_q1_period_start(self):
        r = _build(components=_components(EBIT=_ebit(ps_idx={0: date(2023, 10, 15)})))
        assert r.reasons == ("EBIT_Q1_PERIOD_START_MISMATCH",)

    def test_p1b_q2_period_start(self):
        r = _build(components=_components(EBIT=_ebit(ps_idx={1: date(2023, 12, 1)})))
        assert r.reasons == ("EBIT_Q2_PERIOD_START_MISMATCH",)

    def test_p2c_intervening_stub(self):
        stub = _raw("OperatingIncomeLoss", 200.0, pe=date(2024, 2, 15), acc="acc-6m", period_start=_PS)
        r = _build(components=_components(EBIT=_ebit(stub=stub)))
        assert r.reasons == ("EBIT_UNRELATED_SOURCE",)

    def test_wrong_duration(self):
        r = _build(components=_components(EBIT=_ebit(ps_idx={0: date(2023, 1, 1)}, q_ps={0: date(2023, 1, 1)})))
        assert r.reasons == ("EBIT_Q1_DURATION_MISMATCH",)

    def test_wrong_q3_prior(self):
        r = _build(components=_components(EBIT=_ebit(ps_idx={2: date(2024, 1, 1)})))
        assert r.reasons == ("EBIT_Q3_PERIOD_START_MISMATCH",)

    def test_wrong_q4_pairing(self):
        r = _build(components=_components(EBIT=_ebit(ps_idx={3: date(2024, 1, 1)})))
        assert r.reasons == ("EBIT_Q4_PERIOD_START_MISMATCH",)

    def test_crossfy_wrong_prior_fy(self):
        # 3M prior for Q2 carries next-FY start → period_start mismatch.
        r = _crossfy_build(ebit=_crossfy_mutate(_CQ1END, _FYBSTART))
        assert r.reasons == ("EBIT_Q2_PERIOD_START_MISMATCH",)

    def test_crossfy_intervening(self):
        c = _crossfy("OperatingIncomeLoss", 1000.0)
        stub = _raw("OperatingIncomeLoss", 100.0, pe=date(2025, 1, 15), acc="acc-6m", period_start=_FYASTART)
        r = _crossfy_build(ebit=dataclasses.replace(c, raw_observations=c.raw_observations + (stub,)))
        assert r.reasons == ("EBIT_UNRELATED_SOURCE",)

    def test_valid_still_accepted(self):
        assert _build().ok is True and _crossfy_build().ok is True
