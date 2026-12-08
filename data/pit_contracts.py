"""data/pit_contracts.py — T18-A02 point-in-time data contracts (contract layer only).

Why this module exists
----------------------
T18 asks whether the Reverse DCF can be evaluated on genuinely *point-in-time*
history: "what was publicly knowable at valuation date T?". Before any fetcher
or backtest can be trusted, the data must have a shape that can *express* the
distinctions the question depends on, and a validator that *refuses* to answer
when they are missing.

This module is that shape and that refusal. It is deliberately **contract-only**:

  * It defines typed, immutable observations and valuation snapshots.
  * It enforces the temporal invariant ``public_availability <= cutoff``.
  * It returns explicit, machine-readable reason codes on refusal.
  * It does **not** fetch, reconstruct, backfill or classify anything.

What this module is NOT
-----------------------
The existence of a ``PitObservation`` does **not** mean its data is
point-in-time verified. Four independent questions are kept separate (see the
three ``check_*`` methods and the docs) and this layer answers only the first
and third:

  1. structural validity   — ``check_structure``: fields exist, types sane.
  2. source provenance      — ``check_provenance``: a re-checkable version id exists.
  3. temporal validity      — ``check_temporal``: knowable at the cutoff.
  4. valuation eligibility  — NOT answered here; a later layer must decide it.

This module cannot confirm that a filing actually exists or says what the
observation claims (it does not fetch EDGAR), and it must never promote data to
``VERIFIED``. See ``docs/audit/T18_A02_PIT_CONTRACTS.md``.

Temporal distinctions that must never be collapsed
--------------------------------------------------
``period_end``            fiscal period end — an accounting date, NOT a filing date.
``filing_date``           the date SEC EDGAR records the filing as filed (a DATE).
``public_availability``   the earliest instant the value may be treated as public.
``retrieved_at``          when *we* downloaded it — always "now", irrelevant to
                          knowability, and therefore never compared to the cutoff.
``restatement_*``         a later restatement is a new version, never an overwrite.

A ``filing_date`` is a date, not an intraday timestamp. This module never invents
an intraday publication time; ``filing_timestamp`` is optional and, when
present, must be timezone-aware.
"""
from __future__ import annotations

import hashlib
import json
import numbers
from dataclasses import dataclass
from datetime import date, datetime
from enum import Enum
from typing import Any, List, Optional, Sequence, Tuple


# ---------------------------------------------------------------------------
# Reason codes — stable, machine-readable, documented
# ---------------------------------------------------------------------------
class PitReasonCode(str, Enum):
    """Why a point-in-time observation or snapshot was refused.

    Every code is a *refusal*, never a warning that lets data through. Consumers
    may switch on the string value, so it is part of the contract. The first
    block are the mandatory codes from the T18-A02 brief; ``METRIC_MISSING`` and
    ``VALUE_MISSING`` are documented extensions for precise structural refusals.
    """

    # --- temporal ---------------------------------------------------------
    FUTURE_INFORMATION = "FUTURE_INFORMATION"
    UNKNOWN_PUBLICATION_TIME = "UNKNOWN_PUBLICATION_TIME"
    RESTATEMENT_NOT_AVAILABLE = "RESTATEMENT_NOT_AVAILABLE"
    TEMPORAL_CONFLICT = "TEMPORAL_CONFLICT"
    NAIVE_TIMESTAMP = "NAIVE_TIMESTAMP"

    # --- provenance / versioning -----------------------------------------
    SOURCE_PROVENANCE_MISSING = "SOURCE_PROVENANCE_MISSING"
    DATA_VERSION_MISSING = "DATA_VERSION_MISSING"

    # --- data-quality refusals -------------------------------------------
    HISTORICAL_SHARE_COUNT_MISSING = "HISTORICAL_SHARE_COUNT_MISSING"
    HISTORICAL_PRICE_MISSING = "HISTORICAL_PRICE_MISSING"
    PRICE_BASIS_UNVERIFIED = "PRICE_BASIS_UNVERIFIED"
    FX_UNAVAILABLE = "FX_UNAVAILABLE"
    WACC_VINTAGE_MISSING = "WACC_VINTAGE_MISSING"
    IDENTITY_UNVERIFIED = "IDENTITY_UNVERIFIED"
    DUPLICATE_CONFLICT = "DUPLICATE_CONFLICT"
    UNIT_MISMATCH = "UNIT_MISMATCH"
    CURRENCY_MISMATCH = "CURRENCY_MISMATCH"

    # --- structural extensions -------------------------------------------
    METRIC_MISSING = "METRIC_MISSING"
    VALUE_MISSING = "VALUE_MISSING"
    RESTATEMENT_STATUS_INVALID = "RESTATEMENT_STATUS_INVALID"

    @property
    def code(self) -> str:
        return self.value


