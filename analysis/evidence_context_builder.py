"""T25 — authoritative production evidence-context builder.

This module is the single production entry point for turning M1–M5 evidence into
the context consumed by the reverse-DCF qualification gate. It never fabricates
facts: if no genuine context or qualified snapshot is supplied, it returns an
explicit ``UNAVAILABLE_NO_EVIDENCE`` result and the valuation stays unqualified.

The builder validates the supplied evidence against the valuation data before it
is accepted. A context whose qualified revenue/shares/FCF differ from the
statement values is refused, so a caller cannot pair genuine evidence with
different financial data.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timezone
import hashlib
import json
from typing import Any, Dict, Mapping, Optional, Sequence, Tuple

from config import CURRENCY_RISK_FREE_RATES
from analysis.valuation_input_identity import canonical_json
from analysis.valuation_qualification import (
    QualificationStatus,
    ValuationEvidenceContext,
    qualify_valuation_inputs,
)



#: Currencies the engine can price and discount explicitly. A currency outside
#: this set is not silently treated as USD; it is a qualification refusal.
SUPPORTED_CURRENCIES = frozenset(CURRENCY_RISK_FREE_RATES)

EVIDENCE_CONTEXT_IDENTITY_SCHEMA = "t33-evidence-context-identity-v1"

#: Test-only RSA public key used to verify attestations produced by the isolated
#: test-support module. Production has no signing key or issuance path: until a
#: genuine M1-M5 ingestion boundary exists, ordinary callers cannot produce an
#: attestation and their contexts remain unqualified. The private half lives
#: only in tests/support/t33_provenance.py.
_ATTESTATION_PUBLIC_N = 27355147342938637193319307408940603888535545545205231222115513930713380865706866529358590736491449258036143044861381549221638334827000941274770493213037435897472297653543345367467822018784479604620218883075227590058897799670836048365111839245860310943196831595297813136734435638597361537164735758958884726274471899960160679284315684507773160782781782616430550846155828350681844474691190465978702060151182559279982754360613009895911149473712638212685580346965844979416369895413560426037904426218868264029356180884856527539483299096391472240140128489042129033037439055681031851520114979389141110638508564067370255836849
_ATTESTATION_PUBLIC_E = 65537


def _normalise_currency(value: Any) -> Optional[str]:
    if value is None:
        return None
    text = str(value).strip().upper()
    return text or None


def evidence_context_payload(context: Any) -> Dict[str, Any]:
    """Canonical, type-safe payload of the *entire* evidence context.

    The source-record MAC in T31 covered only source metadata, so an attestation
    remained valid after observation values, mappings, ticker, cutoff or
    currency changed. This payload deliberately includes every field that can
    affect qualification, including the complete observation and mapping
    structures and the source records themselves.
    """
    return {
        "schema": EVIDENCE_CONTEXT_IDENTITY_SCHEMA,
        "ticker": getattr(context, "ticker", None),
        "security_identifier": getattr(context, "security_identifier", None),
        "fx_conversions": getattr(context, "fx_conversions", None),
        "cutoff": getattr(context, "cutoff", None),
        "share_basis": getattr(context, "share_basis", None),
        "share_concept": getattr(context, "share_concept", None),
        "currency": getattr(context, "currency", None),
        "policy": getattr(context, "policy", None),
        "require_concept_mapping": getattr(context, "require_concept_mapping", None),
        "facts": getattr(context, "facts", None),
        "mappings": getattr(context, "mappings", None),
        "derived": getattr(context, "derived", None),
        "derived_mappings": getattr(context, "derived_mappings", None),
        "source_records": getattr(context, "source_records", None),
        "provenance_digest": getattr(context, "provenance_digest", None),
        "valuation_input_digest": getattr(context, "valuation_input_digest", None),
    }


def evidence_context_digest(context: Any) -> str:
    """SHA-256 of the complete canonical evidence payload (type-tagged JSON)."""
    return hashlib.sha256(canonical_json(evidence_context_payload(context)).encode("utf-8")).hexdigest()


def valuation_data_digest(data: Any, *, cutoff: Any = None) -> str:
    """Fingerprint of the exact financial/market data a valuation consumes.

    This is a *data binding*, not a source attestation: the evidence context is
    signed separately.  It prevents a context from being reused after annual,
    quarterly, TTM or market values have changed.
    """
    from analysis.valuation_input_identity import valuation_data_fingerprint

    return valuation_data_fingerprint(data, valuation_cutoff=cutoff)


class ProvenanceAttestation:
    """RSA-signed attestation over the complete evidence context.

    This object is a *verifier*, not a mint. It contains only a signature; a
    caller can construct an arbitrary signature, but verification fails unless
    the signature was produced by the isolated test-support private key. The
    production module has no signing key and no issuance helper.
    """

    __slots__ = ("_signature",)

    def __init__(self, signature: Any) -> None:
        if not isinstance(signature, str) or not signature:
            raise ValueError("provenance attestation requires a signature")
        object.__setattr__(self, "_signature", signature)

    def verify(self, context: Any) -> bool:
        try:
            digest = int(evidence_context_digest(context), 16)
            signature = int(self._signature, 16)
            return 0 < signature < _ATTESTATION_PUBLIC_N and pow(
                signature, _ATTESTATION_PUBLIC_E, _ATTESTATION_PUBLIC_N
            ) == digest
        except Exception:  # noqa: BLE001 - malformed attestation is a refusal
            return False


def _statement_currencies(data: Any) -> Tuple[str, ...]:
    values = []
    ttm = getattr(data, "ttm", None)
    if ttm is not None:
        values.append(_normalise_currency(getattr(ttm, "currency", None)))
    for attr in ("annual_income", "quarterly_income"):
        for stmt in getattr(data, attr, None) or []:
            values.append(_normalise_currency(getattr(stmt, "currency", None)))
    return tuple(v for v in values if v is not None)


def currency_consistency(data: Any, context: Any = None) -> Dict[str, Any]:
    """Recompute currency consistency from the actual normalized inputs.

    Missing/unknown currency, missing evidence currency, or any disagreement is
    a refusal. There is no implicit USD default and no trust in a serialized
    ``currency_mismatch`` list.
    """
    market = getattr(getattr(data, "market", None), "currency", None)
    market_currency = _normalise_currency(market)
    statement_currencies = _statement_currencies(data)
    ttm = getattr(data, "ttm", None)
    ttm_currency = _normalise_currency(getattr(ttm, "currency", None)) if ttm is not None else None
    evidence_currency = _normalise_currency(getattr(context, "currency", None)) if context is not None else None
    errors = []
    if market_currency is None:
        errors.append("MARKET_CURRENCY_MISSING")
    if ttm is None or ttm_currency is None:
        errors.append("TTM_CURRENCY_MISSING")
    for attr in ("annual_income", "quarterly_income"):
        for stmt in getattr(data, attr, None) or []:
            if _normalise_currency(getattr(stmt, "currency", None)) is None:
                errors.append("STATEMENT_CURRENCY_MISSING")
    if not statement_currencies:
        errors.append("STATEMENT_CURRENCY_MISSING")
    if context is not None and evidence_currency is None:
        errors.append("EVIDENCE_CURRENCY_MISSING")

    source_units: list[str] = []
    observation_units: list[str] = []
    if context is not None:
        records = getattr(context, "source_records", None) or {}
        if not isinstance(records, Mapping) or not records:
            errors.append("SOURCE_RECORDS_MISSING")
        elif isinstance(records, Mapping):
            for accession, record in sorted(records.items(), key=lambda item: str(item[0])):
                unit = _normalise_currency(
                    record.get("unit") if isinstance(record, Mapping) else None
                )
                if unit is None:
                    errors.append(f"SOURCE_UNIT_MISSING:{accession}")
                else:
                    source_units.append(unit)
        for obs in _all_observations(context):
            provenance = getattr(obs, "provenance", None)
            unit = _normalise_currency(getattr(provenance, "unit", None))
            if unit is None:
                errors.append("OBSERVATION_UNIT_MISSING")
            else:
                observation_units.append(unit)
        if evidence_currency is not None:
            for unit in sorted(set(source_units)):
                if unit != evidence_currency:
                    errors.append(f"CURRENCY_SOURCE_UNIT_MISMATCH:{unit}!={evidence_currency}")
            for unit in sorted(set(observation_units)):
                if unit != evidence_currency:
                    errors.append(f"CURRENCY_OBSERVATION_UNIT_MISMATCH:{unit}!={evidence_currency}")

    currencies = tuple(
        dict.fromkeys(
            [c for c in (market_currency, evidence_currency) if c is not None]
            + list(statement_currencies)
            + source_units
            + observation_units
        )
    )
    for currency in currencies:
        if currency not in SUPPORTED_CURRENCIES:
            errors.append(f"UNKNOWN_CURRENCY:{currency}")
    if len(currencies) > 1:
        errors.append("CURRENCY_MISMATCH:" + ",".join(sorted(currencies)))
    return {
        "ok": not errors,
        "market_currency": market_currency,
        "statement_currencies": list(statement_currencies),
        "evidence_currency": evidence_currency,
        "source_units": list(dict.fromkeys(source_units)),
        "observation_units": list(dict.fromkeys(observation_units)),
        "currencies": list(currencies),
        "errors": list(dict.fromkeys(errors)),
    }

@dataclass(frozen=True)
class EvidenceBuildResult:
    status: str
    context: Optional[ValuationEvidenceContext] = None
    snapshot: Any = None
    reasons: Tuple[str, ...] = ()
    fingerprint: Optional[str] = None

    @property
    def ok(self) -> bool:
        return self.status == "QUALIFIED" and (self.context is not None or self.snapshot is not None)


def _aware(value: Any) -> bool:
    return isinstance(value, datetime) and value.tzinfo is not None and value.utcoffset() is not None


def _finite(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _close(left: Any, right: Any, *, tol: float = 1e-12) -> bool:
    if not (_finite(left) and _finite(right)):
        return False
    scale = max(1.0, abs(float(left)), abs(float(right)))
    return abs(float(left) - float(right)) <= max(1e-6, tol * scale)


def _statement_values(data: Any) -> Dict[str, Any]:
    ttm = getattr(data, "ttm", None)
    return {
        "revenue": getattr(ttm, "revenue", None),
        "shares_outstanding": getattr(ttm, "shares_outstanding", None),
        "free_cash_flow": getattr(ttm, "free_cash_flow", None),
    }


def _value_mismatches(qualified: Any, data: Any) -> Tuple[str, ...]:
    values = _statement_values(data)
    out = []
    for name in ("revenue", "shares_outstanding", "free_cash_flow"):
        ev = qualified.value_of(name)
        actual = values.get(name)
        if name == "free_cash_flow" and ev is None:
            # The aggregate may not be stored; bind the model's FCF to the
            # qualified components instead (OCF + capex), not to an unchecked
            # statement value.
            verdict = qualified.verdicts.get("free_cash_flow")
            comps = getattr(verdict, "components", ()) if verdict is not None else ()
            if comps and all(c.qualified_value is not None for c in comps):
                ev = float(sum(float(c.qualified_value) for c in comps))
        if ev is None:
            continue
        if actual is None or not _close(ev, actual):
            out.append(f"EVIDENCE_VALUE_MISMATCH:{name}")
    # T29: bind each FCF source to the cash-flow field the model consumes.
    ttm = getattr(data, "ttm", None)
    fcf = qualified.get("free_cash_flow")
    components = getattr(fcf, "components", ()) if fcf is not None else ()
    field_for = {
        "operating_cash_flow": "operating_cash_flow",
        "capex": "capex",
        "capital_expenditure": "capex",
    }
    seen = set()
    for comp in components or ():
        field = field_for.get(comp.input_name)
        if field is None:
            continue
        seen.add(comp.input_name)
        actual = getattr(ttm, field, None)
        if comp.qualified_value is None or actual is None or not _close(comp.qualified_value, actual):
            out.append(f"EVIDENCE_COMPONENT_MISMATCH:{comp.input_name}")
    if {"operating_cash_flow", "capex"} <= seen and ttm is not None:
        by_name = {c.input_name: c.qualified_value for c in components}
        expected = float(by_name.get("operating_cash_flow") or 0.0) + float(by_name.get("capex") or 0.0)
        reported = getattr(ttm, "free_cash_flow", None)
        if reported is not None and not _close(expected, reported):
            out.append("EVIDENCE_FCF_RECONCILIATION_MISMATCH")
    return tuple(out)


def _utc(value: Any) -> Optional[datetime]:
    if not _aware(value):
        return None
    return value.astimezone(timezone.utc)


def _context_ciks(context: ValuationEvidenceContext) -> set:
    ciks = set()
    for group in (context.facts, context.derived):
        if not isinstance(group, Mapping):
            continue
        for obs in group.values():
            provenance = getattr(obs, "provenance", None)
            cik = getattr(provenance, "cik", None)
            if cik:
                ciks.add(str(cik).lstrip("0") or "0")
    return ciks


def _context_periods(context: ValuationEvidenceContext) -> set:
    periods = set()
    for group in (context.facts, context.derived):
        if not isinstance(group, Mapping):
            continue
        for obs in group.values():
            provenance = getattr(obs, "provenance", None)
            period = getattr(provenance, "period_end", None)
            if period is not None:
                periods.add(period.isoformat() if hasattr(period, "isoformat") else str(period))
    return periods


def _statement_periods(data: Any) -> set:
    periods = set()
    ttm = getattr(data, "ttm", None)
    for stmt in [ttm, *(getattr(data, "annual_income", None) or [])]:
        period = getattr(stmt, "period_end", None)
        if period:
            periods.add(period.isoformat() if hasattr(period, "isoformat") else str(period))
    return periods


_SHARE_BASIS_CONCEPTS = {
    "ttm": {
        "EntityCommonStockSharesOutstanding",
        "CommonStockSharesOutstanding",
        "SharesOutstanding",
    },
    "period_end": {
        "EntityCommonStockSharesOutstanding",
        "CommonStockSharesOutstanding",
        "SharesOutstanding",
    },
    "basic": {"WeightedAverageNumberOfSharesOutstandingBasic"},
    "weighted_average_basic": {"WeightedAverageNumberOfSharesOutstandingBasic"},
    "diluted": {"WeightedAverageNumberOfDilutedSharesOutstanding"},
    "weighted_average_diluted": {"WeightedAverageNumberOfDilutedSharesOutstanding"},
}


def _normalise_basis(value: Any) -> str:
    return str(value or "").strip().lower().replace("-", "_").replace(" ", "_")


def _date_text(value: Any) -> Optional[str]:
    if value is None:
        return None
    return value.isoformat() if hasattr(value, "isoformat") else str(value)


def _provenance_row(observation: Any) -> Dict[str, Any]:
    provenance = getattr(observation, "provenance", None)
    return {
        "cik": getattr(provenance, "cik", None),
        "accession": getattr(provenance, "accession_number", None),
        "form": getattr(provenance, "form", None),
        "filed": _date_text(getattr(provenance, "filed", None)),
        "period_end": _date_text(getattr(provenance, "period_end", None)),
        "concept": getattr(provenance, "concept", None),
        "unit": getattr(provenance, "unit", None),
        "source_evidence_id": getattr(provenance, "source_evidence_id", None),
        "source_sha256": getattr(provenance, "source_sha256", None),
        "taxonomy": getattr(provenance, "taxonomy", None),
    }


def _all_observations(context: Any):
    for group_name in ("facts", "derived"):
        group = getattr(context, group_name, None) or {}
        if not isinstance(group, Mapping):
            continue
        for value in group.values():
            if isinstance(value, Mapping):
                for obs in value.values():
                    yield obs
            else:
                yield value


def context_provenance_digest(context: Any) -> str:
    """Tamper-evident digest of the exact provenance carried by a context."""
    rows: Dict[str, Any] = {}
    for group_name in ("facts", "derived"):
        group = getattr(context, group_name, None) or {}
        if not isinstance(group, Mapping):
            continue
        if group_name == "facts":
            rows[group_name] = {str(k): _provenance_row(v) for k, v in sorted(group.items())}
        else:
            rows[group_name] = {
                str(k): {str(sk): _provenance_row(sv) for sk, sv in sorted(v.items())}
                for k, v in sorted(group.items())
                if isinstance(v, Mapping)
            }
    return hashlib.sha256(
        json.dumps(rows, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    ).hexdigest()


def _market_input_issues(data: Any, cutoff: Any = None) -> Tuple[str, ...]:
    """Validate the market observations that feed the reverse-DCF answer."""
    import math

    market = getattr(data, "market", None)
    if market is None:
        return ("MARKET_SNAPSHOT_MISSING",)
    issues: list[str] = []
    price = getattr(market, "current_price", None)
    if price is None:
        issues.append("MARKET_PRICE_MISSING")
    elif not isinstance(price, (int, float)) or not math.isfinite(float(price)) or float(price) <= 0:
        issues.append("MARKET_PRICE_INVALID")
    for name in ("beta", "risk_free_rate"):
        value = getattr(market, name, None)
        if value is not None and (
            not isinstance(value, (int, float)) or not math.isfinite(float(value))
        ):
            issues.append(f"MARKET_{name.upper()}_INVALID")
    for name in ("total_debt", "cash_and_equivalents", "net_debt", "market_cap"):
        value = getattr(market, name, None)
        if value is not None and (
            not isinstance(value, (int, float)) or not math.isfinite(float(value))
        ):
            issues.append(f"MARKET_{name.upper()}_INVALID")
    debt = getattr(market, "total_debt", None)
    cash = getattr(market, "cash_and_equivalents", None)
    net_debt = getattr(market, "net_debt", None)
    if all(isinstance(v, (int, float)) for v in (debt, cash, net_debt)):
        expected = float(debt) - float(cash)
        tolerance = max(1_000_000.0, abs(float(net_debt)) * 0.01)
        if abs(expected - float(net_debt)) > tolerance:
            issues.append("MARKET_NET_DEBT_INCONSISTENT")
    market_cap = getattr(market, "market_cap", None)
    shares = getattr(data, "ttm", None)
    shares = getattr(shares, "shares_outstanding", None) if shares is not None else None
    if all(isinstance(v, (int, float)) and float(v) > 0 for v in (market_cap, price, shares)):
        implied_cap = float(price) * float(shares)
        if abs(implied_cap - float(market_cap)) > max(1_000_000.0, abs(implied_cap) * 0.10):
            issues.append("MARKET_CAP_INCONSISTENT")
    timestamp = getattr(market, "price_timestamp", None)
    if timestamp is not None:
        if not _aware(timestamp):
            issues.append("MARKET_PRICE_TIMESTAMP_INVALID")
        elif _aware(cutoff) and _utc(timestamp) > _utc(cutoff):
            issues.append("MARKET_PRICE_TIMESTAMP_FUTURE")
    as_of = getattr(market, "as_of", None)
    if as_of is not None:
        if not _aware(as_of):
            issues.append("MARKET_AS_OF_INVALID")
        elif _aware(cutoff) and _utc(as_of) > _utc(cutoff):
            issues.append("MARKET_AS_OF_FUTURE")
    return tuple(issues)


def _historical_quality_issues(data: Any) -> Tuple[str, ...]:
    """Explicit checks on the annual history the forecast actually consumes."""
    annual = list(getattr(data, "annual_income", None) or [])
    if len(annual) < 2:
        return ("ANNUAL_HISTORY_INSUFFICIENT",)
    periods: list[date] = []
    currencies: set[str] = set()
    issues: list[str] = []
    for statement in annual:
        raw_period = getattr(statement, "period_end", None)
        parsed: Optional[date] = None
        if isinstance(raw_period, datetime):
            parsed = raw_period.date()
        elif isinstance(raw_period, date):
            parsed = raw_period
        elif isinstance(raw_period, str) and raw_period:
            try:
                parsed = date.fromisoformat(raw_period[:10])
            except ValueError:
                parsed = None
        if parsed is None:
            issues.append("ANNUAL_PERIOD_MISSING")
        else:
            periods.append(parsed)
        currency = str(getattr(statement, "currency", "") or "").strip().upper()
        if currency:
            currencies.add(currency)
        revenue = getattr(statement, "revenue", None)
        if revenue is None or not isinstance(revenue, (int, float)) or revenue <= 0:
            issues.append("ANNUAL_REVENUE_INVALID")
        for required in (
            "operating_income",
            "depreciation_amortization",
            "capex",
            "change_in_nwc",
            "income_tax",
            "operating_cash_flow",
            "free_cash_flow",
            "shares_outstanding",
        ):
            if getattr(statement, required, None) is None:
                issues.append(f"ANNUAL_FIELD_MISSING:{required}")
        ocf = getattr(statement, "operating_cash_flow", None)
        capex = getattr(statement, "capex", None)
        fcf = getattr(statement, "free_cash_flow", None)
        if all(isinstance(v, (int, float)) for v in (ocf, capex, fcf)):
            expected = float(ocf) + float(capex)
            tolerance = max(1_000_000.0, abs(float(fcf)) * 0.01)
            if abs(expected - float(fcf)) > tolerance:
                issues.append("ANNUAL_FCF_RECONCILIATION")
    if len(currencies) > 1:
        issues.append("ANNUAL_CURRENCY_MIXED")
    if len(periods) != len(set(periods)):
        issues.append("ANNUAL_PERIOD_DUPLICATE")
    ordered = sorted(set(periods), reverse=True)
    for newer, older in zip(ordered, ordered[1:]):
        # Fiscal years normally sit 11–13 months apart; a larger gap means a
        # missing annual period, not a continuous history.
        if (newer - older).days > 400:
            issues.append("ANNUAL_PERIOD_GAP")
            break
    ttm = getattr(data, "ttm", None)
    ttm_shares = getattr(ttm, "shares_outstanding", None) if ttm is not None else None
    latest_shares = getattr(annual[0], "shares_outstanding", None)
    if (
        isinstance(ttm_shares, (int, float))
        and isinstance(latest_shares, (int, float))
        and float(ttm_shares) > 0
        and float(latest_shares) > 0
        and abs(float(latest_shares) - float(ttm_shares)) > float(ttm_shares) * 0.10
    ):
        issues.append("ANNUAL_SHARES_INCONSISTENT")
    return tuple(dict.fromkeys(issues))


def _validate_context(
    context: ValuationEvidenceContext,
    data: Any,
    *,
    cutoff: Any = None,
    target_cik: Optional[str] = None,
    target_ticker: Optional[str] = None,
    target_share_basis: Optional[str] = None,
) -> EvidenceBuildResult:
    if not _aware(cutoff):
        return EvidenceBuildResult(status="REJECTED", reasons=("TARGET_CUTOFF_INVALID",))
    currency = currency_consistency(data, context)
    if not currency["ok"]:
        return EvidenceBuildResult(
            status="REJECTED",
            reasons=tuple(f"CURRENCY:{reason}" for reason in currency["errors"]),
        )
    if _utc(context.cutoff) != _utc(cutoff):
        return EvidenceBuildResult(status="REJECTED", reasons=("CONTEXT_CUTOFF_MISMATCH",))
    if not target_cik:
        return EvidenceBuildResult(status="REJECTED", reasons=("TARGET_CIK_MISSING",))
    if not target_ticker:
        return EvidenceBuildResult(status="REJECTED", reasons=("TARGET_TICKER_MISSING",))
    if str(getattr(context, "ticker", "") or "").strip().upper() != str(target_ticker).strip().upper():
        return EvidenceBuildResult(status="REJECTED", reasons=("CONTEXT_TICKER_MISMATCH",))
    target_security = str(
        getattr(getattr(data, "market", None), "security_identifier", "") or ""
    ).strip().upper()
    context_security = str(getattr(context, "security_identifier", "") or "").strip().upper()
    if target_security or context_security:
        if not target_security or not context_security or target_security != context_security:
            return EvidenceBuildResult(
                status="REJECTED", reasons=("CONTEXT_SECURITY_IDENTITY_MISMATCH",)
            )
    if getattr(context, "fx_conversions", None):
        # No verified FX conversion provenance exists in M4. Any non-empty
        # conversion payload is unsupported and must fail closed rather than be
        # silently ignored while mixed-currency values are priced.
        return EvidenceBuildResult(
            status="REJECTED", reasons=("FX_CONVERSION_UNSUPPORTED",)
        )
    basis = _normalise_basis(target_share_basis or "ttm")
    context_basis = _normalise_basis(getattr(context, "share_basis", None))
    if not context_basis:
        return EvidenceBuildResult(status="REJECTED", reasons=("CONTEXT_SHARE_BASIS_MISSING",))
    if context_basis != basis:
        return EvidenceBuildResult(status="REJECTED", reasons=("CONTEXT_SHARE_BASIS_MISMATCH",))
    concept = str(getattr(context, "share_concept", "") or "").strip()
    if not concept:
        return EvidenceBuildResult(status="REJECTED", reasons=("CONTEXT_SHARE_CONCEPT_MISSING",))
    share_obs = (context.facts or {}).get("shares_outstanding")
    actual_concept = str(
        getattr(getattr(share_obs, "provenance", None), "concept", "") or ""
    ).strip()
    if actual_concept and concept != actual_concept:
        return EvidenceBuildResult(status="REJECTED", reasons=("CONTEXT_SHARE_CONCEPT_MISMATCH",))
    allowed = _SHARE_BASIS_CONCEPTS.get(basis)
    if allowed is None or actual_concept not in allowed:
        return EvidenceBuildResult(status="REJECTED", reasons=("CONTEXT_SHARE_CONCEPT_MISMATCH",))
    share_period = _date_text(getattr(getattr(share_obs, "provenance", None), "period_end", None))
    ttm_period = _date_text(getattr(getattr(data, "ttm", None), "period_end", None))
    if share_period and ttm_period and share_period != ttm_period:
        return EvidenceBuildResult(status="REJECTED", reasons=("SHARE_PERIOD_MISMATCH",))
    digest = getattr(context, "provenance_digest", None)
    if not digest:
        return EvidenceBuildResult(status="REJECTED", reasons=("CONTEXT_PROVENANCE_DIGEST_MISSING",))
    if digest != context_provenance_digest(context):
        return EvidenceBuildResult(status="REJECTED", reasons=("CONTEXT_PROVENANCE_MISMATCH",))
    records = getattr(context, "source_records", None) or {}
    if not isinstance(records, Mapping) or not records:
        return EvidenceBuildResult(status="REJECTED", reasons=("CONTEXT_SOURCE_RECORDS_MISSING",))
    for obs in _all_observations(context):
        provenance = getattr(obs, "provenance", None)
        accession = str(getattr(provenance, "accession_number", "") or "")
        record = records.get(accession) if accession else None
        if not isinstance(record, Mapping):
            return EvidenceBuildResult(status="REJECTED", reasons=("CONTEXT_SOURCE_RECORD_MISSING",))
        expected_cik = str(record.get("cik") or "").lstrip("0") or "0"
        actual_cik = str(getattr(provenance, "cik", "") or "").lstrip("0") or "0"
        if expected_cik != actual_cik:
            return EvidenceBuildResult(status="REJECTED", reasons=("CONTEXT_SOURCE_CIK_MISMATCH",))
        for field in ("period_end", "filed", "source_sha256", "unit"):
            expected = record.get(field)
            actual = getattr(provenance, field, None)
            if field in ("period_end", "filed"):
                expected = _date_text(expected)
                actual = _date_text(actual)
            if str(expected or "") != str(actual or ""):
                return EvidenceBuildResult(status="REJECTED", reasons=(f"CONTEXT_SOURCE_{field.upper()}_MISMATCH",))
    attestation = getattr(context, "provenance_attestation", None)
    if type(attestation) is not ProvenanceAttestation:
        return EvidenceBuildResult(status="REJECTED", reasons=("CONTEXT_PROVENANCE_UNATTESTED",))
    try:
        attested = attestation.verify(context)
    except Exception:  # noqa: BLE001 - malformed evidence is a refusal
        attested = False
    if not attested:
        return EvidenceBuildResult(status="REJECTED", reasons=("CONTEXT_PROVENANCE_UNATTESTED",))
    ciks = _context_ciks(context)
    if not ciks:
        return EvidenceBuildResult(status="REJECTED", reasons=("CONTEXT_CIK_MISSING",))
    normalized_target = str(target_cik).lstrip("0") or "0"
    if ciks != {normalized_target}:
        return EvidenceBuildResult(status="REJECTED", reasons=("CONTEXT_CIK_MISMATCH",))
    context_periods = _context_periods(context)
    target_periods = _statement_periods(data)
    if context_periods and target_periods and not (context_periods & target_periods):
        return EvidenceBuildResult(status="REJECTED", reasons=("CONTEXT_PERIOD_MISMATCH",))
    ttm_period = getattr(getattr(data, "ttm", None), "period_end", None)
    if ttm_period is not None and context_periods:
        ttm_text = ttm_period.isoformat() if hasattr(ttm_period, "isoformat") else str(ttm_period)
        if ttm_text not in context_periods:
            return EvidenceBuildResult(
                status="REJECTED", reasons=("CONTEXT_TTM_PERIOD_MISMATCH",)
            )
    market = getattr(data, "market", None)
    for field in ("as_of", "price_timestamp"):
        value = getattr(market, field, None)
        if value is not None and _aware(context.cutoff):
            if _utc(value) != _utc(context.cutoff):
                return EvidenceBuildResult(
                    status="REJECTED", reasons=(f"CONTEXT_{field.upper()}_MISMATCH",)
                )
    try:
        qualified = qualify_valuation_inputs(context)
    except Exception as exc:  # noqa: BLE001 - malformed context is a refusal
        return EvidenceBuildResult(
            status="REJECTED",
            reasons=(f"CONTEXT_VALIDATION_ERROR:{type(exc).__name__}",),
        )
    if not qualified.ok:
        return EvidenceBuildResult(
            status="REJECTED",
            reasons=tuple(
                f"{v.input_name}:{v.status.value}" for v in qualified.failed
            ) or ("EVIDENCE_NOT_QUALIFIED",),
        )
    mismatches = _value_mismatches(qualified, data)
    if mismatches:
        return EvidenceBuildResult(status="REJECTED", reasons=mismatches)
    # T35: bind the context to the *entire* data snapshot the model will read,
    # not only the three required facts.  Annual history, market assumptions and
    # every other consumed statement field are covered by this digest.
    provided_digest = getattr(context, "valuation_input_digest", None)
    if not provided_digest:
        return EvidenceBuildResult(
            status="REJECTED", reasons=("VALUATION_INPUT_DIGEST_MISSING",)
        )
    try:
        expected_digest = valuation_data_digest(data, cutoff=context.cutoff)
    except Exception as exc:  # noqa: BLE001 - unrepresentable data is a refusal
        return EvidenceBuildResult(
            status="REJECTED",
            reasons=(f"VALUATION_INPUT_DIGEST_ERROR:{type(exc).__name__}",),
        )
    if str(provided_digest) != expected_digest:
        return EvidenceBuildResult(
            status="REJECTED", reasons=("VALUATION_INPUT_DIGEST_MISMATCH",)
        )
    historical_issues = _historical_quality_issues(data)
    if historical_issues:
        return EvidenceBuildResult(status="REJECTED", reasons=historical_issues)
    market_issues = _market_input_issues(data, context.cutoff)
    if market_issues:
        return EvidenceBuildResult(status="REJECTED", reasons=market_issues)
    return EvidenceBuildResult(
        status="QUALIFIED",
        context=context,
        reasons=(),
        fingerprint=context.cutoff.isoformat() if _aware(context.cutoff) else None,
    )


def validate_snapshot_values(
    snapshot: Any,
    data: Any,
    *,
    target_cik: Optional[str] = None,
    cutoff: Any = None,
) -> Tuple[str, ...]:
    """Compare a qualified M5 snapshot against the caller's target identity."""
    try:
        from analysis.historical_evidence_snapshot import require_qualified

        payload = getattr(snapshot, "payload", None)
        if payload is None:
            return ("SNAPSHOT_MALFORMED",)
        if not target_cik:
            return ("SNAPSHOT_TARGET_CIK_MISSING",)
        if not _aware(cutoff):
            return ("SNAPSHOT_TARGET_CUTOFF_INVALID",)
        normalized_target = str(target_cik).lstrip("0") or "0"
        if str(getattr(payload, "entity_cik", "")).lstrip("0") != normalized_target:
            return ("SNAPSHOT_ENTITY_MISMATCH",)
        if _utc(getattr(payload, "cutoff", None)) != _utc(cutoff):
            return ("SNAPSHOT_CUTOFF_MISMATCH",)
        facts = require_qualified(
            snapshot, cutoff=cutoff, entity_cik=target_cik
        )
        by_name = {fact.name: fact for fact in facts}
        target_periods = _statement_periods(data)
        for fact in facts:
            period = getattr(fact, "period_end", None)
            if period is not None and target_periods:
                text = period.isoformat() if hasattr(period, "isoformat") else str(period)
                if text not in target_periods:
                    return ("SNAPSHOT_PERIOD_MISMATCH",)
            # A snapshot is not evidence merely because it is a
            # QualifiedSnapshot.  Its required facts must still carry the M3
            # mapping authorization, taxonomy/namespace identity, source hash
            # and filing identity that the context path requires.
            if fact.name in ("revenue", "shares_outstanding", "free_cash_flow"):
                if getattr(fact, "mapping_authorized", None) is not True:
                    return (f"SNAPSHOT_MAPPING_UNAUTHORIZED:{fact.name}",)
                if getattr(fact, "mapping_identity_bound", None) is not True:
                    return (f"SNAPSHOT_MAPPING_IDENTITY_UNBOUND:{fact.name}",)
                if not str(getattr(fact, "taxonomy", "") or "").strip():
                    return (f"SNAPSHOT_TAXONOMY_MISSING:{fact.name}",)
                if not str(getattr(fact, "namespace", "") or "").strip():
                    return (f"SNAPSHOT_NAMESPACE_MISSING:{fact.name}",)
                if not str(getattr(fact, "concept", "") or "").strip():
                    return (f"SNAPSHOT_CONCEPT_MISSING:{fact.name}",)
                if not str(getattr(fact, "source_sha256", "") or "").strip():
                    return (f"SNAPSHOT_SOURCE_HASH_MISSING:{fact.name}",)
                if not str(getattr(fact, "accession_number", "") or "").strip():
                    return (f"SNAPSHOT_ACCESSION_MISSING:{fact.name}",)
                fact_cik = str(getattr(fact, "cik", "") or "").lstrip("0") or "0"
                if fact_cik != normalized_target:
                    return (f"SNAPSHOT_CIK_MISMATCH:{fact.name}",)
                available = getattr(fact, "availability_utc", None)
                if available is not None and _aware(available):
                    if _utc(available) > _utc(cutoff):
                        return (f"SNAPSHOT_FUTURE_AVAILABILITY:{fact.name}",)
                else:
                    return (f"SNAPSHOT_AVAILABILITY_MISSING:{fact.name}",)
        values = _statement_values(data)
        out = []
        for name in ("revenue", "shares_outstanding", "free_cash_flow"):
            fact = by_name.get(name)
            if fact is None or fact.value is None or values.get(name) is None:
                out.append(f"SNAPSHOT_VALUE_MISSING:{name}")
            elif not _close(fact.value, values.get(name)):
                out.append(f"EVIDENCE_VALUE_MISMATCH:{name}")
        return tuple(out)
    except Exception as exc:  # noqa: BLE001 - a capability failure is a refusal
        return (f"SNAPSHOT_VALIDATION_ERROR:{type(exc).__name__}",)


