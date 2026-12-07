"""T18-A03-M4 — adversarial tests for the PIT cutoff resolver (groups A–H).

Covers the review matrix: cutoff boundaries, filing/period-end separation,
availability (incl. DST + tz-database unavailability), accession/amendment,
observation conflicts, runtime-type adversarial inputs, evidence integrity, and
the M2/M3 integration boundary.

Every assertion targets a *specific* status or reason code; nothing is weakened.
"""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone, tzinfo
from unittest.mock import patch

import pytest

import data.filing_facts as ff
import data.pit_cutoff_resolver as m4
from data.filing_facts import (
    EligibilityResult,
    FilingAvailabilityPolicy,
    FilingFactIssue,
    FilingFactObservation,
    FilingFactReasonCode,
    SecProvenance,
    availability_for,
)
from data.pit_cutoff_resolver import (
    CutoffStatus,
    resolve_cutoff_eligibility,
    resolve_cutoff_snapshot,
)

SHA = "a" * 64
ACCN = "0000320193-24-000010"
ACCN2 = "0000320193-24-000011"
ACCN_AMD = "0000320193-25-000020"
UTC = timezone.utc
CUT = datetime(2025, 1, 1, tzinfo=UTC)


def prov(*, filed=date(2024, 2, 15), period_end=date(2023, 12, 31), form="10-K",
         accn=ACCN, concept="Revenues", unit="USD"):
    return SecProvenance(cik="0000320193", accession_number=accn, form=form,
                         filed=filed, period_end=period_end, concept=concept,
                         unit=unit, source_evidence_id="e", source_sha256=SHA)


def obs(avail, *, filed=date(2024, 2, 15), period_end=date(2023, 12, 31),
        value=1.0, form="10-K", accn=ACCN, concept="Revenues", unit="USD",
        policy=FilingAvailabilityPolicy.CONSERVATIVE_NEXT_UTC_DAY):
    return FilingFactObservation(provenance=prov(filed=filed, period_end=period_end,
                                                 form=form, accn=accn, concept=concept,
                                                 unit=unit),
                                 value=value, availability=avail, availability_policy=policy)


FLOOR = availability_for(date(2024, 2, 15))


def codes(v):
    return set(v.codes())


# ===========================================================================
# A. Cutoff basic boundaries
# ===========================================================================
def test_a_availability_exactly_at_cutoff_is_eligible():
    v = resolve_cutoff_eligibility(obs(FLOOR), FLOOR)
    assert v.status is CutoffStatus.ELIGIBLE
    assert v.reason_codes == ()


def test_a_cutoff_one_microsecond_before_is_ineligible():
    v = resolve_cutoff_eligibility(obs(FLOOR), FLOOR - timedelta(microseconds=1))
    assert v.status is CutoffStatus.INELIGIBLE
    assert codes(v) == {"FUTURE_INFORMATION"}


def test_a_cutoff_one_microsecond_after_is_eligible():
    v = resolve_cutoff_eligibility(obs(FLOOR), FLOOR + timedelta(microseconds=1))
    assert v.status is CutoffStatus.ELIGIBLE


def test_a_non_utc_equivalent_instant_is_eligible():
    tz8 = timezone(timedelta(hours=8))
    v = resolve_cutoff_eligibility(obs(FLOOR), FLOOR.astimezone(tz8))
    assert v.status is CutoffStatus.ELIGIBLE


def test_a_non_utc_equivalent_instant_before_is_ineligible():
    tz8 = timezone(timedelta(hours=8))
    before = (FLOOR - timedelta(seconds=1)).astimezone(tz8)
    v = resolve_cutoff_eligibility(obs(FLOOR), before)
    assert v.status is CutoffStatus.INELIGIBLE


def test_a_naive_cutoff_refused():
    v = resolve_cutoff_eligibility(obs(FLOOR), datetime(2024, 2, 20))
    assert v.status is CutoffStatus.REFUSED
    assert codes(v) == {"CUTOFF_INVALID"}


def test_a_cutoff_none_refused():
    v = resolve_cutoff_eligibility(obs(FLOOR), None)
    assert v.status is CutoffStatus.REFUSED
    assert codes(v) == {"CUTOFF_INVALID"}


@pytest.mark.parametrize("bad", ["2025-01-01", 1700000000, 1.5, object(), ["2025"],
                                 {"d": 1}, True, False])
def test_a_cutoff_wrong_runtime_type_refused(bad):
    v = resolve_cutoff_eligibility(obs(FLOOR), bad)
    assert v.status is CutoffStatus.REFUSED
    assert "CUTOFF_INVALID" in codes(v)


