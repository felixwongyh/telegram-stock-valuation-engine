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
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Dict, FrozenSet, List, Optional, Tuple
from urllib.parse import urlsplit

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


@dataclass(frozen=True)
class SecTlsConfig:
    """Resolved transport policy. Built by :func:`resolve_sec_tls_config`."""

    profile: SecTlsProfile = SecTlsProfile.OFF
    ca_bundle_path: Optional[Path] = None
    host_allowlist: FrozenSet[str] = SEC_TLS_HOST_ALLOWLIST
    timeout_seconds: float = 30.0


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
    return SecTlsConfig(
        profile=profile,
        ca_bundle_path=path,
        timeout_seconds=timeout,
    )

def build_production_sec_client(
    *,
    environ: Optional[Dict[str, str]] = None,
    **kwargs: Any,
) -> "SecEdgarClient":
    """The single production SEC client factory.

    Every production caller builds its client through this function so that
    ``UVE_SEC_TLS_PROFILE=CONTROLLED`` can never be silently bypassed by a
    default-constructed OFF client. The transport policy is resolved once, from
    the environment (or an explicitly supplied mapping); an invalid controlled
    configuration raises :class:`SecTlsConfigError`.

    Callers must treat a raise here as a fail-closed refusal. They must not fall
    back to a default/ambient HTTP client: doing so would silently downgrade a
    controlled deployment to ambient trust.
    """
    return SecEdgarClient(tls_config=resolve_sec_tls_config(environ), **kwargs)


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
        self._max_retries = max(1, int(max_retries))
        self._backoff = float(backoff_seconds)
        self._timeout = float(timeout_seconds)
        self._min_interval = max(0.0, float(min_interval_seconds))
        self._now = now_fn or (lambda: datetime.now(timezone.utc))
        self._sleep = sleep_fn or time.sleep
        self._monotonic = monotonic_fn or time.monotonic
        self._last_request_at: Optional[float] = None

    @property
    def tls_config(self) -> SecTlsConfig:
        """The effective transport policy this client will actually use."""
        return self._tls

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

    def _build_http_client(self) -> Any:
        """Construct the default HTTP client. May raise; callers must contain it."""
        import httpx  # lazy: unit tests inject a client and never import httpx

        if self._tls.profile is SecTlsProfile.CONTROLLED:
            return httpx.Client(
                verify=str(self._tls.ca_bundle_path),
                trust_env=False,
                follow_redirects=False,
                timeout=httpx.Timeout(self._tls.timeout_seconds, connect=10.0),
            )
        return httpx.Client(timeout=httpx.Timeout(self._timeout, connect=10.0))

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
        controlled_error = self._controlled_url_error(url)
        if controlled_error is not None:
            return controlled_error
        attempts = 0
        close = False
        try:
            if self._client is not None:
                client = self._client
            else:
                client, close = self._build_http_client(), True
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
def fetch_and_store(
    client: SecEdgarClient, store: SecRawEvidenceStore, outcome: SecOutcome
) -> EvidenceRecord:
    """Persist an outcome's evidence and return the manifest record.

    Kept separate from the client so acquisition (network) and persistence
    (disk) are independently testable.
    """
    return store.put(outcome)