def build_qualification_context(
    data: Any,
    *,
    ticker: Optional[str] = None,
    cutoff: Any = None,
    qualification_context: Any = None,
    qualified_snapshot: Any = None,
    observations: Optional[Mapping[str, Any]] = None,
    mappings: Optional[Mapping[str, Any]] = None,
    target_cik: Optional[str] = None,
    target_ticker: Optional[str] = None,
    target_share_basis: Optional[str] = None,
) -> EvidenceBuildResult:
    """Build and validate the one production evidence context.

    Order is deterministic: an explicit context, then a qualified snapshot, then
    explicit M2/M3 observations. No branch invents evidence. A rejected context
    returns a machine-readable reason and no context.
    """
    if target_ticker is None:
        target_ticker = getattr(data, "ticker", None) or getattr(
            getattr(data, "market", None), "ticker", None
        )
    if target_share_basis is None:
        target_share_basis = "ttm"
    if qualification_context is not None:
        if type(qualification_context) is not ValuationEvidenceContext:
            return EvidenceBuildResult(
                status="REJECTED",
                reasons=("CONTEXT_TYPE_INVALID",),
            )
        return _validate_context(
            qualification_context,
            data,
            cutoff=cutoff,
            target_cik=target_cik,
            target_ticker=target_ticker,
            target_share_basis=target_share_basis,
        )

    if qualified_snapshot is not None:
        mismatches = validate_snapshot_values(
            qualified_snapshot,
            data,
            target_cik=target_cik,
            cutoff=cutoff,
        )
        if mismatches:
            return EvidenceBuildResult(status="REJECTED", reasons=mismatches)
        payload = getattr(qualified_snapshot, "payload", None)
        return EvidenceBuildResult(
            status="QUALIFIED",
            snapshot=qualified_snapshot,
            fingerprint=payload.fingerprint() if payload is not None else None,
        )

    if observations is not None or mappings is not None:
        if observations is None or mappings is None:
            return EvidenceBuildResult(
                status="REJECTED",
                reasons=("OBSERVATIONS_OR_MAPPINGS_MISSING",),
            )
        if not _aware(cutoff):
            return EvidenceBuildResult(
                status="REJECTED",
                reasons=("CUTOFF_INVALID",),
            )
        try:
            context = ValuationEvidenceContext(
                cutoff=cutoff,
                facts=dict(observations),
                mappings=dict(mappings),
                ticker=target_ticker,
                share_basis=target_share_basis,
                share_concept=next(
                    (
                        str(getattr(getattr(o, "provenance", None), "concept", "") or "")
                        for o in (observations or {}).values()
                    ),
                    None,
                ),
            )
            object.__setattr__(
                context,
                "source_records",
                {
                    str(getattr(getattr(o, "provenance", None), "accession_number", "") or ""): {
                        "cik": getattr(getattr(o, "provenance", None), "cik", None),
                        "period_end": getattr(getattr(o, "provenance", None), "period_end", None),
                        "filed": getattr(getattr(o, "provenance", None), "filed", None),
                        "source_sha256": getattr(getattr(o, "provenance", None), "source_sha256", None),
                        "unit": getattr(getattr(o, "provenance", None), "unit", None),
                    }
                    for o in (observations or {}).values()
                },
            )
            object.__setattr__(context, "provenance_digest", context_provenance_digest(context))
            object.__setattr__(
                context,
                "valuation_input_digest",
                valuation_data_digest(data, cutoff=cutoff),
            )
        except Exception as exc:  # noqa: BLE001
            return EvidenceBuildResult(
                status="REJECTED",
                reasons=(f"CONTEXT_CONSTRUCTION_ERROR:{type(exc).__name__}",),
            )
        return _validate_context(
            context,
            data,
            cutoff=cutoff,
            target_cik=target_cik,
            target_ticker=target_ticker,
            target_share_basis=target_share_basis,
        )

    return EvidenceBuildResult(
        status="UNAVAILABLE_NO_EVIDENCE",
        reasons=("NO_EVIDENCE_CONTEXT",),
    )


__all__ = [
    "EVIDENCE_CONTEXT_IDENTITY_SCHEMA",
    "EvidenceBuildResult",
    "PRODUCTION_EVIDENCE_INGESTION_NOT_IMPLEMENTED",
    "ProvenanceAttestation",
    "build_qualification_context",
    "evidence_context_digest",
    "evidence_context_payload",
    "validate_snapshot_values",
]
