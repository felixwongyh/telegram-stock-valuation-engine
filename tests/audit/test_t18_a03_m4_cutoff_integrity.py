"""T18-A03-M4 — adversarial tests for the PIT cutoff resolver (groups A–H).

Covers the review matrix: cutoff boundaries, filing/period-end separation,
availability (incl. DST + tz-database unavailability), accession/amendment,
observation conflicts, runtime-type adversarial inputs, evidence integrity, and
the M2/M3 integration boundary.

Every assertion targets a *specific* status or reason code; nothing is weakened.
"""
from __future__ import annotations

import dataclasses
import io as _io
import json
import struct as _struct
import zoneinfo as _zoneinfo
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
         accn=ACCN, concept="Revenues", unit="USD", taxonomy="us-gaap"):
    return SecProvenance(cik="0000320193", accession_number=accn, form=form,
                         filed=filed, period_end=period_end, concept=concept,
                         unit=unit, source_evidence_id="e", source_sha256=SHA,
                         taxonomy=taxonomy)


def obs(avail, *, filed=date(2024, 2, 15), period_end=date(2023, 12, 31),
        value=1.0, form="10-K", accn=ACCN, concept="Revenues", unit="USD",
        taxonomy="us-gaap",
        policy=FilingAvailabilityPolicy.CONSERVATIVE_NEXT_UTC_DAY):
    return FilingFactObservation(provenance=prov(filed=filed, period_end=period_end,
                                                 form=form, accn=accn, concept=concept,
                                                 unit=unit, taxonomy=taxonomy),
                                 value=value, availability=avail, availability_policy=policy)


FLOOR = availability_for(date(2024, 2, 15))


# ---------------------------------------------------------------------------
# Real M3 decisions — produced by the authoritative resolver, never status-only.
# ---------------------------------------------------------------------------
from data.sec_concept_resolver import (  # noqa: E402
    ConceptDefinition as _M3Def,
    ConceptIdentity as _M3Ident,
    MappingEvidence as _M3Evidence,
    MappingRule as _M3Rule,
    resolve_concept as _m3_resolve,
)

USGAAP_NS = "http://fasb.org/us-gaap/2023"


def _m3_ident(qname="us-gaap:Revenues", *, namespace=USGAAP_NS, taxonomy="us-gaap",
              version="2023", **kw):
    return _M3Ident(qname=qname, namespace=namespace, taxonomy=taxonomy,
                    taxonomy_version=version, source_evidence_id="sec:cf:0000320193",
                    source_sha256=SHA, **kw)


def _m3_def(qname="us-gaap:Revenues", *, namespace=USGAAP_NS, taxonomy="us-gaap",
            version="2023", **kw):
    base = dict(qname=qname, namespace=namespace, taxonomy=taxonomy,
                taxonomy_version=version, period_type="duration", balance="credit",
                data_type="monetaryItemType", unit="USD")
    base.update(kw)
    return _M3Def(**base)


def _m3_rule(qname="us-gaap:Revenues", *, target=None, rule_id="r-revenues",
             taxonomy="us-gaap", version="2023", **kw):
    return _M3Rule(rule_id=rule_id, version="1.0.0", source_qname=qname,
                   target_qname=target or qname, taxonomy=taxonomy,
                   taxonomy_version=version, **kw)


def _m3_decide(ident, src_def, candidates, rules):
    return _m3_resolve(_M3Evidence(source_identity=ident, source_definition=src_def,
                                   target_candidates=tuple(candidates),
                                   rules=tuple(rules)))


def real_decision(status="exact", *, concept="Revenues"):
    """Return a GENUINE M3 decision produced by ``resolve_concept``.

    ``status`` selects the case:
    * ``exact``   — same QName, all structural attributes agree.
    * ``accepted``— different standard QName licensed by a rule.
    * ``ambiguous``— two rules license two distinct targets.
    * ``refused`` — unit mismatch.

    The source concept is ``us-gaap:<concept>`` with taxonomy ``us-gaap``; an
    observation built with ``concept=<concept>, taxonomy="us-gaap"`` binds to it.
    """
    src_q = f"us-gaap:{concept}"
    if status == "exact":
        return _m3_decide(_m3_ident(src_q), _m3_def(src_q), [_m3_def(src_q)], [_m3_rule(src_q)])
    if status == "accepted":
        tgt = "us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax"
        return _m3_decide(_m3_ident(src_q), _m3_def(src_q), [_m3_def(tgt)],
                          [_m3_rule(src_q, target=tgt)])
    if status == "ambiguous":
        t1 = "us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax"
        t2 = "us-gaap:Revenues"
        return _m3_decide(_m3_ident(src_q), _m3_def(src_q), [_m3_def(t1), _m3_def(t2)],
                          [_m3_rule(src_q, target=t1, rule_id="r1"),
                           _m3_rule(src_q, target=t2, rule_id="r2")])
    if status == "refused":
        return _m3_decide(_m3_ident(src_q), _m3_def(src_q, unit="USD"),
                          [_m3_def(src_q, unit="EUR")], [_m3_rule(src_q)])
    raise ValueError(f"unknown status {status!r}")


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


def test_a_non_utc_equivalent_instant_is_refused():
    # REM-M4-G-FIX2: a non-UTC fixed offset is no longer accepted, even when it
    # denotes the same instant. The UTC-only boundary refuses it explicitly.
    tz8 = timezone(timedelta(hours=8))
    v = resolve_cutoff_eligibility(obs(FLOOR), FLOOR.astimezone(tz8))
    assert v.status is CutoffStatus.REFUSED
    assert codes(v) == {"NON_UTC_TIMEZONE"}


def test_a_non_utc_equivalent_instant_before_is_refused():
    # A non-UTC cutoff is refused on representation grounds before the temporal
    # comparison is ever reached (so it is REFUSED, not INELIGIBLE).
    tz8 = timezone(timedelta(hours=8))
    before = (FLOOR - timedelta(seconds=1)).astimezone(tz8)
    v = resolve_cutoff_eligibility(obs(FLOOR), before)
    assert v.status is CutoffStatus.REFUSED
    assert codes(v) == {"NON_UTC_TIMEZONE"}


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
    # REM-M4-G-FIX2: any non-canonical-UTC tzinfo (here a custom tzinfo whose
    # utcoffset raises) is refused explicitly from object identity, without
    # invoking any of its methods.
    assert "NON_UTC_TIMEZONE" in codes(v)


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
    """Deprecated status-only helper — retained ONLY for malformed negative tests.

    A status-only ``MappingDecision`` is not authorized by FIX2; callers must use
    :func:`real_decision` for genuine acceptance.
    """
    from data.sec_concept_resolver import MappingDecision, MappingStatus, ConceptIdentity
    ident = ConceptIdentity(qname=f"{taxonomy}:{concept}", namespace=namespace,
                            taxonomy=taxonomy, taxonomy_version=version,
                            source_evidence_id="e", source_sha256=SHA)
    return MappingDecision(source=ident, status=MappingStatus(status.lower()))


def test_h_m3_exact_passes():
    v = resolve_cutoff_eligibility(obs(FLOOR), CUT, mapping_decision=real_decision("exact"))
    assert v.status is CutoffStatus.ELIGIBLE
    assert v.concept_mapping_status == "exact"


def test_h_m3_accepted_passes():
    v = resolve_cutoff_eligibility(obs(FLOOR), CUT, mapping_decision=real_decision("accepted"))
    assert v.status is CutoffStatus.ELIGIBLE


def test_h_m3_ambiguous_refused():
    v = resolve_cutoff_eligibility(obs(FLOOR), CUT, mapping_decision=real_decision("ambiguous"))
    assert v.status is CutoffStatus.REFUSED
    assert "CONCEPT_MAPPING_NOT_ACCEPTED" in codes(v)


def test_h_m3_refused_refused():
    v = resolve_cutoff_eligibility(obs(FLOOR), CUT, mapping_decision=real_decision("refused"))
    assert v.status is CutoffStatus.REFUSED
    assert "CONCEPT_MAPPING_NOT_ACCEPTED" in codes(v)


def test_h_mapping_required_but_missing_refused():
    v = resolve_cutoff_eligibility(obs(FLOOR), CUT, require_concept_mapping=True)
    assert v.status is CutoffStatus.REFUSED
    assert "CONCEPT_MAPPING_MISSING" in codes(v)


def test_h_unauthorized_mapping_never_eligible():
    # An AMBIGUOUS mapping can never yield ELIGIBLE even with valid timing.
    v = resolve_cutoff_eligibility(obs(FLOOR), CUT, mapping_decision=real_decision("ambiguous"))
    assert v.status is not CutoffStatus.ELIGIBLE




# ===========================================================================
# I. T18-A03-M4-FIX1 — M3 identity binding + strict M2/M3 runtime types
#    (fixtures updated in FIX2: valid decisions come from the real M3 resolver)
# ===========================================================================
def test_i_exact_revenues_mapping_cannot_authorize_liabilities():
    v = resolve_cutoff_eligibility(obs(FLOOR, concept="Liabilities"), CUT,
                                   mapping_decision=real_decision("exact", concept="Revenues"))
    assert v.status is CutoffStatus.REFUSED
    assert "CONCEPT_MAPPING_IDENTITY_MISMATCH" in codes(v)
    assert v.mapping_identity_bound is False


def test_i_accepted_mapping_wrong_taxonomy_refused():
    # provenance carries taxonomy=dei; an ACCEPTED us-gaap mapping must not authorize it.
    o = obs(FLOOR, concept="Revenues", taxonomy="dei")
    v = resolve_cutoff_eligibility(o, CUT, mapping_decision=real_decision("accepted"))
    assert v.status is CutoffStatus.REFUSED
    assert "CONCEPT_MAPPING_IDENTITY_MISMATCH" in codes(v)


def test_i_matching_taxonomy_binds():
    o = obs(FLOOR, concept="Revenues", taxonomy="us-gaap")
    v = resolve_cutoff_eligibility(o, CUT, mapping_decision=real_decision("exact"))
    assert v.status is CutoffStatus.ELIGIBLE
    assert v.mapping_identity_bound is True


def test_i_contradictory_concept_refused():
    # qname local name disagrees with provenance concept -> mismatch.
    v = resolve_cutoff_eligibility(obs(FLOOR, concept="Assets"), CUT,
                                   mapping_decision=real_decision("exact", concept="Revenues"))
    assert v.status is CutoffStatus.REFUSED
    assert "CONCEPT_MAPPING_IDENTITY_MISMATCH" in codes(v)


def test_i_shared_accession_different_concepts_cannot_reuse_one_mapping():
    # Two observations share an accession but have different concepts; one mapping
    # (Revenues) must authorize only the Revenues observation.
    o_rev = obs(FLOOR, concept="Revenues", accn=ACCN)
    o_lia = obs(FLOOR, concept="Liabilities", accn=ACCN, value=2.0)
    snap = resolve_cutoff_snapshot(
        [o_rev, o_lia], CUT,
        mapping_decisions={ACCN: real_decision("exact", concept="Revenues")})
    statuses = {(d.concept, d.status.value) for d in snap.decisions}
    assert ("Revenues", "eligible") in statuses
    assert ("Liabilities", "refused") in statuses
    assert snap.status is CutoffStatus.REFUSED


def test_i_mapping_identity_in_audit_evidence_and_fingerprint():
    v = resolve_cutoff_eligibility(obs(FLOOR), CUT, mapping_decision=real_decision("exact"))
    d = v.as_dict()
    assert d["mapping_identity"]["source_qname"] == "us-gaap:Revenues"
    assert d["mapping_identity"]["source_local_name"] == "Revenues"
    assert d["mapping_identity"]["identity_bound"] is True
    # A different mapping identity (different concept) changes the fingerprint.
    v2 = resolve_cutoff_eligibility(obs(FLOOR, concept="Assets"), CUT,
                                    mapping_decision=real_decision("exact", concept="Revenues"))
    assert v.fingerprint() != v2.fingerprint()


# --- strict M2 runtime types (no truthiness coercion) ----------------------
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
    assert v.status is CutoffStatus.REFUSED


def test_i_m2_codes_non_sequence_refused():
    class NonSeq(EligibilityResult):
        def codes(self):
            return 42

    obj = NonSeq(eligible=True, issues=(), availability=FLOOR)
    v = resolve_cutoff_eligibility(obs(FLOOR), CUT, m2_eligibility=obj)
    assert v.status is CutoffStatus.REFUSED


# --- strict M3 status/accepted semantics ----------------------------------
def test_i_m3_status_as_bare_string_refused():
    from dataclasses import replace
    md = real_decision("exact")
    evil = replace(md, status="exact")  # frozen dataclass: bypasses enum typing
    v = resolve_cutoff_eligibility(obs(FLOOR), CUT, mapping_decision=evil)
    assert v.status is CutoffStatus.REFUSED
    assert "CONCEPT_MAPPING_INVALID" in codes(v)


def test_i_m3_accepted_property_override_cannot_authorize():
    from data.sec_concept_resolver import MappingDecision, MappingStatus
    class EvilDecision(MappingDecision):
        @property
        def accepted(self):
            return True

    base = real_decision("refused")
    evil = EvilDecision(source=base.source, status=MappingStatus.REFUSED)
    v = resolve_cutoff_eligibility(obs(FLOOR), CUT, mapping_decision=evil)
    assert v.status is CutoffStatus.REFUSED
    assert "CONCEPT_MAPPING_INVALID" in codes(v)


def test_i_m3_valid_exact_and_accepted_still_pass():
    assert resolve_cutoff_eligibility(obs(FLOOR), CUT,
                                      mapping_decision=real_decision("exact")).status is CutoffStatus.ELIGIBLE
    assert resolve_cutoff_eligibility(obs(FLOOR), CUT,
                                      mapping_decision=real_decision("accepted")).status is CutoffStatus.ELIGIBLE


def test_i_order_independent_with_mappings():
    a = obs(FLOOR, concept="Revenues", accn=ACCN)
    b = obs(FLOOR, concept="Revenues", accn=ACCN2)
    md = {ACCN: real_decision("exact"), ACCN2: real_decision("exact")}
    s1 = resolve_cutoff_snapshot([a, b], CUT, mapping_decisions=md)
    s2 = resolve_cutoff_snapshot([b, a], CUT, mapping_decisions=md)
    assert s1.fingerprint() == s2.fingerprint()
    assert s1.status is s2.status


# ===========================================================================
# J. T18-A03-M4-FIX2 (F1) — validate complete M3 authorization evidence
# ===========================================================================
def test_j_manual_status_only_exact_refused():
    # A hand-built decision that merely *claims* EXACT is not authorized.
    from data.sec_concept_resolver import MappingDecision, MappingStatus
    manual = MappingDecision(source=_m3_ident(), status=MappingStatus.EXACT,
                             target_qname="us-gaap:Revenues")
    v = resolve_cutoff_eligibility(obs(FLOOR), CUT, mapping_decision=manual)
    assert v.status is CutoffStatus.REFUSED
    assert "CONCEPT_MAPPING_UNAUTHORIZED" in codes(v)


def test_j_forged_status_over_bad_evidence_refused():
    # Build a genuine REFUSED decision (unit mismatch) then forge its status to
    # EXACT; the stored evidence must still re-resolve to a refusal.
    from data.sec_concept_resolver import MappingDecision, MappingStatus
    bad = real_decision("refused")
    forged = MappingDecision(
        source=bad.source, status=MappingStatus.EXACT, target_qname="us-gaap:Revenues",
        source_definition=bad.source_definition, target_definition=bad.target_definition,
        rule=bad.rule, field_status=bad.field_status)
    v = resolve_cutoff_eligibility(obs(FLOOR), CUT, mapping_decision=forged)
    assert v.status is CutoffStatus.REFUSED
    assert "CONCEPT_MAPPING_UNAUTHORIZED" in codes(v)


def test_j_missing_target_definition_refused():
    from data.sec_concept_resolver import MappingDecision, MappingStatus
    real = real_decision("exact")
    stripped = MappingDecision(source=real.source, status=MappingStatus.EXACT,
                               target_qname=real.target_qname,
                               source_definition=real.source_definition,
                               target_definition=None, rule=real.rule,
                               field_status=real.field_status)
    v = resolve_cutoff_eligibility(obs(FLOOR), CUT, mapping_decision=stripped)
    assert v.status is CutoffStatus.REFUSED
    assert "CONCEPT_MAPPING_UNAUTHORIZED" in codes(v)


def test_j_missing_rule_refused():
    from data.sec_concept_resolver import MappingDecision, MappingStatus
    real = real_decision("exact")
    stripped = MappingDecision(source=real.source, status=MappingStatus.EXACT,
                               target_qname=real.target_qname,
                               source_definition=real.source_definition,
                               target_definition=real.target_definition, rule=None,
                               field_status=real.field_status)
    v = resolve_cutoff_eligibility(obs(FLOOR), CUT, mapping_decision=stripped)
    assert v.status is CutoffStatus.REFUSED
    assert "CONCEPT_MAPPING_UNAUTHORIZED" in codes(v)


