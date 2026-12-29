"""Loader for the T339 real SEC fixture set.

The bytes are real SEC responses fetched read-only on 2026-12-28 and stored as
gzip containers (the filing ``index.json`` files are stored raw). ``manifest.json``
records the uncompressed SHA-256, byte length and source URL. This loader verifies
every digest -- including every ``idx_*.json`` -- before use; it never invents SEC
data.
"""
from __future__ import annotations

import gzip
import hashlib
import json
from pathlib import Path
from typing import Dict, Optional

FIXTURE_DIR = Path(__file__).parent / "fixtures" / "f8_sec"
MANIFEST = json.loads((FIXTURE_DIR / "manifest.json").read_text())

_BY_FILE = {entry["file"]: entry for entry in MANIFEST["artifacts"]}
_BY_ACCESSION: Dict[str, Dict[str, str]] = {}
for _entry in MANIFEST["artifacts"]:
    if _entry["kind"] in ("instance", "primary") and _entry.get("accession"):
        _BY_ACCESSION.setdefault(_entry["accession"], {})[_entry["kind"]] = (
            _entry["file"][:-3]
        )


def _entry(file_name: str) -> dict:
    try:
        return _BY_FILE[file_name]
    except KeyError as exc:
        raise AssertionError(f"fixture not in manifest: {file_name}") from exc


def raw(file_name: str) -> bytes:
    """Return uncompressed bytes after verifying both gzip and raw digests."""
    entry = _entry(file_name)
    gz_bytes = (FIXTURE_DIR / file_name).read_bytes()
    declared_gz = entry.get("gz_sha256")
    if declared_gz and hashlib.sha256(gz_bytes).hexdigest() != declared_gz:
        raise AssertionError(f"gzip digest mismatch for {file_name}")
    data = gzip.decompress(gz_bytes)
    if hashlib.sha256(data).hexdigest() != entry["raw_sha256"]:
        raise AssertionError(f"raw SEC digest mismatch for {file_name}")
    if len(data) != entry["raw_bytes"]:
        raise AssertionError(f"raw SEC length mismatch for {file_name}")
    return data


def companyfacts(cik: str) -> bytes:
    return raw(f"companyfacts_{cik}.json.gz")


def submissions(cik: str) -> bytes:
    return raw(f"submissions_{cik}.json.gz")


def index(accession: str) -> bytes:
    """Return the filing index bytes after verifying the pinned digest (F-8).

    ``index.json`` decides which XBRL instance is acquired, so an unpinned index
    is a selection-injection surface: a modified index could point the acquirer at
    a different instance. The digest is therefore verified before the bytes are
    used, exactly like the other real artifacts.
    """
    file_name = f"idx_{accession.replace('-', '')}.json"
    entry = _entry(file_name)
    data = (FIXTURE_DIR / file_name).read_bytes()
    if hashlib.sha256(data).hexdigest() != entry["raw_sha256"]:
        raise AssertionError(f"raw SEC digest mismatch for {file_name}")
    if len(data) != entry["raw_bytes"]:
        raise AssertionError(f"raw SEC length mismatch for {file_name}")
    return data


def filing_file(accession: str, kind: str) -> bytes:
    name = _BY_ACCESSION[accession][kind]
    return raw(name + ".gz")


def filing_name(accession: str, kind: str) -> str:
    return _BY_ACCESSION[accession][kind]


def fetch_for(cik: str, accession: str, *, override: Optional[dict] = None):
    """A deterministic fetch callback for one filing (production URL shapes)."""
    sub_bytes = submissions(cik)
    index_bytes = index(accession)
    primary = filing_name(accession, "primary")
    instance = filing_name(accession, "instance")
    overrides = override or {}

    def fetch(url: str) -> bytes:
        if url in overrides:
            return overrides[url]
        if url.endswith(f"CIK{cik}.json"):
            return sub_bytes
        if url.endswith("/index.json"):
            return index_bytes
        if url.endswith(primary):
            return filing_file(accession, "primary")
        if url.endswith(instance):
            return filing_file(accession, "instance")
        raise AssertionError(f"unexpected SEC URL in fixture fetch: {url}")

    return fetch
