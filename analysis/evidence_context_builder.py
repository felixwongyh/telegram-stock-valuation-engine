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

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
import hashlib
import json
import math
import os
import re
from typing import Any, Dict, Mapping, Optional, Tuple

from config import CURRENCY_RISK_FREE_RATES
from analysis.metric_reconciliation import (
    ANNUAL_MATERIAL_METRICS,
    CASH_CONCEPTS_UNSUPPORTED,
    DEFAULT_RECONCILIATION_ABS_FLOOR,
    DEFAULT_RECONCILIATION_TOLERANCE,
    CanonicalMetric,
    MetricObservation,
    MetricReconciliation,
    MetricReconciliationStatus,
    observation_from_fact,
    reconcile_metric,
    reconcile_material_metrics,
    select_annual_observation,
    select_balance_sheet_observations,
    select_balance_sheet_snapshot,
    select_mutually_exclusive_debt,
)
from analysis.valuation_input_identity import canonical_json
from analysis.valuation_qualification import (
    ValuationEvidenceContext,
    qualify_valuation_inputs,
)

#: Marker status: production SEC evidence ingestion is not implemented. Exported
#: so callers can test for it; no ingestion path produces a trusted context.
PRODUCTION_EVIDENCE_INGESTION_NOT_IMPLEMENTED = "PRODUCTION_EVIDENCE_INGESTION_NOT_IMPLEMENTED"

#: T37 R-1 — financial metrics that materially drive the reverse-DCF projection
#: (NOPAT = operating_income x (1 - tax); FCF adds back D&A; capex is the cash
#: outflow). A provider value for any of these, when present, MUST be attested by
#: a matching SEC fact and reconcile to it. A missing provider value is handled
#: by the historical-quality gate, not here.
_MATERIAL_METRICS: Tuple[CanonicalMetric, ...] = (
    CanonicalMetric.OPERATING_INCOME,
    CanonicalMetric.DEPRECIATION_AMORTIZATION,
    CanonicalMetric.INCOME_TAX,
    CanonicalMetric.CAPEX,
)

_PROVIDER_FIELD: Dict[CanonicalMetric, str] = {
    CanonicalMetric.OPERATING_INCOME: "operating_income",
    CanonicalMetric.DEPRECIATION_AMORTIZATION: "depreciation_amortization",
    CanonicalMetric.INCOME_TAX: "income_tax",
    CanonicalMetric.CAPEX: "capex",
}



#: Currencies the engine can price and discount explicitly. A currency outside
#: this set is not silently treated as USD; it is a qualification refusal.
SUPPORTED_CURRENCIES = frozenset(CURRENCY_RISK_FREE_RATES)

EVIDENCE_CONTEXT_IDENTITY_SCHEMA = "t33-evidence-context-identity-v1"

#: T165 — the permanently compromised test-support public modulus (its private
#: half was previously committed). It must NEVER be trusted, even if someone
#: configures it as the production anchor. This denylist is a *secondary*
#: safeguard; the primary fix is that no committed private key exists and tests
#: inject trust via monkeypatch, not via the production anchor variable.
_KNOWN_COMPROMISED_TEST_MODULUS = 27355147342938637193319307408940603888535545545205231222115513930713380865706866529358590736491449258036143044861381549221638334827000941274770493213037435897472297653543345367467822018784479604620218883075227590058897799670836048365111839245860310943196831595297813136734435638597361537164735758958884726274471899960160679284315684507773160782781782616430550846155828350681844474691190465978702060151182559279982754360613009895911149473712638212685580346965844979416369895413560426037904426218868264029356180884856527539483299096391472240140128489042129033037439055681031851520114979389141110638508564067370255836849


def _trusted_public_key() -> Optional[Tuple[int, int]]:
    """The (modulus, exponent) the verifier currently trusts, or ``None``.

    T163 — fail-closed, no built-in test key. Resolution order:

    1. A provisioned production public key (``UVE_ATTESTATION_PUBLIC_MODULUS``)
       is the *only* key that may ever be trusted.
    2. A configured-but-malformed production modulus -> ``None`` (never falls
       back to any built-in key).
    3. Production-only mode (``UVE_REQUIRE_PRODUCTION_SIGNER``) -> ``None``.
    4. Otherwise ``None`` — the fail-closed default.

    The permanently compromised test-support key is **never** trusted here. Tests
    that need it provision it explicitly as the production anchor via a
    test-only fixture; no environment-variable combination restores a built-in
    test key.
    """
    try:
        from analysis.production_signer import (
            ENV_VERIFIER_MODULUS,
            require_production_signer,
            verifier_trust_anchor,
        )
    except Exception:  # noqa: BLE001 - a missing signer module is fail-closed
        return None
    anchor = verifier_trust_anchor()
    if anchor is not None:
        if anchor[0] == _KNOWN_COMPROMISED_TEST_MODULUS:
            # T165: the known-compromised test key is never trusted, even if
            # configured as the production anchor.
            return None
        return anchor
    if str(os.environ.get(ENV_VERIFIER_MODULUS, "")).strip():
        # A production anchor is configured but unparseable/malformed: fail closed.
        return None
    if require_production_signer():
        return None
    return None


def _normalise_currency(value: Any) -> Optional[str]:
    if value is None:
        return None
    text = str(value).strip().upper()
    return text or None


def _looks_like_ticker(raw: str) -> bool:
    """Whether ``raw`` is a plausible provider (Yahoo) ticker token.

    This classifies the *refusal code* only; it is not an equivalence rule. The
    market-data provider accepts US-style symbols (``AAPL``, ``BRK.B``, ``BRK-B``)
    and exchange-suffixed international symbols (``9988.HK``, ``0700.HK``,
    ``600519.SS``). A value that is neither (e.g. ``BBG000B9XRY4``,
    ``AAPL:NASDAQ``) has no trusted mapping to a ticker here and is unverifiable.
    """
    text = str(raw or "").strip().upper()
    if not (1 <= len(text) <= 10):
        return False
    if not all(ch.isalnum() or ch in ".-" for ch in text):
        return False
    if text[0].isalpha():
        return True
    # Numeric-leading international tickers require an exchange suffix
    # (e.g. 9988.HK, 0700.HK, 600519.SS). Compare as strings so leading zeroes
    # and exchange suffixes are preserved (never int-converted or stripped).
    root, dot, suffix = text.rpartition(".")
    return bool(dot) and root.isdigit() and suffix.isalpha() and 1 <= len(suffix) <= 3


