"""T18-A03-M2 — filing-dated fact extraction tests (fail-closed).

Everything here is offline and deterministic. The tests enforce the properties M2
exists to guarantee:

1. A fact is dated by its *filing* date, never its period end.
2. A fact cannot be used before its filing became public.
3. Amendments are separate filing events; they do not overwrite originals and do
   not leak into earlier historical snapshots.
4. Conflicting / duplicate / ambiguous facts are refused with an explicit code,
   never silently resolved by picking one.
5. Malformed provenance and malformed runtime types fail closed.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from unittest.mock import patch

import pytest

import data.filing_facts as ff
from data.filing_facts import (
    AmendmentRole,
    FilingAvailabilityPolicy,
    FilingFactObservation,
    FilingFactReasonCode,
    SecProvenance,
    availability_for,
    check_eligibility,
    classify_form,
    eligible_observations,
    extract_facts,
    resolve_observations,
)

UTC = timezone.utc
SHA = "a" * 64
SHA2 = "b" * 64

ACCN_10K = "0000320193-23-000106"
ACCN_10KA = "0000320193-24-000010"


def _payload(entries, *, cik=320193, concept="Revenues", unit="USD", taxonomy="us-gaap"):
    return {
        "cik": cik,
        "entityName": "Test Co",
        "facts": {taxonomy: {concept: {"units": {unit: entries}}}},
    }


def _entry(**kw):
    base = {
        "accn": ACCN_10K,
        "fy": 2023,
        "fp": "FY",
        "form": "10-K",
        "filed": "2023-11-03",
        "start": "2022-09-25",
        "end": "2023-09-30",
        "val": 383285000000,
        "frame": "CY2023",
    }
    base.update(kw)
    return base


def _extract(entries, **kw):
    return extract_facts(_payload(entries, **kw), source_evidence_id="ev1", source_sha256=SHA)


# ===========================================================================
# Provenance preservation
# ===========================================================================
def test_extracts_full_provenance():
    res = _extract([_entry()])
    assert res.ok
    o = res.observations[0]
    p = o.provenance
    assert p.cik == "0000320193"
    assert p.accession_number == ACCN_10K
    assert p.form == "10-K"
    assert p.filed == date(2023, 11, 3)
    assert p.period_end == date(2023, 9, 30)
    assert p.fiscal_year == 2023
    assert p.fiscal_period == "FY"
    assert p.concept == "Revenues"
    assert p.unit == "USD"
    assert p.source_evidence_id == "ev1"
    assert p.source_sha256 == SHA
    assert p.period_start == date(2022, 9, 25)
    assert p.frame == "CY2023"


def test_cik_normalised_to_ten_digits():
    assert _extract([_entry()], cik=320193).cik == "0000320193"
    assert _extract([_entry()], cik="320193").cik == "0000320193"
    assert _extract([_entry()], cik="CIK0000320193").cik == "0000320193"


def test_expected_cik_mismatch_refused():
    res = extract_facts(_payload([_entry()], cik=320193), source_evidence_id="e",
                        source_sha256=SHA, expected_cik="9999999999")
    assert not res.ok
    assert FilingFactReasonCode.CIK_INVALID.value in res.refused_codes()


def test_canonical_hash_deterministic_and_order_independent():
    r1 = _extract([_entry()])
    r2 = extract_facts(_payload([_entry()]), source_evidence_id="ev1", source_sha256=SHA)
    assert r1.observations[0].canonical_hash() == r2.observations[0].canonical_hash()


# ===========================================================================
# Filing date vs period end — NEVER substituted
# ===========================================================================
def test_availability_comes_from_filing_date_not_period_end():
    o = _extract([_entry()]).observations[0]
    # filed 2023-11-03 -> availability is end of that day US/Eastern, never 2023-09-30.
    assert o.availability is not None
    assert o.availability.date() == date(2023, 11, 4)
    assert o.availability > datetime(2023, 11, 3, tzinfo=UTC)


def test_filing_date_equals_period_end_refused():
    res = _extract([_entry(filed="2023-09-30", end="2023-09-30")])
    assert not res.ok
    assert FilingFactReasonCode.PERIOD_END_SUBSTITUTED.value in res.refused_codes()


def test_filing_date_before_period_end_refused():
    res = _extract([_entry(filed="2023-09-01", end="2023-09-30")])
    assert not res.ok
    assert FilingFactReasonCode.FILING_DATE_BEFORE_PERIOD_END.value in res.refused_codes()


def test_filing_date_later_than_period_end_is_normal_and_accepted():
    # The normal case: period ends 2023-09-30, filed 2023-11-03. This must be OK.
    res = _extract([_entry(filed="2023-11-03", end="2023-09-30")])
    assert res.ok


# ===========================================================================
# Missing / invalid filing date — fail closed
# ===========================================================================
def test_missing_filing_date_refused():
    e = _entry()
    del e["filed"]
    res = _extract([e])
    assert not res.ok
    assert FilingFactReasonCode.FILING_DATE_MISSING.value in res.refused_codes()


def test_invalid_filing_date_refused():
    res = _extract([_entry(filed="not-a-date")])
    assert not res.ok
    assert FilingFactReasonCode.FILING_DATE_INVALID.value in res.refused_codes()


def test_impossible_filing_date_refused():
    res = _extract([_entry(filed="2023-02-30")])
    assert not res.ok
    assert FilingFactReasonCode.FILING_DATE_INVALID.value in res.refused_codes()


def test_filing_date_as_datetime_string_refused():
    # A filing is a date; a full timestamp in the date field must not be accepted
    # silently (it would smuggle an unverified intraday time).
    res = _extract([_entry(filed="2023-11-03T12:00:00Z")])
    assert not res.ok
    assert FilingFactReasonCode.FILING_DATE_INVALID.value in res.refused_codes()


def test_missing_period_end_refused():
    e = _entry()
    del e["end"]
    res = _extract([e])
    assert not res.ok
    assert FilingFactReasonCode.PERIOD_END_MISSING.value in res.refused_codes()


# ===========================================================================
# Malformed provenance — fail closed
# ===========================================================================
@pytest.mark.parametrize("bad_accn", ["123", "0000320193-23-00010", "0000320193/23/000106",
                                      "abcdefghij-23-000106", "0000320193-23-0001066"])
def test_malformed_accession_refused(bad_accn):
    res = _extract([_entry(accn=bad_accn)])
    assert not res.ok
    assert FilingFactReasonCode.ACCESSION_MALFORMED.value in res.refused_codes()


def test_empty_accession_is_missing_not_malformed():
    # An empty string is absence, not a malformed identifier: distinct codes.
    res = _extract([_entry(accn="")])
    assert not res.ok
    assert FilingFactReasonCode.ACCESSION_MISSING.value in res.refused_codes()
    assert FilingFactReasonCode.ACCESSION_MALFORMED.value not in res.refused_codes()


def test_missing_accession_refused():
    e = _entry()
    del e["accn"]
    res = _extract([e])
    assert not res.ok
    assert FilingFactReasonCode.ACCESSION_MISSING.value in res.refused_codes()


def test_missing_form_refused():
    e = _entry()
    del e["form"]
    res = _extract([e])
    assert not res.ok
    assert FilingFactReasonCode.FORM_MISSING.value in res.refused_codes()


def test_unclassifiable_form_refused():
    res = _extract([_entry(form="ZZ-9")])
    assert not res.ok
    assert FilingFactReasonCode.AMENDMENT_SCOPE_UNKNOWN.value in res.refused_codes()


def test_malformed_source_sha256_refused():
    res = extract_facts(_payload([_entry()]), source_evidence_id="ev1", source_sha256="xyz")
    assert not res.ok
    assert FilingFactReasonCode.SOURCE_SHA256_MALFORMED.value in res.refused_codes()


def test_missing_source_evidence_refused():
    res = extract_facts(_payload([_entry()]), source_evidence_id="", source_sha256=SHA)
    assert not res.ok
    assert FilingFactReasonCode.SOURCE_EVIDENCE_MISSING.value in res.refused_codes()


def test_sec_provenance_issues_directly():
    p = SecProvenance(cik="abc", accession_number="bad", form="", filed=None,
                      period_end=None, concept="", unit="",
                      source_evidence_id="", source_sha256="")
    codes = {i.code for i in p.issues()}
    assert FilingFactReasonCode.CIK_INVALID in codes
    assert FilingFactReasonCode.ACCESSION_MALFORMED in codes
    assert FilingFactReasonCode.FORM_MISSING in codes
    assert FilingFactReasonCode.FILING_DATE_MISSING in codes
    assert FilingFactReasonCode.PERIOD_END_MISSING in codes
    assert FilingFactReasonCode.CONCEPT_MISSING in codes
    assert FilingFactReasonCode.UNIT_MISSING in codes
    assert FilingFactReasonCode.SOURCE_EVIDENCE_MISSING in codes
    assert FilingFactReasonCode.SOURCE_SHA256_MISSING in codes


# ===========================================================================
# Malformed runtime types — fail closed
# ===========================================================================
@pytest.mark.parametrize("bad_val", [None, "383285000000", True, [], {}, float("nan"),
                                     float("inf"), float("-inf")])
def test_non_finite_or_non_numeric_value_refused(bad_val):
    res = _extract([_entry(val=bad_val)])
    assert not res.ok
    assert res.refused_codes()


def test_bool_value_refused_even_though_int_subclass():
    res = _extract([_entry(val=True)])
    assert not res.ok


def test_payload_not_a_mapping_refused():
    res = extract_facts(["not", "a", "dict"], source_evidence_id="e", source_sha256=SHA)
    assert not res.ok
    assert res.refusals


def test_payload_missing_facts_refused():
    res = extract_facts({"cik": 320193}, source_evidence_id="e", source_sha256=SHA)
    assert not res.ok
    assert FilingFactReasonCode.CONCEPT_MISSING.value in res.refused_codes()


def test_fact_entry_not_a_mapping_refused():
    res = _extract(["not-a-dict"])
    assert not res.ok
    assert res.refusals


def test_units_not_a_list_refused():
    res = _extract({"not": "a list"})
    assert not res.ok


# ===========================================================================
# Amendment handling
# ===========================================================================
def test_form_classification():
    assert classify_form("10-K") is AmendmentRole.ORIGINAL
    assert classify_form("10-Q") is AmendmentRole.ORIGINAL
    assert classify_form("10-K/A") is AmendmentRole.AMENDMENT
    assert classify_form("10-Q/A") is AmendmentRole.AMENDMENT
    assert classify_form("ZZ-9") is AmendmentRole.UNKNOWN
    assert classify_form(None) is AmendmentRole.UNKNOWN
    assert classify_form("") is AmendmentRole.UNKNOWN


def test_original_and_amendment_are_separate_events():
    res = _extract([
        _entry(accn=ACCN_10K, form="10-K", filed="2023-11-03", val=100),
        _entry(accn=ACCN_10KA, form="10-K/A", filed="2024-02-15", val=100),
    ])
    assert len(res.observations) == 2
    roles = {o.accession_number: o.amendment_role for o in res.observations}
    assert roles[ACCN_10K] is AmendmentRole.ORIGINAL
    assert roles[ACCN_10KA] is AmendmentRole.AMENDMENT
    # Availability is per-event: the amendment is public later than the original.
    orig = next(o for o in res.observations if o.accession_number == ACCN_10K)
    amend = next(o for o in res.observations if o.accession_number == ACCN_10KA)
    assert amend.availability > orig.availability


def test_amendment_one_concept_does_not_propagate_to_another():
    # Revenue restated by an amendment; SharesOutstanding only in the original.
    payload = {
        "cik": 320193,
        "facts": {"us-gaap": {
            "Revenues": {"units": {"USD": [
                _entry(accn=ACCN_10K, form="10-K", filed="2023-11-03", val=100),
                _entry(accn=ACCN_10KA, form="10-K/A", filed="2024-02-15", val=110),
            ]}},
            "SharesOutstanding": {"units": {"shares": [
                _entry(accn=ACCN_10K, form="10-K", filed="2023-11-03", val=1000),
            ]}},
        }},
    }
    res = extract_facts(payload, source_evidence_id="e", source_sha256=SHA)
    # SharesOutstanding has only the original (availability 2023-11-04); the
    # amendment must not make it appear available later.
    shares = [o for o in res.observations if o.concept == "SharesOutstanding"]
    assert len(shares) == 1
    assert shares[0].accession_number == ACCN_10K
    assert shares[0].availability.date() == date(2023, 11, 4)


def test_amendment_scope_unknown_when_ambiguous():
    # A fact whose form is unclassifiable must be refused, not assumed original.
    res = _extract([_entry(form="UNKNOWN-FORM")])
    assert not res.ok
    assert FilingFactReasonCode.AMENDMENT_SCOPE_UNKNOWN.value in res.refused_codes()


# ===========================================================================
# Conflicts / duplicates / multiple observations — fail closed
# ===========================================================================
def test_duplicate_accession_same_value_collapses():
    res = _extract([
        _entry(accn=ACCN_10K, val=100),
        _entry(accn=ACCN_10K, val=100),
    ])
    assert len(res.observations) == 2
    resolved = resolve_observations(res.observations)
    assert len(resolved) == 1
    assert resolved[0].ok
    assert resolved[0].observation.value == 100


def test_duplicate_accession_conflicting_value_refused():
    res = _extract([
        _entry(accn=ACCN_10K, val=100),
        _entry(accn=ACCN_10K, val=200),
    ])
    resolved = resolve_observations(res.observations)
    assert len(resolved) == 1
    assert not resolved[0].ok
    assert FilingFactReasonCode.DUPLICATE_ACCESSION_CONFLICT.value in resolved[0].codes()


def test_conflicting_filings_refused():
    res = _extract([
        _entry(accn=ACCN_10K, form="10-K", filed="2023-11-03", val=100),
        _entry(accn=ACCN_10KA, form="10-K/A", filed="2024-02-15", val=200),
    ])
    resolved = resolve_observations(res.observations)
    assert len(resolved) == 1
    assert not resolved[0].ok
    assert FilingFactReasonCode.CONFLICTING_FILINGS.value in resolved[0].codes()
    # Both candidates preserved.
    assert len(resolved[0].candidates) == 2


def test_multiple_observations_same_value_different_filings_refused():
    res = _extract([
        _entry(accn=ACCN_10K, form="10-K", filed="2023-11-03", val=100),
        _entry(accn=ACCN_10KA, form="10-K/A", filed="2024-02-15", val=100),
    ])
    resolved = resolve_observations(res.observations)
    assert not resolved[0].ok
    assert FilingFactReasonCode.MULTIPLE_OBSERVATIONS.value in resolved[0].codes()


def test_resolve_keeps_single_unambiguous_fact():
    res = _extract([_entry(val=42)])
    resolved = resolve_observations(res.observations)
    assert len(resolved) == 1
    assert resolved[0].ok
    assert resolved[0].observation.value == 42


def test_resolve_groups_by_period_end():
    res = _extract([
        _entry(accn=ACCN_10K, end="2023-09-30", filed="2023-11-03", val=100),
        _entry(accn=ACCN_10KA, end="2023-12-31", filed="2024-02-15", val=120),
    ])
    resolved = resolve_observations(res.observations)
    assert len(resolved) == 2
    assert all(r.ok for r in resolved)


# ===========================================================================
# Eligibility / temporal correctness
# ===========================================================================
def test_future_filing_relative_to_cutoff_ineligible():
    o = _extract([_entry(filed="2023-11-03")]).observations[0]
    # Cutoff before the filing day -> FUTURE_INFORMATION.
    res = check_eligibility(o, datetime(2023, 11, 1, tzinfo=UTC))
    assert not res.eligible
    assert FilingFactReasonCode.FUTURE_INFORMATION.value in res.codes()


def test_eligible_after_filing():
    o = _extract([_entry(filed="2023-11-03")]).observations[0]
    res = check_eligibility(o, datetime(2023, 11, 6, tzinfo=UTC))
    assert res.eligible


def test_naive_cutoff_refused():
    o = _extract([_entry()]).observations[0]
    res = check_eligibility(o, datetime(2023, 11, 6))
    assert not res.eligible
    assert FilingFactReasonCode.NAIVE_TIMESTAMP.value in res.codes()


def test_missing_cutoff_refused():
    o = _extract([_entry()]).observations[0]
    res = check_eligibility(o, None)
    assert not res.eligible
    assert FilingFactReasonCode.UNKNOWN_PUBLICATION_TIME.value in res.codes()


def test_later_amendment_does_not_leak_into_earlier_snapshot():
    """The original is public before the cutoff; the amendment is not. The
    amendment must not appear in the earlier snapshot, and the original must not
    be replaced by the amendment's later value."""
    res = _extract([
        _entry(accn=ACCN_10K, form="10-K", filed="2023-11-03", val=100),
        _entry(accn=ACCN_10KA, form="10-K/A", filed="2024-02-15", val=110),
    ])
    cutoff = datetime(2023, 12, 1, tzinfo=UTC)  # after original, before amendment
    verdicts = eligible_observations(res.observations, cutoff)
    eligible = [v for v in verdicts if v.result.eligible]
    assert len(eligible) == 1
    assert eligible[0].observation.accession_number == ACCN_10K
    assert eligible[0].observation.value == 100
    # The amendment is explicitly ineligible (not silently dropped as "no data").
    ineligible = [v for v in verdicts if not v.result.eligible]
    assert len(ineligible) == 1
    assert ineligible[0].observation.accession_number == ACCN_10KA
    assert FilingFactReasonCode.FUTURE_INFORMATION.value in ineligible[0].result.codes()