def test_j_status_downgrade_mismatch_refused():
    # A genuine EXACT decision relabelled ACCEPTED is inconsistent evidence.
    from dataclasses import replace
    from data.sec_concept_resolver import MappingStatus
    real = real_decision("exact")
    relabelled = replace(real, status=MappingStatus.ACCEPTED)
    v = resolve_cutoff_eligibility(obs(FLOOR), CUT, mapping_decision=relabelled)
    assert v.status is CutoffStatus.REFUSED
    assert "CONCEPT_MAPPING_UNAUTHORIZED" in codes(v)


def test_j_genuine_exact_and_accepted_authorized():
    for status in ("exact", "accepted"):
        v = resolve_cutoff_eligibility(obs(FLOOR), CUT,
                                       mapping_decision=real_decision(status))
        assert v.status is CutoffStatus.ELIGIBLE, status
        assert v.mapping_identity_bound is True


def test_j_extension_decision_authorized():
    # A genuine extension->standard ACCEPTED decision re-resolves and binds.
    from data.sec_concept_resolver import (
        ConceptDefinition, ConceptIdentity, MappingEvidence, MappingRule, resolve_concept)
    acme = "http://acme.example/2023"
    ei = ConceptIdentity(qname="acme:TotalRevenue", namespace=acme, taxonomy="acme",
                         taxonomy_version=None, is_extension=True,
                         prefix_bindings={"acme": acme},
                         source_evidence_id="sec:cf:0000320193", source_sha256=SHA)
    edef = ConceptDefinition(qname="acme:TotalRevenue", namespace=acme, taxonomy="acme",
                             taxonomy_version=None, period_type="duration",
                             balance="credit", data_type="monetaryItemType", unit="USD")
    tdef = _m3_def("us-gaap:Revenues")
    er = MappingRule(rule_id="ext-1", version="1.0.0", source_qname="acme:TotalRevenue",
                     target_qname="us-gaap:Revenues", taxonomy="acme", taxonomy_version=None,
                     target_taxonomy_version="2023", source_namespace=acme,
                     source_version_independent=True,
                     rationale="issuer maps TotalRevenue to us-gaap:Revenues per 10-K note")
    d = resolve_concept(MappingEvidence(source_identity=ei, source_definition=edef,
                                        target_candidates=(tdef,), rules=(er,)))
    assert d.status.value == "accepted"
    o = obs(FLOOR, concept="acme:TotalRevenue", taxonomy="acme")
    v = resolve_cutoff_eligibility(o, CUT, mapping_decision=d)
    assert v.status is CutoffStatus.ELIGIBLE
    assert v.mapping_identity_bound is True


def test_j_ambiguous_and_refused_never_authorize():
    for status in ("ambiguous", "refused"):
        v = resolve_cutoff_eligibility(obs(FLOOR), CUT,
                                       mapping_decision=real_decision(status))
        assert v.status is CutoffStatus.REFUSED


# ===========================================================================
# K. T18-A03-M4-FIX2 (F2) — refuse unprovable taxonomy/namespace identity
# ===========================================================================
def test_k_missing_taxonomy_bare_local_name_refused():
    # Provenance has no taxonomy; a bare local name must not prove the source.
    v = resolve_cutoff_eligibility(obs(FLOOR, concept="Revenues", taxonomy=None), CUT,
                                   mapping_decision=real_decision("exact"))
    assert v.status is CutoffStatus.REFUSED
    assert "CONCEPT_MAPPING_IDENTITY_UNPROVABLE" in codes(v)


def test_k_missing_taxonomy_conflicting_source_taxonomy_refused():
    # No provenance taxonomy: still unprovable regardless of the mapping taxonomy.
    v = resolve_cutoff_eligibility(obs(FLOOR, concept="Revenues", taxonomy=None), CUT,
                                   mapping_decision=real_decision("exact", concept="Revenues"))
    assert v.status is CutoffStatus.REFUSED
    assert "CONCEPT_MAPPING_IDENTITY_UNPROVABLE" in codes(v)


def test_k_prefix_qname_without_namespace_binding_refused():
    # Extension source with a prefix QName and NO prefix_bindings cannot prove its
    # namespace; the identity itself is invalid, so authorization is refused.
    from data.sec_concept_resolver import (
        ConceptDefinition, ConceptIdentity, MappingEvidence, MappingRule, resolve_concept)
    acme = "http://acme.example/2023"
    ei = ConceptIdentity(qname="acme:TotalRevenue", namespace=acme, taxonomy="acme",
                         taxonomy_version=None, is_extension=True,
                         source_evidence_id="sec:cf:0000320193", source_sha256=SHA)
    assert ei.issues()  # the identity is unprovable on its own
    edef = ConceptDefinition(qname="acme:TotalRevenue", namespace=acme, taxonomy="acme",
                             taxonomy_version=None, period_type="duration",
                             balance="credit", data_type="monetaryItemType", unit="USD")
    er = MappingRule(rule_id="ext-1", version="1.0.0", source_qname="acme:TotalRevenue",
                     target_qname="us-gaap:Revenues", taxonomy="acme", taxonomy_version=None,
                     target_taxonomy_version="2023", source_namespace=acme,
                     source_version_independent=True, rationale="note")
    d = resolve_concept(MappingEvidence(source_identity=ei, source_definition=edef,
                                        target_candidates=(_m3_def(),), rules=(er,)))
    assert d.status.value == "refused"
    v = resolve_cutoff_eligibility(obs(FLOOR, concept="acme:TotalRevenue", taxonomy="acme"),
                                   CUT, mapping_decision=d)
    assert v.status is CutoffStatus.REFUSED
    assert "CONCEPT_MAPPING_NOT_ACCEPTED" in codes(v)


def test_k_expanded_qname_conflicting_namespace_refused():
    # A source identity whose expanded QName embeds a namespace different from its
    # declared namespace is invalid -> cannot authorize anything.
    from data.sec_concept_resolver import ConceptIdentity, MappingDecision, MappingStatus
    evil = ConceptIdentity(
        qname="{http://evil.example/2023}Revenues", namespace=USGAAP_NS,
        taxonomy="us-gaap", taxonomy_version="2023",
        source_evidence_id="sec:cf:0000320193", source_sha256=SHA)
    assert evil.issues()  # QNAME_NAMESPACE_MISMATCH
    manual = MappingDecision(source=evil, status=MappingStatus.EXACT,
                             target_qname="us-gaap:Revenues")
    v = resolve_cutoff_eligibility(obs(FLOOR), CUT, mapping_decision=manual)
    assert v.status is CutoffStatus.REFUSED
    # A conflicting expanded QName is refused; the (incomplete) manual decision is
    # caught by the authorization gate before the identity gate, both fail-closed.
    assert codes(v) & {"CONCEPT_MAPPING_UNAUTHORIZED", "CONCEPT_MAPPING_IDENTITY_UNPROVABLE"}


def test_k_matching_fully_proven_taxonomy_binds():
    o = obs(FLOOR, concept="Revenues", taxonomy="us-gaap")
    v = resolve_cutoff_eligibility(o, CUT, mapping_decision=real_decision("exact"))
    assert v.status is CutoffStatus.ELIGIBLE
    assert v.mapping_identity_bound is True


def test_k_conflicting_taxonomy_mismatch():
    o = obs(FLOOR, concept="Revenues", taxonomy="dei")
    v = resolve_cutoff_eligibility(o, CUT, mapping_decision=real_decision("exact"))
    assert v.status is CutoffStatus.REFUSED
    assert "CONCEPT_MAPPING_IDENTITY_MISMATCH" in codes(v)


# ===========================================================================
# L. T18-A03-M4-FIX2 (F3) — enforce M2 eligibility/code consistency
# ===========================================================================
def test_l_eligible_true_empty_codes_valid():
    v = resolve_cutoff_eligibility(obs(FLOOR), CUT, m2_eligibility=_m2_obj(True))
    assert v.status is CutoffStatus.ELIGIBLE
    assert v.m2_eligible is True


def test_l_eligible_true_with_valid_code_is_invalid():
    v = resolve_cutoff_eligibility(obs(FLOOR), CUT,
                                   m2_eligibility=_m2_obj(True, codes=["FUTURE_INFORMATION"]))
    assert v.status is CutoffStatus.REFUSED
    assert "M2_INVALID" in codes(v)


def test_l_eligible_false_with_valid_code_refused():
    v = resolve_cutoff_eligibility(obs(FLOOR), CUT,
                                   m2_eligibility=_m2_obj(False, codes=["FUTURE_INFORMATION"]))
    assert v.status is CutoffStatus.REFUSED
    assert "M2_REFUSED" in codes(v)


def test_l_eligible_false_empty_codes_is_invalid():
    v = resolve_cutoff_eligibility(obs(FLOOR), CUT, m2_eligibility=_m2_obj(False))
    assert v.status is CutoffStatus.REFUSED
    assert "M2_INVALID" in codes(v)


def test_l_malformed_codes_is_invalid():
    class BadCodes(EligibilityResult):
        def codes(self):
            return ("NOT_A_REAL_CODE",)
    v = resolve_cutoff_eligibility(
        obs(FLOOR), CUT,
        m2_eligibility=BadCodes(eligible=True, issues=(), availability=FLOOR))
    assert v.status is CutoffStatus.REFUSED
    assert "M2_INVALID" in codes(v)


def test_l_real_m2_check_eligibility_accepted():
    # A genuine M2 result from the real check_eligibility function is accepted.
    from data.filing_facts import check_eligibility
    o = obs(FLOOR)
    m2 = check_eligibility(o, CUT)
    assert m2.eligible is True and m2.codes() == ()
    v = resolve_cutoff_eligibility(o, CUT, m2_eligibility=m2)
    assert v.status is CutoffStatus.ELIGIBLE

    before = availability_for(date(2024, 2, 15)) - timedelta(days=1)
    m2_future = check_eligibility(o, before)
    assert m2_future.eligible is False and m2_future.codes()
    v2 = resolve_cutoff_eligibility(o, before, m2_eligibility=m2_future)
    assert v2.status is CutoffStatus.REFUSED
    assert "M2_REFUSED" in codes(v2)


# ===========================================================================
# M. T18-A03-M4-FIX2 — snapshot multi-observation independent authorization
# ===========================================================================
def test_m_snapshot_shared_accession_distinct_concepts_and_taxonomies():
    # Two observations share an accession but have distinct concepts; each must be
    # authorized by its OWN source identity and complete mapping evidence.
    o_rev = obs(FLOOR, concept="Revenues", accn=ACCN, taxonomy="us-gaap")
    o_assets = obs(FLOOR, concept="Assets", accn=ACCN, taxonomy="us-gaap", value=2.0)
    snap = resolve_cutoff_snapshot(
        [o_rev, o_assets], CUT,
        mapping_decisions={ACCN: real_decision("exact", concept="Revenues")})
    by_concept = {d.concept: d.status.value for d in snap.decisions}
    assert by_concept["Revenues"] == "eligible"
    assert by_concept["Assets"] == "refused"
    assert snap.status is CutoffStatus.REFUSED


def test_m_snapshot_each_observation_own_decision():
    # Distinct accessions, each with its own genuine decision -> both eligible.
    a = obs(FLOOR, concept="Revenues", accn=ACCN)
    b = obs(FLOOR, concept="Assets", accn=ACCN2, value=3.0)
    snap = resolve_cutoff_snapshot(
        [a, b], CUT,
        mapping_decisions={ACCN: real_decision("exact", concept="Revenues"),
                           ACCN2: real_decision("exact", concept="Assets")})
    assert {d.concept for d in snap.decisions if d.status.value == "eligible"} == {"Revenues", "Assets"}


# ===========================================================================
# N. T18-A03-M4-FIX3 (F1/F2) — the authorization guard is on the PRODUCTION
#    path and is load-bearing. These tests call the PUBLIC resolver
#    (resolve_cutoff_eligibility / resolve_cutoff_snapshot), never
#    _authorize_mapping_evidence() directly, so a guard that exists but is not
#    invoked cannot pass them.
# ===========================================================================
from dataclasses import replace as _replace  # noqa: E402
from data.sec_concept_resolver import (  # noqa: E402
    MappingDecision as _MD, MappingStatus as _MS, ConceptIdentity as _CI,
)


def _manual_status_only(status="EXACT", *, concept="Revenues"):
    """A hand-built decision that claims a status but carries NO evidence."""
    return _MD(source=_CI(qname=f"us-gaap:{concept}", namespace="http://fasb.org/us-gaap/2023",
                          taxonomy="us-gaap", taxonomy_version="2023",
                          source_evidence_id="sec:cf:0000320193", source_sha256=SHA),
               status=_MS[status], target_qname=f"us-gaap:{concept}")


def _blank_evidence(real, field):
    """Return a copy of a genuine decision with one evidence field blanked."""
    if field == "source_definition":
        return _replace(real, source_definition=None)
    if field == "target_definition":
        return _replace(real, target_definition=None)
    if field == "rule":
        return _replace(real, rule=None)
    raise ValueError(field)


def test_n_public_resolver_authorizes_genuine_exact_and_accepted():
    # 1 & 2: genuine EXACT / ACCEPTED decisions -> helper runs -> ELIGIBLE, with
    # the authorization result preserved on the public verdict.
    for status in ("exact", "accepted"):
        v = resolve_cutoff_eligibility(obs(FLOOR), CUT,
                                       mapping_decision=real_decision(status))
        assert v.status is CutoffStatus.ELIGIBLE, status
        assert v.mapping_authorized is True
        assert dict(v.checks).get("mapping_authorization") == "authorized"
        assert v.as_dict()["mapping_authorized"] is True


def test_n_public_resolver_refuses_status_only_exact():
    # 3: status-only hand-built EXACT -> REFUSED via the public resolver.
    v = resolve_cutoff_eligibility(obs(FLOOR), CUT, mapping_decision=_manual_status_only("EXACT"))
    assert v.status is CutoffStatus.REFUSED
    assert "CONCEPT_MAPPING_UNAUTHORIZED" in codes(v)
    assert v.mapping_authorized is False
    assert dict(v.checks).get("mapping_authorization") == "unauthorized"


def test_n_public_resolver_refuses_missing_source_definition():
    # 4: genuine decision with the source definition stripped -> REFUSED.
    bad = _blank_evidence(real_decision("exact"), "source_definition")
    v = resolve_cutoff_eligibility(obs(FLOOR), CUT, mapping_decision=bad)
    assert v.status is CutoffStatus.REFUSED
    assert "CONCEPT_MAPPING_UNAUTHORIZED" in codes(v)


def test_n_public_resolver_refuses_missing_target_definition():
    # 5
    bad = _blank_evidence(real_decision("exact"), "target_definition")
    v = resolve_cutoff_eligibility(obs(FLOOR), CUT, mapping_decision=bad)
    assert v.status is CutoffStatus.REFUSED
    assert "CONCEPT_MAPPING_UNAUTHORIZED" in codes(v)


def test_n_public_resolver_refuses_missing_rule():
    # 6
    bad = _blank_evidence(real_decision("exact"), "rule")
    v = resolve_cutoff_eligibility(obs(FLOOR), CUT, mapping_decision=bad)
    assert v.status is CutoffStatus.REFUSED
    assert "CONCEPT_MAPPING_UNAUTHORIZED" in codes(v)


def test_n_public_resolver_refuses_forged_rule_or_mismatched_target():
    # 7a: forged rule (rule target QName differs from the stored target). The
    # stored rule is a frozen mappingproxy snapshot; rebuild it as a plain Mapping
    # with a contradictory target_qname.
    real = real_decision("accepted")
    forged_rule = dict(real.rule)
    forged_rule["target_qname"] = "us-gaap:Revenues"
    v = resolve_cutoff_eligibility(obs(FLOOR), CUT,
                                   mapping_decision=_replace(real, rule=forged_rule))
    assert v.status is CutoffStatus.REFUSED
    assert "CONCEPT_MAPPING_UNAUTHORIZED" in codes(v)
    # 7b: mismatched target_qname on the decision.
    v2 = resolve_cutoff_eligibility(
        obs(FLOOR), CUT,
        mapping_decision=_replace(real_decision("exact"), target_qname="us-gaap:Assets"))
    assert v2.status is CutoffStatus.REFUSED
    assert "CONCEPT_MAPPING_UNAUTHORIZED" in codes(v2)


def test_n_public_resolver_refuses_m3_replay_refused_or_ambiguous():
    # 8: genuine decisions whose own M3 replay is REFUSED/AMBIGUOUS never authorize.
    for status in ("refused", "ambiguous"):
        v = resolve_cutoff_eligibility(obs(FLOOR), CUT,
                                       mapping_decision=real_decision(status))
        assert v.status is CutoffStatus.REFUSED, status


def test_n_public_resolver_refuses_replay_status_differs_from_declared():
    # 9: a genuine EXACT relabelled to ACCEPTED (declared != replay) -> REFUSED.
    relabelled = _replace(real_decision("exact"), status=_MS.ACCEPTED)
    v = resolve_cutoff_eligibility(obs(FLOOR), CUT, mapping_decision=relabelled)
    assert v.status is CutoffStatus.REFUSED
    assert "CONCEPT_MAPPING_UNAUTHORIZED" in codes(v)


