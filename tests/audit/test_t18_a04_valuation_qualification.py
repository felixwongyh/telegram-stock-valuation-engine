"""tests/audit/test_t18_a04_valuation_qualification.py

T18-A04 — Temporal Guard & Evidence Qualification Integration: adversarial suite.

These tests exercise the *real* public path — ``ReverseDCFModel.calculate`` with a
``qualification_context`` and ``analysis.valuation_qualification`` — not isolated
helpers. They are offline and deterministic (no network): evidence objects are
constructed directly from the real M2/M3 dataclasses, exactly as the A03 e2e probe
does, and the M2/M3/M4 code is invoked for real.

Group map (directive §9):
  A valid inputs           B missing evidence        C forged evidence
  D temporal attacks       E conflicting evidence    F fallback attacks
  G derived contamination  H SOLVED isolation
Plus M — mutation-kill assertions (a defect injected at the boundary must be caught).
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone, tzinfo
from types import SimpleNamespace

import pytest

from analysis.evidence_context_builder import (
    build_qualification_context,
    context_provenance_digest,
)
from analysis.valuation_qualification import (
    QualificationStatus,
    ValuationEvidenceContext,
    qualify_derived_fcf,
    qualify_fact,
    qualify_valuation_inputs,
)
from config import SolverStatus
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

# ---------------------------------------------------------------------------
# Evidence construction (real M2/M3 objects; synthetic values, offline)
# ---------------------------------------------------------------------------

ACC = "0000320193-24-000006"
SHA = "a" * 64
NS = "http://fasb.org/us-gaap/2023"
FILED = date(2024, 2, 15)
PERIOD_END = date(2023, 12, 31)
# A cutoff comfortably after the conservative availability floor.
CUTOFF = datetime(2024, 6, 1, tzinfo=timezone.utc)
FLOOR = availability_for(FILED)
assert FLOOR is not None, "availability floor must resolve offline"


def _prov(concept: str = "Revenues") -> SecProvenance:
    return SecProvenance(
        cik="0000320193",
        accession_number=ACC,
        form="10-K",
        filed=FILED,
        period_end=PERIOD_END,
        concept=concept,
        unit="USD",
        source_evidence_id="e",
        source_sha256=SHA,
        taxonomy="us-gaap",
    )


def _obs(
    availability,
    *,
    concept: str = "Revenues",
    value: float = 383_285_000_000.0,
    filed: date = FILED,
    period_end: date = PERIOD_END,
    accession: str = ACC,
) -> FilingFactObservation:
    prov = SecProvenance(
        cik="0000320193",
        accession_number=accession,
        form="10-K",
        filed=filed,
        period_end=period_end,
        concept=concept,
        unit="USD",
        source_evidence_id="e",
        source_sha256=SHA,
        taxonomy="us-gaap",
    )
    return FilingFactObservation(
        provenance=prov,
        value=value,
        availability=availability,
        availability_policy=FilingAvailabilityPolicy.CONSERVATIVE_NEXT_UTC_DAY,
    )


def _ident(qname: str) -> ConceptIdentity:
    return ConceptIdentity(
        qname=qname, namespace=NS, taxonomy="us-gaap",
        taxonomy_version="2023", source_evidence_id="sec:cf:0000320193",
        source_sha256=SHA,
    )


def _cdef(qname: str, *, unit: str = "USD") -> ConceptDefinition:
    return ConceptDefinition(
        qname=qname, namespace=NS, taxonomy="us-gaap",
        taxonomy_version="2023", period_type="duration", balance="credit",
        data_type="monetaryItemType", unit=unit,
    )


def _rule(qname: str, target: str | None = None, rid: str = "r") -> MappingRule:
    return MappingRule(
        rule_id=rid, version="1.0.0", source_qname=qname,
        target_qname=target or qname, taxonomy="us-gaap",
        taxonomy_version="2023",
    )


def _mapping(qname: str, target: str | None = None):
    return resolve_concept(
        MappingEvidence(
            source_identity=_ident(qname),
            source_definition=_cdef(qname),
            target_candidates=(_cdef(target or qname),),
            rules=(_rule(qname, target),),
        )
    )


def _mapping_ambiguous(qname: str):
    t1 = "us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax"
    t2 = "us-gaap:Revenues"
    return resolve_concept(
        MappingEvidence(
            source_identity=_ident(qname),
            source_definition=_cdef(qname),
            target_candidates=(_cdef(t1), _cdef(t2)),
            rules=(_rule(qname, t1, "r1"), _rule(qname, t2, "r2")),
        )
    )


def _good_revenue():
    return _obs(FLOOR), _mapping("us-gaap:Revenues")


def _good_shares():
    return (
        _obs(FLOOR, concept="EntityCommonStockSharesOutstanding", value=15_200_000_000.0),
        _mapping("us-gaap:EntityCommonStockSharesOutstanding"),
    )


def _good_fcf_sources():
    ocf = _obs(FLOOR, concept="NetCashProvidedByUsedInOperatingActivities", value=110_543_000_000.0)
    capex = _obs(FLOOR, concept="PaymentsToAcquirePropertyPlantAndEquipment", value=-11_084_000_000.0)
    maps = {
        "operating_cash_flow": _mapping("us-gaap:NetCashProvidedByUsedInOperatingActivities"),
        "capex": _mapping("us-gaap:PaymentsToAcquirePropertyPlantAndEquipment"),
    }
    return {"operating_cash_flow": ocf, "capex": capex}, maps


def _material_facts(data):
    """T37 R-1: SEC facts for the material metrics the projection consumes.

    Values are taken from the same ``data`` snapshot the context binds, so a
    genuinely-qualified positive control reconciles; a post-hoc mutation of the
    data breaks both the digest and this reconciliation.
    """
    ttm = data.ttm
    raw_period = getattr(ttm, "period_end", None)
    try:
        period_end = date.fromisoformat(str(raw_period)[:10]) if raw_period else PERIOD_END
    except ValueError:
        period_end = PERIOD_END
    specs = {
        "operating_income": ("OperatingIncomeLoss", getattr(ttm, "operating_income", None)),
        "depreciation_amortization": (
            "DepreciationDepletionAndAmortization",
            getattr(ttm, "depreciation_amortization", None),
        ),
        "income_tax": ("IncomeTaxExpenseBenefit", getattr(ttm, "income_tax", None)),
    }
    facts, mappings = {}, {}
    for name, (concept, value) in specs.items():
        if value is None:
            continue
        facts[name] = _obs(FLOOR, concept=concept, value=float(value), period_end=period_end)
        mappings[name] = _mapping(f"us-gaap:{concept}")
    return facts, mappings


_ANNUAL_CONCEPTS = {
    "revenue": "Revenues",
    "operating_income": "OperatingIncomeLoss",
    "depreciation_amortization": "DepreciationDepletionAndAmortization",
    "income_tax": "IncomeTaxExpenseBenefit",
    "capex": "PaymentsToAcquirePropertyPlantAndEquipment",
    "change_in_nwc": "IncreaseDecreaseInOperatingCapital",
}


def _annual_facts(data):
    """T39 A-1: annual SEC facts matching the annual history the forecast reads.

    Each fiscal period gets its own accession (as real 10-Ks do), so the source
    records and provenance digest are period-specific.
    """
    facts = {}
    for i, stmt in enumerate((getattr(data, "annual_income", None) or [])[:5]):
        raw_pe = getattr(stmt, "period_end", None)
        if not raw_pe:
            continue
        try:
            pe = date.fromisoformat(str(raw_pe)[:10])
        except ValueError:
            continue
        accession = f"0000320193-{24 - i:02d}-0000{i:02d}"
        for metric, concept in _ANNUAL_CONCEPTS.items():
            value = getattr(stmt, metric, None)
            if value is None:
                continue
            facts[f"annual:{metric}:{pe.isoformat()}"] = _obs(
                FLOOR,
                concept=concept,
                value=float(value),
                period_end=pe,
                filed=FILED,
                accession=accession,
            )
    return facts


_BALANCE_SHEET_CONCEPTS = {
    "short_term_borrowings": "ShortTermBorrowings",
    "current_portion_long_term_debt": "LongTermDebtCurrent",
    "long_term_debt": "LongTermDebtNoncurrent",
    "cash_and_equivalents": "CashAndCashEquivalentsAtCarryingValue",
}


def _balance_sheet_facts(data):
    """T41 RA-1: SEC balance-sheet facts backing the EV->equity bridge inputs.

    Debt components are derived from ``market.total_debt`` (so their sum equals
    it exactly) and cash from ``market.cash_and_equivalents``. Tests that want to
    simulate a *consistent* pre-context provider mutation pass the original
    facts explicitly while the market values are mutated.
    """
    market = getattr(data, "market", None)
    total_debt = float(getattr(market, "total_debt", 0.0) or 0.0)
    cash = float(getattr(market, "cash_and_equivalents", 0.0) or 0.0)
    st = round(total_debt * 0.10, 2)
    cp = round(total_debt * 0.05, 2)
    lt = total_debt - st - cp
    values = {
        "short_term_borrowings": st,
        "current_portion_long_term_debt": cp,
        "long_term_debt": lt,
        "cash_and_equivalents": cash,
    }
    facts = {}
    for metric, concept in _BALANCE_SHEET_CONCEPTS.items():
        facts[f"balance_sheet:{metric}"] = _obs(
            FLOOR, concept=concept, value=values[metric], period_end=PERIOD_END,
        )
    return facts


def _build_source_records(facts, derived):
    records = {}
    observations = list(facts.values())
    for group in derived.values():
        if isinstance(group, dict):
            observations.extend(group.values())
    for obs in observations:
        prov = getattr(obs, "provenance", None)
        accession = str(getattr(prov, "accession_number", "") or "")
        if not accession:
            continue
        records[accession] = {
            "cik": getattr(prov, "cik", None),
            "period_end": getattr(prov, "period_end", None),
            "filed": getattr(prov, "filed", None),
            "source_sha256": getattr(prov, "source_sha256", None),
            "unit": getattr(prov, "unit", None),
        }
    return records


def _context(*, revenue=None, shares=None, fcf=None, cutoff=CUTOFF, data=None, annual_facts=None, balance_sheet_facts=None):
    rev_obs, rev_map = revenue or _good_revenue()
    sh_obs, sh_map = shares or _good_shares()
    if fcf is None:
        fcf = _good_fcf_sources()
    fcf_obs, fcf_maps = fcf
    basis = data if data is not None else _model_data()
    mat_facts, mat_maps = _material_facts(basis)
    if annual_facts is None:
        annual_facts = _annual_facts(basis)
    if balance_sheet_facts is None:
        balance_sheet_facts = _balance_sheet_facts(basis)
    facts = {
        "revenue": rev_obs,
        "shares_outstanding": sh_obs,
        **mat_facts,
        **annual_facts,
        **balance_sheet_facts,
    }
    derived = {"free_cash_flow": fcf_obs}
    ctx = ValuationEvidenceContext(
        cutoff=cutoff,
        facts=facts,
        mappings={
            "revenue": rev_map,
            "shares_outstanding": sh_map,
            **mat_maps,
        },
        derived=derived,
        derived_mappings={"free_cash_flow": fcf_maps},
        ticker="AAPL",
        security_identifier="AAPL",
        share_basis="ttm",
        share_concept="EntityCommonStockSharesOutstanding",
        currency="USD",
        source_records=_build_source_records(facts, derived),
    )
    object.__setattr__(ctx, "provenance_digest", context_provenance_digest(ctx))
    # T35: the context is bound to the exact data snapshot the model consumes.
    # The fixture's positive data is the default synthetic snapshot; tests that
    # deliberately use a different statement set must build a matching context.
    from analysis.valuation_input_identity import valuation_data_fingerprint

    object.__setattr__(
        ctx,
        "valuation_input_digest",
        valuation_data_fingerprint(basis, valuation_cutoff=cutoff),
    )
    from tests.support.t33_provenance import issue_context_attestation
    object.__setattr__(ctx, "provenance_attestation", issue_context_attestation(ctx))
    return ctx


# ---------------------------------------------------------------------------
# Model fixture: a FinancialData whose TTM matches the qualified values, so the
# "value binding" check passes for a genuinely-qualified context.
# ---------------------------------------------------------------------------

_QUARTER_ENDS = ("2023-03-31", "2023-06-30", "2023-09-30", "2023-12-31")
_QUARTER_SUMMED = (
    "revenue", "gross_profit", "operating_income", "ebit", "ebitda", "net_income",
    "depreciation_amortization", "capex", "operating_cash_flow", "free_cash_flow",
    "interest_expense", "income_tax", "stock_based_compensation",
)


def _model_data(revenue=383_285_000_000.0, shares=15_200_000_000.0):
    from config import DataSource
    from data import DataValidator, FinancialNormalizer, SyntheticDataProvider
    from data.models import FinancialStatement

    data = SyntheticDataProvider().get_financial_data("AAPL")
    data = FinancialNormalizer.normalize_all(data)
    data = DataValidator.validate(data)
    # T362 / F-4: a demo-shaped record (annual clone, no quarterly rows) can
    # never reach SOLVED any more, so the "real model execution" fixture is
    # production-shaped: a declared production source and the four quarterly
    # rows the TTM is summed from. The values still sum to the qualified
    # evidence figures, so a valid context binds exactly as before.
    data.source = DataSource.YAHOO_FINANCE
    quarters = []
    for end in _QUARTER_ENDS:
        stmt = FinancialStatement(
            period_end=end, period_type="quarterly",
            currency=data.ttm.currency, shares_outstanding=shares,
        )
        for name in _QUARTER_SUMMED:
            value = getattr(data.ttm, name, None)
            setattr(stmt, name, None if value is None else float(value) / 4.0)
        stmt.revenue = revenue / 4.0
        quarters.append(stmt)
    data.quarterly_income = quarters
    data.ttm = FinancialNormalizer.compute_ttm_from_quarters(quarters)
    # Align TTM to the qualified evidence values so a valid context binds.
    data.ttm.revenue = revenue
    data.ttm.shares_outstanding = shares
    data.ttm.period_end = PERIOD_END.isoformat()
    data.ttm.currency = "USD"
    data.market.currency = "USD"
    data.market.as_of = CUTOFF
    # T372: the quote time is provider-supplied, so the fixture stamps the value
    # its callers use *before* claiming. A caller that rewrites it afterwards is
    # changing consumed data and must re-issue the claim (``restamp``).
    data.market.price_timestamp = CUTOFF
    # T27: target issuer identity must be explicit; it is never inferred from
    # the evidence context.
    data.cik = "0000320193"
    data.market.security_identifier = "AAPL"
    # T364 / F-4: this fixture stands in for a provider response, so it makes the
    # claim a provider makes. The claim seals on first read - after callers have
    # set their own cutoffs - because since T366 the seal is bound to the exact
    # data. A caller that merely relabels a synthetic record still cannot reach
    # SOLVED: it holds no claim at all (see test_t364 / test_t366).
    from data._provider_authority import open_claim

    open_claim(data, provider="test-fixture", detail="t18-model-data")
    return data


def _profile():
    return SimpleNamespace(
        business_type="Technology",
        applicable_models=["ReverseDCF"],
        is_financial_institution=False,
        is_reit=False,
    )


def _run(data, context):
    from models.reverse_dcf import ReverseDCFModel

    return ReverseDCFModel().calculate(data, _profile(), qualification_context=context)


# ===========================================================================
# GROUP A — valid inputs
# ===========================================================================

class TestGroupAValid:
    def test_valid_context_is_qualified(self):
        q = qualify_valuation_inputs(_context())
        assert q.ok, q.reason_summary()
        for name in ("revenue", "shares_outstanding", "free_cash_flow"):
            assert q.get(name).status is QualificationStatus.QUALIFIED

    def test_valid_context_runs_model_and_records_qualification(self):
        res = _run(_model_data(), _context())
        # A qualified context must NOT be refused by the boundary; the model runs
        # its normal solve (status is a solve verdict, not the refusal path).
        assert res.status is not SolverStatus.INSUFFICIENT_DATA or \
            "evidence_unqualified" not in str(res.breakdown.get("fcf_source"))
        assert "evidence_qualification" in res.breakdown
        assert res.breakdown["evidence_qualification"]["ok"] is True

    def test_qualified_value_equals_observation_value(self):
        q = qualify_valuation_inputs(_context())
        assert q.value_of("revenue") == pytest.approx(383_285_000_000.0)


# ===========================================================================
# GROUP B — missing evidence
# ===========================================================================

class TestGroupBMissing:
    def test_missing_observation_is_missing_evidence(self):
        v = qualify_fact(input_name="revenue", observation=None, cutoff=CUTOFF,
                         mapping_decision=_mapping("us-gaap:Revenues"))
        assert v.status is QualificationStatus.MISSING_EVIDENCE

    def test_missing_mapping_is_missing_evidence(self):
        obs, _ = _good_revenue()
        v = qualify_fact(input_name="revenue", observation=obs, cutoff=CUTOFF,
                         mapping_decision=None)
        assert v.status is QualificationStatus.MISSING_EVIDENCE

    def test_missing_availability_refused(self):
        obs = _obs(None)  # no availability
        v = qualify_fact(input_name="revenue", observation=obs, cutoff=CUTOFF,
                         mapping_decision=_mapping("us-gaap:Revenues"))
        assert not v.qualified
        assert "AVAILABILITY_MISSING" in v.reason_codes

    def test_context_without_fcf_sources_is_missing(self):
        ctx = _context()
        ctx.derived = {}
        q = qualify_valuation_inputs(ctx)
        assert not q.ok
        assert q.get("free_cash_flow").status is QualificationStatus.MISSING_EVIDENCE


# ===========================================================================
# GROUP C — forged evidence
# ===========================================================================

class TestGroupCForged:
    def test_duck_typed_observation_rejected(self):
        class Duck:
            class provenance:
                concept = "Revenues"
                cik = "0000320193"
                accession_number = ACC
                form = "10-K"
                period_end = PERIOD_END
                filed = FILED
            value = 1.0
            availability = FLOOR
        v = qualify_fact(input_name="revenue", observation=Duck(), cutoff=CUTOFF,
                         mapping_decision=_mapping("us-gaap:Revenues"))
        assert v.status is QualificationStatus.REJECTED
        assert "OBSERVATION_NOT_REAL_TYPE" in v.reason_codes

    def test_duck_typed_mapping_rejected(self):
        obs, _ = _good_revenue()

        class DuckMapping:
            accepted = True
            status = SimpleNamespace(value="exact")
            source = SimpleNamespace(qname="us-gaap:Revenues")
        v = qualify_fact(input_name="revenue", observation=obs, cutoff=CUTOFF,
                         mapping_decision=DuckMapping())
        assert v.status is QualificationStatus.REJECTED
        assert "MAPPING_NOT_REAL_TYPE" in v.reason_codes

    def test_forged_filing_identity_rejected(self):
        # Bad accession format → M2 provenance issue.
        obs = _obs(FLOOR)
        object.__setattr__(obs.provenance, "accession_number", "not-an-accession")
        v = qualify_fact(input_name="revenue", observation=obs, cutoff=CUTOFF,
                         mapping_decision=_mapping("us-gaap:Revenues"))
        assert not v.qualified
        assert "ACCESSION_MALFORMED" in v.reason_codes

    def test_forged_early_availability_rejected(self):
        # Claim availability far before the filing floor: M2 must refuse.
        early = datetime(2023, 1, 1, tzinfo=timezone.utc)
        v = qualify_fact(input_name="revenue", observation=_obs(early), cutoff=CUTOFF,
                         mapping_decision=_mapping("us-gaap:Revenues"))
        assert not v.qualified
        assert any(c in v.reason_codes for c in ("AVAILABILITY_BEFORE_FILING", "AVAILABILITY_UNRESOLVABLE"))


# ===========================================================================
# GROUP D — temporal attacks
# ===========================================================================

class TestGroupDTemporal:
    def test_filing_before_cutoff_eligible(self):
        v = qualify_fact(input_name="revenue", observation=_obs(FLOOR), cutoff=CUTOFF,
                         mapping_decision=_mapping("us-gaap:Revenues"))
        assert v.status is QualificationStatus.QUALIFIED

    def test_filing_after_cutoff_ineligible(self):
        future = CUTOFF + timedelta(days=120)
        v = qualify_fact(input_name="revenue", observation=_obs(future), cutoff=CUTOFF,
                         mapping_decision=_mapping("us-gaap:Revenues"))
        assert v.status is QualificationStatus.REJECTED
        assert "FUTURE_INFORMATION" in v.reason_codes

    def test_filing_exactly_at_cutoff_eligible(self):
        # availability == cutoff is public at cutoff (<=), so ELIGIBLE.
        v = qualify_fact(input_name="revenue", observation=_obs(CUTOFF), cutoff=CUTOFF,
                         mapping_decision=_mapping("us-gaap:Revenues"))
        assert v.status is QualificationStatus.QUALIFIED

    def test_naive_cutoff_refused(self):
        v = qualify_fact(input_name="revenue", observation=_obs(FLOOR),
                         cutoff=datetime(2024, 6, 1),  # naive
                         mapping_decision=_mapping("us-gaap:Revenues"))
        assert not v.qualified

    def test_non_utc_timezone_cutoff_refused(self):
        try:
            from zoneinfo import ZoneInfo
            tz = ZoneInfo("America/New_York")
        except Exception:
            pytest.skip("zoneinfo unavailable")
        v = qualify_fact(input_name="revenue", observation=_obs(FLOOR),
                         cutoff=datetime(2024, 6, 1, tzinfo=tz),
                         mapping_decision=_mapping("us-gaap:Revenues"))
        assert not v.qualified

    def test_amendment_after_cutoff_does_not_authorize(self):
        # An amendment whose availability is after the cutoff must be ineligible,
        # so a later restatement cannot rewrite a historical snapshot.
        future = CUTOFF + timedelta(days=30)
        v = qualify_fact(input_name="revenue", observation=_obs(future), cutoff=CUTOFF,
                         mapping_decision=_mapping("us-gaap:Revenues"))
        assert not v.qualified
        assert "FUTURE_INFORMATION" in v.reason_codes

    def test_missing_availability_never_assumed_available(self):
        v = qualify_fact(input_name="revenue", observation=_obs(None), cutoff=CUTOFF,
                         mapping_decision=_mapping("us-gaap:Revenues"))
        assert not v.qualified


# ===========================================================================
# GROUP E — conflicting evidence
# ===========================================================================

class TestGroupEConflicting:
    def test_ambiguous_mapping_rejected(self):
        obs, _ = _good_revenue()
        v = qualify_fact(input_name="revenue", observation=obs, cutoff=CUTOFF,
                         mapping_decision=_mapping_ambiguous("us-gaap:Revenues"))
        assert v.status is QualificationStatus.REJECTED
        assert "CONCEPT_MAPPING_NOT_ACCEPTED" in v.reason_codes or \
            any("MULTIPLE" in c or "AMBIGUOUS" in c for c in v.reason_codes)

    def test_mapping_for_wrong_concept_rejected(self):
        obs, _ = _good_revenue()  # observation is Revenues
        v = qualify_fact(input_name="revenue", observation=obs, cutoff=CUTOFF,
                         mapping_decision=_mapping("us-gaap:Assets"))
        assert v.status is QualificationStatus.REJECTED
        assert "CONCEPT_IDENTITY_UNBOUND" in v.reason_codes

    def test_wrong_unit_mapping_rejected(self):
        q = "us-gaap:Revenues"
        dec = resolve_concept(
            MappingEvidence(
                source_identity=_ident(q), source_definition=_cdef(q, unit="USD"),
                target_candidates=(_cdef(q, unit="EUR"),),
                rules=(_rule(q),),
            )
        )
        obs, _ = _good_revenue()
        v = qualify_fact(input_name="revenue", observation=obs, cutoff=CUTOFF,
                         mapping_decision=dec)
        assert not v.qualified


# ===========================================================================
# GROUP F — fallback attacks
# ===========================================================================

class TestGroupFFallback:
    def test_rejected_primary_cannot_be_rescued_by_valid_secondary(self):
        # The derived-FCF boundary takes a dict of sources; a rejected source
        # poisons the metric regardless of a valid sibling. This is the "fallback"
        # guarantee at the metric level: no silent substitution.
        sources, maps = _good_fcf_sources()
        sources["capex"] = _obs(CUTOFF + timedelta(days=90),
                                concept="PaymentsToAcquirePropertyPlantAndEquipment",
                                value=-11_000_000_000.0)
        v = qualify_derived_fcf(
            components=sources, cutoffs={k: CUTOFF for k in sources}, mappings=maps,
        )
        assert v.status is QualificationStatus.REJECTED
        assert "FUTURE_INFORMATION" in v.reason_codes

    def test_unqualified_fallback_does_not_rescue(self):
        sources, maps = _good_fcf_sources()
        sources["operating_cash_flow"] = _obs(None)  # no availability
        v = qualify_derived_fcf(
            components=sources, cutoffs={k: CUTOFF for k in sources}, mappings=maps,
        )
        assert not v.qualified


# ===========================================================================
# GROUP G — derived metric contamination
# ===========================================================================

class TestGroupGDerived:
    def test_all_valid_derived_qualified(self):
        sources, maps = _good_fcf_sources()
        v = qualify_derived_fcf(
            components=sources, cutoffs={k: CUTOFF for k in sources}, mappings=maps,
        )
        assert v.status is QualificationStatus.QUALIFIED

    def test_one_rejected_source_poisons_derived(self):
        sources, maps = _good_fcf_sources()
        sources["capex"] = _obs(CUTOFF + timedelta(days=10),
                                concept="PaymentsToAcquirePropertyPlantAndEquipment",
                                value=-11_000_000_000.0)
        v = qualify_derived_fcf(
            components=sources, cutoffs={k: CUTOFF for k in sources}, mappings=maps,
        )
        assert v.status is QualificationStatus.REJECTED

    def test_mixed_cutoffs_rejected(self):
        sources, maps = _good_fcf_sources()
        cutoffs = {"operating_cash_flow": CUTOFF, "capex": CUTOFF + timedelta(days=1)}
        v = qualify_derived_fcf(components=sources, cutoffs=cutoffs, mappings=maps)
        assert v.status is QualificationStatus.REJECTED
        assert "MIXED_CUTOFFS" in v.reason_codes

    def test_derived_lineage_retained(self):
        sources, maps = _good_fcf_sources()
        v = qualify_derived_fcf(
            components=sources, cutoffs={k: CUTOFF for k in sources}, mappings=maps,
        )
        assert v.status is QualificationStatus.QUALIFIED
        assert any("accession=" in ln for ln in v.lineage)


# ===========================================================================
# GROUP H — SOLVED isolation
# ===========================================================================

class TestGroupHSolvedIsolation:
    def test_qualification_pass_does_not_force_solved(self):
        # A fully qualified context whose numbers make the solve infeasible must
        # still be UNRESOLVED/NO_SOLUTION — qualification is a precondition, never
        # a SOLVED assignment.
        data = _model_data(revenue=1.0, shares=1.0)  # absurd but "qualifiable"
        ctx = _context(
            revenue=(_obs(FLOOR, value=1.0), _mapping("us-gaap:Revenues")),
            shares=(_obs(FLOOR, concept="EntityCommonStockSharesOutstanding", value=1.0),
                    _mapping("us-gaap:EntityCommonStockSharesOutstanding")),
        )
        q = qualify_valuation_inputs(ctx)
        assert q.ok  # qualification passes
        res = _run(data, ctx)
        assert res.status is not SolverStatus.SOLVED

    def test_qualification_failure_with_plausible_numbers_refused(self):
        # Plausible-looking numbers but unqualified evidence → refused, not valued.
        data = _model_data()
        ctx = _context(revenue=(_obs(CUTOFF + timedelta(days=120)),
                                _mapping("us-gaap:Revenues")))
        res = _run(data, ctx)
        assert res.status is SolverStatus.INSUFFICIENT_DATA
        assert res.breakdown.get("fcf_source") == "evidence_unqualified"


# ===========================================================================
# Value binding — evidence authorizes X, statement carries Y
# ===========================================================================

class TestRobustness:
    """A trust boundary must refuse on malformed input, never crash or leak a value."""

    def test_wrong_typed_context_refused_not_raised(self):
        res = _run(_model_data(), {"cutoff": CUTOFF})  # not a ValuationEvidenceContext
        assert res.status is SolverStatus.INSUFFICIENT_DATA
        assert res.breakdown.get("fcf_source") == "evidence_gate_error"

    def test_empty_context_refused(self):
        ctx = ValuationEvidenceContext(cutoff=CUTOFF)
        res = _run(_model_data(), ctx)
        assert res.status is SolverStatus.INSUFFICIENT_DATA
        assert res.breakdown.get("fcf_source") == "evidence_unqualified"

    def test_no_instance_state_pollution(self):
        from models.reverse_dcf import ReverseDCFModel

        m = ReverseDCFModel()
        before = set(vars(m).keys())
        m.calculate(_model_data(), _profile(), qualification_context=_context())
        assert set(vars(m).keys()) == before

    def test_evaluation_error_fails_closed(self, monkeypatch):
        # If evidence evaluation itself raises, the boundary must refuse — never
        # propagate the exception and never produce a value.
        import analysis.valuation_qualification as _vq

        def _boom(_ctx):
            raise RuntimeError("synthetic evaluation failure")

        monkeypatch.setattr(_vq, "qualify_valuation_inputs", _boom)
        res = _run(_model_data(), _context())
        assert res.status is SolverStatus.INSUFFICIENT_DATA
        assert res.breakdown.get("fcf_source") == "evidence_gate_error"


class TestValueBinding:
    def test_evidence_statement_mismatch_refused(self):
        data = _model_data(revenue=999_999.0, shares=15_200_000_000.0)
        # Evidence authorizes 383B, statement says 999_999 → mismatch.
        res = _run(data, _context())
        assert res.status is SolverStatus.EVIDENCE_MISMATCH
        assert res.breakdown.get("fcf_source") == "evidence_value_mismatch"

    def test_bound_values_pass(self):
        data = _model_data()  # aligned to qualified values
        res = _run(data, _context())
        assert res.breakdown.get("fcf_source") != "evidence_value_mismatch"

    def test_fcf_component_mismatch_refused(self):
        # Evidence authorizes OCF=110543M; statement carries a different OCF. The
        # model's FCF (OCF + capex) would then not be the FCF the evidence proves.
        data = _model_data()
        data.ttm.operating_cash_flow = 123_000_000_000.0  # statement disagrees
        res = _run(data, _context())
        assert res.status is SolverStatus.EVIDENCE_MISMATCH
        assert res.breakdown.get("fcf_source") == "evidence_value_mismatch"

    def test_fcf_component_bound_passes(self):
        data = _model_data()  # synthetic OCF/capex equal the evidence values
        assert data.ttm.operating_cash_flow == 110_543_000_000.0
        assert data.ttm.capex == -11_084_000_000.0
        res = _run(data, _context())
        assert res.breakdown.get("fcf_source") != "evidence_value_mismatch"

    def test_reported_fcf_inconsistent_with_components_refused(self):
        # OCF and capex match evidence, but a reported free_cash_flow disagrees
        # with their sum. The resolver would prefer the reported FCF, so the
        # number entering the valuation would not be the evidence-proven FCF.
        data = _model_data()
        assert data.ttm.free_cash_flow == 99_459_000_000.0
        data.ttm.free_cash_flow = 50_000_000_000.0  # inconsistent reported FCF
        res = _run(data, _context())
        assert res.status is SolverStatus.EVIDENCE_MISMATCH
        assert res.breakdown.get("fcf_source") == "evidence_value_mismatch"


# ===========================================================================
# M — mutation-kill assertions: inject a defect, prove the boundary catches it.
# These mirror the directive's required mutations at the composition layer.
# ===========================================================================

class TestMutationKills:
    def test_bypass_m4_cutoff_is_detected(self, monkeypatch):
        # If the boundary stopped consulting M4 and treated any fact as eligible,
        # a future fact would slip through. Prove the real code refuses it.
        obs = _obs(CUTOFF + timedelta(days=120))
        v = qualify_fact(input_name="revenue", observation=obs, cutoff=CUTOFF,
                         mapping_decision=_mapping("us-gaap:Revenues"))
        assert v.status is QualificationStatus.REJECTED

    def test_bypass_m3_identity_is_detected(self):
        # A mapping for a different concept must not authorize the fact.
        obs, _ = _good_revenue()
        v = qualify_fact(input_name="revenue", observation=obs, cutoff=CUTOFF,
                         mapping_decision=_mapping("us-gaap:Assets"))
        assert v.status is QualificationStatus.REJECTED

    def test_accept_naive_datetime_is_detected(self):
        v = qualify_fact(input_name="revenue", observation=_obs(FLOOR),
                         cutoff=datetime(2024, 6, 1),  # naive
                         mapping_decision=_mapping("us-gaap:Revenues"))
        assert not v.qualified

    def test_accept_missing_provenance_is_detected(self):
        obs = _obs(FLOOR)
        object.__setattr__(obs.provenance, "cik", "")
        v = qualify_fact(input_name="revenue", observation=obs, cutoff=CUTOFF,
                         mapping_decision=_mapping("us-gaap:Revenues"))
        assert not v.qualified
        assert "CIK_MISSING" in v.reason_codes

    def test_accept_duck_typed_authorization_is_detected(self):
        class DuckMapping:
            accepted = True
            status = SimpleNamespace(value="exact")
            source = SimpleNamespace(qname="us-gaap:Revenues")
        obs, _ = _good_revenue()
        v = qualify_fact(input_name="revenue", observation=obs, cutoff=CUTOFF,
                         mapping_decision=DuckMapping())
        assert v.status is QualificationStatus.REJECTED

    def test_silent_fallback_is_detected(self):
        sources, maps = _good_fcf_sources()
        sources["capex"] = _obs(None)  # unqualified
        v = qualify_derived_fcf(
            components=sources, cutoffs={k: CUTOFF for k in sources}, mappings=maps,
        )
        assert not v.qualified

    def test_removal_of_lineage_check_is_detected(self):
        # A qualified derived metric must carry lineage; if the boundary stopped
        # recording it, the audit trail would vanish. Assert it is present.
        sources, maps = _good_fcf_sources()
        v = qualify_derived_fcf(
            components=sources, cutoffs={k: CUTOFF for k in sources}, mappings=maps,
        )
        assert v.lineage

    def test_permissive_conflicting_facts_is_detected(self):
        obs, _ = _good_revenue()
        v = qualify_fact(input_name="revenue", observation=obs, cutoff=CUTOFF,
                         mapping_decision=_mapping_ambiguous("us-gaap:Revenues"))
        assert v.status is QualificationStatus.REJECTED

    def test_auto_solved_after_qualification_is_detected(self):
        # Qualification pass must not yield SOLVED on infeasible numbers.
        data = _model_data(revenue=1.0, shares=1.0)
        ctx = _context(
            revenue=(_obs(FLOOR, value=1.0), _mapping("us-gaap:Revenues")),
            shares=(_obs(FLOOR, concept="EntityCommonStockSharesOutstanding", value=1.0),
                    _mapping("us-gaap:EntityCommonStockSharesOutstanding")),
        )
        res = _run(data, ctx)
        assert res.status is not SolverStatus.SOLVED


# ===========================================================================
# Determinism
# ===========================================================================

class TestDeterminism:
    def test_repeated_evaluation_identical(self):
        ctx = _context()
        a = qualify_valuation_inputs(ctx).as_dict()
        b = qualify_valuation_inputs(ctx).as_dict()
        assert a == b

    def test_order_independent_derived(self):
        sources, maps = _good_fcf_sources()
        items = list(sources.items())
        v1 = qualify_derived_fcf(
            components=dict(items), cutoffs={k: CUTOFF for k in sources}, mappings=maps)
        v2 = qualify_derived_fcf(
            components=dict(reversed(items)), cutoffs={k: CUTOFF for k in sources},
            mappings=maps)
        assert v1.status == v2.status
        assert v1.lineage == v2.lineage


# ===========================================================================
# T243 — strict point-in-time timestamp validation in _validate_context
# ===========================================================================

_UNSET_T243 = object()


def _reclaim(data):
    """Re-issue the provider claim after fixture surgery (T372)."""
    from data._provider_authority import open_claim

    open_claim(data, provider="test-fixture", detail="t18-reclaim")
    return data


def _build_t243(data, ctx):
    return build_qualification_context(
        data, cutoff=CUTOFF, target_cik=data.cik, qualification_context=ctx
    )


def _built_t243(*, as_of=_UNSET_T243, price_timestamp=_UNSET_T243,
                shares_period_end=_UNSET_T243, after_context=False):
    data = _model_data()
    if not after_context:
        if as_of is not _UNSET_T243:
            data.market.as_of = as_of
        if price_timestamp is not _UNSET_T243:
            data.market.price_timestamp = price_timestamp
        if shares_period_end is not _UNSET_T243:
            data.market.sec_shares_period_end = shares_period_end
        # T372: these are the timestamps a provider would have stamped before
        # handing the record over, so the claim is re-issued after them.
        _reclaim(data)
    ctx = _context(data=data)
    if after_context:
        if as_of is not _UNSET_T243:
            data.market.as_of = as_of
        if price_timestamp is not _UNSET_T243:
            data.market.price_timestamp = price_timestamp
        if shares_period_end is not _UNSET_T243:
            data.market.sec_shares_period_end = shares_period_end
    return data, _build_t243(data, ctx)


class TestStrictPitTimestampsT243:
    def test_fetch_and_quote_before_cutoff_accepted(self):
        data, built = _built_t243(
            as_of=CUTOFF - timedelta(hours=2),
            price_timestamp=CUTOFF - timedelta(hours=1),
        )
        assert built.status == "QUALIFIED", built.reasons
        assert data.market.as_of == CUTOFF - timedelta(hours=2)
        assert data.market.price_timestamp == CUTOFF - timedelta(hours=1)

    def test_fetch_exactly_at_cutoff_accepted(self):
        _, built = _built_t243(
            as_of=CUTOFF, price_timestamp=CUTOFF - timedelta(minutes=5)
        )
        assert built.status == "QUALIFIED", built.reasons

    def test_quote_exactly_at_cutoff_accepted(self):
        _, built = _built_t243(
            as_of=CUTOFF - timedelta(minutes=5), price_timestamp=CUTOFF
        )
        assert built.status == "QUALIFIED", built.reasons

    def test_quote_exactly_seven_days_before_cutoff_accepted(self):
        _, built = _built_t243(
            as_of=CUTOFF - timedelta(days=8),
            price_timestamp=CUTOFF - timedelta(days=7),
        )
        assert built.status == "QUALIFIED", built.reasons

    def test_missing_as_of_with_valid_quote_accepted(self):
        data, built = _built_t243(
            as_of=None, price_timestamp=CUTOFF - timedelta(hours=1)
        )
        assert built.status == "QUALIFIED", built.reasons
        assert data.market.as_of is None

    def test_missing_quote_is_unverifiable_not_rejected(self):
        data, built = _built_t243(
            as_of=CUTOFF - timedelta(minutes=5), price_timestamp=None
        )
        assert built.status == "QUALIFIED", built.reasons
        assert data.market.price_timestamp is None
        from analysis.price_basis_qualification import assess_price_basis

        a = assess_price_basis(
            data, valuation_cutoff=CUTOFF, future_tolerance=timedelta(0)
        )
        assert a.status.value == "unverifiable"
        assert a.blocks_per_share is False

    def test_naive_as_of_uses_utc_convention(self):
        _, built = _built_t243(
            as_of=CUTOFF.replace(tzinfo=None),
            price_timestamp=CUTOFF - timedelta(hours=1),
        )
        assert built.status == "QUALIFIED", built.reasons

    def test_non_utc_aware_timestamps_normalized(self):
        plus8 = timezone(timedelta(hours=8))
        minus5 = timezone(timedelta(hours=-5))
        _, built = _built_t243(
            as_of=(CUTOFF - timedelta(hours=2)).astimezone(plus8),
            price_timestamp=(CUTOFF - timedelta(hours=1)).astimezone(minus5),
        )
        assert built.status == "QUALIFIED", built.reasons

    def test_as_of_one_microsecond_after_cutoff_rejected(self):
        _, built = _built_t243(
            as_of=CUTOFF + timedelta(microseconds=1),
            price_timestamp=CUTOFF - timedelta(hours=1),
            after_context=True,
        )
        assert built.status == "REJECTED"
        assert "CONTEXT_MARKET_PRICE_AFTER_CUTOFF" in built.reasons

    def test_quote_one_microsecond_after_cutoff_rejected(self):
        _, built = _built_t243(
            as_of=CUTOFF - timedelta(minutes=5),
            price_timestamp=CUTOFF + timedelta(microseconds=1),
            after_context=True,
        )
        assert built.status == "REJECTED"
        assert "CONTEXT_MARKET_PRICE_AFTER_CUTOFF" in built.reasons

    def test_quote_thirty_minutes_after_cutoff_rejected_strict(self):
        data = _model_data()
        data.market.as_of = CUTOFF - timedelta(minutes=5)
        data.market.price_timestamp = CUTOFF + timedelta(minutes=30)
        from analysis.price_basis_qualification import assess_price_basis

        # The global one-hour default must remain unchanged.
        global_assessment = assess_price_basis(data, valuation_cutoff=CUTOFF)
        assert global_assessment.blocks_per_share is False
        ctx = _context(data=data)
        built = _build_t243(data, ctx)
        assert built.status == "REJECTED"
        assert "CONTEXT_MARKET_PRICE_AFTER_CUTOFF" in built.reasons

    def test_quote_older_than_seven_days_by_microsecond_rejected(self):
        _, built = _built_t243(
            as_of=CUTOFF - timedelta(days=8),
            price_timestamp=CUTOFF - timedelta(days=7, microseconds=1),
            after_context=True,
        )
        assert built.status == "REJECTED"
        assert "CONTEXT_MARKET_PRICE_BEFORE_STALE_WINDOW" in built.reasons

    def test_hostile_datetime_subclass_rejected(self):
        class _Sub(datetime):
            pass

        sub = _Sub(CUTOFF.year, CUTOFF.month, CUTOFF.day, tzinfo=timezone.utc)
        _, built = _built_t243(
            as_of=CUTOFF - timedelta(minutes=5),
            price_timestamp=sub,
            after_context=True,
        )
        assert built.status == "REJECTED"
        assert "CONTEXT_MARKET_PRICE_TIMESTAMP_UNTRUSTED" in built.reasons

    def test_hostile_tzinfo_rejected(self):
        class _HostileTz(tzinfo):
            def utcoffset(self, dt):
                raise RuntimeError("boom")

            def dst(self, dt):
                raise RuntimeError("boom")

            def tzname(self, dt):
                raise RuntimeError("boom")

        hostile = datetime(2024, 6, 1, tzinfo=_HostileTz())
        _, built = _built_t243(
            as_of=CUTOFF - timedelta(minutes=5),
            price_timestamp=hostile,
            after_context=True,
        )
        assert built.status == "REJECTED"
        assert "CONTEXT_MARKET_PRICE_TIMESTAMP_UNTRUSTED" in built.reasons

    def test_future_share_effective_date_rejected(self):
        data = _model_data()
        data.market.as_of = CUTOFF - timedelta(minutes=5)
        data.market.price_timestamp = CUTOFF - timedelta(hours=1)
        data.market.sec_shares_period_end = (CUTOFF + timedelta(days=1)).isoformat()
        ctx = _context(data=data)
        built = _build_t243(data, ctx)
        assert built.status == "REJECTED"
        assert "CONTEXT_MARKET_SHARE_AFTER_CUTOFF" in built.reasons

    def test_missing_quote_still_fails_final_price_gate(self):
        from analysis.final_qualification import _price_gate

        gate = _price_gate(
            {"price_qualification": "unverifiable", "valuation_basis": "per_share"}
        )
        assert gate.passed is False
        assert gate.reason_code == "PRICE_BASIS_UNVERIFIABLE"

    def test_valid_quote_differing_from_cutoff_not_rejected(self):
        data, built = _built_t243(
            as_of=CUTOFF - timedelta(hours=3),
            price_timestamp=CUTOFF - timedelta(hours=2),
        )
        assert built.status == "QUALIFIED", built.reasons
        assert data.market.price_timestamp == CUTOFF - timedelta(hours=2)
