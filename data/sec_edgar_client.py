"""data/sec_edgar_client.py — read-only SEC EDGAR acquisition with raw evidence.

Why this module exists
----------------------
T18-A03 needs a *reproducible, as-filed* SEC data foundation. The central
failure mode this module is built to prevent is the one that silently poisons a
backtest: turning a network error (403, 429, timeout, truncated body, malformed
JSON) into an "empty but successful" dataset, so that "no data" becomes
indistinguishable from "no such company" or "the request was refused".

To make that impossible, every acquisition returns a :class:`SecOutcome` whose
``status`` is explicit. A non-200 response is never ``OK``; a malformed body is
never ``OK``; an empty body is never ``OK``. Callers must check ``outcome.ok``.
There is no code path that returns an empty payload in place of a failure.

Evidence, not just data
-----------------------
When a request succeeds (or even fails with a body), the *original response
bytes* are preserved verbatim and content-addressed by their SHA-256. Evidence
is write-once: an existing payload is never overwritten. Re-fetching a URL that
returns *different* bytes does not replace the earlier capture — it is recorded
as a separate record, and :meth:`SecRawEvidenceStore.divergences` surfaces it as
a reproducibility-gate failure rather than a silent substitution.

What this module deliberately does NOT do
-----------------------------------------
* It does not extract facts, resolve concepts, or build PIT observations
  (that is M2/M3/M4).
* It does not decide anything about SOLVED status or valuation.
* It does not authenticate SEC origin. TLS verification (optionally with a
  controlled CA bundle) authenticates a certificate chain and hostname, not the
  authorship of the bytes and not an SEC-issued signature.
* It does not capture SPKI/peer-certificate fingerprints in the controlled
  profile: the required HTTP client does not expose peer-certificate metadata
  through a stable public API, so T339 deliberately leaves SPKI pinning disabled
  rather than depending on undocumented internals.

SEC data is external untrusted input. Nothing here executes, evaluates, or
follows instructions found inside a retrieved document; the bytes are treated
purely as data to be hashed, stored, and later parsed by a strict reader.

Trust model (T351/F5)
---------------------
The transport-authorization checks below defend against *caller-controlled
data and transports*: an injected HTTP client, a fabricated ``CONTROLLED``
label, a substituted transport builder, or a transport reached through the
non-SEC wrapper. They are **not** an isolation boundary against arbitrary
malicious code already executing inside this process. Python gives no such
guarantee: any in-process caller can import ``httpx`` directly, call
``object.__setattr__``, or invoke :func:`_authorize_production_transport`
itself. Underscore prefixes are a naming convention, not access control.

What the grant therefore promises is narrower and checkable: production
acquisition needs a transport produced by the factory from a validated TLS
policy, the grant is bound to that exact instance and to the builder that was
in force when it was issued, and every fetch re-verifies the live CA digest and
configuration. A test double must opt in explicitly
(:func:`authorize_test_transport`) and still cannot satisfy production
acquisition. Treat "the application process is compromised" as outside scope;
the external untrusted input (SEC bytes) is in scope and is handled as data.

T356 threat model for the external wrapper
------------------------------------------
The wrapper is a *supported-API* boundary, not a sandbox. A public method never
returns the raw client, and the wrapper refuses SEC targets and SEC redirects.
Python nonetheless allows same-process introspection of a closure
(``type(wrapper).__init__.__closure__``) and can recover the raw ``httpx``
client. That is outside the supported-API threat model and is documented rather
than described as unreachable. A process-isolation requirement needs a
process/native boundary; name mangling, closures and private attributes are not
one.
"""
from __future__ import annotations

import contextlib
import contextvars
import hashlib
import json
import os
import re
import threading
import time
import weakref
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Dict, FrozenSet, List, Optional, Tuple
from urllib.parse import urljoin, urlsplit

from config import get_logger

log = get_logger("data.sec_edgar_client")

#: Schema version of the manifest record. Bumped when the record shape changes,
#: so old manifests are never silently re-interpreted under new semantics.
MANIFEST_SCHEMA_VERSION = "1"

#: Explicitly marked User-Agent for offline unit tests only. It carries no real
#: contact address and MUST NOT be used for live network access; tests pass it
#: deliberately so the production contact requirement stays enforced elsewhere.
TEST_USER_AGENT = "ValuationEngine-Audit/1.0 (offline-test; no network)"

#: Placeholder contact domains that are never a real contact address.
_PLACEHOLDER_CONTACT_DOMAINS = ("example.com", "example.org", "example.net",
                                "localhost", "test.local")
#: A minimal sanity check for a contact address embedded in the UA.
_CONTACT_RE = re.compile(r"[A-Za-z0-9._%+\-]+@([A-Za-z0-9.\-]+\.[A-Za-z]{2,})")

#: SEC fair-access guidance: stay under 10 requests/second. 0.11s between
#: requests keeps us safely below that. Configurable for tests.
DEFAULT_MIN_INTERVAL_SECONDS = 0.11

#: Hard byte cap for a single bounded raw fetch when the caller passes none.
DEFAULT_MAX_RAW_BYTES = 32 * 1024 * 1024


class SecTlsProfile(str, Enum):
    """Transport trust profile.

    ``OFF`` preserves the legacy client exactly. ``CONTROLLED`` pins the CA bundle
    and disables ambient environment trust/proxies; it is a CA-restricted profile,
    not an SEC-specific SPKI pin.
    """

    OFF = "OFF"
    CONTROLLED = "CONTROLLED"


class SecTlsConfigError(RuntimeError):
    """Controlled TLS configuration is missing or invalid (fail closed)."""


#: Hosts actually used by the SEC acquisition paths in this repository.
SEC_TLS_HOST_ALLOWLIST: FrozenSet[str] = frozenset({"data.sec.gov", "www.sec.gov"})

ENV_SEC_TLS_PROFILE = "UVE_SEC_TLS_PROFILE"
ENV_SEC_CA_BUNDLE = "UVE_SEC_CA_BUNDLE"
ENV_SEC_TLS_TIMEOUT = "UVE_SEC_TLS_TIMEOUT_SECONDS"


#: Explicit opt-in marker for an in-process test transport. Never set by
#: production code. ``PYTEST_CURRENT_TEST`` is set by pytest for the duration of
#: each test item and is treated the same way.
ENV_SEC_TEST_TRANSPORT = "UVE_SEC_TEST_TRANSPORT"


#: Explicit, in-code test-seam activation depth (T351/F2 / T356).
#:
#: Environment variables used to activate the seam, which made process state an
#: authorization input: any deployment (or any test harness) exporting
#: ``UVE_SEC_TEST_TRANSPORT=1`` -- or merely running under pytest, which sets
#: ``PYTEST_CURRENT_TEST`` -- disabled transport authorization entirely. The seam
#: is now reachable only by an explicit call, so no environment variable can
#: widen it.
#:
#: T356: the seam is a ``ContextVar``, not ``threading.local``. A context
#: variable is copied into child tasks created while it is set, but it is not
#: shared with sibling tasks created outside that context. This matches the
#: explicit test-only semantics and prevents a sibling asyncio task on the same
#: thread from observing an open evidence seam. The seam confers no transport
#: authority (see :func:`test_sec_seam`).
_TEST_SEAM: "contextvars.ContextVar[int]" = contextvars.ContextVar(
    "sec_test_seam_depth", default=0
)


@contextlib.contextmanager
def test_sec_seam() -> "Any":
    """Explicit test-only seam for *evidence* injection (not authorization).

    Inside this block the SEC acquisition modules accept an injected client for
    evidence transport. It confers **no** transport authorization: a production
    client still needs a factory grant, and :func:`fetch_sec_bounded` is
    unaffected. Environment variables never activate it.

    T356: a context variable is task-local for tasks created outside the seam.
    Child tasks created inside the seam inherit it; that is intentional and is
    safe because the seam never authorizes a production transport.
    """
    token = _TEST_SEAM.set(_TEST_SEAM.get() + 1)
    try:
        yield
    finally:
        _TEST_SEAM.reset(token)


def sec_test_seam_active() -> bool:
    """Whether an *evidence-injection* seam is open (never an authorization).

    The seam is reachable only through an explicit :func:`test_sec_seam` block.
    Process environment markers deliberately do **not** activate it: they are
    deployment state, not a test capability. This blocks the T346 residual where
    ``UVE_SEC_TEST_TRANSPORT=1`` or ``PYTEST_CURRENT_TEST`` could open an
    evidence-injection path in a production process.

    The seam still confers no transport authority: production acquisition
    (:func:`fetch_sec_bounded`) and capability issuance refuse injected clients
    independently of this predicate.
    """
    return bool(_TEST_SEAM.get())



#: Explicitly test-authorized transports (T351/F2). ``fetch_raw_bounded`` accepts
#: these so a suite can drive a socket double; ``fetch_sec_bounded`` and
#: :func:`_require_production_authorization` never do.
_TEST_TRANSPORTS: Dict[int, Any] = {}


def authorize_test_transport(client: Any, *, allow_subclass: bool = False) -> None:
    """Explicitly mark ``client`` as a *test-only* transport.

    Only ``fetch_raw_bounded`` honours this, and only because a test asked for it
    in code. Production acquisition (:func:`fetch_sec_bounded`) refuses
    test-authorized transports, so this can never mint production authority.

    ``allow_subclass`` exists for mutation tests that subclass the client to
    disable one branch. It relaxes *this test-only* check only: production
    authorization still refuses subclasses outright.
    """
    if not (type(client) is SecEdgarClient
            or (allow_subclass and isinstance(client, SecEdgarClient))):
        raise SecTransportAuthorizationError(
            "only a SecEdgarClient can be test-authorized"
        )
    with _TRANSPORT_LOCK:
        # A production grant and a test grant are disjoint authorization
        # classes.  Allowing the same object into both made the test-only
        # early-return in ``_transport_denial`` a production bypass.
        if id(client) in _AUTHORIZED_TRANSPORTS:
            raise SecTransportAuthorizationError(
                "a production-authorized transport cannot be test-authorized"
            )
        _TEST_TRANSPORTS[id(client)] = client
    # T356: test authorization is an immutable origin downgrade. A client that
    # was constructed as a production candidate may be used for a test, but it
    # can never be promoted back to production authority afterwards.
    if getattr(client, "_origin", None) != "test":
        object.__setattr__(client, "_origin", "test")


def _is_test_transport(client: Any) -> bool:
    with _TRANSPORT_LOCK:
        return _TEST_TRANSPORTS.get(id(client)) is client