# ---------------------------------------------------------------------------
# Supporting value objects
# ---------------------------------------------------------------------------
class RestatementStatus(str, Enum):
    ORIGINAL = "original"
    AMENDED = "amended"
    UNKNOWN = "unknown"


class PriceBasis(str, Enum):
    """``RAW`` is the only basis that does not carry information from after the
    trade date; an adjusted close encodes future splits and dividends."""

    RAW = "raw"
    ADJUSTED = "adjusted"
    UNVERIFIED = "unverified"


class DataQualityStatus(str, Enum):
    """Where a value sits on the trust ladder. ``VERIFIED`` is never assigned by
    this module — only a source-provenance layer may do that, and none is
    implemented here."""

    UNVERIFIED = "unverified"
    VENDOR_REPORTED = "vendor_reported"
    COMPANY_REPORTED = "company_reported"
    VERIFIED = "verified"


@dataclass(frozen=True)
class PitIssue:
    """One refusal reason. ``code`` is the machine-readable contract."""

    code: PitReasonCode
    detail: str = ""
    field_name: Optional[str] = None

    def __str__(self) -> str:  # pragma: no cover - convenience only
        loc = f" [{self.field_name}]" if self.field_name else ""
        return f"{self.code.value}{loc}: {self.detail}" if self.detail else f"{self.code.value}{loc}"


@dataclass(frozen=True)
class PitValidation:
    """Result of validating a structure. ``ok`` means *admissible for the check
    that produced it* — it is NOT a claim the data is true or historically
    verified."""

    ok: bool
    issues: Tuple[PitIssue, ...] = ()

    @property
    def codes(self) -> Tuple[str, ...]:
        return tuple(i.code.value for i in self.issues)

    def has(self, code: PitReasonCode) -> bool:
        return any(i.code is code for i in self.issues)

    @classmethod
    def valid(cls) -> "PitValidation":
        return cls(ok=True, issues=())

    @classmethod
    def refused(cls, *issues: PitIssue) -> "PitValidation":
        return cls(ok=False, issues=tuple(issues))

    def merge(self, other: "PitValidation") -> "PitValidation":
        issues = self.issues + other.issues
        return PitValidation(ok=(self.ok and other.ok), issues=issues)


# ---------------------------------------------------------------------------
# Helpers — fail closed, never invent
# ---------------------------------------------------------------------------
def _is_aware(dt: Optional[datetime]) -> bool:
    return isinstance(dt, datetime) and dt.tzinfo is not None and dt.tzinfo.utcoffset(dt) is not None


def _is_finite_number(x: Any) -> bool:
    if isinstance(x, bool) or not isinstance(x, numbers.Real):
        return False
    try:
        f = float(x)
    except (TypeError, ValueError):  # pragma: no cover
        return False
    return f == f and f not in (float("inf"), float("-inf"))


def _blank(s: Optional[str]) -> bool:
    return s is None or not str(s).strip()


def _restatement_status_valid(status: Any) -> bool:
    """True only for a genuine ``RestatementStatus`` member.

    Dataclass annotations do not enforce types at runtime, so ``None``, the
    strings ``"unknown"``/``"original"``, ints or arbitrary objects can reach
    ``restatement_status``. None of those may be treated as ORIGINAL: they are
    rejected explicitly rather than silently coerced or defaulted.
    """
    return isinstance(status, RestatementStatus)


