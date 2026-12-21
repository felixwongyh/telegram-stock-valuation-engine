"""T18-A03-M5 Phase 1A — QualifiedSnapshot capability + snapshot composer.

Implements the accepted Revision 4 contract:

* §17.1   closed authenticated payload schema
* §17.1.1 deterministic canonicalization (``m5-canon-v1``)
* §17.2   normative reason-code -> status mapping
* §16.3   missing / failed / optional_missing / optional_failed semantics
* §16.4   entity identity (10-digit CIK + accession prefix)
* §16.5   period type sourced from the M3 mapping only
* §16.6   period policy (annual-only, exact shares alignment, restatement refusal)

The module is read-only with respect to M2/M3/M4: the composer delegates to the
real layers and never mutates their inputs.

Security model (explicit): the capability protects ordinary API misuse — public
construction, ``dataclasses.replace``, copy/deepcopy, pickle, subclassing,
``__new__``/``__setattr__``, nested mutation, stale/substituted payloads. It does
**not** defend against arbitrary malicious Python code executing in the same
process (such code can import the module-private key or monkeypatch); that is out
of scope.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import math
import secrets
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime, timezone
from enum import Enum
from types import MappingProxyType
from collections.abc import Mapping as _MappingABC
from typing import Any, Dict, Iterable, Mapping, Optional, Sequence, Tuple

from analysis.valuation_qualification import QualificationStatus
from data.filing_facts import (
    FilingAvailabilityPolicy,
    FilingFactObservation,
    check_eligibility,
)
from data.pit_cutoff_resolver import (
    CutoffStatus,
    resolve_cutoff_eligibility,
    resolve_cutoff_snapshot,
)

# ---------------------------------------------------------------------------
# Versions and process-local capability key
# ---------------------------------------------------------------------------

PAYLOAD_SCHEMA_VERSION = "m5-snapshot-v1"
CANONICALIZATION_VERSION = "m5-canon-v1"

#: Per-process, module-private. A module reload regenerates it, invalidating
#: previously issued capabilities (fail-closed). Never exported.
_CAPABILITY_KEY: bytes = secrets.token_bytes(32)
_ISSUANCE_TOKEN = object()

DEFAULT_REQUIRED: Tuple[str, ...] = (
    "revenue",
    "ebit",
    "free_cash_flow",
    "shares_outstanding",
)


class CanonicalizationError(ValueError):
    """A value could not be canonicalised deterministically."""


class QualificationError(RuntimeError):
    """The gate refused a capability that is not authoritatively qualified."""


class CompositionInputError(ValueError):
    """A public composer input is malformed (documented fail-closed exception).

    Raised before composition for invalid collection types, invalid/duplicate/
    overlapping names, undeclared observations/mappings, and unknown policy
    values. No snapshot is produced.
    """


# ---------------------------------------------------------------------------
# Enums (closed sets)
# ---------------------------------------------------------------------------


class SnapshotStatus(str, Enum):
    QUALIFIED = "qualified"
    PARTIAL = "partial"
    INCOHERENT = "incoherent"
    REFUSED = "refused"


class CoherenceKind(str, Enum):
    ALIGNED = "aligned"
    NOT_ASSESSED = "not_assessed"
    ENTITY_MISMATCH = "entity_mismatch"
    PERIOD_MISMATCH = "period_mismatch"
    MIXED_ANNUAL_QUARTERLY = "mixed_annual_quarterly"
    INSTANT_MISALIGNED = "instant_misaligned"


class CompositionPolicy(str, Enum):
    REQUIRED_AND_OPTIONAL = "required_and_optional"


class PeriodPolicy(str, Enum):
    ANNUAL_ONLY = "annual_only"
    #: Declared so the composer can refuse it explicitly (Phase 1 does not
    #: support TTM; there is no heuristic).
    TTM = "ttm"


class CrossAccessionPolicy(str, Enum):
    ALLOW = "allow"
    SINGLE_ACCESSION = "single_accession"


class SnapshotReasonCode(str, Enum):
    NO_OBSERVATIONS = "NO_OBSERVATIONS"
    INVALID_CUTOFF = "INVALID_CUTOFF"
    SNAPSHOT_ERROR = "SNAPSHOT_ERROR"
    MISSING_REQUIRED = "MISSING_REQUIRED"
    INELIGIBLE_REQUIRED = "INELIGIBLE_REQUIRED"
    ENTITY_MISMATCH = "ENTITY_MISMATCH"
    ACCESSION_CIK_MISMATCH = "ACCESSION_CIK_MISMATCH"
    CIK_INVALID = "CIK_INVALID"
    PERIOD_TYPE_UNPROVEN = "PERIOD_TYPE_UNPROVEN"
    PERIOD_MISMATCH = "PERIOD_MISMATCH"
    MIXED_ANNUAL_QUARTERLY = "MIXED_ANNUAL_QUARTERLY"
    INSTANT_MISALIGNED = "INSTANT_MISALIGNED"
    TTM_UNSUPPORTED = "TTM_UNSUPPORTED"
    RESTATEMENT_CONFLICT = "RESTATEMENT_CONFLICT"
    UNIT_MISMATCH = "UNIT_MISMATCH"
    CROSS_ACCESSION = "CROSS_ACCESSION"
    MAPPING_NOT_AUTHORIZED = "MAPPING_NOT_AUTHORIZED"


# ---------------------------------------------------------------------------
# Deterministic canonicalization (m5-canon-v1)
# ---------------------------------------------------------------------------


def _dumps(tagged: Any) -> bytes:
    return json.dumps(
        tagged,
        sort_keys=False,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")


def _iso_utc(value: datetime) -> str:
    if not isinstance(value, datetime):
        raise CanonicalizationError(f"expected datetime, got {type(value).__name__}")
    try:
        if value.tzinfo is None or value.utcoffset() is None:
            raise CanonicalizationError("naive datetime is not canonicalisable")
        return value.astimezone(timezone.utc).isoformat(timespec="microseconds")
    except CanonicalizationError:
        raise
    except Exception as exc:  # hostile tzinfo
        raise CanonicalizationError(f"unusable datetime: {exc}") from exc


def _tag(obj: Any) -> Any:
    """Return a fully typed, JSON-safe representation (injective by type tag)."""
    if obj is None:
        return None
    if isinstance(obj, bool):
        return obj
    if isinstance(obj, Enum):
        if not isinstance(obj, str):
            raise CanonicalizationError(
                f"enum {type(obj).__name__} must be a str Enum"
            )
        return {
            "__enum__": obj.value,
            "__enum_class__": type(obj).__qualname__,
        }
    if isinstance(obj, int):
        return obj
    if isinstance(obj, float):
        if not math.isfinite(obj):
            raise CanonicalizationError("non-finite float is not canonicalisable")
        return {"__float__": obj.hex()}
    if isinstance(obj, str):
        return unicodedata.normalize("NFC", obj)
    if isinstance(obj, datetime):
        return {"__datetime__": _iso_utc(obj)}
    if isinstance(obj, date):
        return {"__date__": obj.isoformat()}
    if isinstance(obj, Mapping):
        items = []
        seen = set()
        for key, value in obj.items():
            if not isinstance(key, str):
                raise CanonicalizationError(
                    f"mapping key {key!r} is not a string"
                )
            if key in seen:
                raise CanonicalizationError(f"duplicate mapping key {key!r}")
            seen.add(key)
            items.append([key, _tag(value)])
        items.sort(key=lambda kv: kv[0].encode("utf-8"))
        return {"__map__": items}
    if isinstance(obj, (set, frozenset)):
        tag = "__set__" if isinstance(obj, set) else "__frozenset__"
        tagged = [_tag(value) for value in obj]
        tagged.sort(key=_dumps)
        return {tag: tagged}
    if isinstance(obj, tuple):
        return {"__tuple__": [_tag(value) for value in obj]}
    if isinstance(obj, list):
        return {"__list__": [_tag(value) for value in obj]}
    raise CanonicalizationError(
        f"unsupported canonical payload type: {type(obj).__name__}"
    )


def canonicalize(obj: Any, *, version: Optional[str] = None) -> bytes:
    """Deterministic, versioned canonical bytes (independent of repr/id/hash seed)."""
    resolved = CANONICALIZATION_VERSION if version is None else version
    if resolved != CANONICALIZATION_VERSION:
        raise CanonicalizationError(
            f"unsupported canonicalization version {resolved!r}"
        )
    return _dumps(_tag(obj))


# ---------------------------------------------------------------------------
# Evidence value objects
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Diagnostic:
    code: str
    fact: Optional[str] = None
    detail: str = ""

    def as_payload(self) -> Dict[str, Any]:
        return {"code": self.code, "fact": self.fact, "detail": self.detail}


@dataclass(frozen=True, slots=True)
class FactRecord:
    """One fact's authenticated evidence (closed schema, §17.1)."""

    name: str
    concept: Optional[str] = None
    taxonomy: Optional[str] = None
    taxonomy_version: Optional[str] = None
    namespace: Optional[str] = None
    unit: Optional[str] = None
    value: Optional[float] = None
    period_start: Optional[date] = None
    period_end: Optional[date] = None
    period_type: Optional[str] = None
    fiscal_year: Optional[int] = None
    fiscal_period: Optional[str] = None
    frame: Optional[str] = None
    cik: Optional[str] = None
    accession_number: Optional[str] = None
    filed: Optional[date] = None
    availability_utc: Optional[datetime] = None
    form: Optional[str] = None
    amendment_role: Optional[str] = None
    source_evidence_id: Optional[str] = None
    source_sha256: Optional[str] = None
    mapping_source_qname: Optional[str] = None
    mapping_source_local_name: Optional[str] = None
    mapping_source_taxonomy: Optional[str] = None
    mapping_source_namespace: Optional[str] = None
    mapping_source_taxonomy_version: Optional[str] = None
    mapping_source_evidence_id: Optional[str] = None
    mapping_source_sha256: Optional[str] = None
    mapping_authorized: Optional[bool] = None
    mapping_identity_bound: Optional[bool] = None
    qualification_status: QualificationStatus = QualificationStatus.MISSING_EVIDENCE
    reason_codes: Tuple[str, ...] = ()
    detail: str = ""
    lineage: Tuple[str, ...] = ()
    components: Tuple["FactRecord", ...] = ()

    def as_payload(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "concept": self.concept,
            "taxonomy": self.taxonomy,
            "taxonomy_version": self.taxonomy_version,
            "namespace": self.namespace,
            "unit": self.unit,
            "value": self.value,
            "period_start": self.period_start,
            "period_end": self.period_end,
            "period_type": self.period_type,
            "fiscal_year": self.fiscal_year,
            "fiscal_period": self.fiscal_period,
            "frame": self.frame,
            "cik": self.cik,
            "accession_number": self.accession_number,
            "filed": self.filed,
            "availability_utc": self.availability_utc,
            "form": self.form,
            "amendment_role": self.amendment_role,
            "source_evidence_id": self.source_evidence_id,
            "source_sha256": self.source_sha256,
            "mapping_source_qname": self.mapping_source_qname,
            "mapping_source_local_name": self.mapping_source_local_name,
            "mapping_source_taxonomy": self.mapping_source_taxonomy,
            "mapping_source_namespace": self.mapping_source_namespace,
            "mapping_source_taxonomy_version": self.mapping_source_taxonomy_version,
            "mapping_source_evidence_id": self.mapping_source_evidence_id,
            "mapping_source_sha256": self.mapping_source_sha256,
            "mapping_authorized": self.mapping_authorized,
            "mapping_identity_bound": self.mapping_identity_bound,
            "qualification_status": self.qualification_status,
            "reason_codes": self.reason_codes,
            "detail": self.detail,
            "lineage": self.lineage,
            "components": tuple(c.as_payload() for c in self.components),
        }

    def as_dict(self) -> Dict[str, Any]:
        return _jsonable(self.as_payload())