@dataclass(frozen=True)
class SecTlsConfig:
    """Resolved transport policy. Built by :func:`resolve_sec_tls_config`.

    This dataclass is **descriptive, not an authorization token**. Constructing
    one — even with ``profile=CONTROLLED`` — grants nothing: production
    authorization is an opaque, factory-issued grant that is re-derived and
    re-verified against live client state (see :func:`fetch_sec_bounded`).
    """

    profile: SecTlsProfile = SecTlsProfile.OFF
    ca_bundle_path: Optional[Path] = None
    host_allowlist: FrozenSet[str] = SEC_TLS_HOST_ALLOWLIST
    timeout_seconds: float = 30.0
    #: sha256 of the CA bundle bytes actually present at resolution time.
    ca_bundle_sha256: Optional[str] = None


class SecTransportAuthorizationError(RuntimeError):
    """A transport was used for production SEC acquisition without authorization."""


def resolve_sec_tls_config(environ: Optional[Dict[str, str]] = None) -> SecTlsConfig:
    """Resolve the controlled TLS profile from the environment.

    Default is ``OFF`` (legacy). ``CONTROLLED`` requires an existing, non-empty CA
    bundle. Unknown profiles and malformed timeouts raise; there is no silent
    fallback to ambient trust.
    """
    env = os.environ if environ is None else environ
    raw_profile = str(env.get(ENV_SEC_TLS_PROFILE, "OFF") or "OFF").strip().upper()
    try:
        profile = SecTlsProfile(raw_profile)
    except ValueError as exc:
        raise SecTlsConfigError(
            f"{ENV_SEC_TLS_PROFILE}={raw_profile!r} is not OFF or CONTROLLED"
        ) from exc

    raw_timeout = str(env.get(ENV_SEC_TLS_TIMEOUT, "30") or "30").strip()
    try:
        timeout = float(raw_timeout)
    except ValueError as exc:
        raise SecTlsConfigError(
            f"{ENV_SEC_TLS_TIMEOUT}={raw_timeout!r} is not a number"
        ) from exc
    if not timeout > 0:
        raise SecTlsConfigError(f"{ENV_SEC_TLS_TIMEOUT} must be positive")

    if profile is SecTlsProfile.OFF:
        return SecTlsConfig(profile=profile, timeout_seconds=timeout)

    raw_bundle = str(env.get(ENV_SEC_CA_BUNDLE, "") or "").strip()
    if not raw_bundle:
        raise SecTlsConfigError(
            f"{ENV_SEC_TLS_PROFILE}=CONTROLLED requires {ENV_SEC_CA_BUNDLE}"
        )
    path = Path(raw_bundle)
    try:
        is_file = path.is_file()
        size = path.stat().st_size if is_file else 0
    except OSError as exc:
        raise SecTlsConfigError(f"CA bundle is not readable: {path}") from exc
    if not is_file or size <= 0:
        raise SecTlsConfigError(f"CA bundle is missing or empty: {path}")
    # Availability is not enough: the *content* must be a usable PEM trust store.
    # The digest is what production authorization pins (and re-verifies on every
    # acquisition), so a bundle swapped after resolution is detected.
    try:
        bundle_bytes = path.read_bytes()
    except OSError as exc:
        raise SecTlsConfigError(f"CA bundle is not readable: {path}") from exc
    if b"-----BEGIN CERTIFICATE-----" not in bundle_bytes:
        raise SecTlsConfigError(f"CA bundle is not a PEM trust store: {path}")
    return SecTlsConfig(
        profile=profile,
        ca_bundle_path=path,
        timeout_seconds=timeout,
        ca_bundle_sha256=hashlib.sha256(bundle_bytes).hexdigest(),
    )

def build_production_sec_client(
    *,
    environ: Optional[Dict[str, str]] = None,
    allow_legacy_off: bool = False,
    **kwargs: Any,
) -> "SecEdgarClient":
    """The single production SEC client factory (the only authorization issuer).

    Production acquisition must be ``CONTROLLED``. A missing/``OFF`` profile is
    refused unless the caller explicitly opts into legacy compatibility with
    ``allow_legacy_off=True`` (an explicitly reviewed legacy deployment only);
    a legacy client is **never** production-authorized, so it cannot reach
    :func:`fetch_sec_bounded`.

    An invalid controlled configuration always raises
    :class:`SecTlsConfigError`. Callers must treat a raise here as a fail-closed
    refusal — never fall back to an ambient HTTP client.

    An injected ``client=`` transport is refused outright: a production SEC
    transport is always built by this function.
    """
    if "client" in kwargs:
        raise SecTransportAuthorizationError(
            "build_production_sec_client does not accept an injected transport"
        )
    # T354/H2-C6: refuse *before* constructing or authorizing anything. The
    # check is against the import-time pin, never against the live attribute.
    substitution = _class_builder_substitution_error()
    if substitution is not None:
        raise SecTransportAuthorizationError(substitution)
    config = resolve_sec_tls_config(environ)
    if config.profile is not SecTlsProfile.CONTROLLED:
        if not allow_legacy_off:
            raise SecTlsConfigError(
                "production SEC acquisition requires "
                f"{ENV_SEC_TLS_PROFILE}=CONTROLLED (OFF is legacy/test-only; "
                "pass allow_legacy_off=True only for an explicitly reviewed "
                "legacy path)"
            )
        # Legacy OFF is deliberately *not* registered: an OFF client can never
        # be authorized for production acquisition.
        return SecEdgarClient(tls_config=config, **kwargs)
    client = SecEdgarClient(tls_config=config, **kwargs)
    _authorize_production_transport(client, config)
    return client


# ---------------------------------------------------------------------------
# Production transport authorization (T347 / H2-C6)
#
# A transport is production-authorized only if *this module* minted an opaque
# grant for that exact object, the object's live state still matches the grant,
# the underlying HTTP transport is the one this object would build itself, and
# the pinned CA bundle content still matches. Constructing ``SecTlsConfig`` — or
# any attribute named ``_authorized`` — grants nothing.
# ---------------------------------------------------------------------------

_TRANSPORT_LOCK = threading.Lock()


@dataclass(frozen=True)
class _TransportGrant:
    """Opaque factory-issued grant. Not constructible outside this module's issuer.

    ``builder`` pins the *class-level* transport builder that was in force when
    the grant was issued (T351/F1). Together with the ownership state and the
    frozen instance attributes this binds the grant to an approved construction
    lifecycle, not merely to a configuration snapshot.
    """

    owner: Any
    fingerprint: str
    ca_bundle_sha256: str
    test_only: bool
    builder: Any = None


_AUTHORIZED_TRANSPORTS: Dict[int, _TransportGrant] = {}
_CURRENT_PRODUCTION_TRANSPORT: Optional["SecEdgarClient"] = None


def _owned_transport_state(client: "SecEdgarClient") -> str:
    """``owned`` only when this object has not been handed a foreign transport."""
    if client._client is None:
        return "owned"
    return "owned" if client._client is client._built_client else "injected"


