"""Trusted acquisition provenance for ``FinancialData`` (T364 / T366, F-4).

A ``FinancialData`` object carries a ``source`` label, but a label is a string
anyone can write. T365 demonstrated the consequence: a synthetic record with
fabricated quarters, a relabelled source and a *directly attached*
provider-shaped record reached ``SOLVED``, because the T364 registry answered
"was this object acquired?" from an attribute the caller controlled.

This module answers one question - **did this data come from an external
acquisition, and is it still exactly that data?** - and nothing else.

Issuance
--------
* :func:`claim` is called by the providers at the moment they hand back a
  record. It requires a :class:`ProviderCapability`, an opaque object only this
  module can construct (``ProviderCapability()`` raises). Ordinary callers
  therefore cannot mint production authority: they cannot construct an
  ``AcquisitionRecord`` (its constructor raises), and no public function grants
  the *provider* kind - :func:`record_synthetic` only ever records demo origin.
* A claim is **pending**: it says "a provider is about to hand this over", not
  "this is production data". It carries no data fingerprint yet.

Binding
-------
* :func:`finalize` (called at the end of the trusted data-preparation path) or
  the first :func:`acquisition_of` *seals* the claim: the record is bound to a
  canonical fingerprint of every valuation-relevant field (the T27 identity:
  market, quality, TTM, annual/quarterly statements, compositions,
  reconciliation).
* :func:`acquisition_of` re-derives that fingerprint on **every** call. A record
  whose data no longer matches is reported as unknown, so mutating data after it
  was sealed revokes authority, and attaching a genuine record to different data
  does not transfer it.
* A ``copy.deepcopy`` keeps the sealed record, so an *unchanged* copy keeps
  authority (a copy of the same data is the same data). Any change to the copy's
  values breaks the match.

Records are MAC'd with a process-local key, so a hand-built record - or one
decoded from JSON - cannot be made to verify.

Cache and JSON (F-4.2)
----------------------
Decoding is not acquiring. ``_data_from_jsonable`` produces an object with no
authority. A cache read re-acquires authority only when

* the decoded fingerprint is one this process genuinely acquired (an in-memory
  ledger of sealed fingerprints: a same-process round-trip of data we fetched),
  or
* the run is a frozen snapshot *and* the operator declared that snapshot trusted
  out of band (``UVE_TRUST_FROZEN_SNAPSHOT=1``). That declaration is a
  configuration-level trust anchor, not authentication: it says "these pinned
  bytes are mine", and it is never derived from the file's own contents.

A digest stored inside caller-writable cache data proves nothing about origin,
so nothing here reads one.

Threat boundary - stated honestly
---------------------------------
This stops records that are relabelled, fabricated, hand-built, decoded, copied
and mutated, or carried over to a different data object - the T363/T365 paths.

It does **not** stop code executing in this process that imports this module and
claims data it invented using its own capability. No Python-level mechanism can
distinguish library code from an attacker inside the same interpreter. The
boundary here is one auditable claim site in the providers plus cryptographic
data binding, not a sandbox.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import weakref
from dataclasses import dataclass
from typing import Any, Dict, Optional, Set, Tuple

#: The record came from an external acquisition (live fetch, or a re-read of
#: data this process acquired itself).
ACQUISITION_PROVIDER = "provider"
#: The record is a demo/synthetic fixture.
ACQUISITION_SYNTHETIC = "synthetic"
#: Nothing verifiable is known about where the object came from.
ACQUISITION_UNKNOWN = "unknown"

_KINDS = frozenset({ACQUISITION_PROVIDER, ACQUISITION_SYNTHETIC})

# Process-local MAC key and construction token. Neither is exported, so a record
# built anywhere else cannot carry a valid MAC even if every visible field is
# copied from a genuine one.
_KEY = secrets.token_bytes(32)
_MINT = object()

#: Bumped when the record layout or the meaning of the MAC changes.
RECORD_SCHEMA = "t366-acquisition-record-v2"


class ProviderCapability:
    """Opaque proof that the holder is the provider boundary.

    Constructing one requires the module-private mint token, so
    ``ProviderCapability()`` raises for every caller outside this module. The
    single instance is :data:`PROVIDER_CAPABILITY`, held by the providers.
    """

    __slots__ = ()

    def __init__(self, token: Any = None) -> None:
        if token is not _MINT:
            raise TypeError(
                "ProviderCapability is issued by data.acquisition; "
                "it cannot be constructed"
            )

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return "<provider capability>"


PROVIDER_CAPABILITY = ProviderCapability(_MINT)


def _record_payload(
    kind: str, provider: str, detail: str, fingerprint: str, pending: bool
) -> str:
    return "\x1f".join(
        [RECORD_SCHEMA, kind, provider, detail, fingerprint, "1" if pending else "0"]
    )


def _sign(payload: str) -> str:
    return hmac.new(_KEY, payload.encode("utf-8"), hashlib.sha256).hexdigest()


@dataclass(frozen=True, init=False)
class AcquisitionRecord:
    """An issued acquisition record. Never constructible from outside.

    ``kind`` says what the record is, ``data_fingerprint`` proves *which data* it
    is about, and ``mac`` proves this module issued it. ``pending`` is true only
    between a provider's claim and the first seal.
    """

    kind: str
    provider: str
    detail: str
    data_fingerprint: str
    mac: str
    pending: bool
    #: Canonical identity of the data this record was sealed to. A later check
    #: compares against it, so a changed value is detected even when the digest
    #: alone would not say *what* changed.
    identity_json: str = ""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        raise TypeError(
            "AcquisitionRecord cannot be constructed; authority is issued by "
            "data.acquisition through the provider boundary"
        )

    @property
    def is_production(self) -> bool:
        return self.kind == ACQUISITION_PROVIDER and not self.pending

    def as_dict(self) -> Dict[str, Any]:
        return {
            "schema": RECORD_SCHEMA,
            "kind": self.kind,
            "provider": self.provider,
            "detail": self.detail,
            "data_fingerprint": self.data_fingerprint,
            "mac": self.mac,
            "pending": self.pending,
        }

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        state = "pending" if self.pending else "sealed"
        return (
            f"<AcquisitionRecord {self.kind} {state} "
            f"provider={self.provider!r} fp={self.data_fingerprint[:12]!r}>"
        )


class UnknownAcquisition:
    """Effective answer for data with no verifiable authority."""

    kind = ACQUISITION_UNKNOWN
    provider = ""
    data_fingerprint = ""
    pending = False
    mac = ""
    is_production = False

    def __init__(self, detail: str = "") -> None:
        self.detail = detail

    def as_dict(self) -> Dict[str, Any]:
        return {
            "schema": RECORD_SCHEMA,
            "kind": ACQUISITION_UNKNOWN,
            "provider": "",
            "detail": self.detail,
            "data_fingerprint": "",
            "mac": "",
            "pending": False,
        }

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<unknown acquisition {self.detail!r}>"


def _build(
    *,
    kind: str,
    provider: str,
    detail: str,
    fingerprint: str,
    pending: bool,
    identity_json: str = "",
) -> AcquisitionRecord:
    record = object.__new__(AcquisitionRecord)
    object.__setattr__(record, "kind", kind)
    object.__setattr__(record, "provider", provider)
    object.__setattr__(record, "detail", detail)
    object.__setattr__(record, "data_fingerprint", fingerprint)
    object.__setattr__(record, "pending", pending)
    object.__setattr__(record, "identity_json", identity_json)
    object.__setattr__(
        record,
        "mac",
        _sign(_record_payload(kind, provider, detail, fingerprint, pending)),
    )
    return record


def is_authentic(record: Any) -> bool:
    """True only for a record this module issued (valid MAC, known kind)."""
    if type(record) is not AcquisitionRecord:
        return False
    kind = getattr(record, "kind", None)
    if kind not in _KINDS:
        return False
    try:
        expected = _sign(
            _record_payload(
                kind,
                getattr(record, "provider", ""),
                getattr(record, "detail", ""),
                getattr(record, "data_fingerprint", ""),
                getattr(record, "pending", False),
            )
        )
        return hmac.compare_digest(expected, getattr(record, "mac", ""))
    except Exception:  # noqa: BLE001 - a malformed record is simply not authentic
        return False


# ---------------------------------------------------------------------------
# canonical data fingerprint
# ---------------------------------------------------------------------------
#: Statement blocks whose values a valuation consumes.
_IDENTITY_BLOCKS = (
    "ttm",
    "annual_income",
    "quarterly_income",
    "annual_cashflow",
    "quarterly_cashflow",
    "annual_balance_sheet",
    "quarterly_balance_sheet",
)

#: Fields excluded from the bound identity.
#: * ``source_timestamp`` is the ingestion clock, not an input.
#: * ``field_provenance`` is ingestion bookkeeping that JSON does not round-trip
#:   identically; binding it made a legitimate same-process cache re-read fail
#:   the match while no consumed value had changed.
_IDENTITY_EXCLUDED = frozenset({"source_timestamp", "field_provenance"})

#: Flat attributes that are inputs in their own right.
_IDENTITY_SCALARS = ("ticker", "currency", "cik")


def _bound_fields(obj: Any) -> Any:
    """The bound projection of an object, or the value itself if it is not one."""
    if not hasattr(obj, "__dict__"):
        return obj
    return {
        name: value
        for name, value in vars(obj).items()
        if not name.startswith("_") and name not in _IDENTITY_EXCLUDED
    }


def data_identity(data: Any) -> Optional[str]:
    """Canonical JSON identity of the fields a valuation actually reads.

    Built here rather than reusing the T27 input identity: that one binds every
    field including ingestion bookkeeping, and it is also the fingerprint a
    *proof* is bound to. This module answers a narrower question - "is this still
    the data that was handed over?" - so the identity is the consumed values,
    canonicalised type-preservingly (non-finite floats and unsupported objects
    are rejected, never ``str()``-coerced). ``source`` is deliberately absent:
    the label is not evidence, and the record must not depend on it.
    """
    from analysis.valuation_input_identity import IdentityError, canonical_json

    try:
        payload: Dict[str, Any] = {}
        for name in _IDENTITY_SCALARS:
            if hasattr(data, name):
                payload[name] = getattr(data, name)
        for name in _IDENTITY_BLOCKS:
            value = getattr(data, name, None)
            if value is None:
                payload[name] = None
            elif isinstance(value, list):
                payload[name] = [
                    None if item is None else _bound_fields(item) for item in value
                ]
            else:
                payload[name] = _bound_fields(value)
        for name in ("market", "quality"):
            value = getattr(data, name, None)
            payload[name] = None if value is None else _bound_fields(value)
        return canonical_json(payload)
    except IdentityError:
        return None
    except Exception:  # noqa: BLE001 - unrepresentable data is unbound data
        return None


def _digest(identity_json: str) -> str:
    return hashlib.sha256(identity_json.encode("utf-8")).hexdigest()


def data_fingerprint(data: Any) -> Optional[str]:
    """Digest of :func:`data_identity`, or ``None`` for unrepresentable data."""
    identity_json = data_identity(data)
    return None if identity_json is None else _digest(identity_json)


# ---------------------------------------------------------------------------
# registry
# ---------------------------------------------------------------------------
# id() -> (weakref, record). The weakref stops a recycled id() from resurrecting
# a dead object's record. The record is also attached to the object, so a
# ``copy.deepcopy`` carries the sealed binding with it.
_REGISTRY: Dict[int, Tuple["weakref.ref[Any]", AcquisitionRecord]] = {}
#: Objects without weakref support (``SimpleNamespace`` fixtures) are held
#: strongly instead: a live strong reference makes ``id`` reuse impossible, so
#: the entry cannot be handed to a different object the way a stale weakref can.
_STRONG: Dict[int, Tuple[Any, AcquisitionRecord]] = {}
#: Fingerprints this process genuinely acquired (sealed from a provider claim).
_ACQUIRED: Set[str] = set()
_RECORD_ATTR = "_acquisition_record"


def _store(data: Any, record: AcquisitionRecord) -> None:
    def _cleanup(ref, key: int = id(data)) -> None:
        entry = _REGISTRY.get(key)
        if entry is not None and entry[0] is ref:
            _REGISTRY.pop(key, None)

    try:
        ref = weakref.ref(data, _cleanup)
    except TypeError:  # objects without ``__weakref__`` (test stubs)
        _STRONG[id(data)] = (data, record)
    else:
        _REGISTRY[id(data)] = (ref, record)
        _STRONG.pop(id(data), None)
    try:
        setattr(data, _RECORD_ATTR, record)
    except Exception:  # pragma: no cover - frozen/slotted objects
        pass


def _stored(data: Any) -> Optional[AcquisitionRecord]:
    strong = _STRONG.get(id(data))
    if strong is not None and strong[0] is data:
        return strong[1]
    entry = _REGISTRY.get(id(data))
    if entry is not None:
        ref, record = entry
        if ref() is data:
            return record
    attached = getattr(data, _RECORD_ATTR, None)
    if type(attached) is AcquisitionRecord:
        return attached
    return None


def _drop(data: Any) -> None:
    _REGISTRY.pop(id(data), None)
    _STRONG.pop(id(data), None)
    try:
        object.__delattr__(data, _RECORD_ATTR)
    except Exception:  # noqa: BLE001
        pass


# ---------------------------------------------------------------------------
# issuance
# ---------------------------------------------------------------------------
def claim(
    capability: Any,
    data: Any,
    *,
    provider: str,
    detail: str = "",
    synthetic: bool = False,
) -> Optional[AcquisitionRecord]:
    """Open an acquisition claim for ``data``. Providers only.

    Returns a *pending* record. Sealing (:func:`finalize` or the first
    :func:`acquisition_of`) binds it to the data's fingerprint; an unsealed claim
    carries no authority at all.
    """
    if type(capability) is not ProviderCapability or capability is not PROVIDER_CAPABILITY:
        raise PermissionError("acquisition claims require the provider capability")
    if data is None:
        return None
    record = _build(
        kind=ACQUISITION_SYNTHETIC if synthetic else ACQUISITION_PROVIDER,
        provider=str(provider or ""),
        detail=str(detail or ""),
        fingerprint="",
        pending=True,
    )
    _store(data, record)
    return record


def record_synthetic(
    data: Any, *, provider: str = "synthetic", detail: str = ""
) -> Optional[AcquisitionRecord]:
    """Record demo provenance. Public on purpose: it grants no production authority."""
    if data is None:
        return None
    record = _build(
        kind=ACQUISITION_SYNTHETIC,
        provider=str(provider or ""),
        detail=str(detail or ""),
        fingerprint="",
        pending=True,
    )
    _store(data, record)
    return record


def finalize(data: Any) -> Optional[AcquisitionRecord]:
    """Seal a pending claim against ``data`` as it is *now*.

    Called at the end of the trusted data-preparation path (after normalization
    and validation) and implicitly by the first :func:`acquisition_of`. Returns
    the sealed record, the existing sealed record, or ``None`` when there is
    nothing to seal.
    """
    stored = _stored(data)
    if stored is None or not is_authentic(stored):
        return None
    if not stored.pending:
        return stored
    identity_json = data_identity(data)
    if not identity_json:
        if stored.kind == ACQUISITION_SYNTHETIC:
            # Demo provenance carries no authority, so it does not need a
            # fingerprint to be worth recording.
            sealed = _build(
                kind=stored.kind, provider=stored.provider, detail=stored.detail,
                fingerprint="", pending=False, identity_json="",
            )
            _store(data, sealed)
            return sealed
        # Unrepresentable production data cannot be bound, so the claim is dropped
        # rather than sealed to a fingerprint nobody could recheck.
        _drop(data)
        return None
    fingerprint = _digest(identity_json)
    sealed = _build(
        kind=stored.kind,
        provider=stored.provider,
        detail=stored.detail,
        fingerprint=fingerprint,
        pending=False,
        identity_json=identity_json,
    )
    _store(data, sealed)
    if sealed.kind == ACQUISITION_PROVIDER:
        _ACQUIRED.add(fingerprint)
    return sealed


def acquisition_of(data: Any) -> Any:
    """The effective acquisition record for ``data``.

    Seals a pending claim, then re-derives the data fingerprint and compares it
    with the sealed one. Anything that does not verify comes back as an unknown
    record with a reason, and unknown never authorises production.
    """
    if data is None:
        return UnknownAcquisition("no data object")
    stored = _stored(data)
    if stored is None:
        return UnknownAcquisition("not acquired through a provider boundary")
    if not is_authentic(stored):
        return UnknownAcquisition("acquisition record failed authentication")
    if stored.pending:
        sealed = finalize(data)
        if sealed is None:
            return UnknownAcquisition("pending claim could not be sealed to this data")
        stored = sealed
    identity_json = data_identity(data)
    if not identity_json:
        return UnknownAcquisition("data cannot be canonicalised")
    if stored.kind == ACQUISITION_SYNTHETIC:
        # Demo origin is not authority, so it is reported as recorded even if the
        # fixture was rewritten afterwards: "this was a demo record" stays true,
        # and it can never authorise production either way.
        return stored
    # The record's own identity must hash to the fingerprint the MAC covers, so a
    # swapped ``identity_json`` cannot loosen the comparison below.
    if not hmac.compare_digest(stored.data_fingerprint, _digest(stored.identity_json)):
        return UnknownAcquisition("acquisition record identity failed its digest")
    if identity_json != stored.identity_json:
        return UnknownAcquisition(
            "data changed after acquisition (fingerprint mismatch)"
        )
    return stored


def is_production_acquisition(record: Any) -> bool:
    """True only for an authentic, sealed ``provider`` record."""
    if isinstance(record, dict):
        return verify_serialized(record) is None
    return (
        is_authentic(record)
        and record.kind == ACQUISITION_PROVIDER
        and not record.pending
    )


def verify_serialized(payload: Any) -> Optional[Tuple[str, str]]:
    """Validate a serialized record. Returns ``(code, detail)`` or ``None``.

    The MAC is process-local, so success proves "issued by this process's
    provider boundary"; a payload produced anywhere else simply fails.
    """
    if not isinstance(payload, dict):
        return ("ACQUISITION_EVIDENCE_MISSING", "no serialized acquisition record")
    if payload.get("schema") != RECORD_SCHEMA:
        return (
            "ACQUISITION_NOT_PRODUCTION",
            f"acquisition record schema {payload.get('schema')!r} is not "
            f"{RECORD_SCHEMA!r}",
        )
    kind = payload.get("kind")
    if kind != ACQUISITION_PROVIDER:
        return (
            "ACQUISITION_NOT_PRODUCTION",
            f"acquisition kind is {kind!r}, not {ACQUISITION_PROVIDER!r}",
        )
    if payload.get("pending") is not False:
        return (
            "ACQUISITION_NOT_PRODUCTION",
            "acquisition record is still pending (never sealed to its data)",
        )
    fingerprint = payload.get("data_fingerprint")
    if not isinstance(fingerprint, str) or not fingerprint:
        return (
            "ACQUISITION_EVIDENCE_MISSING",
            "serialized acquisition record carries no data fingerprint",
        )
    expected = _sign(
        _record_payload(
            str(kind),
            str(payload.get("provider") or ""),
            str(payload.get("detail") or ""),
            fingerprint,
            False,
        )
    )
    mac = payload.get("mac")
    if not isinstance(mac, str) or not hmac.compare_digest(expected, mac):
        return (
            "ACQUISITION_NOT_PRODUCTION",
            "serialized acquisition record is not authentic (MAC mismatch)",
        )
    return None


def is_trusted_fingerprint(fingerprint: Any) -> bool:
    """True when this process acquired data with exactly this fingerprint."""
    return isinstance(fingerprint, str) and fingerprint in _ACQUIRED


def adopt_roundtrip(
    data: Any, *, provider: str, detail: str = "process-roundtrip"
) -> Optional[AcquisitionRecord]:
    """Re-establish authority for a decode of data this process acquired.

    Only the exact fingerprint is honoured, so a modified cache payload gains
    nothing: it is not the object we fetched.
    """
    identity_json = data_identity(data)
    if not identity_json:
        return None
    fingerprint = _digest(identity_json)
    if fingerprint not in _ACQUIRED:
        return None
    sealed = _build(
        kind=ACQUISITION_PROVIDER,
        provider=str(provider or ""),
        detail=str(detail or "process-roundtrip"),
        fingerprint=fingerprint,
        pending=False,
        identity_json=identity_json,
    )
    _store(data, sealed)
    return sealed


def adopt_declared_snapshot(
    data: Any, *, provider: str, detail: str = "operator-declared snapshot"
) -> Optional[AcquisitionRecord]:
    """Seal data the operator declared trusted out of band (frozen snapshots).

    Authority comes from configuration, never from the file: the caller decided
    that this snapshot is theirs. It is not authentication and is documented as
    such.
    """
    identity_json = data_identity(data)
    if not identity_json:
        return None
    fingerprint = _digest(identity_json)
    sealed = _build(
        kind=ACQUISITION_PROVIDER,
        provider=str(provider or ""),
        detail=str(detail or "operator-declared snapshot"),
        fingerprint=fingerprint,
        pending=False,
        identity_json=identity_json,
    )
    _store(data, sealed)
    _ACQUIRED.add(fingerprint)
    return sealed


def describe(record: Any) -> str:
    """Short human-readable form for notes and audit lines."""
    if isinstance(record, dict):
        return str(record.get("detail") or record.get("kind") or "unknown")
    parts = [str(getattr(record, "kind", ACQUISITION_UNKNOWN) or ACQUISITION_UNKNOWN)]
    provider = str(getattr(record, "provider", "") or "")
    detail = str(getattr(record, "detail", "") or "")
    if provider:
        parts.append(provider)
    if detail:
        parts.append(detail)
    return " / ".join(parts)


__all__ = [
    "ACQUISITION_PROVIDER",
    "ACQUISITION_SYNTHETIC",
    "ACQUISITION_UNKNOWN",
    "AcquisitionRecord",
    "PROVIDER_CAPABILITY",
    "ProviderCapability",
    "RECORD_SCHEMA",
    "UnknownAcquisition",
    "acquisition_of",
    "adopt_declared_snapshot",
    "adopt_roundtrip",
    "claim",
    "data_fingerprint",
    "data_identity",
    "describe",
    "finalize",
    "is_authentic",
    "is_production_acquisition",
    "is_trusted_fingerprint",
    "record_synthetic",
    "verify_serialized",
]
