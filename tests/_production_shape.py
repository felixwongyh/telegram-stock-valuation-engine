"""Production-shaped test records (T362).

``SyntheticDataProvider`` returns *demo* input: an annual clone with no quarterly
rows and ``source=SYNTHETIC``. Since T362 / F-4 such a record is capped at
``APPROXIMATE`` and refused by the final qualification gate, so a test whose
control case must legitimately reach ``SOLVED`` has to build a record the
production path can actually accept:

* a declared production source;
* the four quarterly rows the TTM is summed from (so the construction clause can
  recompute and match);
* a quote timestamp, so the freshness clause has a valuation date.

This is a fixture upgrade, not a relaxation: the record still has to satisfy
every production clause, it merely stops claiming to be a demo.
"""

from __future__ import annotations

import copy
from datetime import datetime
from typing import Iterable, Sequence

from config import DataSource
from data._provider_authority import open_claim, open_claim_with_facts
from data.acquisition import (
    ACQUISITION_PROVIDER,
    ACQUISITION_SYNTHETIC,
    finalize,
    record_synthetic,
)
from data.models import FinancialStatement

QUOTE_INSTANT = datetime(2027, 1, 1)
QUARTER_ENDS: Sequence[str] = ("2025-12-31", "2026-03-31", "2026-06-30", "2026-09-30")

#: Fields a quarterly row must carry for the TTM to be a real four-quarter sum.
SUMMED_FIELDS: Sequence[str] = (
    "revenue", "gross_profit", "operating_income", "ebit", "ebitda", "net_income",
    "depreciation_amortization", "capex", "operating_cash_flow", "free_cash_flow",
    "interest_expense", "income_tax", "stock_based_compensation",
)


def quarter_row(
    end: str,
    ttm,
    *,
    scale: float = 0.25,
    period_type: str = "quarterly",
) -> FinancialStatement:
    """One quarterly statement carrying ``scale`` of the TTM's values."""
    stmt = FinancialStatement(
        period_end=end,
        period_type=period_type,
        currency=getattr(ttm, "currency", "USD"),
        shares_outstanding=getattr(ttm, "shares_outstanding", None),
    )
    for name in SUMMED_FIELDS:
        value = getattr(ttm, name, None)
        setattr(stmt, name, None if value is None else float(value) * scale)
    return stmt


def production_shaped(
    data,
    *,
    ends: Iterable[str] = QUARTER_ENDS,
    quote: datetime = QUOTE_INSTANT,
    register: bool = True,
):
    """Return a copy of ``data`` that the production SOLVED path can accept."""
    from data.normalizer import FinancialNormalizer

    ends = tuple(ends)
    d = copy.deepcopy(data)
    d.source = DataSource.YAHOO_FINANCE
    d.market.price_timestamp = quote
    for stmt in d.annual_income:
        stmt.period_end = ends[-1]
    quarters = [quarter_row(end, d.ttm) for end in ends]
    d.quarterly_income = quarters
    rebuilt = FinancialNormalizer.compute_ttm_from_quarters(quarters)
    assert rebuilt is not None
    d.ttm = rebuilt
    # T364 / T366: production authority is acquisition, not a label. This helper
    # stands in for a provider response, so it makes the same *claim* a provider
    # makes; the claim seals on first read, which is after the test's own
    # mutations. Tests that need a record sealed at this exact instant call
    # ``as_provider_record`` explicitly.
    if register:
        open_claim(d, provider="test-fixture", detail="production_shaped")
    return d


def eligibility_evidence():
    """The evidence arguments ``check_solved_eligibility`` now requires.

    T364 / D removed the fail-open defaults: omitting these is a refusal, not a
    pass. Tests that are about some *other* clause spread this in so the other
    clauses are genuinely satisfied and a failure stays attributable.
    """
    return dict(
        ttm_provenance={
            "kind": "quarterly_sum",
            "verified_against_quarters": True,
            "annual_evidence": [],
            "imputed_fields": [],
        },
        ttm_integrity={
            "quarters_available": 4,
            "usable": True,
            "blocking_codes": [],
            "omitted_quarters": [],
            "ambiguous_period_rows": [],
            "lags_latest_quarter": False,
        },
        share_count_audit={"verified": True},
        acquisition=sealed_acquisition_record(),
    )