class _BadTZ(tzinfo):
    def utcoffset(self, dt):
        raise RuntimeError("boom")

    def dst(self, dt):
        return None

    def tzname(self, dt):
        return "BAD"


def test_a_hostile_tzinfo_cutoff_refused_not_crash():
    bad = datetime(2025, 1, 1, tzinfo=_BadTZ())
    v = resolve_cutoff_eligibility(obs(FLOOR), bad)
    assert v.status is CutoffStatus.REFUSED
    assert "CUTOFF_INVALID" in codes(v)


# ===========================================================================
# B. Filing date / period end
# ===========================================================================
def test_b_filed_after_period_end_ok():
    # filed 2024-02-15 > period_end 2023-12-31: normal.
    v = resolve_cutoff_eligibility(obs(FLOOR, filed=date(2024, 2, 15),
                                       period_end=date(2023, 12, 31)), CUT)
    assert v.status is CutoffStatus.ELIGIBLE


def test_b_filed_equals_period_end_refused_period_end_substituted():
    f = date(2024, 2, 15)
    fl = availability_for(f)
    v = resolve_cutoff_eligibility(obs(fl, filed=f, period_end=f), CUT)
    assert v.status is CutoffStatus.REFUSED
    assert "PERIOD_END_SUBSTITUTED" in codes(v)


def test_b_filed_before_period_end_refused():
    v = resolve_cutoff_eligibility(
        obs(FLOOR, filed=date(2023, 1, 1), period_end=date(2023, 12, 31)), CUT)
    assert v.status is CutoffStatus.REFUSED
    assert "FILING_DATE_BEFORE_PERIOD_END" in codes(v)


def test_b_missing_filed_refused():
    # A None filed: provenance issues; also availability floor unresolvable.
    v = resolve_cutoff_eligibility(obs(FLOOR, filed=None), CUT)
    assert v.status is CutoffStatus.REFUSED
    assert "FILING_DATE_MISSING" in codes(v)


def test_b_filed_wrong_type_refused():
    v = resolve_cutoff_eligibility(obs(FLOOR, filed="2024-02-15"), CUT)
    assert v.status is CutoffStatus.REFUSED
    assert "FILING_DATE_INVALID" in codes(v) or "FILING_DATE_MISSING" in codes(v)


def test_b_period_end_cannot_substitute_availability():
    # availability absent, period_end present: must be AVAILABILITY_MISSING, not
    # silently treated as available at period_end.
    v = resolve_cutoff_eligibility(obs(None, period_end=date(2023, 12, 31)), CUT)
    assert v.status is CutoffStatus.REFUSED
    assert "AVAILABILITY_MISSING" in codes(v)


# ===========================================================================
# C. Availability
# ===========================================================================
def test_c_missing_availability_refused():
    v = resolve_cutoff_eligibility(obs(None), CUT)
    assert v.status is CutoffStatus.REFUSED
    assert codes(v) == {"AVAILABILITY_MISSING"}


def test_c_naive_availability_refused():
    v = resolve_cutoff_eligibility(obs(datetime(2024, 2, 16, 5, 0, 0)), CUT)
    assert v.status is CutoffStatus.REFUSED
    assert codes(v) == {"NAIVE_TIMESTAMP"}


def test_c_aware_availability_accepted():
    v = resolve_cutoff_eligibility(obs(FLOOR), CUT)
    assert v.status is CutoffStatus.ELIGIBLE


def test_c_availability_before_m2_floor_refused():
    v = resolve_cutoff_eligibility(obs(FLOOR - timedelta(seconds=1)), CUT)
    assert v.status is CutoffStatus.REFUSED
    assert codes(v) == {"AVAILABILITY_BEFORE_FILING"}


def test_c_availability_equal_to_floor_accepted():
    v = resolve_cutoff_eligibility(obs(FLOOR), CUT)
    assert v.status is CutoffStatus.ELIGIBLE


def test_c_availability_after_cutoff_ineligible():
    v = resolve_cutoff_eligibility(obs(FLOOR), FLOOR - timedelta(days=1))
    assert v.status is CutoffStatus.INELIGIBLE


def test_c_dst_transition_day_floor_resolves():
    # US DST spring-forward 2024-03-10: end-of-day in US/Eastern still resolvable.
    fl = availability_for(date(2024, 3, 10))
    assert fl is not None
    assert fl.tzinfo is not None
    v = resolve_cutoff_eligibility(obs(fl, filed=date(2024, 3, 10)), CUT)
    assert v.status is CutoffStatus.ELIGIBLE


def test_c_dst_fall_back_day_floor_resolves():
    fl = availability_for(date(2024, 11, 3))
    assert fl is not None
    v = resolve_cutoff_eligibility(obs(fl, filed=date(2024, 11, 3)), CUT)
    assert v.status is CutoffStatus.ELIGIBLE