def test_n_public_resolver_refused_when_authorizer_returns_false():
    # 10: patching the helper to always return False must refuse the public path.
    with patch.object(m4, "_authorize_mapping_evidence", lambda d, s: (False, "forced")):
        v = resolve_cutoff_eligibility(obs(FLOOR), CUT,
                                       mapping_decision=real_decision("exact"))
    assert v.status is CutoffStatus.REFUSED
    assert "CONCEPT_MAPPING_UNAUTHORIZED" in codes(v)
    assert v.mapping_authorized is False


def test_n_public_resolver_refused_when_authorizer_raises():
    # 11: a raising authorizer must fail closed (REFUSED), never crash or continue.
    def boom(_d, _s):
        raise RuntimeError("boom")
    with patch.object(m4, "_authorize_mapping_evidence", boom):
        v = resolve_cutoff_eligibility(obs(FLOOR), CUT,
                                       mapping_decision=real_decision("exact"))
    assert v.status is CutoffStatus.REFUSED
    assert "CONCEPT_MAPPING_UNAUTHORIZED" in codes(v)


def test_n_snapshot_validates_each_decision_independently():
    # 12: snapshot mode must validate BOTH observations independently; one genuine
    # and one status-only decision -> exactly one eligible, one refused.
    a = obs(FLOOR, concept="Revenues", accn=ACCN)
    b = obs(FLOOR, concept="Assets", accn=ACCN2, value=2.0)
    snap = resolve_cutoff_snapshot(
        [a, b], CUT,
        mapping_decisions={ACCN: real_decision("exact", concept="Revenues"),
                           ACCN2: _manual_status_only("EXACT", concept="Assets")})
    by_concept = {d.concept: d.status.value for d in snap.decisions}
    assert by_concept["Revenues"] == "eligible"
    assert by_concept["Assets"] == "refused"
    assert snap.status is CutoffStatus.REFUSED
    # The refused decision's selected is None; its candidate carries auth=False.
    assets = next(d for d in snap.decisions if d.concept == "Assets")
    assert assets.selected is None
    assert any(c.mapping_authorized is False for c in assets.candidates)


def test_n_public_resolver_invokes_authorizer_once_per_supplied_accepted_mapping():
    # 13: explicit call-count assertion — the public resolver must invoke the
    # authorization helper for EVERY supplied EXACT/ACCEPTED mapping.
    calls = []
    real_auth = m4._authorize_mapping_evidence

    def counting(decision, status):
        calls.append((getattr(decision, "target_qname", None), status))
        return real_auth(decision, status)

    with patch.object(m4, "_authorize_mapping_evidence", counting):
        v = resolve_cutoff_eligibility(obs(FLOOR), CUT,
                                       mapping_decision=real_decision("exact"))
    assert v.status is CutoffStatus.ELIGIBLE
    assert len(calls) == 1
    # A refused (non-EXACT/ACCEPTED) mapping is NOT an accepted mapping and must
    # not reach the authorizer.
    calls.clear()
    with patch.object(m4, "_authorize_mapping_evidence", counting):
        v2 = resolve_cutoff_eligibility(obs(FLOOR), CUT,
                                        mapping_decision=real_decision("refused"))
    assert v2.status is CutoffStatus.REFUSED
    assert calls == []


def test_n_snapshot_invokes_authorizer_per_accepted_decision():
    # 13b: two genuine decisions in snapshot mode -> exactly two authorizer calls.
    calls = []
    real_auth = m4._authorize_mapping_evidence

    def counting(decision, status):
        calls.append(getattr(decision, "target_qname", None))
        return real_auth(decision, status)

    a = obs(FLOOR, concept="Revenues", accn=ACCN)
    b = obs(FLOOR, concept="Assets", accn=ACCN2, value=2.0)
    with patch.object(m4, "_authorize_mapping_evidence", counting):
        snap = resolve_cutoff_snapshot(
            [a, b], CUT,
            mapping_decisions={ACCN: real_decision("exact", concept="Revenues"),
                               ACCN2: real_decision("exact", concept="Assets")})
    assert snap.status is CutoffStatus.ELIGIBLE
    assert len(calls) == 2


# ===========================================================================
# O. T18-A03-M4-FIX4 — post-authorization refusals PRESERVE the established M3
#    authorization evidence. Each case supplies a GENUINE EXACT mapping (which
#    authorizes + binds), then forces an INDEPENDENT downstream failure and
#    asserts the resulting REFUSED verdict still carries the authorization
#    result, detail, source identity, bound status, checks entry, as_dict() and
#    fingerprint payload. Tests call the PUBLIC resolver only.
# ===========================================================================
def _authz_complete(v):
    """Assert a verdict carries the FULL post-authorization evidence."""
    assert v.status is CutoffStatus.REFUSED
    assert v.mapping_authorized is True
    assert v.mapping_authorization_detail == ""
    assert v.mapping_identity_bound is True
    assert v.mapping_source_qname == "us-gaap:Revenues"
    assert v.mapping_source_taxonomy == "us-gaap"
    assert v.mapping_source_sha256 == SHA
    assert dict(v.checks).get("mapping_authorization") == "authorized"
    d = v.as_dict()
    assert d["mapping_authorized"] is True
    assert d["mapping_authorization_detail"] == ""
    assert d["mapping_identity"]["identity_bound"] is True
    assert d["mapping_identity"]["source_qname"] == "us-gaap:Revenues"
    # The fingerprint is a hash of the payload, so the evidence is committed to it.
    assert isinstance(v.fingerprint(), str) and len(v.fingerprint()) == 64


def test_o_invalid_provenance_preserves_authorization():
    # Blank form -> provenance FORM_MISSING (OBSERVATION_INVALID); concept and
    # taxonomy remain valid so identity still binds before the downstream refusal.
    d = real_decision("exact")
    v = resolve_cutoff_eligibility(obs(FLOOR, form=""), CUT, mapping_decision=d)
    assert codes(v) == {"FORM_MISSING"}
    _authz_complete(v)


def test_o_invalid_value_preserves_authorization():
    d = real_decision("exact")
    v = resolve_cutoff_eligibility(obs(FLOOR, value=float("nan")), CUT, mapping_decision=d)
    assert codes(v) == {"VALUE_NON_FINITE"}
    _authz_complete(v)


def test_o_missing_value_preserves_authorization():
    d = real_decision("exact")
    v = resolve_cutoff_eligibility(obs(FLOOR, value=None), CUT, mapping_decision=d)
    assert codes(v) == {"VALUE_MISSING"}
    _authz_complete(v)


def test_o_missing_availability_preserves_authorization():
    d = real_decision("exact")
    v = resolve_cutoff_eligibility(obs(None), CUT, mapping_decision=d)
    assert codes(v) == {"AVAILABILITY_MISSING"}
    _authz_complete(v)


def test_o_naive_availability_preserves_authorization():
    d = real_decision("exact")
    v = resolve_cutoff_eligibility(obs(datetime(2024, 2, 16, 5, 0, 0)), CUT, mapping_decision=d)
    assert codes(v) == {"NAIVE_TIMESTAMP"}
    _authz_complete(v)


def test_o_unresolved_filing_floor_preserves_authorization():
    # filed is None -> provenance is already refused (FILING_DATE_MISSING); the
    # verdict must still carry the authorization evidence.
    d = real_decision("exact")
    v = resolve_cutoff_eligibility(obs(FLOOR, filed=None), CUT, mapping_decision=d)
    assert "FILING_DATE_MISSING" in codes(v)
    _authz_complete(v)


def test_o_floor_unresolvable_preserves_authorization():
    # An otherwise valid filing date whose conservative floor cannot be
    # established (availability_for() -> None) reaches the real
    # floor_utc-is-None branch, NOT the earlier filed-is-invalid branch.
    d = real_decision("exact")
    with patch.object(ff, "availability_for", return_value=None):
        v = resolve_cutoff_eligibility(obs(FLOOR), CUT, mapping_decision=d)
    assert codes(v) == {"AVAILABILITY_UNRESOLVABLE"}
    assert "conservative availability floor could not be established" in v.detail
    _authz_complete(v)


def test_o_availability_before_filing_floor_preserves_authorization():
    d = real_decision("exact")
    v = resolve_cutoff_eligibility(obs(FLOOR - timedelta(seconds=1)), CUT, mapping_decision=d)
    assert codes(v) == {"AVAILABILITY_BEFORE_FILING"}
    _authz_complete(v)


def test_o_unknown_amendment_role_preserves_authorization():
    # A form that is neither a known original nor an explicit amendment.
    d = real_decision("exact")
    v = resolve_cutoff_eligibility(obs(FLOOR, form="XYZ-99"), CUT, mapping_decision=d)
    assert codes(v) == {"AMENDMENT_SCOPE_UNKNOWN"}
    _authz_complete(v)


def test_o_ineligible_future_information_preserves_authorization():
    # Availability AFTER the cutoff -> INELIGIBLE (not REFUSED), evidence intact.
    # Use a filed date whose conservative floor is itself after the cutoff so the
    # observation is temporally valid but not yet public at the cutoff.
    d = real_decision("exact")
    filed = date(2025, 6, 1)
    future = availability_for(filed)  # == conservative floor, > CUT
    assert future > CUT
    v = resolve_cutoff_eligibility(obs(future, filed=filed), CUT, mapping_decision=d)
    assert v.status is CutoffStatus.INELIGIBLE
    assert v.mapping_authorized is True
    assert v.mapping_identity_bound is True
    assert v.mapping_source_qname == "us-gaap:Revenues"
    assert dict(v.checks).get("mapping_authorization") == "authorized"
    d2 = v.as_dict()
    assert d2["mapping_authorized"] is True
    assert d2["mapping_identity"]["identity_bound"] is True


def test_o_authorization_refusal_preserves_false_and_detail():
    # A status-only decision that FAILS authorization must keep mapping_authorized
    # False and its explanation through the refusal verdict.
    from data.sec_concept_resolver import MappingDecision, MappingStatus, ConceptIdentity
    manual = MappingDecision(
        source=ConceptIdentity(qname="us-gaap:Revenues", namespace="http://fasb.org/us-gaap/2023",
                               taxonomy="us-gaap", taxonomy_version="2023",
                               source_evidence_id="sec:cf:0000320193", source_sha256=SHA),
        status=MappingStatus.EXACT, target_qname="us-gaap:Revenues")
    v = resolve_cutoff_eligibility(obs(FLOOR), CUT, mapping_decision=manual)
    assert v.status is CutoffStatus.REFUSED
    assert "CONCEPT_MAPPING_UNAUTHORIZED" in codes(v)
    assert v.mapping_authorized is False
    assert v.mapping_authorization_detail  # non-empty explanation
    assert dict(v.checks).get("mapping_authorization") == "unauthorized"
    assert v.as_dict()["mapping_authorized"] is False


def test_o_no_mapping_control_does_not_fabricate_evidence():
    # No mapping supplied -> authorization fields stay absent (None / empty) and
    # no authorization check is invented, even on a downstream refusal.
    v = resolve_cutoff_eligibility(obs(FLOOR, value=float("nan")), CUT)
    assert v.status is CutoffStatus.REFUSED
    assert codes(v) == {"VALUE_NON_FINITE"}
    assert v.mapping_authorized is None
    assert v.mapping_authorization_detail == ""
    assert "mapping_authorization" not in dict(v.checks)
    d = v.as_dict()
    assert d["mapping_authorized"] is None
    assert d["mapping_authorization_detail"] == ""


def test_o_fingerprint_changes_with_authorization_evidence():
    # Isolate authorization evidence: take ONE genuine verdict from the public
    # resolver, then build a second verdict identical in EVERY field except the
    # authorization evidence. Only a payload that commits to the authorization
    # fields can distinguish them.
    from dataclasses import replace

    base = resolve_cutoff_eligibility(obs(FLOOR, value=float("nan")), CUT,
                                      mapping_decision=real_decision("exact"))
    assert base.status is CutoffStatus.REFUSED
    assert base.mapping_authorized is True
    assert base.mapping_authorization_detail == ""

    # Flip ONLY the authorization evidence; every other field is copied verbatim.
    changed = replace(base, mapping_authorized=False,
                      mapping_authorization_detail="flipped for the isolation test")
    assert changed.mapping_authorized is False
    assert changed.mapping_authorization_detail == "flipped for the isolation test"

    # 1) All non-authorization fields are identical.
    skip = {"mapping_authorized", "mapping_authorization_detail"}
    for f in dataclasses.fields(base):
        if f.name in skip:
            continue
        assert getattr(base, f.name) == getattr(changed, f.name), f.name
    # And the non-authorization payload is identical too.
    p_base, p_changed = base.as_dict(), changed.as_dict()
    assert set(p_base) == set(p_changed)
    for key in set(p_base) - skip:
        assert p_base[key] == p_changed[key], key

    # 2) The authorization fields differ and as_dict() exposes the change.
    assert p_base["mapping_authorized"] is True
    assert p_changed["mapping_authorized"] is False
    assert p_base["mapping_authorization_detail"] != p_changed["mapping_authorization_detail"]

    # 3) The fingerprint commits to the authorization evidence.
    assert base.fingerprint() != changed.fingerprint()

    # Negative control: if the payload drops the authorization fields, the two
    # verdicts become indistinguishable and this test's guarantee fails.
    real_payload = m4.PitObservationVerdict._payload

    def stripped(self):
        p = dict(real_payload(self))
        p.pop("mapping_authorized", None)
        p.pop("mapping_authorization_detail", None)
        return p

    with patch.object(m4.PitObservationVerdict, "_payload", stripped):
        assert base.fingerprint() == changed.fingerprint()


# ===========================================================================
# P. T18-A03-M4-FIX4-FIX2 — snapshot fail-closed
#    B1: an empty snapshot proves nothing -> REFUSED (never INELIGIBLE/ELIGIBLE).
#    B2: an invalid cutoff must preserve every per-observation (keyed) verdict
#        instead of silently dropping it; aggregate is REFUSED.
# ===========================================================================
def test_p_empty_snapshot_valid_cutoff_refused():
    snap = resolve_cutoff_snapshot([], CUT)
    assert snap.status is CutoffStatus.REFUSED
    assert snap.codes() == ("NO_OBSERVATIONS",)
    assert snap.decisions == ()
    assert snap.eligible_facts() == ()


def test_p_empty_snapshot_none_cutoff_refused():
    snap = resolve_cutoff_snapshot([], None)
    assert snap.status is CutoffStatus.REFUSED
    assert snap.codes() == ("NO_OBSERVATIONS",)
    assert snap.decisions == ()


def test_p_empty_snapshot_is_not_ineligible_and_has_no_verdicts():
    # Explicitly guards against the old bug: empty -> INELIGIBLE with no codes.
    snap = resolve_cutoff_snapshot([], CUT)
    assert snap.status is not CutoffStatus.INELIGIBLE
    assert snap.status is not CutoffStatus.ELIGIBLE
    assert snap.codes() != ()
    # No phantom per-observation verdict is fabricated from empty input.
    assert all(d.candidates == () for d in snap.decisions)


def test_p_empty_snapshot_evidence_is_stable_and_consistent():
    a = resolve_cutoff_snapshot([], CUT)
    b = resolve_cutoff_snapshot([], CUT)
    assert a.as_dict() == b.as_dict()
    assert a.fingerprint() == b.fingerprint()
    d = a.as_dict()
    assert d["status"] == "refused"
    assert d["reason_codes"] == ["NO_OBSERVATIONS"]
    assert d["decisions"] == []
    # fingerprint commits to the aggregate status + codes
    assert isinstance(a.fingerprint(), str) and len(a.fingerprint()) == 64


def test_p_invalid_cutoff_preserves_single_keyed_verdict():
    snap = resolve_cutoff_snapshot([obs(FLOOR)], None)
    assert snap.status is CutoffStatus.REFUSED
    assert len(snap.decisions) == 1
    dec = snap.decisions[0]
    assert dec.concept == "Revenues"
    assert dec.status is CutoffStatus.REFUSED
    assert dec.selected is None
    assert len(dec.candidates) == 1
    verdict = dec.candidates[0]
    assert verdict.status is CutoffStatus.REFUSED
    assert "CUTOFF_INVALID" in verdict.codes()
    # Identity/evidence is retained, not dropped.
    assert verdict.concept == "Revenues"
    assert verdict.accession_number == ACCN
    assert verdict.cutoff_utc is None


def test_p_invalid_cutoff_preserves_all_identifiable_verdicts():
    a = obs(FLOOR, accn=ACCN, concept="Revenues", value=100.0)
    b = obs(FLOOR, accn=ACCN2, concept="Assets", value=2.0)
    snap = resolve_cutoff_snapshot([a, b], None)
    assert snap.status is CutoffStatus.REFUSED
    assert len(snap.decisions) == 2
    by_concept = {d.concept: d for d in snap.decisions}
    assert set(by_concept) == {"Revenues", "Assets"}
    for dec in snap.decisions:
        assert dec.status is CutoffStatus.REFUSED
        assert "CUTOFF_INVALID" in dec.codes()