def _jsonable(value: Any) -> Any:
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, datetime):
        return _iso_utc(value)
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Mapping):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (tuple, list, set, frozenset)):
        return [_jsonable(v) for v in value]
    return value


# ---------------------------------------------------------------------------
# HistoricalEvidenceSnapshot — closed schema, only the composer sets QUALIFIED
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True, init=False)
class HistoricalEvidenceSnapshot:
    schema_version: str
    canonicalization_version: str
    entity_cik: str
    ticker: str
    cutoff: datetime
    status: SnapshotStatus
    required: Tuple[str, ...]
    optional: Tuple[str, ...]
    facts: Mapping[str, FactRecord]
    missing: Tuple[str, ...]
    failed: Tuple[str, ...]
    optional_missing: Tuple[str, ...]
    optional_failed: Tuple[str, ...]
    diagnostics: Tuple[Diagnostic, ...]
    reason_codes: Tuple[SnapshotReasonCode, ...]
    composition_policy: str
    period_policy: str
    coherence: CoherenceKind
    coherence_detail: str

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        raise TypeError(
            "HistoricalEvidenceSnapshot is only constructible by compose_snapshot()"
        )

    # -- private constructor -------------------------------------------------
    @classmethod
    def _build(
        cls,
        *,
        entity_cik: str,
        ticker: str = "",
        cutoff: datetime,
        status: SnapshotStatus,
        required: Sequence[str],
        optional: Sequence[str],
        facts: Mapping[str, FactRecord],
        missing: Sequence[str],
        failed: Sequence[str],
        optional_missing: Sequence[str],
        optional_failed: Sequence[str],
        diagnostics: Sequence[Diagnostic],
        reason_codes: Sequence[SnapshotReasonCode],
        composition_policy: str,
        period_policy: str,
        coherence: CoherenceKind,
        coherence_detail: str,
        _token: object = None,
    ) -> "HistoricalEvidenceSnapshot":
        if _token is not _ISSUANCE_TOKEN:
            raise QualificationError("issuance token rejected")
        obj = object.__new__(cls)
        object.__setattr__(obj, "schema_version", PAYLOAD_SCHEMA_VERSION)
        object.__setattr__(obj, "canonicalization_version", CANONICALIZATION_VERSION)
        object.__setattr__(obj, "entity_cik", entity_cik)
        object.__setattr__(obj, "ticker", ticker)
        object.__setattr__(obj, "cutoff", cutoff)
        object.__setattr__(obj, "status", status)
        object.__setattr__(obj, "required", tuple(sorted(set(required))))
        object.__setattr__(obj, "optional", tuple(sorted(set(optional))))
        object.__setattr__(
            obj,
            "facts",
            MappingProxyType({name: rec for name, rec in facts.items()}),
        )
        object.__setattr__(obj, "missing", tuple(sorted(set(missing))))
        object.__setattr__(obj, "failed", tuple(sorted(set(failed))))
        object.__setattr__(
            obj, "optional_missing", tuple(sorted(set(optional_missing)))
        )
        object.__setattr__(
            obj, "optional_failed", tuple(sorted(set(optional_failed)))
        )
        object.__setattr__(obj, "diagnostics", tuple(diagnostics))
        object.__setattr__(
            obj, "reason_codes", tuple(sorted(set(reason_codes), key=lambda c: c.value))
        )
        object.__setattr__(obj, "composition_policy", composition_policy)
        object.__setattr__(obj, "period_policy", period_policy)
        object.__setattr__(obj, "coherence", coherence)
        object.__setattr__(obj, "coherence_detail", coherence_detail)
        return obj

    # -- payload / fingerprint ----------------------------------------------
    def _payload(self) -> Dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "canonicalization_version": self.canonicalization_version,
            "entity_cik": self.entity_cik,
            "ticker": self.ticker,
            "cutoff": self.cutoff,
            "status": self.status,
            "required": self.required,
            "optional": self.optional,
            "missing": self.missing,
            "failed": self.failed,
            "optional_missing": self.optional_missing,
            "optional_failed": self.optional_failed,
            "diagnostics": tuple(d.as_payload() for d in self.diagnostics),
            "reason_codes": self.reason_codes,
            "composition_policy": self.composition_policy,
            "period_policy": self.period_policy,
            "coherence": self.coherence,
            "coherence_detail": self.coherence_detail,
            "facts": {name: rec.as_payload() for name, rec in self.facts.items()},
        }

    def as_dict(self) -> Dict[str, Any]:
        return _jsonable(self._payload())

    def fingerprint(self) -> str:
        return hashlib.sha256(canonicalize(self._payload())).hexdigest()

    def qualified_facts(self) -> Tuple[FactRecord, ...]:
        """Only facts whose own qualification status is QUALIFIED.

        Optional-failed / optional-missing facts are never returned here; they
        remain visible via ``optional_failed`` / ``optional_missing`` and
        ``diagnostics``.
        """
        return tuple(
            rec
            for _, rec in sorted(self.facts.items())
            if rec.qualification_status is QualificationStatus.QUALIFIED
        )


