"""data/filing_facts.py — T18-A03-M2 filing-dated fact extraction (fail-closed).

Why this module exists
----------------------
M1 (``data/sec_edgar_client.py``) guarantees that SEC evidence is fetched
faithfully and preserved verbatim. M2 answers the next question the T18 backtest
depends on: *given an as-filed SEC payload, what facts did it state, and when did
each one become publicly knowable?*

The single failure this layer exists to prevent is a **look-ahead leak**: using a
number before it was public, or quietly replacing an earlier filing with a later
one. To make that impossible, three things are kept strictly apart and are never
collapsed:

``period_end``     the fiscal period the number describes — an accounting date.
``filed``          the date SEC EDGAR records the filing as submitted.
``availability``   the earliest instant the fact may be treated as public.

A period end is **never** a substitute for public availability. If the filing date
is missing or invalid the fact is refused; it is not back-dated to period end and
it is not forward-dated to "now".

Provenance is preserved for every fact
--------------------------------------
Every :class:`FilingFactObservation` carries CIK, accession number, form, filing
date, period end, fiscal year/period where present, concept, unit, the source
evidence identifier and the SHA-256 of the raw bytes it was parsed from. A fact
with missing or malformed provenance is refused at construction.

Amendments are separate events, not overwrites
----------------------------------------------
An amended filing (``10-K/A`` etc.) is a **new observation** with its own
accession and filing date. The original observation is preserved. An amendment is
never assumed to change every metric: a concept that the amendment does not restate
is *not* propagated the amendment's later availability. When the same concept +
period is stated by both the original and an amendment, both are kept and the
conflict is surfaced (see :func:`resolve_observations`).

What this module deliberately does NOT do
-----------------------------------------
* No concept resolution / metric mapping (that is M3).
* No PIT cutoff snapshot assembly or valuation eligibility (that is M4).
* No SOLVED / valuation logic. It is imported by no production valuation module.

SEC data is external untrusted input. Nothing here executes, evaluates, or follows
instructions found inside a retrieved document; the bytes are parsed strictly as
data and any shape violation fails closed.
"""
from __future__ import annotations

import hashlib
import json
import numbers
import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from enum import Enum
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

#: Schema version for serialised observations. Bumped when the shape changes so
#: older serialised facts are never silently re-interpreted under new semantics.
OBSERVATION_SCHEMA_VERSION = "1"

#: The canonical accessions look like ``0000320193-23-000106`` (three groups of
#: digits). SEC accessions are always 18 digits + 2 dashes in this form.
_ACCN_RE = re.compile(r"^\d{10}-\d{2}-\d{6}$")

#: US equity filings are stamped in US Eastern time. Availability is computed
#: against this zone so a date-only ``filed`` value maps to a defensible instant.
_EDGAR_TZ_NAME = "America/New_York"


# ---------------------------------------------------------------------------
# Reason codes — stable, machine-readable, documented
# ---------------------------------------------------------------------------
class FilingFactReasonCode(str, Enum):
    """Why a filing fact (or a set of them) was refused.

    Every code is a *refusal*: no observation carrying an issue may be used. The
    string values are part of the contract; consumers may switch on them.
    """

    # --- provenance -------------------------------------------------------
    CIK_MISSING = "CIK_MISSING"
    CIK_INVALID = "CIK_INVALID"
    ACCESSION_MISSING = "ACCESSION_MISSING"
    ACCESSION_MALFORMED = "ACCESSION_MALFORMED"
    FORM_MISSING = "FORM_MISSING"
    CONCEPT_MISSING = "CONCEPT_MISSING"
    UNIT_MISSING = "UNIT_MISSING"
    SOURCE_EVIDENCE_MISSING = "SOURCE_EVIDENCE_MISSING"
    SOURCE_SHA256_MISSING = "SOURCE_SHA256_MISSING"
    SOURCE_SHA256_MALFORMED = "SOURCE_SHA256_MALFORMED"

    # --- value ------------------------------------------------------------
    VALUE_MISSING = "VALUE_MISSING"
    VALUE_NON_FINITE = "VALUE_NON_FINITE"

    # --- temporal ---------------------------------------------------------
    PERIOD_END_MISSING = "PERIOD_END_MISSING"
    PERIOD_END_INVALID = "PERIOD_END_INVALID"
    FILING_DATE_MISSING = "FILING_DATE_MISSING"
    FILING_DATE_INVALID = "FILING_DATE_INVALID"
    FILING_DATE_BEFORE_PERIOD_END = "FILING_DATE_BEFORE_PERIOD_END"
    PERIOD_END_SUBSTITUTED = "PERIOD_END_SUBSTITUTED"
    NAIVE_TIMESTAMP = "NAIVE_TIMESTAMP"
    UNKNOWN_PUBLICATION_TIME = "UNKNOWN_PUBLICATION_TIME"
    FUTURE_INFORMATION = "FUTURE_INFORMATION"
    #: Availability is absent, so the fact cannot be proven public. (Distinct from
    #: ``UNKNOWN_PUBLICATION_TIME`` which covers an unknown cutoff/tz.)
    AVAILABILITY_MISSING = "AVAILABILITY_MISSING"
    #: Availability is earlier than the earliest defensible instant implied by the
    #: filing evidence — a forged/inconsistent availability. Never usable.
    AVAILABILITY_BEFORE_FILING = "AVAILABILITY_BEFORE_FILING"
    #: ``availability_policy`` is not a recognised policy (unknown string, None, or
    #: an arbitrary object). Fail closed rather than bypass validation.
    AVAILABILITY_POLICY_INVALID = "AVAILABILITY_POLICY_INVALID"
    #: The conservative availability instant could not be established (e.g. the
    #: US-Eastern tz database is unavailable). Never substitute a guessed instant.
    AVAILABILITY_UNRESOLVABLE = "AVAILABILITY_UNRESOLVABLE"

    # --- amendment / conflict --------------------------------------------
    AMENDMENT_SCOPE_UNKNOWN = "AMENDMENT_SCOPE_UNKNOWN"
    DUPLICATE_ACCESSION_CONFLICT = "DUPLICATE_ACCESSION_CONFLICT"
    CONFLICTING_FILINGS = "CONFLICTING_FILINGS"
    MULTIPLE_OBSERVATIONS = "MULTIPLE_OBSERVATIONS"