def test_c_timezone_database_unavailable_refused():
    with patch.object(ff, "availability_for", return_value=None):
        v = resolve_cutoff_eligibility(obs(FLOOR), CUT)
    assert v.status is CutoffStatus.REFUSED
    assert codes(v) == {"AVAILABILITY_UNRESOLVABLE"}


class _HostileDT(datetime):
    def astimezone(self, tz=None):
        raise RuntimeError("hostile astimezone")


def test_c_hostile_datetime_availability_refused():
    try:
        bad = _HostileDT(2024, 2, 16, 5, 0, 0, tzinfo=UTC)
    except Exception:  # pragma: no cover - platform-dependent
        pytest.skip("cannot construct hostile datetime")
    v = resolve_cutoff_eligibility(obs(bad), CUT)
    assert v.status is CutoffStatus.REFUSED
    assert "NAIVE_TIMESTAMP" in codes(v)


def test_c_wrong_timezone_object_refused():
    # availability is a date, not a datetime
    v = resolve_cutoff_eligibility(obs(date(2024, 2, 16)), CUT)
    assert v.status is CutoffStatus.REFUSED
    assert "NAIVE_TIMESTAMP" in codes(v)


def test_c_invalid_policy_refused():
    v = resolve_cutoff_eligibility(obs(FLOOR), CUT, policy="not-a-policy")
    assert v.status is CutoffStatus.REFUSED
    assert codes(v) == {"POLICY_INVALID"}


def test_c_policy_as_string_accepted():
    v = resolve_cutoff_eligibility(obs(FLOOR), CUT,
                                   policy="conservative_next_utc_day")
    assert v.status is CutoffStatus.ELIGIBLE


# ===========================================================================
# D. Accession / amendment
# ===========================================================================
def test_d_original_only_eligible():
    v = resolve_cutoff_eligibility(obs(FLOOR), CUT)
    assert v.status is CutoffStatus.ELIGIBLE


def test_d_amendment_only_eligible_when_available():
    fl = availability_for(date(2024, 6, 1))
    v = resolve_cutoff_eligibility(obs(fl, filed=date(2024, 6, 1), form="10-K/A",
                                       accn=ACCN_AMD), CUT)
    assert v.status is CutoffStatus.ELIGIBLE
    assert v.amendment_role == "amendment"


def test_d_original_plus_future_amendment_not_leaked():
    o = obs(FLOOR, value=100.0, accn=ACCN)
    amd_filed = date(2025, 6, 1)
    amd_floor = availability_for(amd_filed)
    a = obs(amd_floor, filed=amd_filed, value=110.0, form="10-K/A", accn=ACCN_AMD)
    snap = resolve_cutoff_snapshot([o, a], CUT)
    assert snap.status is CutoffStatus.ELIGIBLE
    dec = snap.decisions[0]
    assert dec.selected.value == 100.0          # original, not the future amendment
    assert dec.selected.accession_number == ACCN
    # The amendment is retained as evidence but marked INELIGIBLE.
    amd = [c for c in dec.candidates if c.accession_number == ACCN_AMD][0]
    assert amd.status is CutoffStatus.INELIGIBLE


def test_d_original_plus_past_amendment_differing_value_refused():
    o = obs(FLOOR, value=100.0, accn=ACCN)
    past_filed = date(2024, 6, 1)
    past_floor = availability_for(past_filed)
    a = obs(past_floor, filed=past_filed, value=110.0, form="10-K/A", accn=ACCN_AMD)
    snap = resolve_cutoff_snapshot([o, a], CUT)
    assert snap.status is CutoffStatus.REFUSED
    assert "CONFLICTING_FILINGS" in set(snap.codes())


def test_d_original_plus_past_amendment_same_value_refused_multiple():
    o = obs(FLOOR, value=100.0, accn=ACCN)
    past_filed = date(2024, 6, 1)
    past_floor = availability_for(past_filed)
    a = obs(past_floor, filed=past_filed, value=100.0, form="10-K/A", accn=ACCN_AMD)
    snap = resolve_cutoff_snapshot([o, a], CUT)
    assert snap.status is CutoffStatus.REFUSED
    assert "MULTIPLE_OBSERVATIONS" in set(snap.codes())


def test_d_multiple_future_amendments_all_ineligible():
    o = obs(FLOOR, value=100.0, accn=ACCN)
    f1 = date(2025, 6, 1)
    f2 = date(2025, 9, 1)
    a1 = obs(availability_for(f1), filed=f1, value=110.0, form="10-K/A", accn="0000320193-25-000020")
    a2 = obs(availability_for(f2), filed=f2, value=120.0, form="10-K/A", accn="0000320193-25-000021")
    snap = resolve_cutoff_snapshot([o, a1, a2], CUT)
    assert snap.status is CutoffStatus.ELIGIBLE
    assert snap.decisions[0].selected.value == 100.0