# ---------------------------------------------------------------------------
# QualifiedSnapshot capability
# ---------------------------------------------------------------------------


class QualifiedSnapshot:
    """Opaque capability. Constructible only by ``compose_snapshot()``."""

    __slots__ = ("_payload", "_fingerprint", "_mac")

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        raise TypeError(
            "QualifiedSnapshot is only constructible by compose_snapshot()"
        )

    @classmethod
    def _issue(
        cls, payload: HistoricalEvidenceSnapshot, *, _token: object
    ) -> "QualifiedSnapshot":
        if _token is not _ISSUANCE_TOKEN:
            raise ValueError("issuance token rejected")
        if payload.status is not SnapshotStatus.QUALIFIED:
            raise ValueError("only a QUALIFIED snapshot may be sealed")
        obj = object.__new__(cls)
        object.__setattr__(obj, "_payload", payload)
        object.__setattr__(obj, "_fingerprint", payload.fingerprint())
        object.__setattr__(obj, "_mac", _compute_mac(payload))
        return obj

    @property
    def payload(self) -> HistoricalEvidenceSnapshot:
        return self._payload

    def __copy__(self) -> "QualifiedSnapshot":
        return self

    def __deepcopy__(self, memo: Any) -> "QualifiedSnapshot":
        return self

    def __reduce__(self) -> Any:
        raise TypeError("QualifiedSnapshot is not serializable")

    def __reduce_ex__(self, protocol: int) -> Any:
        raise TypeError("QualifiedSnapshot is not serializable")

    def __setattr__(self, name: str, value: Any) -> None:
        raise TypeError("QualifiedSnapshot is immutable")

    def __delattr__(self, name: str) -> None:
        raise TypeError("QualifiedSnapshot is immutable")

    def __init_subclass__(cls, **kwargs: Any) -> None:
        raise TypeError("QualifiedSnapshot cannot be subclassed")


def _normalize_security_identity(value: Any) -> str:
    """Exact normalized ticker identity (upper/strip; no equivalence mapping)."""
    return str(value or "").strip().upper()


def _compute_mac(payload: HistoricalEvidenceSnapshot) -> str:
    return hmac.new(
        _CAPABILITY_KEY,
        canonicalize(
            {
                "fingerprint": payload.fingerprint(),
                "cutoff": payload.cutoff,
                "entity_cik": payload.entity_cik,
                "ticker": payload.ticker,
                "schema_version": payload.schema_version,
                "canonicalization_version": payload.canonicalization_version,
            }
        ),
        hashlib.sha256,
    ).hexdigest()


def require_qualified(
    qs: Any, *, cutoff: datetime, entity_cik: str, ticker: Any = None
) -> Tuple[FactRecord, ...]:
    """Gate: validate the capability and return only QUALIFIED facts.

    Fails closed on any deviation. Uses exact-type validation (not ``isinstance``).
    When ``ticker`` (the independently supplied current target) is given, the
    capability must also bind that exact security identity; a CIK-only snapshot
    or a different ticker is rejected.
    """
    if type(qs) is not QualifiedSnapshot:
        raise QualificationError(
            f"not a QualifiedSnapshot: {type(qs).__name__}"
        )
    try:
        payload = qs.payload
        mac = qs._mac
        fingerprint = qs._fingerprint
    except AttributeError as exc:
        raise QualificationError("incomplete capability") from exc
    if payload.status is not SnapshotStatus.QUALIFIED:
        raise QualificationError(f"snapshot status is {payload.status.value}")
    try:
        expected_mac = _compute_mac(payload)
    except Exception as exc:
        raise QualificationError(f"capability payload is not canonicalisable: {exc}") from exc
    if not hmac.compare_digest(expected_mac, mac):
        raise QualificationError("capability MAC mismatch")
    if payload.fingerprint() != fingerprint:
        raise QualificationError("capability fingerprint mismatch")
    if payload.cutoff != cutoff or payload.entity_cik != entity_cik:
        raise QualificationError("capability cutoff/entity binding mismatch")
    if ticker is not None:
        expected_ticker = _normalize_security_identity(ticker)
        snapshot_ticker = _normalize_security_identity(payload.ticker)
        if not expected_ticker:
            raise QualificationError("no target security identity supplied")
        if not snapshot_ticker:
            raise QualificationError("snapshot has no bound security identity")
        if snapshot_ticker != expected_ticker:
            raise QualificationError("capability security identity mismatch")
    return payload.qualified_facts()


# ---------------------------------------------------------------------------
# Composition result
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class CompositionResult:
    snapshot: HistoricalEvidenceSnapshot
    qualified: Optional[QualifiedSnapshot] = None


