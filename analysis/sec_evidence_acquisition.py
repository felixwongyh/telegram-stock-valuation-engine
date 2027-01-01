"""T269 — controlled SEC evidence acquisition + opt-in qualification gate.

Eliminates manual artifact-byte injection: a single controlled acquirer fetches
the SEC Submissions JSON (and the historical shard when the accession is not in
``filings.recent``), the primary filing document, the filing index, and the XBRL
instance document, validates the submission/document relationships, recomputes
digests, and mints T267 bindings through the private issuance capability.

What this establishes / does NOT establish
------------------------------------------
* It binds the **primary filing document and the XBRL instance document**. It
  does NOT authenticate the ``companyfacts`` JSON fact values that the TTM
  observations are actually derived from: a primary-document/instance binding
  does not establish that the companyfacts payload is complete, authentic, or
  semantically equivalent to the bound instance. This limitation is NOT solved.
* It establishes a **controlled, fail-closed acquisition-to-attestation path**
  inside this process. It does NOT establish SEC-origin cryptographic
  authentication, does NOT make a successful HTTP request proof of authenticity,
  and does NOT make the HMAC an SEC signature. A trusted internal acquisition
  process is not an external trust anchor.

Reuse
-----
The live default transport is the existing :class:`data.sec_edgar_client.SecEdgarClient`
(``fetch_raw``), so throttling/timeout/failure behaviour is inherited. Tests inject
a deterministic ``fetch(url) -> bytes`` callable; nothing here builds a second
HTTP client.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from enum import Enum
from typing import Callable, Optional, Tuple

from analysis import sec_submission_binding as _binding

_SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik}.json"
_SUBMISSIONS_SHARD_URL = "https://data.sec.gov/submissions/{name}"
_ARCHIVE_BASE = "https://www.sec.gov/Archives/edgar/data"
_INDEX_URL = _ARCHIVE_BASE + "/{cik}/{accession}/index.json"
_FILE_URL = _ARCHIVE_BASE + "/{cik}/{accession}/{name}"


class AcquisitionStatus(str, Enum):
    ACQUIRED = "ACQUIRED"
    REFUSED = "REFUSED"


class AcquisitionRefusal(str, Enum):
    CIK_INVALID = "CIK_INVALID"
    SUBMISSIONS_UNAVAILABLE = "SUBMISSIONS_UNAVAILABLE"
    ACCESSION_NOT_FOUND = "ACCESSION_NOT_FOUND"
    SHARD_UNAVAILABLE = "SHARD_UNAVAILABLE"
    PRIMARY_DOCUMENT_UNAVAILABLE = "PRIMARY_DOCUMENT_UNAVAILABLE"
    INSTANCE_NOT_IN_INDEX = "INSTANCE_NOT_IN_INDEX"
    AMBIGUOUS_INSTANCE = "AMBIGUOUS_INSTANCE"
    INSTANCE_UNAVAILABLE = "INSTANCE_UNAVAILABLE"
    FORM_MISMATCH = "FORM_MISMATCH"
    FILING_DATE_MISMATCH = "FILING_DATE_MISMATCH"
    PRIMARY_DOCUMENT_MISMATCH = "PRIMARY_DOCUMENT_MISMATCH"
    BINDING_REFUSED = "BINDING_REFUSED"


@dataclass(frozen=True)
class AcquiredSecEvidence:
    status: AcquisitionStatus
    cik: str = ""
    accession: str = ""
    form: str = ""
    filing_date: str = ""
    submissions_source: str = ""          # "recent" | "historical_shard"
    primary_document: str = ""
    instance_document: str = ""
    primary_binding: Optional[_binding.SubmissionArtifactBinding] = None
    instance_binding: Optional[_binding.SubmissionArtifactBinding] = None
    #: Exact instance bytes acquired and bound above. Immutable bytes are kept
    #: so the TTM fact verifier can re-parse the artifact at gate time; they are
    #: never a caller-supplied value.
    instance_bytes: bytes = b""
    #: Digest of the exact Submissions payload this acquisition was resolved
    #: against (also bound inside the artifact bindings).
    submissions_sha256: str = ""
    #: Digest of the exact filing index (``index.json``) used to select the XBRL
    #: instance. Retained so the trust bundle can bind it: the index is the only
    #: acquired artifact whose digest is not otherwise carried on a binding.
    index_sha256: str = ""
    #: M-2: exact historical submissions shards consulted, as
    #: ``(name, sha256)`` pairs in deterministic name order. Empty when the
    #: accession was resolved from ``filings.recent``.
    submissions_shards: Tuple[Tuple[str, str], ...] = ()
    selected_shard_name: str = ""
    selected_shard_sha256: str = ""
    selected_row_sha256: str = ""
    #: M-1: canonical policy digest of the transport that acquired these bytes.
    #: Empty only for explicit test-only acquisitions.
    transport_policy_sha256: str = ""
    refusal_code: Optional[AcquisitionRefusal] = None
    reason: str = ""
    evidence: Tuple[str, ...] = field(default_factory=tuple)

    @property
    def ok(self) -> bool:
        return self.status is AcquisitionStatus.ACQUIRED

    @property
    def provenance(self) -> dict[str, str]:
        """Deterministic, value-free provenance summary (no payloads/secrets)."""
        return {
            "status": self.status.value,
            "submissions_source": self.submissions_source,
            "primary_bound": "yes" if self.primary_binding is not None else "no",
            "instance_bound": "yes" if self.instance_binding is not None else "no",
            "refusal": self.refusal_code.value if self.refusal_code else "",
        }


def _refuse(code: AcquisitionRefusal, reason: str, **kw) -> AcquiredSecEvidence:
    return AcquiredSecEvidence(status=AcquisitionStatus.REFUSED,
                               refusal_code=code, reason=reason, **kw)


def _accession_nodash(accession: str) -> str:
    return accession.replace("-", "")


def _find_recent(submissions: dict, accession: str) -> Optional[dict]:
    rec = (submissions.get("filings") or {}).get("recent") or {}
    cols = [rec.get(k) for k in ("accessionNumber", "form", "filingDate", "primaryDocument")]
    if not all(isinstance(c, list) for c in cols):
        return None
    for i in range(min(len(c) for c in cols)):
        if str(cols[0][i]) == accession:
            return {"form": str(cols[1][i]), "filingDate": str(cols[2][i]),
                    "primaryDocument": str(cols[3][i])}
    return None


def _find_in_shard(shard: dict, accession: str) -> Optional[dict]:
    cols = [shard.get(k) for k in ("accessionNumber", "form", "filingDate", "primaryDocument")]
    if not all(isinstance(c, list) for c in cols):
        return None
    for i in range(min(len(c) for c in cols)):
        if str(cols[0][i]) == accession:
            return {"form": str(cols[1][i]), "filingDate": str(cols[2][i]),
                    "primaryDocument": str(cols[3][i])}
    return None


def _select_instance(index: dict) -> tuple[Optional[str], Optional[str]]:
    """Return ``(instance_name, refusal_reason)``; refuse on ambiguity."""
    items = [it for it in ((index.get("directory") or {}).get("item") or [])
             if isinstance(it, dict)]
    ins = [str(it.get("name", "")) for it in items
           if str(it.get("type", "")).upper() == "EX-101.INS" and it.get("name")]
    if len(ins) == 1:
        return ins[0], None
    if len(ins) > 1:
        return None, "multiple EX-101.INS instance documents"
    htm = [str(it.get("name", "")) for it in items
           if str(it.get("name", "")).endswith("_htm.xml")]
    if len(htm) == 1:
        return htm[0], None
    if len(htm) > 1:
        return None, "multiple *_htm.xml instance documents"
    return None, "no XBRL instance listed in the filing index"


class SecEvidenceAcquirer:
    """Controlled SEC evidence acquirer (injectable transport)."""

    def __init__(self, fetch: Callable[[str], bytes], *,
                 transport_policy_sha256: str = "") -> None:
        self._fetch = fetch
        self._transport_policy_sha256 = str(transport_policy_sha256 or "")

    def _get(self, url: str) -> Optional[bytes]:
        try:
            data = self._fetch(url)
        except Exception:
            return None
        return data if isinstance(data, (bytes, bytearray)) and data else None

    def acquire(self, cik: str, accession: str, *,
                expected_form: Optional[str] = None,
                expected_filing_date: Optional[str] = None,
                expected_primary_document: Optional[str] = None) -> AcquiredSecEvidence:
        cik10 = str(cik).zfill(10)
        if not cik10.isdigit() or not accession:
            return _refuse(AcquisitionRefusal.CIK_INVALID, "invalid CIK or accession")
        cik_path = str(int(cik10))

        sub_bytes = self._get(_SUBMISSIONS_URL.format(cik=cik10))
        if sub_bytes is None:
            return _refuse(AcquisitionRefusal.SUBMISSIONS_UNAVAILABLE,
                           "SEC submissions payload unavailable")
        try:
            submissions = json.loads(sub_bytes)
        except Exception:
            return _refuse(AcquisitionRefusal.SUBMISSIONS_UNAVAILABLE,
                           "SEC submissions payload is not valid JSON")
        if str(submissions.get("cik", "")).zfill(10) != cik10:
            return _refuse(AcquisitionRefusal.SUBMISSIONS_UNAVAILABLE,
                           "submissions CIK does not match the requested CIK")

        row = _find_recent(submissions, accession)
        source = "recent"
        selected_shard_name = ""
        shards: dict[str, bytes] = {}
        if row is None:
            files = ((submissions.get("filings") or {}).get("files") or [])
            for f in files:
                name = str((f or {}).get("name", ""))
                if not name:
                    continue
                payload = self._get(_SUBMISSIONS_SHARD_URL.format(name=name))
                if payload is None:
                    continue
                try:
                    shard = json.loads(payload)
                except Exception:
                    continue
                if str(shard.get("cik", cik10)).zfill(10) != cik10:
                    continue
                shards[name] = payload
                row = _find_in_shard(shard, accession)
                if row is not None:
                    source = "historical_shard"
                    selected_shard_name = name
                    break
        if row is None:
            return _refuse(AcquisitionRefusal.ACCESSION_NOT_FOUND,
                           "accession not found in recent or historical submissions")

        form, filing_date, primary_document = row["form"], row["filingDate"], row["primaryDocument"]
        if expected_form is not None and form != expected_form:
            return _refuse(AcquisitionRefusal.FORM_MISMATCH, "submission form does not match the expectation")
        if expected_filing_date is not None and filing_date != expected_filing_date:
            return _refuse(AcquisitionRefusal.FILING_DATE_MISMATCH,
                           "submission filing date does not match the expectation")
        if expected_primary_document is not None and primary_document != expected_primary_document:
            return _refuse(AcquisitionRefusal.PRIMARY_DOCUMENT_MISMATCH,
                           "primary document does not match the expectation")
        nodash = _accession_nodash(accession)

        primary_bytes = self._get(_FILE_URL.format(cik=cik_path, accession=nodash, name=primary_document))
        if primary_bytes is None:
            return _refuse(AcquisitionRefusal.PRIMARY_DOCUMENT_UNAVAILABLE,
                           "primary filing document unavailable")
        primary = _binding.bind_submission_artifact(
            cik=cik10, accession=accession, form=form, filing_date=filing_date,
            primary_document=primary_document,
            artifact_sha256=_binding._sha256(primary_bytes), artifact_bytes=primary_bytes,
            submissions_bytes=sub_bytes, submissions_shards=shards or None,
        )
        if not primary.ok:
            return _refuse(AcquisitionRefusal.BINDING_REFUSED,
                           f"primary binding refused: {primary.refusal_code.value if primary.refusal_code else ''}")

        index_bytes = self._get(_INDEX_URL.format(cik=cik_path, accession=nodash))
        if index_bytes is None:
            return _refuse(AcquisitionRefusal.INSTANCE_NOT_IN_INDEX,
                           "filing index unavailable", primary_binding=primary.binding)
        try:
            index = json.loads(index_bytes)
        except Exception:
            return _refuse(AcquisitionRefusal.INSTANCE_NOT_IN_INDEX,
                           "filing index is not valid JSON", primary_binding=primary.binding)
        instance_name, instance_refusal = _select_instance(index)
        if not instance_name:
            code = (AcquisitionRefusal.AMBIGUOUS_INSTANCE
                    if "multiple" in (instance_refusal or "")
                    else AcquisitionRefusal.INSTANCE_NOT_IN_INDEX)
            return _refuse(code, instance_refusal or "no XBRL instance listed in the filing index",
                           primary_binding=primary.binding)
        instance_bytes = self._get(_FILE_URL.format(cik=cik_path, accession=nodash, name=instance_name))
        if instance_bytes is None:
            return _refuse(AcquisitionRefusal.INSTANCE_UNAVAILABLE,
                           "XBRL instance document unavailable",
                           primary_binding=primary.binding)
        instance = _binding.bind_xbrl_instance(
            cik=cik10, accession=accession, form=form, filing_date=filing_date,
            instance_document=instance_name,
            instance_sha256=_binding._sha256(instance_bytes), instance_bytes=instance_bytes,
            submissions_bytes=sub_bytes, index_bytes=index_bytes, submissions_shards=shards or None,
        )
        if not instance.ok:
            return _refuse(AcquisitionRefusal.BINDING_REFUSED,
                           f"instance binding refused: {instance.refusal_code.value if instance.refusal_code else ''}",
                           primary_binding=primary.binding)

        shard_digests = tuple(sorted(
            (name, _binding._sha256(payload))
            for name, payload in shards.items()
        ))
        selected_shard_sha = next(
            (digest for name, digest in shard_digests
             if name == selected_shard_name), "",
        )
        return AcquiredSecEvidence(
            status=AcquisitionStatus.ACQUIRED, cik=cik10, accession=accession, form=form,
            filing_date=filing_date, submissions_source=source,
            primary_document=primary_document, instance_document=instance_name,
            primary_binding=primary.binding, instance_binding=instance.binding,
            instance_bytes=bytes(instance_bytes),
            submissions_sha256=_binding._sha256(sub_bytes),
            index_sha256=_binding._sha256(index_bytes),
            submissions_shards=shard_digests,
            selected_shard_name=selected_shard_name,
            selected_shard_sha256=selected_shard_sha,
            selected_row_sha256=_binding.row_identity_sha256(row),
            transport_policy_sha256=self._transport_policy_sha256,
            evidence=(
                f"submissions_source={source}",
                "primary_document_bound",
                "xbrl_instance_bound",
            ),
        )


__all__ = [
    "AcquiredSecEvidence",
    "AcquisitionRefusal",
    "AcquisitionStatus",
    "SecEvidenceAcquirer",
]