def _transport_fingerprint(client: "SecEdgarClient", config: SecTlsConfig) -> str:
    """Canonical description of the *actual* transport state (not a declared label)."""
    document = {
        "profile": config.profile.value,
        "ca_path": str(config.ca_bundle_path) if config.ca_bundle_path else None,
        "ca_sha256": config.ca_bundle_sha256,
        "allowlist": sorted(config.host_allowlist),
        "config_timeout": config.timeout_seconds,
        "client_timeout": client._timeout,
        "retries": client._max_retries,
        "backoff": client._backoff,
        "min_interval": client._min_interval,
        "max_response_bytes": client._max_response_bytes,
        "user_agent": client._ua,
        "test_user_agent": bool(getattr(client, "_allow_test_user_agent", False)),
        "transport": _owned_transport_state(client),
        "origin": getattr(client, "_origin", ""),
        "construction_builder": (
            f"{getattr(getattr(client, '_construction_builder', None), '__module__', '')}."
            f"{getattr(getattr(client, '_construction_builder', None), '__qualname__', '')}"
        ),
    }
    return hashlib.sha256(
        json.dumps(document, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def _live_ca_digest(config: SecTlsConfig) -> Optional[str]:
    """Re-read the CA bundle so post-authorization modification is detected."""
    if config.ca_bundle_path is None:
        return None
    try:
        return hashlib.sha256(Path(config.ca_bundle_path).read_bytes()).hexdigest()
    except OSError:
        return None


#: Canonical schema identity for the transport policy bound into provenance.
TRANSPORT_POLICY_SCHEMA = "sec-transport-policy-v1"


def transport_policy_document(client: "SecEdgarClient") -> Dict[str, Any]:
    """Return the deterministic, policy-relevant identity of a client.

    This describes the policy the client will actually use. It is intentionally
    value-free: no certificate contents, credentials or request data are
    included. A digest of this document is bound into the TTM trust bundle (M-1).
    """
    config = client._tls
    builder = getattr(client, "_construction_builder", None)
    if builder is None:
        builder = getattr(type(client), "_build_http_client", None)
    return {
        "schema": TRANSPORT_POLICY_SCHEMA,
        "profile": config.profile.value,
        "ca_bundle_sha256": config.ca_bundle_sha256,
        "host_allowlist": sorted(config.host_allowlist),
        "redirect_policy": "refuse",
        "timeout_seconds": float(client._timeout),
        "config_timeout_seconds": float(config.timeout_seconds),
        "max_retries": int(client._max_retries),
        "backoff_seconds": float(client._backoff),
        "min_interval_seconds": float(client._min_interval),
        "max_response_bytes": int(client._max_response_bytes),
        "transport_implementation": "httpx.Client",
        "origin": getattr(client, "_origin", ""),
        "builder": (
            f"{getattr(builder, '__module__', '')}."
            f"{getattr(builder, '__qualname__', '')}"
            if builder is not None else ""
        ),
    }


def transport_policy_sha256(client: "SecEdgarClient") -> str:
    """SHA-256 over :func:`transport_policy_document`."""
    document = transport_policy_document(client)
    return hashlib.sha256(
        json.dumps(document, sort_keys=True, separators=(",", ":"),
                   ensure_ascii=True).encode("utf-8")
    ).hexdigest()


def _authorize_production_transport(
    client: "SecEdgarClient", config: SecTlsConfig, *, test_only: bool = False,
) -> None:
    """Mint and register a grant for ``client``. Issuer: this module only."""
    if config.profile is not SecTlsProfile.CONTROLLED:
        raise SecTransportAuthorizationError(
            "only a CONTROLLED transport can be production-authorized"
        )
    if _is_test_transport(client):
        raise SecTransportAuthorizationError(
            "a test-authorized transport cannot receive a production grant"
        )
    # T356: construction origin is immutable. A client built while a test
    # builder was installed can never be promoted by restoring the class
    # attribute or by calling the factory again.
    if getattr(client, "_origin", None) != "production_candidate":
        raise SecTransportAuthorizationError(
            "a test-origin transport cannot receive a production grant"
        )
    if getattr(client, "_construction_builder", None) is not _PINNED_PRODUCTION_BUILDER:
        raise SecTransportAuthorizationError(
            "production authorization requires the pinned construction builder"
        )
    substitution = _class_builder_substitution_error()
    if substitution is not None:
        raise SecTransportAuthorizationError(substitution)
    if not config.ca_bundle_sha256:
        raise SecTransportAuthorizationError(
            "production authorization requires a content-pinned CA bundle"
        )
    if _owned_transport_state(client) != "owned":
        raise SecTransportAuthorizationError(
            "production authorization refuses an injected underlying transport"
        )
    if client._ua == TEST_USER_AGENT or getattr(client, "_allow_test_user_agent", False):
        raise SecTransportAuthorizationError(
            "test-only transport cannot be production-authorized"
        )
    grant = _TransportGrant(
        owner=client,
        fingerprint=_transport_fingerprint(client, config),
        ca_bundle_sha256=str(config.ca_bundle_sha256),
        test_only=bool(test_only),
        # The *pinned* implementation, never the live class attribute: a grant
        # must not use whatever happens to be installed as its own reference.
        builder=_PINNED_PRODUCTION_BUILDER,
    )
    global _CURRENT_PRODUCTION_TRANSPORT
    with _TRANSPORT_LOCK:
        _AUTHORIZED_TRANSPORTS[id(client)] = grant
        if not test_only:
            _CURRENT_PRODUCTION_TRANSPORT = client


def _require_production_authorization(client: Any) -> "SecEdgarClient":
    """Refuse anything that is not the exact factory-authorized production client."""
    if type(client) is not SecEdgarClient:  # exact type is the point
        raise SecTransportAuthorizationError(
            "production SEC acquisition requires an authorized SecEdgarClient "
            "(subclasses and arbitrary objects are refused)"
        )
    if _is_test_transport(client):
        raise SecTransportAuthorizationError(
            "test-authorized transports cannot perform production SEC acquisition"
        )
    with _TRANSPORT_LOCK:
        grant = _AUTHORIZED_TRANSPORTS.get(id(client))
    if grant is None or grant.owner is not client or grant.test_only:
        raise SecTransportAuthorizationError(
            "production SEC transport is not factory-authorized"
        )
    if getattr(client, "_origin", None) != "production_candidate":
        raise SecTransportAuthorizationError(
            "production SEC transport has a test-only construction origin"
        )
    if getattr(client, "_construction_builder", None) is not _PINNED_PRODUCTION_BUILDER:
        raise SecTransportAuthorizationError(
            "production SEC transport was not constructed by the pinned builder"
        )
    config = client._tls
    if config.profile is not SecTlsProfile.CONTROLLED:
        raise SecTransportAuthorizationError(
            "production SEC transport lost its CONTROLLED profile"
        )
    if _owned_transport_state(client) != "owned":
        raise SecTransportAuthorizationError(
            "production SEC transport has an injected underlying client"
        )
    # T351/F1: the builder must be the approved one, resolved from the class and
    # not shadowed by an instance attribute. A fingerprint over configuration
    # alone cannot see this: the transport is constructed lazily, so a swapped
    # builder would hand back caller-controlled bytes on the first fetch.
    if "_build_http_client" in getattr(client, "__dict__", {}):
        raise SecTransportAuthorizationError(
            "transport builder was overridden on the instance after construction"
        )
    if getattr(type(client), "_build_http_client", None) is not grant.builder:
        raise SecTransportAuthorizationError(
            _class_builder_substitution_error()
            or "transport builder changed after authorization was issued"
        )
    if client._ua == TEST_USER_AGENT or getattr(client, "_allow_test_user_agent", False):
        raise SecTransportAuthorizationError(
            "test-only transport cannot perform production acquisition"
        )
    if _live_ca_digest(config) != grant.ca_bundle_sha256:
        raise SecTransportAuthorizationError(
            "CA bundle changed after authorization (or is unreadable)"
        )
    if _transport_fingerprint(client, config) != grant.fingerprint:
        raise SecTransportAuthorizationError(
            "production SEC transport configuration changed after authorization"
        )
    return client


#: Authority classification returned by :func:`client_authority`.
AUTHORITY_PRODUCTION = "production"
AUTHORITY_TEST = "test"
AUTHORITY_NONE = "none"


def is_sec_client(client: Any) -> bool:
    """True only for the genuine ``SecEdgarClient`` (exact type, no subclasses).

    T354/H2-C2: "looks like a transport" (an object exposing
    ``fetch_raw_bounded``/``stream``) is not a credential. Acquisition APIs use
    this predicate to refuse duck-typed objects while still accepting a real
    client whose transport was injected by a test — such a client can fetch only
    through its own double and is always marked non-independent downstream.
    """
    return type(client) is SecEdgarClient


def client_authority(client: Any) -> str:
    """Classify ``client``'s transport authority without raising.

    ``production`` — the exact factory-authorized client (may perform SEC
    acquisition and may satisfy production evidence requirements).
    ``test`` — explicitly test-authorized in code (``authorize_test_transport``);
    may issue requests to its own double only, never satisfies production
    requirements and never mints capabilities.
    ``none`` — anything else, including bare clients and injected transports that
    were never test-authorized.

    T354/H2-C1: acquisition APIs that accept a caller-supplied client must
    classify it here instead of trusting the mere presence of a method with the
    right name.
    """
    if not is_sec_client(client):
        return AUTHORITY_NONE
    if _is_test_transport(client):
        return AUTHORITY_TEST
    if getattr(client, "_origin", None) != "production_candidate":
        return AUTHORITY_NONE
    try:
        _require_production_authorization(client)
    except SecTransportAuthorizationError:
        return AUTHORITY_NONE
    except Exception:  # noqa: BLE001 - an unusable client has no authority
        return AUTHORITY_NONE
    return AUTHORITY_PRODUCTION


def require_evidence_client(client: Any, *, what: str = "SEC acquisition") -> None:
    """Fail closed unless an injected evidence client is production/test authorized.

    T356: constructors and production-facing helpers must not accept an arbitrary
    object merely because it exposes a ``fetch_*`` method. ``None`` is allowed
    (the production path builds its own factory-authorized client); an explicit
    test grant is allowed but remains non-production. The explicit test seam is
    the only escape for non-``SecEdgarClient`` doubles.
    """
    if client is None:
        return
    if sec_test_seam_active():
        return
    if client_authority(client) in (AUTHORITY_PRODUCTION, AUTHORITY_TEST):
        return
    raise SecTransportAuthorizationError(
        f"{what} requires the factory-authorized SEC client or an explicit "
        "test authorization/seam"
    )


def reset_production_sec_transport_for_tests() -> None:
    """Drop the cached production transport. Test-only (no production caller)."""
    global _CURRENT_PRODUCTION_TRANSPORT
    with _TRANSPORT_LOCK:
        _AUTHORIZED_TRANSPORTS.clear()
        _TEST_TRANSPORTS.clear()
        _CURRENT_PRODUCTION_TRANSPORT = None


def current_production_sec_transport() -> "SecEdgarClient":
    """Return (building once) the authorized production transport, or raise."""
    with _TRANSPORT_LOCK:
        existing = _CURRENT_PRODUCTION_TRANSPORT
    if existing is not None:
        return _require_production_authorization(existing)
    return _require_production_authorization(build_production_sec_client())


def fetch_sec_bounded(
    url: str,
    *,
    max_bytes: int = DEFAULT_MAX_RAW_BYTES,
    source_id: Optional[str] = None,
) -> "SecOutcome":
    """Fetch one SEC URL through the authorized production transport.

    This is the **only** production SEC acquisition bridge. It takes no client
    argument: the transport is resolved by :func:`current_production_sec_transport`
    and re-authorized on every call. An authorization failure raises
    :class:`SecTransportAuthorizationError` before any transport call, so no SEC
    bytes are returned and no underlying request is dispatched.
    """
    transport = current_production_sec_transport()
    if _is_test_transport(transport):
        raise SecTransportAuthorizationError(
            "test-authorized transports cannot satisfy fetch_sec_bounded"
        )
    return _ORIGINAL_FETCH_RAW_BOUNDED(
        transport, url, source_id=source_id or f"sec:bounded:{url}",
        max_bytes=max_bytes,
    )


#: Constructor arguments accepted by :func:`build_external_http_client`. Every
#: other keyword (``transport``, ``mounts``, ``base_url``, ``proxies``,
#: ``proxy``, ``auth``, ``cert``, ``event_hooks``, ``cookies`` …) is rejected:
#: those can rewrite the request target or replace the TLS transport.
_EXTERNAL_CLIENT_ALLOWED_KWARGS = frozenset({
    "follow_redirects", "user_agent", "http2", "limits", "trust_env", "verify",
})

#: HTTP methods the non-SEC wrapper will dispatch.
_EXTERNAL_METHODS = frozenset({"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"})


def build_external_http_client(
    *,
    timeout_seconds: float = 20.0,
    follow_redirects: bool = False,
    user_agent: Optional[str] = None,
    http2: bool = False,
    limits: Any = None,
    trust_env: bool = False,
    verify: Any = True,
    **kwargs: Any,
) -> Any:
    """Build the one non-SEC HTTP client used by production modules.

    SEC acquisition must use :func:`fetch_sec_bounded` /
    :func:`build_production_sec_client`; this helper is only for explicitly
    non-SEC sources (Yahoo, FMP, OpenFIGI, Wikidata).

    This function is a security boundary in its own right: ``verify=False``,
    ambient trust, custom transports, mounts, ``base_url`` and any other
    request-rewriting argument are rejected here, and the returned wrapper
    re-validates every URL and redirect target at dispatch time. A helper name is
    not a security boundary.
    """
    if kwargs:
        raise ValueError(
            "build_external_http_client rejects unsupported/unsafe arguments: "
            f"{sorted(kwargs)}"
        )
    if verify is not True:
        raise ValueError("external HTTP client must keep TLS verification enabled")
    if trust_env is not False:
        raise ValueError("external HTTP client must not inherit ambient proxy/CA settings")
    if user_agent is not None and not isinstance(user_agent, str):
        raise ValueError("user_agent must be a string")
    import httpx

    client = httpx.Client(
        timeout=httpx.Timeout(timeout_seconds, connect=10.0),
        # The wrapper performs validated redirects itself; the underlying client
        # must never follow one unseen and must not inherit proxy/CA env vars.
        follow_redirects=False,
        verify=True,
        trust_env=False,
        http2=bool(http2),
        limits=limits,
    )
    return _ExternalHttpClient(client, follow_redirects=follow_redirects, user_agent=user_agent)


class ExternalHttpSecurityError(ValueError):
    """A non-SEC HTTP client was asked to dispatch to an SEC/unsafe URL."""


def _is_sec_hostname(host: str) -> bool:
    h = (host or "").strip().lower().rstrip(".")
    return h == "sec.gov" or h.endswith(".sec.gov")


#: Request headers the non-SEC wrapper refuses: they can re-target the request
#: (``Host``) or smuggle credentials to an unintended origin.
_EXTERNAL_FORBIDDEN_HEADERS = frozenset({
    "host", "authorization", "proxy-authorization", "cookie",
})


def _validated_external_url(url: Any) -> str:
    """Validate a non-SEC URL before any external request is dispatched."""
    try:
        text = str(url)
        if not text or any(ch.isspace() for ch in text) or "\\" in text:
            raise ExternalHttpSecurityError("external URL must not contain whitespace or backslashes")
        parts = urlsplit(text)
        host = (parts.hostname or "").strip().lower().rstrip(".")
        if parts.scheme.lower() not in {"http", "https"} or not host:
            raise ExternalHttpSecurityError("external URL must be absolute http(s)")
        if parts.username is not None or parts.password is not None:
            raise ExternalHttpSecurityError("external URL must not carry userinfo")
        _ = parts.port  # malformed port raises ValueError
    except ExternalHttpSecurityError:
        raise
    except (TypeError, ValueError) as exc:
        raise ExternalHttpSecurityError("external URL is malformed") from exc
    # Reject both exact SEC hosts and lookalike URLs (for example
    # ``data.sec.gov.evil.example`` or ``evil.example/data.sec.gov``). A
    # non-SEC provider has no legitimate reason to mention sec.gov at all.
    if _is_sec_hostname(host) or "sec.gov" in text.lower():
        raise ExternalHttpSecurityError(
            f"external HTTP client refuses SEC-looking URL {text!r}; "
            "use the controlled SEC transport"
        )
    return text


def _make_external_http_client_class() -> Any:
    """Build the wrapper class with its raw-client store in a closure.

    The raw ``httpx.Client`` must not be reachable through a module global or an
    instance attribute. Keeping it in this closure removes both ordinary escape
    hatches. This is still not a sandbox against arbitrary in-process object
    introspection; it enforces the supported API boundary.
    """
    raw_clients: "weakref.WeakKeyDictionary[Any, Any]" = weakref.WeakKeyDictionary()
    forbidden = frozenset({
        "client", "raw", "unwrap", "transport", "_transport", "_client", "_pool",
        "_mounts", "__dict__", "_ExternalHttpClient__client", "_external_raw",
        "_EXTERNAL_RAW_CLIENTS",
    })

    def _raw(wrapper: Any) -> Any:
        try:
            return raw_clients[wrapper]
        except KeyError:
            raise ExternalHttpSecurityError(
                "external HTTP client is closed: no raw client is available"
            ) from None

    class _ExternalHttpClient:
        """Runtime-enforcing wrapper around a non-SEC ``httpx.Client``.

        The wrapper validates every top-level URL and every redirect target
        before dispatch, and the underlying client is constructed with redirect
        following disabled and TLS verification forced on. The raw client is
        held in the closure above, not on this instance.
        """

        __slots__ = (
            "_ExternalHttpClient__follow",
            "_ExternalHttpClient__ua",
            "__weakref__",
        )

        _REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})
        _FORBIDDEN_ATTRIBUTES = forbidden

        def __init__(self, client: Any, *, follow_redirects: bool = False,
                     user_agent: Optional[str] = None) -> None:
            raw_clients[self] = client
            object.__setattr__(self, "_ExternalHttpClient__follow", bool(follow_redirects))
            object.__setattr__(self, "_ExternalHttpClient__ua", user_agent)

        # -- no raw-client escape hatch ---------------------------------
        def __getattribute__(self, name: str) -> Any:
            if name in forbidden:
                raise AttributeError(
                    f"_ExternalHttpClient does not expose {name!r}: the raw HTTP "
                    "client is intentionally unreachable"
                )
            return object.__getattribute__(self, name)

        def __getattr__(self, name: str) -> Any:
            if name in forbidden:
                raise AttributeError(
                    f"_ExternalHttpClient does not expose {name!r}: the raw HTTP "
                    "client is intentionally unreachable"
                )
            raise AttributeError(name)

        def __setattr__(self, name: str, value: Any) -> None:
            raise AttributeError("_ExternalHttpClient is immutable")

        def __delattr__(self, name: str) -> None:
            raise AttributeError("_ExternalHttpClient is immutable")

        # -- dispatch -----------------------------------------------------
        def _headers(self, kwargs: Dict[str, Any]) -> Dict[str, Any]:
            headers = dict(kwargs.pop("headers", None) or {})
            for key in headers:
                if str(key).strip().lower() in _EXTERNAL_FORBIDDEN_HEADERS:
                    raise ExternalHttpSecurityError(
                        f"external HTTP client refuses header {key!r}"
                    )
            ua = object.__getattribute__(self, "_ExternalHttpClient__ua")
            if ua and not any(str(k).lower() == "user-agent" for k in headers):
                headers["User-Agent"] = ua
            return headers

        def _request(self, method: str, url: Any, **kwargs: Any) -> Any:
            verb = str(method or "").strip().upper()
            if verb not in _EXTERNAL_METHODS:
                raise ExternalHttpSecurityError(
                    f"external HTTP client refuses method {method!r}"
                )
            if kwargs.pop("verify", True) is not True:
                raise ExternalHttpSecurityError(
                    "external HTTP client must keep TLS verification enabled"
                )
            target = _validated_external_url(url)
            follow = bool(kwargs.pop(
                "follow_redirects", object.__getattribute__(
                    self, "_ExternalHttpClient__follow",
                )
            ))
            headers = self._headers(kwargs)
            response = _raw(self).request(
                verb, target, follow_redirects=False, headers=headers, **kwargs,
            )
            if not follow:
                return response
            for _ in range(5):
                status = int(getattr(response, "status_code", 0) or 0)
                if status not in self._REDIRECT_STATUSES:
                    return response
                location = getattr(response, "headers", {}).get("location")
                if not location:
                    return response
                next_url = _validated_external_url(urljoin(target, str(location)))
                response = _raw(self).request(
                    verb, next_url, follow_redirects=False, headers=headers, **kwargs,
                )
                target = next_url
            raise ExternalHttpSecurityError(
                "external redirect chain exceeded five hops"
            )

        def request(self, method: str, url: Any, **kwargs: Any) -> Any:
            return self._request(method, url, **kwargs)

        def get(self, url: Any, **kwargs: Any) -> Any:
            return self._request("GET", url, **kwargs)

        def post(self, url: Any, **kwargs: Any) -> Any:
            return self._request("POST", url, **kwargs)

        def put(self, url: Any, **kwargs: Any) -> Any:
            return self._request("PUT", url, **kwargs)

        def patch(self, url: Any, **kwargs: Any) -> Any:
            return self._request("PATCH", url, **kwargs)

        def delete(self, url: Any, **kwargs: Any) -> Any:
            return self._request("DELETE", url, **kwargs)

        def head(self, url: Any, **kwargs: Any) -> Any:
            return self._request("HEAD", url, **kwargs)

        def options(self, url: Any, **kwargs: Any) -> Any:
            return self._request("OPTIONS", url, **kwargs)

        def stream(self, method: str, url: Any, **kwargs: Any) -> Any:
            verb = str(method or "").strip().upper()
            if verb not in _EXTERNAL_METHODS:
                raise ExternalHttpSecurityError(
                    f"external HTTP client refuses method {method!r}"
                )
            if kwargs.pop("verify", True) is not True:
                raise ExternalHttpSecurityError(
                    "external HTTP client must keep TLS verification enabled"
                )
            target = _validated_external_url(url)
            headers = self._headers(kwargs)
            return _raw(self).stream(
                verb, target, follow_redirects=False, headers=headers, **kwargs,
            )

        def send(self, *_args: Any, **_kwargs: Any) -> Any:
            raise ExternalHttpSecurityError(
                "external HTTP client exposes no send(): use get/post/request"
            )

        def build_request(self, *_args: Any, **_kwargs: Any) -> Any:
            raise ExternalHttpSecurityError(
                "external HTTP client exposes no build_request()"
            )

        def close(self) -> None:
            raw = raw_clients.pop(self, None)
            if raw is not None:
                raw.close()

        def __enter__(self) -> "_ExternalHttpClient":
            return self

        def __exit__(self, *_exc: Any) -> bool:
            self.close()
            return False

    return _ExternalHttpClient