# ---------------------------------------------------------------------------
# Composer helpers
# ---------------------------------------------------------------------------

_MISSING_CODES = frozenset(
    {
        "AVAILABILITY_MISSING",
        "UNKNOWN_PUBLICATION_TIME",
        "SOURCE_EVIDENCE_MISSING",
        "SOURCE_SHA256_MISSING",
        "VALUE_MISSING",
        "FILING_DATE_MISSING",
        "PERIOD_END_MISSING",
        "CONCEPT_MAPPING_MISSING",
    }
)

_UNRESOLVED_CODES = frozenset(
    {
        "CONCEPT_MAPPING_INVALID",
        "CONCEPT_MAPPING_IDENTITY_UNPROVABLE",
        "AMENDMENT_UNCERTAIN",
        "AMENDMENT_SCOPE_UNKNOWN",
        "CONCEPT_MAPPING_UNAUTHORIZED",
        "PERIOD_TYPE_UNPROVEN",
        "PERIOD_TYPE_MISSING",
    }
)

_CODE_TO_SNAPSHOT = {
    "CONCEPT_MAPPING_MISSING": SnapshotReasonCode.MAPPING_NOT_AUTHORIZED,
    "CONCEPT_MAPPING_INVALID": SnapshotReasonCode.MAPPING_NOT_AUTHORIZED,
    "CONCEPT_MAPPING_NOT_ACCEPTED": SnapshotReasonCode.MAPPING_NOT_AUTHORIZED,
    "CONCEPT_MAPPING_UNAUTHORIZED": SnapshotReasonCode.MAPPING_NOT_AUTHORIZED,
    "CONCEPT_MAPPING_IDENTITY_MISMATCH": SnapshotReasonCode.MAPPING_NOT_AUTHORIZED,
    "CONCEPT_MAPPING_IDENTITY_UNPROVABLE": SnapshotReasonCode.MAPPING_NOT_AUTHORIZED,
    "CONCEPT_MAPPING_PROVENANCE_MISMATCH": SnapshotReasonCode.MAPPING_NOT_AUTHORIZED,
    "UNIT_MISSING": SnapshotReasonCode.UNIT_MISMATCH,
    "UNIT_MISMATCH": SnapshotReasonCode.UNIT_MISMATCH,
    "UNIT_INCOMPATIBLE": SnapshotReasonCode.UNIT_MISMATCH,
    "PERIOD_TYPE_UNPROVEN": SnapshotReasonCode.PERIOD_TYPE_UNPROVEN,
    "PERIOD_TYPE_MISSING": SnapshotReasonCode.PERIOD_TYPE_UNPROVEN,
    "RESTATEMENT": SnapshotReasonCode.RESTATEMENT_CONFLICT,
    "RESTATEMENT_CONFLICT": SnapshotReasonCode.RESTATEMENT_CONFLICT,
    "DUPLICATE_ACCESSION_CONFLICT": SnapshotReasonCode.RESTATEMENT_CONFLICT,
    "CONFLICTING_FILINGS": SnapshotReasonCode.RESTATEMENT_CONFLICT,
    "MULTIPLE_OBSERVATIONS": SnapshotReasonCode.RESTATEMENT_CONFLICT,
    "AMENDMENT_SCOPE_UNKNOWN": SnapshotReasonCode.RESTATEMENT_CONFLICT,
    "AMENDMENT_UNCERTAIN": SnapshotReasonCode.RESTATEMENT_CONFLICT,
    "CIK_MISSING": SnapshotReasonCode.ACCESSION_CIK_MISMATCH,
    "CIK_INVALID": SnapshotReasonCode.ACCESSION_CIK_MISMATCH,
    "ACCESSION_MISSING": SnapshotReasonCode.ACCESSION_CIK_MISMATCH,
    "ACCESSION_MALFORMED": SnapshotReasonCode.ACCESSION_CIK_MISMATCH,
    "ACCESSION_CIK_MISMATCH": SnapshotReasonCode.ACCESSION_CIK_MISMATCH,
}


def _classify_failure(codes: Sequence[str]) -> QualificationStatus:
    if any(c in _MISSING_CODES for c in codes):
        return QualificationStatus.MISSING_EVIDENCE
    if any(c in _UNRESOLVED_CODES for c in codes):
        return QualificationStatus.UNRESOLVED
    return QualificationStatus.REJECTED


def _normalize_cik(value: Any) -> Optional[str]:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        text = str(value)
    elif isinstance(value, str):
        text = value.strip()
    else:
        return None
    if not text or not text.isdigit() or len(text) > 10:
        return None
    return text.zfill(10)


def _canonical_cutoff(value: Any) -> Optional[datetime]:
    if type(value) is not datetime:
        return None
    if value.tzinfo is not timezone.utc:
        return None
    return value


def _period_type_from_mapping(mapping: Any) -> Optional[str]:
    definition = getattr(mapping, "source_definition", None)
    if not isinstance(definition, Mapping):
        return None
    period_type = definition.get("period_type")
    if isinstance(period_type, Enum):
        period_type = period_type.value
    if isinstance(period_type, str):
        normalized = period_type.strip().lower()
        if normalized in ("duration", "instant"):
            return normalized
    return None


def _target_unit(mapping: Any) -> Optional[str]:
    definition = getattr(mapping, "target_definition", None)
    if isinstance(definition, Mapping):
        unit = definition.get("unit")
        if isinstance(unit, str) and unit.strip():
            return unit.strip()
    return None


def _fiscal_class(fiscal_period: Any, form: Any) -> Optional[str]:
    if isinstance(fiscal_period, str) and fiscal_period.strip():
        text = fiscal_period.strip().upper()
        if text.startswith("Q"):
            return "quarterly"
        if text.startswith("FY") or text in ("Y", "ANNUAL", "12M"):
            return "annual"
    if isinstance(form, str):
        if form.upper().startswith("10-Q"):
            return "quarterly"
        if form.upper().startswith("10-K"):
            return "annual"
    return None


def _mapping_identity_fields(mapping: Any) -> Dict[str, Any]:
    source = getattr(mapping, "source", None)
    definition = getattr(mapping, "source_definition", None)
    out = {
        "mapping_source_qname": getattr(source, "qname", None),
        "mapping_source_local_name": getattr(source, "local_name", None),
        "mapping_source_taxonomy": getattr(source, "taxonomy", None),
        "mapping_source_namespace": getattr(source, "namespace", None),
        "mapping_source_taxonomy_version": getattr(source, "taxonomy_version", None),
        "mapping_source_evidence_id": getattr(source, "source_evidence_id", None),
        "mapping_source_sha256": getattr(source, "source_sha256", None),
    }
    if isinstance(definition, Mapping):
        if out["mapping_source_taxonomy_version"] is None:
            out["mapping_source_taxonomy_version"] = definition.get("taxonomy_version")
        if out["mapping_source_namespace"] is None:
            out["mapping_source_namespace"] = definition.get("namespace")
    out["mapping_authorized"] = bool(getattr(mapping, "accepted", False))
    return out


