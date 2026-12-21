"""Phase C (T108) + T110 trust-boundary repair — genuine SEC ShareFact producer.

T110 repairs the two T109 REJECT defects and tightens binding:

* **P1** — the public trusted entry point is now ``ingest_share_facts(ticker, ...)``:
  it fetches the filing through the authenticated ``FilingShareExtractor`` /
  ``SecEdgarClient.fetch_raw`` path (which hashes the *actual* response bytes) and
  only then composes, constructs and mints. The fact-level helper
  ``produce_share_facts(facts, ...)`` performs construction only and **never** mints.
  A caller-supplied 64-hex digest cannot establish SEC origin.

* **P6** — ``ComposedShareProvenance.marker`` defaults to ``None``; only the private
  ``_mint_composed_share_provenance`` supplies the real marker. A directly
  constructed provenance never verifies.

* **Binding** — ``verify`` requires the *complete* source identity (cik, accession,
  payload_sha256, form, period, instance_url, availability), recomputes
  ``observation_digest`` from the stored observation fields, recomputes
  ``fact_digest`` from the live fact, and checks fact ↔ observation consistency.

Not wired to qualification / SOLVED / M5. Governing rule:
宁可少一只 SOLVED，也不能多一只错误的 SOLVED.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import math
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from typing import Any, Optional, Tuple

from analysis.share_count_evidence import _RAW_SHARE_UNITS
from analysis.share_observation_composer import (
    ComposedShareObservation,
    ShareCompositionRejection,
    ShareCompositionResult,
    ShareMetric,
    compose_share_observations,
)
from data.share_count_engine import ShareFact, canonical_dimensions

__all__ = [
    "ComposedShareProvenance",
    "ShareFactProductionResult",
    "ingest_share_facts",
    "produce_share_fact",
    "produce_share_facts",
    "trusted_share_provenance",
]

#: The one valid provenance marker (module-private). Never a dataclass default.
_COMPOSED_PROVENANCE_MARKER = object()
_COMPOSED_PROVENANCE_SALT = b"t110-composed-share-provenance/v1:"

_SHARE_METRICS = frozenset({
    ShareMetric.SHARES_OUTSTANDING_PERIOD_END,
    ShareMetric.WEIGHTED_AVG_SHARES_BASIC,
    ShareMetric.WEIGHTED_AVG_SHARES_DILUTED,
})

#: Mandatory source-identity arguments to ``verify`` — all required together.
_IDENTITY_FIELDS = ("cik", "accession", "payload_sha256", "form", "period", "instance_url", "availability")


def _norm_cik(cik: Any) -> Optional[str]:
    s = str(cik or "").strip()
    if not s.isdigit():
        return None
    return str(int(s))


def _canonical_number(value: Any) -> Optional[str]:
    if value is None or isinstance(value, bool):
        return None
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(f):
        return None
    return format(f, ".10g")


def _norm_iso(value: Any) -> Optional[str]:
    if value is None:
        return None
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return None
        return value.astimezone(timezone.utc).isoformat()
    return str(value).strip()


def _share_fact_digest(fact: Any) -> Optional[str]:
    value = _canonical_number(getattr(fact, "value", None))
    if value is None:
        return None
    dims = canonical_dimensions(getattr(fact, "dimensions", None))
    if not isinstance(dims, str):
        return None
    payload = {
        "value": value,
        "unit": str(getattr(fact, "unit", "") or "").strip().lower(),
        "concept": str(getattr(fact, "concept", "") or ""),
        "caliber": str(getattr(fact, "caliber", "") or ""),
        "period_end": str(getattr(fact, "period_end", "") or ""),
        "period_start": str(getattr(fact, "period_start", "") or ""),
        "period_type": str(getattr(fact, "period_type", "") or ""),
        "form_type": str(getattr(fact, "form_type", "") or ""),
        "accession_number": str(getattr(fact, "accession_number", "") or ""),
        "dimensions": dims,
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(_COMPOSED_PROVENANCE_SALT + encoded).hexdigest()


def _observation_digest(prov: "ComposedShareProvenance") -> str:
    """Recompute the observation digest from the provenance's stored fields."""
    payload = {
        "metric": prov.metric,
        "value": prov.value,
        "unit": prov.unit,
        "caliber": prov.caliber,
        "scope": prov.scope,
        "dimensions": prov.dimensions,
        "period_end": prov.period_end,
        "period_start": prov.period_start,
        "period_type": prov.period_type,
        "availability": prov.availability,
        "cik": prov.cik,
        "accession": prov.accession,
        "form": prov.form,
        "instance_url": prov.instance_url,
        "payload_sha256": prov.payload_sha256,
        "concept": prov.concept,
        "target_share_class": prov.target_share_class,
        "filing_date": prov.filing_date,
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(_COMPOSED_PROVENANCE_SALT + encoded).hexdigest()


@dataclass(frozen=True)
class ComposedShareProvenance:
    """Opaque capability binding ONE ShareFact to its genuine filing origin.

    ``marker`` defaults to ``None``; only ``_mint_composed_share_provenance`` sets the
    real marker. ``verify`` requires the complete source identity and recomputes both
    digests. Not serialisable. (Python object privacy is not cryptographic security —
    the real guarantee is the authenticated fetch + these binding checks.)
    """

    # source identity
    cik: str
    accession: str
    form: str
    period: str
    instance_url: str
    payload_sha256: str
    availability: str
    # observation binding (stored so observation_digest can be recomputed)
    metric: str
    caliber: str
    period_type: str
    value: str
    unit: str
    scope: str
    concept: str
    period_end: str
    dimensions: str  # canonical dimensions string
    target_share_class: Optional[str] = None
    period_start: Optional[str] = None
    filing_date: Optional[str] = None
    # digests
    fact_digest: str = ""
    observation_digest: str = ""
    # marker — None by default; supplied only by the mint
    marker: Optional[object] = None

    def __reduce__(self) -> Any:
        raise TypeError("ComposedShareProvenance is not serialisable")

    def verify(
        self,
        fact: Any,
        *,
        cik: Any = None,
        accession: Any = None,
        payload_sha256: Any = None,
        form: Any = None,
        period: Any = None,
        instance_url: Any = None,
        availability: Any = None,
    ) -> bool:
        if self.marker is not _COMPOSED_PROVENANCE_MARKER:
            return False
        # Mandatory, complete source identity (no partial / omitted downgrade).
        provided = {
            "cik": cik, "accession": accession, "payload_sha256": payload_sha256,
            "form": form, "period": period, "instance_url": instance_url,
            "availability": availability,
        }
        if any(provided[k] is None for k in _IDENTITY_FIELDS):
            return False
        if _norm_cik(cik) != self.cik:
            return False
        if str(accession).strip() != self.accession:
            return False
        if str(payload_sha256).strip().lower() != self.payload_sha256:
            return False
        if str(form).strip() != self.form:
            return False
        if str(period).strip() != self.period:
            return False
        if str(instance_url).strip() != self.instance_url:
            return False
        if _norm_iso(availability) != self.availability:
            return False
        # observation_digest must be recomputed, not merely stored.
        if not hmac.compare_digest(self.observation_digest, _observation_digest(self)):
            return False
        # fact_digest recomputed from the live fact.
        expected = _share_fact_digest(fact)
        if expected is None or not hmac.compare_digest(self.fact_digest, expected):
            return False
        # fact ↔ observation consistency (material fields).
        if not _fact_matches_observation(fact, self):
            return False
        return True


def _fact_matches_observation(fact: Any, prov: ComposedShareProvenance) -> bool:
    dims = canonical_dimensions(getattr(fact, "dimensions", None))
    return (
        _canonical_number(getattr(fact, "value", None)) == prov.value
        and str(getattr(fact, "unit", "") or "").strip().lower() == prov.unit
        and str(getattr(fact, "concept", "") or "") == prov.concept
        and str(getattr(fact, "caliber", "") or "") == prov.caliber
        and str(getattr(fact, "period_end", "") or "") == prov.period_end
        and str(getattr(fact, "period_start", "") or "") == (prov.period_start or "")
        and str(getattr(fact, "period_type", "") or "") == prov.period_type
        and str(getattr(fact, "form_type", "") or "") == prov.form
        and str(getattr(fact, "accession_number", "") or "") == prov.accession
        and (dims if isinstance(dims, str) else None) == prov.dimensions
    )


@dataclass(frozen=True)
class ShareFactProductionResult:
    facts: Tuple[ShareFact, ...] = ()
    observations: Tuple[ComposedShareObservation, ...] = ()
    rejections: Tuple[Any, ...] = ()
    qualified: bool = False  # never qualified


def produce_share_fact(obs: Any) -> ShareFact:
    """Construct a genuine ``ShareFact`` from an accepted T106 observation (no mint)."""
    if not isinstance(obs, ComposedShareObservation):
        raise TypeError("produce_share_fact accepts only ComposedShareObservation")
    if getattr(obs, "qualified", False) is not False:
        raise ValueError("observation is unexpectedly qualified")
    if obs.metric not in _SHARE_METRICS:
        raise ValueError("unsupported share metric")
    value = _canonical_number(obs.value)
    if value is None or float(value) <= 0:
        raise ValueError("invalid share value")
    unit = str(obs.unit or "").strip().lower()
    if unit not in _RAW_SHARE_UNITS:
        raise ValueError("non-share unit")
    dims = canonical_dimensions(obs.dimensions)
    if not isinstance(dims, str):
        raise ValueError("untrusted dimensions")
    return ShareFact(
        value=float(value),
        unit=unit,
        concept=obs.concept,
        caliber=obs.caliber,
        period_end=obs.period_end.isoformat(),
        period_start=obs.period_start.isoformat() if obs.period_start else None,
        period_type=obs.period_type,
        filing_date=obs.filing_date,
        form_type=obs.form,
        accession_number=obs.accession_number,
        source="filing_xbrl",
        dimensions=dims,
        provenance=None,
    )


def _mint_composed_share_provenance(fact: ShareFact, obs: ComposedShareObservation) -> ComposedShareProvenance:
    """Creation boundary (private). Supply the real marker only here."""
    cik = _norm_cik(obs.cik)
    if cik is None:
        raise ValueError("cannot mint provenance: invalid cik")
    value = _canonical_number(obs.value)
    dims = canonical_dimensions(obs.dimensions)
    if value is None or not isinstance(dims, str):
        raise ValueError("cannot mint provenance: untrusted fact content")
    prov0 = ComposedShareProvenance(
        cik=cik,
        accession=obs.accession_number,
        form=obs.form,
        period=obs.period_end.isoformat(),
        instance_url=obs.instance_url,
        payload_sha256=str(obs.payload_sha256).lower(),
        availability=obs.availability.astimezone(timezone.utc).isoformat(),
        metric=obs.metric.value,
        caliber=obs.caliber,
        period_type=obs.period_type,
        value=value,
        unit=str(obs.unit).strip().lower(),
        scope=getattr(obs.scope, "value", obs.scope),
        concept=obs.concept,
        period_end=obs.period_end.isoformat(),
        dimensions=dims,
        target_share_class=obs.target_share_class,
        period_start=obs.period_start.isoformat() if obs.period_start else None,
        filing_date=obs.filing_date,
        fact_digest="",
        observation_digest="",
        marker=_COMPOSED_PROVENANCE_MARKER,
    )
    return replace(
        prov0,
        fact_digest=_share_fact_digest(fact) or "",
        observation_digest=_observation_digest(prov0),
    )


def trusted_share_provenance(
    fact: Any,
    *,
    cik: Any = None,
    accession: Any = None,
    payload_sha256: Any = None,
    form: Any = None,
    period: Any = None,
    instance_url: Any = None,
    availability: Any = None,
) -> bool:
    """Whether ``fact`` carries a genuine, fully-bound ``ComposedShareProvenance``.

    Requires the complete source identity; omitting or partially supplying it fails
    closed (never a fact-content-only check).
    """
    prov = getattr(fact, "provenance", None)
    if not isinstance(prov, ComposedShareProvenance):
        return False
    return prov.verify(
        fact, cik=cik, accession=accession, payload_sha256=payload_sha256,
        form=form, period=period, instance_url=instance_url, availability=availability,
    )


def _compose_and_construct(facts: Any, *, cutoff: Any, target_cik: Optional[str]) -> ShareFactProductionResult:
    comp: ShareCompositionResult = compose_share_observations(facts, cutoff=cutoff, target_cik=target_cik)
    produced = []
    rejections = list(comp.rejections)
    for obs in comp.observations:
        try:
            produced.append(produce_share_fact(obs))
        except (TypeError, ValueError) as exc:
            rejections.append(ShareCompositionRejection(
                concept=getattr(obs, "concept", ""), reason="PRODUCE_FAILED", detail=str(exc)))
    return ShareFactProductionResult(
        facts=tuple(produced), observations=tuple(comp.observations),
        rejections=tuple(rejections), qualified=False)


def produce_share_facts(facts: Any, *, cutoff: Any, target_cik: Optional[str] = None) -> ShareFactProductionResult:
    """Fact-level helper: compose + construct ONLY. Never mints trusted provenance.

    Intended for construction/tests. The returned ``ShareFact``s have
    ``provenance=None``; use :func:`ingest_share_facts` for the trusted path.
    """
    return _compose_and_construct(facts, cutoff=cutoff, target_cik=target_cik)


def ingest_share_facts(
    ticker: str,
    *,
    cutoff: Any,
    client: Any = None,
    target_cik: Optional[str] = None,
) -> ShareFactProductionResult:
    """Trusted offline ingestion boundary: fetch → compose → construct → mint.

    Owns the production ``FilingShareExtractor`` and the full extraction / compose /
    mint sequence. Callers pass a ticker (never facts, never an extractor). The only
    injectable dependency is ``client`` — a raw-byte transport (``fetch_raw``) whose
    bytes are hashed, re-verified, and host/path- and identity-validated by the real
    authenticated fetch path. It cannot supply facts, identities or digests.
    """
    if not isinstance(ticker, str) or not ticker.strip():
        raise TypeError("ingest_share_facts requires a ticker string")
    from data.filing_share_extractor import FilingShareExtractor
    facts = FilingShareExtractor(client=client).extract(ticker)
    comp: ShareCompositionResult = compose_share_observations(facts, cutoff=cutoff, target_cik=target_cik)
    produced = []
    rejections = list(comp.rejections)
    for obs in comp.observations:
        try:
            sf = produce_share_fact(obs)
            prov = _mint_composed_share_provenance(sf, obs)
        except (TypeError, ValueError) as exc:
            rejections.append(ShareCompositionRejection(
                concept=getattr(obs, "concept", ""), reason="PRODUCE_FAILED", detail=str(exc)))
            continue
        produced.append(replace(sf, provenance=prov))
    return ShareFactProductionResult(
        facts=tuple(produced), observations=tuple(comp.observations),
        rejections=tuple(rejections), qualified=False)
