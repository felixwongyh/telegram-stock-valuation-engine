"""T125 — D3: genuine share M3 ``MappingDecision`` composer (isolated).

Builds a genuine ``MappingDecision`` for a share ``FilingFactObservation`` (the D2
output), mapping the exact SEC share concept to exactly one of the three distinct
``ShareMetric`` values (period-end / weighted-average basic / weighted-average diluted).

A ``MappingDecision`` is a **plain dataclass, not a capability**. Producing one does not
make it trusted. **D4 MUST independently verify the mapping against the original
observation** via a narrow verification function that re-binds, at minimum:

* source concept (local name + taxonomy/namespace),
* ``source_evidence_id`` and ``source_sha256``,
* target share metric (``ShareMetric``),
* accession and CIK,
* period (period_end / period_start / instant-vs-duration),
* unit and dimensions,
* share basis, caliber and scope,
* availability / PIT,
* reject issued-share concepts (e.g. ``CommonStockSharesIssued``) for outstanding-share
  inputs (issued shares may include treasury shares and are not outstanding shares).

This module deliberately does **not** implement that D4 boundary, and does not weaken any
existing trust, provenance, qualification or PIT check. It is isolated: it does not touch
the financial mapping composer, ``CanonicalMetric``, ``ALLOWED_SEC_CONCEPTS``,
``qualify_fact``, D1 or D2, and is **not** wired into Qualification / Router / Telegram /
Dashboard / production SOLVED.

A1: reuses the existing ``ShareMetric`` enum (``analysis.share_observation_composer``).
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Optional, Tuple

from analysis.share_count_evidence import (
    ShareBasis,
    ShareScope,
    _BASIS_TO_CALIBER,
    _RAW_SHARE_UNITS,
)
from analysis.share_observation_composer import ShareMetric, _CONCEPT_SHARE_METRIC
from data.filing_facts import FilingFactObservation
from data.sec_concept_resolver import ConceptIdentity, MappingDecision, MappingStatus
from data.share_count_engine import DimensionKind, parse_dimensions

_TAXONOMY_VERSION = "2023"
_TAXONOMY_NAMESPACES = {
    "us-gaap": "http://fasb.org/us-gaap/2023",
    "dei": "http://xbrl.sec.gov/dei/2023",
}
#: The canonical taxonomy for each supported share concept (the D2 observation's
#: ``SecProvenance.taxonomy`` may be empty for a bare local concept, so the mapping
#: is resolved from the concept itself — never from a display label).
_CONCEPT_TAXONOMY = {
    "EntityCommonStockSharesOutstanding": "dei",
    "CommonStockSharesOutstanding": "us-gaap",
    "WeightedAverageNumberOfSharesOutstandingBasic": "us-gaap",
    "WeightedAverageNumberOfDilutedSharesOutstanding": "us-gaap",
}

#: D3 accepts only concepts that are also in the authoritative share-basis catalog
#: (``analysis.evidence_context_builder._SHARE_BASIS_CONCEPTS``). ``CommonStockSharesIssued``
#: is deliberately excluded: issued shares include treasury shares and are NOT outstanding
#: shares, so they must never satisfy ``SHARES_OUTSTANDING_PERIOD_END``.
_ACCEPTED_CONCEPTS = frozenset({
    "EntityCommonStockSharesOutstanding",
    "CommonStockSharesOutstanding",
    "WeightedAverageNumberOfSharesOutstandingBasic",
    "WeightedAverageNumberOfDilutedSharesOutstanding",
})


@dataclass(frozen=True)
class ShareMappingResult:
    """Outcome of the share mapping composer.

    ``ok`` is True only for a well-formed, semantically-consistent share mapping. The
    returned ``mapping_decision`` is a structural decision, **not** a trusted capability —
    D4 must re-verify it against the original observation.
    """

    ok: bool
    mapping_decision: Optional[MappingDecision] = None
    share_metric: Optional[ShareMetric] = None
    basis: Optional[str] = None
    scope: Optional[str] = None
    reasons: Tuple[str, ...] = ()


def _refuse(code: str, *, basis: Optional[str] = None, scope: Optional[str] = None,
            metric: Optional[ShareMetric] = None) -> ShareMappingResult:
    return ShareMappingResult(ok=False, share_metric=metric, basis=basis, scope=scope,
                              reasons=(code,))


def _local_name(concept: Any) -> str:
    return str(concept or "").split(":")[-1]


def _dimensioned(dimensions: Any) -> bool:
    # ``SecProvenance.dimensions`` is a tuple of (axis, member) pairs; legacy/share
    # fields may carry the structured string form — handle both.
    if isinstance(dimensions, (tuple, list)):
        return bool(dimensions)
    info = parse_dimensions(dimensions)
    return info.kind is DimensionKind.STRUCTURED and bool(info.pairs)


def compose_share_mapping(
    observation: Any,
    share_basis: Any,
    share_scope: Any,
) -> ShareMappingResult:
    """Map a share ``FilingFactObservation`` to a ``ShareMetric`` + ``MappingDecision``.

    ``share_basis`` and ``share_scope`` are **required** and must be explicit; this
    function never infers a missing basis or scope and never defaults one.
    """
    if not isinstance(observation, FilingFactObservation):
        return _refuse("OBSERVATION_INVALID")
    if not isinstance(share_basis, ShareBasis):
        return _refuse("BASIS_REQUIRED")
    if not isinstance(share_scope, ShareScope):
        return _refuse("SCOPE_REQUIRED")

    basis_s = share_basis.value
    scope_s = share_scope.value
    prov = observation.provenance
    local = _local_name(getattr(prov, "concept", ""))
    spec = _CONCEPT_SHARE_METRIC.get(local)
    if spec is None or local not in _ACCEPTED_CONCEPTS:
        return _refuse("UNSUPPORTED_CONCEPT", basis=basis_s, scope=scope_s)
    caliber, metric, expected_period_type = spec

    # The declared basis must match the concept's share metric (period-end never
    # satisfies a weighted basis, basic != diluted).
    if caliber not in _BASIS_TO_CALIBER[share_basis]:
        return _refuse("BASIS_MISMATCH", basis=basis_s, scope=scope_s, metric=metric)

    # Instant vs duration semantics.
    period_start = getattr(prov, "period_start", None)
    actual_period_type = "instant" if period_start is None else "duration"
    if actual_period_type != expected_period_type:
        return _refuse("PERIOD_TYPE_MISMATCH", basis=basis_s, scope=scope_s, metric=metric)

    # Unit must be a raw share count.
    unit = str(getattr(prov, "unit", "") or "").strip().lower()
    if unit not in _RAW_SHARE_UNITS:
        return _refuse("UNIT_INCOMPATIBLE", basis=basis_s, scope=scope_s, metric=metric)

    # Value must be a finite positive share count.
    value = observation.value
    if not (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value) and value > 0):
        return _refuse("VALUE_INVALID", basis=basis_s, scope=scope_s, metric=metric)

    # Scope must agree with the dimensional context.
    dimensioned = _dimensioned(getattr(prov, "dimensions", None))
    if share_scope is ShareScope.ISSUER_WIDE and dimensioned:
        return _refuse("SCOPE_MISMATCH", basis=basis_s, scope=scope_s, metric=metric)
    if share_scope is ShareScope.CLASS_SPECIFIC and not dimensioned:
        return _refuse("SCOPE_MISMATCH", basis=basis_s, scope=scope_s, metric=metric)

    # Taxonomy / identity.
    taxonomy = _CONCEPT_TAXONOMY.get(local)
    if taxonomy is None:
        return _refuse("TAXONOMY_UNKNOWN", basis=basis_s, scope=scope_s, metric=metric)
    prov_taxonomy = getattr(prov, "taxonomy", None)
    if prov_taxonomy is not None and str(prov_taxonomy) != taxonomy:
        return _refuse("TAXONOMY_MISMATCH", basis=basis_s, scope=scope_s, metric=metric)
    namespace = _TAXONOMY_NAMESPACES[taxonomy]
    qname = f"{taxonomy}:{local}"

    identity = ConceptIdentity(
        qname=qname,
        namespace=namespace,
        taxonomy=taxonomy,
        taxonomy_version=_TAXONOMY_VERSION,
        source_evidence_id=getattr(prov, "source_evidence_id", None),
        source_sha256=getattr(prov, "source_sha256", None),
        is_extension=False,
    )
    identity_issues = identity.issues()
    if identity_issues:
        codes = ",".join(sorted({c.value for c in identity_issues}))
        return _refuse(f"IDENTITY_INVALID:{codes}", basis=basis_s, scope=scope_s, metric=metric)

    rule = {
        "rule_id": f"t125:share:{metric.value}:{local}",
        "version": "1.0.0",
        "source_qname": qname,
        "target_qname": qname,
        "taxonomy": taxonomy,
        "taxonomy_version": _TAXONOMY_VERSION,
        "rationale": f"{local} is the canonical {taxonomy} concept for {metric.value}",
    }
    mapping = MappingDecision(
        source=identity,
        status=MappingStatus.EXACT,
        target_qname=qname,
        rule=rule,
        field_status=(("source_concept", "MATCH"), ("share_metric", metric.value)),
    )
    return ShareMappingResult(
        ok=True,
        mapping_decision=mapping,
        share_metric=metric,
        basis=basis_s,
        scope=scope_s,
        reasons=("ACCEPTED",),
    )


__all__ = ["ShareMappingResult", "compose_share_mapping"]