def _record_from_verdict(
    *,
    name: str,
    observation: Any,
    mapping: Any,
    verdict: Any,
    status: QualificationStatus,
    codes: Sequence[str],
    detail: str,
) -> FactRecord:
    provenance = getattr(observation, "provenance", None)
    identity = _mapping_identity_fields(mapping)
    period_type = _period_type_from_mapping(mapping)
    taxonomy = getattr(provenance, "taxonomy", None)
    namespace = None
    taxonomy_version = None
    if isinstance(getattr(mapping, "source_definition", None), Mapping):
        namespace = mapping.source_definition.get("namespace")
        taxonomy_version = mapping.source_definition.get("taxonomy_version")
    if namespace is None:
        namespace = identity.get("mapping_source_namespace")
    if taxonomy_version is None:
        taxonomy_version = identity.get("mapping_source_taxonomy_version")
    lineage_parts = []
    for label, value in (
        ("cik", getattr(verdict, "cik", None) or getattr(provenance, "cik", None)),
        ("accession", getattr(verdict, "accession_number", None) or getattr(provenance, "accession_number", None)),
        ("concept", getattr(verdict, "concept", None) or getattr(provenance, "concept", None)),
        ("period_end", getattr(verdict, "period_end", None) or getattr(provenance, "period_end", None)),
        ("filed", getattr(verdict, "filed", None) or getattr(provenance, "filed", None)),
        ("availability", getattr(verdict, "availability_utc", None)),
    ):
        if value is not None:
            lineage_parts.append(f"{label}={value.isoformat() if isinstance(value, date) else value}")
    return FactRecord(
        name=name,
        concept=getattr(verdict, "concept", None) or getattr(provenance, "concept", None),
        taxonomy=taxonomy,
        taxonomy_version=taxonomy_version,
        namespace=namespace,
        unit=getattr(verdict, "unit", None) or getattr(provenance, "unit", None),
        value=getattr(verdict, "value", None),
        period_start=getattr(verdict, "period_start", None),
        period_end=getattr(verdict, "period_end", None),
        period_type=period_type,
        fiscal_year=getattr(verdict, "fiscal_year", None),
        fiscal_period=getattr(verdict, "fiscal_period", None),
        frame=getattr(verdict, "frame", None),
        cik=getattr(verdict, "cik", None) or getattr(provenance, "cik", None),
        accession_number=getattr(verdict, "accession_number", None)
        or getattr(provenance, "accession_number", None),
        filed=getattr(verdict, "filed", None) or getattr(provenance, "filed", None),
        availability_utc=getattr(verdict, "availability_utc", None),
        form=getattr(verdict, "form", None) or getattr(provenance, "form", None),
        amendment_role=getattr(verdict, "amendment_role", None),
        source_evidence_id=getattr(verdict, "source_evidence_id", None)
        or getattr(provenance, "source_evidence_id", None),
        source_sha256=getattr(verdict, "source_sha256", None)
        or getattr(provenance, "source_sha256", None),
        mapping_source_qname=identity["mapping_source_qname"],
        mapping_source_local_name=identity["mapping_source_local_name"],
        mapping_source_taxonomy=identity["mapping_source_taxonomy"],
        mapping_source_namespace=identity["mapping_source_namespace"],
        mapping_source_taxonomy_version=identity["mapping_source_taxonomy_version"],
        mapping_source_evidence_id=identity["mapping_source_evidence_id"],
        mapping_source_sha256=identity["mapping_source_sha256"],
        mapping_authorized=getattr(verdict, "mapping_authorized", None)
        if getattr(verdict, "mapping_authorized", None) is not None
        else identity["mapping_authorized"],
        mapping_identity_bound=getattr(verdict, "mapping_identity_bound", None),
        qualification_status=status,
        reason_codes=tuple(dict.fromkeys(codes)),
        detail=detail,
        lineage=tuple(lineage_parts),
    )


def _missing_record(name: str, *, optional: bool) -> FactRecord:
    return FactRecord(
        name=name,
        qualification_status=QualificationStatus.MISSING_EVIDENCE,
        reason_codes=("MISSING_EVIDENCE",),
        detail="optional fact not supplied" if optional else "required fact not supplied",
    )


def _result(
    *,
    status: SnapshotStatus,
    entity_cik: str,
    ticker: str = "",
    cutoff: datetime,
    required: Sequence[str],
    optional: Sequence[str],
    facts: Mapping[str, FactRecord],
    missing: Sequence[str],
    failed: Sequence[str],
    optional_missing: Sequence[str],
    optional_failed: Sequence[str],
    diagnostics: Sequence[Diagnostic],
    reason_codes: Sequence[SnapshotReasonCode],
    coherence: CoherenceKind,
    coherence_detail: str,
    composition_policy: str,
    period_policy: str,
) -> CompositionResult:
    snapshot = HistoricalEvidenceSnapshot._build(
        entity_cik=entity_cik,
        ticker=_normalize_security_identity(ticker),
        cutoff=cutoff,
        status=status,
        required=required,
        optional=optional,
        facts=facts,
        missing=missing,
        failed=failed,
        optional_missing=optional_missing,
        optional_failed=optional_failed,
        diagnostics=diagnostics,
        reason_codes=reason_codes,
        composition_policy=composition_policy,
        period_policy=period_policy,
        coherence=coherence,
        coherence_detail=coherence_detail,
        _token=_ISSUANCE_TOKEN,
    )
    qualified = None
    if status is SnapshotStatus.QUALIFIED:
        qualified = QualifiedSnapshot._issue(snapshot, _token=_ISSUANCE_TOKEN)
    return CompositionResult(snapshot=snapshot, qualified=qualified)


def _validate_names(value: Any, label: str, *, allow_empty: bool) -> Tuple[str, ...]:
    if isinstance(value, (str, bytes)) or not isinstance(value, Iterable):
        raise CompositionInputError(f"{label} must be an iterable of names")
    names = tuple(value)
    if not names and not allow_empty:
        raise CompositionInputError(f"{label} must be non-empty")
    for name in names:
        if not isinstance(name, str) or not name.strip():
            raise CompositionInputError(f"{label} contains an invalid name: {name!r}")
    if len(set(names)) != len(names):
        raise CompositionInputError(f"{label} contains duplicate names")
    return tuple(sorted(set(names)))


def _provenance_matches(source: Any, provenance: Any) -> bool:
    """Prove the M3 source identity names the exact M2 source document.

    M4 binds local concept name + taxonomy; it does not compare the source
    document identity. This check completes the binding using the authoritative
    M3 ``ConceptIdentity`` and M2 ``SecProvenance`` fields.
    """
    if source is None or provenance is None:
        return False
    source_sha = getattr(source, "source_sha256", None)
    source_ev = getattr(source, "source_evidence_id", None)
    prov_sha = getattr(provenance, "source_sha256", None)
    prov_ev = getattr(provenance, "source_evidence_id", None)
    if not (isinstance(source_sha, str) and source_sha.strip()):
        return False
    if not (isinstance(prov_sha, str) and prov_sha.strip()):
        return False
    if source_sha != prov_sha:
        return False
    if not (isinstance(source_ev, str) and source_ev.strip()):
        return False
    if not (isinstance(prov_ev, str) and prov_ev.strip()):
        return False
    if source_ev != prov_ev:
        return False
    return True


# ---------------------------------------------------------------------------
# compose_snapshot — the only producer of QUALIFIED snapshots
# ---------------------------------------------------------------------------


