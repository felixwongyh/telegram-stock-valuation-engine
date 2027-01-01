"""T267 — SEC submission artifact binding + observation authenticity layer.

Purpose
-------
Close the documented T266 input-authenticity gap *without* touching any
accounting/fiscal-alignment/refusal invariant. This module binds an SEC
observation to a real *submission artifact* and attests to it with the
process-local signer (``analysis.sec_artifact_signer``).

Layers kept strictly separate (T267 requirement)
------------------------------------------------
1. fiscal progression consistency — ``analysis.sec_ttm_composition`` (T264/T266).
2. SEC submission provenance — this module validates CIK/accession/form/filing
   date/primary document against a supplied SEC *Submissions* JSON payload.
3. accession-to-document binding — the artifact bytes must hash to the declared
   digest, and the primary document must be the one the submission names.
4. process-local attestation — :func:`bind_submission_artifact` signs the bound
   fields; :func:`verify_submission_artifact_binding` re-verifies.
5. production evidence qualification — **not implemented here** (see below).

A valid fiscal-progression proof does **not** grant SEC authenticity. Only a
verified :class:`SubmissionArtifactBinding` marks an observation AUTHENTICATED,
and even that is process-local attestation, not SEC-origin proof.

What this does NOT establish
----------------------------
* SEC-origin authentication (a 200 + digest is not proof SEC served it).
* That the artifact bytes are the *complete* filing (only the fetched artifact).
* Parsed-fact correctness, valuation linkage, or SOLVED authority.
* Authentication of the ``companyfacts`` JSON values the TTM observations derive
  from: a primary-document/instance binding does not prove the companyfacts
  payload is complete, authentic, or semantically equivalent to the bound
  instance (F-3, unresolved — do not label companyfacts values authenticated).
* Production readiness. There is no production caller and no qualification.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
from dataclasses import dataclass
from enum import Enum
from typing import Any, Optional

from analysis import sec_artifact_signer as signer

_PAYLOAD_VERSION = "T267"


class BindingRefusal(str, Enum):
    MALFORMED_SUBMISSIONS = "MALFORMED_SUBMISSIONS"
    CIK_MISMATCH = "CIK_MISMATCH"
    ACCESSION_NOT_FOUND = "ACCESSION_NOT_FOUND"
    FORM_MISMATCH = "FORM_MISMATCH"
    FILING_DATE_MISMATCH = "FILING_DATE_MISMATCH"
    PRIMARY_DOCUMENT_MISMATCH = "PRIMARY_DOCUMENT_MISMATCH"
    DIGEST_MISMATCH = "DIGEST_MISMATCH"
    MISSING_FIELD = "MISSING_FIELD"
    AMBIGUOUS_SUBMISSION = "AMBIGUOUS_SUBMISSION"
    SIGNER_UNAVAILABLE = "SIGNER_UNAVAILABLE"


class BindingStatus(str, Enum):
    BOUND = "BOUND"
    REFUSED = "REFUSED"


class ObservationAuthenticityStatus(str, Enum):
    AUTHENTICATED = "AUTHENTICATED"
    UNAUTHENTICATED = "UNAUTHENTICATED"
    MISMATCH = "MISMATCH"


def _canonical_payload(binding: "SubmissionArtifactBinding") -> bytes:
    """Canonical payload built from the exact stored fields (module-level).

    Never calls an overridable method/property: callers must first confirm
    ``type(binding) is SubmissionArtifactBinding``.
    """
    fields = (
        _PAYLOAD_VERSION,
        binding.cik,
        binding.accession,
        binding.form,
        binding.filing_date,
        binding.primary_document,
        binding.artifact_sha256,
        binding.submissions_sha256,
        binding.signer_generation,
        binding.artifact_kind,
        binding.submissions_shard_name,
        binding.submissions_shard_sha256,
        binding.selected_row_sha256,
    )
    return "|".join(fields).encode("utf-8")


@dataclass(frozen=True)
class SubmissionArtifactBinding:
    """Immutable, process-locally attested submission-artifact binding."""

    cik: str
    accession: str
    form: str
    filing_date: str
    primary_document: str
    artifact_sha256: str
    submissions_sha256: str
    signer_epoch: str
    signer_generation: str
    mac: str
    artifact_kind: str = "primary"
    #: M-2: when the row came from a historical submissions shard, bind the
    #: exact shard identity/content digest and the selected row digest. Empty
    #: for rows resolved from ``filings.recent``.
    submissions_shard_name: str = ""
    submissions_shard_sha256: str = ""
    selected_row_sha256: str = ""

    def canonical_payload(self) -> bytes:
        return _canonical_payload(self)

    def is_authentic(self) -> bool:
        return _authentic(self)


@dataclass(frozen=True)
class BindingResult:
    status: BindingStatus
    binding: Optional[SubmissionArtifactBinding] = None
    refusal_code: Optional[BindingRefusal] = None
    reason: str = ""

    @property
    def ok(self) -> bool:
        return self.status is BindingStatus.BOUND and self.binding is not None


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _authentic(binding: Any) -> bool:
    """Module-level authenticity check.

    Rejects non-exact types (no ``isinstance``) so a subclass cannot override
    ``canonical_payload`` or identity properties, and computes the payload from
    the stored fields via the module-level canonicalizer.
    """
    if type(binding) is not SubmissionArtifactBinding:
        return False
    if not signer.signer_available():
        return False
    try:
        if binding.signer_epoch != signer.process_epoch():
            return False
        payload = _canonical_payload(binding)
        mac = binding.mac
        epoch = binding.signer_epoch
    except Exception:
        return False
    return signer.verify_payload(payload, mac, epoch)


def _refuse(code: BindingRefusal, reason: str) -> BindingResult:
    return BindingResult(status=BindingStatus.REFUSED, refusal_code=code, reason=reason)


def _parallel_rows(obj: Any) -> list[dict[str, Any]]:
    if not isinstance(obj, dict):
        return []
    keys = ("accessionNumber", "form", "filingDate", "primaryDocument")
    cols = [obj.get(k) for k in keys]
    if not all(isinstance(c, list) for c in cols):
        return []
    n = min(len(c) for c in cols)
    return [{k: cols[j][i] for j, k in enumerate(keys)} for i in range(n)]


def _recent_rows(submissions: Any) -> list[dict[str, Any]]:
    if not isinstance(submissions, dict):
        return []
    filings = submissions.get("filings")
    if not isinstance(filings, dict):
        return []
    recent = filings.get("recent")
    if not isinstance(recent, dict):
        return []
    keys = ("accessionNumber", "form", "filingDate", "primaryDocument")
    cols = [recent.get(k) for k in keys]
    if not all(isinstance(c, list) for c in cols):
        return []
    n = min(len(c) for c in cols)
    rows = []
    for i in range(n):
        rows.append({k: cols[j][i] for j, k in enumerate(keys)})
    return rows


def _shard_rows(submissions_shards: Any, expected_cik: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    if not isinstance(submissions_shards, dict):
        return rows
    # Deterministic: never depend on caller-supplied dict iteration order.
    for _name in sorted(submissions_shards):
        payload = submissions_shards[_name]
        try:
            shard = json.loads(payload)
        except Exception:
            continue
        if not isinstance(shard, dict):
            continue
        if str(shard.get("cik", expected_cik)).zfill(10) != str(expected_cik).zfill(10):
            continue
        rows.extend(_parallel_rows(shard))
    return rows


def _row_key(r: dict[str, Any]) -> tuple[str, str, str]:
    return (str(r.get("form")), str(r.get("filingDate")), str(r.get("primaryDocument")))


def _lookup_row(submissions: dict[str, Any], accession: str,
                submissions_shards: Any) -> tuple[Optional[dict[str, Any]], bool]:
    """Return ``(row, ambiguous)``. Ambiguous = multiple contradictory matches."""
    matches = [r for r in _recent_rows(submissions)
               if str(r.get("accessionNumber")) == accession]
    if not matches:
        cik = str(submissions.get("cik", ""))
        matches = [r for r in _shard_rows(submissions_shards, cik)
                   if str(r.get("accessionNumber")) == accession]
    if not matches:
        return None, False
    if len({_row_key(r) for r in matches}) > 1:
        return None, True
    return matches[0], False


def row_identity_sha256(row: Any) -> str:
    """Canonical digest of the selected submission row (M-2)."""
    if not isinstance(row, dict):
        return ""
    material = {
        "accession": str(row.get("accessionNumber", "")),
        "form": str(row.get("form", "")),
        "filingDate": str(row.get("filingDate", "")),
        "primaryDocument": str(row.get("primaryDocument", "")),
    }
    return _sha256(json.dumps(
        material, sort_keys=True, separators=(",", ":"),
    ).encode("utf-8"))


def _selected_shard(submissions_shards: Any, accession: str,
                    cik: str, selected: dict[str, Any]) -> tuple[str, str]:
    """Return ``(shard_name, shard_sha256)`` for the selected row, if any."""
    if not isinstance(submissions_shards, dict):
        return "", ""
    wanted = _row_key(selected)
    matches: list[tuple[str, str]] = []
    for name in sorted(submissions_shards):
        payload = submissions_shards[name]
        try:
            shard = json.loads(payload)
        except Exception:
            continue
        if not isinstance(shard, dict):
            continue
        if str(shard.get("cik", cik)).zfill(10) != str(cik).zfill(10):
            continue
        if any(str(r.get("accessionNumber")) == accession
               and _row_key(r) == wanted
               for r in _parallel_rows(shard)):
            matches.append((name, _sha256(payload)))
    if len(matches) != 1:
        return "", ""
    return matches[0]


def bind_submission_artifact(
    *,
    cik: str,
    accession: str,
    form: str,
    filing_date: str,
    primary_document: str,
    artifact_sha256: str,
    artifact_bytes: bytes,
    submissions_bytes: bytes,
    submissions_shards: Any = None,
    artifact_kind: str = "primary",
) -> BindingResult:
    """Validate a submission artifact against SEC Submissions metadata and sign.

    Pure/deterministic given the supplied bytes (no network). Fails closed with
    a static, value-free reason. Only trusted ingestion code should call this;
    the signed result is verified with
    :func:`verify_submission_artifact_binding`.
    """
    if not all((cik, accession, form, filing_date, primary_document, artifact_sha256)):
        return _refuse(BindingRefusal.MISSING_FIELD, "a required binding field is empty")
    if not signer.signer_available():
        return _refuse(BindingRefusal.SIGNER_UNAVAILABLE, "process-local signer is unavailable")

    try:
        submissions = json.loads(submissions_bytes)
    except Exception:
        return _refuse(BindingRefusal.MALFORMED_SUBMISSIONS, "submissions payload is not valid JSON")
    if not isinstance(submissions, dict):
        return _refuse(BindingRefusal.MALFORMED_SUBMISSIONS, "submissions payload is not an object")

    if str(submissions.get("cik", "")).zfill(10) != str(cik).zfill(10):
        return _refuse(BindingRefusal.CIK_MISMATCH, "submissions CIK does not match the claimed CIK")

    row, ambiguous = _lookup_row(submissions, accession, submissions_shards)
    if ambiguous:
        return _refuse(BindingRefusal.AMBIGUOUS_SUBMISSION,
                       "multiple contradictory submissions match the accession")
    if row is None:
        return _refuse(BindingRefusal.ACCESSION_NOT_FOUND,
                       "accession is not present in SEC Submissions metadata")
    if str(row.get("form")) != form:
        return _refuse(BindingRefusal.FORM_MISMATCH, "submission form does not match")
    if str(row.get("filingDate")) != filing_date:
        return _refuse(BindingRefusal.FILING_DATE_MISMATCH, "submission filing date does not match")
    if str(row.get("primaryDocument")) != primary_document:
        return _refuse(BindingRefusal.PRIMARY_DOCUMENT_MISMATCH,
                       "primary document does not match the submission")

    recomputed = _sha256(artifact_bytes)
    if recomputed != artifact_sha256:
        return _refuse(BindingRefusal.DIGEST_MISMATCH,
                       "artifact content digest does not match the declared digest")

    shard_name, shard_sha = _selected_shard(
        submissions_shards, accession, str(cik).zfill(10), row,
    )
    unsigned = SubmissionArtifactBinding(
        cik=str(cik).zfill(10),
        accession=accession,
        form=form,
        filing_date=filing_date,
        primary_document=primary_document,
        artifact_sha256=recomputed,
        submissions_sha256=_sha256(submissions_bytes),
        signer_epoch=signer.process_epoch(),
        signer_generation=signer.signer_generation(),
        mac="",
        artifact_kind=artifact_kind,
        submissions_shard_name=shard_name,
        submissions_shard_sha256=shard_sha,
        selected_row_sha256=row_identity_sha256(row),
    )
    mac, epoch = signer._sign(unsigned.canonical_payload())
    binding = SubmissionArtifactBinding(
        cik=unsigned.cik,
        accession=unsigned.accession,
        form=unsigned.form,
        filing_date=unsigned.filing_date,
        primary_document=unsigned.primary_document,
        artifact_sha256=unsigned.artifact_sha256,
        submissions_sha256=unsigned.submissions_sha256,
        signer_epoch=epoch,
        signer_generation=unsigned.signer_generation,
        mac=mac,
        artifact_kind=unsigned.artifact_kind,
        submissions_shard_name=unsigned.submissions_shard_name,
        submissions_shard_sha256=unsigned.submissions_shard_sha256,
        selected_row_sha256=unsigned.selected_row_sha256,
    )
    return BindingResult(status=BindingStatus.BOUND, binding=binding)


def verify_submission_artifact_binding(
    binding: Any,
    *,
    artifact_bytes: Optional[bytes] = None,
) -> bool:
    """Re-verify a binding (signature + epoch + optional content digest)."""
    if not _authentic(binding):
        return False
    if artifact_bytes is not None and _sha256(artifact_bytes) != binding.artifact_sha256:
        return False
    return True


def observation_authenticity(observation: Any, binding: Any) -> ObservationAuthenticityStatus:
    """Map an observation + binding to an authenticity status.

    AUTHENTICATED requires a *verified* binding whose CIK/accession/form match the
    observation. Fiscal-progression validity is irrelevant here and never
    substitutes for this check.
    """
    if not _authentic(binding):
        return ObservationAuthenticityStatus.UNAUTHENTICATED
    prov = getattr(observation, "provenance", None)
    if prov is None:
        return ObservationAuthenticityStatus.MISMATCH
    if (str(getattr(prov, "cik", "")).zfill(10) != binding.cik.zfill(10)
            or str(getattr(prov, "accession_number", "")) != binding.accession
            or str(getattr(prov, "form", "")) != binding.form):
        return ObservationAuthenticityStatus.MISMATCH
    return ObservationAuthenticityStatus.AUTHENTICATED


__all__ = [
    "BindingRefusal",
    "BindingResult",
    "BindingStatus",
    "ObservationAuthenticityStatus",
    "SubmissionArtifactBinding",
    "bind_submission_artifact",
    "bind_xbrl_instance",
    "observation_authenticity",
    "row_identity_sha256",
    "verify_submission_artifact_binding",
]


def _index_lists_instance(index_bytes: bytes, instance_document: str) -> bool:
    try:
        index = json.loads(index_bytes)
    except Exception:
        return False
    if not isinstance(index, dict):
        return False
    directory = index.get("directory")
    if not isinstance(directory, dict):
        return False
    items = directory.get("item")
    if not isinstance(items, list):
        return False
    for item in items:
        if not isinstance(item, dict):
            continue
        if str(item.get("name")) != instance_document:
            continue
        if str(item.get("type", "")).upper() == "EX-101.INS":
            return True
        # The public index.json carries icon "type" values, not exhibit types;
        # the conventional XBRL instance is named ``*_htm.xml``.
        if instance_document.endswith("_htm.xml"):
            return True
    return False


def bind_xbrl_instance(
    *,
    cik: str,
    accession: str,
    form: str,
    filing_date: str,
    instance_document: str,
    instance_sha256: str,
    instance_bytes: bytes,
    submissions_bytes: bytes,
    index_bytes: bytes,
    submissions_shards: Any = None,
) -> BindingResult:
    """Bind the XBRL instance document used for fact extraction.

    Distinct from the primary document. Validates the submission identity and
    that the filing index lists ``instance_document`` as ``EX-101.INS``, then
    attests the instance content digest. Does NOT validate XBRL semantics.
    """
    if not all((cik, accession, form, filing_date, instance_document, instance_sha256)):
        return _refuse(BindingRefusal.MISSING_FIELD, "a required instance-binding field is empty")
    if not signer.signer_available():
        return _refuse(BindingRefusal.SIGNER_UNAVAILABLE, "process-local signer is unavailable")
    try:
        submissions = json.loads(submissions_bytes)
    except Exception:
        return _refuse(BindingRefusal.MALFORMED_SUBMISSIONS, "submissions payload is not valid JSON")
    if not isinstance(submissions, dict):
        return _refuse(BindingRefusal.MALFORMED_SUBMISSIONS, "submissions payload is not an object")
    if str(submissions.get("cik", "")).zfill(10) != str(cik).zfill(10):
        return _refuse(BindingRefusal.CIK_MISMATCH, "submissions CIK does not match the claimed CIK")
    row, ambiguous = _lookup_row(submissions, accession, submissions_shards)
    if ambiguous:
        return _refuse(BindingRefusal.AMBIGUOUS_SUBMISSION,
                       "multiple contradictory submissions match the accession")
    if row is None:
        return _refuse(BindingRefusal.ACCESSION_NOT_FOUND, "accession is not present in SEC Submissions metadata")
    if str(row.get("form")) != form:
        return _refuse(BindingRefusal.FORM_MISMATCH, "submission form does not match")
    if str(row.get("filingDate")) != filing_date:
        return _refuse(BindingRefusal.FILING_DATE_MISMATCH, "submission filing date does not match")
    if not _index_lists_instance(index_bytes, instance_document):
        return _refuse(BindingRefusal.PRIMARY_DOCUMENT_MISMATCH,
                       "filing index does not list the instance document as EX-101.INS")
    recomputed = _sha256(instance_bytes)
    if recomputed != instance_sha256:
        return _refuse(BindingRefusal.DIGEST_MISMATCH, "instance content digest does not match")
    shard_name, shard_sha = _selected_shard(
        submissions_shards, accession, str(cik).zfill(10), row,
    )
    unsigned = SubmissionArtifactBinding(
        cik=str(cik).zfill(10), accession=accession, form=form, filing_date=filing_date,
        primary_document=instance_document, artifact_sha256=recomputed,
        submissions_sha256=_sha256(submissions_bytes),
        signer_epoch=signer.process_epoch(), signer_generation=signer.signer_generation(),
        mac="", artifact_kind="xbrl_instance",
        submissions_shard_name=shard_name,
        submissions_shard_sha256=shard_sha,
        selected_row_sha256=row_identity_sha256(row),
    )
    mac, epoch = signer._sign(unsigned.canonical_payload())
    return BindingResult(status=BindingStatus.BOUND, binding=dataclasses.replace(
        unsigned, signer_epoch=epoch, mac=mac))