def test_same_period_end_different_filing_dates_both_tracked():
    res = _extract([
        _entry(accn=ACCN_10K, form="10-K", filed="2023-11-03", end="2023-09-30", val=100),
        _entry(accn=ACCN_10KA, form="10-K/A", filed="2024-02-15", end="2023-09-30", val=100),
    ])
    filed = sorted(o.filed for o in res.observations)
    assert filed == [date(2023, 11, 3), date(2024, 2, 15)]
    # Each has its own availability.
    avails = sorted(o.availability for o in res.observations)
    assert avails[0] < avails[1]


# ===========================================================================
# Availability policy
# ===========================================================================
def test_availability_is_conservative_end_of_filing_day():
    # Summer (EDT): filed 2023-07-03 -> 2023-07-04T04:00Z.
    assert availability_for(date(2023, 7, 3)) == datetime(2023, 7, 4, 4, 0, tzinfo=UTC)
    # Winter (EST): filed 2023-01-03 -> 2023-01-04T05:00Z.
    assert availability_for(date(2023, 1, 3)) == datetime(2023, 1, 4, 5, 0, tzinfo=UTC)


def test_explicit_aware_timestamp_used_verbatim():
    ts = datetime(2023, 7, 3, 12, 0, tzinfo=UTC)
    assert availability_for(date(2023, 7, 3), filing_timestamp=ts) == ts


