"""
models/base.py - Base Valuation Model Interface
"""
from __future__ import annotations

import functools
import hashlib
import importlib
import json
import math
import weakref
import dataclasses
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from decimal import Decimal as _Decimal
from enum import Enum
from typing import Any, Dict, Iterable, Iterator, List, NoReturn, Optional

from config import ModelName, SolverStatus, get_logger

log = get_logger("models.base")

#: Canonical identity of the sum-of-parts model. ``is_formal_evidence`` keys its
#: stricter rule off this rather than off breakdown keys, which a caller can pop.
_SOTP_IDENTITY = "SOTP"

#: Identities that a registered model class actually issued, keyed by ``id``.
#: Keyed by object identity, never by value: two identities with the same
#: ``canonical``/``known`` fields are indistinguishable by value, so a value-keyed
#: registry would let a hand-written ``ModelIdentity("DCF", True)`` inherit the
#: standing of a real one. The entry holds a weak reference so it dies with the
#: identity, and the liveness check rejects a reused ``id`` (CPython recycles
#: addresses). This mirrors the assessment issuance boundary in
#: :mod:`analysis.segment_provenance`.
_ISSUED_IDENTITIES: "Dict[int, Any]" = {}


def _record_issuance(identity: "ModelIdentity") -> None:
    """Record ``identity`` as issued by a registered model class."""
    key = id(identity)
    _ISSUED_IDENTITIES[key] = weakref.ref(identity)
    weakref.finalize(identity, _ISSUED_IDENTITIES.pop, key, None)


def _is_issued_identity(identity: "ModelIdentity") -> bool:
    """True only when ``identity`` is the very object a model class issued."""
    ref = _ISSUED_IDENTITIES.get(id(identity))
    return ref is not None and ref() is identity


#: Schema version for result-level authorization. Bumping this invalidates every
#: previously issued authorization, forcing a re-issue under the new rules.
_AUTHORIZATION_SCHEMA = 1


@dataclass(frozen=True)
class _ResultAuthorization:
    """Owner-bound proof that a *specific result object* was authorized.

    T12.1.4R proved an ``ModelIdentity`` was issued; it did not prove the object
    holding it was the object the model produced. ``copy.copy`` shares the
    identity (``__dict__`` is copied by reference) and an ordinary attribute
    write then rewrote the valuation while the genuine identity kept vouching
    for it. Authorization must therefore name the result, not just the identity.

    The record binds all six required dimensions:

    1. **owner** — the exact result object, held by weak reference so the entry
       dies with it and a recycled ``id`` cannot inherit standing;
    2. **identity** — the issued ``ModelIdentity`` object (by ``id``);
    3. **authority** — the evidence authority object (by ``id``), or ``None``;
    4. **fingerprint** — canonical digest of the complete verdict-bearing
       payload (see :func:`_result_fingerprint`);
    5. **payload** — the fingerprint *is* the payload commitment; any change to
       a covered field changes the digest and the authorization stops matching;
    6. **schema** — :data:`_AUTHORIZATION_SCHEMA`.

    ``id`` is never trusted alone: every check re-resolves the weak reference and
    compares object identity (``is``), so a freed-and-reused address yields a
    live-but-different object and fails.
    """

    owner: "weakref.ref"
    identity_id: int
    authority_id: Optional[int]
    fingerprint: str
    schema: int = _AUTHORIZATION_SCHEMA


#: Result authorizations, keyed by ``id(result)``. Weakref-valued so the entry
#: dies with the result; the liveness + identity comparison in
#: :func:`_authorization_of` is what defeats address reuse.
_AUTHORIZED_RESULTS: "Dict[int, _ResultAuthorization]" = {}


class FingerprintError(ValueError):
    """A payload cannot be represented completely enough to authorize.

    Raised by :func:`_canonical` when a value has no *complete* canonical form —
    an unsupported type, an unrepresentable container key, or nesting past the
    supported depth. The R3.1 rule is that such a payload must **fail closed**:
    it can never receive formal authorization, rather than being silently
    reduced to a lossy representation (``repr``) that a hostile object can
    spoof. :func:`_authorization_of` catches this and refuses standing, and
    :func:`_result_fingerprint` surfaces it so callers can diagnose the cause.
    """


#: Maximum container/attribute nesting a canonical fingerprint will walk.
#: Real valuation payloads reach depth 4 (``breakdown``); this is a generous
#: ceiling that still bounds recursion. Exceeding it is a hard refusal — R3
#: truncated to a constant token, which let two different deep payloads collide.
_MAX_FINGERPRINT_DEPTH = 32

# ===========================================================================
# Identity-only type verification (T12.1.4R3.5)
# ===========================================================================
#
# R3.4 expressed every "exact type" decision as *equality-based* membership —
# ``candidate in frozenset(...)``, ``dict.get(candidate)``, ``type(v) in (...)``.
# All of those invoke ``__hash__`` and ``__eq__``, both of which a **metaclass**
# may define. A hostile class could therefore present itself as ``float`` or
# ``ShareCount`` and inherit an approved identity (R3.4 audit N-1/N-2/N-3).
#
# Every type decision in this module now goes through the helpers below. They
# compare with ``is`` only: no ``in``, no ``dict`` keyed by a type, no
# ``tuple.index``, no name comparison. A metaclass method is never consulted, so
# there is no user code on the path that can influence whether a candidate is
# approved.
#
# The one place a *type-keyed dict* is unavoidable is the per-object token
# cache below. It is deliberately built on ``id()`` (an int) with an explicit
# ``is`` re-check, so a forged ``__hash__``/``__eq__`` cannot redirect a lookup;
# see :func:`_untrusted_type_token`.


def _identity_contains(candidate: Any, approved: "tuple") -> bool:
    """True when ``candidate`` *is* one of ``approved``.

    The single membership primitive for the whole module. ``is`` cannot be
    overridden by a metaclass, so no user code runs during the comparison.
    """
    return any(candidate is item for item in approved)


def _identity_get(candidate: Any, registry: "tuple") -> Any:
    """Look up ``candidate`` in an immutable ``(key, value)`` tuple by identity."""
    for key, value in registry:
        if candidate is key:
            return value
    return None


class _IdentityTypes:
    """An immutable sequence of types whose *every* lookup is identity-only.

    R3.5 subclassed ``tuple`` and overrode only ``__contains__``. That closed the
    ``in`` footgun but left the rest of the inherited tuple API running on
    equality: ``x in t`` was identity, yet ``t.index(x)``, ``t.count(x)`` and
    ``t == other`` fell back to ``tuple.__eq__``/``__contains__`` and therefore
    invoked a candidate's metaclass ``__hash__``/``__eq__`` (R3.5 audit I-1).
    Nothing on the security path called them, so it was informational — but it
    is a trap for the next maintainer.

    This is a standalone sequence, not a ``tuple`` subclass, so no inherited
    equality-based lookup exists to be reached by accident. Every comparison the
    class defines uses ``is``. The backing tuple is private and replaced
    wholesale; there is no supported way to mutate it (R3.4 audit N-4).
    """

    __slots__ = ("_items",)

    def __init__(self, items: "Iterable[Any]" = ()) -> None:
        self._items = tuple(items)

    # -- identity-only membership and lookup --------------------------------
    def __contains__(self, candidate: Any) -> bool:
        return any(candidate is item for item in self._items)

    def index(self, candidate: Any, *args: Any) -> int:
        """Position of ``candidate`` by identity; ``ValueError`` if absent.

        Mirrors ``tuple.index`` (optional ``start``/``stop``) but never compares
        with ``==``.
        """
        start, stop = self._slice_bounds(args)
        for position in range(start, stop):
            if candidate is self._items[position]:
                return position
        raise ValueError(f"{candidate!r} is not in _IdentityTypes")

    def count(self, candidate: Any) -> int:
        """Number of entries that *are* ``candidate`` (never ``==``)."""
        return sum(1 for item in self._items if item is candidate)

    # -- identity-based equality -------------------------------------------
    def __eq__(self, other: Any) -> bool:
        """Equal only to another collection holding the *same* objects in order.

        A plain tuple/list compares ``==`` element-wise, which would run a
        hostile type's ``__eq__``. ``other`` is therefore accepted only when it
        is itself an ``_IdentityTypes``; anything else is not equal.
        """
        if not isinstance(other, _IdentityTypes):
            return NotImplemented
        if len(self._items) != len(other._items):
            return False
        return all(a is b for a, b in zip(self._items, other._items))

    def __ne__(self, other: Any) -> bool:
        result = self.__eq__(other)
        if result is NotImplemented:
            return result
        return not result

    __hash__ = None  # unhashable: prevents accidental use as a dict/set key

    # -- deterministic sequence surface ------------------------------------
    def __iter__(self) -> "Iterator[Any]":
        return iter(self._items)

    def __len__(self) -> int:
        return len(self._items)

    def __getitem__(self, index: Any) -> Any:
        if isinstance(index, slice):
            return _IdentityTypes(self._items[index])
        return self._items[index]

    def __reversed__(self) -> "Iterator[Any]":
        return reversed(self._items)

    def __repr__(self) -> str:
        return f"_IdentityTypes({list(self._items)!r})"

    # -- mutation is unsupported -------------------------------------------
    def _immutable(self, *_args: Any, **_kwargs: Any) -> "NoReturn":
        raise TypeError("_IdentityTypes is immutable")

    __setitem__ = _immutable
    __delitem__ = _immutable
    append = _immutable
    extend = _immutable
    insert = _immutable
    pop = _immutable
    remove = _immutable
    clear = _immutable
    sort = _immutable
    reverse = _immutable

    def _slice_bounds(self, args: "tuple") -> "tuple":
        if len(args) > 2:
            raise TypeError(
                f"index() takes at most 3 arguments ({len(args) + 1} given)"
            )
        size = len(self._items)
        start = args[0] if args else 0
        stop = args[1] if len(args) > 1 else size
        start = 0 if start is None else start
        stop = size if stop is None else stop
        if start < 0:
            start = max(size + start, 0)
        if stop < 0:
            stop = max(size + stop, 0)
        return start, stop


class _IdentitySerializerRegistry:
    """Immutable ``type -> serializer`` registry with identity-only lookup.

    Replaces the ``MappingProxyType`` used in R3.4. A proxy is immutable but its
    ``get``/``in``/``[]`` still hash the candidate and run its metaclass
    ``__eq__``, which is exactly the R3.4 audit N-2 defect. Every accessor here
    compares with ``is``, and mutation raises ``TypeError`` so
    ``_APPROVED_SERIALIZERS[X] = ...`` keeps failing as the R3.2/R3.4 tests
    require.
    """

    __slots__ = ("_pairs",)

    def __init__(self, pairs: "tuple") -> None:
        self._pairs = tuple(pairs)

    def get(self, candidate: Any) -> Any:
        return _identity_get(candidate, self._pairs)

    def __getitem__(self, candidate: Any) -> Any:
        value = _identity_get(candidate, self._pairs)
        if value is None:
            raise KeyError(candidate)
        return value

    def __contains__(self, candidate: Any) -> bool:
        return any(candidate is key for key, _value in self._pairs)

    def __iter__(self):
        return (key for key, _value in self._pairs)

    def __len__(self) -> int:
        return len(self._pairs)

    def items(self) -> "tuple":
        return self._pairs

    def __setitem__(self, candidate: Any, value: Any) -> None:
        raise TypeError("serializer registry is immutable")

    def __delitem__(self, candidate: Any) -> None:
        raise TypeError("serializer registry is immutable")

    def __repr__(self) -> str:  # pragma: no cover - diagnostic only
        return f"_IdentitySerializerRegistry({len(self._pairs)} entries)"


#: Exact builtin scalar types a formal payload may contain.
#:
#: ``_IdentityTypes`` so that a direct ``x in _EXACT_SCALARS`` is identity-only
#: too: the module must not expose a second, equality-based membership semantics
#: for the same question (R3.4 audit N-1).
_EXACT_SCALARS: "_IdentityTypes" = _IdentityTypes(
    (type(None), bool, float, int, str, bytes, bytearray, _Decimal)
)

#: Exact builtin container types a formal payload may contain.
_EXACT_CONTAINERS: "_IdentityTypes" = _IdentityTypes(
    (dict, list, tuple, set, frozenset)
)


def _is_exact_scalar(value: Any) -> bool:
    """True when ``value``'s type *is* one of the exact builtin scalars."""
    return _identity_contains(type(value), _EXACT_SCALARS)


def _is_exact_container(value: Any) -> bool:
    """True when ``value``'s type *is* one of the exact builtin containers."""
    return _identity_contains(type(value), _EXACT_CONTAINERS)


def _is_exact_type(value: Any, expected: type) -> bool:
    """True when ``value``'s type *is* ``expected`` (never a subclass)."""
    return type(value) is expected


def _type_sort_key(cls: type) -> "tuple":
    """Deterministic ordering key for a *registered* type.

    Only ever applied to types the module itself resolved, so reading the
    writable name attributes here cannot be steered by a caller (R3.4 audit N-4
    requirement 5). It exists to make token assignment stable across processes.
    """
    return (getattr(cls, "__module__", ""), getattr(cls, "__qualname__", ""))