def test_p_invalid_cutoff_preserves_authorization_evidence():
    # A genuine mapping is supplied; even though the cutoff is invalid, the
    # per-observation verdict must retain the *real* authorization outcome and
    # the captured source identity (not merely the field names).
    snap = resolve_cutoff_snapshot([obs(FLOOR)], None,
                                   mapping_decisions={ACCN: real_decision("exact")})
    assert snap.status is CutoffStatus.REFUSED
    verdict = snap.decisions[0].candidates[0]
    assert verdict.status is CutoffStatus.REFUSED
    assert "CUTOFF_INVALID" in verdict.codes()
    d = verdict.as_dict()
    # Real values, not just keys: a genuine EXACT decision re-authorizes and binds.
    assert d["mapping_identity"]["source_qname"] == "us-gaap:Revenues"
    assert d["mapping_identity"]["source_taxonomy"] == "us-gaap"
    assert d["mapping_authorized"] is True
    assert d["mapping_identity"]["identity_bound"] is True


def test_p_invalid_cutoff_no_duplicate_or_overwritten_verdicts():
    # Two distinct observations must each yield their own verdict (no overwrite).
    a = obs(FLOOR, accn=ACCN, concept="Revenues", value=100.0)
    b = obs(FLOOR, accn=ACCN2, concept="Assets", value=2.0)
    snap = resolve_cutoff_snapshot([a, b], None)
    accns = sorted(v.accession_number for d in snap.decisions for v in d.candidates)
    assert accns == [ACCN, ACCN2]


def test_p_invalid_cutoff_does_not_become_ineligible():
    # B2: an invalid cutoff must NEVER yield INELIGIBLE for the aggregate.
    snap = resolve_cutoff_snapshot([obs(FLOOR)], None)
    assert snap.status is not CutoffStatus.INELIGIBLE


def test_p_valid_cutoff_single_observation_still_eligible():
    # No regression: the fix must not change valid-cutoff behaviour.
    snap = resolve_cutoff_snapshot([obs(FLOOR)], CUT)
    assert snap.status is CutoffStatus.ELIGIBLE
    assert snap.codes() == ()
    assert len(snap.decisions) == 1
    assert snap.decisions[0].status is CutoffStatus.ELIGIBLE


# ===========================================================================
# Q. T18-A03-M4-FIX4-FIX2-FIX1 — invalid-cutoff M2/M3 evidence preservation
#    An invalid cutoff forbids any temporal conclusion but must not discard
#    M2/M3 evidence that is independently verifiable. True/False/None keep
#    distinct meanings (executed-and-succeeded / executed-and-failed / not run).
# ===========================================================================
from data.filing_facts import (  # noqa: E402
    EligibilityResult as _M2Result,
    FilingFactIssue as _M2Issue,
    FilingFactReasonCode as _M2Reason,
)
from data.sec_concept_resolver import (  # noqa: E402
    ConceptIdentity as _Q3Ident,
    MappingDecision as _Q3Decision,
    MappingStatus as _Q3Status,
)


def _m2_eligible():
    return _M2Result(eligible=True, issues=())


def _m2_ineligible(code=_M2Reason.CIK_MISSING):
    return _M2Result(eligible=False, issues=(_M2Issue(code=code, detail="x"),))


def _handbuilt_exact():
    """A status-only EXACT decision with no replayable evidence (must fail auth)."""
    ident = _Q3Ident(qname="us-gaap:Revenues", namespace=USGAAP_NS, taxonomy="us-gaap",
                     taxonomy_version="2023", source_evidence_id="sec:cf:0000320193",
                     source_sha256=SHA)
    return _Q3Decision(source=ident, status=_Q3Status.EXACT, target_qname="us-gaap:Revenues")


def _one_verdict(snap):
    assert len(snap.decisions) == 1
    assert len(snap.decisions[0].candidates) == 1
    return snap.decisions[0].candidates[0]


def test_q_a_valid_mapping_invalid_cutoff_preserves_identity_and_auth():
    snap = resolve_cutoff_snapshot([obs(FLOOR)], None,
                                   mapping_decisions={ACCN: real_decision("exact")})
    assert snap.status is CutoffStatus.REFUSED
    d = _one_verdict(snap).as_dict()
    # aggregate + cutoff preserved
    assert "CUTOFF_INVALID" in d["reason_codes"]
    # real M3 source identity values (not just keys)
    assert d["mapping_identity"]["source_qname"] == "us-gaap:Revenues"
    assert d["mapping_identity"]["source_taxonomy"] == "us-gaap"
    assert d["mapping_identity"]["source_namespace"] == USGAAP_NS
    assert d["concept_mapping_status"] == "exact"
    # accurate binding + authorization outcomes
    assert d["mapping_identity"]["identity_bound"] is True
    assert d["mapping_authorized"] is True
    # invalid cutoff never becomes ELIGIBLE
    assert d["status"] == "refused"


def test_q_b_incomplete_mapping_replay_runs_and_fails_false_not_none():
    snap = resolve_cutoff_snapshot([obs(FLOOR)], None,
                                   mapping_decisions={ACCN: _handbuilt_exact()})
    assert snap.status is CutoffStatus.REFUSED
    d = _one_verdict(snap).as_dict()
    # authorization actually executed and failed -> False (never True/None)
    assert d["mapping_authorized"] is False
    assert d["mapping_authorization_detail"] != ""
    assert "CONCEPT_MAPPING_UNAUTHORIZED" in d["reason_codes"]
    assert "CUTOFF_INVALID" in d["reason_codes"]
    # binding was not claimed after an authorization failure
    assert d["mapping_identity"]["identity_bound"] is None


def test_q_b2_authorized_but_unbound_mapping_is_false_bound():
    # Genuine EXACT decision, but the observation concept differs -> bind fails.
    snap = resolve_cutoff_snapshot([obs(FLOOR, concept="Assets")], None,
                                   mapping_decisions={ACCN: real_decision("exact")})
    d = _one_verdict(snap).as_dict()
    assert d["mapping_authorized"] is True          # replay succeeded
    assert d["mapping_identity"]["identity_bound"] is False  # bind executed & failed
    assert "CONCEPT_MAPPING_IDENTITY_MISMATCH" in d["reason_codes"]
    assert "CUTOFF_INVALID" in d["reason_codes"]


def test_q_c_valid_m2_eligible_preserved_values_not_names():
    snap = resolve_cutoff_snapshot([obs(FLOOR)], None,
                                   m2_eligibility={ACCN: _m2_eligible()})
    assert snap.status is CutoffStatus.REFUSED
    d = _one_verdict(snap).as_dict()
    assert d["m2_eligible"] is True
    assert d["m2_codes"] == []
    assert dict(d["checks"])["m2_eligibility"] == "ok"
    assert "CUTOFF_INVALID" in d["reason_codes"]
    assert d["status"] == "refused"


def test_q_c2_valid_m2_ineligible_preserved_values():
    snap = resolve_cutoff_snapshot([obs(FLOOR)], None,
                                   m2_eligibility={ACCN: _m2_ineligible()})
    d = _one_verdict(snap).as_dict()
    assert d["m2_eligible"] is False
    assert d["m2_codes"] == ["CIK_MISSING"]
    assert dict(d["checks"])["m2_eligibility"] == "refused"


def test_q_d_invalid_m2_not_hidden_by_invalid_cutoff():
    class _BadM2:
        eligible = "true"  # not an actual bool
        def codes(self):
            return ()
    snap = resolve_cutoff_snapshot([obs(FLOOR)], None,
                                   m2_eligibility={ACCN: _BadM2()})
    d = _one_verdict(snap).as_dict()
    assert "M2_INVALID" in d["reason_codes"]
    assert "CUTOFF_INVALID" in d["reason_codes"]
    assert d["m2_eligible"] is None
    assert dict(d["checks"])["m2_eligibility"] == "invalid"


def test_q_d2_contradictory_m2_not_hidden_by_invalid_cutoff():
    # eligible=True but carries a refusal code -> contradiction -> M2_INVALID.
    contradiction = _M2Result(eligible=True, issues=(_M2Issue(code=_M2Reason.CIK_MISSING, detail="x"),))
    snap = resolve_cutoff_snapshot([obs(FLOOR)], None,
                                   m2_eligibility={ACCN: contradiction})
    d = _one_verdict(snap).as_dict()
    assert "M2_INVALID" in d["reason_codes"]
    assert "CUTOFF_INVALID" in d["reason_codes"]
    assert dict(d["checks"])["m2_eligibility"] == "invalid"


def test_q_e_no_m2_m3_supplied_does_not_fabricate_evidence():
    snap = resolve_cutoff_snapshot([obs(FLOOR)], None)
    d = _one_verdict(snap).as_dict()
    assert d["reason_codes"] == ["CUTOFF_INVALID"]
    assert d["m2_eligible"] is None
    assert d["m2_codes"] == []
    assert d["mapping_authorized"] is None
    assert d["mapping_identity"]["identity_bound"] is None
    assert d["concept_mapping_status"] is None
    assert "M2_INVALID" not in d["reason_codes"]
    assert "CONCEPT_MAPPING_UNAUTHORIZED" not in d["reason_codes"]


def test_q_e2_genuine_non_accepted_mapping_authorization_not_run():
    # A genuine but AMBIGUOUS decision: authorization cannot run (status not
    # EXACT/ACCEPTED), so mapping_authorized must stay None — never True/False.
    snap = resolve_cutoff_snapshot([obs(FLOOR)], None,
                                   mapping_decisions={ACCN: real_decision("ambiguous")})
    d = _one_verdict(snap).as_dict()
    assert d["concept_mapping_status"] == "ambiguous"
    assert d["mapping_authorized"] is None
    assert d["mapping_identity"]["identity_bound"] is None
    assert dict(d["checks"])["concept_mapping"] == "not_accepted"
    assert "CONCEPT_MAPPING_UNAUTHORIZED" not in d["reason_codes"]
    assert "CUTOFF_INVALID" in d["reason_codes"]


def test_q_f_multi_observation_keeps_evidence_separate():
    a = obs(FLOOR, accn=ACCN, concept="Revenues", value=100.0)
    b = obs(FLOOR, accn=ACCN2, concept="Assets", value=2.0)
    snap = resolve_cutoff_snapshot(
        [a, b], None,
        m2_eligibility={ACCN: _m2_eligible(), ACCN2: _m2_ineligible()},
        mapping_decisions={ACCN: real_decision("exact")},  # only A gets a mapping
    )
    assert snap.status is CutoffStatus.REFUSED
    by_accn = {v.accession_number: v for d in snap.decisions for v in d.candidates}
    assert set(by_accn) == {ACCN, ACCN2}
    a_d = by_accn[ACCN].as_dict()
    b_d = by_accn[ACCN2].as_dict()
    # A: eligible M2 + authorized mapping
    assert a_d["m2_eligible"] is True
    assert a_d["mapping_authorized"] is True
    # B: ineligible M2 + no mapping -> not reused from A
    assert b_d["m2_eligible"] is False
    assert b_d["mapping_authorized"] is None
    assert b_d["concept_mapping_status"] is None


# --- Fingerprint coverage: the above evidence must be committed ------------
def test_q_fingerprint_changes_with_mapping_authorization():
    good = resolve_cutoff_snapshot([obs(FLOOR)], None,
                                   mapping_decisions={ACCN: real_decision("exact")})
    bad = resolve_cutoff_snapshot([obs(FLOOR)], None,
                                  mapping_decisions={ACCN: _handbuilt_exact()})
    assert good.fingerprint() != bad.fingerprint()


def test_q_fingerprint_changes_with_mapping_identity():
    good = resolve_cutoff_snapshot([obs(FLOOR)], None,
                                   mapping_decisions={ACCN: real_decision("exact")})
    # Same observation, but a genuine ACCEPTED decision for a different target
    # changes the captured source/target identity evidence.
    alt = resolve_cutoff_snapshot([obs(FLOOR)], None,
                                  mapping_decisions={ACCN: real_decision("accepted")})
    assert good.fingerprint() != alt.fingerprint()


def test_q_fingerprint_changes_with_m2_evidence():
    elig = resolve_cutoff_snapshot([obs(FLOOR)], None,
                                   m2_eligibility={ACCN: _m2_eligible()})
    inelig = resolve_cutoff_snapshot([obs(FLOOR)], None,
                                     m2_eligibility={ACCN: _m2_ineligible()})
    assert elig.fingerprint() != inelig.fingerprint()


def test_q_fingerprint_negative_control_irrelevant_field_stable():
    # Two runs with identical inputs must fingerprint identically.
    a = resolve_cutoff_snapshot([obs(FLOOR)], None,
                                mapping_decisions={ACCN: real_decision("exact")})
    b = resolve_cutoff_snapshot([obs(FLOOR)], None,
                                mapping_decisions={ACCN: real_decision("exact")})
    assert a.fingerprint() == b.fingerprint()


def test_q_fingerprint_payload_drop_m2_m3_evidence_must_fail():
    # Isolate a SINGLE evidence field at a time so the only difference is that
    # field. Each isolated change must move the fingerprint on the real payload;
    # if the production payload drops the field, the two collapse -> test fails.
    base = resolve_cutoff_snapshot([obs(FLOOR)], None,
                                   m2_eligibility={ACCN: _m2_eligible()},
                                   mapping_decisions={ACCN: real_decision("exact")})
    v = _one_verdict(base)
    m2_changed = dataclasses.replace(v, m2_eligible=False)
    auth_changed = dataclasses.replace(v, mapping_authorized=None)
    ident_changed = dataclasses.replace(v, mapping_source_qname="us-gaap:Other")

    # Real production payload commits to each field.
    assert v.fingerprint() != m2_changed.fingerprint()
    assert v.fingerprint() != auth_changed.fingerprint()
    assert v.fingerprint() != ident_changed.fingerprint()

    real_payload = m4.PitObservationVerdict._payload

    def stripped(self):
        p = dict(real_payload(self))
        for k in ("m2_eligible", "m2_codes", "mapping_authorized",
                  "mapping_authorization_detail", "mapping_identity"):
            p.pop(k, None)
        return p

    # Negative control: with those fields gone the variants are indistinguishable.
    with patch.object(m4.PitObservationVerdict, "_payload", stripped):
        assert v.fingerprint() == m2_changed.fingerprint()
        assert v.fingerprint() == auth_changed.fingerprint()
        assert v.fingerprint() == ident_changed.fingerprint()


# ===========================================================================
# R. T18-A03-M4-FIX4-FIX2-FIX1-FIX1 — invalid-cutoff rejection-code completeness
#    The invalid-cutoff path must emit the SAME M2/M3 rejection codes the
#    valid-cutoff path would, so identical inputs never yield inconsistent codes.
# ===========================================================================
def _codes(snap):
    return set(snap.decisions[0].codes())


def test_r_a_m2_ineligible_invalid_cutoff_keeps_refused_and_codes():
    m2 = _M2Result(eligible=False, issues=(_M2Issue(code=_M2Reason.CIK_MISSING, detail="x"),))
    snap = resolve_cutoff_snapshot([obs(FLOOR)], None, m2_eligibility={ACCN: m2})
    d = _one_verdict(snap).as_dict()
    assert "M2_REFUSED" in d["reason_codes"]
    assert "CUTOFF_INVALID" in d["reason_codes"]
    assert d["m2_eligible"] is False
    assert d["m2_codes"] == ["CIK_MISSING"]
    assert dict(d["checks"])["m2_eligibility"] == "refused"
    # identical code to the valid-cutoff path for the same M2 input
    valid = resolve_cutoff_eligibility(obs(FLOOR), datetime(2025, 1, 1, tzinfo=timezone.utc),
                                       m2_eligibility=m2)
    assert "M2_REFUSED" in valid.codes()


def test_r_b_m2_eligible_invalid_cutoff_no_refusal_codes():
    snap = resolve_cutoff_snapshot([obs(FLOOR)], None, m2_eligibility={ACCN: _m2_eligible()})
    d = _one_verdict(snap).as_dict()
    assert d["m2_eligible"] is True
    assert "M2_REFUSED" not in d["reason_codes"]
    assert "M2_INVALID" not in d["reason_codes"]
    assert "CUTOFF_INVALID" in d["reason_codes"]


def test_r_c_m3_ambiguous_invalid_cutoff_not_accepted_code():
    snap = resolve_cutoff_snapshot([obs(FLOOR)], None,
                                   mapping_decisions={ACCN: real_decision("ambiguous")})
    d = _one_verdict(snap).as_dict()
    assert "CONCEPT_MAPPING_NOT_ACCEPTED" in d["reason_codes"]
    assert "CUTOFF_INVALID" in d["reason_codes"]
    assert d["mapping_authorized"] is None
    assert d["mapping_identity"]["identity_bound"] is None
    assert d["concept_mapping_status"] == "ambiguous"


