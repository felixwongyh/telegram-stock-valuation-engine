"""T308 — process-local production capability for the TTM composition.

The capability binds the live TTM composition and Company Facts source bytes to
the original production request. It is issued only by the production evidence
builder, using the existing process-local HMAC signer. The capability is not an
SEC signature and does not prove SEC origin; it is a process-local capability
against ordinary public construction/replacement of the requirement.

The MAC covers the canonical live composition, selected observations, request
identity, and source bytes/digest. A copied MAC therefore cannot authorize
altered content, and a public ``dataclasses.replace`` or a new
``SecEvidenceRequirement`` without a valid capability fails verification.
"""
from __future__ import annotations

import hashlib
import json
import secrets
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Optional

from analysis.metric_reconciliation import CanonicalMetric
from analysis.sec_artifact_signer import _sign, verify_payload


@dataclass(frozen=True)
class ProductionRequestIdentity:
    """Identity of one production valuation request."""

    request_id: str
    ticker: str
    cutoff: datetime
    metric: CanonicalMetric


@dataclass(frozen=True)
class ProductionTtmCapability:
    """Process-local capability issued for one production request."""

    mac: str
    epoch: str
    request_identity: ProductionRequestIdentity
    # ``None`` is used only by legacy/test capabilities that have no raw source
    # bytes. Production issuance always supplies exact bytes.
    source_bytes: Optional[bytes]
    source_sha256: str


def new_production_request_identity(
    *, ticker: str, cutoff: datetime, metric: CanonicalMetric = CanonicalMetric.REVENUE
) -> ProductionRequestIdentity:
    return ProductionRequestIdentity(
        request_id=secrets.token_hex(16),
        ticker=str(ticker),
        cutoff=cutoff,
        metric=metric,
    )


def _iso(value: Any) -> Optional[str]:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return None if value is None else str(value)


def _observation_payload(observation: Any) -> dict[str, Any]:
    prov = getattr(observation, "provenance", None)
    return {
        "cik": str(getattr(prov, "cik", "") or ""),
        "accession": str(getattr(prov, "accession_number", "") or ""),
        "form": str(getattr(prov, "form", "") or ""),
        "filed": _iso(getattr(prov, "filed", None)),
        "period_start": _iso(getattr(prov, "period_start", None)),
        "period_end": _iso(getattr(prov, "period_end", None)),
        "concept": str(getattr(prov, "concept", "") or ""),
        "taxonomy": str(getattr(prov, "taxonomy", "") or ""),
        "unit": str(getattr(prov, "unit", "") or ""),
        "dimensions": [list(pair) for pair in (getattr(prov, "dimensions", ()) or ())],
        "value": float(getattr(observation, "value", 0.0)),
        "source_sha256": str(getattr(prov, "source_sha256", "") or ""),
    }


def _selection_payload(selection: Any) -> dict[str, Any]:
    selected = getattr(selection, "selected", None)
    return {
        "requested_concept": str(getattr(selection, "requested_concept", "") or ""),
        "requested_unit": str(getattr(selection, "requested_unit", "") or ""),
        "issuer_cik": str(getattr(selection, "issuer_cik", "") or ""),
        "period_start": _iso(getattr(selection, "period_start", None)),
        "period_end": _iso(getattr(selection, "period_end", None)),
        "selected": _observation_payload(selected) if selected is not None else None,
    }


def _composition_payload(composition_with_selection: Any) -> dict[str, Any]:
    result = getattr(composition_with_selection, "composition", None)
    composition = getattr(result, "composition", None)
    if composition is None:
        return {"composition": None, "selections": []}
    constituents = []
    for constituent in getattr(composition, "constituents", ()) or ():
        constituents.append({
            "role": str(getattr(constituent, "role", "") or ""),
            "accession": str(getattr(constituent, "accession_number", "") or ""),
            "form": str(getattr(constituent, "form", "") or ""),
            "filed": _iso(getattr(constituent, "filed", None)),
            "period_start": _iso(getattr(constituent, "period_start", None)),
            "period_end": _iso(getattr(constituent, "period_end", None)),
            "value": float(getattr(constituent, "value", 0.0)),
            "unit": str(getattr(constituent, "unit", "") or ""),
            "cik": str(getattr(constituent, "cik", "") or ""),
            "source_sha256": str(getattr(constituent, "source_sha256", "") or ""),
            "concept": str(getattr(constituent, "concept", "") or ""),
            "taxonomy": str(getattr(constituent, "taxonomy", "") or ""),
            "dimensions": [list(pair) for pair in (getattr(constituent, "dimensions", ()) or ())],
        })
    return {
        "metric": str(getattr(getattr(composition, "metric", None), "value", getattr(composition, "metric", ""))),
        "concept": str(getattr(composition, "concept", "") or ""),
        "taxonomy": str(getattr(composition, "taxonomy", "") or ""),
        "unit": str(getattr(composition, "unit", "") or ""),
        "dimensions": [list(pair) for pair in (getattr(composition, "dimensions", ()) or ())],
        "value": float(getattr(composition, "value", 0.0)),
        "ttm_start": _iso(getattr(composition, "ttm_start", None)),
        "ttm_end": _iso(getattr(composition, "ttm_end", None)),
        "constituents": constituents,
        "selections": [
            _selection_payload(s) for s in (getattr(composition_with_selection, "selections", ()) or ())
        ],
    }