#: Trusted type tokens (T12.1.4R3.4, made immutable in R3.5).
#:
#: R3.3 committed type identity as ``f"{cls.__module__}.{cls.__qualname__}"``.
#: Both attributes are ordinary writable class attributes, so a ``float``
#: subclass could present itself as ``builtins.float`` (R3.3 audit F-A); a
#: same-named dataclass clone collided the same way (F-B). R3.4 then keyed a
#: **dict** by type object — which still runs ``__hash__``/``__eq__``, so a
#: metaclass could impersonate an approved type (R3.4 audit N-1/N-2/N-3).
#:
#: R3.5 stores the registry as an **immutable tuple of ``(type, token)`` pairs**
#: and resolves it with :func:`_identity_get` (``is`` only). Consequences:
#:
#: * a class is trusted because it *is* a registered object, never because it
#:   reports a name or compares equal to one;
#: * the registry holds no mutable container, so it cannot be extended by a
#:   reachable reference (R3.4 audit N-4);
#: * the tuple is built once and rebound atomically, never mutated in place.
#:
#: Tokens are opaque: builtins get a literal label (``"float"``) and project
#: types get ``"@N"`` in a deterministic name-sorted order derived from the
#: registry build, never from a caller-supplied attribute.
_TRUSTED_TYPE_TOKENS: "tuple" = ()
_TRUSTED_TOKENS_BUILT = False


def _build_trusted_type_tokens() -> None:
    """Build :data:`_TRUSTED_TYPE_TOKENS` from the trusted registry (once).

    Only finalizes when both allow-lists resolved completely: a partial registry
    would pin tokens for a subset and then treat the rest as unregistered for the
    life of the process. Callers retry until complete, exactly like the caches.

    The finished tuple is assigned in a single statement, so a concurrent reader
    sees either the old (empty) registry or the complete one — never a partial
    build — and no caller can mutate it afterwards.
    """
    global _TRUSTED_TYPE_TOKENS, _TRUSTED_TOKENS_BUILT
    if _TRUSTED_TOKENS_BUILT:
        return
    _approved_dataclass_types()
    _approved_enum_types()
    if _APPROVED_DATACLASS_CACHE is None or _APPROVED_ENUM_CACHE is None:
        return
    entries: "List[tuple]" = [
        (type(None), "none"),
        (bool, "bool"),
        (float, "float"),
        (int, "int"),
        (str, "str"),
        (bytes, "bytes"),
        (bytearray, "bytearray"),
        (dict, "dict"),
        (list, "list"),
        (tuple, "tuple"),
        (set, "set"),
        (frozenset, "frozenset"),
        (_Decimal, "decimal"),
    ]
    seen = [key for key, _token in entries]
    project: "List[type]" = []
    for cls in (
        list(_APPROVED_DATACLASS_CACHE)
        + list(_APPROVED_ENUM_CACHE)
        + [key for key, _ser in _APPROVED_SERIALIZERS.items()]
    ):
        if not _identity_contains(cls, tuple(seen)) and not _identity_contains(
            cls, tuple(project)
        ):
            project.append(cls)
    # Deterministic order so two processes that build the same registry agree.
    # Sorting reads the *registry's own* classes (resolved by importlib), not a
    # value supplied by a caller, so it cannot be steered.
    project.sort(key=_type_sort_key)
    for index, cls in enumerate(project):
        entries.append((cls, f"@{index}"))
    _TRUSTED_TYPE_TOKENS = tuple(entries)
    _TRUSTED_TOKENS_BUILT = True


def _type_token(cls: Any) -> Optional[str]:
    """The trusted token for ``cls``, or ``None`` when it is not registered.

    ``None`` means "not trusted": callers must refuse, never fall back to a name.
    Resolution is identity-only, so a metaclass cannot claim another type's token.
    """
    if not isinstance(cls, type):
        return None
    _build_trusted_type_tokens()
    return _identity_get(cls, _TRUSTED_TYPE_TOKENS)


#: Per-type-object token cache for *unregistered* classes, used only by the
#: structural encoder. Keyed by ``id(cls)`` — an ``int`` — with the class object
#: stored alongside and re-checked with ``is``, so a hostile ``__hash__``/
#: ``__eq__`` cannot redirect a lookup (R3.4 audit N-1 root cause). ``id`` values
#: can be reused after a class is collected, so the identity re-check is
#: mandatory, not defensive.
_UNTRUSTED_TYPE_IDS: "Dict[int, tuple]" = {}


def _untrusted_type_token(cls: type) -> str:
    """A per-type-object token for an unregistered class.

    Distinct Python classes get distinct tokens even when they share
    ``__module__``/``__qualname__`` (R3.3 audit F-A/F-B). The cache is keyed by
    ``id`` and validated by ``is``, so a forged name or metaclass equality buys
    nothing. This keeps ``_canonical`` a *complete* structural encoder without
    letting it mint a trusted identity.
    """
    key = id(cls)
    hit = _UNTRUSTED_TYPE_IDS.get(key)
    if hit is not None and hit[0] is cls:
        return hit[1]
    token = f"!{len(_UNTRUSTED_TYPE_IDS) + 1}"
    _UNTRUSTED_TYPE_IDS[key] = (cls, token)
    return token


def _type_identity(cls: Any) -> str:
    """Canonical type identity for ``cls``: trusted token, else per-object token."""
    token = _type_token(cls)
    if token is not None:
        return token
    if not isinstance(cls, type):
        return f"!non-type:{type(cls).__name__}"
    return _untrusted_type_token(cls)


#: Exact-type → serializer for approved project value objects whose canonical
#: form is a fixed ``as_dict`` projection (T12.1.4R3.2 Phase 5). Keyed by the
#: **exact** type, so a subclass — which could override ``as_dict`` — is not
#: silently trusted; it falls through to the dataclass/slot walk or is refused.
#: Populated at the bottom of the module, once the value types exist, and then
#: wrapped in an immutable, identity-keyed registry (T12.1.4R3.3 Phase 4 /
#: R3.2 Finding D-1) so an application call path can neither install a
#: constant-output serializer nor steer a lookup with a forged metaclass.
_APPROVED_SERIALIZERS: "_IdentitySerializerRegistry" = _IdentitySerializerRegistry(())

#: Exact-type allow-lists for the *objects* a formal payload may contain
#: (T12.1.4R3.3). ``dataclasses.is_dataclass`` and ``isinstance(value, Enum)``
#: are both true for caller-defined subclasses, so neither can be the trust test:
#: a subclass overriding ``__getattribute__`` made the fingerprint commit honest
#: stored state while the analyzer consumed a lie (R3.2 Finding F-1), and a
#: foreign enum whose ``__eq__`` returns True filed a refusal as "solved".
#: Eligibility is therefore exact-type membership in the sets below.
#:
#: Both sets are resolved lazily and cached only when complete, because the
#: defining modules import this one (a module-level import would be circular) and
#: ``ShareCountBasis`` is declared below. A partial resolution is still returned
#: to the caller but not cached, so a later call retries rather than pinning an
#: incomplete allow-list forever.
_EXTRA_DATACLASS_SOURCES: "tuple" = (
    ("models.reverse_dcf", "ImpliedSolve"),
    ("valuation.wacc", "WaccBreakdown"),
    ("valuation.terminal_growth", "TerminalGrowthRange"),
    ("analysis.segment_provenance", "SegmentProvenance"),
    ("analysis.segment_provenance", "SegmentProvenanceAssessment"),
)
_EXTRA_ENUM_SOURCES: "tuple" = (
    ("data.provenance", "DataAvailability"),
    ("data.provenance", "ProvenanceTier"),
)
_APPROVED_DATACLASS_CACHE: "Optional[frozenset]" = None
_APPROVED_ENUM_CACHE: "Optional[frozenset]" = None


def _resolve_type_sources(
    local: "Dict[str, Any]", sources: "tuple"
) -> "tuple[frozenset, bool]":
    """Resolve ``sources`` to types, plus whether every one resolved."""
    found = set()
    complete = True
    for name, value in local.items():
        if isinstance(value, type):
            found.add(value)
        else:
            complete = False
    for module_name, class_name in sources:
        try:
            module = importlib.import_module(module_name)
        except Exception:  # noqa: BLE001 - a module still initialising
            complete = False
            continue
        cls = getattr(module, class_name, None)
        if not isinstance(cls, type):
            complete = False
            continue
        found.add(cls)
    # ``_IdentityTypes``: identity-only membership, so a caller using ``in``
    # cannot reintroduce equality semantics (R3.4 audit N-2).
    return _IdentityTypes(sorted(found, key=_type_sort_key)), complete


def _approved_dataclass_types() -> "_IdentityTypes":
    """The exact dataclass types permitted in a formal payload (cached).

    Returns an :class:`_IdentityTypes`, so ``cls in _approved_dataclass_types()``
    is identity-only.
    """
    global _APPROVED_DATACLASS_CACHE
    if _APPROVED_DATACLASS_CACHE is not None:
        return _APPROVED_DATACLASS_CACHE
    resolved, complete = _resolve_type_sources(
        {"ShareCount": ShareCount, "ValuationAssumption": ValuationAssumption},
        _EXTRA_DATACLASS_SOURCES,
    )
    if complete:
        _APPROVED_DATACLASS_CACHE = resolved
    return resolved


def _approved_enum_types() -> "_IdentityTypes":
    """The exact enum types permitted in a formal payload (cached).

    Membership is what the project's own payload types actually declare:
    ``SolverStatus`` (``ValuationResult.status``), ``ShareCountBasis``
    (``ShareCount.basis``) and the two enums on ``SegmentProvenance`` — derived
    empirically from the full 18-ticker golden basket.
    """
    global _APPROVED_ENUM_CACHE
    if _APPROVED_ENUM_CACHE is not None:
        return _APPROVED_ENUM_CACHE
    resolved, complete = _resolve_type_sources(
        {
            "SolverStatus": SolverStatus,
            "ShareCountBasis": globals().get("ShareCountBasis"),
        },
        _EXTRA_ENUM_SOURCES,
    )
    if complete:
        _APPROVED_ENUM_CACHE = resolved
    return resolved


def is_approved_enum_type(cls: Any) -> bool:
    """True only when ``cls`` *is* an exactly-registered payload enum type.

    Identity-only (T12.1.4R3.5): the previous ``cls in frozenset`` ran the
    candidate's metaclass ``__hash__``/``__eq__``, so a foreign enum could
    impersonate an approved one (R3.4 audit N-2).
    """
    if not isinstance(cls, type):
        return False
    return _identity_contains(cls, tuple(_approved_enum_types()))


def is_approved_dataclass_type(cls: Any) -> bool:
    """True only when ``cls`` *is* an exactly-registered dataclass payload type.

    Identity-only counterpart of :func:`_approved_dataclass_types` for callers
    that need a boolean rather than the tuple.
    """
    if not isinstance(cls, type):
        return False
    return _identity_contains(cls, tuple(_approved_dataclass_types()))


def _serializer_for(cls: Any) -> Any:
    """The serializer registered for exactly ``cls``, or ``None``.

    Identity-only: a ``MappingProxyType.get(cls)`` would still hash the candidate
    and run its metaclass ``__eq__`` (R3.4 audit N-2).
    """
    if not isinstance(cls, type):
        return None
    return _identity_get(cls, tuple(_APPROVED_SERIALIZERS.items()))




def _describe_type(cls: Any) -> str:
    """Diagnostic label for a refused type.

    Never used as an identity: it exists only for log/reason text, so it is fine
    for it to read the (writable) name. Security decisions use
    :func:`_type_identity`, which is keyed by the type object.
    """
    if not isinstance(cls, type):
        return f"<non-type {type(cls).__name__}>"
    return f"{cls.__module__}.{cls.__qualname__}"


def _as_plain_str(value: Any) -> str:
    """A ``str`` subclass's real contents, ignoring an overridden ``__str__``."""
    return str.__str__(value) if isinstance(value, str) else str(value)


#: Approved status labels keyed by object identity (``id`` of the enum member).
#: Built once so classification is a plain ``int`` lookup: no ``.value`` is read
#: from a caller-supplied object and no attacker ``__hash__``/``__eq__`` runs.
_STATUS_LABELS_BY_IDENTITY: Dict[int, str] = {
    id(member): member.value for member in SolverStatus
}

_UNKNOWN_STATUS_LABEL = "<unknown status>"


def _status_label(status: Any) -> str:
    """A printable label for a status, without trusting its type.

    ``status`` is normally a :class:`~config.SolverStatus` member, but a result
    that crossed the consumer boundary may carry any object at all. This is only
    ever used for display or diagnostic text, so it must never raise: a hostile
    ``__getattr__`` or a property that raises would otherwise turn a label into
    a crash (and, inside a report loop, into a denial of service for every other
    model in the basket).

    The exact type is established *before* anything is read from the object:

    * an exact :class:`SolverStatus` member is mapped through its identity, so
      even its own ``.value`` is never fetched;
    * an exact built-in ``str`` is its own label;
    * **anything else gets the fixed** :data:`_UNKNOWN_STATUS_LABEL`.

    The last branch is deliberately *not* the type's name. A class name is
    attacker-chosen when the class is created dynamically, so echoing it lets a
    result forge a label (``type("Solved\\n", (), {})()`` renders as a solve) or
    inject fabricated report lines. Reading ``__name__`` also executes a
    metaclass ``__name__`` property. A diagnostic label is not worth running
    caller code or printing caller text, so unknown objects are all reported
    identically.

    Identity — never ``==`` — decides whether the real enum is present.
    """
    if type(status) is SolverStatus:
        return _STATUS_LABELS_BY_IDENTITY.get(id(status), _UNKNOWN_STATUS_LABEL)
    if type(status) is str:
        return status
    return _UNKNOWN_STATUS_LABEL