class AmendmentRole(str, Enum):
    """The role a filing plays for a given concept/period.

    ``ORIGINAL`` — a non-amending form (10-K, 10-Q, ...).
    ``AMENDMENT`` — an amending form (``*/A``). Treated as a separate event.
    ``UNKNOWN`` — the form could not be classified; never silently treated as
    original.
    """

    ORIGINAL = "original"
    AMENDMENT = "amendment"
    UNKNOWN = "unknown"


# ---------------------------------------------------------------------------
# Refusal value object
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class FilingFactIssue:
    """One refusal reason. ``code`` is the machine-readable contract."""

    code: FilingFactReasonCode
    detail: str = ""
    field_name: Optional[str] = None

    def __str__(self) -> str:  # pragma: no cover - convenience only
        loc = f" [{self.field_name}]" if self.field_name else ""
        return f"{self.code.value}{loc}: {self.detail}" if self.detail else f"{self.code.value}{loc}"


# ---------------------------------------------------------------------------
# Provenance — everything needed to re-check the fact at the source
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class SecProvenance:
    """Full SEC provenance for one extracted fact.

    All fields are required to be non-empty/valid for a fact to be usable. The
    class itself does not raise on construction (dataclasses do not enforce
    types); :meth:`issues` reports every defect so callers can refuse explicitly.
    """

    cik: str
    accession_number: str
    form: str
    filed: date
    period_end: date
    concept: str
    unit: str
    source_evidence_id: str
    source_sha256: str
    taxonomy: Optional[str] = None
    fiscal_year: Optional[int] = None
    fiscal_period: Optional[str] = None
    period_start: Optional[date] = None
    frame: Optional[str] = None
    #: XBRL dimensional context (axis, member) pairs, canonical (sorted, exact).
    #: Empty for the un-dimensioned ``companyfacts`` facts; populated only by a
    #: share extraction that parses an XBRL instance. Additive — default ``()``.
    dimensions: Tuple[Tuple[str, str], ...] = ()

    def issues(self) -> Tuple[FilingFactIssue, ...]:
        out: List[FilingFactIssue] = []

        # CIK: digits only (SEC zero-pads to 10, but any 1..10 digit form is a
        # valid identifier; the caller normalises). A blank or non-digit CIK is
        # refused — it cannot be traced to an issuer.
        if _blank(self.cik):
            out.append(FilingFactIssue(FilingFactReasonCode.CIK_MISSING, "cik is empty", "cik"))
        elif not _is_cik(self.cik):
            out.append(FilingFactIssue(FilingFactReasonCode.CIK_INVALID, f"cik={self.cik!r} is not 1..10 digits", "cik"))

        if _blank(self.accession_number):
            out.append(FilingFactIssue(FilingFactReasonCode.ACCESSION_MISSING,
                                       "accession_number is empty", "accession_number"))
        elif not _is_accession(self.accession_number):
            out.append(FilingFactIssue(FilingFactReasonCode.ACCESSION_MALFORMED,
                                       f"accession_number={self.accession_number!r} is not NNNNNNNNNN-NN-NNNNNN",
                                       "accession_number"))

        if _blank(self.form):
            out.append(FilingFactIssue(FilingFactReasonCode.FORM_MISSING, "form is empty", "form"))
        if _blank(self.concept):
            out.append(FilingFactIssue(FilingFactReasonCode.CONCEPT_MISSING, "concept is empty", "concept"))
        if _blank(self.unit):
            out.append(FilingFactIssue(FilingFactReasonCode.UNIT_MISSING, "unit is empty", "unit"))

        if _blank(self.source_evidence_id):
            out.append(FilingFactIssue(FilingFactReasonCode.SOURCE_EVIDENCE_MISSING,
                                       "source_evidence_id is empty", "source_evidence_id"))
        if _blank(self.source_sha256):
            out.append(FilingFactIssue(FilingFactReasonCode.SOURCE_SHA256_MISSING,
                                       "source_sha256 is empty", "source_sha256"))
        elif not _is_sha256(self.source_sha256):
            out.append(FilingFactIssue(FilingFactReasonCode.SOURCE_SHA256_MALFORMED,
                                       "source_sha256 is not 64 lowercase hex chars", "source_sha256"))

        # Temporal sanity — a period end is a real date and is NOT the filing date.
        if not _is_date(self.period_end):
            out.append(FilingFactIssue(FilingFactReasonCode.PERIOD_END_MISSING
                                       if self.period_end is None else FilingFactReasonCode.PERIOD_END_INVALID,
                                       "period_end is missing or not a date", "period_end"))
        if self.filed is None:
            out.append(FilingFactIssue(FilingFactReasonCode.FILING_DATE_MISSING,
                                       "filed is missing", "filed"))
        elif not _is_date(self.filed):
            out.append(FilingFactIssue(FilingFactReasonCode.FILING_DATE_INVALID,
                                       "filed is not a date", "filed"))
        elif _is_date(self.period_end) and self.filed == self.period_end:
            # A filing cannot become public on the accounting period-end date
            # itself via a real filing; treating equality as "filed" is the
            # classic period-end substitution we refuse.
            out.append(FilingFactIssue(FilingFactReasonCode.PERIOD_END_SUBSTITUTED,
                                       "filed equals period_end (period end substituted for filing date)",
                                       "filed"))
        elif _is_date(self.period_end) and self.filed < self.period_end:
            out.append(FilingFactIssue(FilingFactReasonCode.FILING_DATE_BEFORE_PERIOD_END,
                                       "filed precedes period_end", "filed"))

        if self.period_start is not None and not _is_date(self.period_start):
            out.append(FilingFactIssue(FilingFactReasonCode.PERIOD_END_INVALID,
                                       "period_start is not a date", "period_start"))

        return tuple(out)

    @property
    def amendment_role(self) -> AmendmentRole:
        return classify_form(self.form)

    def as_dict(self) -> Dict[str, Any]:
        return {
            "cik": self.cik,
            "accession_number": self.accession_number,
            "form": self.form,
            "filed": _iso(self.filed),
            "period_end": _iso(self.period_end),
            "concept": self.concept,
            "unit": self.unit,
            "source_evidence_id": self.source_evidence_id,
            "source_sha256": self.source_sha256,
            "taxonomy": self.taxonomy,
            "fiscal_year": self.fiscal_year,
            "fiscal_period": self.fiscal_period,
            "period_start": _iso(self.period_start),
            "frame": self.frame,
            "dimensions": [list(pair) for pair in self.dimensions],
        }