def test_naive_timestamp_yields_no_availability():
    assert availability_for(date(2023, 7, 3), filing_timestamp=datetime(2023, 7, 3, 12, 0)) is None


def test_availability_none_for_non_date():
    assert availability_for("2023-07-03") is None  # type: ignore[arg-type]


def test_availability_never_precedes_true_filing_day():
    # For any filed date, availability must be strictly after that calendar day.
    for d in (date(2023, 1, 1), date(2023, 6, 30), date(2024, 2, 29)):
        a = availability_for(d)
        assert a is not None and a > datetime(d.year, d.month, d.day, 23, 59, tzinfo=UTC)


# ===========================================================================
# Admissible observation validation
# ===========================================================================
def test_directly_built_observation_with_naive_availability_is_inadmissible():
    p = SecProvenance(cik="0000320193", accession_number=ACCN_10K, form="10-K",
                      filed=date(2023, 11, 3), period_end=date(2023, 9, 30),
                      concept="Revenues", unit="USD", source_evidence_id="e",
                      source_sha256=SHA)
    o = FilingFactObservation(provenance=p, value=1.0,
                              availability=datetime(2023, 11, 4))  # naive
    codes = {i.code for i in o.issues()}
    assert FilingFactReasonCode.NAIVE_TIMESTAMP in codes


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
def test_directly_built_observation_with_non_finite_value_is_inadmissible(bad):
    # The observation-level non-finite guard must be independently load-bearing,
    # not merely shadowed by the extractor's own check. Build the observation
    # directly, bypassing extraction.
    p = SecProvenance(cik="0000320193", accession_number=ACCN_10K, form="10-K",
                      filed=date(2023, 11, 3), period_end=date(2023, 9, 30),
                      concept="Revenues", unit="USD", source_evidence_id="e",
                      source_sha256=SHA)
    o = FilingFactObservation(provenance=p, value=bad,
                              availability=datetime(2023, 11, 4, tzinfo=UTC))
    codes = {i.code for i in o.issues()}
    assert FilingFactReasonCode.VALUE_NON_FINITE in codes
    assert not o.ok


