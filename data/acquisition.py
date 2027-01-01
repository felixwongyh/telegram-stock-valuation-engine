"""Trusted acquisition provenance for ``FinancialData`` (T364 / F-4).

A ``FinancialData`` object carries a ``source`` label, but a label is a string
anyone can write: T363 showed that synthetic fixtures with the label cleared,
four fabricated quarterly rows, a rebuilt TTM and a rebuilt share count reached
``SOLVED``. Every clause was satisfied *by the data*, because the data had been
rewritten to look production-shaped. Nothing in the record could answer the one
question that matters: **did this object come from an external acquisition?**

This module is that answer, and nothing more:

* a provider, at the moment it hands back a record it fetched (or read from its
  own cache) or built from a demo fixture, calls :func:`register_acquisition`;
* every other consumer asks :func:`acquisition_of`, which returns
  ``"unknown"`` for anything that was not registered - a caller-built record, or
  a fixture that was relabelled.

Production authority is decided by *the acquisition boundary the providers own*,
never by ``source``, ``ticker``, a snapshot id, a ``period_end`` or a serialized
boolean.

Why a copy keeps its record
---------------------------
The registry is keyed by object identity, and the record is also attached to the
object so a ``copy.deepcopy`` carries it. A copy of a provider record *is the
provider's data*: refusing it would punish every legitimate caller that copies a
record to mutate a field (the pipeline snapshots inputs, the scenario analysis
copies them) while giving an attacker nothing - anyone holding a genuine record
can use it directly. What must not survive a copy is a *synthetic* origin: that
record says ``synthetic`` and stays refused however it is copied or relabelled.

Threat model - read this before trusting the registry
-----------------------------------------------------
What this protects against:

* records relabelled after acquisition (``source`` flipped to Yahoo);
* records copied, pickled round-tripped, or rebuilt by a caller;
* fixtures whose rows were fabricated to look production-shaped;
* synthetic data passed through the fallback path.

What it does **not** protect against: code running *inside* the process with the
ability to call :func:`register_acquisition` itself (or to assign the record
attribute - see the note on copies above). There is no private Python
sentinel that a determined in-process attacker cannot reach, and this module does
not pretend otherwise. The registry moves "who may claim production provenance"
from a string field to a single, auditable call site in the providers, which is
the narrowest boundary the existing architecture supports.

Consequence, and the policy T364 adopts: a ``FinancialData`` the registry does
not know cannot reach production ``SOLVED``. Callers that want to value their own
data get ``APPROXIMATE``/refusal - the same answer a demo fixture gets. That is
deliberate: an unverifiable acquisition is not an acquisition.
"""

from __future__ import annotations

import weakref
from dataclasses import dataclass
from typing import Any, Dict, Optional, Tuple

#: The record came from an external acquisition (live fetch, or the provider's
#: own on-disk cache of one).
ACQUISITION_PROVIDER = "provider"
#: The record is a demo/synthetic fixture.
ACQUISITION_SYNTHETIC = "synthetic"
#: Nothing is known about where the object came from.
ACQUISITION_UNKNOWN = "unknown"

_KINDS = frozenset({ACQUISITION_PROVIDER, ACQUISITION_SYNTHETIC})


@dataclass(frozen=True)
class AcquisitionRecord:
    """What is known about how an object was acquired.

    ``kind`` is the only authority-bearing field: it says whether an external
    acquisition happened. ``provider``/``detail`` are for audit only - they must
    never be the *reason* a record qualifies, because they are free text chosen
    by the caller of :func:`register_acquisition`.
    """

    kind: str = ACQUISITION_UNKNOWN
    provider: str = ""
    detail: str = ""

    @property
    def is_production(self) -> bool:
        return self.kind == ACQUISITION_PROVIDER

    def as_dict(self) -> Dict[str, str]:
        return {"kind": self.kind, "provider": self.provider, "detail": self.detail}


# id() -> (weakref, record). The weakref is kept so a recycled id() cannot
# resurrect a stale record: the ref must still point at the object we were asked
# about. A strong reference would leak every record the process ever acquired and
# would make ``id`` reuse invisible.
_REGISTRY: Dict[int, Tuple["weakref.ref[Any]", AcquisitionRecord]] = {}
_UNKNOWN = AcquisitionRecord()


def register_acquisition(
    data: Any,
    *,
    kind: str,
    provider: str,
    detail: str = "",
) -> Optional[AcquisitionRecord]:
    """Record how ``data`` was acquired. Called from the providers only.

    Returns the record, or ``None`` when the object cannot be tracked (no weak
    reference support) - in which case the object stays ``unknown`` and therefore
    cannot authorise a production solve. Failing closed is the correct answer for
    an object we cannot track; raising would turn a data-shape problem into a
    crash inside a provider.
    """
    if kind not in _KINDS:
        raise ValueError(f"unknown acquisition kind {kind!r}")

    def _cleanup(ref, key: int = id(data)) -> None:
        entry = _REGISTRY.get(key)
        if entry is not None and entry[0] is ref:
            _REGISTRY.pop(key, None)

    try:
        ref = weakref.ref(data, _cleanup)
    except TypeError:  # pragma: no cover - FinancialData is weak-referenceable
        return None
    record = AcquisitionRecord(kind=kind, provider=provider, detail=detail)
    _REGISTRY[id(data)] = (ref, record)
    # Attached as well so ``copy.deepcopy`` carries it; see the module docstring
    # for why a copy of a provider record is still a provider record.
    try:
        setattr(data, "_acquisition_record", record)
    except Exception:  # pragma: no cover - frozen/slotted objects
        return record
    return record


def acquisition_of(data: Any) -> AcquisitionRecord:
    """The acquisition record for ``data``, or an ``unknown`` record."""
    if data is None:
        return _UNKNOWN
    entry = _REGISTRY.get(id(data))
    if entry is not None:
        ref, record = entry
        if ref() is data:
            return record
        # id() was recycled: the registry entry belongs to a dead object, so fall
        # through and let the attached record (if any) answer for this one.
    attached = getattr(data, "_acquisition_record", None)
    if isinstance(attached, AcquisitionRecord):
        return attached
    return _UNKNOWN


def is_production_acquisition(record: Any) -> bool:
    """True only for a ``provider`` record.

    Accepts an :class:`AcquisitionRecord` or the serialized dict form so the
    final qualification gate can apply the same rule to evidence it reads back.
    """
    kind = getattr(record, "kind", None)
    if kind is None and isinstance(record, dict):
        kind = record.get("kind")
    return kind == ACQUISITION_PROVIDER


def describe(record: Any) -> str:
    """Short human-readable form for notes and audit lines."""
    if isinstance(record, dict):
        record = AcquisitionRecord(
            kind=str(record.get("kind") or ACQUISITION_UNKNOWN),
            provider=str(record.get("provider") or ""),
            detail=str(record.get("detail") or ""),
        )
    if not isinstance(record, AcquisitionRecord):
        return str(record)
    parts = [record.kind or ACQUISITION_UNKNOWN]
    if record.provider:
        parts.append(record.provider)
    if record.detail:
        parts.append(record.detail)
    return " / ".join(parts)


__all__ = [
    "ACQUISITION_PROVIDER",
    "ACQUISITION_SYNTHETIC",
    "ACQUISITION_UNKNOWN",
    "AcquisitionRecord",
    "acquisition_of",
    "describe",
    "is_production_acquisition",
    "register_acquisition",
]
