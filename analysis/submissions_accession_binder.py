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


def _parallel_records(block: Any, *, require_keys: bool = False) -> List[Dict[str, str]]:
    """Convert one SEC ``filings`` block (parallel arrays) into records.

    SEC serialises filings as parallel arrays (``accessionNumber``, ``form``,
    ``filingDate``, ``reportDate``, ``primaryDocument``). We never sort and never
    guess filenames; we only zip equal-length arrays and validate structure.

    When ``require_keys`` is set (used for the mandatory ``filings.recent``
    block), every parallel array key must be present and be a list: a missing or
    non-list key is a structural failure, never an implicit empty array. A valid,
    explicitly empty recent block (all five arrays present and empty) is accepted.
    """
    if not isinstance(block, dict):
        raise ValueError("filings block is not an object")
    keys = ("accessionNumber", "form", "filingDate", "reportDate", "primaryDocument")
    arrays: Dict[str, list] = {}
    for k in keys:
        if k not in block:
            if require_keys:
                raise ValueError(f"filings.{k} is missing")
            arrays[k] = []
            continue
        v = block[k]
        if isinstance(v, list):
            arrays[k] = v
        elif v is None and not require_keys:
            arrays[k] = []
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


@dataclass(frozen=True)
class _ShardMeta:
    """Validated SEC ``filings.files`` shard descriptor (exact name + date range)."""

    name: str
    from_date: date
    to_date: date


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
        self._files_meta: List[_ShardMeta] = []
        self._files_meta_error: Optional[str] = None
        self._loaded_shards: set = set()
        self._recent_accessions: set = set()
        # T356: a caller-supplied client may issue SEC requests only when it is
        # the genuine factory-authorized production client, or when the explicit
        # test seam is open. A method name is not authorization.
        try:
            from data.sec_edgar_client import (
                AUTHORITY_PRODUCTION,
                AUTHORITY_TEST,
                client_authority,
                sec_test_seam_active,
            )

            _authority = client_authority(client)
            _allowed = (
                _authority in (AUTHORITY_PRODUCTION, AUTHORITY_TEST)
                or sec_test_seam_active()
            )
        except Exception:
            _allowed = False
        if not _allowed:
            self._load_error = "CLIENT_NOT_AUTHORIZED"

    # -- loading ----------------------------------------------------------
    def _load(self) -> None:
        if self._records is not None or self._load_error is not None:
            return
        if self._cik is None:
            self._load_error = "CIK_INVALID"
            return
        try:
            outcome = self._client.fetch_submissions(self._cik)
        except Exception as exc:  # noqa: BLE001 - transport failure is a refusal
            self._load_error = f"SUBMISSIONS_FETCH_FAILED:{type(exc).__name__}"
            return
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
            # T207: the recent block is mandatory. A missing key is not an empty
            # recent set (that would let a historical-shard match become BOUND
            # without the recent portion ever being checked for duplicates).
            if "recent" not in filings:
                self._load_error = "SUBMISSIONS_RECENT_MISSING"
                return
            recent_block = filings["recent"]
            if not isinstance(recent_block, dict):
                self._load_error = "SUBMISSIONS_RECENT_MALFORMED"
                return
            try:
                recent_records = _parallel_records(recent_block, require_keys=True)
            except Exception:  # noqa: BLE001 - malformed recent is a refusal
                self._load_error = "SUBMISSIONS_RECENT_MALFORMED"
                return
            for rec in recent_records:
                records.append(_SubmissionsRecord(
                    accession=rec["accessionNumber"], form=rec["form"],
                    filing_date=rec["filingDate"], report_date=rec["reportDate"],
                    primary_document=rec["primaryDocument"],
                    source_id=getattr(outcome, "source_id", None) or "",
                    sha256=getattr(outcome, "sha256", None),
                ))
            # T203 Phase 3: parse ``filings.files`` shard metadata only (exact name
            # + declared filingFrom/filingTo range). Shards are fetched lazily, and
            # only the single shard whose range contains a target filing date.
            # Malformed metadata is recorded but only refuses when a historical
            # lookup is actually required (a recent match never touches shards).
            files = filings.get("files") or []
            if not isinstance(files, list):
                self._files_meta_error = "SUBMISSIONS_FILES_MALFORMED"
            else:
                for entry in files:
                    if not isinstance(entry, dict):
                        self._files_meta_error = "SUBMISSIONS_FILES_MALFORMED"
                        break
                    name = str(entry.get("name") or "").strip()
                    from_date = _as_date(entry.get("filingFrom"))
                    to_date = _as_date(entry.get("filingTo"))
                    if not name or from_date is None or to_date is None or from_date > to_date:
                        self._files_meta_error = "SUBMISSIONS_FILES_MALFORMED"
                        break
                    self._files_meta.append(
                        _ShardMeta(name=name, from_date=from_date, to_date=to_date)
                    )
        except Exception as exc:  # noqa: BLE001 - malformed arrays are a refusal
            self._load_error = f"SUBMISSIONS_MALFORMED:{type(exc).__name__}"
            return
        self._records = records
        self._recent_accessions = {r.accession for r in records}

    # -- historical shards (lazy, bounded) --------------------------------
    def _resolve_shard(self, filed: date) -> Tuple[Optional[_ShardMeta], Optional[str]]:
        """Resolve a filing date to its unique SEC shard range (no fetch).

        Pure w.r.t. loaded records: depends only on the SEC ``filings.files``
        metadata. Returns ``(meta, None)`` for exactly one range match, or
        ``(None, reason)`` on malformed/absent/ambiguous metadata. Never guesses.
        """
        if self._files_meta_error is not None:
            return None, self._files_meta_error
        if not self._files_meta:
            return None, "ACCESSION_NOT_IN_SUBMISSIONS"
        matches = [m for m in self._files_meta if m.from_date <= filed <= m.to_date]
        if not matches:
            return None, "SHARD_RANGE_NOT_FOUND"
        if len(matches) > 1:
            return None, "SHARD_RANGE_AMBIGUOUS"
        return matches[0], None

    def _load_shard(self, meta: "_ShardMeta") -> Optional[str]:
        """Fetch+parse one shard by its exact SEC ``name``, at most once."""
        if meta.name in self._loaded_shards:
            return None
        url = _SUBMISSIONS_SHARD_URL.format(name=meta.name)
        try:
            shard = self._client.fetch_raw(url)
        except Exception as exc:  # noqa: BLE001 - transport failure is a refusal
            return f"SUBMISSIONS_SHARD_FETCH_FAILED:{type(exc).__name__}"
        if not getattr(shard, "ok", False):
            return (
                "SUBMISSIONS_SHARD_FETCH_FAILED:"
                f"{getattr(getattr(shard, 'status', None), 'value', '?')}"
            )
        try:
            shard_payload = shard.json()
        except Exception as exc:  # noqa: BLE001 - unparsable shard is a refusal
            return f"SUBMISSIONS_SHARD_UNPARSABLE:{type(exc).__name__}"
        try:
            shard_records = _parallel_records(shard_payload)
        except Exception as exc:  # noqa: BLE001 - malformed shard arrays
            return f"SUBMISSIONS_SHARD_MALFORMED:{type(exc).__name__}"
        for rec in shard_records:
            self._records.append(_SubmissionsRecord(
                accession=rec["accessionNumber"], form=rec["form"],
                filing_date=rec["filingDate"], report_date=rec["reportDate"],
                primary_document=rec["primaryDocument"],
                source_id=getattr(shard, "source_id", None) or "",
                sha256=getattr(shard, "sha256", None),
            ))
        self._loaded_shards.add(meta.name)
        return None

    # -- binding ----------------------------------------------------------
    def _preflight(self, prov: Any) -> Optional[str]:
        """Phase A validation: issuer CIK + required observation metadata."""
        obs_cik = _norm_cik(getattr(prov, "cik", None))
        if obs_cik is None:
            return "OBSERVATION_CIK_MISSING"
        if obs_cik != self._cik:
            return "OBSERVATION_CIK_MISMATCH"
        accn = str(getattr(prov, "accession_number", "") or "").strip()
        form = str(getattr(prov, "form", "") or "").strip()
        filed = _as_date(getattr(prov, "filed", None))
        period_end = _as_date(getattr(prov, "period_end", None))
        if not accn or not form or filed is None or period_end is None:
            return "OBSERVATION_METADATA_MISSING"
        return None

    def _find(self, prov: Any) -> Tuple[Optional[_SubmissionsRecord], str]:
        """Phase B: evaluate against the complete loaded record set (no fetching)."""
        preflight = self._preflight(prov)
        if preflight is not None:
            return None, preflight
        records = self._records if self._records is not None else []
        accn = str(getattr(prov, "accession_number", "") or "").strip()
        form = str(getattr(prov, "form", "") or "").strip()
        filed = _as_date(getattr(prov, "filed", None))
        period_end = _as_date(getattr(prov, "period_end", None))
        # Require exactly one record for this accession across all loaded data.
        # Two or more records (even identical, even one exact) are ambiguous.
        candidates = [r for r in records if r.accession == accn]
        if not candidates:
            return None, "ACCESSION_NOT_IN_SUBMISSIONS"
        if len(candidates) > 1:
            return None, "AMBIGUOUS_ACCESSION"
        record = candidates[0]
        if record.form != form:
            return None, "FORM_MISMATCH"
        if _as_date(record.filing_date) != filed:
            return None, "FILING_DATE_MISMATCH"
        if _as_date(record.report_date) != period_end:
            return None, "REPORT_DATE_MISMATCH"
        return record, ""

    def bind(self, observations: Any) -> BindingResult:
        # Materialize the input exactly once; reject empty/invalid (never BOUND).
        if observations is None:
            obs_list: List[Any] = []
        else:
            try:
                obs_list = list(observations)
            except TypeError:
                return BindingResult(cik=self._cik, status=BindingStatus.REFUSED,
                                     reasons=("OBSERVATIONS_INVALID",))
        if not obs_list:
            return BindingResult(cik=self._cik, status=BindingStatus.REFUSED,
                                 reasons=("OBSERVATIONS_EMPTY",))
        self._load()
        if self._load_error is not None:
            return BindingResult(cik=self._cik, status=BindingStatus.REFUSED,
                                 reasons=(self._load_error,))

        # Phase A — preflight + load every required shard BEFORE any BOUND. The set
        # of shards fetched is the union of those required by the bundle, so the
        # final loaded record set is independent of input ordering.
        entries: List[Tuple[Any, Optional[str], Optional[str]]] = []  # (prov, accn, preflight)
        for obs in obs_list:
            prov = getattr(obs, "provenance", obs)
            entries.append((prov, getattr(prov, "accession_number", None), self._preflight(prov)))

        # Resolve every valid, non-recent observation's OWN filing date against the
        # SEC shard ranges — independent of any mutable loaded-record state. A
        # record found in a shard loaded for another observation must NOT suppress
        # this observation's own range resolution (T205).
        required_shards: Dict[str, _ShardMeta] = {}
        shard_errors: List[str] = []
        for prov, _accn, pre in entries:
            if pre is not None:
                continue
            accn = str(getattr(prov, "accession_number", "") or "").strip()
            if accn in self._recent_accessions:
                continue  # already in filings.recent -> no historical fetch
            filed = _as_date(getattr(prov, "filed", None))
            meta, reason = self._resolve_shard(filed)
            # ``ACCESSION_NOT_IN_SUBMISSIONS`` here means no historical shards
            # exist at all -> a per-observation absence, not a shard load failure.
            if reason == "ACCESSION_NOT_IN_SUBMISSIONS":
                continue
            if reason is not None:
                shard_errors.append(reason)
                continue
            required_shards[meta.name] = meta
        # Fetch each required shard at most once (exact SEC name), regardless of
        # whether another observation already surfaced this accession.
        for meta in required_shards.values():
            load_reason = self._load_shard(meta)
            if load_reason is not None:
                shard_errors.append(load_reason)

        # A required shard failure refuses the whole bundle: nothing is BOUND.
        if shard_errors:
            bundle_reasons = tuple(sorted(set(shard_errors)))
            refused = tuple(
                ObservationBinding(accession=accn, status=BindingStatus.REFUSED,
                                   reason=(pre or bundle_reasons[0]))
                for (_prov, accn, pre) in entries
            )
            return BindingResult(cik=self._cik, status=BindingStatus.REFUSED,
                                 bindings=refused, reasons=bundle_reasons)

        # Phase B — evaluate every observation against the complete loaded set.
        bindings: List[ObservationBinding] = []
        reasons: List[str] = []
        for prov, accn, pre in entries:
            if pre is not None:
                bindings.append(ObservationBinding(accession=accn, status=BindingStatus.REFUSED, reason=pre))
                reasons.append(pre)
                continue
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