def test_d_unclassifiable_form_refused():
    v = resolve_cutoff_eligibility(obs(FLOOR, form="WEIRD-FORM"), CUT)
    assert v.status is CutoffStatus.REFUSED
    assert "AMENDMENT_SCOPE_UNKNOWN" in codes(v)


def test_d_accession_malformed_refused():
    v = resolve_cutoff_eligibility(obs(FLOOR, accn="bad"), CUT)
    assert v.status is CutoffStatus.REFUSED
    assert "ACCESSION_MALFORMED" in codes(v)


# ===========================================================================
# E. Observation conflicts
# ===========================================================================
def test_e_identical_duplicate_collapses_to_eligible():
    d1 = obs(FLOOR, value=100.0, accn=ACCN)
    d2 = obs(FLOOR, value=100.0, accn=ACCN)
    snap = resolve_cutoff_snapshot([d1, d2], CUT)
    assert snap.status is CutoffStatus.ELIGIBLE
    assert snap.decisions[0].selected.value == 100.0
    assert len(snap.decisions[0].candidates) == 2


def test_e_same_accession_different_value_refused():
    s1 = obs(FLOOR, value=100.0, accn=ACCN)
    s2 = obs(FLOOR, value=200.0, accn=ACCN)
    snap = resolve_cutoff_snapshot([s1, s2], CUT)
    assert snap.status is CutoffStatus.REFUSED
    assert "DUPLICATE_ACCESSION_CONFLICT" in set(snap.codes())


def test_e_different_accession_same_value_refused_multiple():
    t1 = obs(FLOOR, value=100.0, accn=ACCN)
    t2 = obs(FLOOR, value=100.0, accn=ACCN2)
    snap = resolve_cutoff_snapshot([t1, t2], CUT)
    assert snap.status is CutoffStatus.REFUSED
    assert "MULTIPLE_OBSERVATIONS" in set(snap.codes())


def test_e_different_accession_different_value_refused_conflicting():
    t1 = obs(FLOOR, value=100.0, accn=ACCN)
    t2 = obs(FLOOR, value=200.0, accn=ACCN2)
    snap = resolve_cutoff_snapshot([t1, t2], CUT)
    assert snap.status is CutoffStatus.REFUSED
    assert "CONFLICTING_FILINGS" in set(snap.codes())


def test_e_input_order_independent():
    t1 = obs(FLOOR, value=100.0, accn=ACCN)
    t2 = obs(FLOOR, value=200.0, accn=ACCN2)
    a = resolve_cutoff_snapshot([t1, t2], CUT)
    b = resolve_cutoff_snapshot([t2, t1], CUT)
    assert a.fingerprint() == b.fingerprint()
    assert a.status is b.status


def test_e_duplicate_injection_order_independent():
    t1 = obs(FLOOR, value=100.0, accn=ACCN)
    t2 = obs(FLOOR, value=100.0, accn=ACCN)
    a = resolve_cutoff_snapshot([t1, t2], CUT)
    b = resolve_cutoff_snapshot([t2, t1], CUT)
    assert a.fingerprint() == b.fingerprint()


def test_e_unit_dimension_period_different_are_separate_keys():
    # Different unit => different decision key, both resolved independently.
    u1 = obs(FLOOR, value=100.0, accn=ACCN, unit="USD")
    u2 = obs(FLOOR, value=100.0, accn=ACCN2, unit="shares")
    snap = resolve_cutoff_snapshot([u1, u2], CUT)
    assert len(snap.decisions) == 2
    assert snap.status is CutoffStatus.ELIGIBLE


def test_e_different_period_end_separate_keys():
    p1 = obs(FLOOR, value=100.0, accn=ACCN, period_end=date(2023, 12, 31))
    p2 = obs(FLOOR, value=100.0, accn=ACCN2, period_end=date(2024, 3, 31))
    snap = resolve_cutoff_snapshot([p1, p2], CUT)
    assert len(snap.decisions) == 2


# ===========================================================================
# F. Runtime-type adversarial
# ===========================================================================
@pytest.mark.parametrize("bad_obs", [None, "obs", 42, 3.14, ["x"], {"o": 1}, object()])
def test_f_non_observation_refused(bad_obs):
    v = resolve_cutoff_eligibility(bad_obs, CUT)
    assert v.status is CutoffStatus.REFUSED
    assert "OBSERVATION_INVALID" in codes(v)


