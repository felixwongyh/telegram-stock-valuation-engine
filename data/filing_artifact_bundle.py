"""data/filing_artifact_bundle.py — T218 controlled SEC filing artifact bundle.

Scope (acquisition only)
------------------------
Retrieve and preserve the exact SEC filing artifact chain for one original
filing — ``index.json`` → primary document → XBRL instance — as an immutable,
fail-closed bundle with byte-level integrity and exact source identity.

This module uses the existing controlled transport
(``data.sec_edgar_client.SecEdgarClient.fetch_raw``) and adds only what that
transport does not: host/path validation, response-size limits, metadata-driven
document selection, CIK/accession binding and a recomputed-digest / source-id
check. It does not invent a new transport.

What this does NOT establish (see docs/audit/T218_SEC_ARTIFACT_BUNDLE.md)
------------------------------------------------------------------------
* SEC-origin authentication (a 200 + hash is not proof SEC served it).
* Filing-identity proof beyond the requested CIK/accession binding.
* Primary-document ↔ instance *semantic* correspondence (only that both were
  located in the same accession index and fetched by exact URL).
* Parsed-fact correctness or Tier-2 provenance. No production caller; no
  qualification / valuation / SOLVED linkage.

SEC data is external untrusted input; bytes are treated purely as data.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Optional, Tuple
from urllib.parse import urlsplit

from data.sec_edgar_client import SecEdgarClient

_SEC_ARCHIVE_HOST = "www.sec.gov"
_ARCHIVE_BASE = "https://www.sec.gov/Archives/edgar/data"
_INDEX_URL = _ARCHIVE_BASE + "/{cik}/{accession}/index.json"
_FILE_URL = _ARCHIVE_BASE + "/{cik}/{accession}/{name}"

#: SEC accession number, dashed canonical form: 10-2-6 digits.
_ACCESSION_RE = re.compile(r"^\d{10}-\d{2}-\d{6}$")
#: A single archive filename segment (no separators; traversal handled separately).
_SAFE_FILENAME_RE = re.compile(r"^[A-Za-z0-9._-]+$")
#: The EDGAR index ``type`` for the XBRL instance exhibit.
_XBRL_INSTANCE_TYPE = "EX-101.INS"

#: Hard cap on a single artifact body (bytes). Bounds memory / DoS on oversized
#: or adversarial responses. Conservative default; overridable per call.
DEFAULT_MAX_ARTIFACT_BYTES = 32 * 1024 * 1024


class ArtifactRole(str, Enum):
    INDEX = "INDEX"
    PRIMARY_DOCUMENT = "PRIMARY_DOCUMENT"
    XBRL_INSTANCE = "XBRL_INSTANCE"


class RefusalCode:
    """Explicit, stable refusal vocabulary (string codes on the result)."""

    INVALID_CIK = "INVALID_CIK"
    INVALID_ACCESSION = "INVALID_ACCESSION"
    INVALID_FORM = "INVALID_FORM"
    AMENDMENT_NOT_SUPPORTED = "AMENDMENT_NOT_SUPPORTED"
    ACCESSION_MISMATCH = "ACCESSION_MISMATCH"
    ACCESSION_CIK_MISMATCH = "ACCESSION_CIK_MISMATCH"
    UNSAFE_ARCHIVE_PATH = "UNSAFE_ARCHIVE_PATH"
    UNEXPECTED_HOST = "UNEXPECTED_HOST"

    INDEX_FETCH_FAILED = "INDEX_FETCH_FAILED"
    INDEX_EMPTY_BODY = "INDEX_EMPTY_BODY"
    INDEX_MALFORMED_JSON = "INDEX_MALFORMED_JSON"
    INDEX_MISSING_DIRECTORY = "INDEX_MISSING_DIRECTORY"

    MISSING_PRIMARY_DOCUMENT = "MISSING_PRIMARY_DOCUMENT"
    AMBIGUOUS_PRIMARY_DOCUMENT = "AMBIGUOUS_PRIMARY_DOCUMENT"
    MISSING_XBRL_INSTANCE = "MISSING_XBRL_INSTANCE"
    AMBIGUOUS_XBRL_INSTANCE = "AMBIGUOUS_XBRL_INSTANCE"
    PRIMARY_INSTANCE_COLLISION = "PRIMARY_INSTANCE_COLLISION"

    PRIMARY_FETCH_FAILED = "PRIMARY_FETCH_FAILED"
    PRIMARY_EMPTY_BODY = "PRIMARY_EMPTY_BODY"
    INSTANCE_FETCH_FAILED = "INSTANCE_FETCH_FAILED"
    INSTANCE_EMPTY_BODY = "INSTANCE_EMPTY_BODY"

    ARTIFACT_TOO_LARGE = "ARTIFACT_TOO_LARGE"
    INVALID_MAX_BYTES = "INVALID_MAX_BYTES"
    REDIRECT_NOT_ALLOWED = "REDIRECT_NOT_ALLOWED"
    DIGEST_MISMATCH = "DIGEST_MISMATCH"
    SOURCE_IDENTITY_MISSING = "SOURCE_IDENTITY_MISSING"
    SOURCE_IDENTITY_MISMATCH = "SOURCE_IDENTITY_MISMATCH"
    URL_MISMATCH = "URL_MISMATCH"
    TRANSPORT_UNAVAILABLE = "TRANSPORT_UNAVAILABLE"
    TRANSPORT_ERROR = "TRANSPORT_ERROR"


# ---------------------------------------------------------------------------
# Immutable models
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class FilingArtifactIdentity:
    """Exact identity of one retrieved artifact (bound to CIK + accession)."""

    cik: str                      # zero-padded 10-digit CIK
    accession: str                # canonical dashed accession
    role: ArtifactRole
    url: str
    sha256: str                   # digest recomputed from the exact bytes
    byte_length: int
    source_id: str                # acquisition-path-constructed source identity
    retrieved_at: Optional[datetime]
    http_status: Optional[int]
    filename: str                 # archive filename ("" is never produced)
    index_name: Optional[str] = None
    index_type: Optional[str] = None
    index_size: Optional[str] = None
    index_last_modified: Optional[str] = None


@dataclass(frozen=True)
class RetrievedFilingArtifact:
    """One artifact: exact bytes plus its immutable identity."""

    identity: FilingArtifactIdentity
    body: bytes = field(repr=False)


@dataclass(frozen=True)
class FilingArtifactBundle:
    """The complete, immutable original-filing artifact chain."""

    cik: str
    accession: str
    form: str
    index: RetrievedFilingArtifact
    primary_document: RetrievedFilingArtifact
    xbrl_instance: RetrievedFilingArtifact
    retrieved_at: Optional[datetime]

    def __post_init__(self) -> None:
        _validate_bundle(self)


@dataclass(frozen=True)
class ArtifactBundleRefusal:
    """Explicit refusal. The complete bundle is refused — never partial."""

    code: str
    detail: str
    cik: Optional[str] = None
    accession: Optional[str] = None
    role: Optional[ArtifactRole] = None


@dataclass(frozen=True)
class FilingArtifactBundleResult:
    bundle: Optional[FilingArtifactBundle] = None
    refusal: Optional[ArtifactBundleRefusal] = None

    @property
    def ok(self) -> bool:
        return self.bundle is not None and self.refusal is None


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------
def fetch_filing_artifact_bundle(
    client: Any,
    *,
    cik: Any,
    accession: Any,
    form: Any,
    max_artifact_bytes: int = DEFAULT_MAX_ARTIFACT_BYTES,
) -> FilingArtifactBundleResult:
    """Acquire the original filing's index + primary document + XBRL instance.

    Fail-closed: any invalid identity, missing/ambiguous document, unsafe path,
    non-OK / empty / oversized / digest-mismatched response, or transport
    identity mismatch refuses the *entire* bundle. Never returns a partial bundle.
    """
    norm_cik = SecEdgarClient.normalize_cik(cik)
    if norm_cik is None:
        return _refuse(RefusalCode.INVALID_CIK, f"invalid CIK: {cik!r}")

    acc = accession.strip() if isinstance(accession, str) else ""
    if not _ACCESSION_RE.match(acc):
        return _refuse(RefusalCode.INVALID_ACCESSION, f"invalid accession: {accession!r}", cik=norm_cik)

    frm = form.strip() if isinstance(form, str) else ""
    if not frm:
        return _refuse(RefusalCode.INVALID_FORM, "missing form", cik=norm_cik, accession=acc)
    if "/" in frm:
        return _refuse(RefusalCode.AMENDMENT_NOT_SUPPORTED,
                       f"amended filings not supported: {frm!r}", cik=norm_cik, accession=acc)
    if frm.upper() == _XBRL_INSTANCE_TYPE:
        return _refuse(RefusalCode.INVALID_FORM, f"not a filing form: {frm!r}", cik=norm_cik, accession=acc)

    if isinstance(max_artifact_bytes, bool) or not isinstance(max_artifact_bytes, int) or max_artifact_bytes <= 0:
        return _refuse(RefusalCode.INVALID_MAX_BYTES,
                       f"invalid max_artifact_bytes: {max_artifact_bytes!r}", cik=norm_cik, accession=acc)

    if not callable(getattr(client, "fetch_raw_bounded", None)):
        return _refuse(RefusalCode.TRANSPORT_UNAVAILABLE,
                       "client does not provide a callable fetch_raw_bounded()",
                       cik=norm_cik, accession=acc)

    cik_int = str(int(norm_cik))
    acc_nodash = acc.replace("-", "")

    # --- index.json -----------------------------------------------------
    index_url = _INDEX_URL.format(cik=cik_int, accession=acc_nodash)
    if not _is_expected_archive_url(index_url, cik_int, acc_nodash):
        return _refuse(RefusalCode.UNEXPECTED_HOST, f"unexpected index URL: {index_url!r}",
                       cik=norm_cik, accession=acc, role=ArtifactRole.INDEX)
    index_art, refusal = _acquire(client, index_url, cik=norm_cik, accession=acc,
                                  role=ArtifactRole.INDEX, filename="index.json",
                                  max_bytes=max_artifact_bytes)
    if refusal is not None:
        return FilingArtifactBundleResult(refusal=refusal)

    try:
        index_json = json.loads(index_art.body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return _refuse(RefusalCode.INDEX_MALFORMED_JSON, "index.json is not valid UTF-8 JSON",
                       cik=norm_cik, accession=acc, role=ArtifactRole.INDEX)

    directory = index_json.get("directory") if isinstance(index_json, dict) else None
    if not isinstance(directory, dict):
        return _refuse(RefusalCode.INDEX_MISSING_DIRECTORY, "index.json has no directory object",
                       cik=norm_cik, accession=acc, role=ArtifactRole.INDEX)

    dir_name = directory.get("name")
    if dir_name is not None and str(dir_name).strip() != acc:
        return _refuse(RefusalCode.ACCESSION_MISMATCH,
                       f"index directory name {dir_name!r} != requested accession {acc!r}",
                       cik=norm_cik, accession=acc, role=ArtifactRole.INDEX)
    parent = directory.get("parent-dir")
    if parent is not None and str(parent).strip() not in (cik_int, norm_cik):
        return _refuse(RefusalCode.ACCESSION_CIK_MISMATCH,
                       f"index parent-dir {parent!r} != CIK {cik_int!r}",
                       cik=norm_cik, accession=acc, role=ArtifactRole.INDEX)

    items = directory.get("item")
    if not isinstance(items, list):
        return _refuse(RefusalCode.INDEX_MISSING_DIRECTORY, "index directory has no item list",
                       cik=norm_cik, accession=acc, role=ArtifactRole.INDEX)

    primaries = [it for it in items if isinstance(it, dict) and _norm_type(it.get("type")) == _norm_type(frm)]
    instances = [it for it in items if isinstance(it, dict) and _norm_type(it.get("type")) == _XBRL_INSTANCE_TYPE]

    if not primaries:
        return _refuse(RefusalCode.MISSING_PRIMARY_DOCUMENT,
                       f"no index item of type {frm!r}", cik=norm_cik, accession=acc,
                       role=ArtifactRole.PRIMARY_DOCUMENT)
    if len(primaries) > 1:
        return _refuse(RefusalCode.AMBIGUOUS_PRIMARY_DOCUMENT,
                       f"{len(primaries)} index items of type {frm!r}", cik=norm_cik,
                       accession=acc, role=ArtifactRole.PRIMARY_DOCUMENT)
    if not instances:
        return _refuse(RefusalCode.MISSING_XBRL_INSTANCE,
                       f"no index item of type {_XBRL_INSTANCE_TYPE!r}", cik=norm_cik,
                       accession=acc, role=ArtifactRole.XBRL_INSTANCE)
    if len(instances) > 1:
        return _refuse(RefusalCode.AMBIGUOUS_XBRL_INSTANCE,
                       f"{len(instances)} index items of type {_XBRL_INSTANCE_TYPE!r}",
                       cik=norm_cik, accession=acc, role=ArtifactRole.XBRL_INSTANCE)

    p_item, i_item = primaries[0], instances[0]
    p_name = _safe_name(p_item.get("name"))
    i_name = _safe_name(i_item.get("name"))
    if p_name is None or i_name is None:
        return _refuse(RefusalCode.UNSAFE_ARCHIVE_PATH,
                       f"unsafe archive filename(s): {p_item.get('name')!r} / {i_item.get('name')!r}",
                       cik=norm_cik, accession=acc)
    if p_name == i_name:
        return _refuse(RefusalCode.PRIMARY_INSTANCE_COLLISION,
                       f"primary document and instance are the same file {p_name!r}",
                       cik=norm_cik, accession=acc)

    p_url = _FILE_URL.format(cik=cik_int, accession=acc_nodash, name=p_name)
    i_url = _FILE_URL.format(cik=cik_int, accession=acc_nodash, name=i_name)
    if not _is_expected_archive_url(p_url, cik_int, acc_nodash):
        return _refuse(RefusalCode.UNEXPECTED_HOST, f"unexpected primary URL: {p_url!r}",
                       cik=norm_cik, accession=acc, role=ArtifactRole.PRIMARY_DOCUMENT)
    if not _is_expected_archive_url(i_url, cik_int, acc_nodash):
        return _refuse(RefusalCode.UNEXPECTED_HOST, f"unexpected instance URL: {i_url!r}",
                       cik=norm_cik, accession=acc, role=ArtifactRole.XBRL_INSTANCE)

    # --- primary document ----------------------------------------------
    primary_art, refusal = _acquire(
        client, p_url, cik=norm_cik, accession=acc, role=ArtifactRole.PRIMARY_DOCUMENT,
        filename=p_name, max_bytes=max_artifact_bytes,
        index_name=_opt_str(p_item.get("name")), index_type=_opt_str(p_item.get("type")),
        index_size=_opt_str(p_item.get("size")), index_last_modified=_opt_str(p_item.get("last-modified")),
    )
    if refusal is not None:
        return FilingArtifactBundleResult(refusal=refusal)

    # --- XBRL instance -------------------------------------------------
    instance_art, refusal = _acquire(
        client, i_url, cik=norm_cik, accession=acc, role=ArtifactRole.XBRL_INSTANCE,
        filename=i_name, max_bytes=max_artifact_bytes,
        index_name=_opt_str(i_item.get("name")), index_type=_opt_str(i_item.get("type")),
        index_size=_opt_str(i_item.get("size")), index_last_modified=_opt_str(i_item.get("last-modified")),
    )
    if refusal is not None:
        return FilingArtifactBundleResult(refusal=refusal)

    bundle = FilingArtifactBundle(
        cik=norm_cik,
        accession=acc,
        form=frm,
        index=index_art,
        primary_document=primary_art,
        xbrl_instance=instance_art,
        retrieved_at=index_art.identity.retrieved_at,
    )
    return FilingArtifactBundleResult(bundle=bundle)


# ---------------------------------------------------------------------------
# Acquisition of one artifact (digest + source identity verified from bytes)
# ---------------------------------------------------------------------------
def _acquire(
    client: Any,
    url: str,
    *,
    cik: str,
    accession: str,
    role: ArtifactRole,
    filename: str,
    max_bytes: int,
    index_name: Optional[str] = None,
    index_type: Optional[str] = None,
    index_size: Optional[str] = None,
    index_last_modified: Optional[str] = None,
) -> Tuple[Optional[RetrievedFilingArtifact], Optional[ArtifactBundleRefusal]]:
    expected_source_id = f"sec:artifact:{cik}:{accession}:{role.value}"
    bounded = getattr(client, "fetch_raw_bounded", None)
    if not callable(bounded):
        return None, _refusal(RefusalCode.TRANSPORT_UNAVAILABLE,
                             "client does not provide a callable fetch_raw_bounded()",
                             cik=cik, accession=accession, role=role)
    try:
        outcome = bounded(url, source_id=expected_source_id, max_bytes=max_bytes)
    except Exception as exc:  # the transport must never raise; contain it if it does
        return None, _refusal(RefusalCode.TRANSPORT_ERROR, f"fetch raised {type(exc).__name__}: {exc}",
                             cik=cik, accession=accession, role=role)
    if outcome is None:
        return None, _refusal(RefusalCode.TRANSPORT_ERROR, "transport returned None",
                             cik=cik, accession=accession, role=role)

    status = getattr(outcome, "status", None)
    ok = bool(getattr(outcome, "ok", status is not None and getattr(status, "value", None) == "OK"))
    if not ok:
        sval = getattr(status, "value", str(status))
        if sval == "OVERSIZED":
            code = RefusalCode.ARTIFACT_TOO_LARGE
        elif sval == "REDIRECT":
            code = RefusalCode.REDIRECT_NOT_ALLOWED
        elif sval == "EMPTY_BODY":
            code = _empty_code(role)
        else:
            code = _fetch_failed_code(role)
        return None, _refusal(code, f"{role.value} acquisition failed: status={sval}",
                             cik=cik, accession=accession, role=role)

    body = getattr(outcome, "body", None)
    if not body:
        return None, _refusal(_empty_code(role), f"{role.value} returned an empty body",
                             cik=cik, accession=accession, role=role)
    if len(body) > max_bytes:
        return None, _refusal(RefusalCode.ARTIFACT_TOO_LARGE,
                             f"{role.value} body {len(body)} > limit {max_bytes}",
                             cik=cik, accession=accession, role=role)

    if getattr(outcome, "url", None) != url:
        return None, _refusal(RefusalCode.URL_MISMATCH,
                             f"transport URL {getattr(outcome, 'url', None)!r} != {url!r}",
                             cik=cik, accession=accession, role=role)

    source_id = getattr(outcome, "source_id", None)
    if not source_id:
        return None, _refusal(RefusalCode.SOURCE_IDENTITY_MISSING,
                             f"{role.value} outcome has no source identity",
                             cik=cik, accession=accession, role=role)
    if source_id != expected_source_id:
        return None, _refusal(RefusalCode.SOURCE_IDENTITY_MISMATCH,
                             f"{role.value} source_id {source_id!r} != {expected_source_id!r}",
                             cik=cik, accession=accession, role=role)

    digest = hashlib.sha256(body).hexdigest()
    if getattr(outcome, "sha256", None) != digest:
        return None, _refusal(RefusalCode.DIGEST_MISMATCH,
                             f"{role.value} transport digest != recomputed digest",
                             cik=cik, accession=accession, role=role)

    identity = FilingArtifactIdentity(
        cik=cik,
        accession=accession,
        role=role,
        url=url,
        sha256=digest,
        byte_length=len(body),
        source_id=expected_source_id,
        retrieved_at=getattr(outcome, "retrieved_at", None),
        http_status=getattr(outcome, "http_status", None),
        filename=filename,
        index_name=index_name,
        index_type=index_type,
        index_size=index_size,
        index_last_modified=index_last_modified,
    )
    return RetrievedFilingArtifact(identity=identity, body=bytes(body)), None


# ---------------------------------------------------------------------------
# Validation helpers
# ---------------------------------------------------------------------------
def _validate_bundle(bundle: "FilingArtifactBundle") -> None:
    """Defense-in-depth: a constructed bundle must be internally consistent."""
    expected = (
        (bundle.index, ArtifactRole.INDEX),
        (bundle.primary_document, ArtifactRole.PRIMARY_DOCUMENT),
        (bundle.xbrl_instance, ArtifactRole.XBRL_INSTANCE),
    )
    for art, role in expected:
        if art.identity.role is not role:
            raise ValueError(f"artifact role {art.identity.role} != {role}")
        if art.identity.cik != bundle.cik or art.identity.accession != bundle.accession:
            raise ValueError("artifact not bound to bundle CIK/accession")
        if not isinstance(art.body, bytes):
            raise ValueError("artifact body must be bytes")
        if art.identity.byte_length != len(art.body):
            raise ValueError("artifact byte_length does not match body")
        if art.identity.sha256 != hashlib.sha256(art.body).hexdigest():
            raise ValueError("artifact sha256 does not match body")
    if bundle.primary_document.identity.filename == bundle.xbrl_instance.identity.filename:
        raise ValueError("primary document and instance share a filename")
    if bundle.primary_document.identity.url == bundle.xbrl_instance.identity.url:
        raise ValueError("primary document and instance share a URL")


def _is_expected_archive_url(url: str, cik_int: str, acc_nodash: str) -> bool:
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    if parts.scheme != "https" or parts.netloc != _SEC_ARCHIVE_HOST:
        return False
    return parts.path.startswith(f"/Archives/edgar/data/{cik_int}/{acc_nodash}/")


def _safe_name(name: Any) -> Optional[str]:
    if not isinstance(name, str):
        return None
    n = name.strip()
    if not n or n in (".", "..") or set(n) <= {"."}:
        return None
    if "/" in n or "\\" in n:
        return None
    if not _SAFE_FILENAME_RE.match(n):
        return None
    return n


def _norm_type(value: Any) -> str:
    return str(value).strip().upper() if value is not None else ""


def _opt_str(value: Any) -> Optional[str]:
    if value is None:
        return None
    s = str(value)
    return s if s else None


def _fetch_failed_code(role: ArtifactRole) -> str:
    return {
        ArtifactRole.INDEX: RefusalCode.INDEX_FETCH_FAILED,
        ArtifactRole.PRIMARY_DOCUMENT: RefusalCode.PRIMARY_FETCH_FAILED,
        ArtifactRole.XBRL_INSTANCE: RefusalCode.INSTANCE_FETCH_FAILED,
    }[role]


def _empty_code(role: ArtifactRole) -> str:
    return {
        ArtifactRole.INDEX: RefusalCode.INDEX_EMPTY_BODY,
        ArtifactRole.PRIMARY_DOCUMENT: RefusalCode.PRIMARY_EMPTY_BODY,
        ArtifactRole.XBRL_INSTANCE: RefusalCode.INSTANCE_EMPTY_BODY,
    }[role]


def _refusal(code: str, detail: str, *, cik: Optional[str] = None,
             accession: Optional[str] = None, role: Optional[ArtifactRole] = None) -> ArtifactBundleRefusal:
    return ArtifactBundleRefusal(code=code, detail=detail, cik=cik, accession=accession, role=role)


def _refuse(code: str, detail: str, *, cik: Optional[str] = None,
            accession: Optional[str] = None, role: Optional[ArtifactRole] = None) -> FilingArtifactBundleResult:
    return FilingArtifactBundleResult(
        refusal=_refusal(code, detail, cik=cik, accession=accession, role=role)
    )


__all__ = [
    "ArtifactBundleRefusal",
    "ArtifactRole",
    "DEFAULT_MAX_ARTIFACT_BYTES",
    "FilingArtifactBundle",
    "FilingArtifactBundleResult",
    "FilingArtifactIdentity",
    "RefusalCode",
    "RetrievedFilingArtifact",
    "fetch_filing_artifact_bundle",
]