def _security_identity_issue(declared: Any, ticker: Any) -> Optional[str]:
    """Cross-validate a declared security identifier against the ticker.

    The identity contract is ticker-based: a declared identifier must normalise
    to the ticker. Returns ``SECURITY_IDENTITY_UNVERIFIABLE`` for a non-ticker
    identifier, ``SECURITY_IDENTIFIER_MISMATCH`` for a different ticker, and
    ``None`` when absent or consistent.
    """
    raw = str(declared or "").strip()
    if not raw:
        return None
    if not _looks_like_ticker(raw):
        return "SECURITY_IDENTITY_UNVERIFIABLE"
    if raw.upper() != str(ticker or "").strip().upper():
        return "SECURITY_IDENTIFIER_MISMATCH"
    return None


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
    the signature was produced by a trusted private key. By default **no key is
    trusted** (fail-closed, T161/T163). A deployment may provision a production
    public key via ``UVE_ATTESTATION_PUBLIC_MODULUS`` — the *only* key that can
    ever be trusted. There is no built-in test key and no environment variable
    that restores one; the permanently compromised test-support key is only ever
    trusted when tests explicitly provision its public modulus as the anchor.
    When ``UVE_REQUIRE_PRODUCTION_SIGNER`` is set nothing but a provisioned
    production key is trusted, so a test-only signer can never qualify a
    production result (T47 RA-4 / T163).
    """

    __slots__ = ("_signature",)

    def __init__(self, signature: Any) -> None:
        if not isinstance(signature, str) or not signature:
            raise ValueError("provenance attestation requires a signature")
        object.__setattr__(self, "_signature", signature)

    def verify(self, context: Any) -> bool:
        try:
            key = _trusted_public_key()
            if key is None:
                return False
            modulus, exponent = key
            digest = int(evidence_context_digest(context), 16)
            signature = int(self._signature, 16)
            return 0 < signature < modulus and pow(signature, exponent, modulus) == digest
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


def _valuation_currency(data: Any) -> Optional[str]:
    """The valuation snapshot's own currency (market → TTM → single statement).

    Used to bind the evidence context's currency to the *actual* valuation data,
    so ``currency_consistency`` validates evidence units against it instead of
    failing every snapshot with ``EVIDENCE_CURRENCY_MISSING``. Returns ``None``
    when the data carries no currency (never an implicit USD assumption).
    """
    market = getattr(data, "market", None)
    for value in (
        _normalise_currency(getattr(market, "currency", None)) if market is not None else None,
        _normalise_currency(getattr(getattr(data, "ttm", None), "currency", None)),
    ):
        if value:
            return value
    currencies = _statement_currencies(data)
    if len(set(currencies)) == 1:
        return currencies[0]
    return None


def _mapping_binding_issues(
    observations: Mapping[str, Any], mappings: Mapping[str, Any]
) -> Tuple[str, ...]:
    """Every observation must be mapped and every mapping must have an observation.

    The M2/M3 bridge produces them 1:1; an orphaned mapping or an unmapped
    observation means the mapping is not bound to the fact it claims to describe.
    """
    obs_keys = set(observations or {})
    map_keys = set(mappings or {})
    issues: list[str] = []
    if map_keys - obs_keys:
        issues.append("MAPPING_OBSERVATION_MISMATCH:ORPHAN_MAPPING")
    if obs_keys - map_keys:
        issues.append("MAPPING_OBSERVATION_MISMATCH:UNMAPPED_OBSERVATION")
    return tuple(issues)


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

    from analysis.price_basis_qualification import _coerce_ts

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
    timestamp, timestamp_untrusted = _coerce_ts(
        getattr(market, "price_timestamp", None)
    )
    if timestamp_untrusted:
        issues.append("MARKET_PRICE_TIMESTAMP_INVALID")
    elif timestamp is not None and _aware(cutoff) and timestamp > _utc(cutoff):
        issues.append("MARKET_PRICE_TIMESTAMP_FUTURE")
    as_of, as_of_untrusted = _coerce_ts(getattr(market, "as_of", None))
    if as_of_untrusted:
        issues.append("MARKET_AS_OF_INVALID")
    elif as_of is not None and _aware(cutoff) and as_of > _utc(cutoff):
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


def _material_metric_provider_value(data: Any, metric: CanonicalMetric) -> Optional[float]:
    ttm = getattr(data, "ttm", None)
    if ttm is None:
        return None
    value = getattr(ttm, _PROVIDER_FIELD[metric], None)
    return float(value) if isinstance(value, (int, float)) else None


def _material_metric_fact(context: Any, metric: CanonicalMetric) -> Any:
    facts = getattr(context, "facts", None) or {}
    if isinstance(facts, Mapping):
        obs = facts.get(metric.value)
        if obs is not None:
            return obs
    # Capex may arrive as a component of the derived free cash flow (and only
    # capex — never substitute another metric's fact for it).
    if metric is CanonicalMetric.CAPEX:
        derived = getattr(context, "derived", None) or {}
        if isinstance(derived, Mapping):
            fcf = derived.get("free_cash_flow")
            if isinstance(fcf, Mapping):
                for key in ("capex", "capital_expenditure"):
                    if key in fcf:
                        return fcf[key]
    return None


def reconcile_material_metrics_for_context(data: Any, context: Any) -> Any:
    """Reconcile provider material metrics against the context's SEC facts.

    Every material metric the provider actually carries must be present in the
    evidence context and reconcile to its SEC fact. A metric the provider omits
    is skipped here (the historical-quality gate refuses it separately). A
    metric the provider carries but the context omits, or whose SEC fact is a
    substitute/divergent, is an explicit refusal — never a silent pass.
    """
    ttm = getattr(data, "ttm", None)
    currency = str(getattr(ttm, "currency", "USD") or "USD") if ttm is not None else "USD"
    period_end = _date_text(getattr(ttm, "period_end", None)) if ttm is not None else None
    cik = str(getattr(data, "cik", "") or "")
    rows = []
    for metric in _MATERIAL_METRICS:
        provider_value = _material_metric_provider_value(data, metric)
        if provider_value is None:
            continue
        provider = MetricObservation(
            metric=metric,
            value=provider_value,
            concept="",
            period_type="ttm",
            period_end=_parse_date(period_end),
            currency=currency,
            unit="USD",
            cik=cik,
        )
        fact = _material_metric_fact(context, metric)
        if fact is None:
            rows.append(
                reconcile_metric(provider, None)
            )
            continue
        sec = observation_from_fact(fact, metric, period_type="ttm")
        rows.append(reconcile_metric(provider, sec))
    return reconcile_material_metrics(rows)


def _parse_date(value: Any) -> Optional[date]:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value)[:10]
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


# T179: the TTM period is represented by a *label* (``TTM(2026-09-30)``), not an
# ISO date, so ``_parse_date`` cannot resolve it. This is the single, narrow
# target-date contract for the valuation balance-sheet period. It accepts only
# an exact ``TTM(<YYYY-MM-DD>)`` label, an exact ISO ``YYYY-MM-DD`` string, or an
# already-resolved date. Anything else (None, empty, ``TTM()``, a malformed or
# impossible date, arbitrary text that merely contains a date) resolves to
# ``None`` — never a fallback to "today", a filing date, or a fact date.
_TTM_LABEL_RE = re.compile(r"^TTM\((\d{4}-\d{2}-\d{2})\)$")
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def resolve_ttm_target_date(value: Any) -> Optional[date]:
    """Resolve the valuation balance-sheet target date from the TTM representation.

    Returns a ``date`` for a supported representation, else ``None``. This never
    guesses: an unresolved value must fail closed at the caller (it must not be
    silently downgraded to a period-less reconciliation).
    """
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text:
        return None
    label = _TTM_LABEL_RE.match(text)
    if label is not None:
        candidate = label.group(1)
    elif _ISO_DATE_RE.match(text):
        candidate = text
    else:
        return None
    try:
        return date.fromisoformat(candidate)
    except ValueError:
        return None


# ---------------------------------------------------------------------------
# T39 A-1: annual historical evidence reconciliation.
#
# The Reverse DCF forecast consumes ANNUAL history (revenue CAGR, operating
# margin, D&A ratio, capex ratio, marginal NWC ratio, tax rate), but T37 only
# reconciled the TTM snapshot. A pre-context mutation of an annual driver was
# therefore digest-consistent yet unreconciled. These helpers bind each annual
# driver to the matching annual SEC 10-K fact carried by the context.
# ---------------------------------------------------------------------------

_ANNUAL_FACT_PREFIX = "annual:"
_BALANCE_SHEET_FACT_PREFIX = "balance_sheet:"
_ANNUAL_FIELD: Dict[CanonicalMetric, str] = {
    CanonicalMetric.REVENUE: "revenue",
    CanonicalMetric.OPERATING_INCOME: "operating_income",
    CanonicalMetric.DEPRECIATION_AMORTIZATION: "depreciation_amortization",
    CanonicalMetric.INCOME_TAX: "income_tax",
    CanonicalMetric.CAPEX: "capex",
    CanonicalMetric.CHANGE_IN_NWC: "change_in_nwc",
}
#: The forecast engine averages ratios over ``data.annual_income[:5]``.
_ANNUAL_HISTORY_WINDOW = 5


def annual_fact_key(metric: CanonicalMetric, period_end: Any) -> str:
    """Canonical context key for one annual SEC fact (metric + period)."""
    period = _parse_date(period_end)
    suffix = period.isoformat() if period else "unknown"
    return f"{_ANNUAL_FACT_PREFIX}{metric.value}:{suffix}"


def _annual_sec_observations(context: Any) -> Tuple[MetricObservation, ...]:
    """All annual SEC observations carried by the context (``annual:`` keys)."""
    facts = getattr(context, "facts", None) or {}
    out = []
    if isinstance(facts, Mapping):
        for key, obs in facts.items():
            if not (isinstance(key, str) and key.startswith(_ANNUAL_FACT_PREFIX)):
                continue
            parts = key.split(":")
            if len(parts) < 2:
                continue
            try:
                metric = CanonicalMetric(parts[1])
            except ValueError:
                continue
            out.append(observation_from_fact(obs, metric, period_type="annual"))
    return tuple(out)


def _derive_annual_nwc(stmt: Any) -> Optional[float]:
    """Derive change-in-NWC from bound inputs (NOPAT + D&A + capex − FCF)."""
    try:
        from data.nwc_utils import infer_change_in_nwc

        return infer_change_in_nwc(stmt)
    except Exception:  # noqa: BLE001 - a derivation failure is not a pass
        return None


def _reconcile_derived_nwc(
    provider_value: float,
    derived: Optional[float],
    period_end: Any,
) -> Optional[MetricReconciliation]:
    """Reconcile provider change-in-NWC against its signed derivation.

    ``change_in_nwc`` is a signed model input (positive = cash outflow into
    working capital, negative = release), so agreement requires the *signed*
    values to match within tolerance — never ``|a| == |b|``. A positive-vs-negative
    (or zero-vs-non-zero) disagreement is a controlled ``SIGN_MISMATCH`` refusal.

    Returns ``None`` only when no derivation is available (missing inputs); the
    caller then refuses via ``reconcile_metric(provider, None)``.
    """
    if derived is None:
        return None
    try:
        d = float(derived)
    except (TypeError, ValueError):
        return _annual_refusal(
            CanonicalMetric.CHANGE_IN_NWC,
            f"ANNUAL_METRIC_MALFORMED:derived change_in_nwc {derived!r} for {period_end}",
        )
    if not math.isfinite(d):
        return _annual_refusal(
            CanonicalMetric.CHANGE_IN_NWC,
            f"ANNUAL_METRIC_NON_FINITE:derived change_in_nwc {d!r} for {period_end}",
        )
    p = float(provider_value)
    if not math.isfinite(p):
        return _annual_refusal(
            CanonicalMetric.CHANGE_IN_NWC,
            f"ANNUAL_METRIC_NON_FINITE:provider change_in_nwc {p!r} for {period_end}",
        )
    tolerance = DEFAULT_RECONCILIATION_TOLERANCE
    abs_floor = DEFAULT_RECONCILIATION_ABS_FLOOR
    # 1. Sign consistency is established first; |magnitude| is never agreement.
    if p != 0.0 and d != 0.0 and (p > 0.0) != (d > 0.0):
        return MetricReconciliation(
            metric=CanonicalMetric.CHANGE_IN_NWC,
            status=MetricReconciliationStatus.SIGN_MISMATCH,
            provider_value=p,
            sec_value=d,
            relative_divergence=None,
            detail=(
                f"change_in_nwc sign disagreement for {period_end}: provider "
                f"{p:,.0f} vs derived {d:,.0f} (signed model input; |magnitude| "
                "is not agreement)"
            ),
        )
    # 2. Zero is handled explicitly and conservatively: agree only if both zero.
    if (p == 0.0) != (d == 0.0):
        return MetricReconciliation(
            metric=CanonicalMetric.CHANGE_IN_NWC,
            status=MetricReconciliationStatus.SIGN_MISMATCH,
            provider_value=p,
            sec_value=d,
            relative_divergence=None,
            detail=(
                f"change_in_nwc zero/non-zero disagreement for {period_end}: "
                f"provider {p:,.0f} vs derived {d:,.0f}"
            ),
        )
    # 3. Same sign (or both zero): apply the documented tolerance.
    denom = max(abs(p), abs(d), abs_floor)
    rel = abs(p - d) / denom
    if rel > tolerance:
        return MetricReconciliation(
            metric=CanonicalMetric.CHANGE_IN_NWC,
            status=MetricReconciliationStatus.MATERIAL_DIVERGENCE,
            provider_value=p,
            sec_value=d,
            relative_divergence=rel,
            detail=(
                f"change_in_nwc for {period_end} differs from its signed "
                f"derivation by {rel:.2%} (> {tolerance:.2%})"
            ),
        )
    return MetricReconciliation(
        metric=CanonicalMetric.CHANGE_IN_NWC,
        status=MetricReconciliationStatus.RECONCILED,
        provider_value=p,
        sec_value=d,
        relative_divergence=rel,
        detail=(
            f"change_in_nwc for {period_end} matches its signed derivation "
            f"(NOPAT + D&A + capex − FCF) within {rel:.2%}"
        ),
    )


def _normalise_cik(value: Any) -> str:
    """Normalise a CIK to its canonical zero-stripped decimal form."""
    return str(value or "").strip().lstrip("0") or "0"


def _annual_refusal(metric: CanonicalMetric, detail: str) -> MetricReconciliation:
    """An explicit annual-history refusal (T49 RA-B) — never a silent skip."""
    return MetricReconciliation(
        metric=metric,
        status=MetricReconciliationStatus.UNAVAILABLE,
        provider_value=None,
        sec_value=None,
        relative_divergence=None,
        detail=detail,
    )


def reconcile_annual_history_for_context(data: Any, context: Any) -> Any:
    """Reconcile the annual drivers the forecast consumes against SEC facts.

    * When fewer than two annual periods exist, the forecast uses model defaults
      (no annual history is consumed), so nothing is reconciled here.
    * When annual history IS consumed but the context carries no annual SEC facts,
      the result is an explicit ``ANNUAL_EVIDENCE_MISSING`` refusal — unsigned
      annual history may never influence the implied CAGR.
    * Every annual metric the provider actually carries (revenue, operating
      income, D&A, income tax, capex, change-in-NWC) must reconcile to the
      matching annual SEC fact. ``change_in_nwc`` may instead be verified by its
      documented derivation (NOPAT + D&A + capex − FCF) from the already-bound
      inputs, so a mutated NWC value that no longer matches its derivation is
      still refused.
    """
    annuals = list(getattr(data, "annual_income", None) or [])[:_ANNUAL_HISTORY_WINDOW]
    if len(annuals) < 2:
        # Fewer than two annual periods: the forecast cannot form a growth
        # series and would fall back to model defaults. That is not a
        # reconciliation success (T49 RA-B): report an explicit refusal so an
        # empty input can never yield a vacuous ok=True.
        return reconcile_material_metrics(
            (
                MetricReconciliation(
                    metric=CanonicalMetric.REVENUE,
                    status=MetricReconciliationStatus.UNAVAILABLE,
                    provider_value=None,
                    sec_value=None,
                    relative_divergence=None,
                    detail=(
                        "ANNUAL_HISTORY_INSUFFICIENT: fewer than two annual "
                        "periods; annual drivers cannot be reconciled"
                    ),
                ),
            )
        )
    sec_obs = _annual_sec_observations(context)
    if not sec_obs:
        return reconcile_material_metrics(
            (
                MetricReconciliation(
                    metric=CanonicalMetric.REVENUE,
                    status=MetricReconciliationStatus.UNAVAILABLE,
                    provider_value=None,
                    sec_value=None,
                    relative_divergence=None,
                    detail=(
                        "ANNUAL_EVIDENCE_MISSING: the forecast consumes annual "
                        "history but the evidence context carries no annual SEC "
                        "facts"
                    ),
                ),
            )
        )
    cik = str(getattr(data, "cik", "") or "")
    rows = []
    for stmt in annuals:
        p_end = _parse_date(getattr(stmt, "period_end", None))
        fiscal_year = p_end.year if p_end else None
        currency = str(getattr(stmt, "currency", "USD") or "USD")
        for metric in ANNUAL_MATERIAL_METRICS:
            raw = getattr(stmt, _ANNUAL_FIELD[metric], None)
            # T49 RA-B: a required driver is never silently skipped. An absent,
            # malformed or non-finite provider value is an explicit refusal, so a
            # corrupt (e.g. all-NaN) snapshot cannot yield a vacuous ok=True.
            if raw is None:
                rows.append(
                    _annual_refusal(
                        metric,
                        f"ANNUAL_METRIC_MISSING:{metric.value} provider value absent for {p_end}",
                    )
                )
                continue
            if isinstance(raw, bool) or not isinstance(raw, (int, float)):
                rows.append(
                    _annual_refusal(
                        metric,
                        f"ANNUAL_METRIC_MALFORMED:{metric.value} non-numeric "
                        f"provider value {raw!r} for {p_end}",
                    )
                )
                continue
            raw_f = float(raw)
            if not math.isfinite(raw_f):
                rows.append(
                    _annual_refusal(
                        metric,
                        f"ANNUAL_METRIC_NON_FINITE:{metric.value} provider value "
                        f"{raw_f!r} for {p_end}",
                    )
                )
                continue
            provider = MetricObservation(
                metric=metric,
                value=raw_f,
                concept="",
                period_type="annual",
                period_end=p_end,
                fiscal_year=fiscal_year,
                currency=currency,
                unit="USD",
                cik=cik,
            )
            sec = select_annual_observation(
                sec_obs, metric, period_end=p_end, fiscal_year=fiscal_year
            )
            if sec is None and metric is CanonicalMetric.CHANGE_IN_NWC:
                derived = _derive_annual_nwc(stmt)
                derived_row = _reconcile_derived_nwc(raw_f, derived, p_end)
                if derived_row is not None:
                    rows.append(derived_row)
                    continue
            row = reconcile_metric(provider, sec)
            rows.append(row)
    if not rows:
        # Annual history is consumed but nothing was reconciled (T49 RA-B): an
        # empty reconciliation is never a success.
        rows.append(
            _annual_refusal(
                CanonicalMetric.REVENUE,
                "ANNUAL_EVIDENCE_INCOMPLETE: annual history consumed but no metric reconciled",
            )
        )
    return reconcile_material_metrics(rows)


def _balance_sheet_sec_observations(context: Any) -> Tuple[MetricObservation, ...]:
    """All balance-sheet SEC observations carried by the context."""
    facts = getattr(context, "facts", None) or {}
    out = []
    if isinstance(facts, Mapping):
        for key, obs in facts.items():
            if not (isinstance(key, str) and key.startswith(_BALANCE_SHEET_FACT_PREFIX)):
                continue
            parts = key.split(":")
            if len(parts) < 2:
                continue
            try:
                metric = CanonicalMetric(parts[1])
            except ValueError:
                continue
            out.append(observation_from_fact(obs, metric, period_type="balance_sheet"))
    return tuple(out)


def _bs_refusal(metric: CanonicalMetric, status: MetricReconciliationStatus, detail: str):
    return MetricReconciliation(
        metric=metric,
        status=status,
        provider_value=None,
        sec_value=None,
        relative_divergence=None,
        detail=detail,
    )


def _identity_check(
    sec: MetricObservation,
    metric: CanonicalMetric,
    *,
    period_end: Optional[date],
    currency: str,
    cik: str,
) -> MetricReconciliation:
    """Validate a SEC fact's *identity* by reconciling it against itself.

    The provider only carries a single ``total_debt``; the component facts have
    no per-component provider value. Feeding the fact's own value as the
    "provider" makes :func:`reconcile_metric` run every identity check (concept,
    CIK, accession role, currency, unit, dimensional context, period) while the
    value check is trivially satisfied. The component values are then summed and
    the *sum* is compared to ``total_debt``.
    """
    mirror = MetricObservation(
        metric=metric,
        value=sec.value,
        concept="",
        period_type="balance_sheet",
        period_end=period_end,
        currency=currency,
        unit="USD",
        cik=cik,
    )
    return reconcile_metric(mirror, sec)


def reconcile_balance_sheet_for_context(data: Any, context: Any) -> Any:
    """T41 RA-1: independently reconcile the EV→equity bridge debt/cash inputs.

    The bridge consumes ``market.total_debt`` and ``market.cash_and_equivalents``.
    This reconciles them to consolidated SEC balance-sheet facts carried by the
    context:

    * **Cash** — must reconcile to ``CashAndCashEquivalentsAtCarryingValue`` on
      the balance-sheet period end. Restricted cash and cash-plus-short-term-
      investments are *not* the model's cash definition and are refused.
    * **Debt** — the model's ``total_debt`` is reconstructed from the SEC debt
      components (short-term borrowings, current portion of long-term debt,
      long-term debt) and, when ``leases_in_debt is True``, the finance-lease
      liability. The component *sum* must reconcile to ``total_debt``. A finance
      lease fact when leases are deducted separately is refused (double-count).
    * **Short-term investments** — never part of cash; their presence in the
      balance-sheet facts is an explicit refusal.

    A missing/unreconciled input is a refusal, never a pass. The reconciliation
    is *semantic* (concept/period/issuer/currency identity), not proof that the
    accession exists in SEC — that remains the M5 signer's job (RA-2).
    """
    market = getattr(data, "market", None)
    ttm = getattr(data, "ttm", None)
    currency = str(getattr(ttm, "currency", "USD") or "USD") if ttm is not None else "USD"
    period_end = resolve_ttm_target_date(getattr(ttm, "period_end", None)) if ttm is not None else None
    cik = str(getattr(data, "cik", "") or "")
    sec_obs = _balance_sheet_sec_observations(context)
    rows: list[MetricReconciliation] = []
    if period_end is None:
        # T179: without a valid target date the period contract cannot be enforced —
        # debt selection would receive ``period_end=None`` and skip period checks.
        # Refuse before any cash/debt selection rather than reconcile period-lessly.
        return reconcile_material_metrics(
            (
                MetricReconciliation(
                    metric=CanonicalMetric.TOTAL_DEBT,
                    status=MetricReconciliationStatus.UNAVAILABLE,
                    provider_value=None,
                    sec_value=None,
                    relative_divergence=None,
                    detail=(
                        "TTM_TARGET_DATE_UNRESOLVED: ttm.period_end="
                        f"{getattr(ttm, 'period_end', None)!r} could not be resolved to a "
                        "balance-sheet date; balance-sheet reconciliation refuses"
                    ),
                ),
            )
        )

    # T183: strict single-accession balance-sheet snapshot boundary. Every
    # balance-sheet metric (cash/STI/debt/lease) must come from ONE eligible
    # accession at the target period; multiple eligible accessions, a missing
    # accession, an issuer mismatch, or a fact unavailable at the cutoff refuse
    # the whole snapshot (no mixing, no backfill, no newest heuristic).
    snapshot = select_balance_sheet_snapshot(
        sec_obs,
        target_period=period_end,
        expected_cik=cik,
        cutoff=getattr(context, "cutoff", None),
    )
    if not snapshot.ok:
        return reconcile_material_metrics(
            (
                MetricReconciliation(
                    metric=CanonicalMetric.TOTAL_DEBT,
                    status=snapshot.status or MetricReconciliationStatus.UNAVAILABLE,
                    provider_value=None,
                    sec_value=None,
                    relative_divergence=None,
                    detail=f"SNAPSHOT_REFUSED: {snapshot.detail}",
                ),
            )
        )
    sec_obs = snapshot.observations

    # ---- Cash and cash equivalents ----
    cash_provider = getattr(market, "cash_and_equivalents", None)
    cash_secs = select_balance_sheet_observations(
        sec_obs, CanonicalMetric.CASH_AND_EQUIVALENTS, period_end=period_end
    )
    unsupported_cash = [
        o for o in cash_secs
        if str(o.concept).split(":")[-1] in CASH_CONCEPTS_UNSUPPORTED
    ]
    if unsupported_cash:
        rows.append(
            _bs_refusal(
                CanonicalMetric.CASH_AND_EQUIVALENTS,
                MetricReconciliationStatus.CONCEPT_SUBSTITUTION,
                "restricted cash / cash+short-term-investments is not the model's "
                "cash-and-equivalents definition",
            )
        )
    else:
        cash_sec = cash_secs[0] if cash_secs else None
        provider = MetricObservation(
            metric=CanonicalMetric.CASH_AND_EQUIVALENTS,
            value=cash_provider if isinstance(cash_provider, (int, float)) else None,
            concept="",
            period_type="balance_sheet",
            period_end=period_end,
            currency=currency,
            unit="USD",
            cik=cik,
        )
        rows.append(reconcile_metric(provider, cash_sec))

    # ---- Short-term investments must never be included as cash ----
    sti = select_balance_sheet_observations(
        sec_obs, CanonicalMetric.SHORT_TERM_INVESTMENTS, period_end=period_end
    )
    if sti:
        rows.append(
            _bs_refusal(
                CanonicalMetric.SHORT_TERM_INVESTMENTS,
                MetricReconciliationStatus.CONCEPT_SUBSTITUTION,
                "short-term investments are not part of the model's cash definition",
            )
        )

    # ---- Debt: mutually exclusive concept-family selection (T43 RA-1a) ----
    # A total concept and one of its own components describe the same liability
    # and are never summed. Only a provably disjoint representation is accepted;
    # a total-plus-component set, a duplicate fact, or an ambiguous selection is
    # refused (DEBT_CASH_SOURCE_UNVERIFIED). Numerical agreement with the
    # provider total is never treated as proof the components are independent.
    debt_provider = getattr(market, "total_debt", None)
    selection = select_mutually_exclusive_debt(sec_obs, period_end=period_end)
    rows.extend(selection.rows)
    component_sum = 0.0
    components_ok = selection.ok

    def _finite_non_negative(value: Any) -> Optional[float]:
        """A gross debt amount is finite and non-negative (T45 RA-6)."""
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return None
        f = float(value)
        if not math.isfinite(f) or f < 0.0:
            return None
        return f

    for sec in selection.selected:
        row = _identity_check(sec, sec.metric, period_end=period_end,
                              currency=currency, cik=cik)
        rows.append(row)
        if not row.verified:
            components_ok = False
            continue
        value = _finite_non_negative(sec.value)
        if value is None:
            rows.append(_bs_refusal(
                sec.metric,
                MetricReconciliationStatus.IMPLAUSIBLE_VALUE,
                f"SEC debt component {getattr(sec, 'concept', '') or sec.metric.value} "
                f"is negative or non-finite ({sec.value!r}); a selected debt "
                "component must be finite and non-negative (no abs() normalisation)",
            ))
            components_ok = False
        else:
            component_sum += value

    # ---- Finance lease liability ----
    lease_secs = select_balance_sheet_observations(
        sec_obs, CanonicalMetric.FINANCE_LEASE_LIABILITY, period_end=period_end
    )
    leases_in_debt = getattr(market, "leases_in_debt", None)
    if leases_in_debt is True:
        if not lease_secs:
            rows.append(_bs_refusal(CanonicalMetric.FINANCE_LEASE_LIABILITY,
                                    MetricReconciliationStatus.UNAVAILABLE,
                                    "leases_in_debt=True but no finance-lease SEC fact"))
            components_ok = False
        for sec in lease_secs:
            row = _identity_check(sec, CanonicalMetric.FINANCE_LEASE_LIABILITY,
                                  period_end=period_end, currency=currency, cik=cik)
            rows.append(row)
            if not row.verified:
                components_ok = False
                continue
            value = _finite_non_negative(sec.value)
            if value is None:
                rows.append(_bs_refusal(
                    CanonicalMetric.FINANCE_LEASE_LIABILITY,
                    MetricReconciliationStatus.IMPLAUSIBLE_VALUE,
                    "finance-lease liability is negative or non-finite; a selected "
                    "debt component must be finite and non-negative",
                ))
                components_ok = False
            elif components_ok:
                component_sum += value
    elif lease_secs:
        rows.append(_bs_refusal(
            CanonicalMetric.FINANCE_LEASE_LIABILITY,
            MetricReconciliationStatus.CONCEPT_SUBSTITUTION,
            "finance lease fact present but leases_in_debt is not True — including "
            "it in total debt would double-count against the separate lease deduction",
        ))
        components_ok = False

    # ---- total_debt vs component sum (signed, T45 RA-6) ----
    provider_ok = (
        isinstance(debt_provider, (int, float))
        and not isinstance(debt_provider, bool)
        and math.isfinite(float(debt_provider))
    )
    if not provider_ok:
        rows.append(_bs_refusal(CanonicalMetric.TOTAL_DEBT,
                                MetricReconciliationStatus.UNAVAILABLE,
                                "provider total_debt is missing/non-finite"))
    elif float(debt_provider) < 0.0:
        rows.append(_bs_refusal(
            CanonicalMetric.TOTAL_DEBT,
            MetricReconciliationStatus.IMPLAUSIBLE_VALUE,
            f"provider total_debt is negative ({float(debt_provider):,.0f}); a "
            "gross debt is non-negative and must not be normalised with abs()",
        ))
    elif components_ok:
        denom = max(abs(float(debt_provider)), abs(component_sum), 1_000_000.0)
        # Signed comparison: a negative amount never matches a positive one.
        rel = abs(float(debt_provider) - component_sum) / denom
        if rel > 0.01:
            rows.append(
                MetricReconciliation(
                    metric=CanonicalMetric.TOTAL_DEBT,
                    status=MetricReconciliationStatus.MATERIAL_DIVERGENCE,
                    provider_value=float(debt_provider),
                    sec_value=float(component_sum),
                    relative_divergence=rel,
                    detail=(
                        f"provider total_debt {float(debt_provider):,.0f} vs SEC "
                        f"component sum {component_sum:,.0f} differ by {rel:.2%}"
                    ),
                )
            )
        else:
            rows.append(
                MetricReconciliation(
                    metric=CanonicalMetric.TOTAL_DEBT,
                    status=MetricReconciliationStatus.RECONCILED,
                    provider_value=float(debt_provider),
                    sec_value=float(component_sum),
                    relative_divergence=rel,
                    detail="total_debt reconciles to the SEC debt-component sum",
                )
            )
    return reconcile_material_metrics(rows)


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
    # T72: cross-validate the declared security identity against the *ticker*
    # (an independent identity), never against a context field populated from the
    # same value. A non-ticker identifier has no trusted mapping here and is
    # unverifiable; a ticker-shaped identifier that differs from the ticker is a
    # mismatch. Both the context-declared and the data-declared identifiers are
    # checked so copying an inconsistent value into the context cannot bypass it.
    for _declared_identity in (
        getattr(context, "security_identifier", None),
        getattr(getattr(data, "market", None), "security_identifier", None),
    ):
        _identity_issue = _security_identity_issue(_declared_identity, target_ticker)
        if _identity_issue:
            return EvidenceBuildResult(status="REJECTED", reasons=(_identity_issue,))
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
    # T180: resolve the TTM target date (a ``TTM(...)`` label, not an ISO string) so
    # a valid label compares as its date, and an unresolved label falls through to
    # the explicit CONTEXT_TTM_PERIOD_UNRESOLVED refusal below.
    _ttm_target = resolve_ttm_target_date(
        getattr(getattr(data, "ttm", None), "period_end", None)
    )
    ttm_period = _ttm_target.isoformat() if _ttm_target is not None else None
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
    ttm = getattr(data, "ttm", None)
    if ttm is not None:
        ttm_date = resolve_ttm_target_date(getattr(ttm, "period_end", None))
        if ttm_date is None:
            # T179/T180: a present TTM with a missing or unresolvable target date
            # must refuse, not skip the period check (``period_end is None`` used to
            # bypass this branch entirely).
            return EvidenceBuildResult(
                status="REJECTED", reasons=("CONTEXT_TTM_PERIOD_UNRESOLVED",)
            )
        if context_periods and ttm_date.isoformat() not in context_periods:
            return EvidenceBuildResult(
                status="REJECTED", reasons=("CONTEXT_TTM_PERIOD_MISMATCH",)
            )
    # T243: validate the market snapshot against the single decision cutoff with
    # the existing price-basis policy, but with ZERO future tolerance for this
    # evidence-context path. The three timestamps are distinct and are never
    # compared for equality or overwritten: ``as_of`` is fetch/observation time,
    # ``price_timestamp`` is the genuine quote time, and ``context.cutoff`` is the
    # decision instant. A missing quote timestamp remains UNVERIFIABLE here (the
    # final per-share gate refuses SOLVED); only a definite temporal violation
    # rejects the evidence context.
    from analysis.price_basis_qualification import CutoffError, assess_price_basis

    try:
        _price_basis = assess_price_basis(
            data,
            valuation_cutoff=context.cutoff,
            future_tolerance=timedelta(0),
        )
    except CutoffError:
        return EvidenceBuildResult(
            status="REJECTED", reasons=("CONTEXT_CUTOFF_INVALID",)
        )
    if _price_basis.blocks_per_share:
        return EvidenceBuildResult(
            status="REJECTED",
            reasons=(f"CONTEXT_MARKET_{_price_basis.reason_code.value.upper()}",),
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
    # T37 R-1: every material metric the provider carries must be attested by a
    # matching SEC fact and reconcile to it. Metric substitution (pretax/net
    # income labelled operating income) and material divergence are refusals.
    material_report = reconcile_material_metrics_for_context(data, context)
    if not material_report.ok:
        return EvidenceBuildResult(
            status="REJECTED",
            reasons=tuple(
                f"MATERIAL_METRIC_UNVERIFIED:{code}"
                for code in material_report.reason_codes()
            ),
        )
    # T39 A-1: the forecast consumes ANNUAL history. Every annual driver it uses
    # must reconcile to the matching annual SEC fact; unsigned annual history may
    # not influence the implied CAGR and remain eligible for a final SOLVED.
    annual_report = reconcile_annual_history_for_context(data, context)
    if not annual_report.ok:
        annual_reasons = []
        for row in annual_report.failures:
            if row.detail.startswith("ANNUAL_EVIDENCE_MISSING"):
                annual_reasons.append("ANNUAL_EVIDENCE_MISSING")
            else:
                annual_reasons.append(
                    f"ANNUAL_METRIC_UNVERIFIED:{row.metric.value.upper()}:{row.status.value}"
                )
        return EvidenceBuildResult(
            status="REJECTED", reasons=tuple(dict.fromkeys(annual_reasons))
        )
    # T41 RA-1: the EV→equity bridge consumes total_debt / cash_and_equivalents.
    # They must be independently reconciled to SEC balance-sheet facts, not
    # merely digest-bound. Unverified debt/cash is a refusal — never a SOLVED.
    balance_sheet_report = reconcile_balance_sheet_for_context(data, context)
    if not balance_sheet_report.ok:
        return EvidenceBuildResult(
            status="REJECTED",
            reasons=tuple(
                f"DEBT_CASH_SOURCE_UNVERIFIED:{code}"
                for code in balance_sheet_report.reason_codes()
            ),
        )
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
    target_ticker: Optional[str] = None,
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
        # T76: bind the actual security, not merely the issuer CIK. The current
        # target ticker is independent of the snapshot; a CIK-only snapshot or a
        # different ticker (e.g. GOOG vs GOOGL) must fail closed.
        _current_ticker = str(
            target_ticker if target_ticker is not None else getattr(data, "ticker", None)
        ).strip().upper()
        _snapshot_ticker = str(getattr(payload, "ticker", "") or "").strip().upper()
        if not _current_ticker:
            return ("SNAPSHOT_TICKER_MISSING",)
        if not _snapshot_ticker:
            return ("SNAPSHOT_SECURITY_MISSING",)
        if _snapshot_ticker != _current_ticker:
            return ("SNAPSHOT_SECURITY_MISMATCH",)
        facts = require_qualified(
            snapshot, cutoff=cutoff, entity_cik=target_cik, ticker=_current_ticker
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
    # T70: a caller-supplied ticker must agree with the valuation data's ticker;
    # a mismatch would bind the context to a different security than the one being
    # valued. (Previously the ``ticker`` argument was silently ignored.)
    _data_ticker = getattr(data, "ticker", None)
    if (
        ticker is not None
        and _data_ticker
        and str(ticker).strip().upper() != str(_data_ticker).strip().upper()
    ):
        return EvidenceBuildResult(status="REJECTED", reasons=("TARGET_TICKER_CONFLICT",))
    # T39 A-4: derive the target issuer CIK from the valuation data, not from an
    # arbitrary caller value. A caller-supplied CIK that conflicts with the
    # underlying data is refused (a context must not be bound to a different
    # issuer than the one being valued).
    data_cik = getattr(data, "cik", None)
    if target_cik is None:
        target_cik = data_cik
    elif data_cik and _normalise_cik(target_cik) != _normalise_cik(data_cik):
        return EvidenceBuildResult(
            status="REJECTED", reasons=("TARGET_CIK_CONFLICT",)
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
            target_ticker=target_ticker,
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
            _binding_issues = _mapping_binding_issues(observations, mappings)
            if _binding_issues:
                return EvidenceBuildResult(status="REJECTED", reasons=_binding_issues)
            _data_ticker = str(getattr(data, "ticker", None) or "").strip().upper()
            if not _data_ticker:
                return EvidenceBuildResult(
                    status="REJECTED", reasons=("TARGET_TICKER_MISSING",)
                )
            if str(target_ticker or "").strip().upper() != _data_ticker:
                return EvidenceBuildResult(
                    status="REJECTED", reasons=("TARGET_TICKER_CONFLICT",)
                )
            # T72: the evidence-ingestion branch requires an independently declared
            # security identity (ticker-based) and refuses when it is absent rather
            # than silently skipping identity validation.
            _sec_id = str(
                getattr(getattr(data, "market", None), "security_identifier", "") or ""
            ).strip()
            if not _sec_id:
                return EvidenceBuildResult(
                    status="REJECTED", reasons=("SECURITY_IDENTITY_UNVERIFIABLE",)
                )
            _share_obs = (observations or {}).get("shares_outstanding")
            _share_concept = (
                str(getattr(getattr(_share_obs, "provenance", None), "concept", "") or "").strip()
                or None
            )
            context = ValuationEvidenceContext(
                cutoff=cutoff,
                facts=dict(observations),
                mappings=dict(mappings),
                ticker=target_ticker,
                currency=_valuation_currency(data),
                security_identifier=_sec_id,
                share_basis=target_share_basis,
                share_concept=_share_concept,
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
    "annual_fact_key",
    "build_qualification_context",
    "evidence_context_digest",
    "evidence_context_payload",
    "reconcile_annual_history_for_context",
    "resolve_ttm_target_date",
    "validate_snapshot_values",
]