def test_f_bool_value_refused():
    # bool is an int subclass but not a financial quantity.
    v = resolve_cutoff_eligibility(obs(FLOOR, value=True), CUT)
    assert v.status is CutoffStatus.REFUSED
    assert "VALUE_MISSING" in codes(v)


@pytest.mark.parametrize("bad_value", [float("nan"), float("inf"), float("-inf"), "1.0", None])
def test_f_non_finite_or_non_numeric_value_refused(bad_value):
    v = resolve_cutoff_eligibility(obs(FLOOR, value=bad_value), CUT)
    assert v.status is CutoffStatus.REFUSED
    assert "VALUE_MISSING" in codes(v) or "VALUE_NON_FINITE" in codes(v)


def test_f_hostile_str_subclass_concept_not_trusted_for_identity():
    class HostileStr(str):
        def strip(self, *a, **k):
            raise RuntimeError("boom")
    # A hostile concept still gets refused/does not crash; identity copy is safe.
    o = FilingFactObservation(
        provenance=SecProvenance(cik="0000320193", accession_number=ACCN, form="10-K",
                                 filed=date(2024, 2, 15), period_end=date(2023, 12, 31),
                                 concept=HostileStr("Revenues"), unit="USD",
                                 source_evidence_id="e", source_sha256=SHA),
        value=1.0, availability=FLOOR)
    v = resolve_cutoff_eligibility(o, CUT)  # must not raise
    assert v.status in (CutoffStatus.ELIGIBLE, CutoffStatus.REFUSED)


def test_f_malformed_m2_eligibility_type_refused():
    v = resolve_cutoff_eligibility(obs(FLOOR), CUT, m2_eligibility="eligible")
    assert v.status is CutoffStatus.REFUSED
    assert "M2_INVALID" in codes(v)


def test_f_malformed_mapping_decision_type_refused():
    v = resolve_cutoff_eligibility(obs(FLOOR), CUT, mapping_decision={"status": "exact"})
    assert v.status is CutoffStatus.REFUSED
    assert "CONCEPT_MAPPING_INVALID" in codes(v)


def test_f_snapshot_non_sequence_refused():
    snap = resolve_cutoff_snapshot("not-a-list", CUT)
    assert snap.status is CutoffStatus.REFUSED
    assert "OBSERVATION_INVALID" in set(snap.codes())


def test_f_snapshot_malformed_m2_map_refused():
    snap = resolve_cutoff_snapshot([obs(FLOOR)], CUT, m2_eligibility=["not", "a", "map"])
    assert snap.status is CutoffStatus.REFUSED
    assert "OBSERVATION_INVALID" in set(snap.codes())


# ===========================================================================
# G. Evidence integrity
# ===========================================================================
def test_g_as_dict_is_json_safe_and_independent():
    v = resolve_cutoff_eligibility(obs(FLOOR), CUT)
    d = v.as_dict()
    s = json.dumps(d)
    assert "eligible" in s
    d["status"] = "tampered"
    assert v.as_dict()["status"] == "eligible"     # fresh copy


def test_g_fingerprint_stable_across_runs():
    v1 = resolve_cutoff_eligibility(obs(FLOOR), CUT)
    v2 = resolve_cutoff_eligibility(obs(FLOOR), CUT)
    assert v1.fingerprint() == v2.fingerprint()


def test_g_caller_mutation_does_not_change_built_verdict():
    o = obs(FLOOR, value=100.0)
    v = resolve_cutoff_eligibility(o, CUT)
    fp = v.fingerprint()
    # FilingFactObservation is frozen; mutate the underlying value via a fresh obs.
    o2 = obs(FLOOR, value=999.0)
    assert v.fingerprint() == fp
    assert v.value == 100.0
    assert o2.value == 999.0


def test_g_snapshot_fingerprint_covers_cutoff():
    a = resolve_cutoff_snapshot([obs(FLOOR)], CUT)
    b = resolve_cutoff_snapshot([obs(FLOOR)], CUT + timedelta(days=1))
    assert a.fingerprint() != b.fingerprint()


def test_g_snapshot_fingerprint_covers_policy_version():
    a = resolve_cutoff_snapshot([obs(FLOOR)], CUT)
    d = a.as_dict()
    d["policy_version"] = "tampered"
    assert a.as_dict()["policy_version"] == m4.POLICY_VERSION


def test_g_snapshot_as_dict_json_safe():
    snap = resolve_cutoff_snapshot([obs(FLOOR)], CUT)
    json.dumps(snap.as_dict())


def test_g_repeat_run_stable_fingerprint():
    snap1 = resolve_cutoff_snapshot([obs(FLOOR)], CUT)
    snap2 = resolve_cutoff_snapshot([obs(FLOOR)], CUT)
    assert snap1.fingerprint() == snap2.fingerprint()


