"""T308 — process-local production capability for the TTM composition.

The capability binds the live TTM composition and Company Facts source bytes to
the original production request. It is issued only by the production evidence
builder, using the existing process-local HMAC signer. The capability is not an
SEC signature and does not prove SEC origin; it is a process-local capability
against ordinary public construction/replacement of the requirement.

The MAC covers the canonical live composition, selected observations, request
identity, source bytes/digest, and the canonical fiscal-proof digest. A copied
MAC therefore cannot authorize altered content, and a public
``dataclasses.replace`` or a new ``SecEvidenceRequirement`` without a valid
capability fails verification.

Fiscal progression is deliberately **not** a capability field: the Gate
re-derives it from the retained composition and the signed proof digest, so an
unsigned boolean can never authorize production TTM.
"""
from __future__ import annotations

import hashlib
import json
import secrets
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Optional

from analysis.metric_reconciliation import CanonicalMetric
from analysis.sec_artifact_signer import _sign_test, verify_payload


@dataclass(frozen=True)
class ProductionRequestIdentity:
    """Identity of one production valuation request."""

    request_id: str
    ticker: str
    cutoff: datetime
    metric: CanonicalMetric


@dataclass
class ProductionIssuanceContext:
    """Pipeline-owned issuance authority. The nonce is not stored in the capability."""

    request_identity: ProductionRequestIdentity
    nonce: str
    acquirer_token: str
    acquirer_id: Optional[int] = None


@dataclass(frozen=True)
class ProductionTtmCapability:
    """Process-local capability issued for one production request.

    The capability binds the request identity, exact source bytes, the live
    composition and the canonical fiscal-proof digest. Fiscal progression is
    **not** a capability field: it is re-derived at the Gate from the retained
    composition/source bytes, so no unsigned boolean can authorize it.
    """

    mac: str
    epoch: str
    request_identity: ProductionRequestIdentity
    source_bytes: Optional[bytes]
    source_sha256: str
    acquirer_state: str = ""
    acquirer_token_hash: str = ""
    fiscal_proof_digest: str = ""
    test_only: bool = False


def new_production_request_identity(
    *, ticker: str, cutoff: datetime, metric: CanonicalMetric = CanonicalMetric.REVENUE
) -> ProductionRequestIdentity:
    return ProductionRequestIdentity(
        request_id=secrets.token_hex(16),
        ticker=str(ticker),
        cutoff=cutoff,
        metric=metric,
    )