# ---------------------------------------------------------------------------
# Availability policy — how a filing date maps to a public-availability instant
# ---------------------------------------------------------------------------
class FilingAvailabilityPolicy(str, Enum):
    """How a date-only ``filed`` value is mapped to a public-availability instant.

    SEC EDGAR exposes a filing *date*, not an intraday publication time. We must
    therefore choose a conservative instant. The safe choice is the **latest**
    instant the value could plausibly have become public on that date, so a fact
    is never treated as knowable before it truly was.
    """

    #: End of the filing day in US Eastern, expressed in UTC (conservative).
    #: A fact filed 2023-11-03 is available at 2023-11-04T03:59:59.999999-05:00
    #: = 2023-11-04T04:59:59.999999Z (EDT) — i.e. the *next* UTC day in winter,
    #: same UTC day boundary in summer. This never precedes the true filing.
    CONSERVATIVE_NEXT_UTC_DAY = "conservative_next_utc_day"


def availability_for(filed: date, *, policy: FilingAvailabilityPolicy = FilingAvailabilityPolicy.CONSERVATIVE_NEXT_UTC_DAY,
                     filing_timestamp: Optional[datetime] = None) -> Optional[datetime]:
    """Return the earliest instant ``filed`` may be treated as public.

    * If an explicit ``filing_timestamp`` is supplied (some submissions feeds
      include one), it is used verbatim **only if** it is an exact ``datetime``
      already in canonical ``datetime.timezone.utc`` — that is the most precise
      evidence. A naive timestamp, a non-UTC offset, or a subclass is rejected
      (returns ``None``); the producer never converts a caller wall time.
    * Otherwise the date is mapped conservatively: the *end* of the filing day in
      US Eastern, which is always the last moment the fact could have appeared.
      This guarantees ``availability >= true_publication`` and thus never admits
      a fact early.

    Returns ``None`` if ``filed`` is not a real date, if an explicit
    ``filing_timestamp`` is naive/non-UTC/subclassed, or if the US-Eastern
    timezone rules cannot be established. In every ``None`` case the caller must
    refuse the fact: we never substitute UTC midnight (which can precede the true
    end-of-filing-day by 4–5 hours) or any fixed offset.
    """
    if not _is_date(filed):
        return None
    if filing_timestamp is not None:
        # An explicit timestamp must be an exact ``datetime`` already expressed in
        # canonical ``datetime.timezone.utc`` (REM-M4-G-FIX2). A naive timestamp,
        # a non-UTC offset (incl. ``ZoneInfo``), or a ``datetime`` subclass is
        # unusable here: the producer must not convert an arbitrary caller wall
        # time into an instant, and the eligibility boundary accepts only
        # canonical UTC. Do not guess or silently reinterpret.
        if type(filing_timestamp) is not datetime or filing_timestamp.tzinfo is not timezone.utc:
            return None
        return filing_timestamp
    tz = _edgar_tz()
    if tz is None:
        # No tz database: the conservative end-of-filing-day instant cannot be
        # established. Returning UTC midnight would be *earlier* than the true
        # end-of-day in US Eastern (by the UTC offset), violating the guarantee
        # that availability is never earlier than the earliest defensible instant.
        # Fail closed: refuse rather than guess.
        return None
    # End of the filing day in US Eastern = next day's 00:00 in that zone.
    end_of_day_local = datetime.combine(filed + timedelta(days=1), time.min, tzinfo=tz)
    return end_of_day_local.astimezone(timezone.utc)


# ---------------------------------------------------------------------------
# Observation — one extracted fact, validated and provenance-bearing
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class FilingFactObservation:
    """A single, provenance-bearing SEC fact with its public-availability instant.

    Construct via :func:`extract_facts` (which validates and refuses). A directly
    constructed instance is not automatically admissible — call :meth:`validate`.
    """

    provenance: SecProvenance
    value: float
    availability: Optional[datetime] = None
    availability_policy: FilingAvailabilityPolicy = FilingAvailabilityPolicy.CONSERVATIVE_NEXT_UTC_DAY

    # --- convenience accessors -------------------------------------------
    @property
    def concept(self) -> str:
        return self.provenance.concept

    @property
    def unit(self) -> str:
        return self.provenance.unit

    @property
    def period_end(self) -> date:
        return self.provenance.period_end

    @property
    def filed(self) -> date:
        return self.provenance.filed

    @property
    def accession_number(self) -> str:
        return self.provenance.accession_number

    @property
    def amendment_role(self) -> AmendmentRole:
        return self.provenance.amendment_role

    # --- validation -------------------------------------------------------
    def issues(self) -> Tuple[FilingFactIssue, ...]:
        out: List[FilingFactIssue] = list(self.provenance.issues())

        value_issue = _value_issue(self.value)
        if value_issue is not None:
            out.append(value_issue)

        # Availability must be present, timezone-aware, and *consistent with the
        # filing evidence* — never earlier than the conservative filing-derived
        # floor. This is the single authoritative availability guard (see
        # _availability_issue); it also validates availability_policy's runtime
        # type. A caller-supplied aware timestamp is not trusted merely because it
        # has a tz.
        availability_issue = _availability_issue(self)
        if availability_issue is not None:
            out.append(availability_issue)

        # The amendment role must be classifiable. An unclassifiable form is not
        # silently treated as original.
        if self.provenance.amendment_role is AmendmentRole.UNKNOWN and not _blank(self.provenance.form):
            out.append(FilingFactIssue(FilingFactReasonCode.AMENDMENT_SCOPE_UNKNOWN,
                                       f"cannot classify form {self.provenance.form!r} as original/amendment",
                                       "form"))
        return tuple(out)

    def validate(self) -> Tuple[FilingFactIssue, ...]:
        return self.issues()

    @property
    def ok(self) -> bool:
        return not self.issues()

    def availability_or_raise(self) -> datetime:
        if self.availability is None:
            raise ValueError("availability is unknown; fact is not usable")
        return self.availability

    def as_dict(self) -> Dict[str, Any]:
        policy = _normalise_policy(self.availability_policy)
        return {
            "schema_version": OBSERVATION_SCHEMA_VERSION,
            "provenance": self.provenance.as_dict(),
            "value": float(self.value),
            "availability": self.availability.isoformat() if _is_aware(self.availability) else None,
            "availability_policy": policy.value if policy is not None else str(self.availability_policy),
            "amendment_role": self.amendment_role.value,
        }

    def canonical_hash(self) -> str:
        return _canonical_hash(self.as_dict())


