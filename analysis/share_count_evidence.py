"""T82 — narrowly scoped SEC share-count evidence contract.

The share-count concepts are **not interchangeable**:

- point-in-time shares outstanding (e.g. ``dei:EntityCommonStockSharesOutstanding``,
  ``us-gaap:CommonStockSharesOutstanding``),
- weighted-average basic shares (``us-gaap:WeightedAverageNumberOfSharesOutstandingBasic``),
- weighted-average diluted shares (``...Diluted``),

and a class-specific count (dimensioned by a share-class member) is not an
issuer-wide total. This module validates a :class:`data.share_count_engine.ShareFact`
against an explicitly declared basis/scope and refuses (fails closed) on any
mismatch: wrong CIK, wrong/stale accession, availability after the cutoff, a unit
that is not a raw share count, a missing/mismatched basis, or a scope that would
silently allocate issuer-wide shares to a class.

It does not fetch anything and is **not** wired into a production route.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import math
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, Optional, Tuple

from data.share_count_engine import DimensionKind, parse_dimensions


class ShareBasis(str, Enum):
    POINT_IN_TIME_OUTSTANDING = "point_in_time_outstanding"
    WEIGHTED_AVG_BASIC = "weighted_avg_basic"
    WEIGHTED_AVG_DILUTED = "weighted_avg_diluted"


class ShareScope(str, Enum):
    ISSUER_WIDE = "issuer_wide"
    CLASS_SPECIFIC = "class_specific"


#: ShareFact ``caliber`` values that are consistent with each requested basis.
#: A fact classified as one caliber may never satisfy a different basis.
_BASIS_TO_CALIBER = {
    # T93 short calibers plus the Phase C composer/engine calibers (D1). Both sets
    # denote the same period-end / weighted-average semantics; the basis↔caliber
    # distinction is preserved (period-end never satisfies a weighted basis).
    ShareBasis.POINT_IN_TIME_OUTSTANDING: frozenset(
        {"period_end", "period_end_dei", "period_end_common", "period_end_issued"}
    ),
    ShareBasis.WEIGHTED_AVG_BASIC: frozenset({"weighted_basic", "weighted_avg_basic"}),
    ShareBasis.WEIGHTED_AVG_DILUTED: frozenset({"weighted_diluted", "weighted_avg_diluted"}),
}

#: Units that denote a raw share count. ``*_millions`` etc. are refused unless
#: the caller explicitly expects them, because silently mixing scales is a
#: 1e6-order error.
_RAW_SHARE_UNITS = frozenset({"share", "shares", "shares_unit"})


@dataclass(frozen=True)
class ShareCountEvidence:
    qualified: bool
    basis: Optional[str]
    scope: Optional[str]
    value: Optional[float]
    unit: Optional[str]
    concept: Optional[str]
    cik: Optional[str]
    accession: Optional[str]
    form: Optional[str]
    period_end: Optional[str]
    filing_date: Optional[str]
    availability: Optional[str]
    currency_applicable: bool
    mapping_decision: str
    reasons: Tuple[str, ...] = ()

    def as_dict(self) -> Dict[str, Any]:
        return {
            "qualified": self.qualified,
            "basis": self.basis,
            "scope": self.scope,
            "value": self.value,
            "unit": self.unit,
            "concept": self.concept,
            "cik": self.cik,
            "accession": self.accession,
            "form": self.form,
            "period_end": self.period_end,
            "filing_date": self.filing_date,
            "availability": self.availability,
            "currency_applicable": self.currency_applicable,
            "mapping_decision": self.mapping_decision,
            "reasons": list(self.reasons),
        }


def _get(fact: Any, name: str, default=None):
    if isinstance(fact, dict):
        return fact.get(name, default)
    return getattr(fact, name, default)


def _as_date(value: Any) -> Optional[datetime]:
    if value in (None, ""):
        return None
    text = str(value).strip()
    for fmt in ("%Y-%m-%d", "%Y-%m-%dT%H:%M:%S", "%Y%m%d"):
        try:
            return datetime.strptime(text[: len(fmt) + 2].rstrip("T"), fmt).replace(
                tzinfo=timezone.utc
            )
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(timezone.utc)
    except ValueError:
        return None


def _refuse(reasons, *, fact, basis, scope, cik, availability, mapping):
    return ShareCountEvidence(
        qualified=False,
        basis=basis.value if isinstance(basis, ShareBasis) else basis,
        scope=scope.value if isinstance(scope, ShareScope) else scope,
        value=_get(fact, "value"),
        unit=_get(fact, "unit"),
        concept=_get(fact, "concept"),
        cik=cik,
        accession=_get(fact, "accession_number"),
        form=_get(fact, "form_type"),
        period_end=_get(fact, "period_end"),
        filing_date=_get(fact, "filing_date"),
        availability=availability,
        currency_applicable=False,
        mapping_decision=mapping,
        reasons=tuple(reasons),
    )


# ---------------------------------------------------------------------------
# T86 — exact ShareFact content binding
# ---------------------------------------------------------------------------
# The T66 capability authenticates the *M3 composition*, not a ShareFact. T86 adds
# a fact-level binding verified **together with** T66, authenticating the exact
# ShareFact content (value/unit/basis/scope/CIK/accession/period/availability/
# target identity + the upstream composition digest). It reuses T66's trust anchor
# (the genuine ``_EvidenceProvenance`` on a real ``SecIngestionResult``); it does not
# invent a parallel trust architecture.
#
# No ingestion path currently produces a trusted ShareFact (the M3 composition has
# no share-count observation, and the share_count_engine is not wired to T66), so
# the creation boundary cannot mint a verifiable capability — fail closed.

_SHARE_FACT_PROVENANCE_MARKER = object()
_DIMENSIONS_INVALID = object()


def _canonical_number(value: Any) -> Optional[str]:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    f = float(value)
    if not math.isfinite(f):
        return None
    if f == 0.0:
        f = 0.0  # collapse -0.0
    return repr(f)


def _canonical_dimensions(value: Any) -> Any:
    """Exact, un-normalised dimensions for the fact binding.

    ``None`` (missing) stays distinct from ``""`` (explicitly empty) and from any
    non-empty dimension string; semantically different values are never collapsed.
    A non-string, non-None value is invalid → :data:`_DIMENSIONS_INVALID` (fail closed).
    """
    if value is None:
        return None
    if not isinstance(value, str):
        return _DIMENSIONS_INVALID
    return value


def _dimensions_trust_ok(fact: Any) -> bool:
    """Only explicitly trusted structured dimensions may carry provenance (T95/T97).

    Accepted: STRUCTURED (validated axis/member pairs) and EMPTY_STRUCTURED
    (explicit issuer-wide). Rejected: MISSING, LEGACY_OPAQUE, INVALID. The single
    authoritative rule is :attr:`DimensionInfo.is_trusted` — no duplicated logic.
    """
    return parse_dimensions(_get(fact, "dimensions")).is_trusted


def _fact_binding_payload(
    fact: Any,
    *,
    basis: Any,
    scope: Any,
    cik: Any,
    availability: Any,
    target_ticker: Any,
    target_share_class: Any,
    composition_digest: Any = None,
) -> Optional[Dict[str, Any]]:
    value = _canonical_number(_get(fact, "value"))
    if value is None:
        return None
    dimensions = _canonical_dimensions(_get(fact, "dimensions"))
    if dimensions is _DIMENSIONS_INVALID:
        return None
    return {
        "value": value,
        "dimensions": dimensions,
        "unit": str(_get(fact, "unit") or "").strip().lower(),
        "basis": getattr(basis, "value", str(basis)),
        "scope": getattr(scope, "value", str(scope)),
        "concept": str(_get(fact, "concept") or ""),
        "cik": str(cik or "").strip(),
        "accession": str(_get(fact, "accession_number") or "").strip(),
        "period_end": str(_get(fact, "period_end") or ""),
        "period_start": str(_get(fact, "period_start") or ""),
        "availability": str(availability or _get(fact, "filing_date") or ""),
        "target_ticker": str(target_ticker or "").strip().upper(),
        "target_share_class": str(target_share_class or "").strip(),
        "composition_digest": str(composition_digest or ""),
    }


def _fact_digest(fact: Any, **kw: Any) -> Optional[str]:
    payload = _fact_binding_payload(fact, **kw)
    if payload is None:
        return None
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


@dataclass(frozen=True)
class ShareFactProvenance:
    """Opaque capability binding trusted provenance to ONE exact ShareFact.

    Minted only from a genuine T66 upstream (``_mint_share_fact_provenance``).
    ``verify`` re-derives the fact digest from the *live* fact content and also
    requires the upstream T66 capability to verify and to contain a matching
    accepted share-count observation — so a capability cannot be transplanted to a
    different fact, target, accession, period, or composition.
    """

    fact_digest: Optional[str]
    composition_digest: Optional[str]
    upstream: Any
    marker: object = field(default_factory=lambda: _SHARE_FACT_PROVENANCE_MARKER)

    def __reduce__(self) -> Any:
        raise TypeError("ShareFactProvenance is not serialisable")

    def verify(
        self,
        fact: Any,
        *,
        basis: Any,
        scope: Any,
        cik: Any,
        availability: Any,
        target_ticker: Any,
        target_share_class: Any,
    ) -> bool:
        if self.marker is not _SHARE_FACT_PROVENANCE_MARKER:
            return False
        if not _dimensions_trust_ok(fact):
            return False
        from analysis.sec_evidence_ingestion import (
            _composition_digest,
            verify_production_provenance,
        )

        upstream = self.upstream
        if upstream is None or not verify_production_provenance(upstream):
            return False
        composition = getattr(upstream, "composition", None)
        comp_digest = _composition_digest(composition)
        if comp_digest is None or self.composition_digest != comp_digest:
            return False
        if not _composition_has_matching_share_obs(
            composition, fact, basis=basis, scope=scope, cik=cik,
            availability=availability, target_ticker=target_ticker,
            target_share_class=target_share_class,
        ):
            return False
        expected = _fact_digest(
            fact, basis=basis, scope=scope, cik=cik, availability=availability,
            target_ticker=target_ticker, target_share_class=target_share_class,
            composition_digest=comp_digest,
        )
        if expected is None or self.fact_digest is None:
            return False
        return hmac.compare_digest(str(self.fact_digest), str(expected))


_OBS_MISSING = object()

# Share-count observation fields that MUST be present on the observation itself for
# it to be matchable. The real ``ComposedObservation`` schema does not carry these,
# so real (non-share) observations never match — the fail-closed anchor.
_REQUIRED_OBS_SHARE_FIELDS = (
    "period_start", "dimensions", "caliber", "scope", "availability",
    "target_ticker", "target_share_class",
)


def _obs_value(obs: Any, name: str) -> Any:
    return getattr(obs, name, _OBS_MISSING)


def _norm_period(value: Any) -> str:
    return "" if value in (None, "") else str(value)


def _observation_matches_share_fact(
    obs: Any,
    fact: Any,
    *,
    basis: Any,
    scope: Any,
    cik: Any,
    availability: Any,
    target_ticker: Any,
    target_share_class: Any,
) -> bool:
    """Full-dimension match of ONE observation against the fact (no side effects).

    Every compared value is read from the OBSERVATION (never filled from the fact).
    A missing required share field, a rejected mapping decision, or any inconsistent
    dimension (concept/value/unit/period/dimensions/caliber/scope/availability/
    identity/accession/cik) → no match.
    """
    if getattr(obs, "metric", None) is None:
        return False
    for name in _REQUIRED_OBS_SHARE_FIELDS:
        if _obs_value(obs, name) is _OBS_MISSING:
            return False
    decision = getattr(obs, "decision", None)
    if decision is None or not getattr(decision, "accepted", False):
        return False
    if not callable(getattr(decision, "fingerprint", None)):
        return False
    if str(_obs_value(obs, "concept")) != str(_get(fact, "concept") or ""):
        return False
    if _canonical_number(getattr(getattr(obs, "fact", None), "value", None)) != \
            _canonical_number(_get(fact, "value")):
        return False
    if str(_obs_value(obs, "unit") or "").strip().lower() != \
            str(_get(fact, "unit") or "").strip().lower():
        return False
    if _norm_period(_obs_value(obs, "period_end")) != _norm_period(_get(fact, "period_end")):
        return False
    if _norm_period(_obs_value(obs, "period_start")) != _norm_period(_get(fact, "period_start")):
        return False
    if str(_obs_value(obs, "accession_number") or "").strip() != \
            str(_get(fact, "accession_number") or "").strip():
        return False
    if str(_obs_value(obs, "cik") or "").strip() != str(cik or "").strip():
        return False
    if _canonical_dimensions(_obs_value(obs, "dimensions")) != \
            _canonical_dimensions(_get(fact, "dimensions")):
        return False
    if str(_obs_value(obs, "caliber")) != str(_get(fact, "caliber") or ""):
        return False
    if str(_obs_value(obs, "scope")) != str(getattr(scope, "value", scope)):
        return False
    if str(_obs_value(obs, "availability") or "") != str(availability or ""):
        return False
    if str(_obs_value(obs, "target_ticker") or "").strip().upper() != \
            str(target_ticker or "").strip().upper():
        return False
    if str(_obs_value(obs, "target_share_class") or "").strip() != \
            str(target_share_class or "").strip():
        return False
    return True


def _composition_has_matching_share_obs(
    composition: Any,
    fact: Any,
    *,
    basis: Any = None,
    scope: Any = None,
    cik: Any = None,
    availability: Any = None,
    target_ticker: Any = None,
    target_share_class: Any = None,
) -> bool:
    """True only if EXACTLY ONE accepted observation matches every dimension.

    The M3 composition has no share-count observation (and ``ComposedObservation``
    cannot express dimensions/caliber/scope/period_start/availability/target), so
    this is always ``False`` for real compositions — the deliberate fail-closed
    anchor. A non-share observation never matches; duplicate/ambiguous candidates
    also yield no match.
    """
    accepted = getattr(composition, "accepted", None) if composition is not None else None
    if not accepted:
        return False
    count = 0
    for obs in accepted:
        if _observation_matches_share_fact(
            obs, fact, basis=basis, scope=scope, cik=cik, availability=availability,
            target_ticker=target_ticker, target_share_class=target_share_class,
        ):
            count += 1
    return count == 1


def _mint_share_fact_provenance(
    fact: Any,
    *,
    basis: Any,
    scope: Any,
    cik: Any,
    availability: Any,
    target_ticker: Any,
    target_share_class: Any,
    upstream: Any,
) -> ShareFactProvenance:
    """Creation boundary — mint a fact-level capability from a genuine T66 upstream.

    Private (not exported). It refuses unless ``upstream`` is a genuine production
    ingestion result. Because no ShareFact producer is wired to T66, this cannot
    currently yield a verifiable capability for any real fact — fail closed.
    """
    from analysis.sec_evidence_ingestion import (
        _composition_digest,
        verify_production_provenance,
    )

    if not _dimensions_trust_ok(fact):
        raise ValueError("legacy/opaque dimensions cannot be minted as trusted provenance")
    if upstream is None or not verify_production_provenance(upstream):
        raise ValueError("cannot mint ShareFactProvenance without genuine T66 provenance")
    comp_digest = _composition_digest(getattr(upstream, "composition", None))
    fact_digest = _fact_digest(
        fact, basis=basis, scope=scope, cik=cik, availability=availability,
        target_ticker=target_ticker, target_share_class=target_share_class,
        composition_digest=comp_digest,
    )
    return ShareFactProvenance(
        fact_digest=fact_digest,
        composition_digest=comp_digest,
        upstream=upstream,
    )


def _trusted_provenance(
    fact: Any,
    *,
    basis: Any = None,
    scope: Any = None,
    cik: Any = None,
    availability: Any = None,
    target_ticker: Any = None,
    target_share_class: Any = None,
) -> bool:
    """Whether ``fact`` carries a genuine, correctly bound fact-level capability.

    Two explicit, type-specific branches:

    * :class:`ShareFactProvenance` — verifies the exact fact content *and* a genuine
      upstream T66 capability with a matching accepted observation (unchanged).
    * :class:`analysis.share_evidence_bridge.BridgedShareFactProvenance` (D1) — re-runs
      the full Phase C chain against the live fact (recomputing both Phase C digests)
      and re-derives the T93 fact digest.

    A plain ``source`` string, enum, fabricated digest/provenance object, or a
    copied/serialised fact never satisfies either branch. Unknown types fail closed.
    """
    if not _dimensions_trust_ok(fact):
        return False
    prov = getattr(fact, "provenance", None)
    if isinstance(prov, ShareFactProvenance):
        return prov.verify(
            fact, basis=basis, scope=scope, cik=cik, availability=availability,
            target_ticker=target_ticker, target_share_class=target_share_class,
        )
    # D1: share-specific bridged provenance (distinct type; explicit branch that
    # re-verifies the full Phase C chain against the live fact). The financial
    # ``ShareFactProvenance`` branch above is unchanged.
    from analysis.share_evidence_bridge import BridgedShareFactProvenance
    if isinstance(prov, BridgedShareFactProvenance):
        return prov.verify(
            fact, basis=basis, scope=scope, cik=cik, availability=availability,
            target_ticker=target_ticker, target_share_class=target_share_class,
        )
    return False


def build_share_count_evidence(
    fact: Any,
    *,
    basis: ShareBasis,
    scope: ShareScope,
    cik: Optional[str] = None,
    expected_cik: Optional[str] = None,
    expected_accession: Optional[str] = None,
    cutoff: Optional[datetime] = None,
    expected_unit: str = "shares",
    availability: Any = None,
    class_member: Optional[str] = None,
    target_ticker: Optional[str] = None,
    target_share_class: Optional[str] = None,
) -> ShareCountEvidence:
    """Validate ``fact`` against an explicit basis/scope; refuse on mismatch.

    ``cik`` is the issuer CIK the fact belongs to (from ``ShareCountData.cik``);
    ``expected_cik`` is the identity the caller requires. Share counts are raw
    counts, so ``currency_applicable`` is always ``False``.
    """
    if not isinstance(basis, ShareBasis):
        return _refuse(["BASIS_MISSING"], fact=fact, basis=basis, scope=scope,
                       cik=cik, availability=availability,
                       mapping="refused: share basis not explicitly declared")
    if not isinstance(scope, ShareScope):
        return _refuse(["SCOPE_MISSING"], fact=fact, basis=basis, scope=scope,
                       cik=cik, availability=availability,
                       mapping="refused: share scope not explicitly declared")

    avail_text = None
    if availability is not None:
        avail_text = str(availability)
    elif _get(fact, "filing_date"):
        avail_text = str(_get(fact, "filing_date"))

    # --- identity: CIK must be the required issuer ------------------------
    if expected_cik is not None:
        if not cik or str(cik).strip() != str(expected_cik).strip():
            return _refuse(["CIK_MISMATCH"], fact=fact, basis=basis, scope=scope,
                           cik=cik, availability=avail_text,
                           mapping="refused: fact CIK does not match the required issuer")

    # --- provenance: accession must match when required -------------------
    fact_acc = str(_get(fact, "accession_number") or "").strip()
    if expected_accession is not None and fact_acc != str(expected_accession).strip():
        return _refuse(["ACCESSION_MISMATCH"], fact=fact, basis=basis, scope=scope,
                       cik=cik, availability=avail_text,
                       mapping="refused: fact accession is not the expected filing")

    # --- cutoff: availability must not post-date the cutoff ---------------
    if cutoff is not None and avail_text is not None:
        avail_dt = _as_date(avail_text)
        if avail_dt is None:
            return _refuse(["AVAILABILITY_UNPARSEABLE"], fact=fact, basis=basis,
                           scope=scope, cik=cik, availability=avail_text,
                           mapping="refused: availability timestamp unparseable")
        cutoff_dt = cutoff if cutoff.tzinfo else cutoff.replace(tzinfo=timezone.utc)
        if avail_dt > cutoff_dt:
            return _refuse(["AVAILABILITY_AFTER_CUTOFF"], fact=fact, basis=basis,
                           scope=scope, cik=cik, availability=avail_text,
                           mapping="refused: filing availability is after the cutoff")

    # --- unit: raw share count -------------------------------------------
    unit = str(_get(fact, "unit") or "").strip().lower()
    if unit != expected_unit.strip().lower() or unit not in _RAW_SHARE_UNITS:
        return _refuse(["UNIT_MISMATCH"], fact=fact, basis=basis, scope=scope,
                       cik=cik, availability=avail_text,
                       mapping=f"refused: unit {unit!r} is not a raw share count")

    # --- value ------------------------------------------------------------
    value = _get(fact, "value")
    if not isinstance(value, (int, float)) or value <= 0:
        return _refuse(["VALUE_INVALID"], fact=fact, basis=basis, scope=scope,
                       cik=cik, availability=avail_text,
                       mapping="refused: share value is missing or non-positive")

    # --- basis: the fact's caliber must match the requested basis ---------
    caliber = str(_get(fact, "caliber") or "").strip()
    if caliber not in _BASIS_TO_CALIBER[basis]:
        return _refuse(["BASIS_MISMATCH"], fact=fact, basis=basis, scope=scope,
                       cik=cik, availability=avail_text,
                       mapping=(f"refused: fact caliber {caliber!r} is not "
                                f"{basis.value}"))

    # --- scope: class-specific vs issuer-wide ----------------------------
    dimensions = str(_get(fact, "dimensions") or "").strip()
    # T95: kind-aware — an explicit empty structured set ("xbrl-dims/v1:[]") is
    # issuer-wide, not a class dimension; a legacy empty string is likewise not a
    # class dimension. Only real structured pairs / non-empty legacy are classed.
    _dims_info = parse_dimensions(_get(fact, "dimensions"))
    if _dims_info.kind is DimensionKind.STRUCTURED:
        is_dimensioned = bool(_dims_info.pairs)
    elif _dims_info.kind is DimensionKind.LEGACY_OPAQUE:
        is_dimensioned = bool(_dims_info.raw)
    else:  # MISSING / EMPTY_STRUCTURED / INVALID — not a class dimension
        is_dimensioned = False
    if scope is ShareScope.CLASS_SPECIFIC:
        if not is_dimensioned:
            return _refuse(["CLASS_SCOPE_UNSUPPORTED"], fact=fact, basis=basis,
                           scope=scope, cik=cik, availability=avail_text,
                           mapping="refused: issuer-wide fact cannot be a class count")
        if class_member is not None and str(class_member).strip().lower() not in dimensions.lower():
            return _refuse(["CLASS_MEMBER_MISMATCH"], fact=fact, basis=basis,
                           scope=scope, cik=cik, availability=avail_text,
                           mapping="refused: fact dimension is a different class")
    else:  # ISSUER_WIDE
        if is_dimensioned:
            return _refuse(["ISSUER_SCOPE_IS_CLASS"], fact=fact, basis=basis,
                           scope=scope, cik=cik, availability=avail_text,
                           mapping="refused: class-specific fact is not an issuer-wide total")

    # --- trusted SEC provenance (T84) ------------------------------------
    # Every semantic check above passed, but a semantically-valid fact is not
    # *qualified* unless it carries genuine trusted SEC provenance. A plain
    # ``source`` string / caller-selected enum is not provenance; only the opaque
    # T66 capability counts. ShareFact is not yet produced by that path, so this
    # fails closed for every caller-supplied fact.
    if not _trusted_provenance(
        fact, basis=basis, scope=scope, cik=cik, availability=avail_text,
        target_ticker=target_ticker, target_share_class=target_share_class,
    ):
        return _refuse(["UNTRUSTED_PROVENANCE"], fact=fact, basis=basis, scope=scope,
                       cik=cik, availability=avail_text,
                       mapping="refused: no trusted SEC provenance (fail closed)")

    return ShareCountEvidence(
        qualified=True,
        basis=basis.value,
        scope=scope.value,
        value=float(value),
        unit=unit,
        concept=str(_get(fact, "concept") or "") or None,
        cik=str(cik).strip() if cik else None,
        accession=fact_acc or None,
        form=str(_get(fact, "form_type") or "") or None,
        period_end=_get(fact, "period_end"),
        filing_date=_get(fact, "filing_date"),
        availability=avail_text,
        currency_applicable=False,
        mapping_decision=f"accepted as {basis.value}/{scope.value}",
        reasons=(),
    )


__all__ = [
    "ShareBasis",
    "ShareScope",
    "ShareCountEvidence",
    "ShareFactProvenance",
    "build_share_count_evidence",
]