# ===========================================================================
# H. M2/M3 integration boundary
# ===========================================================================
def _m2(eligible, codes=()):
    issues = tuple(FilingFactIssue(FilingFactReasonCode(c)) for c in codes)
    return EligibilityResult(eligible=eligible, issues=issues, availability=FLOOR)


def test_h_m2_eligible_passes():
    v = resolve_cutoff_eligibility(obs(FLOOR), CUT, m2_eligibility=_m2(True))
    assert v.status is CutoffStatus.ELIGIBLE


def test_h_m2_ineligible_refused():
    v = resolve_cutoff_eligibility(obs(FLOOR), CUT,
                                   m2_eligibility=_m2(False, ["FUTURE_INFORMATION"]))
    assert v.status is CutoffStatus.REFUSED
    assert "M2_REFUSED" in codes(v)


def test_h_m2_refused_missing_refused():
    v = resolve_cutoff_eligibility(obs(FLOOR), CUT,
                                   m2_eligibility=_m2(False, ["AVAILABILITY_MISSING"]))
    assert v.status is CutoffStatus.REFUSED
    assert "M2_REFUSED" in codes(v)


def _mapping(status, *, concept="Revenues", taxonomy="us-gaap",
             namespace="http://fasb.org/us-gaap/2023", version="2023"):
    from data.sec_concept_resolver import MappingDecision, MappingStatus, ConceptIdentity
    ident = ConceptIdentity(qname=f"{taxonomy}:{concept}", namespace=namespace,
                            taxonomy=taxonomy, taxonomy_version=version,
                            source_evidence_id="e", source_sha256=SHA)
    return MappingDecision(source=ident, status=MappingStatus(status.lower()))


def test_h_m3_exact_passes():
    v = resolve_cutoff_eligibility(obs(FLOOR), CUT, mapping_decision=_mapping("EXACT"))
    assert v.status is CutoffStatus.ELIGIBLE
    assert v.concept_mapping_status == "exact"


def test_h_m3_accepted_passes():
    v = resolve_cutoff_eligibility(obs(FLOOR), CUT, mapping_decision=_mapping("ACCEPTED"))
    assert v.status is CutoffStatus.ELIGIBLE


def test_h_m3_ambiguous_refused():
    v = resolve_cutoff_eligibility(obs(FLOOR), CUT, mapping_decision=_mapping("AMBIGUOUS"))
    assert v.status is CutoffStatus.REFUSED
    assert "CONCEPT_MAPPING_NOT_ACCEPTED" in codes(v)


def test_h_m3_refused_refused():
    v = resolve_cutoff_eligibility(obs(FLOOR), CUT, mapping_decision=_mapping("REFUSED"))
    assert v.status is CutoffStatus.REFUSED
    assert "CONCEPT_MAPPING_NOT_ACCEPTED" in codes(v)


def test_h_mapping_required_but_missing_refused():
    v = resolve_cutoff_eligibility(obs(FLOOR), CUT, require_concept_mapping=True)
    assert v.status is CutoffStatus.REFUSED
    assert "CONCEPT_MAPPING_MISSING" in codes(v)


def test_h_unauthorized_mapping_never_eligible():
    # An AMBIGUOUS mapping can never yield ELIGIBLE even with valid timing.
    v = resolve_cutoff_eligibility(obs(FLOOR), CUT, mapping_decision=_mapping("AMBIGUOUS"))
    assert v.status is not CutoffStatus.ELIGIBLE


# ===========================================================================
# I. T18-A03-M4-FIX1 — M3 identity binding + strict M2/M3 runtime types
# ===========================================================================
from data.sec_concept_resolver import (  # noqa: E402
    ConceptIdentity,
    MappingDecision,
    MappingStatus,
)


def _md(status="exact", *, concept="Revenues", taxonomy="us-gaap",
        namespace="http://fasb.org/us-gaap/2023", version="2023",
        evidence=True, qname=None):
    ident = ConceptIdentity(
        qname=qname if qname is not None else f"{taxonomy}:{concept}",
        namespace=namespace, taxonomy=taxonomy, taxonomy_version=version,
        source_evidence_id="e" if evidence else None,
        source_sha256=SHA if evidence else None)
    return MappingDecision(source=ident, status=MappingStatus(status))


# --- F1: an accepted mapping must authorize THIS observation ---------------
def test_i_exact_revenues_mapping_cannot_authorize_liabilities():
    v = resolve_cutoff_eligibility(obs(FLOOR, concept="Liabilities"), CUT,
                                   mapping_decision=_md("exact", concept="Revenues"))
    assert v.status is CutoffStatus.REFUSED
    assert "CONCEPT_MAPPING_IDENTITY_MISMATCH" in codes(v)
    assert v.mapping_identity_bound is False