_ExternalHttpClient = _make_external_http_client_class()


#: HTTP statuses worth retrying. 429 (rate limit) and the transient gateway
#: statuses are retried with backoff. Every other non-200 is terminal, including
#: 501 (Not Implemented) and 505 (HTTP Version Not Supported), which are
#: classified as SERVER_ERROR but are not transient and must not be retried.
RETRYABLE_STATUSES = frozenset({429, 500, 502, 503, 504})

#: Endpoints (documented public SEC EDGAR APIs).
_SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik}.json"
_COMPANYCONCEPT_URL = (
    "https://data.sec.gov/api/xbrl/companyconcept/CIK{cik}/{taxonomy}/{tag}.json"
)
_COMPANYFACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"

#: A CIK is 1..10 digits. SEC zero-pads to 10 in URLs.
_CIK_RE = re.compile(r"^(?:CIK)?0*(\d{1,10})$", re.IGNORECASE)
#: XBRL taxonomy/tag names are identifiers. Taxonomies such as ``us-gaap`` and
#: ``ifrs-full`` contain hyphens, so hyphens are allowed; slashes, dots, spaces
#: and traversal sequences are not (these are path segments in the URL).
_NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{0,127}$")

#: Default evidence root. Git-ignored; never committed (evidence can be large and
#: is externally sourced). Tests always pass an explicit ``tmp_path``.
DEFAULT_EVIDENCE_ROOT = Path(
    os.environ.get("SEC_EVIDENCE_ROOT", "data/sec_raw_evidence")
)