# ---------------------------------------------------------------------------
# PIT observation
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class PitObservation:
    """A single metric observation with its full temporal and provenance shape.

    All instant timestamps must be timezone-aware. ``filing_date`` is a calendar
    date (SEC records a date, not an intraday time). Validate with
    :meth:`validate`, or the individual ``check_*`` methods to keep structural,
    provenance and temporal concerns separate.
    """

    entity_id: str
    metric: str
    value: float

    # --- temporal ---------------------------------------------------------
    period_end: date
    period_start: Optional[date] = None
    filing_date: Optional[date] = None
    filing_timestamp: Optional[datetime] = None
    public_availability_timestamp: Optional[datetime] = None
    retrieved_at: Optional[datetime] = None
    restatement_status: RestatementStatus = RestatementStatus.UNKNOWN
    restatement_timestamp: Optional[datetime] = None

    # --- provenance -------------------------------------------------------
    ticker_at_time: Optional[str] = None
    currency: Optional[str] = None
    unit: Optional[str] = None
    source_id: Optional[str] = None
    source_document_id: Optional[str] = None
    accession_number: Optional[str] = None
    source_version: Optional[str] = None
    revision_id: Optional[str] = None
    data_quality_status: DataQualityStatus = DataQualityStatus.UNVERIFIED

    # ------------------------------------------------------------------
    def check_structure(self) -> PitValidation:
        """Structure, units, currency, provenance and timestamp *discipline*
        (timezone awareness, filing_date sanity). No cutoff involved."""
        issues: List[PitIssue] = []

        if _blank(self.entity_id):
            issues.append(PitIssue(PitReasonCode.IDENTITY_UNVERIFIED, "entity_id is empty", "entity_id"))
        if _blank(self.metric):
            issues.append(PitIssue(PitReasonCode.METRIC_MISSING, "metric is empty", "metric"))
        if not _is_finite_number(self.value):
            issues.append(PitIssue(PitReasonCode.VALUE_MISSING, "value is missing or non-finite", "value"))

        if _blank(self.unit):
            issues.append(PitIssue(PitReasonCode.UNIT_MISMATCH, "unit is missing", "unit"))
        if _blank(self.currency):
            issues.append(PitIssue(PitReasonCode.CURRENCY_MISMATCH, "currency is missing", "currency"))

        if _blank(self.source_id):
            issues.append(PitIssue(PitReasonCode.SOURCE_PROVENANCE_MISSING, "source_id is missing", "source_id"))
        if _blank(self.source_document_id):
            issues.append(PitIssue(PitReasonCode.SOURCE_PROVENANCE_MISSING,
                                   "source_document_id is missing", "source_document_id"))
        if _blank(self.accession_number) and _blank(self.source_version) and _blank(self.revision_id):
            issues.append(PitIssue(PitReasonCode.DATA_VERSION_MISSING,
                                   "no accession_number / source_version / revision_id",
                                   "accession_number"))

        for fname, dt in (
            ("filing_timestamp", self.filing_timestamp),
            ("public_availability_timestamp", self.public_availability_timestamp),
            ("retrieved_at", self.retrieved_at),
            ("restatement_timestamp", self.restatement_timestamp),
        ):
            if dt is not None and not _is_aware(dt):
                issues.append(PitIssue(PitReasonCode.NAIVE_TIMESTAMP,
                                       f"{fname} has no timezone; UTC is not assumed", fname))

        # restatement_status must be a real RestatementStatus member. A missing
        # or malformed value (None, "unknown", arbitrary object) must never be
        # silently treated as ORIGINAL.
        if not _restatement_status_valid(self.restatement_status):
            issues.append(PitIssue(PitReasonCode.RESTATEMENT_STATUS_INVALID,
                                   f"restatement_status is not a RestatementStatus "
                                   f"(got {type(self.restatement_status).__name__})",
                                   "restatement_status"))

        # filing_date must be real and must not be a period_end substitution.
        if self.filing_date is None:
            issues.append(PitIssue(PitReasonCode.UNKNOWN_PUBLICATION_TIME,
                                   "filing_date is unknown", "filing_date"))
        else:
            if self.filing_date == self.period_end:
                issues.append(PitIssue(PitReasonCode.UNKNOWN_PUBLICATION_TIME,
                                       "filing_date equals period_end (period end substituted)",
                                       "filing_date"))
            if self.period_end is not None and self.filing_date < self.period_end:
                issues.append(PitIssue(PitReasonCode.TEMPORAL_CONFLICT,
                                       "filing_date precedes period_end", "filing_date"))

        return PitValidation.refused(*issues) if issues else PitValidation.valid()

    def check_provenance(self) -> PitValidation:
        """Is there a re-checkable version and a stated source? (Presence only;
        this does not confirm the source exists or says what is claimed.)"""
        issues: List[PitIssue] = []
        if _blank(self.source_id):
            issues.append(PitIssue(PitReasonCode.SOURCE_PROVENANCE_MISSING, "source_id missing", "source_id"))
        if _blank(self.source_document_id):
            issues.append(PitIssue(PitReasonCode.SOURCE_PROVENANCE_MISSING,
                                   "source_document_id missing", "source_document_id"))
        if _blank(self.accession_number) and _blank(self.source_version) and _blank(self.revision_id):
            issues.append(PitIssue(PitReasonCode.DATA_VERSION_MISSING,
                                   "no accession_number / source_version / revision_id",
                                   "accession_number"))
        return PitValidation.refused(*issues) if issues else PitValidation.valid()

    def check_temporal(self, information_cutoff: Optional[datetime]) -> PitValidation:
        """The invariant ``public_availability <= information_cutoff`` plus
        restatement availability. ``retrieved_at`` is deliberately NOT compared
        to the cutoff: retrieval happens today for any past cutoff, so it is
        provenance, not knowability."""
        issues: List[PitIssue] = []

        avail = self.public_availability_timestamp
        if avail is None:
            issues.append(PitIssue(PitReasonCode.UNKNOWN_PUBLICATION_TIME,
                                   "public_availability_timestamp is unknown",
                                   "public_availability_timestamp"))
        if information_cutoff is None:
            issues.append(PitIssue(PitReasonCode.UNKNOWN_PUBLICATION_TIME,
                                   "information_cutoff is unknown; invariant unverifiable",
                                   "information_cutoff"))
        if information_cutoff is not None and not _is_aware(information_cutoff):
            issues.append(PitIssue(PitReasonCode.NAIVE_TIMESTAMP,
                                   "information_cutoff has no timezone", "information_cutoff"))
        if avail is not None and not _is_aware(avail):
            # already flagged structurally, but do not compare a naive value
            return PitValidation.refused(*issues) if issues else PitValidation.valid()

        if avail is not None and information_cutoff is not None and _is_aware(avail) and _is_aware(information_cutoff):
            if avail > information_cutoff:
                issues.append(PitIssue(PitReasonCode.FUTURE_INFORMATION,
                                       "availability is after the information cutoff",
                                       "public_availability_timestamp"))
            if self.filing_timestamp is not None and _is_aware(self.filing_timestamp):
                if avail < self.filing_timestamp:
                    issues.append(PitIssue(PitReasonCode.TEMPORAL_CONFLICT,
                                           "availability precedes filing_timestamp",
                                           "public_availability_timestamp"))

        # Restatement status must be *known* and, if amended, its own availability
        # must be no later than the cutoff. UNKNOWN is not silently treated as
        # ORIGINAL: we cannot tell whether the value reflects a later revision.
        # A malformed (non-enum) status is refused structurally; do not compare
        # it here so no garbage value can slip through as an implicit ORIGINAL.
        if (information_cutoff is not None and _is_aware(information_cutoff)
                and _restatement_status_valid(self.restatement_status)):
            if self.restatement_status is RestatementStatus.UNKNOWN:
                issues.append(PitIssue(PitReasonCode.RESTATEMENT_NOT_AVAILABLE,
                                       "restatement_status is UNKNOWN; cannot tell whether "
                                       "this value reflects a later revision",
                                       "restatement_status"))
            elif self.restatement_status is RestatementStatus.AMENDED:
                if self.restatement_timestamp is None:
                    issues.append(PitIssue(PitReasonCode.RESTATEMENT_NOT_AVAILABLE,
                                           "amended value has no restatement_timestamp",
                                           "restatement_timestamp"))
                elif not _is_aware(self.restatement_timestamp):
                    issues.append(PitIssue(PitReasonCode.NAIVE_TIMESTAMP,
                                           "restatement_timestamp has no timezone",
                                           "restatement_timestamp"))
                elif self.restatement_timestamp > information_cutoff:
                    issues.append(PitIssue(PitReasonCode.RESTATEMENT_NOT_AVAILABLE,
                                           "amended value became available after the cutoff",
                                           "restatement_timestamp"))

        return PitValidation.refused(*issues) if issues else PitValidation.valid()

    def validate(self, *, information_cutoff: Optional[datetime] = None) -> PitValidation:
        """Full check: structure + provenance + temporal. Fail-closed."""
        return (self.check_structure()
                .merge(self.check_provenance())
                .merge(self.check_temporal(information_cutoff)))

    def availability_or_none(self) -> Optional[datetime]:
        return self.public_availability_timestamp