def compose_snapshot(
    *,
    cutoff: Any,
    entity_cik: Any,
    ticker: Any = None,
    observations: Mapping[str, Any],
    mappings: Optional[Mapping[str, Any]] = None,
    required: Sequence[str] = DEFAULT_REQUIRED,
    optional: Sequence[str] = (),
    policy: Any = FilingAvailabilityPolicy.CONSERVATIVE_NEXT_UTC_DAY,
    period_policy: PeriodPolicy = PeriodPolicy.ANNUAL_ONLY,
    composition_policy: CompositionPolicy = CompositionPolicy.REQUIRED_AND_OPTIONAL,
    cross_accession_policy: CrossAccessionPolicy = CrossAccessionPolicy.ALLOW,
) -> CompositionResult:
    """Compose one point-in-time snapshot and (iff QUALIFIED) issue a capability.

    Entity/period coherence is assessed over **eligible required facts**; if any
    required fact is missing/failed, PARTIAL takes precedence (ENTITY_MISMATCH is
    then a diagnostic, not the terminal status).

    Public inputs are validated before use. Malformed collection types, invalid/
    duplicate/overlapping names, undeclared observations/mappings, and unknown
    policy values raise :class:`CompositionInputError`; no snapshot is produced.
    """
    if not isinstance(observations, _MappingABC):
        raise CompositionInputError(
            "observations must be a Mapping[str, FilingFactObservation]"
        )
    if mappings is not None and not isinstance(mappings, _MappingABC):
        raise CompositionInputError(
            "mappings must be a Mapping[str, MappingDecision]"
        )
    if not isinstance(period_policy, PeriodPolicy):
        raise CompositionInputError(
            f"period_policy must be a PeriodPolicy, got {type(period_policy).__name__}"
        )
    if not isinstance(composition_policy, CompositionPolicy):
        raise CompositionInputError(
            "composition_policy must be a CompositionPolicy"
        )
    if not isinstance(cross_accession_policy, CrossAccessionPolicy):
        raise CompositionInputError(
            "cross_accession_policy must be a CrossAccessionPolicy"
        )

    mappings = mappings or {}
    required_tuple = _validate_names(required, "required", allow_empty=False)
    optional_tuple = _validate_names(optional, "optional", allow_empty=True)
    overlap = set(required_tuple) & set(optional_tuple)
    if overlap:
        raise CompositionInputError(
            f"required and optional names must be disjoint: {sorted(overlap)}"
        )
    required_set = set(required_tuple)
    all_names = tuple(sorted(set(required_tuple) | set(optional_tuple)))

    declared = set(all_names)
    undeclared_observations = set(observations) - declared
    if undeclared_observations:
        raise CompositionInputError(
            f"undeclared observations: {sorted(map(str, undeclared_observations))}"
        )
    undeclared_mappings = set(mappings) - declared
    if undeclared_mappings:
        raise CompositionInputError(
            f"undeclared mappings: {sorted(map(str, undeclared_mappings))}"
        )

    cutoff_utc = _canonical_cutoff(cutoff)
    if cutoff_utc is None:
        return _result(
            ticker=ticker,
            status=SnapshotStatus.REFUSED,
            entity_cik="",
            cutoff=datetime(1970, 1, 1, tzinfo=timezone.utc),
            required=required_tuple,
            optional=optional_tuple,
            facts={},
            missing=(),
            failed=(),
            optional_missing=(),
            optional_failed=(),
            diagnostics=(Diagnostic("INVALID_CUTOFF", None, "cutoff is not canonical UTC"),),
            reason_codes=(SnapshotReasonCode.INVALID_CUTOFF,),
            coherence=CoherenceKind.NOT_ASSESSED,
            coherence_detail="cutoff invalid",
            composition_policy=composition_policy.value,
            period_policy=period_policy.value,
        )

    entity = _normalize_cik(entity_cik)
    if entity is None:
        return _result(
            ticker=ticker,
            status=SnapshotStatus.REFUSED,
            entity_cik="",
            cutoff=cutoff_utc,
            required=required_tuple,
            optional=optional_tuple,
            facts={},
            missing=(),
            failed=(),
            optional_missing=(),
            optional_failed=(),
            diagnostics=(Diagnostic("CIK_INVALID", None, "entity CIK is not 1..10 digits"),),
            reason_codes=(SnapshotReasonCode.CIK_INVALID,),
            coherence=CoherenceKind.NOT_ASSESSED,
            coherence_detail="entity invalid",
            composition_policy=composition_policy.value,
            period_policy=period_policy.value,
        )

    if period_policy is PeriodPolicy.TTM:
        return _result(
            ticker=ticker,
            status=SnapshotStatus.REFUSED,
            entity_cik=entity,
            cutoff=cutoff_utc,
            required=required_tuple,
            optional=optional_tuple,
            facts={},
            missing=(),
            failed=(),
            optional_missing=(),
            optional_failed=(),
            diagnostics=(Diagnostic("TTM_UNSUPPORTED", None, "TTM is not supported in Phase 1"),),
            reason_codes=(SnapshotReasonCode.TTM_UNSUPPORTED,),
            coherence=CoherenceKind.NOT_ASSESSED,
            coherence_detail="TTM unsupported",
            composition_policy=composition_policy.value,
            period_policy=period_policy.value,
        )

    if not observations or all(observations.get(n) is None for n in all_names):
        return _result(
            ticker=ticker,
            status=SnapshotStatus.REFUSED,
            entity_cik=entity,
            cutoff=cutoff_utc,
            required=required_tuple,
            optional=optional_tuple,
            facts={},
            missing=(),
            failed=(),
            optional_missing=(),
            optional_failed=(),
            diagnostics=(Diagnostic("NO_OBSERVATIONS", None, "no observations supplied"),),
            reason_codes=(SnapshotReasonCode.NO_OBSERVATIONS,),
            coherence=CoherenceKind.NOT_ASSESSED,
            coherence_detail="no observations",
            composition_policy=composition_policy.value,
            period_policy=period_policy.value,
        )

    conflict_names: set[str] = set()
    try:
        grouped: Dict[Tuple[Any, Any, Any], list[tuple[str, Any]]] = {}
        for name in all_names:
            observation = observations.get(name)
            if observation is None or type(observation) is not FilingFactObservation:
                continue
            provenance = observation.provenance
            key = (provenance.concept, provenance.unit, provenance.period_end)
            grouped.setdefault(key, []).append((name, observation))
        for group in grouped.values():
            if len(group) <= 1:
                continue
            group_observations = [observation for _, observation in group]
            m2_map = {
                observation.provenance.accession_number: check_eligibility(
                    observation, cutoff_utc
                )
                for observation in group_observations
            }
            mapping_map = {
                observation.provenance.accession_number: mappings.get(name)
                for name, observation in group
            }
            m4_snapshot = resolve_cutoff_snapshot(
                group_observations,
                cutoff_utc,
                m2_eligibility=m2_map,
                mapping_decisions=mapping_map,
                policy=policy,
                require_concept_mapping=True,
            )
            # Group-level conflict/ambiguity refusals from M4. MULTIPLE_OBSERVATIONS
            # is a refusal too: equal values across distinct filings are not
            # equivalence (which filing owns the number is ambiguous).
            conflict_codes = {
                code.value for code in m4_snapshot.reason_codes
            } & {
                "CONFLICTING_FILINGS",
                "DUPLICATE_ACCESSION_CONFLICT",
                "MULTIPLE_OBSERVATIONS",
            }
            if conflict_codes:
                for name, _ in group:
                    conflict_names.add(name)
    except Exception as exc:  # fail closed
        return _result(
            ticker=ticker,
            status=SnapshotStatus.REFUSED,
            entity_cik=entity,
            cutoff=cutoff_utc,
            required=required_tuple,
            optional=optional_tuple,
            facts={},
            missing=(),
            failed=(),
            optional_missing=(),
            optional_failed=(),
            diagnostics=(Diagnostic("SNAPSHOT_ERROR", None, str(exc)),),
            reason_codes=(SnapshotReasonCode.SNAPSHOT_ERROR,),
            coherence=CoherenceKind.NOT_ASSESSED,
            coherence_detail="internal error",
            composition_policy=composition_policy.value,
            period_policy=period_policy.value,
        )

    facts: Dict[str, FactRecord] = {}
    missing: list[str] = []
    failed: list[str] = []
    optional_missing: list[str] = []
    optional_failed: list[str] = []
    diagnostics: list[Diagnostic] = []
    snapshot_codes: set[SnapshotReasonCode] = set()
    qualified_required: list[FactRecord] = []
    qualified_optional: list[FactRecord] = []

    try:
        for name in all_names:
            is_required = name in required_set
            observation = observations.get(name)
            if observation is None:
                facts[name] = _missing_record(name, optional=not is_required)
                if is_required:
                    missing.append(name)
                    snapshot_codes.add(SnapshotReasonCode.MISSING_REQUIRED)
                else:
                    optional_missing.append(name)
                diagnostics.append(
                    Diagnostic(
                        "MISSING_EVIDENCE",
                        name,
                        "required fact missing" if is_required else "optional fact missing",
                    )
                )
                continue

            mapping = mappings.get(name)
            eligibility = check_eligibility(observation, cutoff_utc)
            verdict = resolve_cutoff_eligibility(
                observation,
                cutoff_utc,
                m2_eligibility=eligibility,
                mapping_decision=mapping,
                policy=policy,
                require_concept_mapping=True,
            )

            codes = list(verdict.codes())
            if eligibility is not None:
                try:
                    eligibility_codes = eligibility.codes()
                except Exception:
                    eligibility_codes = ()
                for eligibility_code in eligibility_codes or ():
                    codes.append(
                        eligibility_code
                        if isinstance(eligibility_code, str)
                        else getattr(eligibility_code, "value", str(eligibility_code))
                    )
            if mapping is not None:
                for mapping_code in getattr(mapping, "reason_codes", ()) or ():
                    codes.append(
                        mapping_code.value
                        if hasattr(mapping_code, "value")
                        else str(mapping_code)
                    )
            try:
                observation_issues = observation.issues()
            except Exception:
                observation_issues = ()
            for issue in observation_issues or ():
                issue_code = getattr(issue, "code", None)
                if issue_code is not None:
                    codes.append(
                        issue_code.value
                        if hasattr(issue_code, "value")
                        else str(issue_code)
                    )
            codes = list(dict.fromkeys(codes))
            provenance = getattr(observation, "provenance", None)
            fact_cik = _normalize_cik(getattr(verdict, "cik", None))
            if fact_cik is None:
                fact_cik = _normalize_cik(getattr(provenance, "cik", None))
            accession = getattr(verdict, "accession_number", None) or getattr(
                provenance, "accession_number", None
            )
            if fact_cik is None or (
                isinstance(accession, str) and accession[:10] != fact_cik
            ):
                status = QualificationStatus.REJECTED
                codes.append("ACCESSION_CIK_MISMATCH")
            elif verdict.status is CutoffStatus.ELIGIBLE:
                status = QualificationStatus.QUALIFIED
            elif verdict.status is CutoffStatus.INELIGIBLE:
                status = QualificationStatus.REJECTED
            else:
                status = _classify_failure(codes)

            period_type = _period_type_from_mapping(mapping)
            if status is QualificationStatus.QUALIFIED and period_type is None:
                status = QualificationStatus.UNRESOLVED
                codes.append("PERIOD_TYPE_UNPROVEN")

            target_unit = _target_unit(mapping)
            unit = getattr(verdict, "unit", None) or getattr(provenance, "unit", None)
            if (
                status is QualificationStatus.QUALIFIED
                and target_unit is not None
                and isinstance(unit, str)
                and unit != target_unit
            ):
                status = QualificationStatus.REJECTED
                codes.append("UNIT_MISMATCH")

            provenance_detail = ""
            if status is QualificationStatus.QUALIFIED and not _provenance_matches(
                getattr(mapping, "source", None), provenance
            ):
                status = QualificationStatus.REJECTED
                codes.append("CONCEPT_MAPPING_PROVENANCE_MISMATCH")
                provenance_detail = (
                    "mapping source identity does not match the observation "
                    "provenance (source_sha256/source_evidence_id)"
                )

            conflict_detail = ""
            if name in conflict_names:
                status = QualificationStatus.REJECTED
                codes.append("RESTATEMENT_CONFLICT")
                conflict_detail = "M4 conflict resolution refused this fact group"

            detail = (
                conflict_detail
                or provenance_detail
                or getattr(verdict, "detail", "")
                or ""
            )
            record = _record_from_verdict(
                name=name,
                observation=observation,
                mapping=mapping,
                verdict=verdict,
                status=status,
                codes=codes,
                detail=detail,
            )
            facts[name] = record

            if status is QualificationStatus.QUALIFIED:
                if is_required:
                    qualified_required.append(record)
                else:
                    qualified_optional.append(record)
            else:
                if is_required:
                    failed.append(name)
                    snapshot_codes.add(SnapshotReasonCode.INELIGIBLE_REQUIRED)
                else:
                    optional_failed.append(name)
                diagnostics.append(
                    Diagnostic(
                        "FACT_NOT_QUALIFIED",
                        name,
                        f"{status.value}: {','.join(record.reason_codes) or '-'}",
                    )
                )
                for code in record.reason_codes:
                    mapped = _CODE_TO_SNAPSHOT.get(code)
                    if mapped is not None:
                        snapshot_codes.add(mapped)
    except Exception as exc:  # fail closed, never partially qualified
        return _result(
            ticker=ticker,
            status=SnapshotStatus.REFUSED,
            entity_cik=entity,
            cutoff=cutoff_utc,
            required=required_tuple,
            optional=optional_tuple,
            facts=facts,
            missing=missing,
            failed=failed,
            optional_missing=optional_missing,
            optional_failed=optional_failed,
            diagnostics=tuple(diagnostics)
            + (Diagnostic("SNAPSHOT_ERROR", None, str(exc)),),
            reason_codes=(SnapshotReasonCode.SNAPSHOT_ERROR,),
            coherence=CoherenceKind.NOT_ASSESSED,
            coherence_detail="internal error",
            composition_policy=composition_policy.value,
            period_policy=period_policy.value,
        )

    # -- cross-accession policy ---------------------------------------------
    accessions = {
        rec.accession_number
        for rec in qualified_required
        if isinstance(rec.accession_number, str)
    }
    if (
        cross_accession_policy is CrossAccessionPolicy.SINGLE_ACCESSION
        and len(accessions) > 1
    ):
        return _result(
            ticker=ticker,
            status=SnapshotStatus.REFUSED,
            entity_cik=entity,
            cutoff=cutoff_utc,
            required=required_tuple,
            optional=optional_tuple,
            facts=facts,
            missing=missing,
            failed=failed,
            optional_missing=optional_missing,
            optional_failed=optional_failed,
            diagnostics=tuple(diagnostics)
            + (Diagnostic("CROSS_ACCESSION", None, "required facts span accessions"),),
            reason_codes=(SnapshotReasonCode.CROSS_ACCESSION,),
            coherence=CoherenceKind.NOT_ASSESSED,
            coherence_detail="cross-accession refused",
            composition_policy=composition_policy.value,
            period_policy=period_policy.value,
        )

    # -- coherence over eligible required facts -----------------------------
    coherence = CoherenceKind.ALIGNED
    coherence_detail = ""
    coherence_codes: set[SnapshotReasonCode] = set()

    ciks = {
        rec.cik
        for rec in qualified_required
        if isinstance(rec.cik, str) and rec.cik
    }
    normalized_ciks = {_normalize_cik(c) for c in ciks}
    normalized_ciks.discard(None)
    if len(normalized_ciks) > 1 or (
        normalized_ciks and entity not in normalized_ciks
    ):
        coherence = CoherenceKind.ENTITY_MISMATCH
        coherence_detail = "required facts disagree on entity CIK"
        coherence_codes.add(SnapshotReasonCode.ENTITY_MISMATCH)
        diagnostics.append(Diagnostic("ENTITY_MISMATCH", None, coherence_detail))

    duration_facts = [
        rec for rec in qualified_required if rec.period_type == "duration"
    ]
    instant_facts = [
        rec for rec in qualified_required if rec.period_type == "instant"
    ]

    period_ends = {
        rec.period_end for rec in duration_facts if rec.period_end is not None
    }
    if len(period_ends) > 1:
        if coherence is CoherenceKind.ALIGNED:
            coherence = CoherenceKind.PERIOD_MISMATCH
        coherence_detail = "required duration facts disagree on period_end"
        coherence_codes.add(SnapshotReasonCode.PERIOD_MISMATCH)
        diagnostics.append(Diagnostic("PERIOD_MISMATCH", None, coherence_detail))

    if len(period_ends) == 1:
        aligned_end = next(iter(period_ends))
        for rec in instant_facts:
            if rec.period_end is not None and rec.period_end != aligned_end:
                if coherence is CoherenceKind.ALIGNED:
                    coherence = CoherenceKind.INSTANT_MISALIGNED
                coherence_detail = "instant fact is not aligned to the period end"
                coherence_codes.add(SnapshotReasonCode.INSTANT_MISALIGNED)
                diagnostics.append(
                    Diagnostic("INSTANT_MISALIGNED", rec.name, coherence_detail)
                )

    fiscal_classes = {
        _fiscal_class(rec.fiscal_period, rec.form) for rec in qualified_required
    }
    fiscal_classes.discard(None)
    if len(fiscal_classes) > 1:
        if coherence is CoherenceKind.ALIGNED:
            coherence = CoherenceKind.MIXED_ANNUAL_QUARTERLY
        coherence_detail = "required facts mix annual and quarterly periods"
        coherence_codes.add(SnapshotReasonCode.MIXED_ANNUAL_QUARTERLY)
        diagnostics.append(
            Diagnostic("MIXED_ANNUAL_QUARTERLY", None, coherence_detail)
        )
    elif (
        period_policy is PeriodPolicy.ANNUAL_ONLY
        and fiscal_classes == {"quarterly"}
    ):
        if coherence is CoherenceKind.ALIGNED:
            coherence = CoherenceKind.MIXED_ANNUAL_QUARTERLY
        coherence_detail = "quarterly periods are not supported under ANNUAL_ONLY"
        coherence_codes.add(SnapshotReasonCode.MIXED_ANNUAL_QUARTERLY)
        diagnostics.append(
            Diagnostic("MIXED_ANNUAL_QUARTERLY", None, coherence_detail)
        )

    # -- terminal status -----------------------------------------------------
    if conflict_names:
        status = SnapshotStatus.PARTIAL
        snapshot_codes.add(SnapshotReasonCode.RESTATEMENT_CONFLICT)
        snapshot_codes.update(coherence_codes)
    elif missing or failed:
        status = SnapshotStatus.PARTIAL
        if missing:
            snapshot_codes.add(SnapshotReasonCode.MISSING_REQUIRED)
        if failed:
            snapshot_codes.add(SnapshotReasonCode.INELIGIBLE_REQUIRED)
        # Coherence findings remain diagnostics under PARTIAL.
        snapshot_codes.update(coherence_codes)
    elif coherence_codes:
        status = SnapshotStatus.INCOHERENT
        snapshot_codes.update(coherence_codes)
    else:
        status = SnapshotStatus.QUALIFIED
        snapshot_codes.clear()

    try:
        return _result(
            ticker=ticker,
            status=status,
            entity_cik=entity,
            cutoff=cutoff_utc,
            required=required_tuple,
            optional=optional_tuple,
            facts=facts,
            missing=missing,
            failed=failed,
            optional_missing=optional_missing,
            optional_failed=optional_failed,
            diagnostics=tuple(diagnostics),
            reason_codes=tuple(snapshot_codes),
            coherence=coherence,
            coherence_detail=coherence_detail,
            composition_policy=composition_policy.value,
            period_policy=period_policy.value,
        )
    except Exception as exc:  # fail closed at the issuance boundary
        return _result(
            ticker=ticker,
            status=SnapshotStatus.REFUSED,
            entity_cik=entity,
            cutoff=cutoff_utc,
            required=required_tuple,
            optional=optional_tuple,
            facts=facts,
            missing=missing,
            failed=failed,
            optional_missing=optional_missing,
            optional_failed=optional_failed,
            diagnostics=tuple(diagnostics)
            + (Diagnostic("SNAPSHOT_ERROR", None, str(exc)),),
            reason_codes=(SnapshotReasonCode.SNAPSHOT_ERROR,),
            coherence=CoherenceKind.NOT_ASSESSED,
            coherence_detail="internal error",
            composition_policy=composition_policy.value,
            period_policy=period_policy.value,
        )


__all__ = [
    "PAYLOAD_SCHEMA_VERSION",
    "CANONICALIZATION_VERSION",
    "DEFAULT_REQUIRED",
    "CanonicalizationError",
    "QualificationError",
    "CompositionInputError",
    "SnapshotStatus",
    "CoherenceKind",
    "CompositionPolicy",
    "PeriodPolicy",
    "CrossAccessionPolicy",
    "SnapshotReasonCode",
    "Diagnostic",
    "FactRecord",
    "HistoricalEvidenceSnapshot",
    "QualifiedSnapshot",
    "CompositionResult",
    "canonicalize",
    "compose_snapshot",
    "require_qualified",
]
