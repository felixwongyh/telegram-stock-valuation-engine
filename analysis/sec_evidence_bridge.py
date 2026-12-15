"""T64 — SEC evidence → qualification-context bridge (offline adapter).

Consumes a T62-accepted :class:`analysis.sec_evidence_ingestion.SecIngestionResult`
(annual SEC evidence, produced through the controlled production construction
path) and produces the canonical ``observations`` + ``mappings`` structures that
:func:`analysis.evidence_context_builder.build_qualification_context` consumes
(``annual:<metric>:<period>`` → ``FilingFactObservation`` / ``MappingDecision``).

This is **not** live wiring and mints **no** authority:

* :attr:`BridgeResult.qualified` is always ``False`` (no signer, no TTM/BS evidence).
* A caller/test-supplied client (``independent=False``) is refused.
* M3 refusal decisions stay refusals; unknown/ambiguous/duplicate facts are never
  mapped.
* Provider values are never promoted to SEC observations — only the SEC facts the
  M3 composer accepted are bridged.
* Every observation must carry full provenance; a missing/inconsistent field is a
  controlled refusal, never a zero or an invented value.

The bridge deliberately does **not** call ``build_qualification_context`` itself;
it prepares its inputs. The existing builder's ``observations``/``mappings`` branch
does not bind ``currency``/``security_identifier``/``derived`` and requires TTM
inputs that annual SEC evidence cannot supply — so a full QUALIFIED context is
impossible here by construction (documented gap; TTM/BS ingestion is INCOMPLETE).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Mapping, Optional, Tuple

from analysis.metric_reconciliation import CanonicalMetric
from analysis.sec_evidence_ingestion import (
    MATERIAL_INPUTS,
    SecIngestionResult,
    SecIngestionStatus,
    verify_production_provenance,
)

#: The forecast drivers the annual SEC evidence should cover: the five material
#: inputs plus the derived change-in-NWC (optional — the composer may not accept it).
BRIDGE_METRICS: Tuple[CanonicalMetric, ...] = tuple(MATERIAL_INPUTS) + (
    CanonicalMetric.CHANGE_IN_NWC,
)
_BRIDGE_METRIC_VALUES = frozenset(m.value for m in BRIDGE_METRICS)
_REQUIRED_METRIC_VALUES = frozenset(m.value for m in MATERIAL_INPUTS)

_PROVENANCE_FIELDS = (
    "cik",
    "accession_number",
    "period_end",
    "filed",
    "source_sha256",
    "unit",
)


class BridgeStatus(str, Enum):
    EVIDENCE_BRIDGED_UNQUALIFIED = "EVIDENCE_BRIDGED_UNQUALIFIED"
    SOURCE_NOT_INDEPENDENT = "SOURCE_NOT_INDEPENDENT"
    NOT_RECONCILED = "NOT_RECONCILED"
    PROVENANCE_INVALID = "PROVENANCE_INVALID"
    NO_COMPOSITION = "NO_COMPOSITION"
    MAPPING_REFUSED = "MAPPING_REFUSED"
    DEBT_REFUSED = "DEBT_REFUSED"
    INCOMPLETE_ANNUAL_EVIDENCE = "INCOMPLETE_ANNUAL_EVIDENCE"
    CUTOFF_INVALID = "CUTOFF_INVALID"
    IDENTITY_MISMATCH = "IDENTITY_MISMATCH"
    CURRENCY_MISMATCH = "CURRENCY_MISMATCH"
    MISSING_PROVENANCE = "MISSING_PROVENANCE"
    MISSING_AVAILABILITY = "MISSING_AVAILABILITY"
    DUPLICATE_OBSERVATION = "DUPLICATE_OBSERVATION"


@dataclass(frozen=True)
class BridgeResult:
    """Bridge output: canonical annual observations + mappings, never qualified."""

    status: BridgeStatus
    observations: Mapping[str, Any] = field(default_factory=dict)
    mappings: Mapping[str, Any] = field(default_factory=dict)
    annual_metrics: Tuple[str, ...] = ()
    currency: Optional[str] = None
    ticker: Optional[str] = None
    cik: Optional[str] = None
    accession: Optional[str] = None
    cutoff: Optional[datetime] = None
    independent: bool = False
    reasons: Tuple[str, ...] = ()
    refusals: Tuple[str, ...] = ()

    @property
    def qualified(self) -> bool:
        # The bridge never mints qualification authority (no signer, no TTM/BS).
        return False

    @property
    def evidence_ready(self) -> bool:
        return self.status is BridgeStatus.EVIDENCE_BRIDGED_UNQUALIFIED

    def as_dict(self) -> dict:
        return {
            "status": self.status.value,
            "annual_metrics": list(self.annual_metrics),
            "observation_count": len(self.observations),
            "currency": self.currency,
            "ticker": self.ticker,
            "cik": self.cik,
            "accession": self.accession,
            "independent": self.independent,
            "reasons": list(self.reasons),
            "refusals": list(self.refusals),
            "qualified": self.qualified,
        }


def _normalise_cik(value: Any) -> Optional[str]:
    text = str(value or "").strip()
    if not text or not text.isdigit():
        return None
    return text.lstrip("0") or "0"


def _normalise_cutoff(value: Any) -> Optional[datetime]:
    if not isinstance(value, datetime) or value.tzinfo is None:
        return None
    return value.astimezone(timezone.utc)


def _normalise_unit(value: Any) -> Optional[str]:
    text = str(value or "").strip().upper()
    return text or None


def _refused(status: BridgeStatus, reason: str, *, result: Any = None, **kw: Any) -> BridgeResult:
    cik = getattr(result, "cik", None) if result is not None else None
    accession = getattr(result, "accession", None) if result is not None else None
    return BridgeResult(
        status=status,
        cik=cik,
        accession=accession,
        reasons=(reason,),
        refusals=tuple(getattr(result, "composition_refusals", ()) or ()),
        **kw,
    )


def bridge_sec_evidence(
    result: SecIngestionResult,
    *,
    cutoff: Any,
    expected_cik: Optional[str] = None,
    ticker: Optional[str] = None,
    currency: Optional[str] = None,
) -> BridgeResult:
    """Map an annual SEC ingestion result to canonical observations + mappings.

    Fail-closed: any missing/ambiguous/conflicting/incomplete input returns a
    ``BridgeResult`` whose ``status`` is not ``EVIDENCE_BRIDGED_UNQUALIFIED`` and
    whose ``qualified`` is always ``False``. No provenance is ever manufactured.
    """
    cutoff_utc = _normalise_cutoff(cutoff)
    if cutoff_utc is None:
        return _refused(BridgeStatus.CUTOFF_INVALID, "CUTOFF_INVALID", result=result)

    if getattr(result, "independent", False) is not True:
        return _refused(
            BridgeStatus.SOURCE_NOT_INDEPENDENT, "SOURCE_NOT_INDEPENDENT", result=result
        )

    if result.status is not SecIngestionStatus.EVIDENCE_READY_UNQUALIFIED:
        return BridgeResult(
            status=BridgeStatus.NOT_RECONCILED,
            cik=result.cik,
            accession=result.accession,
            reasons=(result.status.value,) + tuple(result.reasons),
            refusals=tuple(result.composition_refusals),
        )

    # T66: the production provenance capability is the authority, not the public
    # ``independent`` boolean. A caller-created result, a copied/mutated composition
    # or a serialised/reconstructed result carries no valid capability -> refused.
    if not verify_production_provenance(result):
        return _refused(BridgeStatus.PROVENANCE_INVALID, "PROVENANCE_INVALID", result=result)

    composition = getattr(result, "composition", None)
    if composition is None:
        return _refused(BridgeStatus.NO_COMPOSITION, "NO_COMPOSITION", result=result)

    if getattr(result, "debt_selection_ok", None) is False:
        return _refused(BridgeStatus.DEBT_REFUSED, "DEBT_SELECTION_REFUSED", result=result)

    # A material mapping refusal is a refusal: the driver the forecast needs was
    # not accepted by the composer, so the evidence is incomplete.
    for refusal in getattr(composition, "refusals", ()) or ():
        metric = getattr(refusal, "metric", None)
        if metric is not None and getattr(metric, "value", None) in _REQUIRED_METRIC_VALUES:
            return _refused(
                BridgeStatus.MAPPING_REFUSED,
                f"MAPPING_REFUSED:{metric.value}",
                result=result,
            )

    accepted_by_metric: dict = {}
    for obs in getattr(composition, "accepted", ()) or ():
        metric_value = getattr(getattr(obs, "metric", None), "value", None)
        if metric_value in _BRIDGE_METRIC_VALUES:
            accepted_by_metric.setdefault(metric_value, []).append(obs)

    missing = sorted(m for m in _REQUIRED_METRIC_VALUES if not accepted_by_metric.get(m))
    if missing:
        return _refused(
            BridgeStatus.INCOMPLETE_ANNUAL_EVIDENCE,
            "MISSING_MATERIAL:" + ",".join(missing),
            result=result,
        )

    result_cik = _normalise_cik(result.cik)
    observations: dict = {}
    mappings: dict = {}
    units: set = set()
    for metric_value, obs_list in accepted_by_metric.items():
        for obs in obs_list:
            prov = getattr(getattr(obs, "fact", None), "provenance", None)
            if prov is None or any(
                not getattr(prov, attr, None) for attr in _PROVENANCE_FIELDS
            ):
                return _refused(
                    BridgeStatus.MISSING_PROVENANCE,
                    f"MISSING_PROVENANCE:{metric_value}",
                    result=result,
                )
            prov_cik = _normalise_cik(getattr(prov, "cik", None))
            if result_cik is None or prov_cik is None or prov_cik != result_cik:
                return _refused(
                    BridgeStatus.IDENTITY_MISMATCH,
                    f"CIK_MISMATCH:{metric_value}",
                    result=result,
                )
            period_end = getattr(prov, "period_end", None)
            key = f"annual:{metric_value}:{period_end.isoformat()}"
            if key in observations:
                return _refused(
                    BridgeStatus.DUPLICATE_OBSERVATION,
                    f"DUPLICATE_OBSERVATION:{key}",
                    result=result,
                )
            observations[key] = obs.fact
            mappings[key] = getattr(obs, "decision", None)
            units.add(_normalise_unit(getattr(prov, "unit", None)))

    if len(units) != 1 or None in units:
        return _refused(
            BridgeStatus.CURRENCY_MISMATCH,
            f"MIXED_OR_MISSING_UNITS:{sorted(str(u) for u in units)}",
            result=result,
        )
    unit = next(iter(units))
    if currency is not None and _normalise_unit(currency) != unit:
        return _refused(
            BridgeStatus.CURRENCY_MISMATCH,
            f"CURRENCY_MISMATCH:{_normalise_unit(currency)}!={unit}",
            result=result,
        )
    if expected_cik is not None:
        expected = _normalise_cik(expected_cik)
        if expected is None or expected != result_cik:
            return _refused(
                BridgeStatus.IDENTITY_MISMATCH, "CIK_MISMATCH:expected", result=result
            )

    # Defense-in-depth: a fact whose conservative availability is after the
    # valuation cutoff is not yet public and must not be bridged; a fact with no
    # availability metadata cannot be judged against the cutoff and is refused.
    for key, fact in observations.items():
        availability = _normalise_cutoff(getattr(fact, "availability", None))
        if availability is None:
            return _refused(
                BridgeStatus.MISSING_AVAILABILITY,
                f"MISSING_AVAILABILITY:{key}",
                result=result,
            )
        if availability > cutoff_utc:
            return _refused(
                BridgeStatus.CUTOFF_INVALID, f"FACT_AFTER_CUTOFF:{key}", result=result
            )

    annual_metrics = tuple(sorted({key.split(":", 2)[1] for key in observations}))
    return BridgeResult(
        status=BridgeStatus.EVIDENCE_BRIDGED_UNQUALIFIED,
        observations=observations,
        mappings=mappings,
        annual_metrics=annual_metrics,
        currency=unit,
        ticker=ticker,
        cik=result.cik,
        accession=result.accession,
        cutoff=cutoff_utc,
        independent=True,
        reasons=("BRIDGED_ANNUAL_EVIDENCE_UNQUALIFIED", "AWAITING_TTM_BS_AND_SIGNER"),
        refusals=tuple(result.composition_refusals),
    )


__all__ = [
    "BRIDGE_METRICS",
    "BridgeResult",
    "BridgeStatus",
    "bridge_sec_evidence",
]