def _validate_max_bytes(value: Any) -> Optional[str]:
    """Return an error string if ``value`` is not a positive non-bool int."""
    if isinstance(value, bool) or not isinstance(value, int):
        return f"max_bytes must be a positive int, got {type(value).__name__}"
    if value <= 0:
        return f"max_bytes must be > 0, got {value}"
    return None


def _accumulate_within_bound(chunks: Any, max_bytes: int) -> Tuple[bool, bytes, int]:
    """Accumulate chunks without letting the application buffer exceed ``max_bytes``.

    Returns ``(ok, body, observed_max)``. Before appending, it checks
    ``len(buf) + len(chunk) > max_bytes``; on the first chunk that would cross the
    cap it stops WITHOUT appending any part of that chunk and returns
    ``(False, b"", observed_max)`` — a truncated body is never returned.
    ``observed_max`` is the largest the buffer reached (always ``<= max_bytes``)
    and is exposed for test assertions. Only the application-owned accumulation is
    bounded; the HTTP library's internal network buffers are outside this
    function's control.
    """
    buf = bytearray()
    observed_max = 0
    for chunk in chunks:
        if not chunk:
            continue
        if len(buf) + len(chunk) > max_bytes:
            return False, b"", observed_max
        buf.extend(chunk)
        if len(buf) > observed_max:
            observed_max = len(buf)
    return True, bytes(buf), observed_max


class SecFetchStatus(str, Enum):
    """The outcome of one acquisition attempt. Only ``OK`` means "we have data".

    The vocabulary separates two things that must never be conflated:

    * **missing source data** — ``NOT_FOUND``: SEC answered, and the resource
      does not exist for this identifier.
    * **acquisition failure** — everything else that is not ``OK``: we did not
      obtain a trustworthy payload, and must not pretend we did.
    """

    OK = "OK"

    # -- missing (definitive, source-side) -------------------------------
    NOT_FOUND = "NOT_FOUND"

    # -- acquisition failures (must never be read as empty success) ------
    INVALID_REQUEST = "INVALID_REQUEST"
    FORBIDDEN = "FORBIDDEN"
    RATE_LIMITED = "RATE_LIMITED"
    SERVER_ERROR = "SERVER_ERROR"
    HTTP_ERROR = "HTTP_ERROR"
    TIMEOUT = "TIMEOUT"
    NETWORK_ERROR = "NETWORK_ERROR"
    MALFORMED_JSON = "MALFORMED_JSON"
    EMPTY_BODY = "EMPTY_BODY"
    #: The HTTP client could not be constructed (missing dependency, bad TLS
    #: config, etc.). Distinct from TIMEOUT/NETWORK_ERROR, which are per-request.
    CLIENT_INIT_ERROR = "CLIENT_INIT_ERROR"
    #: The response body exceeded the caller's byte bound; reading was stopped.
    OVERSIZED = "OVERSIZED"
    #: An HTTP redirect was returned or followed; refused (never accepted).
    REDIRECT = "REDIRECT"
    #: Controlled TLS profile refused a URL whose host is not on the allowlist.
    HOST_NOT_ALLOWED = "HOST_NOT_ALLOWED"
    #: T221: the bounded path requires a streaming-capable HTTP client. A client
    #: without a callable ``stream`` is refused (no ``get()`` fallback that would
    #: materialize the body before the byte bound is enforced).
    STREAMING_UNAVAILABLE = "STREAMING_UNAVAILABLE"
    #: T347: the transport performing the fetch is not production-authorized
    #: (injected transport outside a test context, non-CONTROLLED profile, or a
    #: client whose authorization is missing/stale). No request is dispatched.
    TRANSPORT_UNAUTHORIZED = "TRANSPORT_UNAUTHORIZED"

    @property
    def ok(self) -> bool:
        return self is SecFetchStatus.OK

    @property
    def is_missing(self) -> bool:
        """True only for a definitive source-side absence."""
        return self is SecFetchStatus.NOT_FOUND

    @property
    def is_acquisition_failure(self) -> bool:
        """True for any non-OK, non-missing outcome."""
        return not self.ok and not self.is_missing


class EvidenceIntegrityError(Exception):
    """Raised when evidence would be written whose bytes do not match the digest
    the caller declared. Fail closed: nothing is written and no manifest entry is
    appended."""


@dataclass(frozen=True)
class SecOutcome:
    """Immutable result of one acquisition. Never raises out to the caller.

    ``body`` holds the verbatim response bytes whenever SEC returned any (even on
    a 4xx/5xx error page), so evidence is preserved. ``sha256`` is the digest of
    those bytes. For outcomes with no body, both are ``None``.
    """

    status: SecFetchStatus
    url: str
    source_id: str
    retrieved_at: Optional[datetime] = None
    http_status: Optional[int] = None
    body: Optional[bytes] = field(default=None, repr=False)
    sha256: Optional[str] = None
    error_detail: str = ""
    attempts: int = 0

    @property
    def ok(self) -> bool:
        return self.status.ok

    @property
    def is_missing(self) -> bool:
        return self.status.is_missing

    @property
    def is_acquisition_failure(self) -> bool:
        return self.status.is_acquisition_failure

    @property
    def status_code(self) -> int:
        """HTTP status for callers that historically used ``response.status_code``."""
        return int(self.http_status or 0)

    @property
    def content(self) -> bytes:
        """Response-body alias for callers that historically used ``response.content``."""
        return bytes(self.body) if self.body is not None else b""

    @property
    def text(self) -> str:
        """Decoded body text; empty when the outcome carries no bytes."""
        if self.body is None:
            return ""
        return bytes(self.body).decode("utf-8", errors="replace")

    def json(self) -> Any:
        """Parse the body as JSON. Only call when ``ok`` (else it raises)."""
        if not self.ok or self.body is None:
            raise ValueError(f"no JSON payload for outcome {self.status.value}")
        return json.loads(self.body.decode("utf-8"))


# ---------------------------------------------------------------------------
# Manifest record
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class EvidenceRecord:
    """One durable provenance entry. Written once, never rewritten."""

    url: str
    source_id: str
    status: str
    retrieved_at: str
    http_status: Optional[int]
    sha256: Optional[str]
    size: Optional[int]
    error_detail: str
    schema_version: str = MANIFEST_SCHEMA_VERSION

    def as_dict(self) -> Dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "url": self.url,
            "source_id": self.source_id,
            "status": self.status,
            "retrieved_at": self.retrieved_at,
            "http_status": self.http_status,
            "sha256": self.sha256,
            "size": self.size,
            "error_detail": self.error_detail,
        }


# ---------------------------------------------------------------------------
# Raw evidence store
# ---------------------------------------------------------------------------
class SecRawEvidenceStore:
    """Write-once, content-addressed store of raw SEC responses plus a manifest.

    Layout::

        <root>/raw/<sha256>.bin          verbatim bytes, content-addressed
        <root>/manifest.jsonl            append-only provenance log

    Content addressing means different payloads never collide and an existing
    payload is never overwritten. The manifest is append-only, so every retrieval
    (including failures, which carry no payload) leaves an audit trail. This is
    what lets :meth:`divergences` detect a URL that returned two different bodies
    — the reproducibility gate from the task brief.
    """

    def __init__(self, root: Optional[Path] = None) -> None:
        self._root = Path(root) if root else DEFAULT_EVIDENCE_ROOT
        self._raw_dir = self._root / "raw"
        self._manifest_path = self._root / "manifest.jsonl"

    @property
    def root(self) -> Path:
        return self._root

    # -- bytes -----------------------------------------------------------
    def _raw_path(self, sha256: str) -> Path:
        return self._raw_dir / f"{sha256}.bin"

    def put(self, outcome: SecOutcome) -> EvidenceRecord:
        """Persist an outcome's bytes (write-once) and append a manifest record.

        The declared ``outcome.sha256`` is verified against the actual bytes
        *before* anything is written or logged. A body without a digest, or a
        digest that does not match the body, is rejected with
        :class:`EvidenceIntegrityError` — no raw file is created and no manifest
        entry is appended. Never overwrites an existing payload.
        """
        sha = outcome.sha256
        size = len(outcome.body) if outcome.body is not None else None

        if outcome.body is not None:
            actual = hashlib.sha256(outcome.body).hexdigest()
            if sha is None:
                raise EvidenceIntegrityError(
                    "evidence body has no declared sha256; refusing to store unverified bytes"
                )
            if actual != sha:
                raise EvidenceIntegrityError(
                    f"declared sha256 {sha} does not match body digest {actual}; "
                    "refusing to store"
                )

            path = self._raw_path(sha)
            if path.exists():
                # Content-addressed: identical digest => identical bytes. Verify
                # rather than trust, and never rewrite.
                existing = hashlib.sha256(path.read_bytes()).hexdigest()
                if existing != sha:
                    raise RuntimeError(
                        f"evidence corruption: {path} does not hash to {sha}"
                    )
            else:
                self._raw_dir.mkdir(parents=True, exist_ok=True)
                # Write to a temp name then rename, so a crash cannot leave a
                # half-written file under a valid content address.
                tmp = path.with_suffix(f".bin.{os.getpid()}.tmp")
                tmp.write_bytes(outcome.body)
                os.replace(tmp, path)

        record = EvidenceRecord(
            url=outcome.url,
            source_id=outcome.source_id,
            status=outcome.status.value,
            retrieved_at=(
                outcome.retrieved_at.isoformat()
                if outcome.retrieved_at is not None
                else ""
            ),
            http_status=outcome.http_status,
            sha256=sha,
            size=size,
            error_detail=outcome.error_detail,
        )
        self._append_manifest(record)
        return record

    def _append_manifest(self, record: EvidenceRecord) -> None:
        self._root.mkdir(parents=True, exist_ok=True)
        line = json.dumps(record.as_dict(), sort_keys=True)
        with self._manifest_path.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")

    # -- reads -----------------------------------------------------------
    def get_bytes(self, sha256: str) -> Optional[bytes]:
        path = self._raw_path(sha256)
        if not path.exists():
            return None
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != sha256:
            raise RuntimeError(f"evidence corruption: {path} does not hash to {sha256}")
        return data

    def records(self) -> List[EvidenceRecord]:
        if not self._manifest_path.exists():
            return []
        out: List[EvidenceRecord] = []
        for line in self._manifest_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            d = json.loads(line)
            out.append(
                EvidenceRecord(
                    url=d["url"],
                    source_id=d["source_id"],
                    status=d["status"],
                    retrieved_at=d.get("retrieved_at", ""),
                    http_status=d.get("http_status"),
                    sha256=d.get("sha256"),
                    size=d.get("size"),
                    error_detail=d.get("error_detail", ""),
                    schema_version=d.get("schema_version", MANIFEST_SCHEMA_VERSION),
                )
            )
        return out

    def divergences(self) -> Dict[str, List[str]]:
        """URLs that produced more than one distinct successful payload digest.

        A non-empty result is a reproducibility-gate failure: the same endpoint
        yielded different bytes at different times, so downstream resolution
        cannot be assumed deterministic without explanation.
        """
        by_url: Dict[str, set] = {}
        for rec in self.records():
            if rec.status == SecFetchStatus.OK.value and rec.sha256:
                by_url.setdefault(rec.url, set()).add(rec.sha256)
        return {url: sorted(shas) for url, shas in by_url.items() if len(shas) > 1}