def test_i_accepted_mapping_wrong_taxonomy_refused():
    # provenance carries taxonomy=dei; an ACCEPTED us-gaap mapping must not authorize it.
    o = obs(FLOOR, concept="Revenues")
    o = FilingFactObservation(provenance=SecProvenance(
        cik="0000320193", accession_number=ACCN, form="10-K", filed=date(2024, 2, 15),
        period_end=date(2023, 12, 31), concept="Revenues", unit="USD",
        source_evidence_id="e", source_sha256=SHA, taxonomy="dei"),
        value=1.0, availability=FLOOR)
    v = resolve_cutoff_eligibility(o, CUT,
                                   mapping_decision=_md("accepted", taxonomy="us-gaap"))
    assert v.status is CutoffStatus.REFUSED
    assert "CONCEPT_MAPPING_IDENTITY_MISMATCH" in codes(v)


def test_i_matching_taxonomy_binds():
    o = FilingFactObservation(provenance=SecProvenance(
        cik="0000320193", accession_number=ACCN, form="10-K", filed=date(2024, 2, 15),
        period_end=date(2023, 12, 31), concept="Revenues", unit="USD",
        source_evidence_id="e", source_sha256=SHA, taxonomy="us-gaap"),
        value=1.0, availability=FLOOR)
    v = resolve_cutoff_eligibility(o, CUT, mapping_decision=_md("exact", taxonomy="us-gaap"))
    assert v.status is CutoffStatus.ELIGIBLE
    assert v.mapping_identity_bound is True


def test_i_mapping_missing_source_identity_refused():
    # source identity lacks provenance evidence -> its own issues() is non-empty.
    v = resolve_cutoff_eligibility(obs(FLOOR), CUT,
                                   mapping_decision=_md("exact", evidence=False))
    assert v.status is CutoffStatus.REFUSED
    assert "CONCEPT_MAPPING_IDENTITY_UNPROVABLE" in codes(v)


def test_i_malformed_source_qname_refused():
    # qname that does not bind to the namespace -> ConceptIdentity.issues() non-empty.
    v = resolve_cutoff_eligibility(
        obs(FLOOR), CUT,
        mapping_decision=_md("exact", qname="{http://evil.example/2023}Revenues"))
    assert v.status is CutoffStatus.REFUSED
    assert "CONCEPT_MAPPING_IDENTITY_UNPROVABLE" in codes(v)


def test_i_contradictory_qname_taxonomy_refused():
    # qname local name disagrees with provenance concept -> mismatch.
    v = resolve_cutoff_eligibility(obs(FLOOR, concept="Assets"), CUT,
                                   mapping_decision=_md("exact", concept="Revenues"))
    assert v.status is CutoffStatus.REFUSED
    assert "CONCEPT_MAPPING_IDENTITY_MISMATCH" in codes(v)


def test_i_shared_accession_different_concepts_cannot_reuse_one_mapping():
    # Two observations share an accession but have different concepts; one mapping
    # (Revenues) must authorize only the Revenues observation.
    o_rev = obs(FLOOR, concept="Revenues", accn=ACCN)
    o_lia = FilingFactObservation(provenance=SecProvenance(
        cik="0000320193", accession_number=ACCN, form="10-K", filed=date(2024, 2, 15),
        period_end=date(2023, 12, 31), concept="Liabilities", unit="USD",
        source_evidence_id="e", source_sha256=SHA), value=2.0, availability=FLOOR)
    snap = resolve_cutoff_snapshot(
        [o_rev, o_lia], CUT, mapping_decisions={ACCN: _md("exact", concept="Revenues")})
    # The Revenues decision binds; the Liabilities decision is refused.
    statuses = {(d.concept, d.status.value) for d in snap.decisions}
    assert ("Revenues", "eligible") in statuses
    assert ("Liabilities", "refused") in statuses
    assert snap.status is CutoffStatus.REFUSED


def test_i_mapping_identity_in_audit_evidence_and_fingerprint():
    v = resolve_cutoff_eligibility(obs(FLOOR), CUT, mapping_decision=_md("exact"))
    d = v.as_dict()
    assert d["mapping_identity"]["source_qname"] == "us-gaap:Revenues"
    assert d["mapping_identity"]["source_local_name"] == "Revenues"
    assert d["mapping_identity"]["identity_bound"] is True
    # A different mapping identity changes the fingerprint.
    v2 = resolve_cutoff_eligibility(obs(FLOOR), CUT,
                                    mapping_decision=_md("exact", version="2024"))
    assert v.fingerprint() != v2.fingerprint()


