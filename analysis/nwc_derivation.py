"""T142 — isolated, fail-closed Operating NWC / ΔNWC derivation.

Derives Operating NWC at two instant balance-sheet snapshots and ΔNWC between them, using an
explicit taxonomy-qualified allowlist. The result is **derived** financial evidence — never
directly reported SEC evidence — and mints no trust, attestation, signature or qualification.

Pure and isolated: it does not integrate with SEC ingestion, the qualification builder,
``qualify_derived_fcf``, signing, valuation, Telegram or the dashboard.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Mapping, Optional, Sequence, Tuple

_TAX = "us-gaap"

#: Operating current assets (included). ``OtherAssetsCurrent`` is NOT auto-classified.
_OP_ASSETS = frozenset({
    (_TAX, "AccountsReceivableNetCurrent"),
    (_TAX, "AccountsReceivableGrossCurrent"),
    (_TAX, "ReceivablesNetCurrent"),
    (_TAX, "InventoryNet"),
    (_TAX, "PrepaidExpenseCurrent"),
})
#: Operating current liabilities (included, subtracted). ``OtherLiabilitiesCurrent`` is NOT
#: auto-classified.
_OP_LIABILITIES = frozenset({
    (_TAX, "AccountsPayableCurrent"),
    (_TAX, "AccountsPayableTradeCurrent"),
    (_TAX, "AccruedLiabilitiesCurrent"),
    (_TAX, "ContractWithCustomerLiabilityCurrent"),
    (_TAX, "DeferredRevenueCurrent"),
})
#: Explicit financing / non-operating items (excluded from Operating NWC).
_EXCLUDED = frozenset({
    (_TAX, "CashAndCashEquivalentsAtCarryingValue"),
    (_TAX, "ShortTermInvestments"),
    (_TAX, "MarketableSecuritiesCurrent"),
    (_TAX, "AvailableForSaleSecuritiesCurrent"),
    (_TAX, "DebtCurrent"),
    (_TAX, "ShortTermBorrowings"),
    (_TAX, "ShortTermDebt"),
    (_TAX, "CommercialPaper"),
    (_TAX, "LongTermDebtCurrent"),
    (_TAX, "FinanceLeaseLiabilityCurrent"),
})
#: Broad aggregates that must NOT be used as a fallback.
_BROAD = frozenset({(_TAX, "AssetsCurrent"), (_TAX, "LiabilitiesCurrent")})
#: Current items whose operating nature cannot be established from taxonomy alone → refuse.
_UNCLASSIFIED = frozenset({(_TAX, "OtherAssetsCurrent"), (_TAX, "OtherLiabilitiesCurrent")})
#: Economic-overlap groups: at most one member may be counted per snapshot (else refuse).
_OVERLAP_GROUPS = (
    ("AMBIGUOUS_AR", frozenset({
        (_TAX, "AccountsReceivableNetCurrent"),
        (_TAX, "AccountsReceivableGrossCurrent"),
        (_TAX, "ReceivablesNetCurrent"),
    })),
    ("AMBIGUOUS_AP", frozenset({
        (_TAX, "AccountsPayableCurrent"),
        (_TAX, "AccountsPayableTradeCurrent"),
    })),
    ("AMBIGUOUS_CONTRACT_LIABILITY", frozenset({
        (_TAX, "ContractWithCustomerLiabilityCurrent"),
        (_TAX, "DeferredRevenueCurrent"),
    })),
)
_CORE_ASSET = frozenset({"AccountsReceivableNetCurrent", "AccountsReceivableGrossCurrent", "ReceivablesNetCurrent"})
_CORE_LIABILITY = frozenset({"AccountsPayableCurrent", "AccountsPayableTradeCurrent"})


@dataclass(frozen=True)
class NWCResult:
    ok: bool
    current_nwc: Optional[float] = None
    previous_nwc: Optional[float] = None
    delta_nwc: Optional[float] = None
    current_period_end: Optional[date] = None
    previous_period_end: Optional[date] = None
    currency: Optional[str] = None
    unit: Optional[str] = None
    included_concepts: Tuple[Tuple[str, str], ...] = ()
    excluded_concepts: Tuple[Tuple[str, str], ...] = ()
    source_accessions: Tuple[str, ...] = ()
    availability: Optional[datetime] = None
    calculation_method: str = "operating_nwc_current_minus_previous"
    derived: bool = True
    reasons: Tuple[str, ...] = ()


def _refuse(code: str) -> NWCResult:
    return NWCResult(ok=False, reasons=(code,))


def _cik(v: Any) -> str:
    return str(v or "").strip().lstrip("0") or "0"


def _key(o: Any) -> Tuple[str, str]:
    p = o.provenance
    return (str(getattr(p, "taxonomy", "") or ""), str(getattr(p, "concept", "") or ""))


def _validate_snapshot(obs: Sequence[Any], *, cik: str, currency: str, as_of: datetime, label: str):
    facts = tuple(obs or ())
    if not facts:
        return None, f"NO_{label}_FACTS"
    period_end = None
    by_key: dict = {}
    for o in facts:
        p = o.provenance
        if getattr(p, "period_start", None) is not None:
            return None, f"DURATION_FACT_REFUSED:{p.concept}"
        if getattr(p, "period_end", None) is None:
            return None, f"INVALID_INSTANT_FACT:{p.concept}"
        if _cik(p.cik) != cik:
            return None, "CIK_MISMATCH"
        if str(getattr(p, "unit", "") or "") != currency:
            return None, f"UNIT_MISMATCH:{p.concept}"
        if o.availability is None:
            return None, f"AVAILABILITY_MISSING:{p.concept}"
        if o.availability > as_of:
            return None, f"FUTURE_AVAILABILITY:{p.concept}"
        if tuple(getattr(p, "dimensions", ()) or ()):
            return None, f"DIMENSION_INCOMPATIBLE:{p.concept}"
        if period_end is None:
            period_end = p.period_end
        elif p.period_end != period_end:
            return None, "PERIOD_END_INCONSISTENT"
        by_key.setdefault(_key(o), []).append(o)

    resolved: dict = {}
    for key, group in by_key.items():
        if len({round(float(o.value), 6) for o in group}) == 1:
            resolved[key] = group[0]
            continue
        amended = [o for o in group if str(getattr(o.provenance, "form", "") or "").endswith("/A")]
        if len(amended) == 1 and amended[0].availability == max(o.availability for o in group):
            resolved[key] = amended[0]
            continue
        return None, f"AMBIGUOUS_AMENDMENT:{key[1]}"
    return (resolved, period_end), None


def _operating_nwc(resolved: Mapping[Tuple[str, str], Any]):
    # Reject economic overlap: two members of one group double-count a single balance.
    for code, group in _OVERLAP_GROUPS:
        present = sorted(k[1] for k in resolved if k in group)
        if len(present) > 1:
            return None, (), (), f"{code}:{'+'.join(present)}"
    assets: list = []
    liabilities: list = []
    included: list = []
    excluded: list = []
    asset_concepts = set()
    liability_concepts = set()
    for key, o in resolved.items():
        if key in _OP_ASSETS:
            assets.append(float(o.value))
            asset_concepts.add(key[1])
            included.append(key)
        elif key in _OP_LIABILITIES:
            liabilities.append(float(o.value))
            liability_concepts.add(key[1])
            included.append(key)
        elif key in _EXCLUDED:
            excluded.append(key)
        elif key in _BROAD:
            return None, (), (), f"BROAD_AGGREGATE_REFUSED:{key[1]}"
        elif key in _UNCLASSIFIED:
            return None, (), (), f"UNCLASSIFIED_COMPONENT:{key[1]}"
        else:
            return None, (), (), f"UNKNOWN_COMPONENT:{key[1]}"
    if not (asset_concepts & _CORE_ASSET):
        return None, (), (), "MISSING_AR"
    if not (liability_concepts & _CORE_LIABILITY):
        return None, (), (), "MISSING_AP"
    nwc = sum(assets) - sum(liabilities)
    return nwc, tuple(included), tuple(excluded), None


def derive_delta_nwc(
    current_observations: Sequence[Any],
    previous_observations: Sequence[Any],
    *,
    target_cik: Any,
    target_currency: Any,
    as_of: datetime,
) -> NWCResult:
    if not str(target_cik or "").strip():
        return _refuse("TARGET_CIK_REQUIRED")
    if not str(target_currency or "").strip():
        return _refuse("TARGET_CURRENCY_REQUIRED")
    if not isinstance(as_of, datetime):
        return _refuse("AS_OF_INVALID")
    cik = _cik(target_cik)
    currency = str(target_currency)

    cur, err = _validate_snapshot(current_observations, cik=cik, currency=currency, as_of=as_of, label="CURRENT")
    if err:
        return _refuse(err)
    prev, err = _validate_snapshot(previous_observations, cik=cik, currency=currency, as_of=as_of, label="PREVIOUS")
    if err:
        return _refuse(err)

    cur_nwc, cur_incl, cur_excl, err = _operating_nwc(cur[0])
    if err:
        return _refuse(err)
    prev_nwc, prev_incl, prev_excl, err = _operating_nwc(prev[0])
    if err:
        return _refuse(err)

    if cur[1] == prev[1]:
        return _refuse("SAME_PERIOD_END")
    if cur[1] < prev[1]:
        return _refuse("PERIOD_ORDER_INVALID")

    accessions = tuple(sorted({o.provenance.accession_number for o in list(cur[0].values()) + list(prev[0].values())}))
    availability = max(o.availability for o in list(cur[0].values()) + list(prev[0].values()))
    return NWCResult(
        ok=True,
        current_nwc=cur_nwc,
        previous_nwc=prev_nwc,
        delta_nwc=cur_nwc - prev_nwc,
        current_period_end=cur[1],
        previous_period_end=prev[1],
        currency=currency,
        unit=currency,
        included_concepts=tuple(sorted(set(cur_incl) | set(prev_incl))),
        excluded_concepts=tuple(sorted(set(cur_excl) | set(prev_excl))),
        source_accessions=accessions,
        availability=availability,
    )


__all__ = ["NWCResult", "derive_delta_nwc"]