# ---------------------------------------------------------------------------
# Versioned assumption references (WACC / FX) — a string proves nothing
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class PitVintageRef:
    """A versioned, provenance-bearing reference to a WACC or FX assumption set.

    A version *string* does not establish that the assumption set was available
    at a historical cutoff: the string could name a series produced years later.
    This reference therefore carries its own public-availability instant and
    source, and validates against the cutoff exactly like a PIT observation.

    ``version_id`` is the reproducible identifier (a content hash or explicit
    vintage tag). The availability instant is the earliest moment that exact
    version was public; it is never inferred from the version string.
    """

    version_id: str
    public_availability_timestamp: Optional[datetime] = None
    source_id: Optional[str] = None
    source_document_id: Optional[str] = None

    def validate(
        self,
        *,
        information_cutoff: Optional[datetime],
        missing_code: "PitReasonCode",
        field_name: str,
    ) -> PitValidation:
        """Fail closed on: missing version, missing/naive availability, naive
        cutoff, future availability, missing provenance."""
        issues: List[PitIssue] = []

        if _blank(self.version_id):
            issues.append(PitIssue(missing_code, "version_id is missing", field_name))

        avail = self.public_availability_timestamp
        if avail is None:
            issues.append(PitIssue(PitReasonCode.UNKNOWN_PUBLICATION_TIME,
                                   "public_availability_timestamp is missing", field_name))
        elif not _is_aware(avail):
            issues.append(PitIssue(PitReasonCode.NAIVE_TIMESTAMP,
                                   "public_availability_timestamp has no timezone", field_name))

        if _blank(self.source_id):
            issues.append(PitIssue(PitReasonCode.SOURCE_PROVENANCE_MISSING,
                                   "source_id is missing", field_name))

        if information_cutoff is None:
            issues.append(PitIssue(PitReasonCode.UNKNOWN_PUBLICATION_TIME,
                                   "information_cutoff is unknown; eligibility unverifiable",
                                   field_name))
        elif not _is_aware(information_cutoff):
            issues.append(PitIssue(PitReasonCode.NAIVE_TIMESTAMP,
                                   "information_cutoff has no timezone", field_name))
        elif _is_aware(avail) and avail > information_cutoff:
            issues.append(PitIssue(PitReasonCode.FUTURE_INFORMATION,
                                   "vintage became available after the cutoff", field_name))

        return PitValidation.refused(*issues) if issues else PitValidation.valid()


