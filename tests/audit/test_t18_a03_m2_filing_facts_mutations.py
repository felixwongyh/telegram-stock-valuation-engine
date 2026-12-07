"""T18-A03-M2 — mutation tests: each critical temporal/provenance guard is load-bearing.

Every test here disables exactly one guard on the real module and asserts the
defect it prevents then becomes observable. If a guard is deleted from
``data/filing_facts.py``, the matching mutation test must fail (verified during
development by temporarily removing each guard).

Guards covered:
  * period-end substitution (filed == period_end refused)
  * missing filing date refused
  * malformed accession refused
  * unclassifiable form refused (not assumed original)
  * non-finite value refused
  * naive timestamp refused (no assumed UTC)
  * future information refused (availability > cutoff)
  * availability derived from filing date, not period end (no amendment leak)
  * duplicate-accession conflict refused (not silently collapsed)
  * conflicting-filings refused (not silently chosen)
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from unittest.mock import patch

import data.filing_facts as ff
from data.filing_facts import (
    AmendmentRole,
    EligibilityResult,
    FilingFactObservation,
    FilingFactReasonCode,
    ResolvedFact,
    SecProvenance,
    check_eligibility,
    eligible_observations,
    extract_facts,
    resolve_observations,
)

UTC = timezone.utc
SHA = "a" * 64
ACCN_10K = "0000320193-23-000106"
ACCN_10KA = "0000320193-24-000010"


def _payload(entries, cik=320193, concept="Revenues", unit="USD"):
    return {"cik": cik, "facts": {"us-gaap": {concept: {"units": {unit: entries}}}}}


def _entry(**kw):
    base = {"accn": ACCN_10K, "fy": 2023, "fp": "FY", "form": "10-K",
            "filed": "2023-11-03", "start": "2022-09-25", "end": "2023-09-30",
            "val": 383285000000, "frame": "CY2023"}
    base.update(kw)
    return base


def _extract(entries):
    return extract_facts(_payload(entries), source_evidence_id="ev1", source_sha256=SHA)


def _obs(value=1.0, *, availability=None, form="10-K", filed=date(2023, 11, 3),
         period_end=date(2023, 9, 30), accn=ACCN_10K):
    p = SecProvenance(cik="0000320193", accession_number=accn, form=form,
                      filed=filed, period_end=period_end, concept="Revenues",
                      unit="USD", source_evidence_id="e", source_sha256=SHA)
    return FilingFactObservation(provenance=p, value=value, availability=availability)


# --------------------------------------------------------------- mutation 1
def test_period_end_substitution_guard_is_load_bearing():
    """Disable the filed==period_end refusal: a period-end substitution becomes a
    valid filing date — the classic look-ahead defect."""
    res = _extract([_entry(filed="2023-09-30", end="2023-09-30")])
    assert not res.ok
    assert FilingFactReasonCode.PERIOD_END_SUBSTITUTED.value in res.refused_codes()

    original = SecProvenance.issues

    def issues_without_guard(self):
        return tuple(i for i in original(self)
                     if i.code is not FilingFactReasonCode.PERIOD_END_SUBSTITUTED)

    # Isolate the period-end guard: the availability-consistency guard would
    # otherwise independently refuse this fact (filed==end means the filing-derived
    # floor is one day later than the extraction-computed availability).
    with patch.object(SecProvenance, "issues", issues_without_guard), \
            patch.object(ff, "_availability_issue", lambda observation: None):
        res2 = _extract([_entry(filed="2023-09-30", end="2023-09-30")])
    assert res2.ok, "period-end substitution guard is dead — period end admitted as filing date"


# --------------------------------------------------------------- mutation 2
def test_missing_filing_date_guard_is_load_bearing():
    """Disable the missing-filing-date refusal: a fact with no filing date is
    admitted with unknown availability."""
    res = _extract([_entry(filed=None)])
    assert not res.ok
    assert FilingFactReasonCode.FILING_DATE_MISSING.value in res.refused_codes()

    original = SecProvenance.issues

    def issues_without_guard(self):
        return tuple(i for i in original(self)
                     if i.code is not FilingFactReasonCode.FILING_DATE_MISSING)

    # Isolate the filing-date guard: without a filing date the availability floor is
    # uncomputable, so the availability guard would otherwise also refuse the fact
    # (AVAILABILITY_UNRESOLVABLE). Disable it to show the filing-date guard alone is
    # what refuses an undated fact.
    with patch.object(SecProvenance, "issues", issues_without_guard), \
            patch.object(ff, "_availability_issue", lambda observation: None):
        res2 = _extract([_entry(filed=None)])
    assert res2.ok, "filing-date guard is dead — a fact with no filing date was admitted"
    assert res2.observations[0].availability is None


# --------------------------------------------------------------- mutation 3
def test_malformed_accession_guard_is_load_bearing():
    """Disable accession validation: a malformed accession is accepted, so the
    fact cannot be traced to a real filing."""
    res = _extract([_entry(accn="not-an-accession")])
    assert not res.ok
    assert FilingFactReasonCode.ACCESSION_MALFORMED.value in res.refused_codes()

    with patch.object(ff, "_is_accession", lambda x: True):
        res2 = _extract([_entry(accn="not-an-accession")])
    assert res2.ok, "accession guard is dead — malformed accession admitted"


# --------------------------------------------------------------- mutation 4
def test_unclassifiable_form_guard_is_load_bearing():
    """Disable form classification: an unknown form is silently treated as
    original, so amendment provenance cannot be trusted."""
    res = _extract([_entry(form="ZZ-9")])
    assert not res.ok
    assert FilingFactReasonCode.AMENDMENT_SCOPE_UNKNOWN.value in res.refused_codes()

    with patch.object(ff, "classify_form", lambda f: AmendmentRole.ORIGINAL):
        res2 = _extract([_entry(form="ZZ-9")])
    assert res2.ok, "form-classification guard is dead — unknown form admitted as original"


# --------------------------------------------------------------- mutation 5
def test_non_finite_value_guard_is_load_bearing():
    """Disable the non-finite value check: NaN/inf becomes a usable fact."""
    bad = _obs(value=float("nan"), availability=datetime(2023, 11, 6, tzinfo=UTC))
    assert any(i.code is FilingFactReasonCode.VALUE_NON_FINITE for i in bad.issues())

    original = FilingFactObservation.issues

    def issues_without_value_guard(self):
        return tuple(i for i in original(self)
                     if i.code not in (FilingFactReasonCode.VALUE_MISSING,
                                       FilingFactReasonCode.VALUE_NON_FINITE))

    with patch.object(FilingFactObservation, "issues", issues_without_value_guard):
        bad2 = _obs(value=float("nan"), availability=datetime(2023, 11, 6, tzinfo=UTC))
        admitted = bad2.ok  # capture inside the patch: ok re-runs issues() on access
    assert admitted, "non-finite value guard is dead — NaN admitted as a fact"


# --------------------------------------------------------------- mutation 6
def test_naive_timestamp_guard_is_load_bearing():
    """Disable the naive-timestamp refusal: a timezone-less comparison silently
    passes as eligible (UTC assumed)."""
    o = _obs(availability=datetime(2023, 11, 4))  # naive availability
    cutoff = datetime(2023, 12, 1)                # naive cutoff
    res = check_eligibility(o, cutoff)
    assert not res.eligible
    assert FilingFactReasonCode.NAIVE_TIMESTAMP.value in res.codes()

    original = check_eligibility

    def check_without_naive_guard(observation, information_cutoff):
        r = original(observation, information_cutoff)
        remaining = tuple(i for i in r.issues
                          if i.code is not FilingFactReasonCode.NAIVE_TIMESTAMP)
        return EligibilityResult(eligible=not remaining, issues=remaining, availability=r.availability)

    with patch.object(ff, "check_eligibility", check_without_naive_guard):
        res2 = check_without_naive_guard(o, cutoff)
    assert res2.eligible, "naive-timestamp guard is dead — timezone-less comparison admitted"


# --------------------------------------------------------------- mutation 7
def test_future_information_guard_is_load_bearing():
    """Disable the availability>cutoff check: a fact filed after the cutoff is
    used before it was public — the core look-ahead leak."""
    o = _extract([_entry(filed="2023-11-03")]).observations[0]
    cutoff = datetime(2023, 11, 1, tzinfo=UTC)
    res = check_eligibility(o, cutoff)
    assert not res.eligible
    assert FilingFactReasonCode.FUTURE_INFORMATION.value in res.codes()

    original = check_eligibility

    def check_without_future_guard(observation, information_cutoff):
        r = original(observation, information_cutoff)
        remaining = tuple(i for i in r.issues
                          if i.code is not FilingFactReasonCode.FUTURE_INFORMATION)
        return EligibilityResult(eligible=not remaining, issues=remaining, availability=r.availability)

    with patch.object(ff, "check_eligibility", check_without_future_guard):
        res2 = check_without_future_guard(o, cutoff)
    assert res2.eligible, "future-information guard is dead — a pre-publication fact was used"


# --------------------------------------------------------------- mutation 8
def test_availability_from_filing_not_period_end_guard_is_load_bearing():
    """If availability were derived from the period end instead of the filing
    date, a later amendment would leak into an earlier snapshot. Simulate that by
    pinning availability to the period end and observe the leak."""
    entries = [
        _entry(accn=ACCN_10K, form="10-K", filed="2023-11-03", val=100),
        _entry(accn=ACCN_10KA, form="10-K/A", filed="2024-02-15", val=110),
    ]
    res = _extract(entries)
    cutoff = datetime(2023, 12, 1, tzinfo=UTC)

    # Real path: only the original is eligible before the amendment.
    eligible = [v for v in eligible_observations(res.observations, cutoff) if v.result.eligible]
    assert len(eligible) == 1
    assert eligible[0].observation.accession_number == ACCN_10K

    # Mutated path: availability derived from the (shared) period end.
    period_end_avail = datetime(2023, 9, 30, 23, 59, tzinfo=UTC)
    with patch.object(ff, "availability_for", lambda filed, **kw: period_end_avail):
        res2 = _extract(entries)
        leaked = [v for v in eligible_observations(res2.observations, cutoff) if v.result.eligible]
    assert len(leaked) == 2, "availability guard is dead — amendment leaked into the earlier snapshot"


# --------------------------------------------------------------- mutation 9
def test_duplicate_accession_conflict_guard_is_load_bearing():
    """Disable conflict detection (silently pick one): the same accession holding
    two different values is admitted instead of refused."""
    entries = [_entry(accn=ACCN_10K, val=100), _entry(accn=ACCN_10K, val=200)]
    res = _extract(entries)
    real = resolve_observations(res.observations)
    assert not real[0].ok
    assert FilingFactReasonCode.DUPLICATE_ACCESSION_CONFLICT.value in real[0].codes()

    def naive_resolve(observations):
        groups = {}
        for o in observations:
            groups[(o.concept, o.unit, o.period_end)] = o  # last wins — the defect
        return tuple(ResolvedFact(c, u, p, observation=o, issues=(), candidates=())
                     for (c, u, p), o in groups.items())

    with patch.object(ff, "resolve_observations", naive_resolve):
        mutated = naive_resolve(res.observations)
    assert mutated[0].ok, "duplicate-accession guard is dead — conflicting values silently collapsed"


# --------------------------------------------------------------- mutation 10
def test_conflicting_filings_guard_is_load_bearing():
    """Disable conflict detection: original vs amendment with different values is
    silently resolved to one instead of refused (would be look-ahead by preferring
    the later filing)."""
    entries = [
        _entry(accn=ACCN_10K, form="10-K", filed="2023-11-03", val=100),
        _entry(accn=ACCN_10KA, form="10-K/A", filed="2024-02-15", val=200),
    ]
    res = _extract(entries)
    real = resolve_observations(res.observations)
    assert not real[0].ok
    assert FilingFactReasonCode.CONFLICTING_FILINGS.value in real[0].codes()

    def naive_resolve(observations):
        groups = {}
        for o in observations:
            groups[(o.concept, o.unit, o.period_end)] = o  # last (latest) wins
        return tuple(ResolvedFact(c, u, p, observation=o, issues=(), candidates=())
                     for (c, u, p), o in groups.items())

    with patch.object(ff, "resolve_observations", naive_resolve):
        mutated = naive_resolve(res.observations)
    assert mutated[0].ok, "conflict guard is dead — a conflicting value was silently chosen"
    assert mutated[0].observation.value == 200  # the later (look-ahead) value


# ===========================================================================
# T18-A03-M2-FIX1 — mutation tests for availability integrity
# ===========================================================================
def _fix1_prov(filed=date(2024, 2, 15), period_end=date(2023, 12, 31)):
    return SecProvenance(cik="0000320193", accession_number=ACCN_10K, form="10-K",
                         filed=filed, period_end=period_end, concept="Revenues",
                         unit="USD", source_evidence_id="e", source_sha256=SHA)


def _fix1_obs(availability, *, policy=None, filed=date(2024, 2, 15), value=1.0):
    if policy is None:
        policy = ff.FilingAvailabilityPolicy.CONSERVATIVE_NEXT_UTC_DAY
    return FilingFactObservation(provenance=_fix1_prov(filed=filed), value=value,
                                 availability=availability, availability_policy=policy)


# --------------------------------------------------------------- mutation A1
def test_availability_consistency_guard_is_load_bearing():
    """Disable the 'availability >= filing-derived floor' check: a forged early
    availability (filed 2024, availability 2023) is then admitted."""
    forged = datetime(2023, 2, 15, tzinfo=UTC)
    o = _fix1_obs(forged)
    assert not o.ok
    assert FilingFactReasonCode.AVAILABILITY_BEFORE_FILING in [i.code for i in o.issues()]

    # MUTATE the real production guard: make _availability_issue skip the
    # floor comparison (return None unless a more basic defect is present).
    original = ff._availability_issue

    def mutated(observation):
        issue = original(observation)
        if issue is not None and issue.code is FilingFactReasonCode.AVAILABILITY_BEFORE_FILING:
            return None
        return issue

    with patch.object(ff, "_availability_issue", mutated):
        admitted = _fix1_obs(forged).ok  # capture inside patch (.ok re-runs issues())
    assert admitted, "availability-consistency guard is dead — forged early availability admitted"


# --------------------------------------------------------------- mutation A2
def test_missing_availability_guard_is_load_bearing():
    """Disable the 'availability is present' check: an observation with no
    availability becomes valid."""
    o = _fix1_obs(None)
    assert not o.ok
    assert FilingFactReasonCode.AVAILABILITY_MISSING in [i.code for i in o.issues()]

    original = ff._availability_issue

    def mutated(observation):
        issue = original(observation)
        if issue is not None and issue.code is FilingFactReasonCode.AVAILABILITY_MISSING:
            return None
        return issue

    with patch.object(ff, "_availability_issue", mutated):
        admitted = _fix1_obs(None).ok
    assert admitted, "missing-availability guard is dead — an observation with no availability is valid"


# --------------------------------------------------------------- mutation A3
def test_availability_policy_type_guard_is_load_bearing():
    """Disable the policy runtime-type check: a malformed policy (e.g. an arbitrary
    object) bypasses validation."""
    floor = ff.availability_for(date(2024, 2, 15))
    o = _fix1_obs(floor, policy=object())
    assert not o.ok
    assert FilingFactReasonCode.AVAILABILITY_POLICY_INVALID in [i.code for i in o.issues()]

    original = ff._availability_issue

    def mutated(observation):
        issue = original(observation)
        if issue is not None and issue.code is FilingFactReasonCode.AVAILABILITY_POLICY_INVALID:
            return None
        return issue

    with patch.object(ff, "_availability_issue", mutated):
        admitted = _fix1_obs(floor, policy=object()).ok
    assert admitted, "availability-policy type guard is dead — a malformed policy bypasses validation"


# --------------------------------------------------------------- mutation B1
def test_timezone_unavailable_safety_is_load_bearing():
    """Restore the old unsafe UTC-midnight fallback: with no tz database,
    availability_for returns next-day 00:00 UTC instead of refusing, and the fact
    is silently admitted with a too-early availability."""
    from datetime import time as _time
    from datetime import timedelta as _td

    # Sanity: with the real code and no tz, availability is unresolvable.
    with patch.object(ff, "_edgar_tz", lambda: None):
        assert ff.availability_for(date(2024, 2, 15)) is None
        res = _extract([_entry()])
    assert not res.ok
    assert FilingFactReasonCode.AVAILABILITY_UNRESOLVABLE.value in res.refused_codes()

    # MUTATE the real production function: reintroduce the unsafe fallback.
    def unsafe_availability_for(filed, *, policy=None, filing_timestamp=None):
        if not ff._is_date(filed):
            return None
        if filing_timestamp is not None:
            return filing_timestamp if ff._is_aware(filing_timestamp) else None
        tz = ff._edgar_tz()
        if tz is None:
            # The exact defect FIX1 removed: next-day 00:00 UTC (4-5h too early).
            return datetime.combine(filed + _td(days=1), _time.min, tzinfo=UTC)
        end = datetime.combine(filed + _td(days=1), _time.min, tzinfo=tz)
        return end.astimezone(UTC)

    with patch.object(ff, "_edgar_tz", lambda: None), \
            patch.object(ff, "availability_for", unsafe_availability_for):
        res2 = _extract([_entry()])
    assert res2.ok, "timezone-unavailable safety is dead — fact admitted with a guessed UTC-midnight instant"
    # And the admitted availability is exactly the unsafe 00:00 UTC instant.
    assert res2.observations[0].availability == datetime(2023, 11, 4, 0, 0, tzinfo=UTC)
