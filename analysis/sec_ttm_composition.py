"""T246 — isolated, fail-closed SEC TTM composer.

One composition method only::

    TTM = current_fiscal_YTD + prior_fiscal_year - prior_comparable_YTD

This module is a **pure, deterministic** computation over already-extracted
:class:`data.filing_facts.FilingFactObservation` values. It performs **no** I/O,
reads no environment or clock, and holds no mutable global state.

It is deliberately *not* wired into any production caller. It grants no
qualification, signer, attestation or SOLVED authority, and it makes no claim
that the SEC filing identity was independently bound to Submissions: accession /
form / filed are validated for internal consistency only (see
:class:`TtmRefusalCode`). A source digest proves identity, never SEC origin.

Design rules (all fail closed):

* Only ``AmendmentRole.ORIGINAL`` constituents are accepted.
* Only consolidated (un-dimensioned) duration facts are accepted.
* The prior fiscal year must be a complete annual duration (10-K/20-F, 300-400
  days). The current YTD must start exactly one day after the prior FY end. The
  prior comparable YTD must start exactly at the prior FY start, end exactly one
  calendar year before the current YTD end (Feb-29 safe ``_shift_year``), and end
  strictly before the prior FY end. The current and prior YTD duration lengths
  must be exactly equal (no tolerance). A candidate triple that satisfies the
  start/end alignment but has unequal YTD durations is refused, never silently
  skipped in favour of another candidate.
* If more than one distinct complete (current_ytd, prior_fy, prior_ytd) triple
  is viable, the composition is refused as ambiguous. Candidate selection never
  depends on input order; a single exact duplicate collapses and does not create
  ambiguity.
* Eligibility is decided before financial integrity. An observation whose
  availability is a valid timezone-aware datetime strictly after ``cutoff`` is
  excluded without inspecting its financial content. Availability that is
  missing, naive, malformed or not safely comparable is unknown: the observation
  is still integrity-validated and then excluded. Unknown availability never
  bypasses validation and is never treated as post-cutoff.
* Distinct accessions describing the same period are refused (ambiguous), even
  when their values are identical; conflicting values are refused.
* The output value is recomputed from the retained constituents — a
  caller-supplied precomputed value is never trusted.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
import hashlib
import json
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from enum import Enum
from typing import Any, Optional

from analysis.metric_reconciliation import ALLOWED_SEC_CONCEPTS, CanonicalMetric
from data.filing_facts import AmendmentRole, FilingFactObservation

#: Annual filing form prefixes (mirror ``analysis.sec_evidence_ingestion``).
_ANNUAL_FORM_PREFIXES: tuple[str, ...] = ("10-K", "20-F")
#: Annual duration bounds in days (mirror ``analysis.sec_evidence_ingestion``).
_MIN_ANNUAL_DAYS = 300
_MAX_ANNUAL_DAYS = 400

#: The single supported composition method.
METHOD_YTD_PLUS_PRIOR_FY_MINUS_PRIOR_YTD = "YTD_PLUS_PRIOR_FY_MINUS_PRIOR_YTD"


class TtmCompositionStatus(str, Enum):
    """Explicit success/failure discriminator (never inferred from a field)."""

    COMPOSED = "COMPOSED"
    REFUSED = "REFUSED"


class TtmRefusalCode(str, Enum):
    """Stable refusal codes (one per failed invariant)."""

    CUTOFF_INVALID = "CUTOFF_INVALID"
    OBSERVATION_INVALID = "OBSERVATION_INVALID"
    BOOLEAN_VALUE = "BOOLEAN_VALUE"
    NON_FINITE_VALUE = "NON_FINITE_VALUE"
    INSTANT_OBSERVATION = "INSTANT_OBSERVATION"
    MALFORMED_DURATION = "MALFORMED_DURATION"
    UNIT_MISMATCH = "UNIT_MISMATCH"
    METRIC_MISMATCH = "METRIC_MISMATCH"
    CONCEPT_MISMATCH = "CONCEPT_MISMATCH"
    CIK_MISMATCH = "CIK_MISMATCH"
    DIMENSIONS_UNSUPPORTED = "DIMENSIONS_UNSUPPORTED"
    AMENDMENT_NOT_ORIGINAL = "AMENDMENT_NOT_ORIGINAL"
    AMENDMENT_UNKNOWN = "AMENDMENT_UNKNOWN"
    NOT_AVAILABLE_AT_CUTOFF = "NOT_AVAILABLE_AT_CUTOFF"
    MISSING_CURRENT_YTD = "MISSING_CURRENT_YTD"
    MISSING_PRIOR_FY = "MISSING_PRIOR_FY"
    MISSING_PRIOR_YTD = "MISSING_PRIOR_YTD"
    AMBIGUOUS_DUPLICATE = "AMBIGUOUS_DUPLICATE"
    AMBIGUOUS_CANDIDATE = "AMBIGUOUS_CANDIDATE"
    CONFLICTING_VALUES = "CONFLICTING_VALUES"
    PRIOR_FY_NOT_ANNUAL = "PRIOR_FY_NOT_ANNUAL"
    FISCAL_ALIGNMENT_FAILED = "FISCAL_ALIGNMENT_FAILED"
    FISCAL_PROGRESSION_PROOF_REJECTED = "FISCAL_PROGRESSION_PROOF_REJECTED"
    NON_POSITIVE_WINDOW = "NON_POSITIVE_WINDOW"
    UNSUPPORTED_METHOD = "UNSUPPORTED_METHOD"


@dataclass(frozen=True)
class TtmRefusal:
    code: TtmRefusalCode
    detail: str


FISCAL_PROOF_SCHEMA_VERSION = 2


def _proof_iso(value):
    return value.isoformat() if hasattr(value, "isoformat") else (str(value) if value is not None else "")


def fiscal_proof_payload(proof: "FiscalProgressionProof") -> dict:
    obs = proof.prior_original_observation
    prov = obs.provenance
    return {
        "schema_version": int(proof.schema_version),
        "prior_fy_start": _proof_iso(proof.prior_fy_start),
        "prior_fy_end": _proof_iso(proof.prior_fy_end),
        "current_ytd_start": _proof_iso(proof.current_ytd_start),
        "current_ytd_end": _proof_iso(proof.current_ytd_end),
        "prior_ytd_start": _proof_iso(proof.prior_ytd_start),
        "prior_ytd_end": _proof_iso(proof.prior_ytd_end),
        "prior_fiscal_year": proof.prior_fiscal_year,
        "current_fiscal_year": proof.current_fiscal_year,
        "fiscal_period": proof.fiscal_period,
        "evidence": list(proof.evidence),
        "prior_original_observation": {
            "cik": str(prov.cik), "accession": str(prov.accession_number),
            "form": str(prov.form), "filed": _proof_iso(prov.filed),
            "period_start": _proof_iso(prov.period_start),
            "period_end": _proof_iso(prov.period_end),
            "concept": str(prov.concept), "unit": str(prov.unit),
            "taxonomy": str(prov.taxonomy or ""),
            "dimensions": [list(x) for x in (prov.dimensions or ())],
            "source_sha256": str(prov.source_sha256),
            "fiscal_year": prov.fiscal_year, "fiscal_period": prov.fiscal_period,
            "value": float(obs.value),
        },
    }


def fiscal_proof_digest(proof: "FiscalProgressionProof | None") -> str:
    if proof is None:
        return ""
    blob = json.dumps(fiscal_proof_payload(proof), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class FiscalProgressionProof:
    """Evidence that two YTD windows represent the same fiscal progression.

    This proof is required only when the prior YTD endpoint differs from the
    strict calendar-year-shifted endpoint. It must be constructed from an
    independent own-filing observation for the prior YTD period; the current
    filing's comparative observation cannot prove the prior period's FY/FP
    identity by itself.

    Input-authenticity boundary (explicit, by design): this proof establishes
    *internal fiscal-progression consistency among the supplied observations*.
    It does NOT independently prove SEC-origin authenticity, accession-to-filing
    document authenticity, that an observation actually appeared in an SEC
    submission, cryptographic integrity of the source filing, or independent
    verification of the original filing's FY/FP labels. ``source_sha256`` alone
    is a content digest, not proof of SEC origin. A fabricated but internally
    self-consistent observation may therefore satisfy the isolated helper's
    public API; callers must not treat a proof as an authenticity assertion.

    Own-filing scope (O-7, explicitly narrowed): ``prior_original_observation``
    is a *claim carried inside the Company Facts payload*, not an independently
    acquired artifact. The production acquisition path fetches the Submissions
    document, the filing index, the primary document and the XBRL instance for
    the FY and current accessions only; it does **not** fetch the prior original
    filing named here, and nothing in this repository binds that accession to
    bytes it retrieved itself. Consequently a valid proof means "the Company
    Facts payload contains a self-consistent own-filing observation for the prior
    YTD period", never "the prior filing was independently retrieved and
    authenticated". A signed proof digest is a MAC over this claim; it is not
    source authentication.
    """

    prior_fy_start: date
    prior_fy_end: date
    current_ytd_start: date
    current_ytd_end: date
    prior_ytd_start: date
    prior_ytd_end: date
    prior_fiscal_year: int
    current_fiscal_year: int
    fiscal_period: str
    prior_original_observation: FilingFactObservation
    evidence: tuple[str, ...] = ()
    schema_version: int = FISCAL_PROOF_SCHEMA_VERSION

    @property
    def canonical_digest(self) -> str:
        return fiscal_proof_digest(self)


@dataclass(frozen=True)
class TtmConstituent:
    """One retained constituent observation (immutable audit record)."""

    role: str  # "current_ytd" | "prior_fy" | "prior_ytd"
    accession_number: str
    form: str
    filed: date
    period_start: date
    period_end: date
    value: float
    unit: str
    cik: str
    source_sha256: str
    availability: datetime | None
    # T306: identity retained from the authoritative composition observation.
    # Defaults keep older serialized/constructed records readable, but the
    # production fact verifier requires them to be populated.
    concept: str = ""
    taxonomy: str | None = None
    dimensions: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class TtmComposition:
    """A composed TTM result (immutable; no qualification authority)."""

    metric: CanonicalMetric
    value: float
    unit: str
    currency: str | None
    ttm_start: date
    ttm_end: date
    method: str
    constituents: tuple[TtmConstituent, ...]
    cutoff: datetime
    alignment_evidence: tuple[str, ...] = ()
    fiscal_progression_proof: FiscalProgressionProof | None = None
    # T306: authoritative metric identity from the composed observation.
    # The verifier compares every selected observation and constituent against
    # these fields so mutating only selected/requested metadata cannot change
    # the economic meaning of the TTM.
    concept: str = ""
    taxonomy: str | None = None
    dimensions: tuple[tuple[str, str], ...] = ()

    def recompute(self) -> float:
        """Independently recompute the value from the retained constituents.

        Constituents are ordered current_ytd, prior_fy, prior_ytd.
        """
        by_role = {c.role: c for c in self.constituents}
        return (
            by_role["current_ytd"].value
            + by_role["prior_fy"].value
            - by_role["prior_ytd"].value
        )


@dataclass(frozen=True)
class TtmCompositionResult:
    status: TtmCompositionStatus
    composition: TtmComposition | None = None
    refusal: TtmRefusal | None = None

    @property
    def ok(self) -> bool:
        return self.status is TtmCompositionStatus.COMPOSED


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def _is_aware(value: Any) -> bool:
    return (
        isinstance(value, datetime)
        and value.tzinfo is not None
        and value.tzinfo.utcoffset(value) is not None
    )


def _availability_band(obs: Any, cutoff: datetime) -> str:
    """Classify availability as ``post_cutoff``, ``eligible`` or ``unknown``.

    ``post_cutoff`` is returned only when availability is a timezone-aware
    datetime strictly later than ``cutoff``. ``eligible`` is timezone-aware and
    at or before ``cutoff`` (inclusive). Anything else - missing, naive,
    malformed, or not safely comparable - is ``unknown``: the observation is
    still integrity-validated and is never treated as post-cutoff.
    """
    avail = getattr(obs, "availability", None)
    if not isinstance(avail, datetime):
        return "unknown"
    try:
        if avail.tzinfo is None or avail.utcoffset() is None:
            return "unknown"
        if avail > cutoff:
            return "post_cutoff"
        return "eligible"
    except (TypeError, ValueError, OverflowError):
        return "unknown"


def _refuse(code: TtmRefusalCode, detail: str) -> TtmCompositionResult:
    return TtmCompositionResult(
        status=TtmCompositionStatus.REFUSED,
        composition=None,
        refusal=TtmRefusal(code=code, detail=detail),
    )


def _local_name(concept: Any) -> str:
    text = str(concept or "").strip()
    return text.split(":")[-1]


def _concept_key(obs: FilingFactObservation) -> tuple[str, str]:
    prov = obs.provenance
    return (str(getattr(prov, "taxonomy", "") or ""), _local_name(prov.concept))


def _shift_year(d: date, years: int) -> date:
    """Calendar-year shift, Feb-29 safe (falls back to Feb 28 in a non-leap year)."""
    try:
        return d.replace(year=d.year + years)
    except ValueError:
        return d.replace(year=d.year + years, day=28)


def _is_annual_duration(obs: FilingFactObservation) -> bool:
    prov = obs.provenance
    form = str(getattr(prov, "form", "") or "")
    if not form.upper().startswith(_ANNUAL_FORM_PREFIXES):
        return False
    start = getattr(prov, "period_start", None)
    end = getattr(prov, "period_end", None)
    if not isinstance(start, date) or not isinstance(end, date):
        return False
    return _MIN_ANNUAL_DAYS <= (end - start).days <= _MAX_ANNUAL_DAYS


def _identity(obs: FilingFactObservation) -> tuple[Any, ...]:
    """Complete relevant observation identity (for exact-duplicate detection)."""
    prov = obs.provenance
    return (
        prov.cik,
        prov.accession_number,
        _concept_key(obs),
        prov.period_start,
        prov.period_end,
        prov.unit,
        tuple(getattr(prov, "dimensions", ()) or ()),
        float(obs.value),
        prov.source_sha256,
    )


def _currency_from_unit(unit: str) -> str | None:
    """Return the ISO-4217-like currency only when the unit is a bare code.

    ``USD`` -> ``"USD"``; ``USD/shares`` -> ``None`` (a ratio is not a currency).
    This never infers currency from a ticker or company identity.
    """
    text = str(unit or "").strip()
    if len(text) == 3 and text.isalpha() and text.isupper():
        return text
    return None


def _constituent(role: str, obs: FilingFactObservation) -> TtmConstituent:
    prov = obs.provenance
    return TtmConstituent(
        role=role,
        accession_number=prov.accession_number,
        form=prov.form,
        filed=prov.filed,
        period_start=prov.period_start,  # type: ignore[arg-type]
        period_end=prov.period_end,
        value=float(obs.value),
        unit=prov.unit,
        cik=prov.cik,
        source_sha256=prov.source_sha256,
        availability=obs.availability,
        concept=str(prov.concept),
        taxonomy=getattr(prov, "taxonomy", None),
        dimensions=tuple(getattr(prov, "dimensions", ()) or ()),
    )


def _same_fiscal_semantics(a: FilingFactObservation, b: FilingFactObservation) -> bool:
    return (
        str(a.provenance.cik) == str(b.provenance.cik)
        and _concept_key(a) == _concept_key(b)
        and str(a.provenance.unit) == str(b.provenance.unit)
        and tuple(getattr(a.provenance, "dimensions", ()) or ())
        == tuple(getattr(b.provenance, "dimensions", ()) or ())
    )


def _exact_calendar_progression(composition: Any) -> bool:
    """Structural exact-calendar check; no alignment_evidence string trust."""
    try:
        by_role = {c.role: c for c in (composition.constituents or ())}
        cur = by_role["current_ytd"]
        prior = by_role["prior_ytd"]
        return prior.period_end == _shift_year(cur.period_end, -1)
    except Exception:
        return False


def _unwrap_composition(composition: Any) -> Any:
    """Peel ``CompositionWithSelection``/``TtmCompositionResult`` wrappers."""
    seen = 0
    while composition is not None and seen < 3:
        inner = getattr(composition, "composition", None)
        if inner is None:
            break
        composition = inner
        seen += 1
    return composition


def fiscal_progression_state(composition: Any) -> Optional[bool]:
    """Derive fiscal-progression qualification from the composition itself.

    This is the Gate-side derivation of the fiscal qualification dimension. It
    never trusts a caller-supplied boolean or an ``alignment_evidence`` string:

    * ``True``  — a canonical signed proof digest is present, or the structural
      exact-calendar progression holds (actual endpoint dates, positive
      durations, exactly equal current/prior YTD durations, exact one-year
      endpoint shift).
    * ``False`` — the composition carries fiscal structure (dates/proof) but the
      structure is missing, malformed, inconsistent or unsupported.
    * ``None``  — the object carries no fiscal-progression structure at all (a
      lower-level synthetic composition). Callers must not treat ``None`` as
      authorization for production TTM.

    Accepts a bare ``TtmComposition`` or either wrapper level. A malformed or
    arbitrary non-null proof object fails closed (``False``), never raises.
    """
    try:
        return _fiscal_progression_state(composition)
    except Exception:  # noqa: BLE001 - malformed structure is a refusal
        return False


def _fiscal_progression_state(composition: Any) -> Optional[bool]:
    comp = _unwrap_composition(composition)
    if comp is None:
        return None
    proof = getattr(comp, "fiscal_progression_proof", None)
    if proof is not None:
        # A digest alone is never authorization; it must canonicalize.
        return bool(fiscal_proof_digest(proof))
    constituents = tuple(getattr(comp, "constituents", ()) or ())
    if not constituents:
        return None
    by_role: dict[str, Any] = {}
    for constituent in constituents:
        role = getattr(constituent, "role", None)
        if role and role not in by_role:
            by_role[str(role)] = constituent
    cur = by_role.get("current_ytd")
    prior = by_role.get("prior_ytd")
    cur_end = getattr(cur, "period_end", None) if cur is not None else None
    prior_end = getattr(prior, "period_end", None) if prior is not None else None
    if cur_end is None and prior_end is None:
        # No calendar structure anywhere: this object cannot be evaluated here.
        return None
    # Calendar structure is present: every structural condition must hold.
    cur_start = getattr(cur, "period_start", None) if cur is not None else None
    prior_start = getattr(prior, "period_start", None) if prior is not None else None
    if any(not isinstance(value, date) for value in (cur_start, cur_end, prior_start, prior_end)):
        return False
    current_duration = cur_end - cur_start
    prior_duration = prior_end - prior_start
    if current_duration <= timedelta(0) or prior_duration <= timedelta(0):
        return False
    if current_duration != prior_duration:
        return False
    if prior_end != _shift_year(cur_end, -1):
        return False
    return True


def validate_fiscal_progression(
    prior_fy: FilingFactObservation,
    current_ytd: FilingFactObservation,
    prior_ytd: FilingFactObservation,
    proof: FiscalProgressionProof | None,
    *,
    cutoff: datetime,
) -> tuple[bool, str | None, tuple[str, ...]]:
    """Validate the strict own-filing fiscal-progression proof.

    Returns ``(ok, refusal_detail, evidence)``. The exact calendar path does not
    call this function; it is only used for an endpoint-different 52/53-week
    candidate.

    The refusal detail is a static, value-free diagnostic safe to surface. This
    validator checks internal consistency only; it does not authenticate SEC
    origin (see :class:`FiscalProgressionProof` for the explicit boundary).
    """
    if proof is None:
        return False, "no fiscal-progression proof supplied", ()
    if not isinstance(proof.prior_original_observation, FilingFactObservation):
        return False, "proof prior original observation is not a FilingFactObservation", ()

    fy = prior_fy.provenance
    cur = current_ytd.provenance
    py = prior_ytd.provenance
    own = proof.prior_original_observation.provenance

    expected = (
        (proof.prior_fy_start, fy.period_start),
        (proof.prior_fy_end, fy.period_end),
        (proof.current_ytd_start, cur.period_start),
        (proof.current_ytd_end, cur.period_end),
        (proof.prior_ytd_start, py.period_start),
        (proof.prior_ytd_end, py.period_end),
    )
    if any(a != b for a, b in expected):
        return False, "proof dates do not match the supplied constituents", ()

    if py.period_start != fy.period_start:
        return False, "prior YTD does not start at prior FY start", ()
    if cur.period_start != fy.period_end + timedelta(days=1):
        return False, "current YTD does not start immediately after prior FY end", ()
    if py.period_end >= fy.period_end:
        return False, "prior YTD does not end strictly inside prior FY", ()
    current_duration = cur.period_end - cur.period_start
    prior_duration = py.period_end - py.period_start
    if current_duration != prior_duration:
        return False, "current and prior YTD durations differ", ()
    if cur.period_end >= _shift_year(fy.period_end, 1):
        return False, "current YTD does not end strictly inside the next fiscal year", ()

    if fy.fiscal_year is None or fy.fiscal_period != "FY":
        return False, "prior FY fiscal-year/period metadata is missing or malformed", ()
    if cur.fiscal_year is None or not cur.fiscal_period:
        return False, "current YTD fiscal-year/period metadata is missing or malformed", ()
    if own.fiscal_year is None or not own.fiscal_period:
        return False, "prior own-filing fiscal-year/period metadata is missing or malformed", ()
    if own.fiscal_year != fy.fiscal_year:
        return False, "prior own-filing fiscal year does not match prior FY", ()
    if cur.fiscal_year != own.fiscal_year + 1:
        return False, "current and prior fiscal years are not consecutive", ()
    if cur.fiscal_period != own.fiscal_period:
        return False, "current and prior fiscal-period labels do not match", ()
    if proof.fiscal_period != cur.fiscal_period:
        return False, "proof fiscal-period label does not match current YTD", ()
    if proof.prior_fiscal_year != own.fiscal_year or proof.current_fiscal_year != cur.fiscal_year:
        return False, "proof fiscal-year fields do not match constituent metadata", ()

    if not str(own.form or "").upper().startswith("10-Q"):
        return False, "prior own filing is not a 10-Q", ()
    if proof.prior_original_observation.amendment_role is not AmendmentRole.ORIGINAL:
        return False, "prior own filing is not an original", ()
    if prior_fy.amendment_role is not AmendmentRole.ORIGINAL:
        return False, "prior FY is not an original filing", ()
    if prior_ytd.amendment_role is AmendmentRole.AMENDMENT:
        return False, "prior YTD is an amendment", ()
    if prior_fy.provenance.accession_number == cur.accession_number:
        return False, "prior FY and current YTD accession are identical", ()
    if own.accession_number == cur.accession_number:
        return False, "prior own-filing observation is the current filing comparative", ()
    if own.filed > cur.filed:
        return False, "prior own-filing was filed after the current filing", ()
    if own.period_start != py.period_start or own.period_end != py.period_end:
        return False, "prior own-filing period does not exactly match prior YTD", ()
    if float(proof.prior_original_observation.value) != float(prior_ytd.value):
        return False, "prior own-filing value does not exactly match prior YTD", ()
    if not _same_fiscal_semantics(proof.prior_original_observation, prior_ytd):
        return False, "prior own-filing identity does not match prior YTD", ()
    if proof.prior_original_observation.issues():
        return False, "prior own-filing observation has integrity issues", ()
    if _availability_band(proof.prior_original_observation, cutoff) != "eligible":
        return False, "prior own-filing observation is not eligible at cutoff", ()

    evidence = proof.evidence + (
        "fiscal_progression_proof: prior_ytd.start == prior_fy.start",
        "fiscal_progression_proof: current_ytd.start == prior_fy.end + 1d",
        "fiscal_progression_proof: current_ytd.duration == prior_ytd.duration "
        f"({current_duration.days} days)",
        "fiscal_progression_proof: prior own-filing period/value/identity matches",
        "fiscal_progression_proof: prior FY/FP and current FY/FP are consecutive/matching",
        f"fiscal_progression_proof: current_ytd.end < prior_fy.end + 1 calendar year "
        f"({cur.period_end} < {_shift_year(fy.period_end, 1)})",
    )
    return True, None, evidence


# ---------------------------------------------------------------------------
# public API
# ---------------------------------------------------------------------------
def compose_ttm(
    observations: Sequence[FilingFactObservation],
    *,
    metric: CanonicalMetric,
    cutoff: datetime,
    fiscal_progression_proof: FiscalProgressionProof | None = None,
) -> TtmCompositionResult:
    """Compose TTM = current YTD + prior FY - prior comparable YTD.

    Pure and deterministic. Returns a :class:`TtmCompositionResult` whose
    ``status`` is the sole success/failure discriminator; a refused result never
    carries a usable numeric value (``composition is None``).

    Eligibility precedes financial integrity: a valid observation whose
    availability is demonstrably after ``cutoff`` is excluded without inspection,
    while missing/naive/malformed availability is validated and then excluded.

    Input-authenticity boundary: ``compose_ttm`` trusts the supplied
    ``FilingFactObservation`` objects. It verifies internal fiscal-progression
    consistency (via ``fiscal_progression_proof``) but does not authenticate SEC
    origin or filing-document identity. When a supplied proof is rejected, the
    specific validator reason is surfaced under
    :attr:`TtmRefusalCode.FISCAL_PROGRESSION_PROOF_REJECTED` (deterministically
    the lexicographically smallest reason when several apply); it is never an
    acceptance signal, and a refused result carries no numeric TTM.
    """
    if not _is_aware(cutoff):
        return _refuse(TtmRefusalCode.CUTOFF_INVALID, "cutoff must be a timezone-aware datetime")
    if not isinstance(metric, CanonicalMetric):
        return _refuse(TtmRefusalCode.METRIC_MISMATCH, f"metric is not a CanonicalMetric: {metric!r}")
    allowed = ALLOWED_SEC_CONCEPTS.get(metric)
    if not allowed:
        return _refuse(TtmRefusalCode.METRIC_MISMATCH, f"metric {metric.value!r} has no SEC concept family")

    if observations is None:
        return _refuse(TtmRefusalCode.MISSING_CURRENT_YTD, "no observations supplied")

    # ---- A. eligibility before financial integrity -------------------
    # A valid observation whose availability is demonstrably later than the
    # cutoff cannot influence a historical composition: exclude it before
    # inspecting its financial content. Missing/naive/malformed availability is
    # unknown, not post-cutoff: it is validated below and then excluded.
    eligible: list[tuple[FilingFactObservation, str]] = []
    for obs in observations:
        if not isinstance(obs, FilingFactObservation):
            return _refuse(TtmRefusalCode.OBSERVATION_INVALID,
                           f"not a FilingFactObservation: {type(obs).__name__}")
        band = _availability_band(obs, cutoff)
        if band == "post_cutoff":
            continue
        eligible.append((obs, band))

    # ---- B. per-observation integrity (eligible and unknown) ---------
    for obs, _band in eligible:
        value = getattr(obs, "value", None)
        if isinstance(value, bool):
            return _refuse(TtmRefusalCode.BOOLEAN_VALUE, "boolean value is not a financial quantity")
        try:
            fvalue = float(value)
        except (TypeError, ValueError):
            return _refuse(TtmRefusalCode.OBSERVATION_INVALID, "non-numeric value")
        if not math.isfinite(fvalue):
            return _refuse(TtmRefusalCode.NON_FINITE_VALUE, f"non-finite value {fvalue!r}")
        issues = obs.issues()
        if issues:
            first = issues[0]
            return _refuse(TtmRefusalCode.OBSERVATION_INVALID,
                           f"observation failed integrity: {getattr(first, 'code', 'unknown')}")
        prov = obs.provenance
        start = getattr(prov, "period_start", None)
        end = getattr(prov, "period_end", None)
        if start is None:
            return _refuse(TtmRefusalCode.INSTANT_OBSERVATION,
                           f"instant fact (no period_start) accession={prov.accession_number!r}")
        if not isinstance(start, date) or not isinstance(end, date) or start >= end:
            return _refuse(TtmRefusalCode.MALFORMED_DURATION,
                           f"reversed/invalid duration {start!r}..{end!r}")

    # ---- cutoff: retain only known-eligible observations -------------
    available = [obs for obs, band in eligible if band == "eligible"]
    if not available:
        return _refuse(TtmRefusalCode.NOT_AVAILABLE_AT_CUTOFF,
                       "no observation is available at the cutoff")

    # ---- C. common identity checks -----------------------------------
    units = {obs.provenance.unit for obs in available}
    if len(units) > 1:
        return _refuse(TtmRefusalCode.UNIT_MISMATCH, f"mixed units {sorted(map(str, units))!r}")
    ciks = {obs.provenance.cik for obs in available}
    if len(ciks) > 1:
        return _refuse(TtmRefusalCode.CIK_MISMATCH, f"mixed CIKs {sorted(map(str, ciks))!r}")
    concepts = {_concept_key(obs) for obs in available}
    if len(concepts) > 1:
        return _refuse(TtmRefusalCode.CONCEPT_MISMATCH,
                       f"mixed concepts {sorted(concepts)!r}")
    local_concept = next(iter(concepts))[1]
    if local_concept not in allowed:
        return _refuse(TtmRefusalCode.METRIC_MISMATCH,
                       f"concept {local_concept!r} is not admissible for metric {metric.value!r}")
    for obs in available:
        if tuple(getattr(obs.provenance, "dimensions", ()) or ()):
            return _refuse(TtmRefusalCode.DIMENSIONS_UNSUPPORTED,
                           f"dimensional fact accession={obs.provenance.accession_number!r}")
    for obs in available:
        role = obs.provenance.amendment_role
        if role is AmendmentRole.UNKNOWN:
            return _refuse(TtmRefusalCode.AMENDMENT_UNKNOWN,
                           f"unknown amendment role accession={obs.provenance.accession_number!r}")
        if role is not AmendmentRole.ORIGINAL:
            return _refuse(TtmRefusalCode.AMENDMENT_NOT_ORIGINAL,
                           f"non-original filing accession={obs.provenance.accession_number!r}")

    # ---- C. exact-duplicate collapse; refuse ambiguous/conflicting ----
    # Group by (period_start, period_end). Exact duplicates (full identity) collapse;
    # >1 distinct observation for one period is refused.
    by_period: dict = {}
    for obs in available:
        key = (obs.provenance.period_start, obs.provenance.period_end)
        by_period.setdefault(key, {})
        by_period[key][_identity(obs)] = obs
    deduped = []
    for key, identities in by_period.items():
        if len(identities) == 1:
            deduped.append(next(iter(identities.values())))
            continue
        values = {round(float(o.value), 9) for o in identities.values()}
        if len(values) == 1:
            return _refuse(TtmRefusalCode.AMBIGUOUS_DUPLICATE,
                           f"{len(identities)} distinct filings for period {key[0]}..{key[1]}")
        return _refuse(TtmRefusalCode.CONFLICTING_VALUES,
                       f"conflicting values for period {key[0]}..{key[1]}")

    # ---- D. fiscal-period alignment ----------------------------------
    annual = [o for o in deduped if _is_annual_duration(o)]
    partial = [o for o in deduped if not _is_annual_duration(o)]
    if not annual:
        return _refuse(TtmRefusalCode.MISSING_PRIOR_FY, "no complete annual (10-K/20-F) fact")

    viable: dict[
        tuple[Any, ...],
        tuple[Any, Any, Any, tuple[str, ...], FiscalProgressionProof | None],
    ] = {}
    # Specific fiscal-progression proof rejections, retained so the refusal can
    # report the real cause instead of a generic alignment failure.
    proof_failures: set[str] = set()
    for prior_fy in sorted(annual, key=lambda o: o.provenance.period_end, reverse=True):
        fy_start = prior_fy.provenance.period_start
        fy_end = prior_fy.provenance.period_end
        # current YTD starts exactly one day after prior FY end
        current = [o for o in partial if o.provenance.period_start == fy_end + timedelta(days=1)]
        if not current:
            continue
        # prior comparable YTD: either the strict calendar-year-shifted endpoint
        # (Policy A) or an explicit own-filing fiscal-progression proof (Policy B).
        for cur in current:
            expected_prior_end = _shift_year(cur.provenance.period_end, -1)
            prior_ytd = [
                o for o in partial
                if o.provenance.period_start == fy_start
                and o.provenance.period_end == expected_prior_end
                and o.provenance.period_end < fy_end
            ]
            proof_used: FiscalProgressionProof | None = None
            if not prior_ytd and fiscal_progression_proof is not None:
                for candidate in partial:
                    if (
                        candidate.provenance.period_start != fiscal_progression_proof.prior_ytd_start
                        or candidate.provenance.period_end != fiscal_progression_proof.prior_ytd_end
                        or candidate.provenance.period_end >= fy_end
                    ):
                        continue
                    ok, detail, _proof_evidence = validate_fiscal_progression(
                        prior_fy, cur, candidate, fiscal_progression_proof,
                        cutoff=cutoff,
                    )
                    if ok:
                        prior_ytd = [candidate]
                        proof_used = fiscal_progression_proof
                    elif detail:
                        proof_failures.add(detail)
                    break
            if len(prior_ytd) == 1:
                p_ytd = prior_ytd[0]
                current_duration = (
                    cur.provenance.period_end - cur.provenance.period_start
                )
                prior_duration = (
                    p_ytd.provenance.period_end - p_ytd.provenance.period_start
                )
                if current_duration != prior_duration:
                    return _refuse(
                        TtmRefusalCode.FISCAL_ALIGNMENT_FAILED,
                        "YTD durations differ: "
                        f"current={current_duration.days}d "
                        f"prior={prior_duration.days}d",
                    )
                ttm_start = p_ytd.provenance.period_end + timedelta(days=1)
                ttm_end = cur.provenance.period_end
                if ttm_start > ttm_end:
                    continue
                if p_ytd.provenance.period_end == expected_prior_end:
                    evidence = (
                        f"prior_ytd.start == prior_fy.start ({fy_start})",
                        f"current_ytd.start == prior_fy.end + 1d ({fy_end + timedelta(days=1)})",
                        f"prior_ytd.end == current_ytd.end - 1 calendar year ({expected_prior_end})",
                        f"prior_ytd.end < prior_fy.end ({p_ytd.provenance.period_end} < {fy_end})",
                        "current_ytd.duration == prior_ytd.duration "
                        f"({current_duration.days} days)",
                        f"ttm_start = prior_ytd.end + 1d ({ttm_start})",
                        f"ttm_end = current_ytd.end ({ttm_end})",
                    )
                else:
                    ok, detail, proof_evidence = validate_fiscal_progression(
                        prior_fy, cur, p_ytd, proof_used, cutoff=cutoff,
                    )
                    if not ok:
                        if detail:
                            proof_failures.add(detail)
                        continue
                    evidence = (
                        f"prior_ytd.start == prior_fy.start ({fy_start})",
                        f"current_ytd.start == prior_fy.end + 1d ({fy_end + timedelta(days=1)})",
                        f"prior_ytd.end != calendar-shifted endpoint ({expected_prior_end}); "
                        f"own-filing fiscal progression proof accepted ({p_ytd.provenance.period_end})",
                        f"prior_ytd.end < prior_fy.end ({p_ytd.provenance.period_end} < {fy_end})",
                        "current_ytd.duration == prior_ytd.duration "
                        f"({current_duration.days} days)",
                        f"ttm_start = prior_ytd.end + 1d ({ttm_start})",
                        f"ttm_end = current_ytd.end ({ttm_end})",
                    ) + proof_evidence
                # A distinct observation set may support more than one viable
                # triple (e.g. a Q1 and a Q3 current YTD). Collect every one;
                # never pick by input order.
                key = (_identity(cur), _identity(prior_fy), _identity(p_ytd))
                viable[key] = (cur, prior_fy, p_ytd, evidence, proof_used)
            if len(prior_ytd) > 1:
                return _refuse(TtmRefusalCode.AMBIGUOUS_DUPLICATE,
                               "multiple prior comparable YTD facts")

    if len(viable) > 1:
        return _refuse(
            TtmRefusalCode.AMBIGUOUS_CANDIDATE,
            f"{len(viable)} distinct viable (current_ytd, prior_fy, prior_ytd) triples",
        )

    if not viable:
        # Distinguish the specific missing/misaligned component.
        if not partial:
            return _refuse(TtmRefusalCode.MISSING_CURRENT_YTD, "no current YTD duration fact")
        if not any(o.provenance.period_start is not None for o in partial):
            return _refuse(TtmRefusalCode.FISCAL_ALIGNMENT_FAILED, "no aligned YTD facts")
        if proof_failures:
            # A fiscal-progression proof was supplied and rejected: surface the
            # specific reason (deterministic: lexicographically smallest) rather
            # than a generic alignment failure. This is diagnostic only; it can
            # never turn a rejection into an acceptance.
            return _refuse(
                TtmRefusalCode.FISCAL_PROGRESSION_PROOF_REJECTED,
                min(proof_failures),
            )
        return _refuse(
            TtmRefusalCode.FISCAL_ALIGNMENT_FAILED,
            "no (current_ytd, prior_fy, prior_ytd) triple satisfies exact alignment",
        )

    current_ytd, prior_fy, prior_ytd, evidence, proof_used = next(iter(viable.values()))

    # ---- E. recompute + immutable result -----------------------------
    value = (
        float(current_ytd.value)
        + float(prior_fy.value)
        - float(prior_ytd.value)
    )
    if not math.isfinite(value):
        return _refuse(TtmRefusalCode.NON_FINITE_VALUE, "composed value is non-finite")

    ttm_start = prior_ytd.provenance.period_end + timedelta(days=1)
    ttm_end = current_ytd.provenance.period_end
    if ttm_start > ttm_end:
        return _refuse(TtmRefusalCode.NON_POSITIVE_WINDOW,
                       f"ttm window not positive: {ttm_start}..{ttm_end}")

    composition = TtmComposition(
        metric=metric,
        value=value,
        unit=str(current_ytd.provenance.unit),
        currency=_currency_from_unit(str(current_ytd.provenance.unit)),
        ttm_start=ttm_start,
        ttm_end=ttm_end,
        method=METHOD_YTD_PLUS_PRIOR_FY_MINUS_PRIOR_YTD,
        constituents=(
            _constituent("current_ytd", current_ytd),
            _constituent("prior_fy", prior_fy),
            _constituent("prior_ytd", prior_ytd),
        ),
        cutoff=cutoff,
        alignment_evidence=evidence,
        fiscal_progression_proof=proof_used,
        concept=str(current_ytd.provenance.concept),
        taxonomy=getattr(current_ytd.provenance, "taxonomy", None),
        dimensions=tuple(getattr(current_ytd.provenance, "dimensions", ()) or ()),
    )
    # Validate the retained result recomputes to the same value.
    if not math.isclose(composition.recompute(), composition.value, rel_tol=0.0, abs_tol=0.0):
        return _refuse(TtmRefusalCode.OBSERVATION_INVALID,
                       "composed value does not recompute from constituents")
    return TtmCompositionResult(status=TtmCompositionStatus.COMPOSED, composition=composition)


__all__ = [
    "METHOD_YTD_PLUS_PRIOR_FY_MINUS_PRIOR_YTD",
    "TtmComposition",
    "TtmCompositionResult",
    "TtmCompositionStatus",
    "TtmConstituent",
    "TtmRefusal",
    "TtmRefusalCode",
    "FiscalProgressionProof",
    "validate_fiscal_progression",
    "fiscal_proof_digest",
    "fiscal_proof_payload",
    "fiscal_progression_state",
    "FISCAL_PROOF_SCHEMA_VERSION",
    "_exact_calendar_progression",
    "compose_ttm",
]