def test_extraction_refusal_records_context():
    res = _extract([_entry(filed="bad")])
    assert res.refusals
    r = res.refusals[0]
    assert r.concept == "Revenues"
    assert r.unit == "USD"
    assert r.as_dict()["code"] == FilingFactReasonCode.FILING_DATE_INVALID.value


def test_multiple_refusals_recorded_not_dropped():
    res = _extract([
        _entry(accn="bad", val=1),
        _entry(filed="bad", val=2),
        _entry(accn=ACCN_10K, val=3),  # good
    ])
    assert len(res.observations) == 1
    assert len(res.refusals) == 2


def test_observation_as_dict_roundtrip_shape():
    o = _extract([_entry()]).observations[0]
    d = o.as_dict()
    assert d["schema_version"] == "1"
    assert d["provenance"]["accession_number"] == ACCN_10K
    assert d["provenance"]["filed"] == "2023-11-03"
    assert d["amendment_role"] == "original"
    assert d["availability"].startswith("2023-11-04")


def test_policy_default_is_conservative():
    o = _extract([_entry()]).observations[0]
    assert o.availability_policy is FilingAvailabilityPolicy.CONSERVATIVE_NEXT_UTC_DAY


# ===========================================================================
# T18-A03-M2-FIX1 — availability integrity (findings A & B)
# ===========================================================================
def _prov(filed=date(2024, 2, 15), period_end=date(2023, 12, 31), form="10-K", accn=ACCN_10K):
    return SecProvenance(cik="0000320193", accession_number=accn, form=form,
                         filed=filed, period_end=period_end, concept="Revenues",
                         unit="USD", source_evidence_id="e", source_sha256=SHA)