def _declared_slot_names(cls: type) -> List[str]:
    """All ``__slots__`` names declared on ``cls`` and its bases, in MRO order.

    ``type(value).__slots__`` alone omits slots inherited from a base class, so
    state living in an inherited slot would be uncommitted. Walking the MRO
    collects the complete declared set.
    """
    names: List[str] = []
    for klass in cls.__mro__:
        slots = klass.__dict__.get("__slots__", ())
        if isinstance(slots, str):
            slots = (slots,)
        for name in slots:
            if name not in names:
                names.append(name)
    return names


def _mangle_slot_name(cls: type, name: str) -> str:
    """The attribute name a private ``__name`` slot is actually stored under.

    Python applies *name mangling* to identifiers of the form ``__name`` (two
    leading underscores, at most one trailing) declared inside a class body:
    ``__secret`` in ``class M`` is stored as ``_M__secret``. ``__slots__``
    entries are mangled too, but the raw string stays in ``__slots__``, so a
    naive ``object.__getattribute__(value, "__secret")`` raises ``AttributeError``
    and the state is silently committed as absent (T12.1.4R3.1 Finding 4b).

    Mangling uses the *declaring* class's name, so an inherited private slot must
    be resolved against the class that declared it, not against ``type(value)``.
    """
    if not name.startswith("__") or name.endswith("__"):
        return name
    stripped = cls.__name__.lstrip("_")
    if not stripped:
        return name
    return f"_{stripped}{name}"


def _declared_slots_by_owner(cls: type) -> List[tuple]:
    """``(stored_name, declaring_class)`` for every declared slot, MRO order."""
    out: List[tuple] = []
    seen = set()
    for klass in cls.__mro__:
        slots = klass.__dict__.get("__slots__", ())
        if isinstance(slots, str):
            slots = (slots,)
        for raw in slots:
            stored = _mangle_slot_name(klass, raw)
            if stored not in seen:
                seen.add(stored)
                out.append((stored, klass))
    return out


def _dataclass_field_values(value: Any):
    """Yield ``(name, field_value, present)`` for a supported record type.

    Covers the three storage shapes a supported payload object may use:
    ``__dataclass_fields__`` order (dataclasses), ``__slots__`` (slotted
    classes, including slots inherited from bases), and ``__dict__`` (plain
    objects). The *declared* field set is used, not ``vars()``, so an object
    cannot hide a field by shadowing ``__dict__``; a slot/annotation with no
    value is yielded with ``present=False`` so it is committed as an explicit
    "absent" marker rather than silently skipped.

    Slot names are read through their *mangled* storage name (T12.1.4R3.2
    Finding 4b): a private ``__secret`` slot lives at ``_Class__secret``, and
    reading the unmangled name would raise ``AttributeError`` and commit the
    field as absent even though it holds state. An ``AttributeError`` is only
    treated as "genuinely unset" when the slot descriptor exists and reports the
    attribute missing; any other failure to read a *present* descriptor fails
    closed by propagating, rather than degrading to a default.
    """
    if dataclasses.is_dataclass(value):
        names = [(f.name, None) for f in dataclasses.fields(value)]
    else:
        names = _declared_slots_by_owner(type(value))
        instance_dict = getattr(value, "__dict__", None)
        if isinstance(instance_dict, dict):
            for k in instance_dict:
                if all(k != stored for stored, _ in names):
                    names.append((k, None))
    for stored, _owner in names:
        try:
            field_value = object.__getattribute__(value, stored)
        except AttributeError:
            yield stored, None, False
            continue
        yield stored, field_value, True


def _extra_instance_state(
    value: Any, _depth: int, _path: Any, _strict: bool = False
) -> Any:
    """Canonical form of a subclass's own instance attributes, or ``None``.

    Used for container subclasses, whose base contents are walked separately.
    Reads both declared ``__slots__`` and the real ``__dict__`` (via
    ``object.__getattribute__``) so neither a slot nor a shadowing attribute can
    hide state; any unrepresentable attribute makes the whole payload fail
    closed (the exception propagates from :func:`_canonical`).
    """
    fields = [
        [name, _canonical(attr, _depth, _path, _strict) if present else {"__absent__": True}]
        for name, attr, present in _dataclass_field_values(value)
    ]
    if not fields:
        return None
    fields.sort(key=lambda kv: kv[0])
    return fields


def _canonical(
    value: Any, _depth: int = 0, _path: Any = None, _strict: bool = False
) -> Any:
    """Reduce ``value`` to a JSON-serialisable, deterministic representation.

    Distinguishes ``None`` from ``0`` (``None`` stays ``None``; zero stays a
    number), tags non-finite floats explicitly so ``NaN``/``inf`` cannot silently
    compare equal or serialise as a bare token, and walks nested mappings and
    sequences so a change inside a nested dict is visible to the digest.

    **Completeness over convenience (T12.1.4R3.1).** Every branch reads the
    value through *base-type* methods (``float.__float__``, ``int.__int__``,
    ``dict.items``, ``list.__iter__`` …) so a subclass that overrides
    ``__repr__``/``__float__``/``items``/``__iter__`` cannot misrepresent its
    contents. Types with no complete representation raise
    :class:`FingerprintError` instead of degrading to ``repr`` — a lossy form a
    hostile object can spoof. Depth is bounded and *refused*, never truncated,
    and a genuine reference cycle is refused rather than recursed.

    **Two modes (T12.1.4R3.4).** ``_strict=False`` is the *structural* encoder
    used by direct callers that only want a complete description of a Python
    object graph (and by the R3.1/R3.2 canonicalisation tests). ``_strict=True``
    is the *policy* encoder used by :func:`_result_fingerprint` on the security
    path: every node must be an exact builtin or an exactly-approved project
    type, scalar/container/dataclass subclasses are refused rather than
    normalised, and no type identity is ever derived from a writable
    ``__module__``/``__qualname__``. Strict mode is what makes the fingerprint a
    statement about *trusted* data, not merely *describable* data.

    ``_path`` carries the ``id`` of each container/object currently on the
    recursion stack so a cycle (``d["self"] = d``) is detected; it is *removed*
    on return, so the same object appearing twice in a DAG is still allowed.
    """
    if _depth > _MAX_FINGERPRINT_DEPTH:
        raise FingerprintError(
            f"payload nesting exceeds {_MAX_FINGERPRINT_DEPTH} levels"
        )
    if _path is None:
        _path = set()

    if _strict:
        # T12.1.4R3.4 Phase 2 — the security encoder admits only exact builtins
        # and exactly-approved project types. A subclass of a scalar, container
        # or dataclass is *refused*, not normalised: normalising would let a
        # hostile subclass reach the fingerprint as its base value while the
        # analyzer consumed the override (R3.3 audit F-A). Unknown objects are
        # refused here too, before any name could be consulted.
        # T12.1.4R3.5 — every test below is identity-only. R3.4 used
        # ``type(value) in _STRICT_SCALARS`` etc., which runs the candidate's
        # metaclass ``__hash__``/``__eq__`` and let a hostile class impersonate
        # ``float`` (R3.4 audit N-1).
        if _is_exact_scalar(value) or _is_exact_container(value):
            pass  # handled by the exact-type branches below
        elif isinstance(value, Enum):
            if not is_approved_enum_type(type(value)):
                raise FingerprintError(
                    f"unapproved enum type {_describe_type(type(value))}: only "
                    "the project's own enums may appear in a formal payload"
                )
        elif isinstance(value, (float, int, str, bytes, bytearray, _Decimal)):
            raise FingerprintError(
                f"unapproved scalar subtype {_describe_type(type(value))}: only "
                "exact builtins may appear in a formal payload"
            )
        elif isinstance(value, (dict, list, tuple, set, frozenset)):
            raise FingerprintError(
                f"unapproved container subtype {_describe_type(type(value))}: "
                "only exact builtins may appear in a formal payload"
            )
        elif (
            dataclasses.is_dataclass(value)
            or _declared_slot_names(type(value))
            or _serializer_for(type(value)) is not None
        ):
            if (
                not is_approved_dataclass_type(type(value))
                and _serializer_for(type(value)) is None
            ):
                raise FingerprintError(
                    f"unapproved payload type {_describe_type(type(value))}: only "
                    "the exact approved types may appear in a formal payload"
                )
        else:
            raise FingerprintError(
                f"unsupported payload type {_describe_type(type(value))}: cannot "
                "be represented completely, so it cannot be authorized"
            )

    # --- exact builtins (no subclass can lie about these) -------------------
    if value is None:
        return None
    if type(value) is bool:
        return value
    if type(value) is float:
        if math.isnan(value):
            return {"__float__": "nan"}
        if math.isinf(value):
            return {"__float__": "inf" if value > 0 else "-inf"}
        # ``repr`` round-trips exactly for a binary64 (and keeps ``-0.0``).
        return {"__float__": repr(value)}
    if type(value) is int:
        return {"__int__": str(value)}
    if type(value) is str:
        return value
    if type(value) is bytes:
        return {"__bytes__": value.hex()}
    if type(value) is bytearray:
        return {"__bytes__": bytes(value).hex()}

    # --- subclasses of numbers/str: read the TRUE base value ----------------
    # Enums are checked *before* the str/int branches: ``SolverStatus`` and
    # ``ShareCountBasis`` are ``str`` subclasses, so without this ordering
    # ``SolverStatus.SOLVED`` would canonicalise to the bare string ``"Solved"``
    # and collide with a caller-supplied ``"Solved"`` (T12.1.4R3.2). Committing
    # the enum *type and member name* keeps an enum distinct from its value.
    if isinstance(value, Enum):
        # T12.1.4R3.3 — same exact-type rule as dataclasses. ``isinstance`` is
        # true for any caller-defined enum, and ``_canonical`` would then commit
        # a *type name* the analyzer never compares against. Only the project's
        # own enums describe a real verdict.
        if not is_approved_enum_type(type(value)):
            raise FingerprintError(
                f"unapproved enum type "
                f"{_describe_type(type(value))}: only the "
                "project's own enums may appear in a formal payload"
            )
        return {"__enum__": f"{_type_identity(type(value))}.{value.name}"}

    if isinstance(value, float):
        # A float subclass: its numeric value is trustworthy via the base
        # descriptor even when ``__float__``/``__repr__`` are overridden. Extra
        # instance state cannot exist on ``float`` (no ``__dict__``/slots), so
        # the base value is the complete content. The runtime *type* is not
        # committed here; the authorization boundary normalises subclasses to
        # exact builtins instead (see ``_normalize_payload``).
        return _canonical(float.__float__(value), _depth, _path, _strict)
    if isinstance(value, int):
        return _canonical(int.__int__(value), _depth, _path, _strict)
    if isinstance(value, str):
        return _as_plain_str(value)

    # --- Decimal: exact decimal, committed as its canonical tuple -----------
    # ``Decimal`` is not a ``float`` subclass; without this branch it would hit
    # the refusal. The tuple is read through the *base* ``Decimal.as_tuple``
    # descriptor, never ``value.as_tuple()``: a ``Decimal`` subclass could
    # otherwise override ``as_tuple`` and report an arbitrary value (T12.1.4R3.2
    # Finding 2). ``str`` alone collapses ``1.10`` and ``1.1``, so the tuple is
    # still the right form — only the method dispatch is hardened.
    if isinstance(value, _Decimal):
        if value.is_nan():
            return {"__decimal__": "nan"}
        if value.is_infinite():
            return {"__decimal__": "inf" if value > 0 else "-inf"}
        sign, digits, exponent = _Decimal.as_tuple(value)
        return {"__decimal__": [sign, list(digits), exponent]}

    # --- containers: iterate through base methods, guard cycles -------------
    if isinstance(value, (dict, list, tuple, set, frozenset)):
        if id(value) in _path:
            raise FingerprintError("payload contains a reference cycle")
        _path.add(id(value))
        try:
            if isinstance(value, dict):
                pairs = [
                    (
                        _canonical(k, _depth + 1, _path, _strict),
                        _canonical(v, _depth + 1, _path, _strict),
                    )
                    for k, v in dict.items(value)
                ]
                # Sort by a stable JSON projection of the key; canonical keys are
                # dicts/lists/scalars, not directly orderable.
                pairs.sort(key=lambda kv: json.dumps(kv[0], sort_keys=True, default=str))
                body: Any = {"__dict__": pairs}
            elif isinstance(value, (list, tuple)):
                items = (
                    list.__iter__(value)
                    if isinstance(value, list)
                    else tuple.__iter__(value)
                )
                body = {"__seq__": [_canonical(v, _depth + 1, _path, _strict) for v in items]}
            else:
                # set / frozenset: order is not defined, so sort by canonical form.
                base_iter = (
                    set.__iter__(value)
                    if isinstance(value, set)
                    else frozenset.__iter__(value)
                )
                body = {
                    "__set__": sorted(
                        (_canonical(v, _depth + 1, _path, _strict) for v in base_iter),
                        key=lambda c: json.dumps(c, sort_keys=True, default=str),
                    )
                }
        finally:
            _path.discard(id(value))
        # A container *subclass* can carry extra instance state that the base
        # iteration above does not see; commit it so it cannot be mutated after
        # authorization undetected. Identity-only (R3.5): ``in`` would run a
        # hostile metaclass ``__eq__``.
        if _is_exact_container(value):
            return body
        extra = _extra_instance_state(value, _depth + 1, _path, _strict)
        return {
            "__container__": _type_identity(type(value)),
            "base": body,
            "extra": extra,
        }

    # --- approved project value objects: exact-type serializer registry -----
    # A *type-level* ``as_dict`` is **not** trusted by itself: any caller-defined
    # class can implement one that returns a constant projection, which would let
    # two different internal states collide (T12.1.4R3.1 Finding 4a). Only the
    # exact types registered below are serialized this way; every other object is
    # refused. ``SegmentProvenanceAssessment`` is deliberately *not* registered —
    # it is a dataclass and falls through to the complete field walk below, so its
    # ``_issuance`` receipt is committed too.
    serializer = _serializer_for(type(value))
    if serializer is not None:
        if id(value) in _path:
            raise FingerprintError("payload contains a reference cycle")
        _path.add(id(value))
        try:
            projected = serializer(value)
        except Exception as exc:  # noqa: BLE001 - any failure means "no form"
            raise FingerprintError(
                f"{type(value).__name__} serializer failed: {exc}"
            ) from exc
        finally:
            _path.discard(id(value))
        return {"__as_dict__": _canonical(projected, _depth + 1, _path, _strict)}

    if dataclasses.is_dataclass(value) or _declared_slot_names(type(value)):
        if id(value) in _path:
            raise FingerprintError("payload contains a reference cycle")
        _path.add(id(value))
        try:
            fields = []
            for name, field_value, present in _dataclass_field_values(value):
                fields.append(
                    [
                        name,
                        _canonical(field_value, _depth + 1, _path, _strict)
                        if present
                        else {"__absent__": True},
                    ]
                )
        finally:
            _path.discard(id(value))
        return {
            "__record__": _type_identity(type(value)),
            "fields": fields,
        }

    # --- everything else: refuse. No ``repr`` fallback. ---------------------
    raise FingerprintError(
        "unsupported payload type "
        f"{_describe_type(type(value))}: cannot be "
        "represented completely, so it cannot be authorized"
    )