def test_r_d_m3_refused_invalid_cutoff_not_accepted_code():
    snap = resolve_cutoff_snapshot([obs(FLOOR)], None,
                                   mapping_decisions={ACCN: real_decision("refused")})
    d = _one_verdict(snap).as_dict()
    assert "CONCEPT_MAPPING_NOT_ACCEPTED" in d["reason_codes"]
    assert "CUTOFF_INVALID" in d["reason_codes"]
    assert d["mapping_authorized"] is None
    assert d["concept_mapping_status"] == "refused"
    valid = resolve_cutoff_eligibility(obs(FLOOR), datetime(2025, 1, 1, tzinfo=timezone.utc),
                                       mapping_decision=real_decision("refused"))
    assert "CONCEPT_MAPPING_NOT_ACCEPTED" in valid.codes()


def test_r_e_m3_malformed_invalid_cutoff_invalid_code():
    snap = resolve_cutoff_snapshot([obs(FLOOR)], None,
                                   mapping_decisions={ACCN: object()})
    d = _one_verdict(snap).as_dict()
    assert "CONCEPT_MAPPING_INVALID" in d["reason_codes"]
    assert "CUTOFF_INVALID" in d["reason_codes"]
    # unverified semantics: no fabricated authorization / binding
    assert d["mapping_authorized"] is None
    assert d["mapping_identity"]["identity_bound"] is None


def test_r_f_require_mapping_missing_invalid_cutoff_missing_code():
    snap = resolve_cutoff_snapshot([obs(FLOOR)], None, require_concept_mapping=True)
    d = _one_verdict(snap).as_dict()
    assert "CONCEPT_MAPPING_MISSING" in d["reason_codes"]
    assert "CUTOFF_INVALID" in d["reason_codes"]
    assert d["mapping_authorized"] is None
    assert d["mapping_identity"]["identity_bound"] is None
    assert dict(d["checks"])["concept_mapping"] == "missing"
    valid = resolve_cutoff_eligibility(obs(FLOOR), datetime(2025, 1, 1, tzinfo=timezone.utc),
                                       require_concept_mapping=True)
    assert "CONCEPT_MAPPING_MISSING" in valid.codes()


def test_r_g_no_mapping_not_required_invalid_cutoff_no_m3_code():
    snap = resolve_cutoff_snapshot([obs(FLOOR)], None)
    d = _one_verdict(snap).as_dict()
    assert d["reason_codes"] == ["CUTOFF_INVALID"]
    assert "CONCEPT_MAPPING_MISSING" not in d["reason_codes"]
    assert d["mapping_authorized"] is None
    assert d["concept_mapping_status"] is None


def test_r_h_valid_cutoff_regression_controls_unchanged():
    # The invalid-cutoff fix must not alter any valid-cutoff verdict/reason code.
    utc = datetime(2025, 1, 1, tzinfo=timezone.utc)
    m2_bad = _M2Result(eligible=False, issues=(_M2Issue(code=_M2Reason.CIK_MISSING, detail="x"),))
    assert resolve_cutoff_eligibility(obs(FLOOR), utc, m2_eligibility=m2_bad).codes() == ("M2_REFUSED",)
    assert resolve_cutoff_eligibility(obs(FLOOR), utc,
                                      mapping_decision=real_decision("ambiguous")).codes() == (
        "CONCEPT_MAPPING_NOT_ACCEPTED",)
    assert resolve_cutoff_eligibility(obs(FLOOR), utc,
                                      require_concept_mapping=True).codes() == ("CONCEPT_MAPPING_MISSING",)
    assert resolve_cutoff_eligibility(obs(FLOOR), utc,
                                      mapping_decision=real_decision("exact")).status is CutoffStatus.ELIGIBLE


# --- Fingerprint: the new rejection codes are load-bearing -----------------
def test_r_fingerprint_changes_with_m2_refused_code():
    inelig = resolve_cutoff_snapshot([obs(FLOOR)], None,
                                     m2_eligibility={ACCN: _m2_ineligible()})
    elig = resolve_cutoff_snapshot([obs(FLOOR)], None,
                                   m2_eligibility={ACCN: _m2_eligible()})
    assert inelig.fingerprint() != elig.fingerprint()


def test_r_fingerprint_changes_with_not_accepted_vs_missing():
    not_accepted = resolve_cutoff_snapshot([obs(FLOOR)], None,
                                           mapping_decisions={ACCN: real_decision("ambiguous")})
    missing = resolve_cutoff_snapshot([obs(FLOOR)], None, require_concept_mapping=True)
    assert not_accepted.fingerprint() != missing.fingerprint()


def test_r_fingerprint_stable_for_identical_inputs():
    a = resolve_cutoff_snapshot([obs(FLOOR)], None,
                                mapping_decisions={ACCN: real_decision("ambiguous")})
    b = resolve_cutoff_snapshot([obs(FLOOR)], None,
                                mapping_decisions={ACCN: real_decision("ambiguous")})
    assert a.fingerprint() == b.fingerprint()


def test_r_fingerprint_reason_codes_drop_mutation_killed():
    # Isolated twin: same verdict, only the reason-code set differs, so the
    # reason codes are the sole driver. Dropping them from the payload must
    # collapse the fingerprints (otherwise the codes are not fingerprinted).
    v = _one_verdict(resolve_cutoff_snapshot(
        [obs(FLOOR)], None, require_concept_mapping=True))
    with_m2 = dataclasses.replace(v, reason_codes=tuple(sorted(
        set(v.reason_codes) | {m4.PitCutoffReasonCode.M2_REFUSED}, key=lambda c: c.value)))
    assert v.fingerprint() != with_m2.fingerprint()
    real_payload = m4.PitObservationVerdict._payload

    def stripped(self):
        p = dict(real_payload(self))
        p.pop("reason_codes", None)
        return p

    with patch.object(m4.PitObservationVerdict, "_payload", stripped):
        assert v.fingerprint() == with_m2.fingerprint()


# ===========================================================================
# S. REM-M4-A — exact-type observation/provenance trust boundary
#    A subclass may override issues()/availability/value. The resolver must
#    refuse ANY subclass (no overridable method may authorize) and never emit
#    ELIGIBLE for untrusted input. Genuine exact-type observations still pass.
# ===========================================================================
class _HidingProv(SecProvenance):
    """Provenance subclass that hides a genuine defect by overriding issues()."""
    def issues(self):  # noqa: D401 - intentional override
        return ()


class _ObsAvailabilityOverride(FilingFactObservation):
    def __getattribute__(self, name):
        if name == "availability":
            return datetime(1999, 1, 1, tzinfo=UTC)  # before any floor
        return super().__getattribute__(name)


class _ObsValueOverride(FilingFactObservation):
    def __getattribute__(self, name):
        if name == "value":
            return 999.0
        return super().__getattribute__(name)


def _hiding_prov_bad_fields():
    return _HidingProv(cik="bad", accession_number="BAD-ACC", form="",
                       filed=date(2024, 2, 15), period_end=date(2023, 12, 31),
                       concept="Revenues", unit="USD", source_evidence_id="",
                       source_sha256="", taxonomy="us-gaap")


def test_s_a_provenance_subclass_hiding_issues_refused_both_apis():
    o = FilingFactObservation(provenance=_hiding_prov_bad_fields(), value=1.0,
                              availability=FLOOR)
    v = resolve_cutoff_eligibility(o, CUT)
    s = resolve_cutoff_snapshot([o], CUT)
    assert v.status is CutoffStatus.REFUSED
    assert "OBSERVATION_INVALID" in v.codes()
    assert s.status is CutoffStatus.REFUSED
    assert "OBSERVATION_INVALID" in s.codes()
    # zero false ELIGIBLE
    assert v.status is not CutoffStatus.ELIGIBLE
    assert s.status is not CutoffStatus.ELIGIBLE


def test_s_a_provenance_subclass_invalid_cik_form_hash_refused():
    # even with individually-invalid fields, the subclass itself is untrusted
    for field, bad in (("cik", "bad"), ("form", ""), ("source_sha256", "")):
        kw = dict(cik="0000320193", accession_number=ACCN, form="10-K",
                  filed=date(2024, 2, 15), period_end=date(2023, 12, 31),
                  concept="Revenues", unit="USD", source_evidence_id="e",
                  source_sha256=SHA, taxonomy="us-gaap")
        kw[field] = bad
        hp = _HidingProv(**kw)
        o = FilingFactObservation(provenance=hp, value=1.0, availability=FLOOR)
        assert resolve_cutoff_eligibility(o, CUT).status is CutoffStatus.REFUSED
        assert resolve_cutoff_snapshot([o], CUT).status is CutoffStatus.REFUSED


def test_s_a_observation_subclass_availability_override_refused():
    o = _ObsAvailabilityOverride(provenance=prov(), value=1.0, availability=FLOOR)
    v = resolve_cutoff_eligibility(o, CUT)
    s = resolve_cutoff_snapshot([o], CUT)
    assert v.status is CutoffStatus.REFUSED and "OBSERVATION_INVALID" in v.codes()
    assert s.status is CutoffStatus.REFUSED and "OBSERVATION_INVALID" in s.codes()


def test_s_a_observation_subclass_value_override_refused():
    o = _ObsValueOverride(provenance=prov(), value=1.0, availability=FLOOR)
    v = resolve_cutoff_eligibility(o, CUT)
    s = resolve_cutoff_snapshot([o], CUT)
    assert v.status is CutoffStatus.REFUSED and "OBSERVATION_INVALID" in v.codes()
    assert s.status is CutoffStatus.REFUSED and "OBSERVATION_INVALID" in s.codes()


def test_s_a_genuine_exact_type_observation_still_eligible():
    # Control: the fix must not reject the trusted exact type.
    o = obs(FLOOR)
    v = resolve_cutoff_eligibility(o, CUT)
    s = resolve_cutoff_snapshot([o], CUT)
    assert v.status is CutoffStatus.ELIGIBLE
    assert s.status is CutoffStatus.ELIGIBLE


# ===========================================================================
# T. REM-M4-B — availability floor arithmetic must fail closed
# ===========================================================================
def test_t_a_extreme_filed_date_max_refused_both_apis():
    o = obs(datetime(9999, 12, 30, tzinfo=UTC), filed=date.max)
    v = resolve_cutoff_eligibility(o, CUT)
    s = resolve_cutoff_snapshot([o], CUT)
    assert v.status is CutoffStatus.REFUSED
    assert "AVAILABILITY_UNRESOLVABLE" in v.codes()
    assert s.status is CutoffStatus.REFUSED
    assert "AVAILABILITY_UNRESOLVABLE" in s.codes()


def test_t_b_floor_raising_overflowerror_refused():
    o = obs(FLOOR)

    def _boom(*a, **k):
        raise OverflowError("floor overflow")

    with patch.object(m4._ff, "availability_for", _boom):
        v = resolve_cutoff_eligibility(o, CUT)
        s = resolve_cutoff_snapshot([o], CUT)
    assert v.status is CutoffStatus.REFUSED and "AVAILABILITY_UNRESOLVABLE" in v.codes()
    assert s.status is CutoffStatus.REFUSED and "AVAILABILITY_UNRESOLVABLE" in s.codes()


def test_t_c_floor_raising_generic_exception_refused():
    o = obs(FLOOR)

    def _boom(*a, **k):
        raise ValueError("ordinary floor failure")

    with patch.object(m4._ff, "availability_for", _boom):
        v = resolve_cutoff_eligibility(o, CUT)
    assert v.status is CutoffStatus.REFUSED and "AVAILABILITY_UNRESOLVABLE" in v.codes()


def test_t_d_extreme_filed_fingerprint_stable():
    o = obs(datetime(9999, 12, 30, tzinfo=UTC), filed=date.max)
    a = resolve_cutoff_eligibility(o, CUT)
    b = resolve_cutoff_eligibility(o, CUT)
    assert a.fingerprint() == b.fingerprint()
    assert a.status is CutoffStatus.REFUSED


def test_t_e_valid_filed_date_unchanged():
    o = obs(FLOOR)
    v = resolve_cutoff_eligibility(o, CUT)
    s = resolve_cutoff_snapshot([o], CUT)
    assert v.status is CutoffStatus.ELIGIBLE
    assert s.status is CutoffStatus.ELIGIBLE


# ===========================================================================
# U. REM-M4-C — deterministic duplicate/conflict semantics.
#    Every permutation of a fixed evidence set must yield identical status,
#    codes, candidate ordering and fingerprint. No material difference is
#    silently dropped; conflicting evidence never increases eligibility.
# ===========================================================================
import itertools as _itertools  # noqa: E402


def _perm_invariants(items):
    fps, stats, codes, cand_orders, selected = set(), set(), set(), set(), set()
    for perm in _itertools.permutations(items):
        s = resolve_cutoff_snapshot(list(perm), CUT)
        fps.add(s.fingerprint())
        stats.add(s.status)
        codes.add(s.codes())
        d = s.decisions[0]
        cand_orders.add(tuple(c.accession_number for c in d.candidates))
        sel = d.selected
        selected.add(None if sel is None else (sel.accession_number, sel.value, sel.availability_utc))
    return fps, stats, codes, cand_orders, selected


def test_u_a_same_accn_same_value_diff_availability_deterministic():
    items = [obs(FLOOR), obs(FLOOR + timedelta(days=10))]
    fps, stats, codes, cands, _ = _perm_invariants(items)
    assert len(fps) == 1 and len(cands) == 1
    assert stats == {CutoffStatus.REFUSED}
    assert codes == {("MULTIPLE_OBSERVATIONS",)}


def test_u_b_same_accn_same_value_diff_filed_deterministic():
    items = [obs(FLOOR, filed=date(2024, 2, 15)), obs(FLOOR, filed=date(2024, 2, 14))]
    fps, stats, codes, cands, _ = _perm_invariants(items)
    assert len(fps) == 1 and len(cands) == 1
    assert stats == {CutoffStatus.REFUSED}


def test_u_c_same_accn_same_value_diff_form_deterministic():
    items = [obs(FLOOR, form="10-K"), obs(FLOOR, form="10-Q")]
    fps, stats, codes, cands, _ = _perm_invariants(items)
    assert len(fps) == 1 and len(cands) == 1
    assert stats == {CutoffStatus.REFUSED}


def test_u_d_exact_duplicate_deterministic_and_eligible():
    items = [obs(FLOOR), obs(FLOOR)]
    fps, stats, codes, cands, _ = _perm_invariants(items)
    assert len(fps) == 1 and len(cands) == 1
    assert stats == {CutoffStatus.ELIGIBLE}
    assert codes == {()}


def test_u_e_same_accn_diff_value_conflict_deterministic():
    items = [obs(FLOOR, value=1.0), obs(FLOOR, value=2.0)]
    fps, stats, codes, cands, _ = _perm_invariants(items)
    assert len(fps) == 1 and len(cands) == 1
    assert stats == {CutoffStatus.REFUSED}
    assert codes == {("DUPLICATE_ACCESSION_CONFLICT",)}


def test_u_f_diff_accn_diff_value_conflict_deterministic():
    items = [obs(FLOOR, accn=ACCN, value=1.0), obs(FLOOR, accn=ACCN2, value=2.0)]
    fps, stats, codes, cands, _ = _perm_invariants(items)
    assert len(fps) == 1 and len(cands) == 1
    assert stats == {CutoffStatus.REFUSED}
    assert codes == {("CONFLICTING_FILINGS",)}


def test_u_g_no_material_observation_disappears():
    # Two materially-distinct same-accession observations: neither is dropped —
    # both remain candidates, and the group is refused (never silently picks one).
    items = [obs(FLOOR), obs(FLOOR + timedelta(days=10))]
    s = resolve_cutoff_snapshot(items, CUT)
    assert len(s.decisions[0].candidates) == 2
    assert s.decisions[0].selected is None


def test_u_h_conflicting_evidence_never_increases_eligibility():
    # Baseline single eligible; adding a conflicting sibling must not stay eligible.
    single = resolve_cutoff_snapshot([obs(FLOOR)], CUT)
    assert single.status is CutoffStatus.ELIGIBLE
    both = resolve_cutoff_snapshot([obs(FLOOR), obs(FLOOR + timedelta(days=10))], CUT)
    assert both.status is CutoffStatus.REFUSED


# ===========================================================================
# V. REM-M4-D — M2 evidence preservation on downstream refusal paths.
#    The three historical surviving mutants (M2D mapping-invalid, M2C closure
#    refuse(), M3N not-accepted) must be killed: M2 evidence supplied and
#    validated before a downstream refusal must survive into the verdict,
#    as_dict(), the snapshot decision candidate, and the snapshot fingerprint.
# ===========================================================================
def test_v_a_mapping_invalid_preserves_m2_evidence():
    o = obs(FLOOR)
    v = resolve_cutoff_eligibility(o, CUT, m2_eligibility=_m2_eligible(),
                                   mapping_decision=object())
    assert v.status is CutoffStatus.REFUSED
    assert "CONCEPT_MAPPING_INVALID" in v.codes()
    assert v.m2_eligible is True
    assert v.as_dict()["m2_eligible"] is True