def genuine_evidence(
    *,
    window_end: str = QUARTER_ENDS[-1],
    shares: float = 100.0,
    per_quarter: dict | None = None,
    acquisition_kind: str = "provider",
):
    """A serialized evidence block shaped like the model's own.

    T364 makes the final gate re-derive its verdicts from the evidence's inputs
    (the four source rows, the share candidates, the acquisition record), so a
    hand-written fixture that carries only booleans no longer resembles a
    genuine block. This builds one that does, so a test can then break exactly
    the input it means to test.
    """
    # Defaults match the serialized record the T360 gate fixtures use
    # (revenue 1000, shares 100), so the gate's facts cross-check agrees with
    # the evidence and a test can still break exactly the input it targets.
    values = dict(per_quarter or {"revenue": 250.0, "operating_cash_flow": 300.0,
                                 "capex": -50.0, "free_cash_flow": 250.0})
    rows = [
        {"period_end": end, "period_type": "quarterly", "values": dict(values)}
        for end in QUARTER_ENDS
    ]
    reported = {name: value * 4 for name, value in values.items()}
    bound_facts = qualification_facts(rows=rows, reported=reported, shares=shares)
    return {
        "demo_input": False,
        # T366: a serialized record must be authentic (MAC over the sealed
        # fingerprint), not merely carry ``kind="provider"``. Tests that want a
        # forged record pass ``tamper=...`` to ``serialized_acquisition``.
        # T368: it must also be sealed to the facts below.
        "acquisition": serialized_acquisition(
            kind=acquisition_kind, detail="genuine-evidence", facts=bound_facts
        ),
        "qualification_facts": bound_facts,
        "ttm_provenance": {
            "kind": "quarterly_sum",
            "period_end": f"TTM({window_end})",
            "window_end": window_end,
            "verified_against_quarters": True,
            "imputed_fields": [],
            "annual_evidence": [],
            "construction_evidence": "derivation_method+recompute",
        },
        "ttm_window": {
            "quarters_available": 4,
            "window_end": window_end,
            "audited_window_end": window_end,
            "ttm_period_end": f"TTM({window_end})",
            "label_contradicts_window": False,
            "latest_quarter_end": window_end,
            "lags_latest_quarter": False,
            "omitted_quarters": [],
            "ambiguous_period_rows": [],
            "blocking_codes": [],
            "window_rows": [
                {"period_end": end, "period_type": "quarterly"} for end in QUARTER_ENDS
            ],
            "non_quarterly_window_rows": [],
        },
        "ttm_recompute": {
            "matches": True,
            "window_end": window_end,
            "field_gaps": {name: 0.0 for name in values},
            "fields": list(values),
            "rows": rows,
            "reported": reported,
            "totals": dict(reported),
        },
        "share_count": {
            "consumed": shares,
            "verified": True,
            "tolerance": 0.01,
            "matched_source": "quarterly_income[newest]",
            "max_relative_deviation": 0.0,
            "authoritative_sources": ["quarterly_income[newest]"],
            "candidates": [
                {"source": "quarterly_income[newest]",
                 "caliber": "period_end_statement", "value": shares,
                 "period_end": window_end, "authoritative": True,
                 "relative_deviation": 0.0},
                {"source": "market.shares_outstanding",
                 "caliber": "market_implied", "value": shares,
                 "period_end": "", "authoritative": False,
                 "relative_deviation": 0.0},
            ],
        },
    }


def as_provider_record(data, *, detail: str = "test-fixture"):
    """Stand in for a provider response: claim and seal a production acquisition.

    This is the provider *seam*: it performs the same ``claim`` + ``finalize``
    pair ``YahooFinanceProvider`` performs, so a test can say "the provider
    handed us this record". A test that means "a caller built this" must not call
    it - that asymmetry is the boundary the negative tests exercise.

    Note that a claim seals the data **as it is now**: call this after any
    fixture surgery, never before, or the authority is bound to the wrong values.
    """
    open_claim(data, provider="test-fixture", detail=detail)
    seal = finalize(data)
    assert seal is not None and not seal.pending, "provider seam produced no seal"
    return data