def _normalize_payload(value: Any, _depth: int = 0, _path: Any = None) -> Any:
    """Return ``value`` with every subclass replaced by an exact builtin.

    This is the consumer-boundary half of the fix. ``_canonical`` only *describes*
    a payload; it never changes what the analyzer later reads. So even a correct
    fingerprint would leave a hostile ``float``/``dict`` subclass in the result,
    and the analyzer would still consume it through the overridden methods
    (T12.1.4R3.1 Findings 1 and 3). Normalizing the payload — and storing the
    normalized copy back into the result before authorization — makes the
    fingerprinted object and the consumed object the *same* exact-builtin object.

    Rules, in order:

    * exact ``bool``/``None`` → unchanged (``bool`` before ``int``: ``True`` is an
      ``int`` subclass and must not be normalized to ``1``).
    * exact ``float``/``int``/``str``/``bytes``/``bytearray`` → unchanged.
    * any other ``Enum`` → unchanged (``SolverStatus``/``ShareCountBasis`` are
      project types the analyzer compares by identity; ``_canonical`` commits
      them by type+name, so they cannot collide with a bare string).
    * ``float``/``int``/``str``/``bytes``/``bytearray`` **subclass** → rebuilt as
      the exact builtin from the base descriptor (``float.__float__`` etc.).
    * ``Decimal`` → unchanged (a ``Decimal`` subclass is refused at
      authorization by :func:`_payload_type_violations`; there is no
      semantics-preserving exact-builtin target).
    * ``dict``/``list``/``tuple``/``set``/``frozenset`` → rebuilt recursively as
      the exact builtin, dropping any subclass methods. A container *subclass*
      carrying extra ``__slots__``/``__dict__`` state is refused rather than
      silently stripped, because that state would be lost.
    * dataclasses / approved serializers → returned unchanged; their fields are
      walked by ``_canonical`` with base-type reads, and they are immutable
      project value objects.
    * anything else → returned unchanged; :func:`_payload_type_violations` will
      refuse it.

    Depth is bounded by the same ceiling as ``_canonical``; exceeding it raises
    :class:`FingerprintError` so an over-deep payload cannot be authorized.
    """
    if _depth > _MAX_FINGERPRINT_DEPTH:
        raise FingerprintError(
            f"payload nesting exceeds {_MAX_FINGERPRINT_DEPTH} levels"
        )
    if _path is None:
        _path = set()

    # bool/None first: ``True`` is an ``int`` subclass.
    if value is None or type(value) is bool:
        return value
    if _identity_contains(type(value), (float, int, str, bytes, bytearray)):
        return value

    if isinstance(value, Enum):
        # T12.1.4R3.3 — a caller-defined enum is refused here so the failure is a
        # normalisation refusal (fingerprinted as "no standing") rather than a
        # type-policy violation discovered after the fact.
        if not is_approved_enum_type(type(value)):
            raise FingerprintError(
                f"unapproved enum type "
                f"{_describe_type(type(value))}: only the "
                "project's own enums may appear in a formal payload"
            )
        return value

    if isinstance(value, float):
        return float.__float__(value)
    if isinstance(value, int):
        return int.__int__(value)
    if isinstance(value, str):
        return str.__str__(value)
    if isinstance(value, bytes):
        return bytes(value)
    if isinstance(value, bytearray):
        return bytearray(value)
    if isinstance(value, _Decimal):
        return value

    if isinstance(value, (dict, list, tuple, set, frozenset)):
        if id(value) in _path:
            raise FingerprintError("payload contains a reference cycle")
        _path.add(id(value))
        try:
            if isinstance(value, dict):
                pairs = [
                    (
                        _normalize_payload(k, _depth + 1, _path),
                        _normalize_payload(v, _depth + 1, _path),
                    )
                    for k, v in dict.items(value)
                ]
                changed = any(
                    nk is not k or nv is not v
                    for (nk, nv), (k, v) in zip(pairs, dict.items(value))
                )
            elif isinstance(value, list):
                new = [
                    _normalize_payload(v, _depth + 1, _path)
                    for v in list.__iter__(value)
                ]
                changed = any(a is not b for a, b in zip(new, list.__iter__(value)))
            elif isinstance(value, tuple):
                new = [
                    _normalize_payload(v, _depth + 1, _path)
                    for v in tuple.__iter__(value)
                ]
                changed = any(a is not b for a, b in zip(new, tuple.__iter__(value)))
            else:
                base_iter = (
                    set.__iter__(value)
                    if isinstance(value, set)
                    else frozenset.__iter__(value)
                )
                old = list(base_iter)
                new = [_normalize_payload(v, _depth + 1, _path) for v in old]
                changed = any(a is not b for a, b in zip(new, old))
        finally:
            _path.discard(id(value))
        # An exact container whose contents were all already exact is returned
        # unchanged, so a live alias captured before authorization keeps pointing
        # at the object the fingerprint commits (post-auth mutation stays visible).
        if type(value) is dict:
            return dict(pairs) if changed else value
        if type(value) is list:
            return new if changed else value
        if type(value) is tuple:
            return tuple(new) if changed else value
        if type(value) is set:
            return set(new) if changed else value
        if type(value) is frozenset:
            return frozenset(new) if changed else value
        # A container subclass: its base contents are normalized above, but it
        # may also carry extra instance state that normalizing would drop, and
        # its overridden methods are exactly the attack surface. Refuse it.
        raise FingerprintError(
            f"unsupported payload type "
            f"{_describe_type(type(value))}: container "
            "subclasses are not accepted in formal payloads"
        )

    # --- dataclasses: exact-type allow-list (T12.1.4R3.3) -------------------
    # ``is_dataclass`` matches subclasses, so it cannot decide trust. An exact
    # approved type has no ``__getattribute__``/field-read override, so its
    # stored state and the analyzer's ``getattr`` view are the same data — the
    # invariant F-1 broke. Refuse every subclass, every unregistered dataclass,
    # and a dataclass *class object* (``type(ShareCount) is type``).
    if dataclasses.is_dataclass(value):
        if not is_approved_dataclass_type(type(value)):
            raise FingerprintError(
                f"unsupported payload type "
                f"{_describe_type(type(value))}: only the "
                "exact approved dataclass types may appear in a formal payload"
            )
        # Nested state is validated (and any hostile subclass refused) by
        # ``_value_type_ok``. The object is kept as-is rather than rebuilt: a
        # rebuild would mint new ``id``s and break the identity-bound issuance
        # receipt on ``SegmentProvenanceAssessment``, and it would detach live
        # aliases whose post-authorization mutation must stay visible.
        return value

    return value


def _normalize_result_payload(result: "ValuationResult") -> None:
    """Replace every consumed field's value with its normalized form in place.

    Runs at the authorization boundary, *before* the fingerprint is computed, so
    the digest and the objects the analyzer later reads describe the same exact
    builtins. ``object.__setattr__`` is used because the result may already be
    flagged authorized; the normalization is the trusted write that the guard
    exists to permit.
    """
    for name in _FINGERPRINT_FIELDS:
        if not hasattr(result, name):
            continue
        current = getattr(result, name)
        normalized = _normalize_payload(current)
        if normalized is not current:
            object.__setattr__(result, name, normalized)


#: Fields of ``ValuationResult`` whose runtime types the analyzer consumes
#: directly (``value_per_share`` into the median, ``breakdown`` keys into the
#: display-only / TV-weight gates, ``status`` into solved/approximate branches).
#: All of them must be free of unapproved subclasses after normalization.
_CONSUMED_FIELDS = (
    "value_per_share",
    "enterprise_value",
    "equity_value",
    "breakdown",
    "comparability",
    "share_basis",
    "price_basis",
    "assumptions",
    "notes",
    "share_count",
    "evidence_authority",
    "status",
)


def _payload_type_violations(result: "ValuationResult") -> List[str]:
    """Names of consumed fields still holding an unapproved subclass/object.

    A result with any violation cannot be authorized. This is the explicit type
    policy the audit asked for: eligibility is decided on **exact** types and an
    allow-list of project value objects, never on a permissive ``isinstance``
    that a subclass slips through.
    """
    violations: List[str] = []
    for name in _CONSUMED_FIELDS:
        if not hasattr(result, name):
            continue
        if not _value_type_ok(getattr(result, name)):
            violations.append(name)
    return violations


def _value_type_ok(value: Any, _depth: int = 0, _path: Any = None) -> bool:
    """True when ``value`` is an exact builtin or an approved project object.

    Recurses into container *and* dataclass/serializer contents, because the
    analyzer reads nested fields directly (``ShareCount.shares_used``, ``.basis``;
    ``SegmentProvenanceAssessment.segments``). An approved outer type must not
    launder a hostile inner value — a subclass overriding ``__getattribute__``
    could otherwise spoof the field the analyzer reads even though the outer type
    is allowed.
    """
    if _depth > _MAX_FINGERPRINT_DEPTH:
        return False
    if _path is None:
        _path = set()
    if _is_exact_scalar(value):
        return True
    if isinstance(value, Enum):
        # T12.1.4R3.3 — ``status`` is consumed by ``== SolverStatus.X`` and by
        # ``is_success()``; a foreign enum whose ``__eq__`` returns True for
        # anything would pass every branch. Exact type only.
        return is_approved_enum_type(type(value))
    if isinstance(value, (float, int, str, bytes, bytearray)):
        return False  # unnormalized scalar subclass
    if isinstance(value, _Decimal):
        return type(value) is _Decimal  # reject Decimal subclasses
    if isinstance(value, (dict, list, tuple, set, frozenset)):
        # Identity-only: a dict keyed by type would hash the candidate and run
        # its metaclass ``__eq__`` (R3.4 audit N-2).
        if not _is_exact_container(value):
            return False
        if id(value) in _path:
            return False
        _path.add(id(value))
        try:
            if isinstance(value, dict):
                return all(
                    _value_type_ok(k, _depth + 1, _path)
                    and _value_type_ok(v, _depth + 1, _path)
                    for k, v in dict.items(value)
                )
            return all(_value_type_ok(v, _depth + 1, _path) for v in value)
        finally:
            _path.discard(id(value))
    if dataclasses.is_dataclass(value) or _serializer_for(type(value)) is not None:
        # T12.1.4R3.3 — ``is_dataclass`` is true for subclasses, so it decides
        # only *whether to walk fields*, never *whether to trust the type*. The
        # trust decision is exact-type membership (R3.2 Finding F-1: a subclass
        # overriding '__getattribute__' was scoped by the field walk below, which
        # reads stored state, while the analyzer read the override).
        if (
            not is_approved_dataclass_type(type(value))
            and _serializer_for(type(value)) is None
        ):
            return False
        if id(value) in _path:
            return False
        _path.add(id(value))
        try:
            return all(
                _value_type_ok(field_value, _depth + 1, _path)
                for _, field_value, present in _dataclass_field_values(value)
                if present
            )
        finally:
            _path.discard(id(value))
    return False


