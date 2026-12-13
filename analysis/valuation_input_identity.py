"""T27 — canonical identity of the exact normalized valuation inputs.

The T25 fingerprint covered a hand-selected set of post-solve decision fields.
That was insufficient: OCF, capex, debt, cash, statement periods, share basis,
price timestamp and evidence provenance could change without invalidating a
trusted proof.

This module builds a *value-complete* identity from the normalized
``FinancialData``, the model result, the valuation cutoff and any M1–M5
evidence. Serialization is type-preserving and rejects unsupported objects
instead of silently calling ``str()``.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import fields, is_dataclass
from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Any, Dict, Mapping, Optional, Tuple

IDENTITY_SCHEMA = "t27-valuation-input-identity-v1"


class IdentityError(ValueError):
    """A material value cannot be represented completely and deterministically."""


def _canonical(value: Any, depth: int = 0) -> Any:
    if depth > 64:
        raise IdentityError("identity nesting exceeds 64 levels")
    if value is None:
        return {"t": "none"}
    if isinstance(value, bool):
        return {"t": "bool", "v": value}
    if isinstance(value, int) and not isinstance(value, bool):
        return {"t": "int", "v": str(value)}
    if isinstance(value, float):
        if not math.isfinite(value):
            raise IdentityError(f"non-finite float in valuation identity: {value!r}")
        return {"t": "float", "v": repr(value)}
    if isinstance(value, Enum):
        return {
            "t": "enum",
            "type": f"{type(value).__module__}.{type(value).__qualname__}",
            "v": _canonical(value.value, depth + 1),
        }
    if isinstance(value, str):
        return {"t": "str", "v": str(value)}
    if isinstance(value, Decimal):
        return {"t": "decimal", "v": str(value)}
    if isinstance(value, (datetime, date)):
        return {
            "t": "datetime" if isinstance(value, datetime) else "date",
            "v": value.isoformat(),
        }
    if isinstance(value, Mapping):
        items = []
        for key in sorted(value.keys(), key=lambda k: str(k)):
            if not isinstance(key, str):
                raise IdentityError(f"non-string mapping key in valuation identity: {key!r}")
            items.append([key, _canonical(value[key], depth + 1)])
        return {"t": "map", "v": items}
    if isinstance(value, (list, tuple)):
        return {
            "t": "list" if isinstance(value, list) else "tuple",
            "v": [_canonical(item, depth + 1) for item in value],
        }
    if is_dataclass(value) and not isinstance(value, type):
        return {
            "t": "dataclass",
            "type": f"{type(value).__module__}.{type(value).__qualname__}",
            "v": [
                [field.name, _canonical(getattr(value, field.name), depth + 1)]
                for field in fields(value)
            ],
        }
    raise IdentityError(
        f"unsupported object in valuation identity: {type(value).__module__}."
        f"{type(value).__qualname__}"
    )


def canonical_value(value: Any) -> Any:
    """Return a JSON-safe, type-tagged canonical representation."""
    return _canonical(value)


def canonical_json(value: Any) -> str:
    """Deterministic, type-preserving JSON. Unsupported objects fail closed."""
    return json.dumps(
        _canonical(value),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        allow_nan=False,
    )


def fingerprint(value: Any) -> str:
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def _object_fields(obj: Any) -> Dict[str, Any]:
    if obj is None:
        return {}
    if is_dataclass(obj) and not isinstance(obj, type):
        return {field.name: getattr(obj, field.name) for field in fields(obj)}
    if isinstance(obj, Mapping):
        return dict(obj)
    raise IdentityError(f"cannot enumerate valuation input object {type(obj).__name__}")


def _statement(obj: Any) -> Any:
    if obj is None:
        return None
    fields_dict = _object_fields(obj)
    # The ingestion clock is not a valuation input.  Including it made two
    # otherwise identical synthetic snapshots hash differently, which would
    # make a valid evidence context impossible to bind.
    fields_dict.pop("source_timestamp", None)
    return fields_dict


def _evidence_identity(
    *,
    qualification_context: Any = None,
    qualified_snapshot: Any = None,
    evidence_qualification: Any = None,
) -> Dict[str, Any]:
    if qualification_context is not None:
        return {
            "kind": "ValuationEvidenceContext",
            "context": _object_fields(qualification_context),
        }
    if qualified_snapshot is not None:
        payload = getattr(qualified_snapshot, "payload", None)
        return {
            "kind": "QualifiedSnapshot",
            "payload": _object_fields(payload) if payload is not None else None,
            "fingerprint": getattr(qualified_snapshot, "_fingerprint", None),
            "mac": getattr(qualified_snapshot, "_mac", None),
        }
    return {
        "kind": "none",
        "qualification": evidence_qualification,
    }


def _configuration_identity() -> Dict[str, Any]:
    """Deterministic identity of the configuration the model actually consumes."""
    try:
        from config import DEFAULT_DCF_CONFIG, DEFAULT_REVERSE_DCF_CONFIG
        return {
            "dcf": _object_fields(DEFAULT_DCF_CONFIG),
            "reverse_dcf": _object_fields(DEFAULT_REVERSE_DCF_CONFIG),
        }
    except Exception as exc:  # a missing config is not a pass
        raise IdentityError(f"configuration identity unavailable: {type(exc).__name__}") from exc


def build_valuation_input_identity(
    data: Any,
    result: Any,
    *,
    valuation_cutoff: Any = None,
    qualification_context: Any = None,
    qualified_snapshot: Any = None,
    evidence_qualification: Any = None,
    contract_version: Optional[str] = None,
) -> Dict[str, Any]:
    """Build the complete canonical identity of the inputs a model consumed."""
    market = getattr(data, "market", None)
    quality = getattr(data, "quality", None)
    ttm = getattr(data, "ttm", None)
    breakdown = getattr(result, "breakdown", None)
    if not isinstance(breakdown, dict):
        breakdown = {}
    # Never include the qualification payload itself: it is derived from this
    # identity and would create a self-referential digest.
    result_breakdown = {
        key: value
        for key, value in breakdown.items()
        if key
        not in {
            "final_qualification",
            "final_status",
            "qualification_input_fingerprint",
            "qualification_input_identity",
            "valuation_input_identity",
            "valuation_input_fingerprint",
        }
    }
    share_count = getattr(result, "share_count", None)
    comparability = getattr(result, "comparability", None)
    quality_fields = _object_fields(quality)
    # Ingestion clocks are not valuation inputs.
    quality_fields.pop("raw_source_timestamp", None)
    identity = {
        "schema": IDENTITY_SCHEMA,
        "contract_version": contract_version,
        "security": {
            "data_ticker": getattr(data, "ticker", None),
            "market_ticker": getattr(market, "ticker", None),
            "company_name": getattr(market, "company_name", None),
            "sector": getattr(market, "sector", None),
            "industry": getattr(market, "industry", None),
            "instrument_type": getattr(market, "instrument_type", None),
            "currency": getattr(market, "currency", None),
            "exchange": getattr(market, "exchange", None),
            "listing": getattr(market, "listing", None),
            "security_identifier": getattr(market, "security_identifier", None),
        },
        "issuer": {
            "cik": getattr(data, "cik", None),
            "market_cik": getattr(market, "cik", None),
            "issuer_name": getattr(market, "company_name", None),
        },
        "market": _object_fields(market),
        "quality": quality_fields,
        "ttm": _statement(ttm),
        "annual_income": [_statement(s) for s in (getattr(data, "annual_income", None) or [])],
        "quarterly_income": [_statement(s) for s in (getattr(data, "quarterly_income", None) or [])],
        "annual_balance_sheet": list(getattr(data, "annual_balance_sheet", None) or []),
        "quarterly_balance_sheet": list(getattr(data, "quarterly_balance_sheet", None) or []),
        "annual_cashflow": list(getattr(data, "annual_cashflow", None) or []),
        "quarterly_cashflow": list(getattr(data, "quarterly_cashflow", None) or []),
        "revenue_composition": getattr(data, "revenue_composition", None),
        "reconciliation": getattr(data, "reconciliation", None),
        "reconciliation_overrides": getattr(data, "reconciliation_overrides", None),
        "result": {
            "model_name": getattr(result, "model_name", None),
            "status": getattr(getattr(result, "status", None), "value", getattr(result, "status", None)),
            "value_per_share": getattr(result, "value_per_share", None),
            "enterprise_value": getattr(result, "enterprise_value", None),
            "equity_value": getattr(result, "equity_value", None),
            "assumptions": list(getattr(result, "assumptions", None) or []),
            "notes": list(getattr(result, "notes", None) or []),
            "breakdown": result_breakdown,
            "data_quality_score": getattr(result, "data_quality_score", None),
            "share_count": _object_fields(share_count) if share_count is not None else None,
            "comparability": comparability,
        },
        "configuration": _configuration_identity(),
        "evidence": _evidence_identity(
            qualification_context=qualification_context,
            qualified_snapshot=qualified_snapshot,
            evidence_qualification=evidence_qualification,
        ),
        "valuation_cutoff": valuation_cutoff,
    }
    # Validate now: an unrepresentable input must fail closed, not silently
    # collapse to repr(). Return the canonical, JSON-safe representation so it
    # can live in a result payload without leaking unsupported dataclasses.
    return canonical_value(identity)


def valuation_input_fingerprint(identity: Any) -> str:
    return fingerprint(identity)


def build_valuation_data_identity(
    data: Any, *, valuation_cutoff: Any = None
) -> Dict[str, Any]:
    """Canonical identity of the *data* a valuation consumes.

    This is deliberately result-independent: it is used to bind an evidence
    context to the exact TTM, annual, quarterly and market snapshot that the
    model will read.  A caller cannot reuse a context after changing any of
    those values without changing this fingerprint.
    """
    return build_valuation_input_identity(
        data, None, valuation_cutoff=valuation_cutoff
    )


def valuation_data_fingerprint(data: Any, *, valuation_cutoff: Any = None) -> str:
    return fingerprint(build_valuation_data_identity(data, valuation_cutoff=valuation_cutoff))


__all__ = [
    "IDENTITY_SCHEMA",
    "IdentityError",
    "build_valuation_data_identity",
    "build_valuation_input_identity",
    "canonical_json",
    "canonical_value",
    "fingerprint",
    "valuation_data_fingerprint",
    "valuation_input_fingerprint",
]