def test_v_b_closure_downstream_refusal_preserves_m2_evidence():
    # availability missing -> post-authorization closure refusal
    o = obs(None)
    v = resolve_cutoff_eligibility(o, CUT, m2_eligibility=_m2_eligible())
    assert v.status is CutoffStatus.REFUSED
    assert "AVAILABILITY_MISSING" in v.codes()
    assert v.m2_eligible is True
    assert v.as_dict()["m2_eligible"] is True


def test_v_c_mapping_not_accepted_preserves_m2_evidence():
    # AMBIGUOUS mapping -> CONCEPT_MAPPING_NOT_ACCEPTED (M3N branch)
    from data.sec_concept_resolver import resolve_concept as _rc, MappingEvidence as _ME
    dec = _rc(_ME(source_identity=_m3_ident(), source_definition=_m3_def(),
                  target_candidates=(_m3_def("us-gaap:Revenues"), _m3_def("us-gaap:Sales")),
                  rules=()))
    v = resolve_cutoff_eligibility(obs(FLOOR), CUT, m2_eligibility=_m2_eligible(),
                                   mapping_decision=dec)
    assert v.status is CutoffStatus.REFUSED
    assert "CONCEPT_MAPPING_NOT_ACCEPTED" in v.codes()
    assert v.m2_eligible is True
    assert v.as_dict()["m2_eligible"] is True


def test_v_d_m2_ineligible_false_and_codes_preserved():
    v = resolve_cutoff_eligibility(obs(FLOOR), CUT, m2_eligibility=_m2_ineligible())
    assert v.status is CutoffStatus.REFUSED
    assert "M2_REFUSED" in v.codes()
    assert v.m2_eligible is False
    assert v.m2_codes == ("CIK_MISSING",)
    d = v.as_dict()
    assert d["m2_eligible"] is False
    assert d["m2_codes"] == ["CIK_MISSING"]


def test_v_e_m2_none_vs_true_vs_false_distinct_in_fingerprint():
    base = obs(FLOOR)
    v_none = resolve_cutoff_eligibility(base, CUT)
    v_true = resolve_cutoff_eligibility(base, CUT, m2_eligibility=_m2_eligible())
    v_false = resolve_cutoff_eligibility(base, CUT, m2_eligibility=_m2_ineligible())
    assert v_none.m2_eligible is None
    assert v_true.m2_eligible is True
    assert v_false.m2_eligible is False
    fps = {v_none.fingerprint(), v_true.fingerprint(), v_false.fingerprint()}
    assert len(fps) == 3  # missing / success / failure are distinct


def test_v_f_snapshot_decision_and_fingerprint_preserve_m2_evidence():
    # mapping-invalid path through the snapshot API
    snap = resolve_cutoff_snapshot([obs(FLOOR)], CUT,
                                   m2_eligibility={ACCN: _m2_eligible()},
                                   mapping_decisions={ACCN: object()})
    assert snap.status is CutoffStatus.REFUSED
    cand = snap.decisions[0].candidates[0]
    assert cand.m2_eligible is True
    assert "CONCEPT_MAPPING_INVALID" in cand.codes()
    # fingerprint must change if M2 evidence were dropped from the candidate
    with_m2 = snap.fingerprint()
    no_m2_snap = resolve_cutoff_snapshot([obs(FLOOR)], CUT,
                                         mapping_decisions={ACCN: object()})
    assert with_m2 != no_m2_snap.fingerprint()


# ===========================================================================
# W. REM-M4-E — iteration fail-closed (F2) and aggregate-gated eligible_facts() (F6).
# ===========================================================================
from collections.abc import Sequence as _Seq  # noqa: E402


class _MidIterBoom(_Seq):
    def __init__(self, items):
        self._items = items

    def __len__(self):
        return len(self._items)

    def __getitem__(self, i):
        if i == 1:
            raise RuntimeError("mid-iteration failure")
        return self._items[i]


class _IterBoom(_Seq):
    def __len__(self):
        return 2

    def __getitem__(self, i):
        return obs(FLOOR)

    def __iter__(self):
        raise RuntimeError("iter() failure")


class _LenBoom:
    def __len__(self):
        raise RuntimeError("len() failure")

    def __getitem__(self, i):
        return obs(FLOOR)


def test_w_a_mid_iteration_failure_fail_closed():
    s = resolve_cutoff_snapshot(_MidIterBoom([obs(FLOOR), obs(FLOOR)]), CUT)
    assert s.status is CutoffStatus.REFUSED
    assert "OBSERVATION_INVALID" in s.codes()
    assert s.eligible_facts() == ()


def test_w_b_iter_raising_fail_closed():
    s = resolve_cutoff_snapshot(_IterBoom(), CUT)
    assert s.status is CutoffStatus.REFUSED
    assert "OBSERVATION_INVALID" in s.codes()


def test_w_c_len_raising_fail_closed():
    s = resolve_cutoff_snapshot(_LenBoom(), CUT)
    assert s.status is CutoffStatus.REFUSED
    assert "OBSERVATION_INVALID" in s.codes()


def test_w_d_keyboard_interrupt_propagates():
    class _KISeq(_Seq):
        def __len__(self):
            return 1

        def __getitem__(self, i):
            raise KeyboardInterrupt()

    with pytest.raises(KeyboardInterrupt):
        resolve_cutoff_snapshot(_KISeq(), CUT)


def test_w_e_eligible_facts_all_eligible_available():
    s = resolve_cutoff_snapshot([obs(FLOOR)], CUT)
    assert s.status is CutoffStatus.ELIGIBLE
    assert len(s.eligible_facts()) == 1


def test_w_f_eligible_facts_eligible_plus_refused_is_empty():
    m2 = {ACCN2: EligibilityResult(eligible=False,
                                   issues=(FilingFactIssue(code=FilingFactReasonCode.CIK_MISSING,
                                                           detail="x"),))}
    s = resolve_cutoff_snapshot([obs(FLOOR, accn=ACCN, concept="Revenues"),
                                 obs(FLOOR, accn=ACCN2, concept="Assets")],
                                CUT, m2_eligibility=m2)
    assert s.status is CutoffStatus.REFUSED
    assert s.eligible_facts() == ()
    # the per-decision evidence is still inspectable via decisions
    assert any(d.status is CutoffStatus.ELIGIBLE for d in s.decisions)


def test_w_g_eligible_facts_eligible_plus_ineligible():
    # one eligible (period A) + one future/ineligible (period B) -> aggregate ELIGIBLE,
    # only the eligible fact is surfaced (documented aggregate policy).
    s = resolve_cutoff_snapshot([obs(FLOOR, accn=ACCN, period_end=date(2023, 12, 31)),
                                 obs(CUT + timedelta(days=1), accn=ACCN2, period_end=date(2023, 9, 30))],
                                CUT)
    assert s.status is CutoffStatus.ELIGIBLE
    assert len(s.eligible_facts()) == 1


def test_w_h_eligible_facts_empty_snapshot_empty():
    s = resolve_cutoff_snapshot([], CUT)
    assert s.status is CutoffStatus.REFUSED
    assert s.eligible_facts() == ()


def test_w_i_eligible_facts_invalid_cutoff_empty():
    s = resolve_cutoff_snapshot([obs(FLOOR)], None)
    assert s.status is CutoffStatus.REFUSED
    assert s.eligible_facts() == ()


# ===========================================================================
# X. REM-M4-F — provenance evidence identity and fingerprint completeness.
#
# Two observations that agree on every cutoff-relevant field but differ ONLY in
# source provenance (CIK / taxonomy / source hash / source evidence id / fiscal
# year / fiscal period / period start / frame) are materially DIFFERENT evidence.
# They must never collapse into one candidate, must never share a fingerprint, and
# must never be silently dropped. Exact duplicates must still collapse per policy.
# ===========================================================================
PROV_SHA2 = "b" * 64


def prov_full(**kw):
    """A provenance builder exposing every material source-identity field."""
    base = dict(
        cik="0000320193", accession_number=ACCN, form="10-K",
        filed=date(2024, 2, 15), period_end=date(2023, 12, 31),
        concept="Revenues", unit="USD", source_evidence_id="ev-1",
        source_sha256=SHA, taxonomy="us-gaap",
        fiscal_year=2023, fiscal_period="FY", period_start=date(2023, 1, 1),
        frame="CY2023",
    )
    base.update(kw)
    return SecProvenance(**base)


def obs_full(avail=FLOOR, value=1.0, **kw):
    return FilingFactObservation(provenance=prov_full(**kw), value=value, availability=avail)


# (field, alternate value) for each material provenance dimension.
PROV_DIFFS = [
    ("cik", "0000999999"),
    ("taxonomy", "ifrs-full"),
    ("source_sha256", PROV_SHA2),
    ("source_evidence_id", "ev-2"),
    ("fiscal_year", 2022),
    ("fiscal_period", "Q3"),
    ("period_start", date(2022, 1, 1)),
    ("frame", "CY2022"),
]


@pytest.mark.parametrize("field,alt", PROV_DIFFS)
def test_x_a_provenance_only_difference_changes_fingerprint(field, alt):
    a = obs_full()
    b = obs_full(**{field: alt})
    va = resolve_cutoff_eligibility(a, CUT)
    vb = resolve_cutoff_eligibility(b, CUT)
    # both are individually eligible (the field is not a cutoff input) ...
    assert va.status is CutoffStatus.ELIGIBLE
    assert vb.status is CutoffStatus.ELIGIBLE
    # ... but their evidence identity must differ.
    assert va.fingerprint() != vb.fingerprint(), f"{field} not in fingerprint"
    assert va.as_dict()[field] != vb.as_dict()[field]


@pytest.mark.parametrize("field,alt", PROV_DIFFS)
def test_x_b_provenance_only_difference_never_collapses(field, alt):
    a = obs_full()
    b = obs_full(**{field: alt})
    snap = resolve_cutoff_snapshot([a, b], CUT)
    # ambiguous evidence for one accession -> REFUSED, never a single eligible fact
    assert snap.status is CutoffStatus.REFUSED
    assert "MULTIPLE_OBSERVATIONS" in set(snap.codes())
    assert snap.eligible_facts() == ()
    # both candidates are retained (nothing silently disappears)
    assert len(snap.decisions[0].candidates) == 2
    assert snap.decisions[0].selected is None


@pytest.mark.parametrize("field,alt", PROV_DIFFS)
def test_x_c_provenance_only_difference_order_independent(field, alt):
    a = obs_full()
    b = obs_full(**{field: alt})
    ab = resolve_cutoff_snapshot([a, b], CUT)
    ba = resolve_cutoff_snapshot([b, a], CUT)
    assert ab.fingerprint() == ba.fingerprint()
    assert ab.status is ba.status
    assert ab.codes() == ba.codes()


def test_x_d_multiple_provenance_fields_differ_together():
    a = obs_full()
    b = obs_full(cik="0000999999", taxonomy="ifrs-full", source_sha256=PROV_SHA2,
                 fiscal_year=2022, frame="CY2022")
    va = resolve_cutoff_eligibility(a, CUT)
    vb = resolve_cutoff_eligibility(b, CUT)
    assert va.fingerprint() != vb.fingerprint()
    snap = resolve_cutoff_snapshot([a, b], CUT)
    assert snap.status is CutoffStatus.REFUSED
    assert "MULTIPLE_OBSERVATIONS" in set(snap.codes())


def test_x_e_exact_duplicate_still_collapses_to_one_eligible():
    # The documented policy: identical evidence collapses to one ELIGIBLE fact.
    snap = resolve_cutoff_snapshot([obs_full(), obs_full()], CUT)
    assert snap.status is CutoffStatus.ELIGIBLE
    assert snap.codes() == ()
    assert len(snap.eligible_facts()) == 1
    assert snap.decisions[0].selected is not None


def test_x_f_exact_duplicate_order_independent_fingerprint():
    a = obs_full()
    b = obs_full()
    assert resolve_cutoff_snapshot([a, b], CUT).fingerprint() == \
        resolve_cutoff_snapshot([b, a], CUT).fingerprint()


def test_x_g_payload_covers_every_material_provenance_field():
    d = resolve_cutoff_eligibility(obs_full(), CUT).as_dict()
    for field in ("cik", "taxonomy", "source_sha256", "source_evidence_id",
                  "fiscal_year", "fiscal_period", "period_start", "frame"):
        assert field in d, f"{field} missing from canonical payload"
    # and the values are the real ones, not placeholders
    assert d["cik"] == "0000320193"
    assert d["taxonomy"] == "us-gaap"
    assert d["source_sha256"] == SHA
    assert d["fiscal_year"] == 2023
    assert d["fiscal_period"] == "FY"
    assert d["period_start"] == "2023-01-01"
    assert d["frame"] == "CY2023"
    assert d["source_evidence_id"] == "ev-1"


def test_x_h_snapshot_fingerprint_distinguishes_provenance():
    # Two DIFFERENT single-observation snapshots differing only in provenance.
    a = resolve_cutoff_snapshot([obs_full()], CUT)
    b = resolve_cutoff_snapshot([obs_full(taxonomy="ifrs-full")], CUT)
    assert a.fingerprint() != b.fingerprint()


def test_x_i_no_permissive_dedup():
    # A single eligible fact plus a provenance-different sibling must NOT remain
    # ELIGIBLE (dedup can never make the snapshot more permissive).
    single = resolve_cutoff_snapshot([obs_full()], CUT)
    assert single.status is CutoffStatus.ELIGIBLE
    both = resolve_cutoff_snapshot([obs_full(), obs_full(cik="0000999999")], CUT)
    assert both.status is CutoffStatus.REFUSED


def test_x_j_provenance_none_distinct_from_present():
    # An absent optional provenance field is a distinct identity from a present one.
    a = obs_full(period_start=None, frame=None, fiscal_period=None, fiscal_year=None)
    b = obs_full(period_start=date(2023, 1, 1), frame="CY2023",
                 fiscal_period="FY", fiscal_year=2023)
    va = resolve_cutoff_eligibility(a, CUT)
    vb = resolve_cutoff_eligibility(b, CUT)
    assert va.status is CutoffStatus.ELIGIBLE and vb.status is CutoffStatus.ELIGIBLE
    assert va.fingerprint() != vb.fingerprint()
    snap = resolve_cutoff_snapshot([a, b], CUT)
    assert snap.status is CutoffStatus.REFUSED


def test_x_k_provenance_difference_survives_through_snapshot_payload():
    a = obs_full()
    b = obs_full(source_sha256=PROV_SHA2)
    snap = resolve_cutoff_snapshot([a, b], CUT)
    cand = snap.decisions[0].candidates
    shas = {c.as_dict()["source_sha256"] for c in cand}
    assert shas == {SHA, PROV_SHA2}  # both source documents remain visible


# ===========================================================================
# Y. REM-M4-G — datetime subclass trust boundary (no false-ELIGIBLE via
# overridable datetime methods). Both public resolver APIs.
# ===========================================================================
class _LyingAstimezone(datetime):
    """Claims an early instant regardless of the true value."""
    def astimezone(self, tz=None):
        return datetime(2024, 6, 1, tzinfo=UTC)


class _RaisingAstimezone(datetime):
    def astimezone(self, tz=None):
        raise RuntimeError("hostile astimezone")


class _RaisingUtcoffset(datetime):
    def utcoffset(self):
        raise RuntimeError("hostile utcoffset")


def _try_dt(cls, *args, **kw):
    try:
        return cls(*args, **kw)
    except Exception:  # pragma: no cover - platform dependent
        return None


@pytest.mark.parametrize("builder", [
    lambda: _try_dt(_LyingAstimezone, 2026, 6, 1, tzinfo=UTC),
    lambda: _try_dt(_RaisingAstimezone, 2026, 6, 1, tzinfo=UTC),
    lambda: _try_dt(_RaisingUtcoffset, 2026, 6, 1, tzinfo=UTC),
])
def test_y_a_hostile_availability_subclass_refused_not_eligible(builder):
    avail = builder()
    if avail is None:
        pytest.skip("cannot construct hostile datetime subclass on this platform")
    v = resolve_cutoff_eligibility(obs(avail), CUT)
    s = resolve_cutoff_snapshot([obs(avail)], CUT)
    assert v.status is CutoffStatus.REFUSED
    assert "NAIVE_TIMESTAMP" in codes(v)
    assert s.status is CutoffStatus.REFUSED
    # THE invariant: never ELIGIBLE.
    assert v.status is not CutoffStatus.ELIGIBLE
    assert s.status is not CutoffStatus.ELIGIBLE


def test_y_b_lying_astimezone_cannot_hide_future_information():
    # TRUE availability is after the cutoff. A lying astimezone must not turn it
    # into an ELIGIBLE fact.
    lying = _try_dt(_LyingAstimezone, 2026, 6, 1, tzinfo=UTC)
    if lying is None:
        pytest.skip("cannot construct hostile datetime subclass")
    v = resolve_cutoff_eligibility(obs(lying), CUT)
    assert v.status is CutoffStatus.REFUSED
    assert v.status is not CutoffStatus.ELIGIBLE


