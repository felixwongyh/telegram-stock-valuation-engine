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
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from html.parser import HTMLParser
from typing import Any, List, Optional, Tuple
from urllib.parse import parse_qs, urlsplit

from data.filing_instance_facts import parse_consolidated_facts
from data.sec_edgar_client import SecEdgarClient

_SEC_ARCHIVE_HOST = "www.sec.gov"
_ARCHIVE_BASE = "https://www.sec.gov/Archives/edgar/data"
_INDEX_URL = _ARCHIVE_BASE + "/{cik}/{accession}/index.json"
_FILE_URL = _ARCHIVE_BASE + "/{cik}/{accession}/{name}"

#: SEC accession number, dashed canonical form: 10-2-6 digits.
_ACCESSION_RE = re.compile(r"^\d{10}-\d{2}-\d{6}$")
#: A single archive filename segment (no separators; traversal handled separately).
_SAFE_FILENAME_RE = re.compile(r"^[A-Za-z0-9._-]+$")
#: The EDGAR document-table ``Type`` for the conventional XBRL instance exhibit.
_XBRL_INSTANCE_TYPE = "EX-101.INS"
#: XBRL instance root namespace (conventional instance).
_XBRLI_NS = "http://www.xbrl.org/2003/instance"
#: SEC filing-directory document-table filenames to try (``-index.htm`` preferred).
_FILING_INDEX_SUFFIXES = ("-index.htm", "-index.html")

#: Hard cap on a single artifact body (bytes). Bounds memory / DoS on oversized
#: or adversarial responses. Conservative default; overridable per call.
DEFAULT_MAX_ARTIFACT_BYTES = 32 * 1024 * 1024


class ArtifactRole(str, Enum):
    INDEX = "INDEX"
    FILING_INDEX = "FILING_INDEX"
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

    FILING_INDEX_FETCH_FAILED = "FILING_INDEX_FETCH_FAILED"
    FILING_INDEX_EMPTY_BODY = "FILING_INDEX_EMPTY_BODY"
    FILING_INDEX_MALFORMED = "FILING_INDEX_MALFORMED"

    AMBIGUOUS_INVENTORY = "AMBIGUOUS_INVENTORY"
    CANDIDATE_NOT_IN_INVENTORY = "CANDIDATE_NOT_IN_INVENTORY"

    MISSING_PRIMARY_DOCUMENT = "MISSING_PRIMARY_DOCUMENT"
    AMBIGUOUS_PRIMARY_DOCUMENT = "AMBIGUOUS_PRIMARY_DOCUMENT"
    MISSING_XBRL_INSTANCE = "MISSING_XBRL_INSTANCE"
    AMBIGUOUS_XBRL_INSTANCE = "AMBIGUOUS_XBRL_INSTANCE"
    NON_CONVENTIONAL_XML = "NON_CONVENTIONAL_XML"
    MALFORMED_XML = "MALFORMED_XML"
    STRUCTURALLY_INVALID_INSTANCE = "STRUCTURALLY_INVALID_INSTANCE"
    ENTITY_CIK_MISMATCH = "ENTITY_CIK_MISMATCH"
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
    TRANSPORT_UNAUTHORIZED = "TRANSPORT_UNAUTHORIZED"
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
class InstanceDiagnostic:
    """One bounded parser diagnostic retained on a structurally accepted instance."""

    code: str
    context_id: Optional[str] = None
    concept: Optional[str] = None
    detail: Optional[str] = None