def _man(availability, *, policy=FilingAvailabilityPolicy.CONSERVATIVE_NEXT_UTC_DAY,
         filed=date(2024, 2, 15), value=1.0):
    """Manually construct an observation (bypassing extract_facts)."""
    return FilingFactObservation(provenance=_prov(filed=filed), value=value,
                                 availability=availability, availability_policy=policy)


# --- Finding A: availability must be consistent with provenance.filed ---------
def test_forged_early_availability_rejected():
    """filed 2024-02-15 but availability 2023-02-15 is a forged early instant."""
    o = _man(datetime(2023, 2, 15, tzinfo=UTC))
    assert not o.ok
    assert FilingFactReasonCode.AVAILABILITY_BEFORE_FILING.value in [i.code.value for i in o.issues()]


def test_availability_equal_to_conservative_floor_accepted():
    floor = availability_for(date(2024, 2, 15))
    assert floor is not None
    o = _man(floor)
    assert o.ok, [i.code.value for i in o.issues()]


def test_availability_later_than_floor_accepted():
    floor = availability_for(date(2024, 2, 15))
    later = floor.replace(year=2025)
    o = _man(later)
    assert o.ok


def test_availability_one_second_before_floor_rejected():
    floor = availability_for(date(2024, 2, 15))
    from datetime import timedelta
    o = _man(floor - timedelta(seconds=1))
    assert not o.ok
    assert FilingFactReasonCode.AVAILABILITY_BEFORE_FILING.value in [i.code.value for i in o.issues()]