@dataclass(frozen=True)
class ModelIdentity:
    """Immutable, typed identity of the model that produced a result.

    Security decisions (which evidence policy applies, whether formal standing
    is possible at all) read *this*, never :attr:`ValuationResult.model_name`.
    ``model_name`` remains what it always was — a display label a report can
    print — and changing it has no effect on eligibility.

    **Trusted issuance (T12.1.4R).** Identity is *not* derived from any caller
    input. A result carries a trusted identity only when a
    :class:`ValuationModel` stamped it at execution time, from its own
    class-level ``NAME`` (:meth:`from_model_class`). Everything else — a
    hand-built ``ValuationResult``, a ``dataclasses.replace`` clone, a
    deserialized object — carries :data:`_UNTRUSTED_IDENTITY`, whose
    :attr:`is_trusted` is ``False`` and which therefore can never be formal
    evidence.

    ``canonical`` is the :class:`~config.ModelName` value of the producing model.
    ``known`` says whether the identity resolved to a registered model. An
    unrecognised label fails closed: :meth:`derive` returns an untrusted
    identity rather than treating arbitrary free text as a usable model. This
    closes the "formal-by-default bucket" hole — an unknown name can neither
    inherit a known model's standing nor claim the generic formal path.

    Derivation is case- and whitespace-insensitive, so ``"sotp"`` and
    ``" SOTP "`` resolve to the same identity as ``"SOTP"``.
    """

    canonical: str = ""
    known: bool = False

    @classmethod
    def derive(cls, name: Any) -> "ModelIdentity":
        """Resolve a *display* name to a registered identity, or fail closed.

        Only exact (case/whitespace-insensitive) matches against
        :class:`~config.ModelName` are accepted. Anything else — an empty
        string, ``None``, a non-string, an unregistered label such as
        ``"TotallyMadeUp"`` or a versioned name such as ``"DCF_v999"`` — yields
        an untrusted identity. This method never grants standing; it is used to
        *describe* a name, not to authorise one.
        """
        if not isinstance(name, str):
            return cls("", False)
        stripped = name.strip()
        if not stripped:
            return cls("", False)
        for member in ModelName:
            if member.value.casefold() == stripped.casefold():
                return cls(member.value, True)
        return cls("", False)

    @classmethod
    def from_model_class(cls, name: Any) -> "ModelIdentity":
        """Trusted identity for a registered model class's declared ``NAME``.

        This is the *only* way to obtain a trusted identity, and it takes a
        :class:`~config.ModelName` member — a value fixed on the class, not
        supplied by a caller. A model whose ``NAME`` is not a ``ModelName``
        member cannot issue a trusted identity.

        Issuance is recorded out of band (by object identity, never by value),
        so ``ModelIdentity("DCF", True)`` — the same field values written by
        hand — is *not* trusted. Trust cannot be reconstructed from the data it
        describes.
        """
        if not isinstance(name, ModelName):
            return cls("", False)
        identity = cls(name.value, True)
        _record_issuance(identity)
        return identity

    @property
    def is_trusted(self) -> bool:
        """True only for an identity issued by a registered model class."""
        return (
            self.known
            and bool(self.canonical)
            and _is_issued_identity(self)
        )

    @property
    def is_sotp(self) -> bool:
        return self.is_trusted and self.canonical == _SOTP_IDENTITY


#: The identity every result starts with. A result that no model stamped stays
#: untrusted, so hand construction, ``dataclasses.replace`` and deserialization
#: cannot produce formal evidence.
_UNTRUSTED_IDENTITY = ModelIdentity("", False)


def _stamp_identity(result: "ValuationResult", identity: ModelIdentity) -> "ValuationResult":
    """Attach a trusted identity to ``result`` at model-execution time.

    Module-private: the only supported callers are :meth:`ValuationModel.run`
    and the ``calculate`` guard installed by
    :meth:`ValuationModel.__init_subclass__`. A caller able to invoke this
    directly has arbitrary in-process code execution, which this boundary does
    not claim to stop (see the T12.1.2 issuance note).

    Stamping an identity does **not** by itself grant formal standing: the
    result must also be finalized, which mints the owner-bound authorization in
    :func:`_authorize_result`. That two-step split is deliberate — a result that
    is still being assembled (``run`` mutates it after ``calculate`` returns)
    must not be authorized yet.
    """
    if identity.is_trusted:
        object.__setattr__(result, "_identity", identity)
    return result


#: Fields that can influence formal eligibility, the displayed valuation, the
#: solved count, the consensus median, model weights, model agreement,
#: comparability, or the display-only classification. Every one is committed to
#: the fingerprint; omitting any of them would leave a writable path from a
#: mutation to a downstream decision.
_FINGERPRINT_FIELDS = (
    "model_name",
    "status",
    "value_per_share",
    "enterprise_value",
    "equity_value",
    "assumptions",
    "notes",
    "breakdown",
    "data_quality_score",
    "share_count",
    "comparability",
    "share_basis",
    "price_basis",
    "evidence_authority",
)


#: Fields that are frozen once the result is authorized. This is every
#: fingerprint field *except* ``model_name``: that is documented display
#: metadata (the security decision reads ``_identity``, never the label), so a
#: report may still relabel a result. A relabel is not free, though — it changes
#: the fingerprint, so a renamed *formal* result loses standing on the next
#: eligibility check. Nothing can be gained by rewriting the label; the worst a
#: caller can do is demote the result it is looking at.
_MUTABLE_DISPLAY_FIELDS = frozenset({"model_name"})

#: Fields whose post-authorization rebinding is refused outright.
_FROZEN_AFTER_AUTH = frozenset(_FINGERPRINT_FIELDS) - _MUTABLE_DISPLAY_FIELDS


def _type_signature(value: Any, _depth: int = 0, _path: Any = None) -> Any:
    """A recursive signature of the exact runtime types in ``value``.

    Committed into the result fingerprint so a post-authorization swap that keeps
    the *value* but changes the *type* (``173.83`` → ``EvilFloat(173.83)``) still
    changes the digest and revokes standing (T12.1.4R3.2 Finding 1). ``_canonical``
    alone cannot catch this: it deliberately normalises a subclass to its base
    value, which is the same bytes as the plain value. Only the type distinguishes
    them.
    """
    if _depth > _MAX_FINGERPRINT_DEPTH:
        raise FingerprintError(
            f"payload nesting exceeds {_MAX_FINGERPRINT_DEPTH} levels"
        )
    if _path is None:
        _path = set()
    # T12.1.4R3.4 — the committed identity is a trusted *token*, keyed by the
    # type object, never ``type(value).__module__``/``__qualname__``. Those are
    # writable class attributes, so a subclass could present "builtins.float"
    # and collide with the real builtin (R3.3 audit F-A).
    name = _type_identity(type(value))
    if isinstance(value, dict):
        if id(value) in _path:
            raise FingerprintError("payload contains a reference cycle")
        _path.add(id(value))
        try:
            return [name, [[_type_signature(k, _depth + 1, _path),
                            _type_signature(v, _depth + 1, _path)]
                           for k, v in dict.items(value)]]
        finally:
            _path.discard(id(value))
    if isinstance(value, (list, tuple, set, frozenset)):
        if id(value) in _path:
            raise FingerprintError("payload contains a reference cycle")
        _path.add(id(value))
        try:
            # Exact list/tuple (and set/frozenset) are interchangeable in the
            # canonical form, so an innocent JSON round-trip (list ↔ tuple) must
            # not look like a mutation. A *subclass* keeps its own name, so a
            # value-preserving swap to a subclass still changes the signature.
            family = (
                "sequence" if _identity_contains(type(value), (list, tuple))
                else "set" if _identity_contains(type(value), (set, frozenset))
                else name
            )
            return [family, [_type_signature(v, _depth + 1, _path) for v in value]]
        finally:
            _path.discard(id(value))
    if dataclasses.is_dataclass(value) or _serializer_for(type(value)) is not None:
        if id(value) in _path:
            raise FingerprintError("payload contains a reference cycle")
        _path.add(id(value))
        try:
            fields = [
                [field_name, _type_signature(field_value, _depth + 1, _path)
                 if present else None]
                for field_name, field_value, present in _dataclass_field_values(value)
            ]
        finally:
            _path.discard(id(value))
        return [name, fields]
    return name


def _result_fingerprint(result: "ValuationResult") -> str:
    """Canonical digest of every verdict-bearing field of ``result``.

    Recomputed at every eligibility decision, never cached on the result, so a
    mutation after authorization changes the digest and the stored authorization
    stops matching. ``_identity`` is committed by ``id`` (it is an issued,
    immutable object) rather than by value, so swapping in a different issued
    identity — which is the transplant attack — also changes the digest.

    Raises :class:`FingerprintError` when any field cannot be represented
    completely (unsupported type, reference cycle, over-deep nesting). Callers
    that must not crash — :func:`_authorization_of` — treat that as "no
    standing" via :func:`_try_result_fingerprint`.
    """
    payload = {
        "__schema__": _AUTHORIZATION_SCHEMA,
        "identity_id": id(result._identity),
        "identity_canonical": result._identity.canonical,
        # T12.1.4R3.4 — the digest must stay a *total* function: a value-preserving
        # type swap has to change it (that is how R3.2 Finding 1 is caught), so
        # the fingerprint cannot simply raise on an unapproved type. Instead the
        # type identity it commits is an unforgeable per-type token (see
        # :func:`_type_identity`), so two different Python classes can never
        # collide, and the *policy* refusal is enforced independently by
        # :func:`_payload_type_violations` at authorization and on every read.
        # ``_canonical(..., _strict=True)`` remains the fail-closed encoder for
        # callers that want a policy check from the encoder itself.
        "fields": {
            name: _canonical(getattr(result, name, None))
            for name in _FINGERPRINT_FIELDS
        },
        # Exact runtime types, so a value-preserving type swap after
        # authorization still changes the digest (T12.1.4R3.2 Finding 1).
        "types": {
            name: _type_signature(getattr(result, name, None))
            for name in _FINGERPRINT_FIELDS
        },
    }
    blob = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def _try_result_fingerprint(result: "ValuationResult") -> "tuple[str | None, str | None]":
    """Return ``(fingerprint, None)`` or ``(None, reason)``.

    The "reason" is the diagnosable refusal cause, surfaced so a caller can tell
    a corrupt/unsupported payload from a merely unauthorized one.
    """
    try:
        return _result_fingerprint(result), None
    except FingerprintError as exc:
        return None, str(exc)


def _discard_authorization(key: int, expected: "_ResultAuthorization") -> None:
    """Drop ``key``'s registry entry and finalizer handle on result death.

    ``id`` values are recycled. Without the identity check, collecting an old
    result could evict the entry of a *new* object that happens to reuse its
    address — a denial of standing, not a grant, but still wrong.
    """
    if _AUTHORIZED_RESULTS.get(key) is expected:
        _AUTHORIZED_RESULTS.pop(key, None)
    _FINALIZERS.pop(key, None)


#: Live ``weakref.finalize`` handles, keyed like :data:`_AUTHORIZED_RESULTS`.
#: Kept so re-authorization can detach the previous handle instead of stacking a
#: second finalizer on the same object.
_FINALIZERS: "Dict[int, Any]" = {}


def _refuse_authorization(result: "ValuationResult", key: int, reason: str) -> None:
    """Drop any standing for ``result`` and record why, without raising."""
    _AUTHORIZED_RESULTS.pop(key, None)
    previous = _FINALIZERS.pop(key, None)
    if previous is not None:
        previous.detach()
    object.__setattr__(result, "_authorized", False)
    log.warning(
        "result from %s refused formal authorization: %s",
        type(result).__name__,
        reason,
    )


def _authorize_result(result: "ValuationResult") -> "ValuationResult":
    """Finalize ``result``: mint owner-bound proof over its current payload.

    Called once, at the outermost model boundary, after every mutation the
    model itself performs. Re-authorizing an already-authorized result re-commits
    the current payload (trusted re-validation only).

    Note what is *not* done here: ``breakdown`` is left a plain dict. It is the
    documented JSON-safe reporting payload, and converting it to tuples would
    break that contract (``json.loads(json.dumps(p)) == p``). Deep immutability
    of a nested dict is therefore impractical, so this design takes the
    sanctioned fallback — a complete payload-integrity check. Every mutation
    path is still caught: attribute rebinding is refused by ``__setattr__``, and
    any in-place or alias mutation changes the fingerprint, which
    :meth:`ValuationResult.is_formal_evidence` re-checks on every call.
    """
    identity = result._identity
    if not identity.is_trusted:
        return result
    key = id(result)
    # T12.1.4R3.2 — normalise scalar/container subclasses to exact builtins
    # BEFORE fingerprinting, so the digest and the objects the analyzer later
    # consumes are the same objects. Then enforce the explicit type policy; an
    # unapproved subclass (e.g. Decimal, or a container subclass with extra
    # state) fails closed rather than being silently stripped.
    try:
        _normalize_result_payload(result)
    except FingerprintError as exc:
        _refuse_authorization(result, key, str(exc))
        return result
    violations = _payload_type_violations(result)
    if violations:
        _refuse_authorization(
            result,
            key,
            "unapproved payload types in " + ", ".join(sorted(violations)),
        )
        return result
    fingerprint, reason = _try_result_fingerprint(result)
    if fingerprint is None:
        # The payload cannot be represented completely, so it cannot be
        # authorized. Fail closed and leave a diagnosable trail rather than
        # crashing the pipeline or silently granting standing.
        _refuse_authorization(result, key, reason or "unrepresentable payload")
        return result
    auth = _ResultAuthorization(
        owner=weakref.ref(result),
        identity_id=id(identity),
        authority_id=id(result.evidence_authority)
        if result.evidence_authority is not None
        else None,
        fingerprint=fingerprint,
    )
    _AUTHORIZED_RESULTS[key] = auth
    previous = _FINALIZERS.pop(key, None)
    if previous is not None:
        previous.detach()
    _FINALIZERS[key] = weakref.finalize(result, _discard_authorization, key, auth)
    # The flag only gates ``__setattr__``'s friendly refusal. The security
    # decision never trusts it — it re-derives from the registry + fingerprint,
    # so clearing it is not a way to gain standing, only to lose the ergonomics.
    object.__setattr__(result, "_authorized", True)
    return result


