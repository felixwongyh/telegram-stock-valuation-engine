"""T134 — standalone unified valuation PIT (point-in-time) gate.

Combined valuation inputs are not available until the **latest** of their required
source availabilities. This module enforces that conservatively and fails closed. It
reuses the accepted D4 time helpers (``combined_effective_availability`` /
``is_combined_available``) rather than re-implementing them; D4 does **not** depend on
this module.

Boundary (explicit): this is a **timestamp-availability gate**, not a provenance
authenticator. It does not verify SEC filing authenticity, Evidence provenance, CIK /
accession identity, currency consistency, share basis, or Revenue/FCF semantics. The
caller must supply availability timestamps taken from already-validated Evidence objects
in any future production integration; an arbitrary caller timestamp is not proof of
authenticated Evidence. No provenance is minted and no Evidence is qualified.

This module is isolated: it is not wired into Qualification / Router / Telegram /
Dashboard and does not enable production SOLVED.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Iterable, List, Optional, Tuple

from analysis.share_mapping_verifier import (
    combined_effective_availability,
    is_combined_available,
)


@dataclass(frozen=True)
class PitAvailabilityResult:
    """Outcome of the unified PIT gate. ``effective_availability`` is set only when it
    can be computed safely (all input timestamps valid); on an incomplete/invalid input
    set it is ``None``."""

    ok: bool
    effective_availability: Optional[datetime] = None
    cutoff: Optional[datetime] = None
    reasons: Tuple[str, ...] = ()


def _refuse(reason: str, *, cutoff: Optional[datetime] = None,
            effective: Optional[datetime] = None) -> PitAvailabilityResult:
    return PitAvailabilityResult(ok=False, effective_availability=effective,
                                 cutoff=cutoff, reasons=(reason,))


def _normalise_items(required_inputs: Any) -> Tuple[Optional[List[Tuple[Any, Any]]], Tuple[str, ...]]:
    """Return a list of (name, timestamp) pairs, or a refusal reason."""
    if required_inputs is None:
        return None, ("NO_REQUIRED_INPUTS",)
    if isinstance(required_inputs, Mapping):
        return list(required_inputs.items()), ()
    if isinstance(required_inputs, (list, tuple)) and not isinstance(required_inputs, str):
        items: List[Tuple[Any, Any]] = []
        for entry in required_inputs:
            if not (isinstance(entry, (tuple, list)) and len(entry) == 2):
                return None, ("REQUIRED_INPUTS_INVALID",)
            items.append((entry[0], entry[1]))
        return items, ()
    return None, ("REQUIRED_INPUTS_INVALID",)


def _is_aware(dt: Any) -> bool:
    return isinstance(dt, datetime) and dt.tzinfo is not None and dt.utcoffset() is not None


def check_valuation_pit_availability(
    required_inputs: Any,
    cutoff: Any,
    *,
    expected_inputs: Optional[Iterable[str]] = None,
) -> PitAvailabilityResult:
    """Fail-closed unified PIT gate for combined valuation inputs.

    ``required_inputs`` maps each required input name to its **original** availability
    timestamp (tz-aware ``datetime``), or a sequence of ``(name, timestamp)`` pairs.
    ``cutoff`` is the explicit valuation cutoff. ``expected_inputs`` (optional) declares
    the required names so omission/extra inputs are refused; when omitted, every supplied
    input is treated as required.

    Success ⇒ ``ok=True`` and ``effective_availability == max(all input timestamps)``,
    and ``cutoff >= effective_availability`` (inclusive). Input timestamps/objects are
    never mutated.
    """
    # --- normalise + validate the input collection ---
    items, problem = _normalise_items(required_inputs)
    if problem:
        return _refuse(problem[0])
    assert items is not None
    if len(items) == 0:
        return _refuse("NO_REQUIRED_INPUTS")

    names: List[str] = []
    seen = set()
    for name, _ts in items:
        if not isinstance(name, str) or not name.strip():
            return _refuse("INPUT_NAME_INVALID")
        if name in seen:
            return _refuse(f"DUPLICATE_INPUT:{name}")
        seen.add(name)
        names.append(name)

    # --- completeness (only enforceable when expected_inputs is supplied) ---
    if expected_inputs is not None:
        expected = list(expected_inputs)
        expected_set = set(expected)
        supplied_set = set(names)
        missing = sorted(expected_set - supplied_set)
        if missing:
            return _refuse(f"MISSING_REQUIRED_INPUT:{missing[0]}")
        unexpected = sorted(supplied_set - expected_set)
        if unexpected:
            return _refuse(f"UNEXPECTED_INPUT:{unexpected[0]}")

    # --- cutoff validity ---
    if cutoff is None or not isinstance(cutoff, datetime):
        return _refuse("CUTOFF_MISSING")
    if not _is_aware(cutoff):
        return _refuse("CUTOFF_NAIVE", cutoff=cutoff)

    # --- per-input timestamp validity (missing / None / invalid type / naive) ---
    for name, ts in items:
        if ts is None:
            return _refuse(f"AVAILABILITY_MISSING:{name}", cutoff=cutoff)
        if not isinstance(ts, datetime):
            return _refuse(f"AVAILABILITY_INVALID_TYPE:{name}", cutoff=cutoff)
        if not _is_aware(ts):
            return _refuse(f"AVAILABILITY_NAIVE:{name}", cutoff=cutoff)

    timestamps = [ts for _name, ts in items]

    # --- effective availability = maximum (reuse accepted D4 helper) ---
    combined = combined_effective_availability(*timestamps)
    if not combined.ok or combined.effective is None:
        return _refuse("AVAILABILITY_UNCOMPUTABLE", cutoff=cutoff,
                       effective=combined.effective)

    # --- cutoff comparison (inclusive; reuse accepted D4 helper) ---
    if not is_combined_available(cutoff, *timestamps):
        return _refuse("CUTOFF_BEFORE_EFFECTIVE_AVAILABILITY", cutoff=cutoff,
                       effective=combined.effective)

    return PitAvailabilityResult(
        ok=True,
        effective_availability=combined.effective,
        cutoff=cutoff,
        reasons=("AVAILABLE",),
    )


__all__ = ["PitAvailabilityResult", "check_valuation_pit_availability"]