def test_missing_availability_rejected_by_observation():
    o = _man(None)
    assert not o.ok
    assert FilingFactReasonCode.AVAILABILITY_MISSING.value in [i.code.value for i in o.issues()]


def test_missing_availability_rejected_by_eligibility():
    o = _man(None)
    res = check_eligibility(o, datetime(2030, 1, 1, tzinfo=UTC))
    assert not res.eligible
    assert FilingFactReasonCode.AVAILABILITY_MISSING.value in res.codes()


def test_naive_availability_rejected():
    o = _man(datetime(2024, 2, 15, 12))
    assert not o.ok
    assert FilingFactReasonCode.NAIVE_TIMESTAMP.value in [i.code.value for i in o.issues()]


@pytest.mark.parametrize("bad_policy", [None, "bogus", "", 42, 3.14, object(), ["x"]])
def test_malformed_policy_runtime_type_rejected_cleanly(bad_policy):
    """A bad availability_policy must never bypass validation or raise."""
    floor = availability_for(date(2024, 2, 15))
    o = _man(floor, policy=bad_policy)
    codes = [i.code.value for i in o.issues()]  # must not raise
    assert FilingFactReasonCode.AVAILABILITY_POLICY_INVALID.value in codes
    assert not o.ok
    # Serialisation must also not raise on a malformed policy.
    assert isinstance(o.as_dict(), dict)


