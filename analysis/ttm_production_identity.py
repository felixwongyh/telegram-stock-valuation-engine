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
from typing import Any, Dict, Optional, Tuple

from analysis.metric_reconciliation import CanonicalMetric
from analysis.sec_artifact_signer import _sign_test, verify_payload

#: Capability schema without an external trust bundle (T308/T331 behaviour).
CAPABILITY_SCHEMA_V3 = "t308-ttm-production-capability-v3"
#: Capability schema that additionally binds a canonical trust-bundle digest.
CAPABILITY_SCHEMA_V4 = "ttm-production-capability-v4"

TRUST_BUNDLE_SCHEMA = "ttm-trust-bundle-v1"
TRUST_ARTIFACT_KINDS = frozenset(
    {"companyfacts", "submissions", "index", "primary", "instance",
     "historical_submissions"}
)

#: Optional artifact kinds. They are bound when the acquisition actually used
#: them (historical submissions shards), but are not required for acquisitions
#: resolved entirely from ``filings.recent``.
OPTIONAL_TRUST_ARTIFACT_KINDS = frozenset({"historical_submissions"})


def _is_lower_sha256(value: str) -> bool:
    return (
        isinstance(value, str)
        and len(value) == 64
        and all(ch in "0123456789abcdef" for ch in value)
    )