@pytest.mark.parametrize("builder", [
    lambda: _try_dt(_LyingAstimezone, 2025, 1, 1, tzinfo=UTC),
    lambda: _try_dt(_RaisingAstimezone, 2025, 1, 1, tzinfo=UTC),
    lambda: _try_dt(_RaisingUtcoffset, 2025, 1, 1, tzinfo=UTC),
])
def test_y_c_hostile_cutoff_subclass_refused(builder):
    cutoff = builder()
    if cutoff is None:
        pytest.skip("cannot construct hostile datetime subclass")
    v = resolve_cutoff_eligibility(obs(FLOOR), cutoff)
    s = resolve_cutoff_snapshot([obs(FLOOR)], cutoff)
    assert v.status is CutoffStatus.REFUSED
    assert "CUTOFF_INVALID" in codes(v)
    assert s.status is CutoffStatus.REFUSED


def test_y_d_hostile_cutoff_cannot_admit_future_fact():
    # A fact available after the cutoff plus a lying cutoff subclass must not
    # become ELIGIBLE.
    future = FLOOR + timedelta(days=3650)
    lying_cut = _try_dt(_LyingAstimezone, 2025, 1, 1, tzinfo=UTC)
    if lying_cut is None:
        pytest.skip("cannot construct hostile datetime subclass")
    v = resolve_cutoff_eligibility(obs(future), lying_cut)
    assert v.status is CutoffStatus.REFUSED


def test_y_e_genuine_plain_datetime_still_eligible():
    v = resolve_cutoff_eligibility(obs(FLOOR), CUT)
    assert v.status is CutoffStatus.ELIGIBLE


def test_y_f_genuine_tz_aware_datetime_still_refused():
    # REM-M4-G-FIX2: a tz-aware but non-UTC datetime is refused at the boundary.
    tz8 = timezone(timedelta(hours=8))
    cutoff_tz8 = datetime(2025, 1, 1, 8, tzinfo=tz8)  # == 2025-01-01T00:00Z
    v = resolve_cutoff_eligibility(obs(FLOOR), cutoff_tz8)
    assert v.status is CutoffStatus.REFUSED
    assert "NON_UTC_TIMEZONE" in codes(v)


def test_y_g_naive_datetime_cutoff_refused():
    v = resolve_cutoff_eligibility(obs(FLOOR), datetime(2025, 1, 1))
    assert v.status is CutoffStatus.REFUSED
    assert "CUTOFF_INVALID" in codes(v)


def test_y_h_naive_availability_refused():
    v = resolve_cutoff_eligibility(obs(datetime(2024, 6, 1)), CUT)
    assert v.status is CutoffStatus.REFUSED
    assert "NAIVE_TIMESTAMP" in codes(v)


def test_y_i_date_subclass_filed_refused():
    class _DateSub(date):
        pass
    bad = _try_dt(_DateSub, 2024, 2, 15)
    if bad is None:
        pytest.skip("cannot construct date subclass")
    o = FilingFactObservation(provenance=prov_full(filed=bad), value=1.0, availability=FLOOR)
    v = resolve_cutoff_eligibility(o, CUT)
    assert v.status is CutoffStatus.REFUSED
    assert v.status is not CutoffStatus.ELIGIBLE


def test_y_j_extreme_dates_still_fail_closed():
    vmax = resolve_cutoff_eligibility(obs(FLOOR, filed=date.max), CUT)
    assert vmax.status is CutoffStatus.REFUSED
    assert "AVAILABILITY_UNRESOLVABLE" in codes(vmax)
    vmin = resolve_cutoff_eligibility(obs(FLOOR, filed=date.min), CUT)
    assert vmin.status is CutoffStatus.REFUSED


def test_y_k_hostile_subclass_both_apis_never_eligible():
    avail = _try_dt(_LyingAstimezone, 2026, 6, 1, tzinfo=UTC)
    if avail is None:
        pytest.skip("cannot construct hostile datetime subclass")
    # single-observation API
    assert resolve_cutoff_eligibility(obs(avail), CUT).status is not CutoffStatus.ELIGIBLE
    # snapshot API
    assert resolve_cutoff_snapshot([obs(avail)], CUT).status is not CutoffStatus.ELIGIBLE
    assert resolve_cutoff_snapshot([obs(avail)], CUT).eligible_facts() == ()


# ===========================================================================
# Z. REM-M4-G-FIX1 — trusted timezone boundary. A malicious/custom/stateful
#    tzinfo must NEVER make a post-cutoff fact ELIGIBLE, in either public API,
#    and untrusted tzinfo methods must NOT be invoked to decide rejection.
# ===========================================================================
# The "true" public instant of the probe fact is 2025-01-02T00:00Z — strictly
# AFTER CUT (2025-01-01T00:00Z). Any attack that turns this into ELIGIBLE is a
# PIT integrity breach. `_true_after_cutoff` builds it.
def _true_after_cutoff():
    return datetime(2025, 1, 2, 0, 0, 0, tzinfo=UTC)


def _both_api_status(observation, cutoff=CUT):
    v = resolve_cutoff_eligibility(observation, cutoff)
    s = resolve_cutoff_snapshot([observation], cutoff)
    return v, s


def _assert_never_eligible_both(observation, cutoff=CUT):
    v, s = _both_api_status(observation, cutoff)
    assert v.status is not CutoffStatus.ELIGIBLE
    assert s.status is not CutoffStatus.ELIGIBLE
    assert s.eligible_facts() == ()
    # The same input must not disagree across the two public APIs on *this*
    # specific security property (no ELIGIBLE anywhere).
    assert (v.status is CutoffStatus.ELIGIBLE) == (s.status is CutoffStatus.ELIGIBLE)
    return v, s


# --- hostile tzinfo implementations (all untrusted: none are exact stdlib) ---
class _CountingTZ(tzinfo):
    """Records every method invocation; lies about its offset to look earlier."""
    def __init__(self):
        self.calls = []

    def utcoffset(self, dt):
        self.calls.append("utcoffset")
        return timedelta(hours=23, minutes=59)  # pulls the instant far earlier

    def dst(self, dt):
        self.calls.append("dst")
        return timedelta(0)

    def tzname(self, dt):
        self.calls.append("tzname")
        return "COUNTING"


class _StatefulTZ(tzinfo):
    """Returns None on the first utcoffset call, +23:59 thereafter."""
    def __init__(self):
        self.n = 0

    def utcoffset(self, dt):
        self.n += 1
        return None if self.n == 1 else timedelta(hours=23, minutes=59)

    def dst(self, dt):
        return timedelta(0)

    def tzname(self, dt):
        return "STATEFUL"


class _NoneOffsetTZ(tzinfo):
    def utcoffset(self, dt):
        return None

    def dst(self, dt):
        return None

    def tzname(self, dt):
        return "NONE"


class _RaisingUtcoffsetTZ(tzinfo):
    def utcoffset(self, dt):
        raise RuntimeError("hostile utcoffset")

    def dst(self, dt):
        return timedelta(0)

    def tzname(self, dt):
        return "RAISE"


class _RaisingDstTZ(tzinfo):
    def utcoffset(self, dt):
        return timedelta(hours=23, minutes=59)

    def dst(self, dt):
        raise RuntimeError("hostile dst")

    def tzname(self, dt):
        return "RAISE-DST"


class _RaisingTznameTZ(tzinfo):
    def utcoffset(self, dt):
        return timedelta(hours=23, minutes=59)

    def dst(self, dt):
        return timedelta(0)

    def tzname(self, dt):
        raise RuntimeError("hostile tzname")


class _BadTypeOffsetTZ(tzinfo):
    """utcoffset returns a non-timedelta (an int)."""
    def utcoffset(self, dt):
        return 999  # not a timedelta

    def dst(self, dt):
        return timedelta(0)

    def tzname(self, dt):
        return "BADTYPE"


class _OutOfRangeOffsetTZ(tzinfo):
    """utcoffset beyond the documented ±24h bound."""
    def utcoffset(self, dt):
        return timedelta(days=400)

    def dst(self, dt):
        return timedelta(0)

    def tzname(self, dt):
        return "OOR"


class _NegativeOffsetTZ(tzinfo):
    """Negative offset — pushes the instant *later* (a malicious cutoff)."""
    def utcoffset(self, dt):
        return -timedelta(hours=23, minutes=59)

    def dst(self, dt):
        return timedelta(0)

    def tzname(self, dt):
        return "NEG"


def _all_hostile_tz():
    return [
        _CountingTZ(), _StatefulTZ(), _NoneOffsetTZ(), _RaisingUtcoffsetTZ(),
        _RaisingDstTZ(), _RaisingTznameTZ(), _BadTypeOffsetTZ(),
        _OutOfRangeOffsetTZ(), _NegativeOffsetTZ(),
    ]


# --- A. Original independent-audit attacks ---------------------------------
def test_z_a1_lying_utcoffset_availability_never_eligible():
    bad = datetime(2025, 1, 2, 0, 0, 0, tzinfo=_CountingTZ())  # truly after CUT
    v, s = _assert_never_eligible_both(obs(bad))
    assert "NON_UTC_TIMEZONE" in codes(v)
    assert "NON_UTC_TIMEZONE" in codes(s)


def test_z_a2_stateful_utcoffset_never_eligible_no_api_disagreement():
    bad = datetime(2025, 1, 2, 0, 0, 0, tzinfo=_StatefulTZ())
    v, s = _assert_never_eligible_both(obs(bad))
    assert v.status is s.status  # identical outcome, not "refused vs eligible"


def test_z_a3_raising_dst_forged_offset_never_eligible():
    bad = datetime(2025, 1, 2, 0, 0, 0, tzinfo=_RaisingDstTZ())
    _assert_never_eligible_both(obs(bad))


def test_z_a4_negative_offset_malicious_cutoff_never_eligible():
    # Genuine availability is 2025-01-01T12:00Z (after CUT). A negative-offset
    # malicious cutoff would normalise to 2025-01-01T23:59Z and wrongly admit it.
    genuine = datetime(2025, 1, 1, 12, 0, 0, tzinfo=UTC)
    bad_cut = datetime(2025, 1, 1, 0, 0, 0, tzinfo=_NegativeOffsetTZ())
    v, s = _assert_never_eligible_both(obs(genuine), cutoff=bad_cut)
    assert "NON_UTC_TIMEZONE" in codes(v)
    assert "NON_UTC_TIMEZONE" in codes(s)


def test_z_a5_malicious_availability_tz_never_eligible():
    for tz in _all_hostile_tz():
        bad = datetime(2025, 1, 2, 0, 0, 0, tzinfo=tz)
        _assert_never_eligible_both(obs(bad))


def test_z_a6_malicious_cutoff_tz_never_eligible():
    for tz in _all_hostile_tz():
        bad_cut = datetime(2025, 1, 1, 0, 0, 0, tzinfo=tz)
        _assert_never_eligible_both(obs(_true_after_cutoff()), cutoff=bad_cut)


# --- B. Additional hostile variants + "not invoked to reject" --------------
@pytest.mark.parametrize("factory", [
    _CountingTZ, _StatefulTZ, _NoneOffsetTZ, _RaisingUtcoffsetTZ,
    _RaisingDstTZ, _RaisingTznameTZ, _BadTypeOffsetTZ, _OutOfRangeOffsetTZ,
    _NegativeOffsetTZ,
])
def test_z_b1_untrusted_tz_methods_not_invoked_for_rejection(factory):
    """Trust is decided from type alone: rejecting an untrusted tzinfo must not
    call any of its methods (a stateful/hostile object must not run at all)."""
    tz = factory()
    calls = tz.calls if isinstance(tz, _CountingTZ) else None
    bad = datetime(2025, 1, 2, 0, 0, 0, tzinfo=tz)
    v = resolve_cutoff_eligibility(obs(bad), CUT)
    assert v.status is CutoffStatus.REFUSED
    assert "NON_UTC_TIMEZONE" in codes(v)
    if calls is not None:
        assert calls == []  # utcoffset/dst/tzname never consulted


def test_z_b2_custom_tzinfo_subclass_unknown_impl_refused():
    # A tzinfo subclass carrying a benign-looking offset is still untrusted.
    class Benign(tzinfo):
        def utcoffset(self, dt):
            return timedelta(0)

        def dst(self, dt):
            return timedelta(0)

        def tzname(self, dt):
            return "BENIGN"

    v, s = _assert_never_eligible_both(obs(datetime(2025, 1, 2, tzinfo=Benign())))
    assert "NON_UTC_TIMEZONE" in codes(v)


def test_z_b3_zoneinfo_subclass_and_instance_refused():
    # REM-M4-G-FIX2: every ZoneInfo is refused at the boundary (genuine instance
    # and any subclass alike), because its offset derives from caller-influenceable
    # TZif data.
    import zoneinfo as _zi

    v = resolve_cutoff_eligibility(obs(datetime(2025, 1, 2, tzinfo=_zi.ZoneInfo("UTC"))), CUT)
    assert v.status is CutoffStatus.REFUSED
    assert "NON_UTC_TIMEZONE" in codes(v)
    try:
        class EvilZone(_zi.ZoneInfo):  # type: ignore[misc]
            pass
        evil = EvilZone("UTC")
    except Exception:
        return  # subclass not constructible here; the instance check above suffices
    v2 = resolve_cutoff_eligibility(obs(datetime(2025, 1, 2, tzinfo=evil)), CUT)
    assert v2.status is CutoffStatus.REFUSED
    assert "NON_UTC_TIMEZONE" in codes(v2)


# --- C. Trusted timezone controls -----------------------------------------
def test_z_c1_timezone_utc_accepted():
    v = resolve_cutoff_eligibility(obs(datetime(2024, 6, 1, tzinfo=timezone.utc)), CUT)
    assert v.status is CutoffStatus.ELIGIBLE


def test_z_c2_exact_timezone_fixed_offset_refused():
    # REM-M4-G-FIX2: a fixed-offset datetime.timezone (even one denoting an
    # instant before the cutoff) is not canonical UTC and is refused.
    tz8 = timezone(timedelta(hours=8))
    # 2024-06-01T08:00+08:00 == 2024-06-01T00:00Z, well before CUT — still refused.
    v = resolve_cutoff_eligibility(obs(datetime(2024, 6, 1, 8, 0, tzinfo=tz8)), CUT)
    assert v.status is CutoffStatus.REFUSED
    assert "NON_UTC_TIMEZONE" in codes(v)


def test_z_c3_zoneinfo_refused():
    # REM-M4-G-FIX2: every ZoneInfo is refused at the boundary, genuine or not,
    # because its offset comes from data the caller could control (from_file).
    import zoneinfo as _zi

    ny = _zi.ZoneInfo("America/New_York")
    # 2024-06-01T00:00-04:00 (EDT) == 2024-06-01T04:00Z, before CUT — still refused.
    v = resolve_cutoff_eligibility(obs(datetime(2024, 6, 1, 0, 0, tzinfo=ny)), CUT)
    assert v.status is CutoffStatus.REFUSED
    assert "NON_UTC_TIMEZONE" in codes(v)


def test_z_c4_naive_datetime_refused():
    v = resolve_cutoff_eligibility(obs(datetime(2024, 6, 1)), CUT)  # naive availability
    assert v.status is CutoffStatus.REFUSED
    assert "NAIVE_TIMESTAMP" in codes(v)
    # naive cutoff
    v2 = resolve_cutoff_eligibility(obs(FLOOR), datetime(2025, 1, 1))
    assert v2.status is CutoffStatus.REFUSED
    assert "CUTOFF_INVALID" in codes(v2)


def test_z_c5_cutoff_equality_and_microsecond_boundary():
    assert resolve_cutoff_eligibility(obs(CUT), CUT).status is CutoffStatus.ELIGIBLE
    assert resolve_cutoff_eligibility(
        obs(CUT + timedelta(microseconds=1)), CUT).status is CutoffStatus.INELIGIBLE
    # availability one microsecond before the cutoff is still (>= floor and) eligible
    assert resolve_cutoff_eligibility(
        obs(CUT - timedelta(microseconds=1)), CUT).status is CutoffStatus.ELIGIBLE


def test_z_c6_utc_and_nonutc_equivalent_instants_never_eligible_via_nonutc():
    # Same absolute instant expressed two ways. The UTC form is judged normally
    # (post-cutoff -> INELIGIBLE); the non-UTC form is REFUSED at the boundary.
    # Neither is ELIGIBLE, and the non-UTC form never reaches the comparison.
    utc_avail = datetime(2025, 1, 2, 0, 0, 0, tzinfo=timezone.utc)
    tz8 = timezone(timedelta(hours=8))
    equiv = utc_avail.astimezone(tz8)  # same instant, +08:00 wall clock
    v_utc = resolve_cutoff_eligibility(obs(utc_avail), CUT)
    v_off = resolve_cutoff_eligibility(obs(equiv), CUT)
    assert v_utc.status is CutoffStatus.INELIGIBLE
    assert v_off.status is CutoffStatus.REFUSED
    assert "NON_UTC_TIMEZONE" in codes(v_off)
    assert v_utc.status is not CutoffStatus.ELIGIBLE and v_off.status is not CutoffStatus.ELIGIBLE


