"""Phase B (T106) — compose genuine filing-derived share facts into PIT share
observations.

This is **composition only**. It consumes :class:`data.filing_share_extractor.FilingShareFact`
instances (with their structurally attached ``FilingInstanceIdentity``) and emits
composed-but-**UNQUALIFIED** :class:`ComposedShareObservation` values.

It never mints ``ShareFactProvenance``, never sets a trusted marker, never calls
``_mint``/``_trusted_provenance``, and never feeds a qualification/SOLVED gate.
The governing rule is 宁可少一只 SOLVED，也不能多一只错误的 SOLVED.

Identity, period, units, caliber and dimensions are validated against the
existing contracts (``FilingInstanceIdentity``, ``ShareCaliber``, the T93/T95/T97
dimension trust gate, and the conservative ``availability_for`` PIT policy).
Anything missing, ambiguous or mismatched is refused with an explicit reason —
never guessed, never substituted, never relabelled.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, datetime, timezone
from enum import Enum
from typing import Any, Dict, Optional, Sequence, Tuple

from analysis.share_count_evidence import _RAW_SHARE_UNITS
from data.filing_facts import availability_for
from data.filing_share_extractor import FilingInstanceIdentity, _url_identifies
from data.share_count_engine import DimensionKind, canonical_dimensions, parse_dimensions

__all__ = [
    "ComposedShareObservation",
    "ShareCompositionRejection",
    "ShareCompositionResult",
    "ShareMetric",
    "ShareObservationScope",
    "compose_share_observations",
]


class ShareMetric(str, Enum):
    """A share metric, distinguished by caliber. Never a single generic 'shares'."""

    SHARES_OUTSTANDING_PERIOD_END = "shares_outstanding_period_end"
    WEIGHTED_AVG_SHARES_BASIC = "weighted_avg_shares_basic"
    WEIGHTED_AVG_SHARES_DILUTED = "weighted_avg_shares_diluted"


class ShareObservationScope(str, Enum):
    ISSUER_WIDE = "issuer_wide"
    CLASS_SPECIFIC = "class_specific"


#: local concept name -> (caliber, metric, expected period_type). Only the common
#: share-count concepts are supported; treasury / preferred / unknown are refused
#: rather than coerced into a common-share metric.
_CONCEPT_SHARE_METRIC: Dict[str, Tuple[str, ShareMetric, str]] = {
    "EntityCommonStockSharesOutstanding": ("period_end_dei", ShareMetric.SHARES_OUTSTANDING_PERIOD_END, "instant"),
    "CommonStockSharesOutstanding": ("period_end_common", ShareMetric.SHARES_OUTSTANDING_PERIOD_END, "instant"),
    "CommonStockSharesIssued": ("period_end_issued", ShareMetric.SHARES_OUTSTANDING_PERIOD_END, "instant"),
    "WeightedAverageNumberOfSharesOutstandingBasic": ("weighted_avg_basic", ShareMetric.WEIGHTED_AVG_SHARES_BASIC, "duration"),
    "WeightedAverageNumberOfDilutedSharesOutstanding": ("weighted_avg_diluted", ShareMetric.WEIGHTED_AVG_SHARES_DILUTED, "duration"),
}


@dataclass(frozen=True)
class ComposedShareObservation:
    """A composed-but-UNQUALIFIED point-in-time share observation (Phase B).

    ``qualified`` is always ``False``; no ShareFactProvenance is attached. This is
    not consumed by ``build_share_count_evidence`` or any SOLVED gate.
    """

    metric: ShareMetric
    value: float
    unit: str
    caliber: str
    scope: ShareObservationScope
    dimensions: Tuple[Tuple[str, str], ...]
    period_end: date
    period_start: Optional[date]
    period_type: str
    availability: datetime
    cik: str
    accession_number: str
    form: str
    instance_url: str
    payload_sha256: str
    concept: str
    target_share_class: Optional[str] = None
    filing_date: Optional[str] = None
    qualified: bool = False  # Phase B: composition only — never qualified

    def as_dict(self) -> Dict[str, Any]:
        return {
            "metric": self.metric.value,
            "value": self.value,
            "unit": self.unit,
            "caliber": self.caliber,
            "scope": self.scope.value,
            "dimensions": [list(p) for p in self.dimensions],
            "period_end": self.period_end.isoformat(),
            "period_start": self.period_start.isoformat() if self.period_start else None,
            "period_type": self.period_type,
            "availability": self.availability.isoformat(),
            "cik": self.cik,
            "accession_number": self.accession_number,
            "form": self.form,
            "instance_url": self.instance_url,
            "payload_sha256": self.payload_sha256,
            "concept": self.concept,
            "target_share_class": self.target_share_class,
            "filing_date": self.filing_date,
            "qualified": self.qualified,
        }


@dataclass(frozen=True)
class ShareCompositionRejection:
    concept: str
    reason: str
    detail: str = ""


@dataclass(frozen=True)
class ShareCompositionResult:
    observations: Tuple[ComposedShareObservation, ...] = ()
    rejections: Tuple[ShareCompositionRejection, ...] = ()
    qualified: bool = False  # Phase B: never True

    @property
    def ok(self) -> bool:
        return bool(self.observations)


def _norm_cik(cik: Any) -> Optional[str]:
    s = str(cik or "").strip()
    if not s.isdigit():
        return None
    return str(int(s))


def _parse_date(value: Any) -> Optional[date]:
    if value is None:
        return None
    s = str(value).strip()
    if not s:
        return None
    try:
        return date.fromisoformat(s)
    except ValueError:
        return None


def _norm_cutoff(cutoff: Any) -> Optional[datetime]:
    if not isinstance(cutoff, datetime) or cutoff.tzinfo is None:
        return None
    return cutoff.astimezone(timezone.utc)


def _local(concept: Any) -> str:
    s = str(concept or "").strip()
    return s.split(":", 1)[1] if ":" in s else s


def _strip_dashes(s: Any) -> str:
    return str(s or "").replace("-", "").strip()


def _compose_one(
    fact: Any, *, cutoff_utc: datetime, target_cik: Optional[str]
) -> Tuple[Optional[ComposedShareObservation], Optional[ShareCompositionRejection]]:
    concept = _local(getattr(fact, "concept", ""))

    def reject(reason: str, detail: str = ""):
        return None, ShareCompositionRejection(concept=concept, reason=reason, detail=detail)

    # --- identity (read ONLY from the structurally attached fact.identity) ---
    identity = getattr(fact, "identity", None)
    if identity is None:
        return reject("MISSING_IDENTITY")
    if not isinstance(identity, FilingInstanceIdentity):
        return reject("INVALID_IDENTITY")

    cik = _norm_cik(identity.cik)
    if cik is None:
        return reject("INVALID_CIK", repr(identity.cik))
    if target_cik is not None and _norm_cik(target_cik) != cik:
        return reject("CIK_MISMATCH", f"{identity.cik!r} != {target_cik!r}")

    accession = str(identity.accession or "").strip()
    if not accession:
        return reject("MISSING_ACCESSION")
    if _strip_dashes(accession) != _strip_dashes(getattr(fact, "accession_number", "")):
        return reject("ACCESSION_MISMATCH",
                      f"{accession!r} != {getattr(fact, 'accession_number', '')!r}")

    form = str(identity.form or "").strip()
    if not form:
        return reject("MISSING_FORM")
    if form != str(getattr(fact, "filing_form", "") or "").strip():
        return reject("FORM_MISMATCH", f"{form!r} != {getattr(fact, 'filing_form', '')!r}")

    period = str(identity.period or "").strip()
    if not period:
        return reject("MISSING_PERIOD")
    fact_period_end = _parse_date(getattr(fact, "period_end", None))
    if fact_period_end is None:
        return reject("MISSING_PERIOD")
    if period != fact_period_end.isoformat():
        return reject("PERIOD_MISMATCH", f"{period!r} != {fact_period_end.isoformat()!r}")

    sha = str(identity.payload_sha256 or "").strip().lower()
    if len(sha) != 64 or any(c not in "0123456789abcdef" for c in sha):
        return reject("INVALID_PAYLOAD_DIGEST")

    if not _url_identifies(identity.instance_url, cik, accession):
        return reject("INVALID_INSTANCE_URL", repr(identity.instance_url))

    # --- concept / caliber / period-type ---
    spec = _CONCEPT_SHARE_METRIC.get(concept)
    if spec is None:
        return reject("UNSUPPORTED_CONCEPT")
    caliber, metric, expected_period_type = spec

    period_type = str(getattr(fact, "period_type", "") or "").strip()
    if period_type != expected_period_type:
        return reject("CALIBER_PERIOD_MISMATCH",
                      f"{caliber} expects {expected_period_type}, got {period_type!r}")

    # --- units ---
    unit = str(getattr(fact, "unit_ref", "") or "").strip().lower()
    if not unit:
        return reject("MISSING_UNIT")
    if unit not in _RAW_SHARE_UNITS:
        return reject("UNIT_INCOMPATIBLE", repr(unit))

    # --- value ---
    value = getattr(fact, "value", None)
    if not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(value) or value <= 0:
        return reject("INVALID_VALUE", repr(value))

    # --- dimensions (reuse the T93/T95/T97 trust gate) ---
    info = parse_dimensions(canonical_dimensions(getattr(fact, "dimensions", None)))
    if info.kind == DimensionKind.MISSING:
        return reject("MISSING_DIMENSIONS")
    if info.kind in (DimensionKind.LEGACY_OPAQUE, DimensionKind.INVALID):
        return reject("UNTRUSTED_DIMENSIONS", info.kind.value)
    if info.kind == DimensionKind.EMPTY_STRUCTURED:
        scope = ShareObservationScope.ISSUER_WIDE
        target_share_class = None
        dims: Tuple[Tuple[str, str], ...] = ()
    else:  # STRUCTURED
        if not bool(getattr(fact, "has_class_dimension", False)):
            return reject("NON_CLASS_DIMENSION")
        scope = ShareObservationScope.CLASS_SPECIFIC
        target_share_class = getattr(fact, "share_class", None)
        dims = tuple(info.pairs)

    # --- PIT availability (conservative, never backdated) ---
    filed = _parse_date(getattr(fact, "filing_date", None))
    if filed is None:
        return reject("MISSING_AVAILABILITY")
    avail = availability_for(filed)
    if avail is None:
        return reject("INVALID_AVAILABILITY")
    if avail.astimezone(timezone.utc) > cutoff_utc:
        return reject("NOT_AVAILABLE_AT_CUTOFF", avail.isoformat())

    return ComposedShareObservation(
        metric=metric,
        value=float(value),
        unit=unit,
        caliber=caliber,
        scope=scope,
        dimensions=dims,
        period_end=fact_period_end,
        period_start=_parse_date(getattr(fact, "period_start", None)),
        period_type=period_type,
        availability=avail.astimezone(timezone.utc),
        cik=cik,
        accession_number=accession,
        form=form,
        instance_url=str(identity.instance_url),
        payload_sha256=sha,
        concept=concept,
        target_share_class=target_share_class,
        filing_date=filed.isoformat(),
        qualified=False,
    ), None


def _resolve_conflicts(
    observations: Sequence[ComposedShareObservation],
) -> Tuple[Tuple[ComposedShareObservation, ...], Tuple[ShareCompositionRejection, ...]]:
    """Dedupe identical facts; refuse any group with distinct values (fail closed).

    T107 N-1: within an equal-value group, distinct filing identities (accessions)
    are preserved as **separate** observations, each keeping its own identity;
    only duplicate facts from the *same* accession are collapsed. Output is sorted
    by accession so input order never changes the result.
    """
    groups: Dict[Any, list] = {}
    for obs in observations:
        key = (obs.metric, obs.scope, obs.target_share_class, obs.dimensions, obs.period_end)
        groups.setdefault(key, []).append(obs)
    kept: list = []
    rejections: list = []
    for key, same in groups.items():
        distinct = {round(o.value, 6) for o in same}
        if len(distinct) > 1:
            rejections.append(ShareCompositionRejection(
                concept=",".join(sorted({o.concept for o in same})),
                reason="CONFLICTING_VALUES",
                detail=f"{key[0].value} @ {key[4].isoformat()}: {len(distinct)} distinct values",
            ))
            continue
        by_accession: Dict[str, ComposedShareObservation] = {}
        for o in same:
            by_accession.setdefault(o.accession_number, o)
        for acc in sorted(by_accession):
            kept.append(by_accession[acc])
    return tuple(kept), tuple(rejections)


def compose_share_observations(
    facts: Sequence[Any],
    *,
    cutoff: Any,
    target_cik: Optional[str] = None,
) -> ShareCompositionResult:
    """Compose genuine filing-derived share facts into UNQUALIFIED PIT observations.

    A naive/missing ``cutoff`` refuses every fact (``CUTOFF_INVALID``); no fact is
    ever accepted without a tz-aware cutoff. Composition never qualifies.
    """
    facts = tuple(facts or ())
    cutoff_utc = _norm_cutoff(cutoff)
    if cutoff_utc is None:
        rejections = tuple(
            ShareCompositionRejection(concept=_local(getattr(f, "concept", "")),
                                      reason="CUTOFF_INVALID")
            for f in facts
        )
        return ShareCompositionResult((), rejections)

    observations: list = []
    rejections: list = []
    for fact in facts:
        obs, rej = _compose_one(fact, cutoff_utc=cutoff_utc, target_cik=target_cik)
        if obs is not None:
            observations.append(obs)
        elif rej is not None:
            rejections.append(rej)

    kept, conflicts = _resolve_conflicts(observations)
    rejections.extend(conflicts)
    return ShareCompositionResult(kept, tuple(rejections), qualified=False)