# ---------------------------------------------------------------------------
# Extraction result — never silently partial
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class FilingFactExtraction:
    """Result of extracting facts from one companyfacts payload.

    ``observations`` are only the admissible facts. ``refusals`` records every
    item that was rejected, with its reason code and the raw identifier it came
    from, so a caller can see *what was dropped and why* rather than a silent
    shorter list.
    """

    cik: str
    observations: Tuple[FilingFactObservation, ...] = ()
    refusals: Tuple["FilingFactRefusal", ...] = ()

    @property
    def ok(self) -> bool:
        return bool(self.observations)

    def refused_codes(self) -> Tuple[str, ...]:
        return tuple(r.code.value for r in self.refusals)


@dataclass(frozen=True)
class FilingFactRefusal:
    """One rejected item from a payload, with enough context to locate it."""

    code: FilingFactReasonCode
    detail: str
    concept: Optional[str] = None
    unit: Optional[str] = None
    accession_number: Optional[str] = None
    period_end: Optional[str] = None
    issues: Tuple[FilingFactIssue, ...] = ()

    def as_dict(self) -> Dict[str, Any]:
        return {
            "code": self.code.value,
            "detail": self.detail,
            "concept": self.concept,
            "unit": self.unit,
            "accession_number": self.accession_number,
            "period_end": self.period_end,
            "issues": [{"code": i.code.value, "detail": i.detail, "field_name": i.field_name}
                       for i in self.issues],
        }


# ---------------------------------------------------------------------------
# Form classification
# ---------------------------------------------------------------------------
#: Non-amending forms that carry primary financial statements. Anything not in a
#: known set is UNKNOWN and is refused rather than assumed original.
_ORIGINAL_FORMS = frozenset({
    "10-K", "10-Q", "10-KT", "10-QT", "20-F", "40-F", "8-K", "6-K",
    "S-1", "S-3", "S-4", "S-11", "DEF 14A", "424B4", "424B5",
})


def classify_form(form: Any) -> AmendmentRole:
    """Classify a form as ORIGINAL / AMENDMENT / UNKNOWN.

    An amending form ends in ``/A`` (e.g. ``10-K/A``). We never infer original
    from an unrecognised form.
    """
    if _blank(form) or not isinstance(form, str):
        return AmendmentRole.UNKNOWN
    f = form.strip().upper()
    if f.endswith("/A"):
        return AmendmentRole.AMENDMENT
    if f in _ORIGINAL_FORMS:
        return AmendmentRole.ORIGINAL
    # Forms that are neither known originals nor explicit amendments cannot be
    # classified. Refuse rather than guess.
    return AmendmentRole.UNKNOWN


# ---------------------------------------------------------------------------
# Companyfacts extraction
# ---------------------------------------------------------------------------
#: Required provenance keys inside a single fact entry. ``accn``, ``form``,
#: ``filed`` and ``end`` are what make the fact filing-dated. ``val`` is the value.
_REQUIRED_FACT_KEYS = ("accn", "form", "filed", "end", "val")