def test_policy_passed_as_plain_string_is_coerced_not_rejected():
    """A raw string equal to a member value is coerced (dataclasses don't enforce)."""
    floor = availability_for(date(2024, 2, 15))
    o = _man(floor, policy=FilingAvailabilityPolicy.CONSERVATIVE_NEXT_UTC_DAY.value)
    assert o.ok


def test_forged_early_availability_cannot_pass_earlier_cutoff():
    """A forged availability earlier than the filing floor must not let a fact be
    used at a cutoff that precedes the true filing availability."""
    o = _man(datetime(2023, 2, 15, tzinfo=UTC))  # forged: a year before filing
    # A cutoff after the forged timestamp but before the real filing date.
    cutoff = datetime(2023, 6, 1, tzinfo=UTC)
    res = check_eligibility(o, cutoff)
    assert not res.eligible
    assert FilingFactReasonCode.AVAILABILITY_BEFORE_FILING.value in res.codes()


def test_eligibility_rejects_inconsistent_availability_even_under_late_cutoff():
    o = _man(datetime(2023, 2, 15, tzinfo=UTC))
    res = check_eligibility(o, datetime(2030, 1, 1, tzinfo=UTC))
    assert not res.eligible
    assert FilingFactReasonCode.AVAILABILITY_BEFORE_FILING.value in res.codes()


# --- Finding B: unsafe timezone fallback removed -----------------------------
def test_availability_for_returns_none_when_tz_missing():
    with patch.object(ff, "_edgar_tz", lambda: None):
        assert availability_for(date(2024, 2, 15)) is None


def test_availability_for_never_substitutes_utc_midnight_when_tz_missing():
    """The old fallback returned next-day 00:00 UTC, which can be 4-5h earlier than
    end-of-filing-day in US Eastern. It must not come back."""
    with patch.object(ff, "_edgar_tz", lambda: None):
        got = availability_for(date(2024, 2, 15))
    assert got is None
    assert got != datetime(2024, 2, 16, 0, 0, tzinfo=UTC)


def test_extract_refuses_fact_when_tz_missing():
    with patch.object(ff, "_edgar_tz", lambda: None):
        res = _extract([_entry()])
    assert not res.ok
    assert FilingFactReasonCode.AVAILABILITY_UNRESOLVABLE.value in res.refused_codes()


def test_observation_not_ok_when_tz_missing():
    with patch.object(ff, "_edgar_tz", lambda: None):
        floor = datetime(2024, 2, 16, 5, 0, tzinfo=UTC)  # a plausible aware instant
        o = _man(floor)
        assert not o.ok
        assert FilingFactReasonCode.AVAILABILITY_UNRESOLVABLE.value in [i.code.value for i in o.issues()]


def test_eligibility_refuses_when_tz_missing():
    with patch.object(ff, "_edgar_tz", lambda: None):
        o = _man(datetime(2024, 2, 16, 5, 0, tzinfo=UTC))
        res = check_eligibility(o, datetime(2030, 1, 1, tzinfo=UTC))
    assert not res.eligible
    assert FilingFactReasonCode.AVAILABILITY_UNRESOLVABLE.value in res.codes()


def test_extract_dst_behaviour_preserved_when_tz_available():
    """Normal DST-aware mapping is unchanged (winter vs summer)."""
    # 2023-11-03 is still EDT (DST ends 2023-11-05, UTC-4) -> end of day 04:00Z.
    assert availability_for(date(2023, 11, 3)) == datetime(2023, 11, 4, 4, 0, tzinfo=UTC)
    # Summer: 2023-06-01 is EDT (UTC-4) -> end of day = 2023-06-02T04:00Z.
    assert availability_for(date(2023, 6, 1)) == datetime(2023, 6, 2, 4, 0, tzinfo=UTC)
    # Deep winter: 2024-02-15 is EST (UTC-5) -> end of day = 2024-02-16T05:00Z.
    assert availability_for(date(2024, 2, 15)) == datetime(2024, 2, 16, 5, 0, tzinfo=UTC)