# ---------------------------------------------------------------------------
# Client
# ---------------------------------------------------------------------------
def _transport_denial(client: "SecEdgarClient") -> Optional[str]:
    """Reason the bounded path must refuse this transport, or ``None``.

    Enforced inside ``fetch_raw_bounded`` itself so that *every* caller —
    including modules that hold a client directly — passes through the same
    authorization decision as :func:`fetch_sec_bounded`.
    """
    # T351/F2: transport authorization is never derived from process state.
    # Environment variables (``PYTEST_CURRENT_TEST`` / ``UVE_SEC_TEST_TRANSPORT``)
    # used to short-circuit this function, which let a bare or injected client
    # perform SEC acquisition whenever those variables were present. Tests that
    # need a socket double install it *before* the factory issues the grant, so
    # they still pass through this same decision.
    if _is_test_transport(client):
        # Explicitly test-authorized in code (never via environment).
        return None
    if getattr(client, "_client", None) is not None:
        # An injected HTTP transport is a test affordance only.
        return "an injected HTTP transport is test-only"
    tls = getattr(client, "_tls", None)
    if tls is None or getattr(tls, "profile", None) is not SecTlsProfile.CONTROLLED:
        return "bounded SEC acquisition requires a CONTROLLED transport"
    try:
        _require_production_authorization(client)
    except SecTransportAuthorizationError as exc:
        return str(exc)
    return None