def extract_facts(
    payload: Any,
    *,
    source_evidence_id: str,
    source_sha256: str,
    expected_cik: Optional[str] = None,
    policy: FilingAvailabilityPolicy = FilingAvailabilityPolicy.CONSERVATIVE_NEXT_UTC_DAY,
) -> FilingFactExtraction:
    """Extract filing-dated facts from a SEC ``companyfacts`` JSON payload.

    The payload is the documented ``https://data.sec.gov/api/xbrl/companyfacts``
    shape::

        {"cik": 320193, "entityName": "...",
         "facts": {"us-gaap": {"Revenues": {"units": {"USD": [
             {"accn": "0000320193-23-000106", "fy": 2023, "fp": "FY",
              "form": "10-K", "filed": "2023-11-03", "start": "2022-09-25",
              "end": "2023-09-30", "val": 383285000000, "frame": "CY2023"}]}}}}}

    Fail-closed rules:

    * A payload that is not a mapping, or has no ``facts`` mapping, yields an
      extraction with a refusal (never a silent empty success).
    * Each fact entry is validated independently. A fact missing any required
      provenance key, or with an invalid date/accession/value, is *refused* and
      recorded — it is never fabricated or defaulted.
    * ``expected_cik`` (when supplied) must match the payload ``cik``; a mismatch
      is refused, so facts from one issuer cannot be mis-attributed to another.
    """
    refusals: List[FilingFactRefusal] = []
    observations: List[FilingFactObservation] = []

    if not isinstance(payload, Mapping):
        refusals.append(FilingFactRefusal(
            FilingFactReasonCode.SOURCE_EVIDENCE_MISSING,
            f"payload is {type(payload).__name__}, not a mapping"))
        return FilingFactExtraction(cik="", observations=(), refusals=tuple(refusals))

    raw_cik = payload.get("cik")
    cik_norm = _normalise_cik(raw_cik)
    if cik_norm is None:
        refusals.append(FilingFactRefusal(
            FilingFactReasonCode.CIK_INVALID, f"payload cik={raw_cik!r} is not a valid CIK"))
        return FilingFactExtraction(cik="", observations=(), refusals=tuple(refusals))
    if expected_cik is not None:
        exp = _normalise_cik(expected_cik)
        if exp is None or exp != cik_norm:
            refusals.append(FilingFactRefusal(
                FilingFactReasonCode.CIK_INVALID,
                f"payload cik={cik_norm} does not match expected cik={expected_cik!r}"))
            return FilingFactExtraction(cik=cik_norm, observations=(), refusals=tuple(refusals))

    facts = payload.get("facts")
    if not isinstance(facts, Mapping) or not facts:
        refusals.append(FilingFactRefusal(
            FilingFactReasonCode.CONCEPT_MISSING, "payload has no non-empty 'facts' mapping"))
        return FilingFactExtraction(cik=cik_norm, observations=(), refusals=tuple(refusals))

    for taxonomy, concepts in facts.items():
        if not isinstance(concepts, Mapping):
            refusals.append(FilingFactRefusal(
                FilingFactReasonCode.CONCEPT_MISSING,
                f"taxonomy {taxonomy!r} is not a mapping"))
            continue
        for concept, concept_obj in concepts.items():
            if not isinstance(concept_obj, Mapping):
                refusals.append(FilingFactRefusal(
                    FilingFactReasonCode.CONCEPT_MISSING,
                    f"concept {concept!r} is not a mapping", concept=str(concept)))
                continue
            units = concept_obj.get("units")
            if not isinstance(units, Mapping) or not units:
                refusals.append(FilingFactRefusal(
                    FilingFactReasonCode.UNIT_MISSING,
                    f"concept {concept!r} has no 'units' mapping", concept=str(concept)))
                continue
            for unit, entries in units.items():
                if not isinstance(entries, Sequence) or isinstance(entries, (str, bytes)):
                    refusals.append(FilingFactRefusal(
                        FilingFactReasonCode.VALUE_MISSING,
                        f"unit {unit!r} entries is not a list", concept=str(concept), unit=str(unit)))
                    continue
                for idx, entry in enumerate(entries):
                    obs, refusal = _extract_one(
                        entry, cik=cik_norm, taxonomy=str(taxonomy), concept=str(concept),
                        unit=str(unit), source_evidence_id=source_evidence_id,
                        source_sha256=source_sha256, policy=policy, index=idx)
                    if obs is not None:
                        observations.append(obs)
                    if refusal is not None:
                        refusals.append(refusal)

    return FilingFactExtraction(cik=cik_norm, observations=tuple(observations), refusals=tuple(refusals))


def _extract_one(
    entry: Any, *, cik: str, taxonomy: str, concept: str, unit: str,
    source_evidence_id: str, source_sha256: str, policy: FilingAvailabilityPolicy, index: int,
) -> Tuple[Optional[FilingFactObservation], Optional[FilingFactRefusal]]:
    """Validate and convert one fact entry. Returns (obs|None, refusal|None)."""
    if not isinstance(entry, Mapping):
        return None, FilingFactRefusal(
            FilingFactReasonCode.VALUE_MISSING,
            f"fact entry #{index} is {type(entry).__name__}, not a mapping",
            concept=concept, unit=unit)

    missing = [k for k in _REQUIRED_FACT_KEYS if k not in entry]
    if missing:
        # Name the most specific missing field so the reason code is actionable.
        _MISSING_CODE = {
            "accn": FilingFactReasonCode.ACCESSION_MISSING,
            "form": FilingFactReasonCode.FORM_MISSING,
            "filed": FilingFactReasonCode.FILING_DATE_MISSING,
            "end": FilingFactReasonCode.PERIOD_END_MISSING,
            "val": FilingFactReasonCode.VALUE_MISSING,
        }
        code = _MISSING_CODE[missing[0]]
        return None, FilingFactRefusal(
            code, f"fact entry #{index} missing required key(s): {', '.join(missing)}",
            concept=concept, unit=unit,
            accession_number=_str_or_none(entry.get("accn")))

    filed = _parse_date(entry.get("filed"))
    period_end = _parse_date(entry.get("end"))
    period_start = _parse_date(entry.get("start")) if entry.get("start") is not None else None

    # Parse failure must be distinguished from absence so the reason code is right.
    if entry.get("filed") is not None and filed is None:
        return None, FilingFactRefusal(
            FilingFactReasonCode.FILING_DATE_INVALID,
            f"filed={entry.get('filed')!r} is not a valid ISO date",
            concept=concept, unit=unit, accession_number=_str_or_none(entry.get("accn")))
    if entry.get("end") is not None and period_end is None:
        return None, FilingFactRefusal(
            FilingFactReasonCode.PERIOD_END_INVALID,
            f"end={entry.get('end')!r} is not a valid ISO date",
            concept=concept, unit=unit, accession_number=_str_or_none(entry.get("accn")))

    value = entry.get("val")
    value_issue = _value_issue(value)
    if value_issue is not None:
        return None, FilingFactRefusal(
            value_issue.code,
            f"val={value!r}: {value_issue.detail}",
            concept=concept, unit=unit, accession_number=_str_or_none(entry.get("accn")))
    value_f = float(value)

    fy = entry.get("fy")
    fiscal_year = int(fy) if isinstance(fy, numbers.Integral) and not isinstance(fy, bool) else None
    fp = entry.get("fp")
    fiscal_period = fp if isinstance(fp, str) and fp.strip() else None
    frame = entry.get("frame")
    frame_v = frame if isinstance(frame, str) and frame.strip() else None

    prov = SecProvenance(
        cik=cik,
        accession_number=_str_or_none(entry.get("accn")) or "",
        form=_str_or_none(entry.get("form")) or "",
        filed=filed if filed is not None else None,  # type: ignore[arg-type]
        period_end=period_end if period_end is not None else None,  # type: ignore[arg-type]
        concept=concept,
        unit=unit,
        source_evidence_id=source_evidence_id,
        source_sha256=source_sha256,
        taxonomy=taxonomy,
        fiscal_year=fiscal_year,
        fiscal_period=fiscal_period,
        period_start=period_start,
        frame=frame_v,
    )

    # Compute availability from the *filing* date, never the period end.
    availability = availability_for(prov.filed, policy=policy) if _is_date(prov.filed) else None

    # A valid filing date that cannot be mapped to a conservative availability
    # instant (e.g. tz database unavailable) is refused explicitly — never
    # downgraded to a guessed instant or to a generic "missing" code.
    if _is_date(prov.filed) and availability is None:
        return None, FilingFactRefusal(
            FilingFactReasonCode.AVAILABILITY_UNRESOLVABLE,
            f"conservative availability could not be established for filed={_iso(prov.filed)}",
            concept=concept, unit=unit,
            accession_number=prov.accession_number or None,
            period_end=_iso(prov.period_end) if _is_date(prov.period_end) else None)

    obs = FilingFactObservation(provenance=prov, value=value_f, availability=availability,
                                availability_policy=policy)

    issues = obs.issues()
    if issues:
        # Choose the first (most specific) issue code as the refusal code.
        primary = issues[0]
        return None, FilingFactRefusal(
            primary.code, primary.detail,
            concept=concept, unit=unit,
            accession_number=prov.accession_number or None,
            period_end=_iso(prov.period_end) if _is_date(prov.period_end) else None,
            issues=issues)

    return obs, None