# ---------------------------------------------------------------------------
# Historical valuation snapshot contract
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class PitValuationSnapshot:
    """The frozen information set for one valuation at ``information_cutoff``.

    Admissible only if it names the cutoff and identity, a versioned raw price
    and share count with timestamps, the financial-data versions consumed, a
    WACC assumption version, a model version, and an input hash. ``output_hash``
    is recorded after the run and may be ``None`` before it.
    """

    valuation_timestamp: datetime
    information_cutoff_timestamp: datetime

    entity_id: str
    ticker_at_time: Optional[str] = None

    market_price: Optional[float] = None
    market_price_timestamp: Optional[datetime] = None
    market_price_basis: PriceBasis = PriceBasis.UNVERIFIED
    market_price_currency: Optional[str] = None

    share_count: Optional[float] = None
    share_count_timestamp: Optional[datetime] = None

    financial_data_version_ids: Tuple[str, ...] = ()
    # WACC and FX are versioned *references*, not bare strings: a string cannot
    # prove the assumption set was public at the cutoff. Both are validated
    # against the cutoff by ``validate``.
    wacc_vintage: Optional[PitVintageRef] = None
    fx_vintages: Tuple[PitVintageRef, ...] = ()
    model_version: Optional[str] = None

    input_hash: Optional[str] = None
    output_hash: Optional[str] = None

    def validate(self) -> PitValidation:
        issues: List[PitIssue] = []

        for fname, dt in (
            ("valuation_timestamp", self.valuation_timestamp),
            ("information_cutoff_timestamp", self.information_cutoff_timestamp),
            ("market_price_timestamp", self.market_price_timestamp),
            ("share_count_timestamp", self.share_count_timestamp),
        ):
            if dt is None and fname in ("valuation_timestamp", "information_cutoff_timestamp"):
                issues.append(PitIssue(PitReasonCode.UNKNOWN_PUBLICATION_TIME,
                                       f"{fname} is required", fname))
            elif dt is not None and not _is_aware(dt):
                issues.append(PitIssue(PitReasonCode.NAIVE_TIMESTAMP,
                                       f"{fname} has no timezone", fname))

        if _blank(self.entity_id):
            issues.append(PitIssue(PitReasonCode.IDENTITY_UNVERIFIED, "entity_id is empty", "entity_id"))

        if self.market_price is None or not _is_finite_number(self.market_price) or self.market_price <= 0:
            issues.append(PitIssue(PitReasonCode.HISTORICAL_PRICE_MISSING,
                                   "market_price missing or non-positive", "market_price"))
        if self.market_price_timestamp is None:
            issues.append(PitIssue(PitReasonCode.HISTORICAL_PRICE_MISSING,
                                   "market_price_timestamp missing", "market_price_timestamp"))
        if self.market_price_basis is not PriceBasis.RAW:
            issues.append(PitIssue(PitReasonCode.PRICE_BASIS_UNVERIFIED,
                                   f"price basis is {self.market_price_basis.value}, not raw",
                                   "market_price_basis"))
        if _blank(self.market_price_currency):
            issues.append(PitIssue(PitReasonCode.CURRENCY_MISMATCH,
                                   "market_price_currency missing", "market_price_currency"))
        # A non-base-currency price needs a versioned FX rate; parity is never
        # assumed. Base currency defaults to USD and is documented.
        if (self.market_price_currency
                and str(self.market_price_currency).strip().upper() != "USD"
                and not self.fx_vintages):
            issues.append(PitIssue(PitReasonCode.FX_UNAVAILABLE,
                                   f"price currency {self.market_price_currency} needs an "
                                   f"FX vintage; none supplied", "fx_vintages"))

        if self.share_count is None or not _is_finite_number(self.share_count) or self.share_count <= 0:
            issues.append(PitIssue(PitReasonCode.HISTORICAL_SHARE_COUNT_MISSING,
                                   "share_count missing or non-positive", "share_count"))
        if self.share_count_timestamp is None:
            issues.append(PitIssue(PitReasonCode.HISTORICAL_SHARE_COUNT_MISSING,
                                   "share_count_timestamp missing", "share_count_timestamp"))

        if not self.financial_data_version_ids:
            issues.append(PitIssue(PitReasonCode.DATA_VERSION_MISSING,
                                   "no financial_data_version_ids", "financial_data_version_ids"))
        # WACC: a version string is not proof of availability. A required
        # vintage reference must exist and be public at the cutoff.
        if self.wacc_vintage is None:
            issues.append(PitIssue(PitReasonCode.WACC_VINTAGE_MISSING,
                                   "no wacc_vintage reference", "wacc_vintage"))
        else:
            issues.extend(self.wacc_vintage.validate(
                information_cutoff=self.information_cutoff_timestamp,
                missing_code=PitReasonCode.WACC_VINTAGE_MISSING,
                field_name="wacc_vintage",
            ).issues)
        # FX: every supplied vintage must itself be public at the cutoff.
        for ref in self.fx_vintages:
            issues.extend(ref.validate(
                information_cutoff=self.information_cutoff_timestamp,
                missing_code=PitReasonCode.FX_UNAVAILABLE,
                field_name="fx_vintages",
            ).issues)
        if _blank(self.model_version):
            issues.append(PitIssue(PitReasonCode.DATA_VERSION_MISSING,
                                   "model_version missing", "model_version"))
        if _blank(self.input_hash):
            issues.append(PitIssue(PitReasonCode.DATA_VERSION_MISSING,
                                   "input_hash missing", "input_hash"))

        cutoff = self.information_cutoff_timestamp
        if _is_aware(cutoff):
            for fname, dt in (
                ("market_price_timestamp", self.market_price_timestamp),
                ("share_count_timestamp", self.share_count_timestamp),
            ):
                if dt is not None and _is_aware(dt) and dt > cutoff:
                    issues.append(PitIssue(PitReasonCode.FUTURE_INFORMATION,
                                           f"{fname} is after the information cutoff", fname))
            if _is_aware(self.valuation_timestamp) and self.valuation_timestamp > cutoff:
                issues.append(PitIssue(PitReasonCode.TEMPORAL_CONFLICT,
                                       "valuation_timestamp is after the information_cutoff",
                                       "valuation_timestamp"))

        return PitValidation.refused(*issues) if issues else PitValidation.valid()