class SecEdgarClient:
    """Read-only SEC EDGAR client. Returns :class:`SecOutcome`; never raises.

    The HTTP client, clock, sleep and User-Agent are injectable so unit tests
    never touch the network and are fully deterministic.

    User-Agent policy: SEC requires an identifiable agent with a real contact.
    For live network access you must supply ``user_agent`` (or set the
    ``SEC_CONTACT_EMAIL`` environment variable, which is composed into a UA) that
    contains a genuine, non-placeholder contact address. Missing or placeholder
    contact fails closed at construction. Offline tests pass
    :data:`TEST_USER_AGENT` together with ``allow_test_user_agent=True``.
    """

    def __init__(
        self,
        *,
        user_agent: Optional[str] = None,
        contact_email: Optional[str] = None,
        allow_test_user_agent: bool = False,
        client: Any = None,
        max_retries: int = 3,
        backoff_seconds: float = 1.5,
        timeout_seconds: float = 30.0,
        min_interval_seconds: float = DEFAULT_MIN_INTERVAL_SECONDS,
        now_fn: Optional[Callable[[], datetime]] = None,
        sleep_fn: Optional[Callable[[float], None]] = None,
        monotonic_fn: Optional[Callable[[], float]] = None,
        tls_config: Optional[SecTlsConfig] = None,
        max_response_bytes: int = DEFAULT_MAX_RAW_BYTES,
    ) -> None:
        self._ua = self._resolve_user_agent(user_agent, contact_email, allow_test_user_agent)
        # T356: construction origin is immutable for the lifetime of this object.
        # A client built while a test builder is installed is permanently
        # test-origin; restoring the class attribute later cannot promote it.
        construction_builder = getattr(type(self), "_build_http_client", None)
        origin_is_test = (
            client is not None
            or bool(allow_test_user_agent)
            or construction_builder is not _PINNED_PRODUCTION_BUILDER
        )
        object.__setattr__(self, "_construction_builder", construction_builder)
        object.__setattr__(self, "_origin", "test" if origin_is_test else "production_candidate")
        # Transport policy resolution has exactly one default: the environment
        # (``UVE_SEC_TLS_PROFILE`` / ``UVE_SEC_CA_BUNDLE``). An explicit
        # ``tls_config`` is never overwritten by ambient environment values, and
        # a missing/invalid controlled configuration raises instead of silently
        # degrading to the ambient-trust OFF profile.
        self._tls = tls_config if tls_config is not None else resolve_sec_tls_config()
        # TEST_USER_AGENT is for offline tests only. It must never reach the
        # default (real) HTTP client path, so require an injected client.
        if self._ua == TEST_USER_AGENT and client is None:
            raise ValueError(
                "TEST_USER_AGENT cannot be used with the default HTTP client: "
                "inject a client (offline only)"
            )
        err = _validate_max_bytes(max_response_bytes)
        if err is not None:
            raise ValueError(f"max_response_bytes invalid: {err}")
        self._max_response_bytes = int(max_response_bytes)
        self._client = client
        #: The transport this object built itself (never a caller-supplied one).
        self._built_client: Any = None
        #: Recorded so authorization can refuse a test-only construction even if
        #: ``_ua`` is later rewritten.
        self._allow_test_user_agent = bool(allow_test_user_agent)
        self._max_retries = max(1, int(max_retries))
        self._backoff = float(backoff_seconds)
        self._timeout = float(timeout_seconds)
        self._min_interval = max(0.0, float(min_interval_seconds))
        self._now = now_fn or (lambda: datetime.now(timezone.utc))
        self._sleep = sleep_fn or time.sleep
        self._monotonic = monotonic_fn or time.monotonic
        self._last_request_at: Optional[float] = None
        self._sealed = True

    #: Security-critical state is immutable after construction (T347). The
    #: production authorization fingerprint would reject a mutated client anyway;
    #: this makes accidental mutation fail immediately and loudly.
    _GUARDED_ATTRIBUTES = frozenset({
        "_tls", "_ua", "_client", "_max_response_bytes", "_max_retries",
        "_backoff", "_timeout", "_min_interval", "_allow_test_user_agent",
        "_origin", "_construction_builder",
        # T351/F1: the transport *builder* is part of the authorized lifecycle.
        # Freezing it stops a post-authorization instance assignment from
        # redirecting every later construction to a caller-supplied transport.
        "_build_http_client", "_built_client",
    })

    def __setattr__(self, name: str, value: Any) -> None:
        if name in self._GUARDED_ATTRIBUTES and getattr(self, "_sealed", False):
            raise AttributeError(
                f"SecEdgarClient.{name} is immutable after construction"
            )
        object.__setattr__(self, name, value)

    @property
    def tls_config(self) -> SecTlsConfig:
        """The effective transport policy this client will actually use."""
        return self._tls

    @property
    def transport_policy_sha256(self) -> str:
        """Canonical transport-policy digest bound into TTM trust provenance."""
        return transport_policy_sha256(self)

    # -- user-agent policy -----------------------------------------------
    @staticmethod
    def _resolve_user_agent(
        user_agent: Optional[str],
        contact_email: Optional[str],
        allow_test_user_agent: bool,
    ) -> str:
        """Return a UA carrying a genuine contact, or fail closed.

        Resolution order: explicit ``user_agent``; else compose one from
        ``contact_email`` or ``SEC_CONTACT_EMAIL``. A UA is accepted only if it
        contains a contact address whose domain is not a placeholder. The marked
        test UA is accepted only when ``allow_test_user_agent`` is set.
        """
        if user_agent is not None and user_agent.strip() == TEST_USER_AGENT:
            if not allow_test_user_agent:
                raise ValueError(
                    "TEST_USER_AGENT is for offline tests only; pass "
                    "allow_test_user_agent=True or supply a real contact"
                )
            return TEST_USER_AGENT

        ua = (user_agent or "").strip()
        if not ua:
            contact = (contact_email or os.environ.get("SEC_CONTACT_EMAIL") or "").strip()
            if not contact:
                raise ValueError(
                    "a real contact is required by SEC fair-access policy: pass "
                    "user_agent or contact_email (or set SEC_CONTACT_EMAIL)"
                )
            ua = f"ValuationEngine-Audit/1.0 (research; contact: {contact})"

        m = _CONTACT_RE.search(ua)
        if not m:
            raise ValueError(
                "User-Agent must contain a real contact address for SEC "
                "fair-access; none found"
            )
        domain = m.group(1).lower()
        if any(domain == d or domain.endswith("." + d) for d in _PLACEHOLDER_CONTACT_DOMAINS):
            raise ValueError(
                f"User-Agent contact domain {domain!r} is a placeholder; supply a "
                "real contact address"
            )
        return ua

    # -- identifiers -----------------------------------------------------
    @staticmethod
    def normalize_cik(cik: Any) -> Optional[str]:
        """Return a zero-padded 10-digit CIK, or ``None`` if not a valid CIK."""
        if isinstance(cik, bool):
            return None
        if isinstance(cik, int):
            text = str(cik)
        elif isinstance(cik, str):
            text = cik.strip()
        else:
            return None
        m = _CIK_RE.match(text)
        if not m:
            return None
        digits = m.group(1)
        if not digits or int(digits) <= 0:
            return None
        return digits.zfill(10)

    # -- public endpoints ------------------------------------------------
    def fetch_submissions(self, cik: Any) -> SecOutcome:
        c = self.normalize_cik(cik)
        if c is None:
            return self._invalid(cik, "submissions", "CIK")
        url = _SUBMISSIONS_URL.format(cik=c)
        return self._fetch_bounded_endpoint(
            url, source_id=f"sec:submissions:{c}", json_required=True,
        )

    def fetch_companyconcept(self, cik: Any, taxonomy: Any, tag: Any) -> SecOutcome:
        c = self.normalize_cik(cik)
        if c is None:
            return self._invalid(cik, "companyconcept", "CIK")
        if not isinstance(taxonomy, str) or not _NAME_RE.match(taxonomy):
            return self._invalid(taxonomy, "companyconcept", "taxonomy")
        if not isinstance(tag, str) or not _NAME_RE.match(tag):
            return self._invalid(tag, "companyconcept", "tag")
        url = _COMPANYCONCEPT_URL.format(cik=c, taxonomy=taxonomy, tag=tag)
        return self._fetch_bounded_endpoint(
            url, source_id=f"sec:companyconcept:{c}:{taxonomy}:{tag}", json_required=True,
        )

    def fetch_companyfacts(self, cik: Any) -> SecOutcome:
        c = self.normalize_cik(cik)
        if c is None:
            return self._invalid(cik, "companyfacts", "CIK")
        url = _COMPANYFACTS_URL.format(cik=c)
        return self._fetch_bounded_endpoint(
            url, source_id=f"sec:companyfacts:{c}", json_required=True,
        )

    def fetch_raw(self, url: str, *, source_id: Optional[str] = None) -> SecOutcome:
        """Fetch an arbitrary payload (e.g. an XBRL instance XML) verbatim.

        Unlike :meth:`fetch_companyfacts`/:meth:`fetch_submissions` this does NOT
        require the body to be JSON — the exact bytes are preserved with their
        ``sha256`` so a caller can bind the real source payload identity. The URL
        is trusted only insofar as the caller (the ingestion boundary) supplies it;
        this method never invents a source identity.

        The body is acquired through the same bounded path as the JSON endpoints
        (hard byte cap, redirect refusal), so no production acquisition can
        materialize an unbounded response.
        """
        if not isinstance(url, str) or not url:
            return self._invalid(url, "raw", "url")
        return self._fetch_bounded_endpoint(
            url, source_id=source_id or f"sec:raw:{url}", json_required=False,
        )

    def fetch_raw_bounded(
        self,
        url: str,
        *,
        source_id: Optional[str] = None,
        max_bytes: int = DEFAULT_MAX_RAW_BYTES,
    ) -> SecOutcome:
        """Fetch a raw payload with a hard byte bound and redirect rejection.

        A **callable streaming interface is required**: the underlying HTTP client
        must expose a callable ``stream`` (as ``httpx.Client`` does). A client
        without a callable ``stream()`` is refused with ``STREAMING_UNAVAILABLE``
        before any request; there is **no** ``get()`` fallback, so the bounded path
        never materializes a whole response up front.

        The response is read incrementally via ``stream`` → ``iter_bytes``; a chunk
        that would cross ``max_bytes`` is rejected *before* it is appended, so the
        application-owned accumulation buffer never exceeds ``max_bytes`` (this is
        NOT a cap on the HTTP library's own internal buffers). HTTP redirects (3xx)
        — and any redirect a client followed internally — are refused explicitly,
        never accepted. Bytes within the bound are preserved verbatim with their
        ``sha256``. ``max_bytes`` must be a positive, non-boolean int; otherwise an
        ``INVALID_REQUEST`` outcome is returned.
        """
        if not isinstance(url, str) or not url:
            return self._invalid(url, "raw", "url")
        err = _validate_max_bytes(max_bytes)
        if err is not None:
            return self._finish(
                SecFetchStatus.INVALID_REQUEST, url,
                source_id or "sec:raw:invalid", None, None, err, 0,
            )
        return self._fetch_bounded(
            url, source_id=source_id or f"sec:raw:{url}", max_bytes=int(max_bytes),
            require_streaming=True,
        )

    # -- internals -------------------------------------------------------
    def _invalid(self, value: Any, kind: str, field_name: str) -> SecOutcome:
        return SecOutcome(
            status=SecFetchStatus.INVALID_REQUEST,
            url="",
            source_id=f"sec:{kind}:invalid",
            error_detail=f"invalid {field_name}: {value!r}",
        )

    def _throttle(self) -> None:
        if self._min_interval <= 0:
            return
        now = self._monotonic()
        if self._last_request_at is not None:
            elapsed = now - self._last_request_at
            if elapsed < self._min_interval:
                self._sleep(self._min_interval - elapsed)
        self._last_request_at = self._monotonic()

    def _build_transport(self) -> Any:
        """Construct the transport for a fetch.

        A production-authorized client always builds through the *pinned*
        implementation, so a class-attribute swap performed between the grant
        and the (lazy) construction cannot redirect the request (T354/H2-C6).
        Everything else keeps ordinary dynamic dispatch, which is what test
        doubles rely on.
        """
        if _has_production_grant(self):
            return _PINNED_PRODUCTION_BUILDER(self)
        return self._build_http_client()

    def _build_http_client(self) -> Any:
        """Construct the default HTTP client. May raise; callers must contain it."""
        import httpx  # lazy: unit tests inject a client and never import httpx

        if self._tls.profile is SecTlsProfile.CONTROLLED:
            client = httpx.Client(
                verify=str(self._tls.ca_bundle_path),
                trust_env=False,
                follow_redirects=False,
                timeout=httpx.Timeout(self._tls.timeout_seconds, connect=10.0),
            )
        else:
            client = httpx.Client(timeout=httpx.Timeout(self._timeout, connect=10.0))
        # Record ownership so production authorization can distinguish a
        # transport this object built from one a caller injected.
        if type(client) is not httpx.Client:
            raise SecTransportAuthorizationError(
                "the production HTTP transport must be an exact httpx.Client"
            )
        object.__setattr__(self, "_built_client", client)
        return client

    def _controlled_url_error(self, url: str) -> Optional[SecOutcome]:
        """Refuse non-HTTPS/off-allowlist URLs under the controlled profile."""
        if self._tls.profile is not SecTlsProfile.CONTROLLED:
            return None
        try:
            parts = urlsplit(str(url))
        except Exception:
            parts = None
        host = (parts.hostname or "").lower() if parts is not None else ""
        if parts is None or parts.scheme.lower() != "https" or not host:
            return self._finish(
                SecFetchStatus.INVALID_REQUEST, url, "sec:controlled-url", None, None,
                "controlled TLS profile requires an https URL with a host", 0,
            )
        if host not in self._tls.host_allowlist:
            return self._finish(
                SecFetchStatus.HOST_NOT_ALLOWED, url, "sec:controlled-url", None, None,
                f"host {host!r} is not on the controlled allowlist", 0,
            )
        return None

    def _fetch(self, url: str, *, source_id: str, raw: bool = False) -> SecOutcome:
        """Compatibility shim — every acquisition is byte-bounded (T341/F-3).

        The previous implementation materialized ``resp.content`` through an
        unbounded ``client.get()``. Keeping that code path alive inside a
        production client was the defect T340 reported: any future caller would
        have bypassed the cap, the redirect refusal and the streaming contract.
        It now delegates to the bounded path, so there is exactly one
        acquisition implementation.
        """
        denial = _transport_denial(self)
        if denial is not None:
            return self._finish(
                SecFetchStatus.TRANSPORT_UNAUTHORIZED, url, source_id,
                None, None, denial, 0,
            )
        return self._fetch_bounded(
            url, source_id=source_id, max_bytes=self._max_response_bytes,
            json_required=not raw,
        )

    def _fetch_bounded_endpoint(
        self, url: str, *, source_id: str, json_required: bool
    ) -> SecOutcome:
        """Bounded acquisition for every production endpoint.

        One byte bound applies to all acquisitions (``max_response_bytes``,
        validated at construction). ``json_required`` keeps the legacy contract
        for the JSON endpoints: a 200 body that is not valid JSON is
        ``MALFORMED_JSON``, never a success.
        """
        return self._fetch_bounded(
            url, source_id=source_id, max_bytes=self._max_response_bytes,
            json_required=json_required,
        )

    def _fetch_bounded(
        self, url: str, *, source_id: str, max_bytes: int,
        json_required: bool = False, require_streaming: bool = False,
    ) -> SecOutcome:
        denial = _transport_denial(self)
        if denial is not None:
            return self._finish(
                SecFetchStatus.TRANSPORT_UNAUTHORIZED, url, source_id,
                None, None, denial, 0,
            )
        controlled_error = self._controlled_url_error(url)
        if controlled_error is not None:
            return controlled_error
        attempts = 0
        close = False
        try:
            if self._client is not None:
                client = self._client
            else:
                client, close = self._build_transport(), True
        except Exception as exc:
            return self._finish(
                SecFetchStatus.CLIENT_INIT_ERROR, url, source_id, None, None,
                f"HTTP client init failed: {type(exc).__name__}: {exc}", attempts,
            )
        try:
            for attempt in range(self._max_retries):
                attempts = attempt + 1
                self._throttle()
                try:
                    action, payload = self._bounded_once(
                        client, url, source_id, max_bytes, attempts, require_streaming,
                    )
                except Exception as exc:  # timeout / connection / TLS / read error
                    status = (
                        SecFetchStatus.TIMEOUT if self._is_timeout(exc)
                        else SecFetchStatus.NETWORK_ERROR
                    )
                    if attempt == self._max_retries - 1:
                        return self._finish(status, url, source_id, None, None,
                                            f"{type(exc).__name__}: {exc}", attempts)
                    self._sleep(self._backoff * (2 ** attempt))
                    continue
                if action == "retry":
                    if attempt == self._max_retries - 1:
                        return self._finish(payload, url, source_id, None, None,
                                            payload.value, attempts)
                    self._sleep(self._backoff * (2 ** attempt))
                    continue
                if json_required and getattr(payload, "ok", False):
                    # Byte bound already enforced; only now may the body be parsed.
                    return self._classify_success(
                        url, source_id, getattr(payload, "body", None), attempts,
                    )
                return payload
            return self._finish(SecFetchStatus.NETWORK_ERROR, url, source_id, None,
                                None, "retries exhausted", attempts)
        finally:
            if close:
                try:
                    client.close()
                except Exception:
                    pass

    @staticmethod
    def _declared_length_exceeds(resp: Any, max_bytes: int) -> bool:
        """True when a *declared* Content-Length already exceeds the bound.

        Only used as an early refusal. A missing or misleading (too small)
        Content-Length never relaxes the accumulation cap, so a lying header
        cannot bypass the bound.
        """
        try:
            headers = getattr(resp, "headers", None) or {}
            raw = headers.get("content-length")
            if raw is None:
                raw = headers.get("Content-Length")
            if raw is None:
                return False
            declared = int(str(raw).strip())
        except Exception:  # noqa: BLE001 - unparsable header is simply not trusted
            return False
        return declared > max_bytes

    def _bounded_once(
        self, client: Any, url: str, source_id: str, max_bytes: int, attempts: int,
        require_streaming: bool = False,
    ) -> Tuple[str, Any]:
        """One bounded attempt. Returns ("return", SecOutcome) or ("retry", status)."""
        headers = {"User-Agent": self._ua}
        stream = getattr(client, "stream", None)
        if not callable(stream):
            # A non-streaming transport is never the production one: the
            # production client is built internally by ``_build_http_client`` and
            # is ``httpx.Client``, which always exposes ``stream``. This branch
            # therefore only serves injected/patched test doubles, and it still
            # enforces the byte bound on acceptance: an oversized body is refused
            # before it is parsed or returned, so the cap holds even when the
            # double owns the body. ``fetch_raw_bounded`` (T221) opts out of this
            # compatibility path entirely and requires streaming.
            if not require_streaming:
                return self._bounded_materialized_once(
                    client, url, source_id, max_bytes, attempts, headers,
                )
            # T221: the bounded path REQUIRES a streaming-capable client. There is
            # deliberately no ``client.get()`` fallback for the internally built
            # production transport — that would materialize the whole response
            # before the byte bound is enforced. Fail closed.
            return ("return", self._finish(
                SecFetchStatus.STREAMING_UNAVAILABLE, url, source_id, None, None,
                "bounded fetch requires a streaming-capable HTTP client (no get() fallback)",
                attempts))
        # Streaming: the application-owned accumulation buffer never exceeds
        # ``max_bytes`` — a chunk that would cross the cap is rejected BEFORE
        # it is appended (see ``_accumulate_within_bound``). This bounds only
        # the application buffer, NOT the HTTP library's own internal buffers.
        with stream("GET", url, headers=headers, follow_redirects=False) as resp:
            code = int(getattr(resp, "status_code", 0) or 0)
            if self._is_redirect(resp, code):
                return ("return", self._finish(
                    SecFetchStatus.REDIRECT, url, source_id, code, None,
                    f"redirect not allowed (HTTP {code})", attempts))
            if code == 200:
                if self._declared_length_exceeds(resp, max_bytes):
                    return ("return", self._finish(
                        SecFetchStatus.OVERSIZED, url, source_id, code, None,
                        f"declared Content-Length exceeds {max_bytes} bytes", attempts))
                ok, body, _observed = _accumulate_within_bound(resp.iter_bytes(), max_bytes)
                if not ok:
                    return ("return", self._finish(
                        SecFetchStatus.OVERSIZED, url, source_id, code, None,
                        f"body would exceed {max_bytes} bytes", attempts))
                if not body:
                    return ("return", self._finish(
                        SecFetchStatus.EMPTY_BODY, url, source_id, 200, None,
                        "HTTP 200 with empty body", attempts))
                return ("return", self._finish(
                    SecFetchStatus.OK, url, source_id, 200, body, "", attempts))
            # A failure body is preserved (SEC diagnostics are part of the
            # evidence contract) but never beyond the byte bound: an oversized
            # error body is dropped rather than returned.
            error_body: Optional[bytes] = None
            try:
                _ok, _err_body, _obs = _accumulate_within_bound(
                    resp.iter_bytes(), max_bytes,
                )
                if _ok and _err_body:
                    error_body = _err_body
            except Exception:  # noqa: BLE001 - a broken error stream yields no body
                error_body = None
            return self._non_200(code, url, source_id, attempts, body=error_body)

    def _bounded_materialized_once(
        self, client: Any, url: str, source_id: str, max_bytes: int, attempts: int,
        headers: Dict[str, str],
    ) -> Tuple[str, Any]:
        """Bounded acceptance for a caller-injected, non-streaming test double.

        The injected double owns the body, so the bound is enforced on the bytes
        it returns: a body larger than ``max_bytes`` is refused and never
        returned to the caller. Production never takes this path (its transport is
        built internally and exposes ``stream``).
        """
        resp = client.get(url, headers=headers)
        code = int(getattr(resp, "status_code", 0) or 0)
        if self._is_redirect(resp, code):
            return ("return", self._finish(
                SecFetchStatus.REDIRECT, url, source_id, code, None,
                f"redirect not allowed (HTTP {code})", attempts))
        if code != 200:
            raw_error = getattr(resp, "content", None)
            if isinstance(raw_error, (bytearray, memoryview)):
                raw_error = bytes(raw_error)
            if not isinstance(raw_error, bytes) or len(raw_error) > max_bytes:
                raw_error = None
            return self._non_200(code, url, source_id, attempts, body=raw_error)
        body = getattr(resp, "content", None)
        if isinstance(body, (bytearray, memoryview)):
            body = bytes(body)
        if body is not None and not isinstance(body, (bytes, str)):
            body = None
        if isinstance(body, str):
            body = body.encode("utf-8")
        if body is not None and len(body) > max_bytes:
            return ("return", self._finish(
                SecFetchStatus.OVERSIZED, url, source_id, code, None,
                f"body exceeds {max_bytes} bytes", attempts))
        if not body:
            return ("return", self._finish(
                SecFetchStatus.EMPTY_BODY, url, source_id, 200, None,
                "HTTP 200 with empty body", attempts))
        return ("return", self._finish(
            SecFetchStatus.OK, url, source_id, 200, body, "", attempts))

    def _non_200(
        self, code: int, url: str, source_id: str, attempts: int,
        *, body: Optional[bytes] = None,
    ) -> Tuple[str, Any]:
        """Classify a non-200 response, preserving any bounded failure body."""
        if 500 <= code <= 599:
            if code in RETRYABLE_STATUSES and attempts < self._max_retries:
                return ("retry", SecFetchStatus.SERVER_ERROR)
            return ("return", self._finish(SecFetchStatus.SERVER_ERROR, url,
                                           source_id, code, body, f"HTTP {code}", attempts))
        if code == 429:
            if attempts < self._max_retries:
                return ("retry", SecFetchStatus.RATE_LIMITED)
            return ("return", self._finish(SecFetchStatus.RATE_LIMITED, url,
                                           source_id, code, body, "HTTP 429", attempts))
        if code == 404:
            return ("return", self._finish(SecFetchStatus.NOT_FOUND, url,
                                           source_id, code, body, "HTTP 404", attempts))
        if code == 403:
            return ("return", self._finish(SecFetchStatus.FORBIDDEN, url,
                                           source_id, code, body, "HTTP 403", attempts))
        return ("return", self._finish(SecFetchStatus.HTTP_ERROR, url,
                                       source_id, code, body, f"HTTP {code}", attempts))

    @staticmethod
    def _is_redirect(resp: Any, code: int) -> bool:
        """True for a 3xx response, an ``is_redirect`` flag, or a followed redirect."""
        if 300 <= code < 400:
            return True
        if bool(getattr(resp, "is_redirect", False)):
            return True
        return bool(getattr(resp, "history", None))

    @staticmethod
    def _is_timeout(exc: Exception) -> bool:
        name = type(exc).__name__.lower()
        return "timeout" in name

    def _classify_success(
        self, url: str, source_id: str, body: Optional[bytes], attempts: int
    ) -> SecOutcome:
        if not body:
            return self._finish(SecFetchStatus.EMPTY_BODY, url, source_id, 200,
                                body, "HTTP 200 with empty body", attempts)
        # Validate that the payload is JSON. The bytes are preserved regardless;
        # a body that will not parse is an acquisition failure, never a success.
        try:
            json.loads(body.decode("utf-8"))
        except Exception as exc:
            return self._finish(SecFetchStatus.MALFORMED_JSON, url, source_id, 200,
                                body, f"JSON decode failed: {exc}", attempts)
        return self._finish(SecFetchStatus.OK, url, source_id, 200, body, "", attempts)

    def _finish(
        self,
        status: SecFetchStatus,
        url: str,
        source_id: str,
        http_status: Optional[int],
        body: Optional[bytes],
        error_detail: str,
        attempts: int,
    ) -> SecOutcome:
        sha = hashlib.sha256(body).hexdigest() if body else None
        return SecOutcome(
            status=status,
            url=url,
            source_id=source_id,
            retrieved_at=self._now(),
            http_status=http_status,
            body=body if body else None,
            sha256=sha,
            error_detail=error_detail,
            attempts=attempts,
        )