# ---------------------------------------------------------------------------
# Conflict / amendment resolution (fail-closed)
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class ResolvedFact:
    """Outcome of resolving the observations for one (concept, unit, period).

    Exactly one of the following holds:

    * ``observation`` is set and ``issues`` is empty — a single, unambiguous,
      admissible fact.
    * ``observation`` is None and ``issues`` is non-empty — the fact could not be
      established (conflict / ambiguity / duplicate). The caller must refuse.

    ``candidates`` always carries every observation considered, so nothing is
    silently dropped.
    """

    concept: str
    unit: str
    period_end: date
    observation: Optional[FilingFactObservation] = None
    issues: Tuple[FilingFactIssue, ...] = ()
    candidates: Tuple[FilingFactObservation, ...] = ()

    @property
    def ok(self) -> bool:
        return self.observation is not None and not self.issues

    def codes(self) -> Tuple[str, ...]:
        return tuple(i.code.value for i in self.issues)


def resolve_observations(
    observations: Sequence[FilingFactObservation],
) -> Tuple[ResolvedFact, ...]:
    """Group observations by (concept, unit, period_end) and resolve each group.

    Resolution is deliberately conservative and **never** picks a winner when the
    evidence does not force one:

    * **Duplicate accession, identical value** — the same filing reported the same
      number twice. This is a duplicate observation, not a conflict; it collapses
      to one admissible fact (``MULTIPLE_OBSERVATIONS`` is *not* raised when the
      accession and value agree, because it is the same event).
    * **Duplicate accession, differing value** — the same accession cannot hold
      two values for the same concept/period. This is a data defect:
      ``DUPLICATE_ACCESSION_CONFLICT``; refuse.
    * **Different accessions, differing values** — a genuine conflict
      (e.g. original vs amendment, or two filings): ``CONFLICTING_FILINGS``;
      refuse. We do not prefer the later filing; that would be look-ahead.
    * **Different accessions, same value** — still multiple observations; we keep
      both as candidates and surface ``MULTIPLE_OBSERVATIONS`` because which
      filing "owns" the number is ambiguous. (A single value from two filings is
      not a licence to pick one silently.)

    Only an *amendment-aware* caller (M4) may choose to treat an amended value as
    superseding for cutoffs at/after the amendment's own availability; that policy
    decision is intentionally not made here.
    """
    groups: Dict[Tuple[str, str, date], List[FilingFactObservation]] = {}
    order: List[Tuple[str, str, date]] = []
    for obs in observations:
        key = (obs.concept, obs.unit, obs.period_end)
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append(obs)

    results: List[ResolvedFact] = []
    for key in order:
        concept, unit, period_end = key
        group = groups[key]
        results.append(_resolve_group(concept, unit, period_end, group))
    return tuple(results)


def _resolve_group(concept: str, unit: str, period_end: date,
                   group: List[FilingFactObservation]) -> ResolvedFact:
    candidates = tuple(group)

    # Any inadmissible observation poisons the group: we cannot use a fact when a
    # sibling for the same concept/period is malformed.
    bad = [o for o in group if not o.ok]
    if bad:
        issues: List[FilingFactIssue] = []
        for o in bad:
            issues.extend(o.issues())
        return ResolvedFact(concept=concept, unit=unit, period_end=period_end,
                            observation=None, issues=tuple(issues), candidates=candidates)

    # Distinct accessions and distinct values within the group.
    by_accession: Dict[str, List[FilingFactObservation]] = {}
    for o in group:
        by_accession.setdefault(o.accession_number, []).append(o)

    # Same accession, differing values -> duplicate-accession conflict.
    for accn, objs in by_accession.items():
        values = {round(float(o.value), 10) for o in objs}
        if len(values) > 1:
            return ResolvedFact(
                concept=concept, unit=unit, period_end=period_end, observation=None,
                issues=(FilingFactIssue(
                    FilingFactReasonCode.DUPLICATE_ACCESSION_CONFLICT,
                    f"accession {accn} reports {sorted(values)} for the same concept/period",
                    "accession_number"),),
                candidates=candidates)

    # Collapse identical duplicates (same accession, same value) to one.
    deduped: List[FilingFactObservation] = []
    seen: set = set()
    for o in group:
        sig = (o.accession_number, round(float(o.value), 10))
        if sig in seen:
            continue
        seen.add(sig)
        deduped.append(o)

    if len(deduped) == 1:
        return ResolvedFact(concept=concept, unit=unit, period_end=period_end,
                            observation=deduped[0], issues=(), candidates=candidates)

    # More than one distinct (accession, value). Are the values all equal?
    distinct_values = {round(float(o.value), 10) for o in deduped}
    if len(distinct_values) > 1:
        return ResolvedFact(
            concept=concept, unit=unit, period_end=period_end, observation=None,
            issues=(FilingFactIssue(
                FilingFactReasonCode.CONFLICTING_FILINGS,
                f"{len(deduped)} filings report different values {sorted(distinct_values)} "
                f"for the same concept/period", "value"),),
            candidates=candidates)

    # Same value, different filings: ambiguous ownership, do not pick.
    return ResolvedFact(
        concept=concept, unit=unit, period_end=period_end, observation=None,
        issues=(FilingFactIssue(
            FilingFactReasonCode.MULTIPLE_OBSERVATIONS,
            f"{len(deduped)} distinct filings report the same value; owning filing is ambiguous",
            "accession_number"),),
        candidates=candidates)


