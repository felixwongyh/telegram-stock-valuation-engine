"""T202 — fail-closed SEC Submissions accession binder (Tier 1 only).

Independently verifies each Company Facts observation against SEC *Submissions*
metadata (``https://data.sec.gov/submissions/CIK{cik}.json`` plus historical
shards from ``filings.files``). Tier 1 binds a Company Facts observation to a
real *filing identity* (CIK, accession, form, filing date, report date).

Tier 1 does **not** claim fact-level authenticity: it does not fetch or parse the
original filing document, does not verify the XBRL context/value, and mints no
attestation. It only refuses observations whose filing identity cannot be
confirmed. A successful Tier 1 match is filing-metadata binding, nothing more.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import Enum
from typing import Any, Dict, List, Optional, Tuple

from config import get_logger

log = get_logger("analysis.submissions_accession_binder")

#: SEC Submissions historical shard URL (``filings.files[].name`` is appended).
_SUBMISSIONS_SHARD_URL = "https://data.sec.gov/submissions/{name}"


class BindingStatus(str, Enum):
    BOUND = "BOUND"
    REFUSED = "REFUSED"


@dataclass(frozen=True)
class ObservationBinding:
    """Tier-1 outcome for one observation (filing-metadata binding only)."""

    accession: Optional[str]
    status: BindingStatus
    reason: str = ""
    submissions_source_id: Optional[str] = None
    submissions_sha256: Optional[str] = None
    form: Optional[str] = None
    filing_date: Optional[str] = None
    report_date: Optional[str] = None
    primary_document: Optional[str] = None


@dataclass(frozen=True)
class BindingResult:
    cik: Optional[str]
    status: BindingStatus
    bindings: Tuple[ObservationBinding, ...] = ()
    reasons: Tuple[str, ...] = ()

    @property
    def ok(self) -> bool:
        return self.status is BindingStatus.BOUND


def _norm_cik(value: Any) -> Optional[str]:
    text = str(value or "").strip()
    if not text or not text.isdigit():
        return None
    return text.lstrip("0") or "0"


def _as_date(value: Any) -> Optional[date]:
    if isinstance(value, date):
        return value
    if isinstance(value, str) and value.strip():
        try:
            return date.fromisoformat(value.strip()[:10])
        except ValueError:
            return None
    return None


def _parallel_records(block: Any) -> List[Dict[str, str]]:
    """Convert one SEC ``filings`` block (parallel arrays) into records.

    SEC serialises filings as parallel arrays (``accessionNumber``, ``form``,
    ``filingDate``, ``reportDate``, ``primaryDocument``). We never sort and never
    guess filenames; we only zip equal-length arrays and validate structure.
    """
    if not isinstance(block, dict):
        raise ValueError("filings block is not an object")
    keys = ("accessionNumber", "form", "filingDate", "reportDate", "primaryDocument")
    arrays: Dict[str, list] = {}
    for k in keys:
        v = block.get(k)
        if v is None:
            arrays[k] = []
        elif isinstance(v, list):
            arrays[k] = v
        else:
            raise ValueError(f"filings.{k} is not an array")
    lengths = {len(arrays[k]) for k in keys}
    if len(lengths) > 1:
        raise ValueError(f"parallel array length mismatch {sorted(lengths)}")
    n = lengths.pop() if lengths else 0
    out: List[Dict[str, str]] = []
    for i in range(n):
        out.append({
            "accessionNumber": str(arrays["accessionNumber"][i] or "").strip(),
            "form": str(arrays["form"][i] or "").strip(),
            "filingDate": str(arrays["filingDate"][i] or "").strip(),
            "reportDate": str(arrays["reportDate"][i] or "").strip(),
            "primaryDocument": str(arrays["primaryDocument"][i] or "").strip(),
        })
    return out


@dataclass
class _SubmissionsRecord:
    accession: str
    form: str
    filing_date: str
    report_date: str
    primary_document: str
    source_id: str
    sha256: Optional[str]


class SubmissionsAccessionBinder:
    """Tier-1 accession binder over an existing ``SecEdgarClient``.

    Uses only the client's ``fetch_submissions``/``fetch_raw`` (the controlled
    production transport). A caller-injected client does not gain production
    independence here; this class only reports a Tier-1 metadata match.
    """

    def __init__(self, client: Any, cik: Any) -> None:
        self._client = client
        self._cik = _norm_cik(cik)
        self._records: Optional[List[_SubmissionsRecord]] = None
        self._load_error: Optional[str] = None

    # -- loading ----------------------------------------------------------
    def _load(self) -> None:
        if self._records is not None or self._load_error is not None:
            return
        if self._cik is None:
            self._load_error = "CIK_INVALID"
            return
        outcome = self._client.fetch_submissions(self._cik)
        if not getattr(outcome, "ok", False):
            self._load_error = f"SUBMISSIONS_FETCH_FAILED:{getattr(getattr(outcome, 'status', None), 'value', '?')}"
            return
        try:
            payload = outcome.json()
        except Exception as exc:  # noqa: BLE001 - unparsable is a refusal
            self._load_error = f"SUBMISSIONS_UNPARSABLE:{type(exc).__name__}"
            return
        records: List[_SubmissionsRecord] = []
        try:
            if _norm_cik(payload.get("cik")) != self._cik:
                self._load_error = "SUBMISSIONS_CIK_MISMATCH"
                return
            filings = payload.get("filings") or {}
            if not isinstance(filings, dict):
                self._load_error = "SUBMISSIONS_MALFORMED"
                return
            for rec in _parallel_records(filings.get("recent") or {}):
                records.append(_SubmissionsRecord(
                    accession=rec["accessionNumber"], form=rec["form"],
                    filing_date=rec["filingDate"], report_date=rec["reportDate"],
                    primary_document=rec["primaryDocument"],
                    source_id=getattr(outcome, "source_id", None) or "",
                    sha256=getattr(outcome, "sha256", None),
                ))
            # Phase 2: older filings live in ``filings.files`` shards. Fetch each
            # shard by its *exact* supplied filename; never construct a filename.
            files = filings.get("files") or []
            if not isinstance(files, list):
                self._load_error = "SUBMISSIONS_FILES_MALFORMED"
                return
            for entry in files:
                name = str((entry or {}).get("name") or "").strip() if isinstance(entry, dict) else ""
                if not name:
                    self._load_error = "SUBMISSIONS_FILES_MALFORMED"
                    return
                shard = self._client.fetch_raw(_SUBMISSIONS_SHARD_URL.format(name=name))
                if not getattr(shard, "ok", False):
                    self._load_error = (
                        "SUBMISSIONS_SHARD_FETCH_FAILED:"
                        f"{getattr(getattr(shard, 'status', None), 'value', '?')}"
                    )
                    return
                try:
                    shard_payload = shard.json()
                except Exception as exc:  # noqa: BLE001 - unparsable shard is a refusal
                    self._load_error = f"SUBMISSIONS_SHARD_UNPARSABLE:{type(exc).__name__}"
                    return
                try:
                    shard_records = _parallel_records(shard_payload)
                except Exception as exc:  # noqa: BLE001 - malformed shard arrays
                    self._load_error = f"SUBMISSIONS_SHARD_MALFORMED:{type(exc).__name__}"
                    return
                for rec in shard_records:
                    records.append(_SubmissionsRecord(
                        accession=rec["accessionNumber"], form=rec["form"],
                        filing_date=rec["filingDate"], report_date=rec["reportDate"],
                        primary_document=rec["primaryDocument"],
                        source_id=getattr(shard, "source_id", None) or "",
                        sha256=getattr(shard, "sha256", None),
                    ))
        except Exception as exc:  # noqa: BLE001 - malformed arrays are a refusal
            self._load_error = f"SUBMISSIONS_MALFORMED:{type(exc).__name__}"
            return
        self._records = records

    # -- binding ----------------------------------------------------------
    def _find(self, prov: Any) -> Tuple[Optional[_SubmissionsRecord], str]:
        """Return the single matching record or a refusal reason."""
        records = self._records or []
        accn = str(getattr(prov, "accession_number", "") or "").strip()
        form = str(getattr(prov, "form", "") or "").strip()
        filed = _as_date(getattr(prov, "filed", None))
        period_end = _as_date(getattr(prov, "period_end", None))
        if not accn or not form or filed is None or period_end is None:
            return None, "OBSERVATION_METADATA_MISSING"
        candidates = [r for r in records if r.accession == accn]
        if not candidates:
            return None, "ACCESSION_NOT_IN_SUBMISSIONS"
        exact = [
            r for r in candidates
            if r.form == form
            and _as_date(r.filing_date) == filed
            and _as_date(r.report_date) == period_end
        ]
        if len(exact) == 1:
            return exact[0], ""
        if not exact:
            # Distinguish which metadata disagreed (fail-closed, no nearest match).
            if not any(r.form == form for r in candidates):
                return None, "FORM_MISMATCH"
            if not any(_as_date(r.filing_date) == filed for r in candidates):
                return None, "FILING_DATE_MISMATCH"
            return None, "REPORT_DATE_MISMATCH"
        return None, "AMBIGUOUS_ACCESSION"

    def bind(self, observations: Any) -> BindingResult:
        self._load()
        if self._load_error is not None:
            return BindingResult(cik=self._cik, status=BindingStatus.REFUSED,
                                 reasons=(self._load_error,))
        bindings: List[ObservationBinding] = []
        reasons: List[str] = []
        for obs in observations or ():
            prov = getattr(obs, "provenance", obs)
            accn = getattr(prov, "accession_number", None)
            record, reason = self._find(prov)
            if record is None:
                bindings.append(ObservationBinding(accession=accn, status=BindingStatus.REFUSED, reason=reason))
                reasons.append(reason)
                continue
            bindings.append(ObservationBinding(
                accession=accn, status=BindingStatus.BOUND, reason="",
                submissions_source_id=record.source_id, submissions_sha256=record.sha256,
                form=record.form, filing_date=record.filing_date,
                report_date=record.report_date, primary_document=record.primary_document,
            ))
        status = BindingStatus.REFUSED if reasons else BindingStatus.BOUND
        return BindingResult(cik=self._cik, status=status,
                             bindings=tuple(bindings), reasons=tuple(sorted(set(reasons))))


def bind_observations(client: Any, cik: Any, observations: Any) -> BindingResult:
    """Convenience entry: Tier-1 bind every observation against Submissions."""
    return SubmissionsAccessionBinder(client, cik).bind(observations)


__all__ = [
    "BindingStatus",
    "ObservationBinding",
    "BindingResult",
    "SubmissionsAccessionBinder",
    "bind_observations",
]