def _payload(
    composition_with_selection: Any,
    request_identity: ProductionRequestIdentity,
    source_bytes: Optional[bytes],
    source_sha256: str,
) -> bytes:
    actual_source_sha = hashlib.sha256(source_bytes).hexdigest() if source_bytes is not None else None
    document = {
        "schema": "t308-ttm-production-capability-v1",
        "request": {
            "request_id": request_identity.request_id,
            "ticker": request_identity.ticker,
            "cutoff": _iso(request_identity.cutoff),
            "metric": str(getattr(request_identity.metric, "value", request_identity.metric)),
        },
        "source": {
            "sha256": source_sha256,
            "bytes_sha256": actual_source_sha,
            "bytes_length": len(source_bytes) if source_bytes is not None else None,
        },
        "composition": _composition_payload(composition_with_selection),
    }
    return json.dumps(document, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _issue_capability(
    composition_with_selection: Any,
    *,
    request_identity: ProductionRequestIdentity,
    source_bytes: Optional[bytes],
    source_sha256: str,
) -> ProductionTtmCapability:
    """Private issuance used only by the production evidence builder/tests."""
    if type(request_identity) is not ProductionRequestIdentity:
        raise TypeError("request identity must be an exact ProductionRequestIdentity")
    if source_bytes is not None and not isinstance(source_bytes, (bytes, bytearray)):
        raise TypeError("source bytes must be bytes or None")
    if source_bytes is not None:
        source_bytes = bytes(source_bytes)
        if hashlib.sha256(source_bytes).hexdigest() != str(source_sha256):
            raise ValueError("source digest does not match source bytes")
    payload = _payload(composition_with_selection, request_identity, source_bytes, str(source_sha256))
    mac, epoch = _sign(payload)
    return ProductionTtmCapability(
        mac=mac,
        epoch=epoch,
        request_identity=request_identity,
        source_bytes=source_bytes,
        source_sha256=str(source_sha256),
    )


def verify_capability(
    capability: Any,
    composition_with_selection: Any,
    *,
    expected_request_identity: Optional[ProductionRequestIdentity] = None,
    expected_source_sha256: Optional[str] = None,
) -> tuple[bool, str, str]:
    """Verify the capability against live content and the original request."""
    if type(capability) is not ProductionTtmCapability:
        return False, "TTM_CAPABILITY_MISSING", "production TTM capability is missing or not exact"
    request_identity = getattr(capability, "request_identity", None)
    if type(request_identity) is not ProductionRequestIdentity:
        return False, "TTM_CAPABILITY_INVALID", "capability request identity is invalid"
    if expected_request_identity is not None:
        if type(expected_request_identity) is not ProductionRequestIdentity:
            return False, "TTM_CAPABILITY_INVALID", "expected request identity is invalid"
        if request_identity != expected_request_identity:
            return False, "TTM_CAPABILITY_REQUEST_MISMATCH", "capability belongs to a different request"
    source_bytes = getattr(capability, "source_bytes", None)
    source_sha256 = str(getattr(capability, "source_sha256", "") or "")
    if source_bytes is not None:
        if not isinstance(source_bytes, (bytes, bytearray)):
            return False, "TTM_CAPABILITY_INVALID", "capability source bytes are invalid"
        source_bytes = bytes(source_bytes)
        if hashlib.sha256(source_bytes).hexdigest() != source_sha256:
            return False, "TTM_SOURCE_BYTES_MISMATCH", "capability source bytes do not match digest"
    if expected_source_sha256 is not None and source_sha256 != str(expected_source_sha256):
        return False, "TTM_SOURCE_DIGEST_MISMATCH", "requirement source digest differs from capability"
    payload = _payload(composition_with_selection, request_identity, source_bytes, source_sha256)
    if not verify_payload(payload, str(getattr(capability, "mac", "")), str(getattr(capability, "epoch", ""))):
        return False, "TTM_CAPABILITY_INVALID", "capability MAC/epoch does not verify"
    return True, "", ""


__all__ = [
    "ProductionRequestIdentity",
    "ProductionTtmCapability",
    "new_production_request_identity",
    "verify_capability",
]