# ---------------------------------------------------------------------------
# Identity binding — a ticker can be reused by a different issuer
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class IdentityBinding:
    """Binds a ticker to a stable ``entity_id`` over a half-open interval.

    A ticker is a market label, not an identity: the same symbol can belong to
    different issuers across time (renames, re-listings, reuse after delisting).
    A valuation at T must resolve the ticker through the binding *valid at T*,
    and refuse (``IDENTITY_UNVERIFIED``) if the binding is absent, ambiguous, or
    contradicts the observation's ``entity_id``.
    """

    ticker: str
    entity_id: str
    valid_from: datetime          # inclusive, tz-aware
    valid_to: Optional[datetime] = None   # exclusive; None == open-ended

    def validate(self) -> PitValidation:
        issues: List[PitIssue] = []
        if _blank(self.ticker):
            issues.append(PitIssue(PitReasonCode.IDENTITY_UNVERIFIED, "ticker empty", "ticker"))
        if _blank(self.entity_id):
            issues.append(PitIssue(PitReasonCode.IDENTITY_UNVERIFIED, "entity_id empty", "entity_id"))
        if not _is_aware(self.valid_from):
            issues.append(PitIssue(PitReasonCode.NAIVE_TIMESTAMP,
                                   "valid_from has no timezone", "valid_from"))
        if self.valid_to is not None and not _is_aware(self.valid_to):
            issues.append(PitIssue(PitReasonCode.NAIVE_TIMESTAMP,
                                   "valid_to has no timezone", "valid_to"))
        if (_is_aware(self.valid_from) and _is_aware(self.valid_to)
                and self.valid_to <= self.valid_from):
            issues.append(PitIssue(PitReasonCode.TEMPORAL_CONFLICT,
                                   "valid_to is not after valid_from", "valid_to"))
        return PitValidation.refused(*issues) if issues else PitValidation.valid()

    def covers(self, instant: datetime) -> bool:
        if not _is_aware(instant):
            return False
        if instant < self.valid_from:
            return False
        return self.valid_to is None or instant < self.valid_to