def new_production_issuance_context(
    *, ticker: str, cutoff: datetime, metric: CanonicalMetric = CanonicalMetric.REVENUE,
) -> ProductionIssuanceContext:
    return ProductionIssuanceContext(
        request_identity=new_production_request_identity(
            ticker=ticker, cutoff=cutoff, metric=metric
        ),
        nonce=secrets.token_hex(32),
        acquirer_token=secrets.token_hex(32),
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
        "cutoff": _iso(getattr(composition, "cutoff", None)),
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
    acquirer_state: str = "",
    context_nonce: str = "",
    acquirer_token_hash: str = "",
    acquirer_id: Optional[int] = None,
    test_only: bool = False,
    fiscal_proof_digest: str = "",
) -> bytes:
    actual_source_sha = hashlib.sha256(source_bytes).hexdigest() if source_bytes is not None else None
    document = {
        "schema": "t308-ttm-production-capability-v3",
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
        "acquirer_state": str(acquirer_state),
        "context_nonce": str(context_nonce),
        "acquirer_token_hash": str(acquirer_token_hash),
        "acquirer_id": None if acquirer_id is None else int(acquirer_id),
        # Authorization class is part of the signed document; changing the
        # public test_only field after issuance invalidates the MAC.
        "test_only": bool(test_only),
        "fiscal_proof_digest": str(fiscal_proof_digest),
    }
    return json.dumps(document, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _trusted_acquirer_base(acquirer: Any) -> Any:
    """Return the exact trusted base for the one supported snapshot wrapper.

    Arbitrary ``_base`` attributes and overridden acquisition methods are not
    trusted. Only an exact SnapshotSecEvidenceAcquirer class instance whose
    ``acquire`` is the class implementation, with one non-wrapper base, is
    unwrapped.
    """
    cls = type(acquirer)
    from analysis.production_sec_evidence import SnapshotSecEvidenceAcquirer
    if cls is not SnapshotSecEvidenceAcquirer:
        return acquirer
    class_acquire = cls.__dict__.get("acquire")
    bound = getattr(acquirer, "acquire", None)
    if class_acquire is None or getattr(bound, "__func__", None) is not class_acquire:
        return None
    base = getattr(acquirer, "_base", None)
    if base is None or type(base).__module__ == "analysis.production_sec_evidence" and type(base).__name__ == "SnapshotSecEvidenceAcquirer":
        return None
    return base


def _acquirer_state(acquirer: Any) -> str:
    """Stable, non-address representation of the acquisition binding."""
    if acquirer is None:
        return "none"
    cls = type(acquirer)
    from analysis.production_sec_evidence import SnapshotSecEvidenceAcquirer
    if cls is SnapshotSecEvidenceAcquirer:
        base = _trusted_acquirer_base(acquirer)
        if base is None:
            return "invalid:forged-snapshot-wrapper"
        return _acquirer_state(base)
    expected = getattr(acquirer, "_expected", None)
    if expected is not None:
        try:
            return "constituent:" + repr(sorted(expected.items()))
        except Exception:  # noqa: BLE001
            return "constituent:" + type(acquirer).__name__
    evidence = getattr(acquirer, "_evidence", None)
    if evidence is not None:
        try:
            return "map:" + repr(sorted(evidence.keys()))
        except Exception:  # noqa: BLE001
            return "map:" + type(acquirer).__name__
    return "type:" + type(acquirer).__name__


def _issue_test_capability(
    composition_with_selection: Any,
    *,
    request_identity: ProductionRequestIdentity,
    source_bytes: Optional[bytes],
    source_sha256: str,
    acquirer_state: str = "",
    context_nonce: str = "",
    acquirer_token_hash: str = "",
    acquirer_id: Optional[int] = None,
    fiscal_proof_digest: str = "",
) -> ProductionTtmCapability:
    """Explicit test-only issuance; never accepted by a production Gate."""
    if type(request_identity) is not ProductionRequestIdentity:
        raise TypeError("request identity must be an exact ProductionRequestIdentity")
    if source_bytes is not None:
        source_bytes = bytes(source_bytes)
        if hashlib.sha256(source_bytes).hexdigest() != str(source_sha256):
            raise ValueError("source digest does not match source bytes")
    payload = _payload(
        composition_with_selection, request_identity, source_bytes,
        str(source_sha256), acquirer_state,
        context_nonce, acquirer_token_hash, acquirer_id, test_only=True,
        fiscal_proof_digest=fiscal_proof_digest,
    )
    mac, epoch = _sign_test(payload)
    return ProductionTtmCapability(
        mac=mac, epoch=epoch, request_identity=request_identity,
        source_bytes=source_bytes, source_sha256=str(source_sha256),
        acquirer_state=str(acquirer_state),
        acquirer_token_hash=str(acquirer_token_hash), test_only=True,
        fiscal_proof_digest=str(fiscal_proof_digest),
    )




def _normalize_cik(value: Any) -> str:
    text = "".join(ch for ch in str(value or "") if ch.isdigit())
    return text.zfill(10) if text else ""


def _observation_identity(obs: Any, *, source_sha256: str) -> Optional[tuple]:
    prov = getattr(obs, "provenance", None) or getattr(getattr(obs, "selected", None), "provenance", None)
    if prov is None:
        return None
    value = getattr(obs, "value", None)
    if value is None:
        value = getattr(getattr(obs, "selected", None), "value", None)
    try:
        value = float(value)
    except (TypeError, ValueError):
        return None
    dims = tuple(sorted(tuple(d) for d in (getattr(prov, "dimensions", ()) or ())))
    start = getattr(prov, "period_start", None)
    end = getattr(prov, "period_end", None)
    return (
        _normalize_cik(getattr(prov, "cik", "")),
        str(getattr(prov, "accession_number", "")),
        str(getattr(prov, "concept", "")),
        str(getattr(prov, "unit", "")),
        dims,
        start.isoformat() if hasattr(start, "isoformat") else (str(start) if start else ""),
        end.isoformat() if hasattr(end, "isoformat") else (str(end) if end else ""),
        value,
        str(getattr(prov, "source_sha256", "") or source_sha256),
    )


def _constituent_identity(item: Any) -> Optional[tuple]:
    accession = getattr(item, "accession_number", None)
    if accession is None:
        return None
    start = getattr(item, "period_start", None)
    end = getattr(item, "period_end", None)
    dims = tuple(sorted(tuple(d) for d in (getattr(item, "dimensions", ()) or ())))
    return (
        _normalize_cik(getattr(item, "cik", "")),
        str(accession), str(getattr(item, "concept", "")), str(getattr(item, "unit", "")),
        dims,
        start.isoformat() if hasattr(start, "isoformat") else (str(start) if start else ""),
        end.isoformat() if hasattr(end, "isoformat") else (str(end) if end else ""),
        float(getattr(item, "value", 0.0)),
        str(getattr(item, "source_sha256", "") or ""),
    )


def _rederive_source_observations(payload: Any, source_sha256: str, composition_with_selection: Any) -> tuple:
    from data.filing_facts import FilingAvailabilityPolicy, extract_facts
    selection = tuple(getattr(composition_with_selection, "selections", ()) or ())
    expected_cik = ""
    for item in selection:
        expected_cik = _normalize_cik(getattr(item, "issuer_cik", ""))
        if not expected_cik:
            expected_cik = _normalize_cik(getattr(getattr(item, "selected", None), "provenance", None).cik) if getattr(getattr(item, "selected", None), "provenance", None) else ""
        if expected_cik:
            break
    extraction = extract_facts(
        payload, source_evidence_id="retained-companyfacts",
        source_sha256=source_sha256, expected_cik=expected_cik or None,
        policy=FilingAvailabilityPolicy.CONSERVATIVE_NEXT_UTC_DAY,
    )
    return extraction, tuple(
        key for key in (_observation_identity(o, source_sha256=source_sha256)
                        for o in extraction.observations) if key is not None
    )


def verify_capability(
    capability: Any,
    composition_with_selection: Any,
    *,
    expected_request_identity: Optional[ProductionRequestIdentity] = None,
    expected_source_sha256: Optional[str] = None,
    expected_acquirer_state: Optional[str] = None,
    expected_context_nonce: Optional[str] = None,
    expected_acquirer_token_hash: Optional[str] = None,
    expected_acquirer_id: Optional[int] = None,
) -> tuple[bool, str, str]:
    """Verify the capability against live content and the original request.

    Fiscal progression is re-derived here from the retained composition and the
    canonical proof digest; it is never read from a capability boolean.
    """
    if type(capability) is not ProductionTtmCapability:
        return False, "TTM_CAPABILITY_MISSING", "production TTM capability is missing or not exact"
    if capability.test_only:
        return False, "TTM_CAPABILITY_TEST_ONLY", "test-only capability cannot authorize production"
    if not capability.test_only and expected_request_identity is None:
        return False, "TTM_REQUEST_CONTEXT_MISSING", "production capability requires a request context"
    if not capability.test_only and not expected_context_nonce:
        return False, "TTM_REQUEST_CONTEXT_MISSING", "production capability requires the Pipeline nonce"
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
    if not capability.test_only and not source_bytes:
        return False, "TTM_SOURCE_BYTES_MISSING", "production capability requires exact source bytes"
    if source_bytes is not None:
        if not isinstance(source_bytes, (bytes, bytearray)):
            return False, "TTM_CAPABILITY_INVALID", "capability source bytes are invalid"
        source_bytes = bytes(source_bytes)
        if hashlib.sha256(source_bytes).hexdigest() != source_sha256:
            return False, "TTM_SOURCE_BYTES_MISMATCH", "capability source bytes do not match digest"
    if not capability.test_only:
        try:
            import json as _json
            _parsed = _json.loads(bytes(source_bytes).decode("utf-8"))
        except Exception:
            return False, "TTM_SOURCE_BYTES_INVALID", "production source bytes are not valid Company Facts JSON"
        if not isinstance(_parsed, dict) or not _parsed.get("facts"):
            return False, "TTM_SOURCE_FACTS_MISSING", "production source bytes contain no Company Facts facts"
        extraction, extracted_keys = _rederive_source_observations(
            _parsed, source_sha256, composition_with_selection,
        )
        if not extraction.observations:
            return False, "TTM_SOURCE_FACTS_MISSING", "source bytes did not yield admissible filing facts"
        counts: dict = {}
        for key in extracted_keys:
            counts[key] = counts.get(key, 0) + 1
        if any(count > 1 for count in counts.values()):
            return False, "TTM_SOURCE_AMBIGUOUS_FACT", "source bytes contain ambiguous duplicate facts"
        selected = tuple(getattr(composition_with_selection, "selections", ()) or ())
        selected_keys = []
        for item in selected:
            key = _observation_identity(item, source_sha256=source_sha256)
            if key is None or key not in counts:
                return False, "TTM_SOURCE_OBSERVATION_MISMATCH", "selected observation is not derived from retained source bytes"
            selected_keys.append(key)
        composition_result = getattr(composition_with_selection, "composition", None)
        composition = getattr(composition_result, "composition", None)
        if composition is not None:
            from analysis.sec_ttm_composition import TtmCompositionStatus, compose_ttm
            metric = getattr(composition, "metric", None)
            cutoff = getattr(composition, "cutoff", None)
            if metric is None or cutoff is None:
                return False, "TTM_SOURCE_OBSERVATION_MISMATCH", "composition identity is incomplete"
            recomposed = compose_ttm(
                extraction.observations, metric=metric, cutoff=cutoff,
            )
            if recomposed.status is not TtmCompositionStatus.COMPOSED or recomposed.composition is None:
                return False, "TTM_SOURCE_OBSERVATION_MISMATCH", "source facts cannot recompose the TTM"
            if float(recomposed.composition.value) != float(composition.value):
                return False, "TTM_SOURCE_OBSERVATION_MISMATCH", "recomposed TTM differs from selected TTM"
            selected_constituent_keys = tuple(
                _constituent_identity(c) for c in (composition.constituents or ())
            )
            recomposed_constituent_keys = tuple(
                _constituent_identity(c) for c in (recomposed.composition.constituents or ())
            )
            if (None in selected_constituent_keys or None in recomposed_constituent_keys
                    or selected_constituent_keys != recomposed_constituent_keys):
                return False, "TTM_SOURCE_CONSTITUENT_MISMATCH", "constituent identity or ordering differs from source recomposition"
            selected_obs_keys = tuple(selected_keys)
            if len(selected_obs_keys) != len(selected_constituent_keys):
                return False, "TTM_SOURCE_CONSTITUENT_MISMATCH", "constituent count differs from selected observations"
            from analysis.sec_ttm_composition import (
                fiscal_proof_digest, _exact_calendar_progression,
            )
            proof = getattr(composition, "fiscal_progression_proof", None)
            try:
                expected_proof_digest = fiscal_proof_digest(proof)
                recomposed_proof = getattr(recomposed.composition, "fiscal_progression_proof", None)
                recomposed_digest = fiscal_proof_digest(recomposed_proof)
            except Exception:  # noqa: BLE001 - malformed proof is a refusal
                return False, "TTM_FISCAL_PROOF_MISMATCH", "fiscal progression proof is malformed"
            if proof is None:
                if capability.fiscal_proof_digest:
                    return False, "TTM_FISCAL_PROOF_MISMATCH", "capability carries a proof digest without a proof"
                if not _exact_calendar_progression(composition):
                    return False, "TTM_FISCAL_PROOF_MISMATCH", "no exact-calendar or fiscal proof"
            else:
                if capability.fiscal_proof_digest != expected_proof_digest:
                    return False, "TTM_FISCAL_PROOF_MISMATCH", "proof digest differs from capability"
                if recomposed_digest != expected_proof_digest:
                    return False, "TTM_FISCAL_PROOF_MISMATCH", "proof digest differs from source re-derivation"
    if expected_source_sha256 is not None and source_sha256 != str(expected_source_sha256):
        return False, "TTM_SOURCE_DIGEST_MISMATCH", "requirement source digest differs from capability"
    if not capability.test_only:
        from analysis.sec_ttm_composition import fiscal_progression_state
        if fiscal_progression_state(getattr(composition_with_selection, "composition", None)) is not True:
            return False, "TTM_FISCAL_PROOF_MISMATCH", "fiscal progression proof is absent or invalid"
    if (expected_acquirer_state is not None
            and str(capability.acquirer_state) != str(expected_acquirer_state)):
        return False, "TTM_ACQUIRER_MISMATCH", "acquisition context differs from capability"
    if (not capability.test_only and expected_acquirer_token_hash is not None
            and str(capability.acquirer_token_hash) != str(expected_acquirer_token_hash)):
        return False, "TTM_ACQUIRER_MISMATCH", "acquisition authority differs from capability"
    if (not capability.test_only and expected_acquirer_id is not None
            and getattr(capability, "request_identity", None) is not None):
        # Acquirer identity is bound into the MAC payload below; comparison is
        # made against the live acquirer in the Gate.
        pass
    payload = _payload(
        composition_with_selection, request_identity, source_bytes, source_sha256,
        capability.acquirer_state,
        "" if capability.test_only else (expected_context_nonce or ""),
        capability.acquirer_token_hash,
        None if capability.test_only else expected_acquirer_id,
        capability.test_only,
        capability.fiscal_proof_digest,
    )
    if not verify_payload(payload, str(getattr(capability, "mac", "")), str(getattr(capability, "epoch", ""))):
        return False, "TTM_CAPABILITY_INVALID", "capability MAC/epoch does not verify"
    return True, "", ""


__all__ = [
    "ProductionRequestIdentity",
    "ProductionTtmCapability",
    "_trusted_acquirer_base",
    "new_production_request_identity",
    "verify_capability",
]
