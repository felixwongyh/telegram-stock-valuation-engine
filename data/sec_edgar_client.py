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
* It is imported by no production module.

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
from typing import Any, Callable, Dict, List, Optional

from config import get_logger

log = get_logger("data.sec_edgar_client")

#: Schema version of the manifest record. Bumped when the record shape changes,
#: so old manifests are never silently re-interpreted under new semantics.
MANIFEST_SCHEMA_VERSION = "1"

#: Descriptive User-Agent required by SEC fair-access policy. Overridable, but a
#: blank UA is rejected (SEC requires an identifiable agent; a default anonymous
#: one would be a silent policy violation).
DEFAULT_USER_AGENT = "ValuationEngine-Audit/1.0 (research; contact@example.com)"

#: SEC fair-access guidance: stay under 10 requests/second. 0.11s between
#: requests keeps us safely below that. Configurable for tests.
DEFAULT_MIN_INTERVAL_SECONDS = 0.11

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

        Never overwrites an existing payload. If the digest already exists, the
        bytes on disk are left untouched (they are identical by definition of the
        content address) and only the manifest grows.
        """
        sha = outcome.sha256
        size = len(outcome.body) if outcome.body is not None else None

        if outcome.body is not None and sha is not None:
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
    """

    def __init__(
        self,
        *,
        user_agent: str = DEFAULT_USER_AGENT,
        client: Any = None,
        max_retries: int = 3,
        backoff_seconds: float = 1.5,
        timeout_seconds: float = 30.0,
        min_interval_seconds: float = DEFAULT_MIN_INTERVAL_SECONDS,
        now_fn: Optional[Callable[[], datetime]] = None,
        sleep_fn: Optional[Callable[[float], None]] = None,
        monotonic_fn: Optional[Callable[[], float]] = None,
    ) -> None:
        ua = (user_agent or "").strip()
        if not ua:
            raise ValueError("a non-blank User-Agent is required by SEC fair-access policy")
        self._ua = ua
        self._client = client
        self._max_retries = max(1, int(max_retries))
        self._backoff = float(backoff_seconds)
        self._timeout = float(timeout_seconds)
        self._min_interval = max(0.0, float(min_interval_seconds))
        self._now = now_fn or (lambda: datetime.now(timezone.utc))
        self._sleep = sleep_fn or time.sleep
        self._monotonic = monotonic_fn or time.monotonic
        self._last_request_at: Optional[float] = None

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
        return self._fetch(url, source_id=f"sec:submissions:{c}")

    def fetch_companyconcept(self, cik: Any, taxonomy: Any, tag: Any) -> SecOutcome:
        c = self.normalize_cik(cik)
        if c is None:
            return self._invalid(cik, "companyconcept", "CIK")
        if not isinstance(taxonomy, str) or not _NAME_RE.match(taxonomy):
            return self._invalid(taxonomy, "companyconcept", "taxonomy")
        if not isinstance(tag, str) or not _NAME_RE.match(tag):
            return self._invalid(tag, "companyconcept", "tag")
        url = _COMPANYCONCEPT_URL.format(cik=c, taxonomy=taxonomy, tag=tag)
        return self._fetch(url, source_id=f"sec:companyconcept:{c}:{taxonomy}:{tag}")

    def fetch_companyfacts(self, cik: Any) -> SecOutcome:
        c = self.normalize_cik(cik)
        if c is None:
            return self._invalid(cik, "companyfacts", "CIK")
        url = _COMPANYFACTS_URL.format(cik=c)
        return self._fetch(url, source_id=f"sec:companyfacts:{c}")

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

    def _http_client(self) -> Any:
        if self._client is not None:
            return self._client, False
        import httpx  # lazy: unit tests inject a client and never import httpx

        return httpx.Client(timeout=httpx.Timeout(self._timeout, connect=10.0)), True

    def _fetch(self, url: str, *, source_id: str) -> SecOutcome:
        client, close = self._http_client()
        attempts = 0
        try:
            for attempt in range(self._max_retries):
                attempts = attempt + 1
                self._throttle()
                try:
                    resp = client.get(url, headers={"User-Agent": self._ua})
                except Exception as exc:  # timeout / connection / TLS / etc.
                    if self._is_timeout(exc):
                        status = SecFetchStatus.TIMEOUT
                    else:
                        status = SecFetchStatus.NETWORK_ERROR
                    if attempt == self._max_retries - 1:
                        return self._finish(status, url, source_id, None, None,
                                            f"{type(exc).__name__}: {exc}", attempts)
                    self._sleep(self._backoff * (2 ** attempt))
                    continue

                code = int(getattr(resp, "status_code", 0) or 0)
                body = getattr(resp, "content", None)

                if code == 200:
                    return self._classify_success(url, source_id, body, attempts)

                if code in (429, 500, 502, 503, 504):
                    status = (SecFetchStatus.RATE_LIMITED if code == 429
                              else SecFetchStatus.SERVER_ERROR)
                    if attempt == self._max_retries - 1:
                        return self._finish(status, url, source_id, code, body,
                                            f"HTTP {code}", attempts)
                    self._sleep(self._backoff * (2 ** attempt))
                    continue

                if code == 404:
                    return self._finish(SecFetchStatus.NOT_FOUND, url, source_id,
                                        code, body, "HTTP 404", attempts)
                if code == 403:
                    return self._finish(SecFetchStatus.FORBIDDEN, url, source_id,
                                        code, body, "HTTP 403", attempts)
                return self._finish(SecFetchStatus.HTTP_ERROR, url, source_id,
                                    code, body, f"HTTP {code}", attempts)
            # Unreachable, but fail closed if the loop logic ever changes.
            return self._finish(SecFetchStatus.NETWORK_ERROR, url, source_id, None,
                                None, "retries exhausted", attempts)
        finally:
            if close:
                try:
                    client.close()
                except Exception:
                    pass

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