def _authorization_of(result: "ValuationResult") -> Optional["_ResultAuthorization"]:
    """Return the live authorization for ``result``, or ``None``.

    Fails closed on every mismatch: absent entry, dead owner, a different object
    at the same address, a schema bump, or a changed identity/authority/fingerprint.
    """
    auth = _AUTHORIZED_RESULTS.get(id(result))
    if auth is None:
        return None
    owner = auth.owner()
    # ``owner is result`` — not merely ``owner is not None`` — is what makes a
    # recycled ``id`` safe: a new object at the old address is a *different*
    # object and must not inherit the entry.
    if owner is not result:
        return None
    if auth.schema != _AUTHORIZATION_SCHEMA:
        return None
    if auth.identity_id != id(result._identity):
        return None
    authority_id = (
        id(result.evidence_authority) if result.evidence_authority is not None else None
    )
    if auth.authority_id != authority_id:
        return None
    # T12.1.4R3.4 Phase 3 — re-assert the *complete* type policy over the
    # payload as it is NOW. R3.3 only compared the fingerprint, and the
    # fingerprint was forgeable (R3.3 audit F-A/F-B): a hostile subclass kept
    # the same digest while the analyzer consumed its overrides. This check does
    # not depend on the digest at all, so it closes that door regardless of what
    # any future digest commits. A validation *error* is a refusal, never an
    # authorization: the exception propagates out of ``_value_type_ok`` as a
    # plain ``False`` only where that is meaningful, and anything raised here
    # fails closed.
    try:
        violations = _payload_type_violations(result)
    except Exception:  # noqa: BLE001 - any failure to validate means "not proven"
        return None
    if violations:
        return None
    current, _reason = _try_result_fingerprint(result)
    if current is None:
        # The payload has no complete canonical form (unsupported type, cycle,
        # or over-deep nesting). Fail closed: an unrepresentable payload can
        # never be shown to be unchanged, so it cannot be authorized.
        return None
    if auth.fingerprint != current:
        return None
    return auth


def _is_authorized_result(result: "ValuationResult") -> bool:
    """True only when ``result`` is the exact object that was authorized, unmodified."""
    return _authorization_of(result) is not None



def _trusted_identity_of(model: Any) -> ModelIdentity:
    """The identity a model instance is entitled to stamp.

    The identity comes from the nearest class in the MRO that declares its own
    ``NAME`` — never from ``ValuationModel`` itself, whose ``NAME`` is only a
    placeholder default. A subclass that omits ``NAME`` (``MultiplesModel``
    names its method via the constructor instead) therefore inherits its
    concrete parent's identity, or, with no such parent, stamps nothing and
    stays untrusted. Declining to stamp is the fail-closed answer: an
    unattributed result can never be formal evidence.
    """
    for klass in type(model).__mro__:
        if klass is ValuationModel:
            break
        if "NAME" in klass.__dict__:
            return ModelIdentity.from_model_class(klass.__dict__["NAME"])
    return _UNTRUSTED_IDENTITY


class ShareCountBasis(str, Enum):
    """Which share-count caliber a model divided its equity value by (P0-3).

    Two per-share numbers are only directly comparable when they share a basis.
    A BASIC count and a DILUTED count of the same company can differ by several
    percent (options/RSUs); a MARKET count is derived from ``market_cap ÷ price``
    while a TTM count comes from the latest financial statements. Mixing them in
    one "consensus median" silently compares different units — which is the
    defect this contract exists to prevent.
    """
    BASIC = "basic"
    DILUTED = "diluted"
    TTM = "ttm"
    MARKET = "market"
    UNKNOWN = "unknown"


@dataclass
class ShareCount:
    """Per-model share-count provenance (the contract demanded by P0-3).

    Every model that produces a ``value_per_share`` must attach one of these so
    the aggregation layer can (a) show which denominator was used, and (b) refuse
    to mix incompatible denominators in one consensus median.
    """
    shares_used: Optional[float] = None
    source: str = ""
    as_of: Optional[str] = None
    basis: str = ShareCountBasis.UNKNOWN.value
    reliable: bool = True

    def as_dict(self) -> Dict[str, Any]:
        return {
            "shares_used": self.shares_used,
            "shares_source": self.source,
            "shares_as_of": self.as_of,
            "shares_basis": self.basis,
            "shares_reliable": self.reliable,
        }


def make_share_count(
    shares: Optional[float],
    source: str,
    basis: "ShareCountBasis | str",
    as_of: Optional[str] = None,
    reliable: bool = True,
) -> ShareCount:
    """Build a :class:`ShareCount`, normalising the basis label."""
    b = basis.value if isinstance(basis, ShareCountBasis) else str(basis)
    return ShareCount(
        shares_used=float(shares) if shares is not None else None,
        source=source,
        as_of=as_of,
        basis=b,
        reliable=reliable,
    )


def make_comparability(
    *,
    currency: Optional[str] = None,
    financial_period: Optional[str] = None,
    valuation_date: Optional[str] = None,
    value_basis: str = "equity_per_share",
    peer_valid: Optional[bool] = None,
) -> Dict[str, Any]:
    """Declare the data caliber a model's per-share value was computed from (P1-8).

    Two models can each "solve" yet still be incomparable: one divides a
    forecast-based value by a TTM share count, another divides a TTM earnings
    multiple by a market share count. The aggregation layer therefore needs each
    model to declare WHICH caliber it used — currency, financial period,
    valuation date, value basis, peer validity — so a comparability gate can
    refuse to mix incompatible calibers in one consensus median.
    """
    out: Dict[str, Any] = {"value_basis": value_basis}
    if currency:
        out["currency"] = currency
    if financial_period:
        out["financial_period"] = str(financial_period)
    if valuation_date:
        # Normalise to an ISO date (YYYY-MM-DD) so the gate can compare dates
        # regardless of whether a str / datetime / date was supplied.
        if isinstance(valuation_date, str):
            out["valuation_date"] = valuation_date[:10]
        else:
            iso = getattr(valuation_date, "isoformat", None)
            out["valuation_date"] = (str(iso())[:10] if callable(iso) else str(valuation_date)[:10])
    if peer_valid is not None:
        out["peer_valid"] = bool(peer_valid)
    return out


@dataclass
class ValuationAssumption:
    key: str
    value: Any
    unit: Optional[str] = None
    source: str = "Default"