# ---------------------------------------------------------------------------
# Convenience: fetch and persist in one step
# ---------------------------------------------------------------------------
#: Direct reference to the class implementation captured at import time. The
#: production bridge calls this (not the instance attribute), so a subclass or a
#: later monkeypatch of the class attribute cannot redirect a production fetch.
_ORIGINAL_FETCH_RAW_BOUNDED = SecEdgarClient.fetch_raw_bounded

#: The one production transport builder, pinned at import time (T354/H2-C6).
#:
#: T353 showed that ``_TransportGrant.builder`` used to record whatever was
#: installed on the class *when the factory ran*, so a caller could substitute
#: ``SecEdgarClient._build_http_client`` before calling
#: :func:`build_production_sec_client` and the grant would then vouch for the
#: attacker's builder — a grant that used the live attribute as its own trust
#: reference. The reference below is captured once, at module import, from the
#: class definition itself; it is never re-derived from the class attribute.
#:
#: Limits (honest): same-process code that rebinds *this module global* can
#: still defeat the pin. Python offers no in-process isolation boundary; see the
#: module docstring's trust model. What the pin does close is the realistic
#: supply-chain/introspection case: monkeypatching the class attribute — the
#: documented test seam and the T353 exploit — no longer yields authority.
_PINNED_PRODUCTION_BUILDER = SecEdgarClient._build_http_client
_PINNED_PRODUCTION_BUILDER_CODE = _PINNED_PRODUCTION_BUILDER.__code__
_PINNED_PRODUCTION_BUILDER_QUALNAME = _PINNED_PRODUCTION_BUILDER.__qualname__


def _class_builder_substitution_error() -> Optional[str]:
    """Reason the installed class builder is not the pinned implementation.

    T356: there is no production-module test registration. Identity is the only
    accepted relationship: a registered/global test builder, a function that
    merely shares a code object, or any other substitute is a substitution.
    Test construction uses an injected client plus
    :func:`authorize_test_transport`, never the production factory.
    """
    current = getattr(SecEdgarClient, "_build_http_client", None)
    if current is _PINNED_PRODUCTION_BUILDER:
        return None
    return (
        "SecEdgarClient._build_http_client was replaced: production "
        "authorization refuses a substituted transport builder "
        "(T353/H2-C6)"
    )


def _has_production_grant(client: Any) -> bool:
    """True when ``client`` holds a live, non-test production grant."""
    with _TRANSPORT_LOCK:
        grant = _AUTHORIZED_TRANSPORTS.get(id(client))
    return (
        grant is not None
        and grant.owner is client
        and not grant.test_only
        and getattr(client, "_origin", None) == "production_candidate"
        and getattr(client, "_construction_builder", None) is _PINNED_PRODUCTION_BUILDER
    )


def fetch_and_store(
    client: SecEdgarClient, store: SecRawEvidenceStore, outcome: SecOutcome
) -> EvidenceRecord:
    """Persist an outcome's evidence and return the manifest record.

    Kept separate from the client so acquisition (network) and persistence
    (disk) are independently testable.
    """
    return store.put(outcome)