# ---------------------------------------------------------------------------
# Eligibility — is a fact knowable at a given cutoff?
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class EligibilityResult:
    """Whether a single observation may be used at ``information_cutoff``."""

    eligible: bool
    issues: Tuple[FilingFactIssue, ...] = ()
    availability: Optional[datetime] = None

    def codes(self) -> Tuple[str, ...]:
        return tuple(i.code.value for i in self.issues)


def check_eligibility(
    observation: FilingFactObservation,
    information_cutoff: Optional[datetime],
) -> EligibilityResult:
    """Return whether ``observation`` was public at ``information_cutoff``.

    Fail-closed invariants:

    * The observation must itself be admissible (provenance/value/temporal). A
      malformed observation is never eligible.
    * ``information_cutoff`` must be present and timezone-aware; a naive or
      missing cutoff cannot verify the invariant and is refused.
    * ``availability`` must be present, timezone-aware, and *not earlier than the
      conservative filing-derived floor* — a caller-supplied aware timestamp is not
      trusted merely because it has a tz. If missing/inconsistent/unresolvable,
      refuse (see ``FilingFactObservation.issues``).
    * ``availability <= information_cutoff`` is required. Otherwise
      ``FUTURE_INFORMATION``.

    ``retrieved_at`` is intentionally never compared here: retrieval happens
    today for any historical cutoff, so it is provenance, not knowability.
    """
    # ``observation.issues()`` is the single authoritative validator: it already
    # enforces availability present + timezone-aware + consistent-with-filing
    # (AVAILABILITY_MISSING / NAIVE_TIMESTAMP / AVAILABILITY_BEFORE_FILING /
    # AVAILABILITY_UNRESOLVABLE / AVAILABILITY_POLICY_INVALID). We must not trust a
    # caller-supplied availability here merely because it has a tz.
    issues: List[FilingFactIssue] = list(observation.issues())

    if information_cutoff is None:
        issues.append(FilingFactIssue(FilingFactReasonCode.UNKNOWN_PUBLICATION_TIME,
                                      "information_cutoff is unknown; invariant unverifiable",
                                      "information_cutoff"))
    elif not _is_aware(information_cutoff):
        issues.append(FilingFactIssue(FilingFactReasonCode.NAIVE_TIMESTAMP,
                                      "information_cutoff has no timezone", "information_cutoff"))

    avail = observation.availability
    if (avail is not None and _is_aware(avail)
            and information_cutoff is not None and _is_aware(information_cutoff)):
        if avail > information_cutoff:
            issues.append(FilingFactIssue(FilingFactReasonCode.FUTURE_INFORMATION,
                                          "availability is after the information cutoff",
                                          "availability"))

    return EligibilityResult(eligible=not issues, issues=tuple(issues), availability=avail)


@dataclass(frozen=True)
class EligibleFact:
    """An observation together with its eligibility verdict at a cutoff."""

    observation: FilingFactObservation
    result: EligibilityResult


def eligible_observations(
    observations: Sequence[FilingFactObservation],
    information_cutoff: Optional[datetime],
) -> Tuple[EligibleFact, ...]:
    """Classify each observation as eligible / not at ``information_cutoff``.

    This is the set-level expression of "a fact cannot be used before its filing
    became public". It never substitutes a later filing for an earlier one and
    never back-fills availability from the period end: every observation is judged
    on its own filing-derived availability.

    A fact filed after the cutoff is ineligible with ``FUTURE_INFORMATION``. If an
    earlier original is eligible and a later amendment is not, both facts are
    returned with their own verdicts — the amendment is *not* leaked into the
    earlier window. Choosing among multiple eligible facts is left to
    :func:`resolve_observations`; this function only classifies.
    """
    return tuple(EligibleFact(obs, check_eligibility(obs, information_cutoff)) for obs in observations)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _edgar_tz():
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(_EDGAR_TZ_NAME)
    except Exception:  # pragma: no cover - tz data missing
        return None


def _normalise_policy(policy: Any) -> Optional[FilingAvailabilityPolicy]:
    """Coerce ``policy`` to a known :class:`FilingAvailabilityPolicy`, or ``None``.

    ``None`` means the policy is not a recognised value (unknown string, an
    arbitrary object, etc.) and must be refused. A ``FilingAvailabilityPolicy``
    instance passes through; a plain string equal to a member's value is coerced
    (dataclasses do not enforce types, so a caller may pass the raw string). We
    never raise here — validation must fail closed, not throw.
    """
    if isinstance(policy, FilingAvailabilityPolicy):
        return policy
    if isinstance(policy, str):
        try:
            return FilingAvailabilityPolicy(policy)
        except ValueError:
            return None
    return None