@dataclass(frozen=True)
class InstanceClassification:
    """Classification outcome plus immutable, bounded diagnostics."""

    status: str
    diagnostics: Tuple[InstanceDiagnostic, ...] = ()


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
    instance_diagnostics: Tuple[InstanceDiagnostic, ...] = ()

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

    # T356: a method name is not authorization. Production acquisition must use
    # the genuine factory-authorized client; test injection is allowed only
    # inside the explicit test seam and remains non-production.
    try:
        from data.sec_edgar_client import (
            AUTHORITY_PRODUCTION,
            AUTHORITY_TEST,
            client_authority,
            sec_test_seam_active,
        )

        _authorized = (
            client_authority(client) in (AUTHORITY_PRODUCTION, AUTHORITY_TEST)
            or sec_test_seam_active()
        )
    except Exception:
        _authorized = False
    if not _authorized:
        return _refuse(
            RefusalCode.TRANSPORT_UNAUTHORIZED,
            "filing artifact acquisition requires the authorized SEC transport",
            cik=norm_cik, accession=acc,
        )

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
    if dir_name is not None:
        refusal = _validate_index_path(
            dir_name, kind="directory", cik_int=cik_int, acc_nodash=acc_nodash,
            cik=norm_cik, accession=acc)
        if refusal is not None:
            return FilingArtifactBundleResult(refusal=refusal)
    parent = directory.get("parent-dir")
    if parent is not None:
        refusal = _validate_index_path(
            parent, kind="parent", cik_int=cik_int, acc_nodash=acc_nodash,
            cik=norm_cik, accession=acc)
        if refusal is not None:
            return FilingArtifactBundleResult(refusal=refusal)

    items = directory.get("item")
    if not isinstance(items, list):
        return _refuse(RefusalCode.INDEX_MISSING_DIRECTORY, "index directory has no item list",
                       cik=norm_cik, accession=acc, role=ArtifactRole.INDEX)

    # ``item[].type`` is a media/icon type, NOT the SEC document type. Treat
    # ``item[]`` purely as an accession-directory inventory (filename/size/mtime).
    inventory, inventory_refusal = _build_inventory(items, cik=norm_cik, accession=acc)
    if inventory_refusal is not None:
        return FilingArtifactBundleResult(refusal=inventory_refusal)

    # --- filing directory document table (-index.htm) ------------------
    table_rows, table_refusal = _fetch_document_table(
        client, cik=norm_cik, accession=acc, cik_int=cik_int, acc_nodash=acc_nodash,
        max_bytes=max_artifact_bytes,
    )
    if table_refusal is not None:
        return FilingArtifactBundleResult(refusal=table_refusal)

    # --- primary document: selected by document-table Type -------------
    form_norm = _norm_type(frm)
    primary_rows = [r for r in table_rows if _norm_type(r.doc_type) == form_norm]
    if not primary_rows:
        return _refuse(RefusalCode.MISSING_PRIMARY_DOCUMENT,
                       f"no document-table row of type {frm!r}", cik=norm_cik,
                       accession=acc, role=ArtifactRole.PRIMARY_DOCUMENT)
    primary_names: List[str] = []
    for row in primary_rows:
        if row.filename is None:
            return _refuse(RefusalCode.UNSAFE_ARCHIVE_PATH,
                           f"unsafe primary filename in document table: {row.raw_document!r}",
                           cik=norm_cik, accession=acc, role=ArtifactRole.PRIMARY_DOCUMENT)
        if row.filename not in inventory:
            return _refuse(RefusalCode.CANDIDATE_NOT_IN_INVENTORY,
                           f"primary {row.filename!r} not in accession inventory",
                           cik=norm_cik, accession=acc, role=ArtifactRole.PRIMARY_DOCUMENT)
        primary_names.append(row.filename)
    distinct_primary = sorted(set(primary_names))
    if len(distinct_primary) > 1:
        return _refuse(RefusalCode.AMBIGUOUS_PRIMARY_DOCUMENT,
                       f"{len(distinct_primary)} document-table rows of type {frm!r}: {distinct_primary!r}",
                       cik=norm_cik, accession=acc, role=ArtifactRole.PRIMARY_DOCUMENT)
    p_name = distinct_primary[0]
    p_item = inventory[p_name]

    # Instance hints from the document table are metadata only: they must be in
    # the inventory and are still subject to content validation below.
    instance_hint_names: List[str] = []
    for row in table_rows:
        if _is_instance_type(row.doc_type):
            if row.filename is None:
                return _refuse(RefusalCode.UNSAFE_ARCHIVE_PATH,
                               f"unsafe instance filename in document table: {row.raw_document!r}",
                               cik=norm_cik, accession=acc, role=ArtifactRole.XBRL_INSTANCE)
            if row.filename not in inventory:
                return _refuse(RefusalCode.CANDIDATE_NOT_IN_INVENTORY,
                               f"instance {row.filename!r} not in accession inventory",
                               cik=norm_cik, accession=acc, role=ArtifactRole.XBRL_INSTANCE)
            instance_hint_names.append(row.filename)
    if p_name in set(instance_hint_names):
        return _refuse(RefusalCode.PRIMARY_INSTANCE_COLLISION,
                       f"primary document and instance are the same file {p_name!r}",
                       cik=norm_cik, accession=acc)

    p_url = _FILE_URL.format(cik=cik_int, accession=acc_nodash, name=p_name)
    if not _is_expected_archive_url(p_url, cik_int, acc_nodash):
        return _refuse(RefusalCode.UNEXPECTED_HOST, f"unexpected primary URL: {p_url!r}",
                       cik=norm_cik, accession=acc, role=ArtifactRole.PRIMARY_DOCUMENT)

    primary_art, refusal = _acquire(
        client, p_url, cik=norm_cik, accession=acc, role=ArtifactRole.PRIMARY_DOCUMENT,
        filename=p_name, max_bytes=max_artifact_bytes,
        index_name=_opt_str(p_item.get("name")), index_type=_opt_str(p_item.get("type")),
        index_size=_opt_str(p_item.get("size")), index_last_modified=_opt_str(p_item.get("last-modified")),
    )
    if refusal is not None:
        return FilingArtifactBundleResult(refusal=refusal)

    # --- XBRL instance: content-validated, exact validated bytes reused -
    candidate_names = _instance_candidates(inventory, p_name, instance_hint_names)
    if not candidate_names:
        return _refuse(RefusalCode.MISSING_XBRL_INSTANCE,
                       "no eligible instance candidate in accession inventory",
                       cik=norm_cik, accession=acc, role=ArtifactRole.XBRL_INSTANCE)

    valid: List[Tuple[str, RetrievedFilingArtifact, Tuple[InstanceDiagnostic, ...]]] = []
    examined: List[Tuple[str, str]] = []
    for name in candidate_names:
        i_url = _FILE_URL.format(cik=cik_int, accession=acc_nodash, name=name)
        if not _is_expected_archive_url(i_url, cik_int, acc_nodash):
            return _refuse(RefusalCode.UNEXPECTED_HOST, f"unexpected instance URL: {i_url!r}",
                           cik=norm_cik, accession=acc, role=ArtifactRole.XBRL_INSTANCE)
        item = inventory.get(name, {})
        art, refusal = _acquire(
            client, i_url, cik=norm_cik, accession=acc, role=ArtifactRole.XBRL_INSTANCE,
            filename=name, max_bytes=max_artifact_bytes,
            index_name=_opt_str(item.get("name")), index_type=_opt_str(item.get("type")),
            index_size=_opt_str(item.get("size")), index_last_modified=_opt_str(item.get("last-modified")),
        )
        if refusal is not None:
            # A candidate we could not safely acquire leaves uniqueness unproven.
            return FilingArtifactBundleResult(refusal=refusal)
        classification = _classify_instance_detail(art.body, norm_cik)
        examined.append((name, classification.status))
        if classification.status in ("valid", "valid_with_diagnostics"):
            valid.append((name, art, classification.diagnostics))

    if not valid:
        return _instance_refusal(examined, cik=norm_cik, accession=acc)
    if len(valid) > 1:
        return _refuse(RefusalCode.AMBIGUOUS_XBRL_INSTANCE,
                       f"{len(valid)} valid conventional instances: {[n for n, _, _ in valid]!r}",
                       cik=norm_cik, accession=acc, role=ArtifactRole.XBRL_INSTANCE)
    _i_name, instance_art, instance_diagnostics = valid[0]

    bundle = FilingArtifactBundle(
        cik=norm_cik,
        accession=acc,
        form=frm,
        index=index_art,
        primary_document=primary_art,
        xbrl_instance=instance_art,
        retrieved_at=index_art.identity.retrieved_at,
        instance_diagnostics=instance_diagnostics,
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
# Document-table (-index.htm) parsing and selection helpers
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class _DocRow:
    doc_type: str
    filename: Optional[str]
    raw_document: str


class _DocumentTableParser(HTMLParser):
    """Collect HTML table rows as ``{text, href}`` cells (no network, no scripts)."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.rows: List[List[dict]] = []
        self._row: Optional[List[dict]] = None
        self._cell: Optional[dict] = None
        self._in_anchor = False

    def handle_starttag(self, tag, attrs):
        t = tag.lower()
        if t == "tr":
            self._row = []
        elif t in ("td", "th") and self._row is not None:
            self._cell = {"text": [], "href": None, "anchor_text": [],
                          "anchor_href": None, "anchor_seen": False}
            self._in_anchor = False
        elif t == "a" and self._cell is not None:
            href = dict(attrs).get("href")
            if not self._cell["anchor_seen"]:
                self._cell["anchor_seen"] = True
                self._cell["anchor_href"] = href
                if self._cell["href"] is None:
                    self._cell["href"] = href
                self._in_anchor = True
            else:
                # Only the first anchor's text is the document filename.
                self._in_anchor = False

    def handle_endtag(self, tag):
        t = tag.lower()
        if t == "a":
            self._in_anchor = False
        elif t in ("td", "th") and self._cell is not None and self._row is not None:
            self._row.append({
                "text": "".join(self._cell["text"]).strip(),
                "href": self._cell["href"],
                "anchor_text": "".join(self._cell["anchor_text"]).strip(),
                "anchor_href": self._cell["anchor_href"],
                "anchor_seen": self._cell["anchor_seen"],
            })
            self._cell = None
            self._in_anchor = False
        elif t == "tr" and self._row is not None:
            if self._row:
                self.rows.append(self._row)
            self._row = None

    def handle_data(self, data):
        if self._cell is not None:
            self._cell["text"].append(data)
            if self._in_anchor:
                self._cell["anchor_text"].append(data)


def _is_direct_archive_path(path: str, name: str, cik_int: str, acc_nodash: str) -> bool:
    if not path or "\\" in path or "%" in path or "?" in path or "#" in path:
        return False
    return path.split("/") == ["", "Archives", "edgar", "data", cik_int, acc_nodash, name]


def _anchor_href_matches(href: str, name: str, cik_int: str, acc_nodash: str) -> bool:
    """True only for a recognized archive link whose basename is exactly ``name``.

    Recognized forms: direct archive paths (root-relative or SEC https) and the
    modern ``/ix?doc=<archive path>`` viewer. Anything else is refused.
    """
    try:
        parts = urlsplit(href)
    except ValueError:
        return False
    if parts.fragment:
        return False
    if parts.scheme:
        if parts.scheme != "https" or parts.netloc != _SEC_ARCHIVE_HOST:
            return False
    elif parts.netloc:
        return False
    if parts.path == "/ix":
        if not parts.query or "%" in parts.query:
            return False
        try:
            params = parse_qs(parts.query, keep_blank_values=True, strict_parsing=True)
        except ValueError:
            return False
        if set(params) != {"doc"} or len(params["doc"]) != 1:
            return False
        return _is_direct_archive_path(params["doc"][0], name, cik_int, acc_nodash)
    return _is_direct_archive_path(parts.path, name, cik_int, acc_nodash)


def _doc_filename(cell: dict, *, cik_int: Optional[str] = None,
                  acc_nodash: Optional[str] = None) -> Optional[str]:
    anchor_seen = bool(cell.get("anchor_seen"))
    anchor_text = (cell.get("anchor_text") or "").strip()
    if anchor_seen:
        # The first anchor's text is the filename; sibling annotations (e.g. the
        # SEC "iXBRL" <span>) are outside the anchor and must never be appended.
        if not anchor_text:
            return None
        name = _safe_name(anchor_text)
        if name is None:
            return None
        href = cell.get("anchor_href")
        if href and cik_int and acc_nodash:
            if not _anchor_href_matches(href, name, cik_int, acc_nodash):
                return None
        return name
    # Legacy: no anchor element in the cell.
    text = (cell.get("text") or "").strip()
    if text:
        return _safe_name(text)
    href = cell.get("href")
    if href:
        base = urlsplit(href).path.rsplit("/", 1)[-1]
        return _safe_name(base)
    return None


def _parse_document_table(body: bytes, *, cik_int: Optional[str] = None,
                          acc_nodash: Optional[str] = None) -> Optional[List[_DocRow]]:
    try:
        text = body.decode("utf-8", errors="replace")
    except Exception:  # noqa: BLE001 - decode is defensive only
        return None
    parser = _DocumentTableParser()
    try:
        parser.feed(text)
        parser.close()
    except Exception:  # noqa: BLE001 - malformed HTML fails closed
        return None
    rows = parser.rows
    if not rows:
        return None
    # Locate the header row (Document / Type); default to the SEC column order.
    doc_idx, type_idx = 2, 3
    data_start = 0
    for i, row in enumerate(rows):
        labels = [str(c.get("text") or "").strip().lower() for c in row]
        if "document" in labels and "type" in labels:
            doc_idx = labels.index("document")
            type_idx = labels.index("type")
            data_start = i + 1
            break
    out: List[_DocRow] = []
    for row in rows[data_start:]:
        if len(row) <= max(doc_idx, type_idx):
            continue
        doc_type = str(row[type_idx].get("text") or "").strip()
        if not doc_type:
            continue
        doc_cell = row[doc_idx]
        out.append(_DocRow(doc_type=doc_type,
                           filename=_doc_filename(doc_cell, cik_int=cik_int,
                                                  acc_nodash=acc_nodash),
                           raw_document=str(doc_cell.get("text") or "")))
    return out or None


def _fetch_document_table(client, *, cik, accession, cik_int, acc_nodash, max_bytes):
    last_refusal: Optional[ArtifactBundleRefusal] = None
    for suffix in _FILING_INDEX_SUFFIXES:
        name = f"{accession}{suffix}"
        url = _FILE_URL.format(cik=cik_int, accession=acc_nodash, name=name)
        if not _is_expected_archive_url(url, cik_int, acc_nodash):
            return None, _refusal(RefusalCode.UNEXPECTED_HOST,
                                  f"unexpected filing-index URL: {url!r}",
                                  cik=cik, accession=accession, role=ArtifactRole.FILING_INDEX)
        art, refusal = _acquire(client, url, cik=cik, accession=accession,
                                role=ArtifactRole.FILING_INDEX, filename=name,
                                max_bytes=max_bytes)
        if refusal is not None:
            # Size/redirect/transport/digest failures are terminal (security).
            if refusal.code not in (RefusalCode.FILING_INDEX_FETCH_FAILED,
                                    RefusalCode.FILING_INDEX_EMPTY_BODY,
                                    RefusalCode.FILING_INDEX_MALFORMED):
                return None, refusal
            last_refusal = refusal
            continue
        rows = _parse_document_table(art.body, cik_int=cik_int, acc_nodash=acc_nodash)
        if rows is None:
            last_refusal = _refusal(RefusalCode.FILING_INDEX_MALFORMED,
                                    f"no document table in {name!r}",
                                    cik=cik, accession=accession, role=ArtifactRole.FILING_INDEX)
            continue
        return rows, None
    return None, last_refusal or _refusal(RefusalCode.FILING_INDEX_FETCH_FAILED,
                                          "no filing-index document table could be acquired",
                                          cik=cik, accession=accession,
                                          role=ArtifactRole.FILING_INDEX)


def _build_inventory(items, *, cik, accession):
    inv: dict = {}
    for it in items:
        if not isinstance(it, dict):
            continue
        name = _safe_name(it.get("name"))
        if name is None:
            continue
        if name in inv:
            return {}, _refusal(RefusalCode.AMBIGUOUS_INVENTORY,
                                f"duplicate inventory filename {name!r}",
                                cik=cik, accession=accession, role=ArtifactRole.INDEX)
        inv[name] = it
    return inv, None


def _is_instance_type(doc_type: Any) -> bool:
    t = _norm_type(doc_type)
    return t == _XBRL_INSTANCE_TYPE or "XBRL INSTANCE" in t


def _instance_candidates(inventory, primary_name, hint_names):
    hints = set(hint_names)
    names: List[str] = []
    for name in inventory:
        if name == primary_name:
            continue
        lower = name.lower()
        if lower.endswith(".xml") or lower.endswith(".xsd") or name in hints:
            names.append(name)
    return names


_DIAGNOSTIC_ALLOWLIST = frozenset({
    "MALFORMED_PERIOD",
    "INVALID_CONTEXT_REFERENCE",
    "CONFLICTING_DUPLICATE_FACT",
})
_DIAGNOSTIC_DETAIL_MAX = 200


def _normalize_diagnostics(issues) -> Tuple[InstanceDiagnostic, ...]:
    out = []
    for issue in issues:
        detail = str(issue.detail) if issue.detail is not None else None
        if detail is not None and len(detail) > _DIAGNOSTIC_DETAIL_MAX:
            detail = detail[:_DIAGNOSTIC_DETAIL_MAX]
        concept = issue.concept.canonical() if issue.concept is not None else None
        out.append(InstanceDiagnostic(code=str(issue.code), context_id=issue.context_id,
                                      concept=concept, detail=detail))
    return tuple(out)


def _retained_fact_signature(fact) -> tuple:
    return (fact.lexical_value, fact.value, fact.is_nil, fact.decimals)


def _classify_instance_detail(body: bytes, requested_cik: str) -> InstanceClassification:
    """Classify a candidate and retain bounded diagnostics for accepted instances.

    Document-level XML failures, wrong roots, wrong/absent entity identity, empty
    or non-numeric fact populations, unknown issue codes, and any case where an
    affected fact survived parser exclusion are fatal. The three T238-observed
    fact/context-level codes may coexist with a structurally identifiable instance.
    """
    try:
        root = ET.fromstring(body)
    except ET.ParseError:
        return InstanceClassification("malformed")
    if root.tag != f"{{{_XBRLI_NS}}}xbrl":
        return InstanceClassification("non_conventional")
    parsed = parse_consolidated_facts(body)
    diagnostics = _normalize_diagnostics(parsed.issues)
    if any(issue.code not in _DIAGNOSTIC_ALLOWLIST for issue in parsed.issues):
        return InstanceClassification("structurally_invalid", diagnostics)
    facts = parsed.facts
    if not facts:
        return InstanceClassification("structurally_invalid", diagnostics)
    numeric = [
        f for f in facts
        if f.numeric and f.value is not None and f.unit is not None
        and f.concept is not None and f.concept.local_name and f.concept.namespace
    ]
    if not numeric:
        return InstanceClassification("structurally_invalid", diagnostics)
    entities = set()
    for f in facts:
        ident = f.context.entity_identifier
        norm = SecEdgarClient.normalize_cik(ident) if ident else None
        if norm is None:
            return InstanceClassification("structurally_invalid", diagnostics)
        entities.add(norm)
    if entities != {requested_cik}:
        return InstanceClassification("wrong_cik", diagnostics)
    # Defense-in-depth: affected facts must already be excluded by the parser.
    affected_contexts = {
        issue.context_id for issue in parsed.issues
        if issue.code in ("MALFORMED_PERIOD", "INVALID_CONTEXT_REFERENCE") and issue.context_id
    }
    if any(f.context_id in affected_contexts for f in facts):
        return InstanceClassification("structurally_invalid", diagnostics)
    groups = {}
    for f in facts:
        key = (f.concept.namespace, f.concept.local_name, f.context_id, f.unit_ref)
        groups.setdefault(key, []).append(f)
    if any(len({_retained_fact_signature(f) for f in group}) > 1 for group in groups.values()):
        return InstanceClassification("structurally_invalid", diagnostics)
    if diagnostics:
        return InstanceClassification("valid_with_diagnostics", diagnostics)
    return InstanceClassification("valid")


def _classify_instance(body: bytes, requested_cik: str) -> str:
    """Classify a candidate: valid / valid_with_diagnostics / malformed /
    non_conventional / structurally_invalid / wrong_cik."""
    return _classify_instance_detail(body, requested_cik).status


def _instance_refusal(examined, *, cik, accession):
    if len(examined) == 1:
        name, kind = examined[0]
        code = {
            "malformed": RefusalCode.MALFORMED_XML,
            "non_conventional": RefusalCode.NON_CONVENTIONAL_XML,
            "structurally_invalid": RefusalCode.STRUCTURALLY_INVALID_INSTANCE,
            "wrong_cik": RefusalCode.ENTITY_CIK_MISMATCH,
        }.get(kind, RefusalCode.MISSING_XBRL_INSTANCE)
        return _refuse(code, f"candidate {name!r}: {kind}", cik=cik, accession=accession,
                       role=ArtifactRole.XBRL_INSTANCE)
    summary = ", ".join(f"{n}:{k}" for n, k in examined)
    return _refuse(RefusalCode.MISSING_XBRL_INSTANCE,
                   f"no valid conventional instance among {len(examined)} candidates ({summary})",
                   cik=cik, accession=accession, role=ArtifactRole.XBRL_INSTANCE)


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
    if not isinstance(bundle.instance_diagnostics, tuple):
        raise ValueError("instance_diagnostics must be an immutable tuple")
    for diag in bundle.instance_diagnostics:
        if not isinstance(diag, InstanceDiagnostic):
            raise ValueError("instance_diagnostics must contain InstanceDiagnostic records")


def _is_expected_archive_url(url: str, cik_int: str, acc_nodash: str) -> bool:
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    if parts.scheme != "https" or parts.netloc != _SEC_ARCHIVE_HOST:
        return False
    return parts.path.startswith(f"/Archives/edgar/data/{cik_int}/{acc_nodash}/")


def _validate_index_path(value: Any, *, kind: str, cik_int: str, acc_nodash: str,
                         cik: str, accession: str) -> Optional[ArtifactBundleRefusal]:
    """Strictly validate a real SEC archive directory/parent path.

    ``kind='directory'`` expects ``/Archives/edgar/data/{cik_int}/{acc_nodash}``;
    ``kind='parent'`` expects ``/Archives/edgar/data/{cik_int}``. Only exact
    structure is accepted (no substring/suffix matching, no traversal, no URL or
    percent-encoding tricks). A present-but-malformed field is refused; absence is
    handled by the caller. This establishes path consistency only, not SEC origin.
    """
    structural_code = (RefusalCode.ACCESSION_MISMATCH if kind == "directory"
                       else RefusalCode.ACCESSION_CIK_MISMATCH)

    def _bad(detail: str, code: Optional[str] = None) -> ArtifactBundleRefusal:
        return _refusal(code or structural_code, detail,
                        cik=cik, accession=accession, role=ArtifactRole.INDEX)

    if not isinstance(value, str):
        return _bad(f"index {kind} path is not a string: {value!r}")
    text = value.strip()
    if not text:
        return _bad(f"index {kind} path is empty")
    if any(ch.isspace() for ch in text):
        return _bad(f"index {kind} path contains whitespace: {value!r}")
    if "\\" in text or "%" in text or "?" in text or "#" in text or "://" in text:
        return _bad(f"index {kind} path is not a plain archive path: {value!r}")
    parts = text.split("/")
    expected_len = 6 if kind == "directory" else 5
    if (len(parts) != expected_len
            or parts[:4] != ["", "Archives", "edgar", "data"]
            or any(p in ("", ".", "..") for p in parts[1:])):
        return _bad(f"index {kind} path has unexpected structure: {value!r}")
    if parts[4] != cik_int:
        return _bad(f"index {kind} path CIK {parts[4]!r} != {cik_int!r}",
                    code=RefusalCode.ACCESSION_CIK_MISMATCH)
    if kind == "directory" and parts[5] != acc_nodash:
        return _bad(f"index directory accession {parts[5]!r} != {acc_nodash!r}")
    return None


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
        ArtifactRole.FILING_INDEX: RefusalCode.FILING_INDEX_FETCH_FAILED,
        ArtifactRole.PRIMARY_DOCUMENT: RefusalCode.PRIMARY_FETCH_FAILED,
        ArtifactRole.XBRL_INSTANCE: RefusalCode.INSTANCE_FETCH_FAILED,
    }[role]


def _empty_code(role: ArtifactRole) -> str:
    return {
        ArtifactRole.INDEX: RefusalCode.INDEX_EMPTY_BODY,
        ArtifactRole.FILING_INDEX: RefusalCode.FILING_INDEX_EMPTY_BODY,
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