def check_identity_binding(
    *,
    ticker: str,
    entity_id: str,
    instant: datetime,
    bindings: Sequence[IdentityBinding],
) -> PitValidation:
    """Resolve ``ticker`` at ``instant`` and confirm it is ``entity_id``.

    Refuses (``IDENTITY_UNVERIFIED``) when zero or more than one binding covers
    the instant, or when the covering binding names a different issuer. Every
    binding is validated first; a malformed binding is itself a refusal (never
    silently discarded, which could leave an apparently unambiguous but
    incomplete identity history). Expected malformed input yields a refusal,
    never a ``TypeError``/comparison exception.
    """
    issues: List[PitIssue] = []
    if not _is_aware(instant):
        issues.append(PitIssue(PitReasonCode.NAIVE_TIMESTAMP, "instant has no timezone", "instant"))
        return PitValidation.refused(*issues)

    # Validate every candidate binding before trusting any of them. A malformed
    # binding is a hard refusal: dropping it could hide that the identity
    # history is incomplete or that the symbol was reused.
    for b in bindings:
        bv = b.validate()
        if not bv.ok:
            for i in bv.issues:
                issues.append(PitIssue(i.code, f"malformed binding: {i.detail}", i.field_name))
    if issues:
        return PitValidation.refused(*issues)

    matching = [b for b in bindings if b.ticker == ticker and b.covers(instant)]
    if len(matching) == 0:
        issues.append(PitIssue(PitReasonCode.IDENTITY_UNVERIFIED,
                               f"no binding for {ticker!r} at {instant.isoformat()}", "ticker"))
    elif len(matching) > 1:
        issues.append(PitIssue(PitReasonCode.IDENTITY_UNVERIFIED,
                               f"{len(matching)} overlapping bindings for {ticker!r}", "ticker"))
    elif matching[0].entity_id != entity_id:
        issues.append(PitIssue(PitReasonCode.IDENTITY_UNVERIFIED,
                               f"ticker {ticker!r} resolved to {matching[0].entity_id}, "
                               f"not {entity_id}", "entity_id"))
    return PitValidation.refused(*issues) if issues else PitValidation.valid()