@dataclass
class ValuationResult:
    model_name: str
    status: SolverStatus
    value_per_share: Optional[float] = None
    enterprise_value: Optional[float] = None
    equity_value: Optional[float] = None
    assumptions: List[ValuationAssumption] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)
    breakdown: Dict[str, Any] = field(default_factory=dict)
    data_quality_score: int = 100
    # Share-count provenance (P0-3). None => model did not declare a denominator
    # (legacy / not per-share); the aggregation layer will not validate it.
    share_count: Optional[ShareCount] = None
    # Data-caliber declaration (P1-8) consumed by the Valuation Comparability
    # Gate: currency / financial_period / valuation_date / value_basis /
    # peer_valid. Empty ⇒ nothing declared (the gate then has no basis to
    # exclude this model on — absence of evidence is not a conflict).
    comparability: Dict[str, Any] = field(default_factory=dict)

    #: Structured share-basis gate verdict (Phase 5). Populated when a gate
    #: decision was made — including the *consistent* case, so a consumer can
    #: show "basis verified" rather than inferring it from an absent note. None
    #: means the gate was never consulted for this result.
    share_basis: Optional[Dict[str, Any]] = None

    #: Structured price-basis gate verdict (T18-A05). Populated when the gate was
    #: consulted — including the consistent case — so a consumer can show
    #: "price basis verified" rather than inferring it from an absent note. None
    #: means the gate was never consulted for this result. ``breakdown`` is the
    #: JSON-safe reporting payload; this is a typed field for the same reason as
    #: ``share_basis``.
    price_basis: Optional[Dict[str, Any]] = None

    #: Authoritative segment-provenance assessment (T12.1.2). Deliberately a
    #: field, not a ``breakdown`` key: ``breakdown`` is the public, JSON-safe
    #: reporting payload, and a frozen object there breaks ``json.dumps``. Kept
    #: out of :meth:`to_report_dict` too, so serialization can never carry
    #: authority to another process. ``repr=False`` keeps it out of logs.
    evidence_authority: Optional[Any] = field(default=None, repr=False)

    #: Immutable model identity (T12.1.4R). Established only by the trusted
    #: model-execution path (:func:`_stamp_identity`), never by a caller.
    #: ``init=False`` is what closes the forgery: ``ValuationResult(...,
    #: _identity=...)`` and ``dataclasses.replace(result, _identity=...)`` are
    #: both ``TypeError``, and a ``replace`` that does not name it re-runs
    #: ``__post_init__``, which resets it to :data:`_UNTRUSTED_IDENTITY`. So a
    #: clone loses trusted standing and must be re-stamped by a model run.
    #: ``__setattr__`` additionally refuses post-construction writes.
    _identity: "ModelIdentity" = field(
        default_factory=lambda: _UNTRUSTED_IDENTITY, init=False, repr=False
    )

    def __post_init__(self) -> None:
        # A freshly constructed result is untrusted, always. Identity is not
        # derived from ``model_name``: that is display metadata a caller
        # controls, so deriving from it would let ``replace(sotp,
        # model_name="DCF")`` mint a DCF identity. Only a model run stamps.
        object.__setattr__(self, "_identity", _UNTRUSTED_IDENTITY)
        object.__setattr__(self, "_authorized", False)

    def __setattr__(self, name: str, value: Any) -> None:
        """Refuse post-construction writes to security-relevant state.

        Two classes of write are refused:

        * ``_identity`` — always, once set. Identity is not caller-settable.
        * any verdict-bearing field — **after the result has been finalized**
          (owner-bound authorization issued). Before finalization the model is
          still assembling the payload and must be free to write it; after
          finalization an ordinary attribute write would silently rewrite the
          valuation behind a genuine identity, which is exactly the T12.1.4R2
          defect. A caller that wants a different value must build a new result
          and revalidate it.

        ``object.__setattr__`` still reaches these fields; that is arbitrary
        in-process code execution, which no Python object can defend against and
        which this boundary does not claim to stop. But such a write also changes
        the payload fingerprint, so :meth:`is_formal_evidence` fails closed on
        the resulting mismatch even if the guard is bypassed.
        """
        if name == "_identity" and "_identity" in self.__dict__:
            raise AttributeError(
                "Model identity is immutable; model_name is display metadata and "
                "must not be used to change eligibility policy"
            )
        if (
            name in _FROZEN_AFTER_AUTH
            and "_identity" in self.__dict__
            and self.__dict__.get("_authorized", False)
        ):
            raise AttributeError(
                f"ValuationResult is finalized; {name!r} is verdict-bearing and "
                "cannot be rewritten. Build a new result and revalidate it."
            )
        object.__setattr__(self, name, value)

    def __copy__(self) -> "ValuationResult":
        """A shallow copy is a *different* result and carries no authorization.

        ``copy.copy`` on a plain object shares ``__dict__`` values by reference,
        which is how the R2 exploit inherited the issued identity *and* how a
        clone could corrupt the original through a shared ``breakdown``. This
        override gives the clone its own copies of the payload containers so a
        mutation on the clone cannot reach back into the original, while the
        immutable identity object is shared (so ``model_name`` still displays
        sensibly). The clone is deliberately not registered, so
        :meth:`is_formal_evidence` refuses it until a trusted path revalidates
        the whole result and issues fresh authorization.
        """
        return self._clone(share_identity=True)

    def __deepcopy__(self, memo: Dict[int, Any]) -> "ValuationResult":
        """A deep copy is a new result with a new (therefore unissued) identity."""
        return self._clone(share_identity=False, memo=memo)

    def _clone(
        self, *, share_identity: bool, memo: Optional[Dict[int, Any]] = None
    ) -> "ValuationResult":
        """Copy the payload into a fresh, unauthorized result.

        Payload containers are deep-copied in both modes: a shared mutable
        container would let a clone corrupt the original, which is a
        cross-object integrity failure even though it cannot grant standing.
        """
        import copy as _copy

        memo = {} if memo is None else memo
        clone = type(self).__new__(type(self))
        memo[id(self)] = clone
        for key, value in self.__dict__.items():
            if key == "_identity":
                object.__setattr__(clone, key, value if share_identity
                                   else _copy.deepcopy(value, memo))
            elif key in {
                "_authorized",
                "_qualification_authority",
                "_qualification_execution",
                "_qualification_context",
                "_qualified_snapshot",
                "_qualification_evidence",
                "_qualification_cutoff",
                "_execution_lease_token",
                "_execution_provenance",
                "_final_qualification",
            }:
                # A clone never inherits the in-process execution record or the
                # evidence capability behind it.
                object.__setattr__(clone, key, False if key == "_authorized" else None)
            else:
                object.__setattr__(clone, key, _copy.deepcopy(value, memo))
        # A copied result never carries a displayable SOLVED claim. Even if the
        # copy somehow retained a stale serialized status, the clone is not
        # authorized and must not present itself as final.
        cloned_breakdown = getattr(clone, "breakdown", None)
        if isinstance(cloned_breakdown, dict):
            if "final_status" in cloned_breakdown:
                cloned_breakdown["final_status"] = "UNQUALIFIED"
            cloned_breakdown.pop("final_qualification", None)
        return clone

    def __getstate__(self) -> Dict[str, Any]:
        """Serialization carries the payload but never the authorization.

        A serialized status is a display snapshot, never authority. It is
        demoted so a consumer that reads the field without revalidating cannot
        inherit a stale SOLVED claim.
        """
        state = dict(self.__dict__)
        state["_authorized"] = False
        for key in (
            "_final_qualification",
            "_qualification_authority",
            "_qualification_execution",
            "_qualification_context",
            "_qualified_snapshot",
            "_qualification_evidence",
            "_qualification_cutoff",
            "_execution_lease_token",
            "_execution_provenance",
        ):
            state[key] = None
        breakdown = state.get("breakdown")
        if isinstance(breakdown, dict):
            snapshot = dict(breakdown)
            if "final_status" in snapshot:
                snapshot["final_status"] = "UNQUALIFIED"
            snapshot.pop("final_qualification", None)
            state["breakdown"] = snapshot
        return state

    def __setstate__(self, state: Dict[str, Any]) -> None:
        """A deserialized result is untrusted until revalidated end-to-end."""
        for key, value in state.items():
            object.__setattr__(self, key, value)
        object.__setattr__(self, "_authorized", False)
        object.__setattr__(self, "_identity", _UNTRUSTED_IDENTITY)

    @property
    def identity(self) -> "ModelIdentity":
        """The immutable identity used for every security decision."""
        return self._identity

    def is_success(self) -> bool:
        """Did the model produce a number? True for SOLVED *and* APPROXIMATE.

        This is a *calculation completion* test, not a valuation-eligibility
        test. An APPROXIMATE result can be a diagnostic figure that must never
        be published as a formal target — see :meth:`is_formal_evidence`.

        T12.1.4R3.5.1 — the test is ``is``, not ``in``. This method is the
        *grant* half of the status decision and it runs before the payload type
        policy (``is_formal_evidence`` calls it first), so an equality test here
        would let a caller-supplied object that merely *claims* equality with
        ``SolverStatus.SOLVED`` read as a completed calculation — and would run
        that object's ``__eq__`` inside the security path (R3.5.1 finding R-1).
        Identity means only the project's own enum members qualify.
        """
        status = self.status
        return status is SolverStatus.SOLVED or status is SolverStatus.APPROXIMATE

    def _formal_identity(self) -> Optional[str]:
        """Canonical model identity from the immutable identity token.

        Deprecated shim retained for callers that read the canonical string;
        every security decision now goes through :attr:`identity`, which cannot
        be changed after construction. Returns ``None`` only when the identity
        is empty — a result that does not name its producer cannot inherit any
        model's standing.
        """
        canonical = self._identity.canonical
        return canonical or None

    def is_formal_evidence(self) -> bool:
        """May this value be used as *formal* evidence (consensus, target)?

        ``is_success()`` answers "was a number produced?"; this answers "does
        that number have formal standing?". The two are deliberately separate:
        an APPROXIMATE diagnostic result is a successful calculation whose
        figure is for context only, so ``is_success() is True`` and
        ``is_formal_evidence() is False``.

        The verdict is read from result state, never from one boolean a caller
        could set:

        * the **immutable identity** (T12.1.4R) must be *trusted* — issued by a
          registered model class at execution time. It is not derived from
          ``model_name`` and cannot be supplied by a caller, so rewriting
          ``model_name`` changes the display label and nothing else, and a
          hand-built or ``replace``-cloned result carries no standing at all. An
          empty, non-string or unregistered name fails closed: a result that
          cannot prove which model produced it cannot inherit any model's
          standing;
        * ``status`` must be a completion state (not a refusal/block);
        * the model must not self-declare ``display_only`` — the flag a
          fail-closed model raises when its inputs reconcile arithmetically but
          lack independent evidence;
        * if the model declares ``formal_evidence``, that declaration must be
          True (SOTP sets it False for any set whose multiples are unattested).

        Flipping a *single* persisted flag therefore cannot manufacture
        eligibility: ``display_only=True`` alone still refuses, and
        ``formal_evidence=True`` alone is overridden by a ``display_only``
        declaration.

        **SOTP is gated by identity, not by breakdown keys (T12.1.3).** A
        segment-sum result is formal only if it carries a verifier-issued
        assessment. That requirement is keyed off the SOTP *identity*, so
        deleting the ``segments_detail`` / ``segment_provenance`` /
        ``display_only`` keys from ``breakdown`` — all of which are mutable
        reporting data — no longer turns a stripped SOTP result into evidence.

        When a model records a segment-provenance assessment, that assessment is
        authoritative and is re-consulted here: a set whose multiples are
        unattested can never be formal, no matter what booleans a caller
        rewrites.

        Caliber comparability (``peer_valid``) is a *separate* dimension,
        enforced by the comparability gate in
        :mod:`analysis.model_agreement`, so a forged attestation still cannot
        reach the median.
        """
        if not self.is_success():
            return False
        ident = self._identity
        if not ident.is_trusted:
            # Not issued by a registered model class: hand-built, cloned by
            # ``replace``, deserialized, or named something unregistered.
            return False
        # T12.1.4R3 — authorization is bound to THIS result object, not merely to
        # the identity it holds. A genuine issued identity must not authorize a
        # different object (``copy.copy`` shares it) or a payload that changed
        # after finalization. The check re-resolves the weakref owner and
        # recomputes the complete payload fingerprint, so both the clone and the
        # in-place mutation paths fail closed here.
        if not _is_authorized_result(self):
            return False
        breakdown = self.breakdown or {}
        if breakdown.get("display_only") is True:
            return False
        if "formal_evidence" in breakdown and breakdown.get("formal_evidence") is not True:
            return False
        provenance = self.evidence_authority
        if provenance is None:
            # SOTP results *are* the segment models: formal standing requires the
            # verifier-issued assessment. Its absence fails closed regardless of
            # what the mutable breakdown says — this is the identity check that
            # closes the key-stripping laundering path.
            if ident.is_sotp:
                return False
            # Any other model that still records segment evidence must record
            # the assessment that vouched for it; a stripped one fails closed.
            if "segments_detail" in breakdown or "segment_provenance" in breakdown:
                return False
            return True
        # ---- Provenance gate (T12.1.1) --------------------------------------
        # The verdict is taken from the immutable assessment object, never from
        # ``breakdown["segment_provenance"]`` — that is a mutable reporting dict
        # a caller can rewrite. A hand-built look-alike, an assessment lifted
        # from another result, or one left over after the segment changed all
        # fail closed.
        #
        # T12.1.4 — authority is bound to identity. A segment assessment is
        # SOTP's authority; it cannot authorise any other model (a DCF result
        # carrying an SOTP receipt is a transplant) and no other model's
        # authority can authorise SOTP. Both directions fail closed here.
        if not ident.is_sotp:
            return False
        from analysis.segment_provenance import SegmentProvenanceAssessment

        if not isinstance(provenance, SegmentProvenanceAssessment):
            return False
        if not provenance.is_intact():
            # A verdict-bearing field changed after the seal was set, or the
            # object was never sealed. ``frozen=True`` does not stop
            # ``object.__setattr__`` on a nested segment; the seal does.
            return False
        if not provenance.matches_segment_payload(breakdown.get("segments_detail")):
            return False
        # Recomputed from the segment primitives on every call; the cached
        # ``all_formally_eligible`` field is never read.
        if not provenance.formal_eligibility():
            return False
        return True

    @property
    def is_share_basis_blocked(self) -> bool:
        """True when a per-share figure was withheld because the share basis is
        unsound. Distinguishes a data-identity block from a math outcome."""
        return self.status is SolverStatus.SHARE_BASIS_UNVERIFIED

    @property
    def is_price_basis_blocked(self) -> bool:
        """True when a per-share figure was withheld because the market (price)
        basis is invalid — a future/stale quote or a future share count. A
        data-identity block, distinct from a math outcome."""
        return self.status is SolverStatus.PRICE_BASIS_UNVERIFIED

    def summary(self) -> str:
        status_text = _status_label(self.status)
        if not self.is_success():
            return f"{self.model_name}: {status_text} - {'; '.join(self.notes) if self.notes else 'N/A'}"
        pps = f"${self.value_per_share:,.2f}" if self.value_per_share is not None else "N/A"
        return f"{self.model_name}: {pps}/share ({status_text})"


def share_basis_gate(data: Any, *, share_profile: Any = None):
    """Return the :class:`BasisAssessment` for ``data`` (single gate logic).

    This is the ONE place the share-basis decision is made. ``ValuationModel.run``
    and every scenario entry point call it (directly or through
    :func:`apply_share_basis_gate`), so there is never a second, divergent copy
    of the blocking rule.

    ``share_profile`` is an optional :class:`data.share_class.ShareClassProfile`
    (NOT the business ``CompanyProfile``): it only carries already-known class
    evidence. When omitted the profile is built from ``data``.
    """
    from data.share_class import assess_share_basis

    return assess_share_basis(data, profile=share_profile)


def price_basis_gate(data: Any, *, valuation_cutoff: Any = None):
    """Return the :class:`PriceBasisAssessment` for ``data`` (single gate logic).

    The ONE place the price-basis temporal decision is made. ``ValuationModel.run``
    and every scenario/sensitivity entry point call it, so there is never a second
    copy of the rule.

    ``valuation_cutoff`` semantics (T18-A08):
    * ``None`` — a *direct/test* caller made no cutoff claim. Default to a single
      live clock read for backward compatibility (this is the documented
      primitive behaviour). **Production orchestration never relies on this**: it
      passes one canonical cutoff captured once per task.
    * supplied — it must be a canonical-UTC instant; a naive/non-UTC/string/
      subclass cutoff raises :class:`CutoffError` rather than being silently
      coerced (an invalid cutoff must not decide future/stale).
    """
    from analysis.price_basis_qualification import (
        assess_price_basis,
        canonical_utc_cutoff,
        live_valuation_cutoff,
    )

    if valuation_cutoff is None:
        valuation_cutoff = live_valuation_cutoff()
    else:
        valuation_cutoff = canonical_utc_cutoff(valuation_cutoff)
    return assess_price_basis(data, valuation_cutoff=valuation_cutoff)


def apply_share_basis_gate(
    data: Any, result: ValuationResult, *, share_profile: Any = None
) -> ValuationResult:
    """Fail-closed: withhold a per-share number when the share basis is unsound.

    Every valuation path divides an equity value by ``shares_outstanding`` and
    compares the quotient to ``current_price``. If the count and the price are in
    different units or share classes (Berkshire's Class-A-equivalent count vs a
    Class-B quote), the model still "converges" — to a number wrong by a constant
    factor, reported as SOLVED. This gate demotes any such result to
    ``SHARE_BASIS_UNVERIFIED`` (a data-identity block, *not* a math outcome) and
    withholds the value entirely.

    A result that produced no per-share figure is returned untouched: models that
    legitimately decline are not relabelled, and the gate never upgrades a status.
    The structured verdict is attached to ``result.share_basis`` either way, so a
    consumer reads one machine-readable object instead of parsing a note.
    """
    assessment = share_basis_gate(data, share_profile=share_profile)
    result.share_basis = assessment.describe()
    if result.value_per_share is None:
        return result
    if not assessment.blocks_per_share:
        return result
    result.notes = list(result.notes or []) + [assessment.note()]
    # A wrong per-share number must not survive as SOLVED *or* Approximate: both
    # are "usable valuation" promises. Withhold the value entirely.
    result.status = SolverStatus.SHARE_BASIS_UNVERIFIED
    result.value_per_share = None
    return result