def canonical_trust_bundle_sha256(
    artifacts: "list[tuple[str, str]] | tuple[tuple[str, str], ...]",
    transport_policy_sha256: str = "",
) -> str:
    """Canonical digest of an artifact set and its transport policy (M-1).

    Input is a sequence of ``(kind, sha256)`` pairs. Kinds are restricted to the
    SEC artifacts actually acquired, must be unique, and digests must be strict
    lowercase SHA-256. Ordering is normalised by kind, so reordering inputs cannot
    change the digest. The canonical document is explicit and versioned. When
    ``transport_policy_sha256`` is supplied it must be a strict lowercase SHA-256
    and is bound into the same document.
    """
    if not isinstance(artifacts, (list, tuple)) or not artifacts:
        raise ValueError("trust bundle requires a non-empty sequence of (kind, sha256)")

    rows: list[dict[str, str]] = []
    seen: set[str] = set()
    for item in artifacts:
        if not isinstance(item, (list, tuple)) or len(item) != 2:
            raise ValueError("each trust-bundle entry must be a (kind, sha256) pair")
        kind = str(item[0] or "")
        digest = str(item[1] or "")
        if kind not in TRUST_ARTIFACT_KINDS:
            raise ValueError(f"unsupported trust artifact kind: {kind!r}")
        if kind in seen:
            raise ValueError(f"duplicate trust artifact kind: {kind!r}")
        if not _is_lower_sha256(digest):
            raise ValueError(f"trust artifact {kind!r} digest is not lowercase sha256")
        seen.add(kind)
        rows.append({"kind": kind, "sha256": digest})

    document = {
        "schema": TRUST_BUNDLE_SCHEMA,
        "artifacts": sorted(rows, key=lambda row: row["kind"]),
    }
    policy = str(transport_policy_sha256 or "")
    if policy:
        if not _is_lower_sha256(policy):
            raise ValueError("transport policy digest is not lowercase sha256")
        document["transport_policy_sha256"] = policy
    return hashlib.sha256(
        json.dumps(document, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


#: Artifact kinds a **production v4** trust bundle must bind.
#:
#: All five are REQUIRED (there is no optional kind): each is an artifact the
#: production acquisition path actually reads for the filings the TTM is built
#: from, and each is independently re-derivable at the Gate from the acquisition
#: the Gate itself performs:
#:
#: ``companyfacts``  the exact Company Facts payload the TTM observations come from
#:                  (capability ``source_sha256``).
#: ``submissions``  the Submissions JSON that resolves accession -> form/filing
#:                  date/primary document (carried on every artifact binding).
#: ``index``        the filing ``index.json`` used to select the XBRL instance.
#: ``primary``      the primary filing document bound for the accession.
#: ``instance``     the XBRL instance document bound for the accession.
#:
#: A bundle that omits any of these cannot describe the acquisition it claims to
#: authorize, so the builder refuses to mint one and the Gate refuses to accept
#: one. Duplicate kinds are rejected by :func:`canonical_trust_bundle_sha256`.
PRODUCTION_TRUST_ARTIFACT_KINDS: tuple = (
    "companyfacts", "submissions", "index", "primary", "instance",
)

#: Schema of the per-kind aggregate document (see
#: :func:`aggregate_artifact_digest`). Versioned so an aggregate is never
#: silently re-interpreted under new semantics.
TRUST_ARTIFACT_AGGREGATE_SCHEMA = "ttm-trust-artifact-aggregate-v1"


def aggregate_artifact_digest(kind: str, entries: Any) -> str:
    """Deterministic digest over **all** artifacts of one kind.

    ``entries`` is a sequence of ``(label, sha256)`` pairs, where ``label`` is the
    stable identity of that artifact within the kind (an accession number, or the
    CIK for the per-issuer payloads). A request may acquire several artifacts of
    the same kind (e.g. a primary document per accession), but the canonical
    bundle must contain each *kind* exactly once, so the per-kind set is
    aggregated here and then bound as a single entry.

    Labels must be unique, non-empty and order-independent; digests must be strict
    lowercase SHA-256. An empty set is refused.
    """
    if kind not in TRUST_ARTIFACT_KINDS:
        raise ValueError(f"unsupported trust artifact kind: {kind!r}")
    if not isinstance(entries, (list, tuple)) or not entries:
        raise ValueError(f"trust artifact kind {kind!r} requires at least one artifact")
    rows = []
    seen = set()
    for entry in entries:
        if not isinstance(entry, (list, tuple)) or len(entry) != 2:
            raise ValueError("each artifact entry must be a (label, sha256) pair")
        label = str(entry[0] or "")
        digest = str(entry[1] or "")
        if not label:
            raise ValueError(f"trust artifact {kind!r} entry has an empty label")
        if label in seen:
            raise ValueError(f"duplicate trust artifact {kind!r} label: {label!r}")
        if not _is_lower_sha256(digest):
            raise ValueError(f"trust artifact {kind!r} digest is not lowercase sha256")
        seen.add(label)
        rows.append({"label": label, "sha256": digest})
    document = {
        "schema": TRUST_ARTIFACT_AGGREGATE_SCHEMA,
        "kind": kind,
        "entries": sorted(rows, key=lambda row: row["label"]),
    }
    return hashlib.sha256(
        json.dumps(document, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def build_production_trust_bundle(
    artifacts_by_kind: Any,
    transport_policy_sha256: str = "",
) -> str:
    """Canonical production bundle digest over the required kind set (M-1/M-2).

    ``artifacts_by_kind`` maps every kind in
    :data:`PRODUCTION_TRUST_ARTIFACT_KINDS` to its ``(label, sha256)`` entries.
    ``historical_submissions`` is optional and must be present only when the
    acquisition actually used historical shards. Missing required kinds, unknown
    extra kinds, or an invalid policy digest are refused.
    """
    if not isinstance(artifacts_by_kind, dict):
        raise ValueError("trust bundle requires a mapping of kind -> artifact entries")
    kinds = set(artifacts_by_kind)
    required = set(PRODUCTION_TRUST_ARTIFACT_KINDS)
    missing = sorted(required - kinds)
    if missing:
        raise ValueError(f"trust bundle is missing required artifact kind(s): {missing}")
    allowed = required | OPTIONAL_TRUST_ARTIFACT_KINDS
    extra = sorted(kinds - allowed)
    if extra:
        raise ValueError(f"trust bundle contains unsupported artifact kind(s): {extra}")
    return canonical_trust_bundle_sha256([
        (kind, aggregate_artifact_digest(kind, artifacts_by_kind[kind]))
        for kind in sorted(kinds)
    ], transport_policy_sha256=transport_policy_sha256)


def trust_bundle_from_evidence(
    source_sha256: str, evidences: Any, *,
    transport_policy_sha256: str = "",
) -> str:
    """Derive the production bundle digest from the **actual** acquisitions.

    Both the production Builder and the Gate call this with the acquisitions they
    themselves performed, so the digest is a statement about real artifact bytes
    (and, at the Gate, an independent re-derivation rather than a copied value).
    Any missing digest, refused acquisition or malformed value raises; there is no
    partial-bundle mode.

    Historical submissions shards are bound as the optional
    ``historical_submissions`` kind; the selected row digest is included so a
    changed row in an unchanged shard also invalidates the bundle (M-2).
    """
    if not _is_lower_sha256(str(source_sha256 or "")):
        raise ValueError("companyfacts source digest is not lowercase sha256")
    seen: Dict[Tuple[str, str], Tuple[str, str, str, str]] = {}
    submissions, index, primary, instance = {}, {}, {}, {}
    historical: list[tuple[str, str]] = []
    for ev in evidences:
        if not getattr(ev, "ok", False):
            raise ValueError("a refused acquisition cannot contribute to a trust bundle")
        cik = str(getattr(ev, "cik", "") or "")
        accession = str(getattr(ev, "accession", "") or "")
        if not cik or not accession:
            raise ValueError("acquired evidence lacks cik/accession identity")
        pb = getattr(ev, "primary_binding", None)
        ib = getattr(ev, "instance_binding", None)
        if pb is None or ib is None:
            raise ValueError("acquired evidence lacks a bound primary/instance artifact")
        digests = (
            str(getattr(ev, "submissions_sha256", "") or ""),
            str(getattr(ev, "index_sha256", "") or ""),
            str(getattr(pb, "artifact_sha256", "") or ""),
            str(getattr(ib, "artifact_sha256", "") or ""),
        )
        key = (cik, accession)
        previous = seen.get(key)
        if previous is not None:
            # One accession legitimately backs several roles (e.g. a current and
            # a prior YTD fact from the same filing). Identical bytes are the same
            # acquisition; *different* bytes under one accession are a conflict
            # and must never be silently resolved in favour of the first one.
            if previous != digests:
                raise ValueError(
                    f"conflicting acquisitions for accession {accession}"
                )
            continue
        seen[key] = digests
        submissions[cik] = digests[0]
        index[accession] = digests[1]
        primary[accession] = digests[2]
        instance[accession] = digests[3]
        shards = getattr(ev, "submissions_shards", ()) or ()
        if shards:
            for name, shard_digest in shards:
                if not _is_lower_sha256(str(shard_digest or "")):
                    raise ValueError("historical submissions shard digest is invalid")
                historical.append((
                    f"{cik}:{accession}:shard:{name}",
                    str(shard_digest),
                ))
            selected_name = str(getattr(ev, "selected_shard_name", "") or "")
            selected_digest = str(getattr(ev, "selected_shard_sha256", "") or "")
            selected_row = str(getattr(ev, "selected_row_sha256", "") or "")
            if selected_name:
                if not _is_lower_sha256(selected_digest):
                    raise ValueError("selected historical shard digest is invalid")
                historical.append((
                    f"{cik}:{accession}:selected_shard",
                    selected_digest,
                ))
            if selected_row:
                if not _is_lower_sha256(selected_row):
                    raise ValueError("selected historical row digest is invalid")
                historical.append((
                    f"{cik}:{accession}:selected_row",
                    selected_row,
                ))
    if not seen:
        raise ValueError("no acquisitions were supplied for the trust bundle")
    artifacts = {
        "companyfacts": [("source", str(source_sha256))],
        "submissions": sorted(submissions.items()),
        "index": sorted(index.items()),
        "primary": sorted(primary.items()),
        "instance": sorted(instance.items()),
    }
    if historical:
        artifacts["historical_submissions"] = sorted(historical)
    return build_production_trust_bundle(
        artifacts, transport_policy_sha256=transport_policy_sha256,
    )


def trust_bundle_required(*, environ: Any = None) -> bool:
    """Whether the effective production trust configuration requires a v4 bundle.

    The rule is deliberately narrow and documented:

    * ``UVE_SEC_TLS_PROFILE=CONTROLLED`` -- the controlled transport profile is
      the production trust boundary, so a capability that does not bind the
      artifacts it was issued over is refused (v3 is not acceptable).
    * ``UVE_SEC_TRUST_POLICY`` ``OFF``/``SHADOW`` -- v3 remains acceptable. SHADOW
      is observational only and must never change a refusal outcome, so it cannot
      make v4 mandatory. ``REQUIRED`` is unreachable (``SecTrustConfigError``).

    A capability that *does* carry a v4 digest is always verified against the
    Gate's own re-derivation, whatever this returns.

    An *invalid* controlled configuration (missing CA bundle, no allowed host)
    is treated as requiring v4: the Gate must fail closed on a broken trust
    configuration rather than raise out of the pipeline or silently downgrade.
    """
    from data.sec_edgar_client import (
        SecTlsConfigError,
        SecTlsProfile,
        resolve_sec_tls_config,
    )

    try:
        config = resolve_sec_tls_config(environ)
    except SecTlsConfigError:
        return True
    return config.profile is SecTlsProfile.CONTROLLED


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
    #: Canonical digest of the acquired-artifact trust bundle (v4). Empty keeps
    #: the exact v3 payload/MAC semantics; non-empty switches to schema v4.
    trust_bundle_sha256: str = ""
    #: M-1: canonical transport-policy digest bound through the trust bundle.
    transport_policy_sha256: str = ""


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


def _mode_value(mode: Any) -> Optional[str]:
    """Canonical serialization of the composition mode for the signed payload."""
    if mode is None:
        return None
    return str(getattr(mode, "value", mode))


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
    trust_bundle_sha256: str = "",
) -> bytes:
    actual_source_sha = hashlib.sha256(source_bytes).hexdigest() if source_bytes is not None else None
    trust_digest = str(trust_bundle_sha256 or "")
    if trust_digest and not _is_lower_sha256(trust_digest):
        raise ValueError("trust_bundle_sha256 must be a lowercase sha256 or empty")
    document = {
        "schema": CAPABILITY_SCHEMA_V4 if trust_digest else CAPABILITY_SCHEMA_V3,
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
        # T345/H1-M1: the integration mode is a policy input used by the
        # verifier's source re-derivation. It must be part of the MAC, not a
        # caller-supplied wrapper field the verifier trusts implicitly.
        "composition_mode": _mode_value(getattr(composition_with_selection, "mode", None)),
        "acquirer_state": str(acquirer_state),
        "context_nonce": str(context_nonce),
        "acquirer_token_hash": str(acquirer_token_hash),
        "acquirer_id": None if acquirer_id is None else int(acquirer_id),
        # Authorization class is part of the signed document; changing the
        # public test_only field after issuance invalidates the MAC.
        "test_only": bool(test_only),
        "fiscal_proof_digest": str(fiscal_proof_digest),
    }
    if trust_digest:
        document["trust_bundle_sha256"] = trust_digest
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
    trust_bundle_sha256: str = "",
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
        trust_bundle_sha256=trust_bundle_sha256,
    )
    mac, epoch = _sign_test(payload)
    return ProductionTtmCapability(
        mac=mac, epoch=epoch, request_identity=request_identity,
        source_bytes=source_bytes, source_sha256=str(source_sha256),
        acquirer_state=str(acquirer_state),
        acquirer_token_hash=str(acquirer_token_hash), test_only=True,
        fiscal_proof_digest=str(fiscal_proof_digest),
        trust_bundle_sha256=str(trust_bundle_sha256 or ""),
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


def _source_derived_proof(
    observations: Any, composition: Any, source_sha256: str, cutoff: Any,
) -> tuple:
    """Rebuild the fiscal-progression proof from source-derived observations.

    The caller-supplied ``composition.fiscal_progression_proof`` is **never**
    consulted for values: any proof is reconstructed from the exact source
    observations (matched by full constituent identity to the composition's
    FY/CUR/PY roles) and independently validated by the canonical builder.

    Scope (O-7): every observation here comes from the single Company Facts
    payload the capability binds. The proof's ``prior_original_observation``
    accession is therefore *not* independently acquired by this process; a
    matching digest proves the claim was derived from those bytes, not that the
    prior filing was fetched or authenticated. The
    returned proof and the FY/CUR/PY source observations are the only things the
    caller may recompose with; the proof's canonical digest is later compared
    with the digest bound into the production capability MAC.

    Returns ``(proof, [prior_fy, current_ytd, prior_ytd], refusal_code_or_None)``.
    """
    from analysis.sec_ttm_integration import _build_fiscal_progression_proof

    by_role = {
        str(getattr(c, "role", "")): c
        for c in (getattr(composition, "constituents", ()) or ())
    }
    source_index: dict = {}
    for obs in observations:
        key = _observation_identity(obs, source_sha256=source_sha256)
        if key is not None:
            source_index.setdefault(key, obs)

    def _source_for(role: str) -> Any:
        constituent = by_role.get(role)
        if constituent is None:
            return None
        return source_index.get(_constituent_identity(constituent))

    prior_fy = _source_for("prior_fy")
    current_ytd = _source_for("current_ytd")
    prior_ytd = _source_for("prior_ytd")
    if prior_fy is None or current_ytd is None or prior_ytd is None:
        return None, None, "TTM_SOURCE_CONSTITUENT_MISMATCH"
    proof, _detail = _build_fiscal_progression_proof(
        list(observations), prior_fy, current_ytd, prior_ytd, cutoff,
    )
    if proof is None:
        return None, None, "TTM_FISCAL_PROOF_MISMATCH"
    return proof, [prior_fy, current_ytd, prior_ytd], None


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
    require_trust_bundle: bool = False,
    expected_trust_bundle_sha256: Optional[str] = None,
) -> tuple[bool, str, str]:
    """Verify the capability against live content and the original request.

    Fiscal progression is re-derived here from the retained composition and the
    canonical proof digest; it is never read from a capability boolean.

    ``require_trust_bundle`` refuses a capability that binds no trust-bundle
    digest (v3) when the effective transport trust configuration demands v4.
    ``expected_trust_bundle_sha256`` is the digest the *caller* independently
    derived from the artifacts it actually acquired; when supplied, the
    MAC-bound digest must match it exactly.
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
    # Digest syntax is checked before the payload is canonicalized so a malformed
    # value becomes a typed refusal instead of an escaping ValueError (F-4).
    capability_proof_digest = str(getattr(capability, "fiscal_proof_digest", "") or "")
    if capability_proof_digest and not _is_lower_sha256(capability_proof_digest):
        return False, "TTM_CAPABILITY_INVALID", "capability fiscal-proof digest is malformed"
    bundle_digest = str(getattr(capability, "trust_bundle_sha256", "") or "")
    if bundle_digest and not _is_lower_sha256(bundle_digest):
        return False, "TTM_CAPABILITY_INVALID", "capability trust-bundle digest is malformed"
    if require_trust_bundle and not bundle_digest:
        return False, "TTM_TRUST_BUNDLE_REQUIRED", (
            "controlled transport requires a capability that binds a trust bundle"
        )
    if expected_trust_bundle_sha256 is not None:
        expected_bundle = str(expected_trust_bundle_sha256 or "")
        if not _is_lower_sha256(expected_bundle):
            return False, "TTM_TRUST_BUNDLE_MISMATCH", (
                "independently derived trust-bundle digest is malformed"
            )
        if bundle_digest != expected_bundle:
            return False, "TTM_TRUST_BUNDLE_MISMATCH", (
                "capability trust-bundle digest differs from the independent derivation"
            )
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
            metric = getattr(composition, "metric", None)
            cutoff = getattr(composition, "cutoff", None)
            if metric is None or cutoff is None:
                return False, "TTM_SOURCE_OBSERVATION_MISMATCH", "composition identity is incomplete"
            # H-1/T343: the Builder and the verifier must use exactly the same
            # selection semantics. Re-running only ``compose_ttm`` over the raw
            # extraction re-admits facts that ``select_triple_and_compose``
            # filters (concept/unit/frame/chronology/latest-eligible), so a
            # legitimate exact-calendar capability was refused. The shared
            # selector is the authoritative derivation; it also rebuilds any
            # 52/53-week fiscal proof from the same source observations.
            from analysis.sec_ttm_integration import (
                TtmIntegrationStatus,
                select_triple_and_compose,
            )
            wrapper_mode = getattr(composition_with_selection, "mode", None)
            mode_value = _mode_value(wrapper_mode)
            if mode_value not in {"CURRENT", "BACKTEST"}:
                # T345/H1-M1: no silent CURRENT fallback in production. A
                # missing or unknown mode is a capability-policy refusal, not a
                # legacy convenience.
                return False, "TTM_CAPABILITY_INVALID", (
                    "production capability has a missing or unknown composition mode"
                )
            from analysis.sec_ttm_integration import TtmIntegrationMode

            wrapper_mode = TtmIntegrationMode(mode_value)
            recomposed = select_triple_and_compose(
                extraction.observations,
                metric=metric,
                concept=str(getattr(composition, "concept", "") or ""),
                unit=str(getattr(composition, "unit", "") or ""),
                cutoff=cutoff,
                mode=wrapper_mode,
            )
            if (recomposed.status is not TtmIntegrationStatus.COMPOSED
                    or recomposed.composition is None
                    or recomposed.composition.composition is None):
                return False, "TTM_SOURCE_OBSERVATION_MISMATCH", "source facts cannot recompose the TTM"
            source_proof = getattr(
                recomposed.composition.composition, "fiscal_progression_proof", None,
            )
            if float(recomposed.composition.composition.value) != float(composition.value):
                return False, "TTM_SOURCE_OBSERVATION_MISMATCH", "recomposed TTM differs from selected TTM"
            selected_constituent_keys = tuple(
                _constituent_identity(c) for c in (composition.constituents or ())
            )
            recomposed_constituent_keys = tuple(
                _constituent_identity(c) for c in (recomposed.composition.composition.constituents or ())
            )
            if (None in selected_constituent_keys or None in recomposed_constituent_keys
                    or selected_constituent_keys != recomposed_constituent_keys):
                return False, "TTM_SOURCE_CONSTITUENT_MISMATCH", "constituent identity or ordering differs from source recomposition"
            selected_obs_keys = tuple(selected_keys)
            if len(selected_obs_keys) != len(selected_constituent_keys):
                return False, "TTM_SOURCE_CONSTITUENT_MISMATCH", "constituent count differs from selected observations"
            from analysis.sec_ttm_composition import fiscal_proof_digest
            try:
                source_proof_digest = fiscal_proof_digest(source_proof)
                claimed_proof = getattr(composition, "fiscal_progression_proof", None)
                claimed_digest = fiscal_proof_digest(claimed_proof)
            except Exception:  # noqa: BLE001 - malformed proof is a refusal
                return False, "TTM_FISCAL_PROOF_MISMATCH", "fiscal progression proof is malformed"
            # The capability digest must equal the digest of the proof re-derived
            # from source; a caller-supplied digest or proof cannot substitute.
            if str(capability.fiscal_proof_digest) != source_proof_digest:
                return False, "TTM_FISCAL_PROOF_MISMATCH", "capability proof digest differs from source re-derivation"
            if claimed_digest != source_proof_digest:
                return False, "TTM_FISCAL_PROOF_MISMATCH", "claimed proof differs from source re-derivation"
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
    try:
        payload = _payload(
            composition_with_selection, request_identity, source_bytes, source_sha256,
            capability.acquirer_state,
            "" if capability.test_only else (expected_context_nonce or ""),
            capability.acquirer_token_hash,
            None if capability.test_only else expected_acquirer_id,
            capability.test_only,
            capability.fiscal_proof_digest,
            bundle_digest,
        )
    except Exception as exc:  # noqa: BLE001 - uncanonicalizable capability is a refusal
        return False, "TTM_CAPABILITY_INVALID", (
            f"capability payload cannot be canonicalized ({type(exc).__name__})"
        )
    if not verify_payload(payload, str(getattr(capability, "mac", "")), str(getattr(capability, "epoch", ""))):
        return False, "TTM_CAPABILITY_INVALID", "capability MAC/epoch does not verify"
    return True, "", ""


__all__ = [
    "CAPABILITY_SCHEMA_V3",
    "CAPABILITY_SCHEMA_V4",
    "PRODUCTION_TRUST_ARTIFACT_KINDS",
    "TRUST_ARTIFACT_AGGREGATE_SCHEMA",
    "TRUST_ARTIFACT_KINDS",
    "TRUST_BUNDLE_SCHEMA",
    "aggregate_artifact_digest",
    "build_production_trust_bundle",
    "canonical_trust_bundle_sha256",
    "trust_bundle_from_evidence",
    "trust_bundle_required",
    "ProductionRequestIdentity",
    "ProductionTtmCapability",
    "_trusted_acquirer_base",
    "new_production_request_identity",
    "verify_capability",
]