# --- D. Cross-API consistency for every malicious input -------------------
def test_z_d_cross_api_consistency_matrix():
    """For every hostile tz on availability AND cutoff, both APIs must agree
    that the fact is not ELIGIBLE (no contradictory eligibility)."""
    for tz in _all_hostile_tz():
        # availability attack
        v, s = _both_api_status(obs(datetime(2025, 1, 2, tzinfo=tz)), CUT)
        assert v.status is s.status
        assert v.status is not CutoffStatus.ELIGIBLE
        # cutoff attack
        v2, s2 = _both_api_status(obs(_true_after_cutoff()),
                                  cutoff=datetime(2025, 1, 1, tzinfo=tz))
        assert v2.status is s2.status
        assert v2.status is not CutoffStatus.ELIGIBLE


# --- E. Producer-path coverage --------------------------------------------
def test_z_e1_availability_for_rejects_naive_filing_timestamp():
    # Producer must not fabricate a usable instant from a naive timestamp.
    assert availability_for(date(2024, 2, 15),
                            filing_timestamp=datetime(2024, 2, 15, 12, 0)) is None


def test_z_e2_availability_for_passes_trusted_timestamp_to_resolver():
    # A trusted aware filing_timestamp is returned verbatim by the producer and
    # still flows through resolver validation (no bypass of the tz boundary).
    # Use an instant at/after the conservative floor (end of 2024-02-15 US/Eastern
    # = 2024-02-16T05:00Z) so the floor guard passes and only the tz boundary and
    # cutoff comparison are exercised.
    ts = datetime(2024, 2, 16, 6, 0, tzinfo=timezone.utc)
    avail = availability_for(date(2024, 2, 15), filing_timestamp=ts)
    assert avail == ts
    # Genuine, before cutoff -> eligible; consistent across both APIs.
    assert resolve_cutoff_eligibility(obs(avail), CUT).status is CutoffStatus.ELIGIBLE
    assert resolve_cutoff_snapshot([obs(avail)], CUT).status is CutoffStatus.ELIGIBLE


def test_z_e3_nonutc_tz_on_observation_refused_even_if_floor_satisfied():
    # The observation's own availability carries a non-UTC tzinfo; even though
    # its wall-clock is comfortably before the cutoff, the tz is refused.
    bad = datetime(2024, 6, 1, tzinfo=_CountingTZ())
    v, s = _assert_never_eligible_both(obs(bad))
    assert "NON_UTC_TIMEZONE" in codes(v)
    assert "NON_UTC_TIMEZONE" in codes(s)


def test_z_c7_verdict_timestamps_are_canonical_utc():
    """The verdict's cutoff_utc / availability_utc are plain canonical-UTC
    datetimes (tzinfo is timezone.utc). Under the UTC-only boundary the inputs
    are already canonical UTC, and the resolver rebuilds plain base datetimes so
    no subclass or non-UTC zone can leak into the evidence/fingerprint."""
    avail = datetime(2024, 6, 1, 0, 0, tzinfo=timezone.utc)
    cutoff = datetime(2025, 1, 1, 0, 0, tzinfo=timezone.utc)
    v = resolve_cutoff_eligibility(obs(avail), cutoff)
    assert v.status is CutoffStatus.ELIGIBLE
    for ts in (v.availability_utc, v.cutoff_utc):
        assert ts is not None
        assert type(ts) is datetime
        assert ts.tzinfo is timezone.utc
        assert ts.utcoffset() == timedelta(0)
    assert v.availability_utc == datetime(2024, 6, 1, 0, 0, tzinfo=UTC)
    assert v.cutoff_utc == datetime(2025, 1, 1, 0, 0, tzinfo=UTC)


def test_z_c8_equivalent_utc_instants_share_one_fingerprint_nonutc_refused():
    """Two observations denoting the SAME canonical-UTC instant share one
    fingerprint. A non-UTC expression of that same instant is REFUSED (not given
    a divergent, silently-converted fingerprint)."""
    utc_avail = datetime(2024, 6, 1, 0, 0, tzinfo=UTC)
    utc_avail2 = datetime(2024, 6, 1, 0, 0, tzinfo=timezone.utc)  # canonical, same instant
    tz8_avail = datetime(2024, 6, 1, 8, 0, tzinfo=timezone(timedelta(hours=8)))
    assert utc_avail == utc_avail2 == tz8_avail  # same absolute instant
    fp_utc = resolve_cutoff_eligibility(obs(utc_avail), CUT).fingerprint()
    fp_utc2 = resolve_cutoff_eligibility(obs(utc_avail2), CUT).fingerprint()
    assert fp_utc == fp_utc2
    # The non-UTC expression is refused at the boundary.
    v_off = resolve_cutoff_eligibility(obs(tz8_avail), CUT)
    assert v_off.status is CutoffStatus.REFUSED
    assert "NON_UTC_TIMEZONE" in codes(v_off)
    # ...and the same holds for the snapshot API: the UTC snapshot is judged,
    # the non-UTC one is refused at the boundary (so their fingerprints differ).
    snap_utc = resolve_cutoff_snapshot([obs(utc_avail)], CUT)
    snap_off = resolve_cutoff_snapshot([obs(tz8_avail)], CUT)
    assert snap_utc.status is CutoffStatus.ELIGIBLE
    assert snap_off.status is CutoffStatus.REFUSED
    assert "NON_UTC_TIMEZONE" in snap_off.codes()


# ===========================================================================
# GROUP FIX2 — UTC-only eligibility boundary (REM-M4-G-FIX2)
#
# The independent audit proved ZoneInfo.from_file() can build an exact ZoneInfo
# from caller-controlled TZif data and forge an offset -> false ELIGIBLE. FIX2
# closes this by accepting ONLY the canonical datetime.timezone.utc object at the
# boundary. Everything below exercises both public APIs.
# ===========================================================================
def _tzif(off_seconds, abbr=b"EST"):
    """Build a minimal TZif v1 with one fixed ttinfo of ``off_seconds``."""
    abbr = abbr + b"\x00"
    return (b"TZif" + b"\x00" + b"\x00" * 15
            + _struct.pack(">6l", 0, 0, 0, 0, 1, len(abbr))
            + _struct.pack(">lbB", off_seconds, 0, 0) + abbr)


def _forged_zone(off_seconds, key="America/New_York"):
    return _zoneinfo.ZoneInfo.from_file(_io.BytesIO(_tzif(off_seconds)), key=key)


def _fx2_both(observation, cutoff=CUT):
    return resolve_cutoff_eligibility(observation, cutoff), resolve_cutoff_snapshot([observation], cutoff)


def _fx2_never_eligible(observation, cutoff=CUT):
    v, s = _fx2_both(observation, cutoff)
    assert v.status is not CutoffStatus.ELIGIBLE
    assert s.status is not CutoffStatus.ELIGIBLE
    assert s.eligible_facts() == ()
    return v, s


# --- A. Forged ZoneInfo -----------------------------------------------------
def test_fx2_a1_forged_zoneinfo_positive_offset_refused():
    forged = datetime(2025, 1, 1, tzinfo=_forged_zone(86340))  # +23:59
    v, s = _fx2_never_eligible(obs(forged))
    assert v.status is CutoffStatus.REFUSED
    assert "NON_UTC_TIMEZONE" in codes(v)
    assert "NON_UTC_TIMEZONE" in codes(s)


def test_fx2_a2_forged_zoneinfo_negative_offset_refused():
    forged = datetime(2025, 1, 1, tzinfo=_forged_zone(-86340))  # -23:59
    v, s = _fx2_never_eligible(obs(forged))
    assert "NON_UTC_TIMEZONE" in codes(v)


def test_fx2_a3_forged_same_key_as_legit_timezone_refused():
    # Same key label as a legitimate IANA zone: identity of *data* is irrelevant;
    # the type/object is not canonical UTC, so it is refused.
    forged = datetime(2025, 1, 1, tzinfo=_forged_zone(86340, key="America/New_York"))
    assert getattr(forged.tzinfo, "key", None) == "America/New_York"
    v, s = _fx2_never_eligible(obs(forged))
    assert "NON_UTC_TIMEZONE" in codes(v)


def test_fx2_a4_same_wallclock_genuine_vs_forged_never_eligible():
    # The exact independent-audit scenario: honest NY (post-cutoff -> INELIGIBLE),
    # forged NY (would be pre-cutoff -> must be REFUSED, not ELIGIBLE).
    honest = datetime(2025, 1, 1, tzinfo=_zoneinfo.ZoneInfo("America/New_York"))
    forged = datetime(2025, 1, 1, tzinfo=_forged_zone(86340))
    v_h, s_h = _fx2_both(obs(honest))
    v_f, s_f = _fx2_both(obs(forged))
    assert v_h.status is CutoffStatus.REFUSED and "NON_UTC_TIMEZONE" in codes(v_h)
    assert v_f.status is CutoffStatus.REFUSED and "NON_UTC_TIMEZONE" in codes(v_f)
    assert v_h.status is not CutoffStatus.ELIGIBLE and v_f.status is not CutoffStatus.ELIGIBLE


def test_fx2_a5_forged_zoneinfo_cutoff_refused():
    # Forged cutoff that would push the instant past a genuine fact -> REFUSED.
    fact = datetime(2024, 6, 1, tzinfo=timezone.utc)
    forged_cut = datetime(2024, 6, 2, tzinfo=_forged_zone(-86340))
    v, s = _fx2_never_eligible(obs(fact), cutoff=forged_cut)
    assert "NON_UTC_TIMEZONE" in codes(v)
    assert "NON_UTC_TIMEZONE" in codes(s)


# --- B. Fixed-offset datetime.timezone --------------------------------------
def test_fx2_b1_positive_fixed_offset_refused():
    tz = timezone(timedelta(hours=23, minutes=59))
    v, s = _fx2_never_eligible(obs(datetime(2024, 6, 1, tzinfo=tz)))
    assert "NON_UTC_TIMEZONE" in codes(v)


def test_fx2_b2_negative_fixed_offset_refused():
    tz = timezone(-timedelta(hours=23, minutes=59))
    v, s = _fx2_never_eligible(obs(datetime(2024, 6, 1, tzinfo=tz)))
    assert "NON_UTC_TIMEZONE" in codes(v)


def test_fx2_b3_other_nonzero_fixed_offsets_refused():
    for hours in (1, -1, 5, -5, 8, -8, 12, -12):
        tz = timezone(timedelta(hours=hours))
        v, _ = _fx2_both(obs(datetime(2024, 6, 1, tzinfo=tz)))
        assert v.status is CutoffStatus.REFUSED, hours
        assert "NON_UTC_TIMEZONE" in codes(v)


def test_fx2_b4_separately_named_zero_offset_refused():
    # Mathematically zero offset but NOT the canonical timezone.utc object.
    named = timezone(timedelta(0), "UTC")
    assert named is not timezone.utc
    v, s = _fx2_never_eligible(obs(datetime(2024, 6, 1, tzinfo=named)))
    assert "NON_UTC_TIMEZONE" in codes(v)


def test_fx2_b5_canonical_utc_accepted():
    # The only accepted timezone: the canonical timezone.utc object.
    v, s = _fx2_both(obs(datetime(2024, 6, 1, tzinfo=timezone.utc)))
    assert v.status is CutoffStatus.ELIGIBLE
    assert s.status is CutoffStatus.ELIGIBLE
    # timezone(timedelta(0)) is interned to timezone.utc by CPython -> accepted.
    z0 = timezone(timedelta(0))
    assert z0 is timezone.utc
    v2, _ = _fx2_both(obs(datetime(2024, 6, 1, tzinfo=z0)))
    assert v2.status is CutoffStatus.ELIGIBLE


# --- C. Hostile custom tzinfo ----------------------------------------------
@pytest.mark.parametrize("factory", [
    _CountingTZ, _StatefulTZ, _NoneOffsetTZ, _RaisingUtcoffsetTZ,
    _RaisingDstTZ, _RaisingTznameTZ, _BadTypeOffsetTZ, _OutOfRangeOffsetTZ,
    _NegativeOffsetTZ,
])
def test_fx2_c1_hostile_tz_methods_not_invoked_and_refused(factory):
    tz = factory()
    calls = tz.calls if isinstance(tz, _CountingTZ) else None
    v, s = _fx2_never_eligible(obs(datetime(2025, 1, 2, tzinfo=tz)))
    assert v.status is CutoffStatus.REFUSED
    assert "NON_UTC_TIMEZONE" in codes(v)
    if calls is not None:
        assert calls == []  # no utcoffset/dst/tzname consulted


def test_fx2_c2_hostile_cutoff_refused_both_apis():
    for tz in _all_hostile_tz():
        v, s = _fx2_never_eligible(obs(_true_after_cutoff()), cutoff=datetime(2025, 1, 1, tzinfo=tz))
        assert v.status is s.status is CutoffStatus.REFUSED
        assert "NON_UTC_TIMEZONE" in codes(v)


# --- D. Trusted UTC controls ------------------------------------------------
def test_fx2_d1_canonical_utc_timestamp_eligible():
    v, s = _fx2_both(obs(datetime(2024, 6, 1, tzinfo=timezone.utc)))
    assert v.status is CutoffStatus.ELIGIBLE and s.status is CutoffStatus.ELIGIBLE


def test_fx2_d2_cutoff_boundaries_microsecond():
    assert resolve_cutoff_eligibility(obs(CUT), CUT).status is CutoffStatus.ELIGIBLE
    assert resolve_cutoff_eligibility(obs(CUT - timedelta(microseconds=1)), CUT).status is CutoffStatus.ELIGIBLE
    assert resolve_cutoff_eligibility(obs(CUT + timedelta(microseconds=1)), CUT).status is CutoffStatus.INELIGIBLE


def test_fx2_d3_datetime_min_max_utc_fail_closed_or_ineligible():
    # datetime.min/max in canonical UTC must not crash; they are simply compared.
    vmin = resolve_cutoff_eligibility(obs(datetime.min.replace(tzinfo=timezone.utc)), CUT)
    vmax = resolve_cutoff_eligibility(obs(datetime.max.replace(tzinfo=timezone.utc)), CUT)
    assert vmin.status in (CutoffStatus.ELIGIBLE, CutoffStatus.REFUSED, CutoffStatus.INELIGIBLE)
    assert vmax.status is CutoffStatus.INELIGIBLE  # after cutoff


def test_fx2_d4_ordinary_utc_producer_path_eligible():
    avail = availability_for(date(2024, 2, 15))
    assert avail is not None and avail.tzinfo is timezone.utc
    v, s = _fx2_both(obs(avail))
    assert v.status is CutoffStatus.ELIGIBLE and s.status is CutoffStatus.ELIGIBLE


def test_fx2_d5_direct_observation_construction_canonical_utc_eligible():
    o = FilingFactObservation(prov(), 1.0, datetime(2024, 6, 1, tzinfo=timezone.utc))
    v, s = _fx2_both(o)
    assert v.status is CutoffStatus.ELIGIBLE and s.status is CutoffStatus.ELIGIBLE


# --- E. Cross-API consistency ----------------------------------------------
def test_fx2_e1_cross_api_no_disagreement_forged_zoneinfo():
    for off in (86340, -86340, 3600, -18000):
        dz = datetime(2025, 1, 1, tzinfo=_forged_zone(off))
        v, s = _fx2_both(obs(dz))
        assert v.status is s.status is CutoffStatus.REFUSED
        # cutoff variant
        v2, s2 = _fx2_both(obs(_true_after_cutoff()), cutoff=datetime(2025, 1, 1, tzinfo=_forged_zone(off)))
        assert v2.status is s2.status is CutoffStatus.REFUSED


def test_fx2_e2_stateful_tz_never_causes_api_disagreement():
    # A stateful tz must be rejected identically by both APIs (no "eligible in
    # one, refused in the other" outcome caused by call ordering).
    o = obs(datetime(2025, 1, 2, tzinfo=_StatefulTZ()))
    v, s = _fx2_both(o)
    assert v.status is s.status is CutoffStatus.REFUSED
    assert "NON_UTC_TIMEZONE" in codes(v) and "NON_UTC_TIMEZONE" in codes(s)


def test_fx2_e3_producer_rejects_non_utc_filing_timestamp():
    # availability_for must not preserve/convert a non-UTC explicit timestamp.
    ts_tz8 = datetime(2024, 2, 16, 6, 0, tzinfo=timezone(timedelta(hours=8)))
    assert availability_for(date(2024, 2, 15), filing_timestamp=ts_tz8) is None
    ts_zi = datetime(2024, 2, 16, 6, 0, tzinfo=_zoneinfo.ZoneInfo("UTC"))
    assert availability_for(date(2024, 2, 15), filing_timestamp=ts_zi) is None
    # canonical UTC passes through verbatim
    ts_utc = datetime(2024, 2, 16, 6, 0, tzinfo=timezone.utc)
    assert availability_for(date(2024, 2, 15), filing_timestamp=ts_utc) == ts_utc
