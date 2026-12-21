"""T224 — isolated current-period selector + observation↔XBRL-fact matcher tests.

Synthetic fixtures only; no live SEC requests.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from analysis.tier2_fact_matcher import (
    MatchResult,
    MatchStatus,
    SelectionStatus,
    bind_artifact_instance,
    match_observation_to_fact,
    select_eligible_facts,
    verify_observation,
)
from data.filing_facts import FilingFactObservation, SecProvenance, availability_for
from data.filing_instance_facts import (
    Context,
    Dimension,
    Fact,
    FilingInstanceResult,
    Period,
    QName,
    Unit,
)
from tests._t225_artifact_fixtures import build_instance_xml, make_bundle

NS_USGAAP = "http://fasb.org/us-gaap/2023"
NS_DEI = "http://xbrl.sec.gov/dei/2023"
NS_SRT = "http://fasb.org/srt/2023"
NS_ISO = "http://www.xbrl.org/2003/iso4217"
CIK = "0000320193"
ACC = "0000320193-23-000106"
PERIOD_END = date(2023, 9, 30)
PERIOD_START = date(2023, 1, 1)


def _qn(ns: str, local: str) -> QName:
    return QName(namespace=ns, local_name=local)


def _instant(d: date) -> Period:
    return Period(period_type="instant", instant=d, start=None, end=None, lexical=())


def _duration(start: date, end: date) -> Period:
    return Period(period_type="duration", instant=None, start=start, end=end, lexical=())


def _obs(
    *,
    concept="Revenues",
    taxonomy="us-gaap",
    unit="USD",
    value=1000.0,
    period_start=None,
    period_end=PERIOD_END,
    dimensions=(),
    form="10-K",
    cik=CIK,
    accession=ACC,
    filed=date(2023, 11, 3),
) -> FilingFactObservation:
    prov = SecProvenance(
        cik=cik,
        accession_number=accession,
        form=form,
        filed=filed,
        period_end=period_end,
        concept=concept,
        unit=unit,
        source_evidence_id="https://www.sec.gov/Archives/edgar/data/320193/000032019323000106/a.xml",
        source_sha256="a" * 64,
        taxonomy=taxonomy,
        period_start=period_start,
        dimensions=tuple(dimensions),
    )
    return FilingFactObservation(provenance=prov, value=value, availability=availability_for(filed))


def _unit(local="USD") -> Unit:
    return Unit(unit_id="u", numerator=(_qn(NS_ISO, local),), denominator=())


def _fact(
    *,
    namespace=NS_USGAAP,
    local="Revenues",
    value=Decimal("1000"),
    unit_local="USD",
    entity=CIK,
    scheme="http://www.sec.gov/CIK",
    period=None,
    dimensions=(),
    decimals="0",
    is_nil=False,
    numeric=True,
    context_id="c1",
) -> Fact:
    period = period or _instant(PERIOD_END)
    ctx = Context(
        context_id=context_id,
        entity_scheme=scheme,
        entity_identifier=entity,
        period=period,
        dimensions=tuple(dimensions),
    )
    return Fact(
        concept=_qn(namespace, local),
        lexical_value=str(value),
        value=value,
        numeric=numeric,
        is_nil=is_nil,
        unit_ref="u",
        unit=_unit(unit_local),
        context_id=context_id,
        context=ctx,
        decimals=decimals,
    )


class _Identity:
    cik = CIK
    accession = ACC
    url = "https://www.sec.gov/Archives/edgar/data/320193/000032019323000106/inst.xml"
    sha256 = "a" * 64
    byte_length = 1234


class _Instance:
    def __init__(self):
        self.identity = _Identity()


class _Bundle:
    def __init__(self, *, cik=CIK, accession=ACC, form="10-K"):
        self.cik = cik
        self.accession = accession
        self.form = form
        self.xbrl_instance = _Instance()


def _instance(*facts) -> FilingInstanceResult:
    return FilingInstanceResult(facts=tuple(facts), issues=())


# ---------------------------------------------------------------------------
# Exact matches
# ---------------------------------------------------------------------------
def test_exact_instant_match():
    body = build_instance_xml(
        concept_prefix="dei", concept_local="EntityCommonStockSharesOutstanding",
        unit_prefix="xbrli", unit_local="shares", value="15500000000",
        period=("instant", PERIOD_END.isoformat()))
    bound = bind_artifact_instance(make_bundle(body)).bound
    fact = bound.facts[0]
    obs = _obs(concept="EntityCommonStockSharesOutstanding", taxonomy="dei",
               unit="shares", value=15_500_000_000.0, period_start=None, period_end=PERIOD_END)
    res = match_observation_to_fact(obs, fact, bound=bound)
    assert res.status is MatchStatus.MATCHED
    assert res.matched_fact is fact
    assert res.matched_artifact is bound.identity


def test_exact_duration_match():
    body = build_instance_xml(
        period=("duration", PERIOD_START.isoformat(), PERIOD_END.isoformat()))
    bound = bind_artifact_instance(make_bundle(body)).bound
    obs = _obs(period_start=PERIOD_START, period_end=PERIOD_END)
    res = match_observation_to_fact(obs, bound.facts[0], bound=bound)
    assert res.status is MatchStatus.MATCHED


def test_exact_match_surfaces_decimals_diagnostic():
    body = build_instance_xml(
        period=("duration", PERIOD_START.isoformat(), PERIOD_END.isoformat()), decimals="-6")
    bound = bind_artifact_instance(make_bundle(body)).bound
    obs = _obs(period_start=PERIOD_START, period_end=PERIOD_END)
    res = match_observation_to_fact(obs, bound.facts[0], bound=bound)
    assert res.status is MatchStatus.MATCHED
    assert any("decimals" in d for d in res.diagnostics)


# ---------------------------------------------------------------------------
# Period mismatches (comparative substitution)
# ---------------------------------------------------------------------------
def test_wrong_instant_date():
    obs = _obs(period_end=PERIOD_END)
    fact = _fact(period=_instant(date(2022, 9, 30)))
    res = match_observation_to_fact(obs, fact, filing_bundle=_Bundle())
    assert res.status is MatchStatus.NO_MATCH
    assert res.reason == "instant_date_mismatch"


def test_wrong_duration_start():
    obs = _obs(period_start=PERIOD_START, period_end=PERIOD_END)
    fact = _fact(period=_duration(date(2022, 12, 31), PERIOD_END))
    res = match_observation_to_fact(obs, fact, filing_bundle=_Bundle())
    assert res.status is MatchStatus.NO_MATCH
    assert res.reason == "duration_start_mismatch"


def test_wrong_duration_end():
    obs = _obs(period_start=PERIOD_START, period_end=PERIOD_END)
    fact = _fact(period=_duration(PERIOD_START, date(2023, 6, 30)))
    res = match_observation_to_fact(obs, fact, filing_bundle=_Bundle())
    assert res.status is MatchStatus.NO_MATCH
    assert res.reason == "duration_end_mismatch"


def test_comparative_period_substitution_refused():
    # Same concept/value, but the fact is the prior-year comparative.
    obs = _obs(period_start=PERIOD_START, period_end=PERIOD_END)
    fact = _fact(period=_duration(date(2022, 1, 1), date(2022, 9, 30)))
    res = match_observation_to_fact(obs, fact, filing_bundle=_Bundle())
    assert res.status is MatchStatus.NO_MATCH


def test_instant_observation_duration_fact_refused():
    obs = _obs(period_end=PERIOD_END)  # instant
    fact = _fact(period=_duration(PERIOD_START, PERIOD_END))  # duration
    res = match_observation_to_fact(obs, fact, filing_bundle=_Bundle())
    assert res.status is MatchStatus.NO_MATCH
    assert res.reason == "period_type_mismatch"


# ---------------------------------------------------------------------------
# Concept / namespace / unit / currency
# ---------------------------------------------------------------------------
def test_different_concept_local():
    obs = _obs()
    fact = _fact(local="SalesRevenueNet")
    res = match_observation_to_fact(obs, fact, filing_bundle=_Bundle())
    assert res.status is MatchStatus.NO_MATCH
    assert res.reason == "concept_local_mismatch"


def test_different_namespace():
    obs = _obs()  # us-gaap
    fact = _fact(namespace=NS_SRT, local="Revenues")
    res = match_observation_to_fact(obs, fact, filing_bundle=_Bundle())
    assert res.status is MatchStatus.NO_MATCH
    assert res.reason == "concept_namespace_mismatch"


def test_different_unit():
    obs = _obs(unit="USD")
    fact = _fact(unit_local="shares")
    res = match_observation_to_fact(obs, fact, filing_bundle=_Bundle())
    assert res.status is MatchStatus.NO_MATCH
    assert res.reason == "unit_mismatch"


def test_different_currency():
    obs = _obs(unit="USD")
    fact = _fact(unit_local="EUR")
    res = match_observation_to_fact(obs, fact, filing_bundle=_Bundle())
    assert res.status is MatchStatus.NO_MATCH
    assert res.reason == "unit_mismatch"


# ---------------------------------------------------------------------------
# Entity identity
# ---------------------------------------------------------------------------
def test_different_entity_identifier():
    obs = _obs()
    fact = _fact(entity="0000320194")
    res = match_observation_to_fact(obs, fact, filing_bundle=_Bundle())
    assert res.status is MatchStatus.IDENTITY_MISMATCH
    assert res.reason == "entity_identifier_mismatch"


def test_entity_scheme_not_cik():
    obs = _obs()
    fact = _fact(scheme="http://example.com/other-entity")
    res = match_observation_to_fact(obs, fact, filing_bundle=_Bundle())
    assert res.status is MatchStatus.IDENTITY_MISMATCH
    assert res.reason == "entity_scheme_not_cik"


# ---------------------------------------------------------------------------
# Dimensions
# ---------------------------------------------------------------------------
def test_different_explicit_dimensions():
    obs = _obs(period_start=PERIOD_START, dimensions=(("StatementBusinessSegmentsAxis", "CloudMember"),))
    fact = _fact(
        period=_duration(PERIOD_START, PERIOD_END),
        dimensions=(Dimension(kind="explicit", axis=_qn(NS_USGAAP, "StatementBusinessSegmentsAxis"),
                              member=_qn(NS_USGAAP, "RetailMember")),),
    )
    res = match_observation_to_fact(obs, fact, filing_bundle=_Bundle())
    assert res.status is MatchStatus.NO_MATCH
    assert res.reason == "dimension_members_mismatch"


def test_dimensioned_observation_without_namespace_is_unsupported():
    # Observation dimension pairs are local-only -> namespace identity unverifiable.
    obs = _obs(period_start=PERIOD_START, dimensions=(("StatementBusinessSegmentsAxis", "CloudMember"),))
    fact = _fact(
        period=_duration(PERIOD_START, PERIOD_END),
        dimensions=(Dimension(kind="explicit", axis=_qn(NS_USGAAP, "StatementBusinessSegmentsAxis"),
                              member=_qn(NS_USGAAP, "CloudMember")),),
    )
    res = match_observation_to_fact(obs, fact, filing_bundle=_Bundle())
    assert res.status is MatchStatus.UNSUPPORTED
    assert res.reason == "dimension_namespace_unverified"


def test_dimensioned_clark_namespace_match():
    body = build_instance_xml(
        period=("duration", PERIOD_START.isoformat(), PERIOD_END.isoformat()),
        dimensions=[("us-gaap:StatementBusinessSegmentsAxis", "us-gaap:CloudMember")])
    bound = bind_artifact_instance(make_bundle(body)).bound
    axis = "{" + NS_USGAAP + "}StatementBusinessSegmentsAxis"
    member = "{" + NS_USGAAP + "}CloudMember"
    obs = _obs(period_start=PERIOD_START, dimensions=((axis, member),))
    res = match_observation_to_fact(obs, bound.facts[0], bound=bound)
    assert res.status is MatchStatus.MATCHED


def test_typed_dimension_unsupported():
    obs = _obs(period_start=PERIOD_START)
    fact = _fact(
        period=_duration(PERIOD_START, PERIOD_END),
        dimensions=(Dimension(kind="typed", axis=_qn(NS_USGAAP, "ScenarioAxis"),
                              member=None, typed_content="<x>y</x>"),),
    )
    res = match_observation_to_fact(obs, fact, filing_bundle=_Bundle())
    assert res.status is MatchStatus.UNSUPPORTED
    assert res.reason == "typed_dimension_unsupported"


# ---------------------------------------------------------------------------
# Value / sign / scale / precision
# ---------------------------------------------------------------------------
def test_wrong_sign():
    obs = _obs(value=1000.0)
    fact = _fact(value=Decimal("-1000"))
    res = match_observation_to_fact(obs, fact, filing_bundle=_Bundle())
    assert res.status is MatchStatus.NO_MATCH
    assert res.reason == "value_mismatch"


def test_wrong_numeric_value():
    obs = _obs(value=1000.0)
    fact = _fact(value=Decimal("1001"))
    res = match_observation_to_fact(obs, fact, filing_bundle=_Bundle())
    assert res.status is MatchStatus.NO_MATCH
    assert res.reason == "value_mismatch"


def test_scale_mismatch():
    obs = _obs(value=1_000_000.0)  # e.g. scaled
    fact = _fact(value=Decimal("1000"))  # unscaled / different magnitude
    res = match_observation_to_fact(obs, fact, filing_bundle=_Bundle())
    assert res.status is MatchStatus.NO_MATCH


def test_precision_incompatibility():
    obs = _obs(value=1000.5)
    fact = _fact(value=Decimal("1000"), decimals="0")
    res = match_observation_to_fact(obs, fact, filing_bundle=_Bundle())
    assert res.status is MatchStatus.NO_MATCH
    assert res.reason == "value_mismatch"


def test_numeric_equality_alone_cannot_match():
    # Same numeric value, but a different concept -> never MATCHED.
    obs = _obs(value=1000.0)
    fact = _fact(local="SalesRevenueNet", value=Decimal("1000"))
    res = match_observation_to_fact(obs, fact, filing_bundle=_Bundle())
    assert res.status is not MatchStatus.MATCHED


# ---------------------------------------------------------------------------
# Duplicates / ambiguity (via verify_observation)
# ---------------------------------------------------------------------------
def test_duplicate_identical_facts_resolve():
    # The XBRL parser deduplicates identical facts, so a bound instance carries a
    # single fact; a genuine bound fact still matches.
    body = build_instance_xml(
        period=("duration", PERIOD_START.isoformat(), PERIOD_END.isoformat()))
    bound = bind_artifact_instance(make_bundle(body)).bound
    assert len(bound.facts) == 1
    res = verify_observation(_obs(period_start=PERIOD_START), bound)
    assert res.status is MatchStatus.MATCHED


def test_conflicting_duplicate_facts_ambiguous():
    obs = _obs(period_start=PERIOD_START, value=1000.0)
    f1 = _fact(period=_duration(PERIOD_START, PERIOD_END), value=Decimal("1000"), context_id="c1")
    f2 = _fact(period=_duration(PERIOD_START, PERIOD_END), value=Decimal("1001"), context_id="c2")
    res = verify_observation(obs, _instance(f1, f2), filing_bundle=_Bundle())
    assert res.status is MatchStatus.AMBIGUOUS


def test_ambiguous_contexts():
    obs = _obs(period_start=PERIOD_START)
    d1 = (Dimension(kind="explicit", axis=_qn(NS_USGAAP, "StatementBusinessSegmentsAxis"),
                    member=_qn(NS_USGAAP, "CloudMember")),)
    d2 = (Dimension(kind="explicit", axis=_qn(NS_USGAAP, "StatementBusinessSegmentsAxis"),
                    member=_qn(NS_USGAAP, "RetailMember")),)
    f1 = _fact(period=_duration(PERIOD_START, PERIOD_END), dimensions=d1, context_id="c1")
    f2 = _fact(period=_duration(PERIOD_START, PERIOD_END), dimensions=d2, context_id="c2")
    res = verify_observation(obs, _instance(f1, f2), filing_bundle=_Bundle())
    assert res.status is MatchStatus.AMBIGUOUS


# ---------------------------------------------------------------------------
# Filing identity
# ---------------------------------------------------------------------------
def test_wrong_accession():
    obs = _obs()
    fact = _fact()
    res = match_observation_to_fact(obs, fact, filing_bundle=_Bundle(accession="0000320193-24-000999"))
    assert res.status is MatchStatus.IDENTITY_MISMATCH
    assert res.reason == "accession_mismatch"


def test_amendment_substitution_bundle_form():
    obs = _obs()
    fact = _fact()
    res = match_observation_to_fact(obs, fact, filing_bundle=_Bundle(form="10-K/A"))
    assert res.status is MatchStatus.IDENTITY_MISMATCH
    assert res.reason == "amendment_not_allowed"


def test_amendment_substitution_observation_form():
    obs = _obs(form="10-K/A")
    fact = _fact()
    res = match_observation_to_fact(obs, fact, filing_bundle=_Bundle())
    assert res.status is MatchStatus.IDENTITY_MISMATCH
    assert res.reason == "amendment_not_allowed"


def test_missing_filing_identity():
    obs = _obs()
    fact = _fact()
    res = match_observation_to_fact(obs, fact, filing_bundle=None)
    assert res.status is MatchStatus.UNSUPPORTED
    assert res.reason == "filing_identity_missing"


# ---------------------------------------------------------------------------
# Invalid / unsupported inputs
# ---------------------------------------------------------------------------
def test_missing_required_metadata():
    obs = _obs(unit="")  # provenance invalid (UNIT_MISSING)
    fact = _fact()
    res = match_observation_to_fact(obs, fact, filing_bundle=_Bundle())
    assert res.status is MatchStatus.INVALID_INPUT
    assert res.reason == "observation_invalid"


def test_taxonomy_missing():
    obs = _obs(taxonomy=None, concept="Revenues")
    fact = _fact()
    res = match_observation_to_fact(obs, fact, filing_bundle=_Bundle())
    assert res.status is MatchStatus.UNSUPPORTED
    assert res.reason == "taxonomy_missing"


def test_malformed_candidate_not_a_fact():
    obs = _obs()
    res = match_observation_to_fact(obs, object(), filing_bundle=_Bundle())
    assert res.status is MatchStatus.INVALID_INPUT
    assert res.reason == "fact_type_invalid"


def test_nil_fact_refused():
    obs = _obs()
    fact = _fact(value=None, is_nil=True, numeric=False)
    res = match_observation_to_fact(obs, fact, filing_bundle=_Bundle())
    assert res.status is MatchStatus.NO_MATCH
    assert res.reason == "fact_non_numeric"


# ---------------------------------------------------------------------------
# Determinism
# ---------------------------------------------------------------------------
def test_deterministic_repeated_execution():
    body = build_instance_xml(
        period=("duration", PERIOD_START.isoformat(), PERIOD_END.isoformat()))
    b1 = bind_artifact_instance(make_bundle(body)).bound
    b2 = bind_artifact_instance(make_bundle(body)).bound
    obs = _obs(period_start=PERIOD_START)
    r1 = verify_observation(obs, b1)
    r2 = verify_observation(obs, b2)
    assert r1.status is MatchStatus.MATCHED
    assert (r1.status, r1.reason, r1.matched_fact.context_id) == (
        r2.status, r2.reason, r2.matched_fact.context_id
    )


# ---------------------------------------------------------------------------
# Selector
# ---------------------------------------------------------------------------
def test_selector_eligible_one():
    obs = _obs(period_start=PERIOD_START)
    fact = _fact(period=_duration(PERIOD_START, PERIOD_END))
    sel = select_eligible_facts(obs, _instance(fact), filing_bundle=_Bundle())
    assert sel.status is SelectionStatus.ELIGIBLE_ONE
    assert sel.eligible == (fact,)


def test_selector_none_for_wrong_period():
    obs = _obs(period_start=PERIOD_START)
    fact = _fact(period=_duration(date(2022, 1, 1), date(2022, 9, 30)))
    sel = select_eligible_facts(obs, _instance(fact), filing_bundle=_Bundle())
    assert sel.status is SelectionStatus.NONE


def test_selector_eligible_many():
    obs = _obs(period_start=PERIOD_START)
    f1 = _fact(period=_duration(PERIOD_START, PERIOD_END), context_id="c1")
    f2 = _fact(period=_duration(PERIOD_START, PERIOD_END), context_id="c2")
    sel = select_eligible_facts(obs, _instance(f1, f2), filing_bundle=_Bundle())
    assert sel.status is SelectionStatus.ELIGIBLE_MANY


# ---------------------------------------------------------------------------
# Trust boundary: a caller cannot fabricate a MATCHED result
# ---------------------------------------------------------------------------
def test_matched_cannot_be_fabricated():
    fact = _fact()
    with pytest.raises(ValueError):
        MatchResult(
            status=MatchStatus.MATCHED,
            reason="forged",
            matched_fact=fact,
            matched_artifact=object(),
        )


def test_non_matched_cannot_carry_fact():
    fact = _fact()
    with pytest.raises(ValueError):
        MatchResult(status=MatchStatus.NO_MATCH, reason="x", matched_fact=fact)