def _availability_issue(observation: "FilingFactObservation") -> Optional[FilingFactIssue]:
    """The single authoritative availability guard for an observation.

    Enforces, in order (all fail closed):

    1. ``availability_policy`` is a recognised policy (else ``AVAILABILITY_POLICY_INVALID``).
    2. ``availability`` is present (else ``AVAILABILITY_MISSING``).
    3. ``availability`` is timezone-aware (else ``NAIVE_TIMESTAMP``).
    4. ``availability`` is not earlier than the earliest defensible instant implied
       by ``provenance.filed`` under the canonical policy
       (else ``AVAILABILITY_BEFORE_FILING``). A *later* instant is allowed (the
       conservative bound is a floor, not an exact value), so a caller may supply
       a more precise, later availability.

    Crucially this does not trust a caller-provided ``availability`` merely because
    it is timezone-aware: a forged early instant is rejected. When the floor itself
    cannot be computed (e.g. tz database unavailable) the observation is refused
    (``AVAILABILITY_UNRESOLVABLE``) rather than accepted.
    """
    policy = _normalise_policy(observation.availability_policy)
    if policy is None:
        return FilingFactIssue(
            FilingFactReasonCode.AVAILABILITY_POLICY_INVALID,
            f"availability_policy={observation.availability_policy!r} is not a recognised policy",
            "availability_policy")

    avail = observation.availability
    if avail is None:
        return FilingFactIssue(FilingFactReasonCode.AVAILABILITY_MISSING,
                               "availability is missing; fact cannot be proven public",
                               "availability")
    if not _is_aware(avail):
        return FilingFactIssue(FilingFactReasonCode.NAIVE_TIMESTAMP,
                               "availability is not timezone-aware", "availability")

    filed = observation.provenance.filed
    if not _is_date(filed):
        # Provenance issues already report a missing/invalid filing date; without a
        # defensible floor the availability cannot be verified. Refuse explicitly.
        return FilingFactIssue(FilingFactReasonCode.AVAILABILITY_UNRESOLVABLE,
                               "filed is missing/invalid; availability floor unverifiable",
                               "availability")

    floor = availability_for(filed, policy=policy)
    if floor is None:
        return FilingFactIssue(FilingFactReasonCode.AVAILABILITY_UNRESOLVABLE,
                               "conservative availability floor could not be established",
                               "availability")
    if avail < floor:
        return FilingFactIssue(
            FilingFactReasonCode.AVAILABILITY_BEFORE_FILING,
            f"availability {avail.isoformat()} precedes the earliest defensible "
            f"instant {floor.isoformat()} implied by filed={filed.isoformat()}",
            "availability")
    return None


def _value_issue(value: Any) -> Optional[FilingFactIssue]:
    """The single authoritative value guard, shared by extraction and observation.

    A value must be a finite real number. ``bool`` is rejected even though it is an
    ``int`` subclass (``True``/``False`` are not financial quantities). ``NaN`` and
    ``±inf`` are rejected. Returning one :class:`FilingFactIssue` (or ``None``)
    keeps the two call sites from drifting into an equivalent-mutant pair.
    """
    if isinstance(value, bool) or not isinstance(value, numbers.Real):
        return FilingFactIssue(FilingFactReasonCode.VALUE_MISSING,
                               "value is missing or not numeric", "value")
    try:
        f = float(value)
    except (TypeError, ValueError):  # pragma: no cover - defensive
        return FilingFactIssue(FilingFactReasonCode.VALUE_MISSING,
                               "value is not convertible to float", "value")
    if f != f or f in (float("inf"), float("-inf")):
        return FilingFactIssue(FilingFactReasonCode.VALUE_NON_FINITE,
                               "value is not finite", "value")
    return None


def _is_cik(x: Any) -> bool:
    if not isinstance(x, str):
        return False
    s = x.strip()
    if s.upper().startswith("CIK"):
        s = s[3:]
    return s.isdigit() and 1 <= len(s) <= 10


def _normalise_cik(x: Any) -> Optional[str]:
    """Normalise a CIK (int or str, optional ``CIK`` prefix) to 10 zero-padded digits."""
    if x is None or isinstance(x, bool):
        return None
    if isinstance(x, numbers.Integral):
        n = int(x)
        if n <= 0:
            return None
        return f"{n:010d}"
    if isinstance(x, str):
        s = x.strip()
        if s.upper().startswith("CIK"):
            s = s[3:]
        if not s.isdigit():
            return None
        n = int(s)
        if n <= 0:
            return None
        return f"{n:010d}"
    return None


def _is_accession(x: Any) -> bool:
    return isinstance(x, str) and bool(_ACCN_RE.match(x))


def _is_sha256(x: Any) -> bool:
    if not isinstance(x, str) or len(x) != 64:
        return False
    return all(c in "0123456789abcdef" for c in x)


def _is_date(x: Any) -> bool:
    return isinstance(x, date) and not isinstance(x, datetime)


def _is_aware(dt: Any) -> bool:
    return isinstance(dt, datetime) and dt.tzinfo is not None and dt.tzinfo.utcoffset(dt) is not None


def _blank(s: Any) -> bool:
    return s is None or not str(s).strip()


def _str_or_none(x: Any) -> Optional[str]:
    if x is None:
        return None
    if isinstance(x, str):
        return x.strip() or None
    return str(x)


def _parse_date(x: Any) -> Optional[date]:
    """Parse a SEC ISO date (``YYYY-MM-DD``). Returns None on anything else.

    A ``datetime`` is rejected (a filing is a date, not an instant) so a caller
    cannot smuggle an intraday time through the date field.
    """
    if isinstance(x, date) and not isinstance(x, datetime):
        return x
    if isinstance(x, datetime):
        return None
    if not isinstance(x, str):
        return None
    s = x.strip()
    if len(s) != 10:
        return None
    try:
        return date.fromisoformat(s)
    except ValueError:
        return None


def _iso(d: Any) -> Optional[str]:
    if isinstance(d, date) and not isinstance(d, datetime):
        return d.isoformat()
    return None


def _canonical_hash(obj: Any) -> str:
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    ).hexdigest()


__all__ = [
    "OBSERVATION_SCHEMA_VERSION",
    "AmendmentRole",
    "EligibleFact",
    "EligibilityResult",
    "FilingAvailabilityPolicy",
    "FilingFactExtraction",
    "FilingFactIssue",
    "FilingFactObservation",
    "FilingFactReasonCode",
    "FilingFactRefusal",
    "ResolvedFact",
    "SecProvenance",
    "availability_for",
    "check_eligibility",
    "classify_form",
    "eligible_observations",
    "extract_facts",
    "resolve_observations",
]