# ---------------------------------------------------------------------------
# Duplicate / conflict resolution — deterministic, order-independent
# ---------------------------------------------------------------------------
def _key(obs: PitObservation) -> Tuple[str, str, date]:
    return (obs.entity_id, obs.metric, obs.period_end)


def _round(x: float) -> float:
    try:
        return round(float(x), 9)
    except (TypeError, ValueError):  # pragma: no cover
        return x


def _version_rank(o: PitObservation) -> Tuple[str, str, str]:
    avail = o.public_availability_timestamp.isoformat() if _is_aware(o.public_availability_timestamp) else ""
    return (o.revision_id or "", o.accession_number or "", avail)


def resolve_observations(
    observations: Sequence[PitObservation],
    *,
    information_cutoff: datetime,
) -> Tuple[Tuple[PitObservation, ...], PitValidation]:
    """Select one observation per (entity, metric, period) deterministically.

    * Observations failing ``validate`` at the cutoff are excluded.
    * Two admissible values that disagree for one key yield
      ``DUPLICATE_CONFLICT`` and the key is dropped entirely (no silent choice).
    * Non-conflicting duplicates keep the highest ``revision_id``/accession.
    * Output is sorted by key, independent of input order.
    """
    issues: List[PitIssue] = []
    admissible = [o for o in observations if o.validate(information_cutoff=information_cutoff).ok]

    groups: dict[Tuple[str, str, date], List[PitObservation]] = {}
    for o in admissible:
        groups.setdefault(_key(o), []).append(o)

    chosen: List[PitObservation] = []
    for key in sorted(groups.keys(), key=lambda k: (k[0], k[1], k[2].isoformat())):
        group = groups[key]
        if len({_round(o.value) for o in group}) > 1:
            issues.append(PitIssue(PitReasonCode.DUPLICATE_CONFLICT,
                                   f"{len(group)} observations for {key} disagree on value",
                                   key[1]))
            continue
        chosen.append(max(group, key=_version_rank))

    chosen.sort(key=lambda o: (o.entity_id, o.metric, o.period_end.isoformat()))
    return tuple(chosen), (PitValidation.refused(*issues) if issues else PitValidation.valid())


# ---------------------------------------------------------------------------
# Canonical hashing — reproducible input/output identity
# ---------------------------------------------------------------------------
def canonical_hash(obj: Any) -> str:
    """SHA-256 of a canonical JSON rendering (sorted keys, ISO dates, enum
    values). Deterministic across processes."""
    return hashlib.sha256(_canonical_json(obj).encode("utf-8")).hexdigest()


def _canonical_json(obj: Any) -> str:
    return json.dumps(_canonicalize(obj), sort_keys=True, separators=(",", ":"), ensure_ascii=True)


_OBS_FIELDS = (
    "entity_id", "metric", "value", "period_end", "period_start", "filing_date",
    "filing_timestamp", "public_availability_timestamp", "retrieved_at",
    "restatement_status", "restatement_timestamp", "ticker_at_time", "currency",
    "unit", "source_id", "source_document_id", "accession_number",
    "source_version", "revision_id", "data_quality_status",
)
_SNAP_FIELDS = (
    "valuation_timestamp", "information_cutoff_timestamp", "entity_id",
    "ticker_at_time", "market_price", "market_price_timestamp",
    "market_price_basis", "market_price_currency", "share_count",
    "share_count_timestamp", "financial_data_version_ids", "wacc_vintage",
    "fx_vintages", "model_version", "input_hash", "output_hash",
)
_VINTAGE_FIELDS = ("version_id", "public_availability_timestamp", "source_id", "source_document_id")


def _canonicalize(obj: Any) -> Any:
    if isinstance(obj, Enum):
        return obj.value
    if isinstance(obj, (datetime, date)):
        return obj.isoformat()
    if isinstance(obj, PitObservation):
        return {k: _canonicalize(getattr(obj, k)) for k in _OBS_FIELDS}
    if isinstance(obj, PitValuationSnapshot):
        return {k: _canonicalize(getattr(obj, k)) for k in _SNAP_FIELDS}
    if isinstance(obj, PitVintageRef):
        return {k: _canonicalize(getattr(obj, k)) for k in _VINTAGE_FIELDS}
    if isinstance(obj, dict):
        return {str(k): _canonicalize(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_canonicalize(v) for v in obj]
    return obj
