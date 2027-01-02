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
Nothing in **this** module can open a production claim. Issuance lives in
``data._provider_authority``, a private module imported only by
``data.providers`` (see its docstring for the threat model). ``data.acquisition``
still exposes only things that cannot mint authority: reading a record
(:func:`acquisition_of`), sealing an existing claim (:func:`finalize`), demo
origin (:func:`record_synthetic`) and the operator-declared snapshot path
(:func:`adopt_declared_snapshot`, which enforces the operator decision itself).

* A claim is **pending**: it says "a provider is about to hand this over", not
  "this is production data". It carries no data fingerprint yet.

Binding
-------
* :func:`finalize` (called at the end of the trusted data-preparation path) or
  the first :func:`acquisition_of` *seals* the claim: the record is bound to a
  canonical fingerprint of every valuation-relevant field - statements
  (including their per-field provenance), market, quality, TTM, compositions,
  reconciliation - **and** to a second fingerprint of the qualification facts
  (the four-quarter window, the consumed TTM figures and the share count) that
  the final gate re-derives from the evidence it validates.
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

It does **not** stop arbitrary code executing in this process with unrestricted
import rights: such code can import ``data._provider_authority`` and claim data
it invented, exactly as it could import this module before. No Python-level
mechanism can distinguish library code from an attacker inside the same
interpreter. What this does guarantee is that the *ordinary* application surface -
the names ``data.acquisition`` exports - offers no way to mint production
authority, so a bypass has to reach into a private module and is visible as such
in review. The boundary is one auditable claim site in the providers plus
cryptographic data binding, not a sandbox.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import threading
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

# Process-local MAC key. Not exported, so a record built outside this module
# cannot carry a valid MAC even if every visible field is copied from a genuine
# one.
_KEY = secrets.token_bytes(32)

#: Bumped when the record layout or the meaning of the MAC changes (v4 / T370:
#: pending claims carry a sealing ticket; the facts projection covers every field
#: TTM construction consumes).
RECORD_SCHEMA = "t370-acquisition-record-v4"

#: Schema of the qualification-facts projection the record binds (T367-5, widened
#: in T370 to every field TTM construction consumes).
QUALIFICATION_FACTS_SCHEMA = "t370-qualification-facts-v2"


#: Operator declaration that a frozen snapshot directory is theirs (T367-2).
#: A configuration trust anchor, never derived from cache contents.
TRUSTED_SNAPSHOT_ENV = "UVE_TRUST_FROZEN_SNAPSHOT"
#: Reuse-over-TTL switch that makes a pinned snapshot readable at all.
FREEZE_ENV = "UVE_FREEZE_CACHE"