def apply_price_basis_gate(
    data: Any, result: ValuationResult, *, valuation_cutoff: Any = None
) -> ValuationResult:
    """Fail-closed: withhold a per-share figure whose market basis is invalid.

    The share-class gate refuses a per-share figure when price and count are in
    different *classes* or units. This gate closes the *temporal* gap it cannot
    see: a quote dated after the valuation cutoff (look-ahead), a quote older than
    the freshness window (stale), or a share count whose effective date is after
    the cutoff (future shares). A live quote carries no quote timestamp in this
    repo, so absence is recorded as ``UNVERIFIABLE`` on ``result.price_basis`` but
    does **not** block — only a *definite* temporal violation does.

    A result that produced no per-share figure is returned untouched: a model that
    legitimately declines is not relabelled. The gate never upgrades a status, and
    never assigns SOLVED — it can only withhold a number.
    """
    assessment = price_basis_gate(data, valuation_cutoff=valuation_cutoff)
    result.price_basis = assessment.describe()
    if result.value_per_share is None:
        return result
    if not assessment.blocks_per_share:
        return result
    result.notes = list(result.notes or []) + [assessment.note()]
    # A future/stale quote or future share count is a data-identity defect, not a
    # math outcome. Withhold the value and report it as an unverified market basis.
    result.status = SolverStatus.PRICE_BASIS_UNVERIFIED
    result.value_per_share = None
    return result


#: Keyword names that would let a caller supply trust rather than valuation
#: input. Matched case-insensitively on the *name*, and also against a small set
#: of normalised aliases, so ``verifier`` / ``source_verifier`` /
#: ``segmentVerifier`` / ``evidence-authority`` are all refused. These are
#: refused outright (``TypeError``) rather than ignored: silently dropping a
#: caller's resolver makes them believe their verifier took effect, which is a
#: worse failure than a loud one.
_SECURITY_KWARG_NAMES = frozenset({
    "verifier",
    "source_verifier",
    "segment_verifier",
    "evidence_authority",
    "evidence_verifier",
    "issuance",
    "issuance_receipt",
    "receipt",
    "signing_key",
    "signing_authority",
    "trusted_verifier",
    "fact_source",
    "verified_fact_source",
    "provenance_assessment",
    "segment_provenance",
    "evidence",
})

#: Substrings that mark a keyword as security-related even when it is a name
#: this list has not seen. Kept narrow: they must not catch a legitimate driver
#: such as ``beta`` / ``roe_override`` / ``segments`` / ``multiple``.
_SECURITY_KWARG_MARKERS = ("verifier", "issuance", "signing", "evidence_author")


def _normalise_kwarg_name(name: str) -> str:
    """Casefold and drop separators so ``sourceVerifier`` == ``source_verifier``."""
    return "".join(ch for ch in str(name).casefold() if ch.isalnum())


#: Normalised once so ``evidence-authority`` (→ ``evidenceauthority``) matches
#: the same entry as ``evidence_authority``.
_SECURITY_KWARG_NORMALISED = frozenset(
    _normalise_kwarg_name(n) for n in _SECURITY_KWARG_NAMES
)


def _reject_security_kwargs(kwargs: Dict[str, Any], *, where: str) -> None:
    """Raise if ``kwargs`` carries a security-related injection attempt.

    A caller cannot pass trust through a valuation input: a verifier decides
    whether evidence is real, so accepting one would let the caller supply both
    the claim and its verdict. Unknown security-shaped keywords are refused
    rather than ignored, and the message names the offending key so the caller
    learns their input did not take effect.
    """
    for key in kwargs:
        if not isinstance(key, str):
            continue
        normalised = _normalise_kwarg_name(key)
        if normalised in _SECURITY_KWARG_NORMALISED:
            raise TypeError(
                f"{where} received security-related argument {key!r}: a trusted "
                "dependency such as a verifier or evidence authority is not "
                "valuation input, and no supported interface accepts one"
            )
        if any(marker in normalised for marker in _SECURITY_KWARG_MARKERS):
            raise TypeError(
                f"{where} received security-related argument {key!r}: a trusted "
                "dependency is not valuation input, and arguments whose names "
                "imply a verifier, issuance, signing authority or evidence "
                "authority are refused"
            )


def _guard_security_kwargs(fn: Any) -> Any:
    """Wrap ``fn`` so every call rejects security keywords and stamps identity.

    Stamping here (rather than in each model) is what makes attribution
    unforgeable: the identity comes from ``type(self).NAME``, a class-level
    :class:`~config.ModelName` constant, never from the caller, the result's
    ``model_name``, or the ``breakdown`` payload. A model class that does not
    declare a registered ``NAME`` stamps nothing, so its results stay untrusted
    and can never be formal evidence.
    """

    @functools.wraps(fn)
    def wrapper(self: Any, data: Any, profile: Any, **kwargs: Any):
        _reject_security_kwargs(kwargs, where=f"{type(self).__name__}.{fn.__name__}")
        result = fn(self, data, profile, **kwargs)
        if isinstance(result, ValuationResult):
            _stamp_identity(result, _trusted_identity_of(self))
            # ``run`` calls ``calculate`` and then mutates the result further
            # (validation notes, the share-basis gate). Authorizing inside that
            # window would freeze a half-built payload, so ``run`` defers
            # authorization and performs it once, after its last mutation.
            if not getattr(self, "_defer_authorization", False):
                _authorize_result(result)
        return result

    wrapper._uv_guarded = True  # type: ignore[attr-defined]
    return wrapper


class ValuationModel(ABC):
    """Abstract base class for all valuation models."""

    NAME: ModelName = ModelName.DCF

    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        # Every concrete model gets the security-kwarg guard, including models
        # written later: wrapping at class-creation time is the only way to make
        # the check unforgettable. ``calculate`` is wrapped because the scenario
        # and Monte Carlo layers call it directly (they vary drivers per draw,
        # which ``run`` cannot express), so guarding ``run`` alone would leave
        # those paths open.
        #
        # The same wrapper stamps the trusted identity: a result a model returns
        # is attributed to *this* model class, not to whatever name the caller
        # or the result carries. Stamping in the wrapper covers both ``run`` and
        # the direct ``calculate`` paths, so a scenario result is attributed the
        # same way as a routed one.
        for attr in ("calculate", "run"):
            fn = cls.__dict__.get(attr)
            if fn is None or getattr(fn, "_uv_guarded", False):
                continue
            setattr(cls, attr, _guard_security_kwargs(fn))

    def __init__(self, name: Optional[str] = None) -> None:
        self.model_name = (name or self.NAME.value) if self.NAME else "Unknown"

    @abstractmethod
    def applicability_check(self, data: Any, profile: Any) -> tuple[bool, List[str]]:
        """Return (is_applicable, reasons_if_not)."""
        ...

    @abstractmethod
    def calculate(self, data: Any, profile: Any, **kwargs) -> ValuationResult:
        """Compute valuation and return structured result."""
        ...

    def run(self, data: Any, profile: Any, **kwargs) -> ValuationResult:
        """Full pipeline: enforce eligibility, check applicability, run, validate, gate.

        Eligibility is enforced *first* and at this boundary, not only in the
        router. The scenario and Monte Carlo layers call models directly (they
        vary drivers per draw, which ``run`` cannot express), so a router-only
        check would leave those paths unguarded — which is exactly how an insurer
        (CB) came to report three Bank RIM scenarios and a Bank RIM Monte Carlo.

        Order matters: the instrument-level share-basis check runs before the
        eligibility check, because a wrong share count invalidates every model's
        per-share output regardless of whether that model was authorized. Both
        are data-identity verdicts and neither upgrades a status.

        ``kwargs`` is screened by :func:`_reject_security_kwargs` at every
        concrete model (installed by :meth:`__init_subclass__`), so this method
        never forwards a security-shaped argument into ``calculate``.
        """
        _reject_security_kwargs(kwargs, where=f"{type(self).__name__}.run")
        # T18-A08: the valuation cutoff is a *task* input, captured once by the
        # orchestrator and threaded to every model. ``run`` consumes it here and
        # forwards it to the price-basis gate, so no model reads the clock and
        # every model in one task is judged against the same instant. It is
        # popped so it is never passed into ``calculate`` (which has no such
        # parameter). ``None`` keeps the direct/test caller's live default.
        valuation_cutoff = kwargs.pop("valuation_cutoff", None)
        qualified_snapshot = kwargs.pop("qualified_snapshot", None)
        qualification_context = kwargs.pop("qualification_context", None)
        basis = share_basis_gate(data)
        # ``run`` mutates the result after ``calculate`` returns, so the guard's
        # per-call authorization is deferred and issued once, at the end.
        self._defer_authorization = True
        try:
            refusal = self._eligibility_refusal(profile)
            if refusal is not None:
                if basis.blocks_per_share and refusal.value_per_share is None:
                    # The share basis is the more fundamental defect: report it, and
                    # keep the eligibility verdict attached so neither is lost.
                    refusal.notes = list(refusal.notes or []) + [basis.note()]
                return _authorize_result(
                    _stamp_identity(refusal, _trusted_identity_of(self))
                )
            ok, reasons = self.applicability_check(data, profile)
            if not ok:
                return _authorize_result(
                    _stamp_identity(
                        ValuationResult(
                            model_name=self.model_name,
                            status=SolverStatus.INSUFFICIENT_DATA,
                            notes=reasons,
                        ),
                        _trusted_identity_of(self),
                    )
                )
            # T25 P0-1: the reverse-DCF evidence gate must run inside
            # ``calculate`` on the same context the final gate later uses.
            # Dropping it here let ``calculate`` solve unbound while ``run``
            # blessed the result with the context as evidence.
            calc_kwargs = dict(kwargs)
            if self.model_name == ModelName.REVERSE_DCF.value:
                if qualification_context is not None:
                    calc_kwargs["qualification_context"] = qualification_context
                if qualified_snapshot is not None:
                    calc_kwargs["qualified_snapshot"] = qualified_snapshot
            result = self.calculate(data, profile, **calc_kwargs)
            result = self._validate(result)
            result = apply_share_basis_gate(data, result)
            result = apply_price_basis_gate(
                data, result, valuation_cutoff=valuation_cutoff
            )
            if self.model_name == ModelName.REVERSE_DCF.value:
                from analysis.final_qualification import (
                    _begin_result_execution,
                    _end_result_execution,
                    _finalize_result,
                    _issue_execution_provenance,
                )

                _run_provenance = _issue_execution_provenance(result)
                object.__setattr__(result, "_execution_provenance", _run_provenance)
                _lease_token = _begin_result_execution(result, provenance=_run_provenance)
                try:
                    _finalize_result(
                        result,
                        data,
                        valuation_cutoff=valuation_cutoff,
                        qualification_context=qualification_context,
                        qualified_snapshot=qualified_snapshot,
                        _execution_token=_lease_token,
                    )
                except Exception as exc:  # noqa: BLE001 - final gate fails closed
                    if isinstance(getattr(result, "breakdown", None), dict):
                        result.breakdown["final_qualification"] = {
                            "schema_version": "t29-final-qualification-v1",
                            "final_status": "DATA_ERROR",
                            "reason": f"final qualification failed: {type(exc).__name__}: {exc}",
                        }
                        result.breakdown["final_status"] = "DATA_ERROR"
                finally:
                    _end_result_execution(result, _lease_token)
            return _authorize_result(
                _stamp_identity(result, _trusted_identity_of(self))
            )
        finally:
            self._defer_authorization = False

    def _eligibility_refusal(self, profile: Any) -> Optional[ValuationResult]:
        """Return a refusal result when routing has not authorized this model.

        A profile with no ``applicable_models`` list is *not* an exemption from
        the share-basis gate — but it does mean the caller never routed, so there
        is no eligibility claim to contradict. Synthetic profiles in tests
        therefore keep working without declaring a model set, while any profile
        that *did* route is held to its own decision.
        """
        from analysis.model_eligibility import (
            IDENTITY_BLOCK_STATUS,
            classification_unverified,
            participates_in_routing_contract,
        )

        if classification_unverified(profile):
            return ValuationResult(
                model_name=self.model_name,
                status=IDENTITY_BLOCK_STATUS,
                notes=[
                    "业务身份证据不足（PENDING_VALIDATION）：未建立可执行的模型资格，"
                    f"拒绝执行 {self.model_name}"
                ],
            )
        if not participates_in_routing_contract(profile):
            return None
        from analysis.model_eligibility import check_model_eligibility

        verdict = check_model_eligibility(profile, self.model_name)
        if verdict.eligible:
            return None
        return ValuationResult(
            model_name=self.model_name,
            status=verdict.status,
            notes=[verdict.note()],
        )

    def _validate(self, result: ValuationResult) -> ValuationResult:
        if result.value_per_share is not None:
            if result.value_per_share < 0:
                result.notes.append("Warning: negative value/share; model likely misapplied")
            elif result.value_per_share == 0:
                result.notes.append("Warning: zero value/share")
            elif result.value_per_share > 1e6:
                result.notes.append("Warning: extremely high value/share; sanity check inputs")
        return result


# T12.1.4R3.3 Phase 4 — freeze the serializer registry (R3.2 Finding D-1).
# The dict is rebuilt here and rebound to a read-only proxy, so an application
# call path can no longer install or replace a serializer by item assignment.
# This is a containment measure, not a proof of unreachability: code that can
# rewrite module globals can rebind ``_APPROVED_SERIALIZERS`` itself. It does
# close the ordinary-API path (``models.base._APPROVED_SERIALIZERS[X] = ...``)
# that previously turned a constant projection into a valid fingerprint.
_APPROVED_SERIALIZERS = _IdentitySerializerRegistry(
    ((ShareCount, (lambda value: value.as_dict())),)
)


__all__ = [
    "ValuationModel", "ValuationResult", "ValuationAssumption", "ModelIdentity",
    "ShareCount", "ShareCountBasis", "make_share_count", "make_comparability",
]