def restamp(data, *, detail: str = "test-fixture"):
    """Re-issue the pending provider claim after fixture surgery (T372).

    A provider stamps the values it vouches for *before* it hands the record
    over. A fixture that rewrites provider-supplied fields after the claim is
    simulating the provider, not the caller, so it must claim again - otherwise
    ``finalize`` correctly refuses to seal data the claim never covered.
    """
    open_claim(data, provider="test-fixture", detail=detail)
    return data


def seal_if_production(data, *, detail: str = "test-run"):
    """Seal a shaped record at the point of use, unless it is demo data.

    Modules whose subject is *not* acquisition shape a fixture and then mutate it
    (net debt, period ends, quarter rows). Since T366 the seal is bound to the
    exact data, so it has to happen after the last mutation - this helper is
    called immediately before the model runs. A demo record keeps its synthetic
    origin and stays refused.
    """
    from data.acquisition import ACQUISITION_SYNTHETIC, acquisition_of

    if acquisition_of(data).kind == ACQUISITION_SYNTHETIC:
        return data
    return as_provider_record(data, detail=detail)


def as_synthetic_record(data, *, detail: str = "test-fixture"):
    """Mark a record as demo data (no production authority, by construction)."""
    record_synthetic(data, provider="test-fixture", detail=detail)
    finalize(data)
    return data


def _stub_data():
    """A minimal fingerprintable object for records that outlive their data."""
    from types import SimpleNamespace

    return SimpleNamespace(ticker="TEST-FIXTURE")


def qualification_facts(
    *,
    rows: Sequence[dict],
    reported: dict,
    shares: float,
) -> dict:
    """The qualification-facts projection a record is sealed to (T368).

    Shaped exactly like ``data.acquisition.qualification_facts`` output, which is
    what lets a fixture record bind the facts its evidence carries.
    """
    from data.acquisition import project_facts

    return project_facts(
        rows=rows,
        reported=reported,
        shares=shares,
        window_end=str(rows[-1].get("period_end") or "") if rows else None,
    )


def sealed_acquisition_record(
    *, detail: str = "serialized-acquisition", facts: dict | None = None
):
    """An authentic sealed ``AcquisitionRecord`` for evidence arguments."""
    stub = _stub_data()
    record = open_claim_with_facts(stub, provider="test-fixture", detail=detail, facts=facts)
    assert record is not None
    return record


def serialized_acquisition(
    *,
    kind: str = ACQUISITION_PROVIDER,
    detail: str = "serialized-acquisition",
    tamper: dict | None = None,
    facts: dict | None = None,
):
    """A serialized acquisition record for final-gate evidence fixtures.

    ``tamper`` mutates the serialized fields *after* signing, which is exactly
    what a caller forging evidence would be able to do - and which must not
    verify. ``facts`` binds the record to the qualification facts the evidence
    will carry (T368 / T367-5); omit it and the gate refuses the mismatch.
    """
    stub = _stub_data()
    if kind == ACQUISITION_SYNTHETIC:
        record_synthetic(stub, provider="test-fixture", detail=detail)
        record = finalize(stub)
    else:
        record = open_claim_with_facts(
            stub, provider="test-fixture", detail=detail, facts=facts
        )
    assert record is not None
    payload = record.as_dict()
    if tamper:
        payload.update(tamper)
    return payload


def rebuild_after(data, mutate):
    """Apply ``mutate`` to every quarterly row, then re-derive the TTM.

    A test that wants to change a consumed figure must change it *at the source*
    as well: the construction clause recomputes the TTM from the quarterly rows,
    so a mutation applied only to the TTM is (correctly) read as an unproven
    figure rather than as a changed input.
    """
    from data.normalizer import FinancialNormalizer

    for stmt in data.quarterly_income:
        mutate(stmt)
    rebuilt = FinancialNormalizer.compute_ttm_from_quarters(list(data.quarterly_income))
    assert rebuilt is not None
    data.ttm = rebuilt
    # T370: a pending claim seals the data it was opened for, so a fixture that
    # mutates a copy re-opens the claim afterwards - the same "claim as late as
    # possible" rule the provider seam follows (T366). Otherwise the record is
    # simply not production-shaped and the case would fail on provenance rather
    # than on the gate it is meant to exercise.
    open_claim(data, provider="test-fixture", detail="rebuild_after")
    return data