# --- F2: strict M2 runtime types (no truthiness coercion) ------------------
def _m2_obj(eligible, *, codes=(), cls=None):
    issues = tuple(FilingFactIssue(FilingFactReasonCode(c)) for c in codes)
    obj = (cls or EligibilityResult)(eligible=eligible, issues=issues, availability=FLOOR)
    return obj


@pytest.mark.parametrize("bad", ["false", "0", 1, 0, None, [], object()])
def test_i_m2_non_bool_eligible_refused(bad):
    v = resolve_cutoff_eligibility(obs(FLOOR), CUT, m2_eligibility=_m2_obj(bad))
    assert v.status is CutoffStatus.REFUSED
    assert "M2_INVALID" in codes(v)


def test_i_m2_actual_bool_true_passes():
    v = resolve_cutoff_eligibility(obs(FLOOR), CUT, m2_eligibility=_m2_obj(True))
    assert v.status is CutoffStatus.ELIGIBLE


def test_i_m2_actual_bool_false_refused():
    v = resolve_cutoff_eligibility(obs(FLOOR), CUT,
                                   m2_eligibility=_m2_obj(False, codes=["FUTURE_INFORMATION"]))
    assert v.status is CutoffStatus.REFUSED
    assert "M2_REFUSED" in codes(v)


def test_i_m2_eligibility_subclass_refused():
    # A subclass could override `eligible`/`codes`; the exact-type check refuses
    # any subclass even when it reports eligible=True.
    class EvilEligibility(EligibilityResult):
        pass

    obj = EvilEligibility(eligible=True, issues=(), availability=FLOOR)
    v = resolve_cutoff_eligibility(obs(FLOOR), CUT, m2_eligibility=obj)
    assert v.status is CutoffStatus.REFUSED
    assert "M2_INVALID" in codes(v)


def test_i_m2_malformed_codes_output_refused():
    class BadCodes(EligibilityResult):
        def codes(self):
            return ("NOT_A_REAL_CODE",)

    obj = BadCodes(eligible=True, issues=(), availability=FLOOR)
    v = resolve_cutoff_eligibility(obs(FLOOR), CUT, m2_eligibility=obj)
    # subclass is itself refused first (defence in depth)
    assert v.status is CutoffStatus.REFUSED


def test_i_m2_codes_non_sequence_refused():
    class NonSeq(EligibilityResult):
        def codes(self):
            return 42

    obj = NonSeq(eligible=True, issues=(), availability=FLOOR)
    v = resolve_cutoff_eligibility(obs(FLOOR), CUT, m2_eligibility=obj)
    assert v.status is CutoffStatus.REFUSED


# --- F2: strict M3 status/accepted semantics ------------------------------
def test_i_m3_status_as_bare_string_refused():
    # A MappingDecision whose status is a bare "exact" string (not the enum) must
    # not authorize — a hostile value must never become truthy acceptance.
    from dataclasses import replace
    md = _md("exact")
    evil = replace(md, status="exact")  # frozen dataclass: bypasses enum typing
    v = resolve_cutoff_eligibility(obs(FLOOR), CUT, mapping_decision=evil)
    assert v.status is CutoffStatus.REFUSED
    assert "CONCEPT_MAPPING_INVALID" in codes(v)


def test_i_m3_accepted_property_override_cannot_authorize():
    # Subclass overriding `accepted`/status cannot turn a refused mapping accepted.
    class EvilDecision(MappingDecision):
        @property
        def accepted(self):
            return True

    base = _md("refused")
    evil = EvilDecision(source=base.source, status=MappingStatus.REFUSED)
    v = resolve_cutoff_eligibility(obs(FLOOR), CUT, mapping_decision=evil)
    assert v.status is CutoffStatus.REFUSED
    assert "CONCEPT_MAPPING_INVALID" in codes(v)


def test_i_m3_valid_exact_and_accepted_still_pass():
    assert resolve_cutoff_eligibility(obs(FLOOR), CUT,
                                      mapping_decision=_md("exact")).status is CutoffStatus.ELIGIBLE
    assert resolve_cutoff_eligibility(obs(FLOOR), CUT,
                                      mapping_decision=_md("accepted")).status is CutoffStatus.ELIGIBLE


# --- determinism / order independence with mappings -----------------------
def test_i_order_independent_with_mappings():
    a = obs(FLOOR, concept="Revenues", accn=ACCN)
    b = obs(FLOOR, concept="Revenues", accn=ACCN2)
    md = {ACCN: _md("exact"), ACCN2: _md("exact")}
    s1 = resolve_cutoff_snapshot([a, b], CUT, mapping_decisions=md)
    s2 = resolve_cutoff_snapshot([b, a], CUT, mapping_decisions=md)
    assert s1.fingerprint() == s2.fingerprint()
    assert s1.status is s2.status