def _record_payload(
    kind: str,
    provider: str,
    detail: str,
    fingerprint: str,
    pending: bool,
    facts_fingerprint: str = "",
) -> str:
    return "\x1f".join(
        [
            RECORD_SCHEMA,
            kind,
            provider,
            detail,
            fingerprint,
            facts_fingerprint,
            "1" if pending else "0",
        ]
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
    #: Canonical projection of the qualification facts (four-quarter window,
    #: consumed TTM figures, share count) this record was sealed to. The final
    #: gate re-derives the digest from the evidence it validates, so a record
    #: from dataset A cannot authorise evidence from dataset B (T367-5).
    facts_json: str = ""
    facts_fingerprint: str = ""
    #: One-shot routing token for a *pending* claim. ``finalize`` only seals a
    #: pending claim whose ticket this process registered for **that** object,
    #: so a fabricated or copied pending record cannot be turned into authority
    #: (T370). Deliberately outside the MAC payload: it authorises sealing, not
    #: the sealed record.
    ticket: str = ""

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
            "facts_fingerprint": self.facts_fingerprint,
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
    facts_fingerprint = ""
    facts_json = ""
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
            "facts_fingerprint": "",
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
    facts_json: str = "",
    facts_fingerprint: str = "",
    ticket: str = "",
) -> AcquisitionRecord:
    record = object.__new__(AcquisitionRecord)
    object.__setattr__(record, "kind", kind)
    object.__setattr__(record, "provider", provider)
    object.__setattr__(record, "detail", detail)
    object.__setattr__(record, "data_fingerprint", fingerprint)
    object.__setattr__(record, "pending", pending)
    object.__setattr__(record, "identity_json", identity_json)
    object.__setattr__(record, "facts_json", facts_json)
    object.__setattr__(record, "facts_fingerprint", facts_fingerprint)
    object.__setattr__(record, "ticket", ticket)
    object.__setattr__(
        record,
        "mac",
        _sign(
            _record_payload(
                kind, provider, detail, fingerprint, pending, facts_fingerprint
            )
        ),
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
                getattr(record, "facts_fingerprint", ""),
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

#: Fields excluded from the bound identity - audited, not assumed (T367-3).
#:
#: * ``source_timestamp`` is the ingestion clock: nothing reads it to value or to
#:   qualify a company, and binding it made two identical snapshots hash apart.
#:
#: ``field_provenance`` is deliberately **not** here. It is consumed by
#: ``ttm_construction_provenance()``, ``check_production_ttm()`` and
#: ``gate_field()``, so clearing it can turn an annual-only figure into a
#: "four-quarter" claim; a record that does not cover it would authorise that
#: rewrite. It is bound through a normalised scalar projection
#: (:func:`_provenance_projection`) that is identical for dataclasses and for
#: their JSON-decoded dicts, so a cache round-trip still matches.
_IDENTITY_EXCLUDED = frozenset({"source_timestamp"})

#: Flat attributes that are inputs in their own right.
_IDENTITY_SCALARS = ("ticker", "currency", "cik")

#: Scalar attributes of a ``FieldProvenance`` that are part of the identity.
#: Every one of them is read by a consumer (tier/origin gates, drift checks,
#: audit rows), so the whole record is bound rather than a hand-picked subset.
_PROVENANCE_FIELDS = (
    "availability",
    "origin_type",
    "source_provider",
    "source_field",
    "source_period",
    "snapshot_id",
    "derivation_method",
    "input_fields",
    "source_fields",
    "algorithm_version",
    "input_hash",
    "output_value",
    "generated_at",
)

#: Provenance fields that record *when* a derivation ran rather than what it
#: produced. They stay in the record's identity (a fingerprint change would move
#: every declared-snapshot decision), but the seal comparison ignores them
#: (T372): otherwise re-deriving the same inputs from the same snapshot looks
#: like a mutation, and whether a legitimate record sealed depended on whether
#: the wall clock had ticked between the two runs.
_CLOCK_FIELDS = frozenset({"generated_at"})


def _enum_value(value: Any) -> Any:
    return getattr(value, "value", value)


def _provenance_entry(entry: Any, *, bind_clock: bool = True) -> Dict[str, Any]:
    """Normalised scalar view of one ``FieldProvenance`` (or its decoded dict).

    Raises :class:`ValueError` for an unsupported entry: an ambiguous provenance
    record cannot be bound, and unbound data never carries authority.
    """
    if entry is None:
        return {}
    if isinstance(entry, dict):
        source = entry
    elif hasattr(entry, "__dict__") or hasattr(type(entry), "__dataclass_fields__"):
        source = {name: getattr(entry, name, None) for name in _PROVENANCE_FIELDS}
    else:
        raise ValueError(f"unsupported field provenance {type(entry).__name__}")
    out: Dict[str, Any] = {}
    for name in _PROVENANCE_FIELDS:
        if name not in source:
            continue
        if not bind_clock and name in _CLOCK_FIELDS:
            continue
        value = source[name]
        if isinstance(value, (list, tuple)):
            out[name] = [str(_enum_value(item)) for item in value]
        elif value is None:
            out[name] = None
        elif isinstance(value, (int, float, bool)):
            out[name] = value
        else:
            out[name] = str(_enum_value(value))
    return out


def _provenance_projection(
    stmt: Any, *, bind_clock: bool = True
) -> Optional[Dict[str, Any]]:
    prov = getattr(stmt, "field_provenance", None)
    if prov is None:
        return None
    if not isinstance(prov, dict):
        raise ValueError("unsupported field_provenance container")
    return {
        str(name): _provenance_entry(entry, bind_clock=bind_clock)
        for name, entry in prov.items()
    }


def _bound_fields(obj: Any, *, bind_clock: bool = True) -> Any:
    """The bound projection of an object, or the value itself if it is not one."""
    if not hasattr(obj, "__dict__"):
        return obj
    fields = {
        name: value
        for name, value in vars(obj).items()
        if not name.startswith("_") and name not in _IDENTITY_EXCLUDED
    }
    if "field_provenance" in fields:
        fields["field_provenance"] = _provenance_projection(obj, bind_clock=bind_clock)
    return fields


def data_identity(data: Any, *, bind_clock: bool = True) -> Optional[str]:
    """Canonical JSON identity of the fields a valuation actually reads.

    Built here rather than reusing the T27 input identity: that one binds every
    field including ingestion bookkeeping, and it is also the fingerprint a
    *proof* is bound to. This module answers a narrower question - "is this still
    the data that was handed over?" - so the identity is the consumed values,
    canonicalised type-preservingly (non-finite floats and unsupported objects
    are rejected, never ``str()``-coerced). ``source`` is deliberately absent:
    the label is not evidence, and the record must not depend on it.

    ``bind_clock=False`` masks the derivation timestamps (:data:`_CLOCK_FIELDS`).
    The record is always built with them bound; the seal comparison is not, so
    an unchanged record matches however long the preparation took (T372).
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
                    None if item is None else _bound_fields(item, bind_clock=bind_clock)
                    for item in value
                ]
            else:
                payload[name] = _bound_fields(value, bind_clock=bind_clock)
        for name in ("market", "quality"):
            value = getattr(data, name, None)
            payload[name] = (
                None if value is None else _bound_fields(value, bind_clock=bind_clock)
            )
        return canonical_json(payload)
    except IdentityError:
        return None
    except ValueError:
        # An ambiguous provenance/value projection cannot be bound.
        return None
    except Exception:  # noqa: BLE001 - unrepresentable data is unbound data
        return None


def _digest(identity_json: str) -> str:
    return hashlib.sha256(identity_json.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# qualification facts (T367-5, widened by T370 / F-4.1)
# ---------------------------------------------------------------------------
#: Derived (not summed) TTM values the valuation path consumes.
FACTS_TTM_ONLY_FIELDS = ("eps",)


def _facts_fields() -> Tuple[str, ...]:
    """The values the projection binds: exactly what a TTM is built from."""
    from data.ttm_integrity import TTM_SUMMED_FIELDS

    return TTM_SUMMED_FIELDS


def _norm_number(value: Any) -> Any:
    """Numbers are bound as floats so int/float spellings cannot split a record.

    The seal reads ``ttm.shares_outstanding`` (an ``int`` for many fixtures) while
    the evidence carries the consumed share count (a ``float``). The identity
    digest is type-tagged, so without normalisation the two sides of the same
    fact would hash apart and every genuine record would be refused.
    """
    if isinstance(value, bool) or value is None:
        return value
    if isinstance(value, int):
        return float(value)
    return value


def project_facts(
    *,
    rows: Any,
    reported: Any,
    shares: Any,
    window_end: Any = None,
) -> Dict[str, Any]:
    """Canonical qualification-facts projection from raw inputs.

    This is the single definition of "the facts a record is sealed to". It takes
    only plain values, so the *gate* can rebuild it from the evidence it is
    validating instead of trusting a serialized projection (T370), and
    :func:`qualification_facts` builds it from the statements through the same
    TTM helper the model uses - the two sides cannot drift.

    Coverage: every field ``FinancialNormalizer.compute_ttm_from_quarters`` sums
    (revenue, gross profit, operating income, EBIT, EBITDA, net income, D&A,
    capex, operating cash flow, free cash flow, change in NWC, interest, tax,
    stock compensation), the derived EPS, each window row's ``period_end`` and
    ``period_type``, the audited window end, and the share count. Missing values
    stay ``None`` - a missing state is a fact and is bound as one.
    """
    fields = _facts_fields()
    ttm_values: Dict[str, Any] = {}
    if isinstance(reported, dict):
        for name in (*fields, *FACTS_TTM_ONLY_FIELDS):
            if name in reported:
                ttm_values[name] = _norm_number(reported.get(name))
    quarters = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        values = row.get("values") or {}
        quarters.append(
            {
                "period_end": str(row.get("period_end") or ""),
                "period_type": row.get("period_type"),
                "values": {
                    name: _norm_number(values.get(name)) for name in fields
                },
            }
        )
    return {
        "schema": QUALIFICATION_FACTS_SCHEMA,
        "window_end": window_end,
        "quarters": quarters,
        "ttm": ttm_values,
        "shares": _norm_number(shares),
    }


def qualification_facts(data: Any) -> Dict[str, Any]:
    """Canonical projection of the facts SOLVED eligibility is decided on.

    The four-quarter window, the consumed TTM figures and the share count - the
    exact inputs the final gate re-derives from serialized evidence. Binding
    their digest means a record issued for one dataset cannot authorise evidence
    about another (T367-5). The projection is derived from the statements through
    the same helper the model uses, so the two sides cannot drift.

    Missing pieces stay ``None``/empty: the projection is still canonical, and
    the gate refuses a record whose facts do not match the evidence it carries.
    """
    from data.ttm_integrity import verify_ttm_against_quarters

    ttm = getattr(data, "ttm", None)
    if ttm is None:
        return project_facts(rows=[], reported={}, shares=None)
    try:
        recompute = verify_ttm_against_quarters(data, ttm)
    except Exception:  # noqa: BLE001 - unverifiable facts project as empty
        return project_facts(rows=[], reported={}, shares=None)
    return project_facts(
        rows=recompute.get("rows") or [],
        reported=recompute.get("reported") or {},
        shares=getattr(ttm, "shares_outstanding", None),
        window_end=recompute.get("window_end"),
    )


def _facts_json_and_digest(projection: Any) -> Tuple[str, str]:
    """Plain-JSON text of the projection plus its canonical digest.

    The text travels in the record (and ends up in the evidence, where the gate
    re-hashes it), so it must be the *plain* projection, not the type-tagged
    canonical form: a reader has to be able to hash what it carried.
    """
    import json

    try:
        text = json.dumps(projection, sort_keys=True, separators=(",", ":"), allow_nan=False)
    except Exception:  # noqa: BLE001 - unrepresentable facts cannot be bound
        return "", ""
    digest = facts_fingerprint(projection) or ""
    return text, digest


def facts_fingerprint(facts: Any) -> Optional[str]:
    """Digest of a qualification-facts projection, or ``None`` if unrepresentable.

    Deliberately public: the final gate must recompute it from the evidence it
    is validating, and a helper that could only be called from here could not do
    that. Computing a digest grants nothing - the MAC over the record is what
    binds it.
    """
    from analysis.valuation_input_identity import IdentityError, canonical_json

    if not isinstance(facts, dict):
        return None
    try:
        return _digest(canonical_json(facts))
    except IdentityError:
        return None
    except Exception:  # noqa: BLE001 - unrepresentable facts are unbound facts
        return None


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


#: Tickets for the pending claims this process issued, keyed by ``id(data)``:
#: ``(owner, ticket, identity_at_claim, snapshot_at_claim)``.
#:
#: * ``owner`` pins the object, so its id cannot be reused while a claim is open.
#: * ``ticket`` is the one-shot token ``finalize`` requires (T370).
#: * ``identity_at_claim`` is what the provider handed over.
#: * ``snapshot_at_claim`` is a deep copy of that object, used to prove that any
#:   later change is exactly the canonical preparation and nothing else (T372).
#:
#: ``finalize`` consumes the owner's entry: one claim, one seal.
_PENDING_TICKETS: Dict[int, "tuple[Any, str, Optional[str], Optional[Any]]"] = {}

#: Re-entrancy guard for the trusted preparation. Per-thread, because the
#: provider is awaited on worker threads (``asyncio.to_thread``) and two
#: valuations may seal at the same time: a process-wide flag would make one
#: thread's preparation look like recursion in the other.
_PREPARING = threading.local()


def _drop(data: Any) -> None:
    _REGISTRY.pop(id(data), None)
    _STRONG.pop(id(data), None)
    _PENDING_TICKETS.pop(id(data), None)
    try:
        object.__delattr__(data, _RECORD_ATTR)
    except Exception:  # noqa: BLE001
        pass


# ---------------------------------------------------------------------------
# trusted preparation (T372)
# ---------------------------------------------------------------------------
def _snapshot(data: Any) -> Optional[Any]:
    """A deep copy of the object as the provider handed it over, or ``None``.

    ``None`` means "no snapshot": the claim then only seals data that is still
    byte-identical to what was claimed, which is the fail-closed default for
    objects that cannot be copied.
    """
    import copy

    try:
        return copy.deepcopy(data)
    except Exception:  # noqa: BLE001 - an uncopyable object simply has no snapshot
        return None


def _prepared_identity(snapshot: Any) -> Optional[str]:
    """Identity of the *canonical preparation* of the provider's snapshot.

    This is the only transformation ``finalize`` accepts between claim and seal.
    It runs the same two steps the application runs (``normalize_all`` then
    ``validate``), on the provider's own copy - the caller cannot supply the
    input, so it cannot steer the outcome. Anything the preparation does not
    produce is a mutation the provider never vouched for.

    The identity is compared with the derivation clock masked, so the answer
    depends on the values and not on when they were recomputed (T372).
    """
    import copy

    if snapshot is None or getattr(_PREPARING, "active", False):
        return None
    _PREPARING.active = True
    try:
        from data.normalizer import FinancialNormalizer
        from data.validator import DataValidator

        prepared = DataValidator.validate(
            FinancialNormalizer.normalize_all(copy.deepcopy(snapshot))
        )
        return data_identity(prepared, bind_clock=False)
    except Exception:  # noqa: BLE001 - an unprovable preparation is a refusal
        return None
    finally:
        _PREPARING.active = False


# ---------------------------------------------------------------------------
# issuance
# ---------------------------------------------------------------------------
def _issue_pending(
    data: Any,
    *,
    provider: str,
    detail: str = "",
    kind: str = ACQUISITION_PROVIDER,
    capability: Any = None,
) -> Optional[AcquisitionRecord]:
    """Open a *pending* claim. The issuance point, and the only one.

    T370 / F-4.1: this function is absent from the module's public surface (no
    ``__all__`` entry, private name) **and** it refuses to run without the
    issuer capability, which only ``data._provider_authority`` holds. The check
    lives here - where a claim comes into existence - rather than in a
    caller-facing wrapper, so deleting the wrapper cannot open a second door.

    Removing the public function is not, on its own, the guarantee: ``finalize``
    also refuses to seal a pending claim whose ticket this process did not
    register for that exact object (see ``_PENDING_TICKETS``).
    """
    from data._provider_authority import is_issuer

    if not is_issuer(capability):
        raise PermissionError(
            "production acquisition claims are issued by the provider seam "
            "(data._provider_authority); ordinary callers cannot open one"
        )
    if data is None:
        return None
    if kind not in _KINDS:
        raise ValueError(f"unknown acquisition kind {kind!r}")
    # Every claimed record carries a complete provenance sidecar, so a cache
    # round trip (which backfills un-stamped fields) cannot change the identity
    # the record is bound to (T367-3 / T368).
    from data.provenance import backfill_legacy_provenance

    backfill_legacy_provenance(data)
    ticket = secrets.token_hex(16)
    # Clock-masked on purpose: the seal compares values, not the time the
    # derivation ran (T372). The record's own fingerprint stays fully bound.
    claimed_identity = data_identity(data, bind_clock=False)
    # T372: keep the provider's own copy. `finalize` accepts a change to the data
    # only if it is exactly the canonical preparation of *this* snapshot.
    claimed_snapshot = _snapshot(data)
    record = _build(
        kind=kind,
        provider=str(provider or ""),
        detail=str(detail or ""),
        fingerprint="",
        pending=True,
        ticket=ticket,
    )
    # The owner is held strongly, so its id cannot be recycled while the claim
    # is pending - a stale entry can never be inherited by a later object.
    _PENDING_TICKETS[id(data)] = (data, ticket, claimed_identity, claimed_snapshot)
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


def finalize(data: Any, *, facts: Optional[Dict[str, Any]] = None) -> Optional[AcquisitionRecord]:
    """Seal a pending claim against ``data`` as it is *now*.

    Called at the end of the trusted data-preparation path (after normalization
    and validation) and implicitly by the first :func:`acquisition_of`. Returns
    the sealed record, the existing sealed record, or ``None`` when there is
    nothing to seal.

    ``facts`` overrides the qualification-facts projection. Only the provider
    seam uses it, for fixtures whose records outlive their data; a production
    seal always derives the projection from the data itself.
    """
    stored = _stored(data)
    if stored is None or not is_authentic(stored):
        return None
    if not stored.pending:
        return stored
    if stored.kind == ACQUISITION_PROVIDER:
        # T370 / F-4.1: a pending production claim may only be sealed by the
        # process that issued it, for the object it was issued for. A caller who
        # builds - or copies - a pending record gets nothing: the ticket is
        # unknown here, so the claim is dropped rather than sealed.
        ticket = getattr(stored, "ticket", "") or ""
        if not ticket:
            _drop(data)
            return None
        entry = _PENDING_TICKETS.get(id(data))
        owner = id(data) if entry is not None and entry[0] is data else None
        if owner is None:
            # The claim may have travelled with a *copy* of the data (deepcopy
            # keeps the record attribute). Find the issuance that matches the
            # ticket; the identity check below decides whether the copy really
            # is the same data.
            owner = next(
                (
                    key
                    for key, (_, issued_ticket, _c, _s) in _PENDING_TICKETS.items()
                    if issued_ticket == ticket
                ),
                None,
            )
        if owner is None:
            _drop(data)
            return None
        _, _, claimed_identity, claimed_snapshot = _PENDING_TICKETS[owner]
        # T372: the same rule for the owner and for a copy. The data may be
        # exactly what the provider handed over, or exactly the canonical
        # preparation of it - nothing else. The provider vouched for the first;
        # the repository's own normalise-then-validate path produces the second
        # from a snapshot the caller cannot supply.
        current_identity = data_identity(data, bind_clock=False)
        if current_identity is None:
            _drop(data)
            return None
        if current_identity != claimed_identity:
            if _prepared_identity(claimed_snapshot) != current_identity:
                # Changed in a way the provider never vouched for: no seal, no
                # authority. This is the T371 owner-mutation bypass.
                _drop(data)
                return None
        if owner == id(data):
            # One claim, one seal for the object it was issued to.
            _PENDING_TICKETS.pop(owner, None)
        # A copy does not consume the ticket: it must not be able to spend the
        # authority of the object it was copied from (T364 keeps the copy's
        # acquisition, not the original's).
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
    projection = facts if facts is not None else qualification_facts(data)
    facts_json, facts_digest = _facts_json_and_digest(projection)
    sealed = _build(
        kind=stored.kind,
        provider=stored.provider,
        detail=stored.detail,
        fingerprint=fingerprint,
        pending=False,
        identity_json=identity_json,
        facts_json=facts_json,
        facts_fingerprint=facts_digest,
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
    facts_fingerprint_value = payload.get("facts_fingerprint")
    if not isinstance(facts_fingerprint_value, str) or not facts_fingerprint_value:
        return (
            "ACQUISITION_FACTS_MISSING",
            "serialized acquisition record binds no qualification facts; it "
            "cannot authorise the evidence it travels with",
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
            facts_fingerprint_value,
        )
    )
    mac = payload.get("mac")
    if not isinstance(mac, str) or not hmac.compare_digest(expected, mac):
        return (
            "ACQUISITION_NOT_PRODUCTION",
            "serialized acquisition record is not authentic (MAC mismatch)",
        )
    return None


def operator_snapshot_trusted() -> bool:
    """True only when the operator declared a frozen snapshot theirs (T367-2).

    The decision is configuration: a pinned, frozen snapshot directory plus the
    explicit ``UVE_TRUST_FROZEN_SNAPSHOT`` opt-in. It is never derived from the
    snapshot's contents, from a fingerprint a caller supplies, or from serialized
    metadata - those are all written by whoever produced the bytes.
    """
    import os

    frozen = os.environ.get(FREEZE_ENV, "").strip().lower() in ("1", "true", "yes", "on")
    trusted = os.environ.get(TRUSTED_SNAPSHOT_ENV, "").strip().lower() in (
        "1", "true", "yes", "on"
    )
    return frozen and trusted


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
    facts_json, facts_digest = _facts_json_and_digest(qualification_facts(data))
    sealed = _build(
        kind=ACQUISITION_PROVIDER,
        provider=str(provider or ""),
        detail=str(detail or "process-roundtrip"),
        fingerprint=fingerprint,
        pending=False,
        identity_json=identity_json,
        facts_json=facts_json,
        facts_fingerprint=facts_digest,
    )
    _store(data, sealed)
    return sealed


def adopt_declared_snapshot(
    data: Any,
    *,
    provider: str,
    detail: str = "operator-declared snapshot",
    facts: Optional[Dict[str, Any]] = None,
) -> Optional[AcquisitionRecord]:
    """Seal data the operator declared trusted out of band (frozen snapshots).

    The operator decision is enforced **here**, inside the operation that grants
    authority (T367-2): with the trust configuration unset this returns ``None``
    whatever the caller asks for, so a direct call cannot substitute for the
    wrapper's check. It is a configuration-level trust anchor, not
    authentication, and it is never derived from the file's own contents.
    """
    if not operator_snapshot_trusted():
        return None
    identity_json = data_identity(data)
    if not identity_json:
        return None
    fingerprint = _digest(identity_json)
    projection = facts if facts is not None else qualification_facts(data)
    facts_json, facts_digest = _facts_json_and_digest(projection)
    sealed = _build(
        kind=ACQUISITION_PROVIDER,
        provider=str(provider or ""),
        detail=str(detail or "operator-declared snapshot"),
        fingerprint=fingerprint,
        pending=False,
        identity_json=identity_json,
        facts_json=facts_json,
        facts_fingerprint=facts_digest,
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
    "FREEZE_ENV",
    "QUALIFICATION_FACTS_SCHEMA",
    "RECORD_SCHEMA",
    "TRUSTED_SNAPSHOT_ENV",
    "UnknownAcquisition",
    "acquisition_of",
    "adopt_declared_snapshot",
    "adopt_roundtrip",
    "data_fingerprint",
    "data_identity",
    "describe",
    "facts_fingerprint",
    "project_facts",
    "finalize",
    "is_authentic",
    "is_production_acquisition",
    "is_trusted_fingerprint",
    "operator_snapshot_trusted",
    "qualification_facts",
    "record_synthetic",
    "verify_serialized",
]
