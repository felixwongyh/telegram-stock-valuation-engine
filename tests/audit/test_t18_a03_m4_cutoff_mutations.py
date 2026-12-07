"""T18-A03-M4 — mutation tests for the PIT cutoff guards (patch-based).

Each test disables exactly one *production* guard and asserts the defect the guard
prevents becomes observable. Companion **real source-level** mutation verification
(edit the real module, watch the targeted tests fail, restore byte-identically) is
documented separately in ``docs/audit/T18_A03_M4_CUTOFF_RESOLVER.md``; the two are
not conflated.

The eight guards mutated here are exactly those the review request names:

1. ``availability <= cutoff``  →  ``<``            (``_time_qualified``)
2. M2 availability floor removal                     (``ff.availability_for``)
3. future-amendment exclusion removal                (``_conflict_participates``)
4. conflict-rejection removal                        (``_conflict_code``)
5. naive-cutoff rejection removal                    (``_to_utc``)
6. malformed runtime-type rejection removal          (``_is_genuine_observation``)
7. input-order-dependent candidate selection         (``_candidate_sort_key``)
8. narrowed fingerprint coverage                     (``_fingerprint_payload``)
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from unittest.mock import patch

import data.filing_facts as ff
import data.pit_cutoff_resolver as m4
from data.filing_facts import FilingFactObservation, SecProvenance, availability_for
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
FLOOR = availability_for(date(2024, 2, 15))


def prov(*, filed=date(2024, 2, 15), period_end=date(2023, 12, 31), form="10-K", accn=ACCN):
    return SecProvenance(cik="0000320193", accession_number=accn, form=form,
                         filed=filed, period_end=period_end, concept="Revenues",
                         unit="USD", source_evidence_id="e", source_sha256=SHA)


def obs(avail, *, filed=date(2024, 2, 15), value=1.0, form="10-K", accn=ACCN):
    return FilingFactObservation(provenance=prov(filed=filed, form=form, accn=accn),
                                 value=value, availability=avail)


# ===========================================================================
# 1. Boundary: availability <= cutoff must stay inclusive
# ===========================================================================
def test_m1_boundary_inclusive_guard_is_load_bearing():
    # At exactly the cutoff the fact must be ELIGIBLE.
    assert resolve_cutoff_eligibility(obs(FLOOR), FLOOR).status is CutoffStatus.ELIGIBLE
    # MUTATE: make the boundary strict (< instead of <=).
    with patch.object(m4, "_time_qualified", lambda a, c: a < c):
        v = resolve_cutoff_eligibility(obs(FLOOR), FLOOR)
    assert v.status is CutoffStatus.INELIGIBLE  # defect becomes observable


# ===========================================================================
# 2. M2 availability floor must be enforced
# ===========================================================================
def test_m2_availability_floor_guard_is_load_bearing():
    forged = FLOOR - timedelta(seconds=1)
    # With the real floor the forged-early availability is refused.
    assert resolve_cutoff_eligibility(obs(forged), CUT).status is CutoffStatus.REFUSED
    # MUTATE: remove the floor (return an epoch floor) -> the forged fact passes.
    with patch.object(ff, "availability_for", lambda *a, **k: datetime(1970, 1, 1, tzinfo=UTC)):
        v = resolve_cutoff_eligibility(obs(forged), CUT)
    assert v.status is CutoffStatus.ELIGIBLE  # defect becomes observable


# ===========================================================================
# 3. Future amendment must not leak into an earlier snapshot
# ===========================================================================
def test_m3_future_amendment_exclusion_guard_is_load_bearing():
    o = obs(FLOOR, value=100.0, accn=ACCN)
    amd_filed = date(2025, 6, 1)
    a = obs(availability_for(amd_filed), filed=amd_filed, value=110.0, form="10-K/A", accn=ACCN_AMD)
    # Real behaviour: future amendment excluded, original selected.
    snap = resolve_cutoff_snapshot([o, a], CUT)
    assert snap.decisions[0].selected.value == 100.0
    # MUTATE: let every verdict participate in conflict resolution -> the future
    # amendment (110) now conflicts with the original (100) -> refusal/leak.
    with patch.object(m4, "_conflict_participates", lambda v: True):
        snap2 = resolve_cutoff_snapshot([o, a], CUT)
    assert snap2.status is CutoffStatus.REFUSED  # defect becomes observable


# ===========================================================================
# 4. Conflict must be refused, never silently resolved
# ===========================================================================
def test_m4_conflict_rejection_guard_is_load_bearing():
    t1 = obs(FLOOR, value=100.0, accn=ACCN)
    t2 = obs(FLOOR, value=200.0, accn=ACCN2)
    # Real behaviour: conflicting filings refused.
    assert resolve_cutoff_snapshot([t1, t2], CUT).status is CutoffStatus.REFUSED
    # MUTATE: remove conflict detection -> a value is silently chosen.
    with patch.object(m4, "_conflict_code", lambda deduped: None):
        snap = resolve_cutoff_snapshot([t1, t2], CUT)
    assert snap.status is CutoffStatus.ELIGIBLE  # defect becomes observable


# ===========================================================================
# 5. Naive cutoff must be refused
# ===========================================================================
def test_m5_naive_cutoff_rejection_guard_is_load_bearing():
    naive = datetime(2025, 1, 1)
    assert resolve_cutoff_eligibility(obs(FLOOR), naive).status is CutoffStatus.REFUSED
    # MUTATE: treat a naive cutoff as UTC instead of refusing it.
    real = m4._to_utc

    def lenient(dt):
        if isinstance(dt, datetime) and dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return real(dt)

    with patch.object(m4, "_to_utc", lenient):
        v = resolve_cutoff_eligibility(obs(FLOOR), naive)
    assert v.status is not CutoffStatus.REFUSED  # defect becomes observable


# ===========================================================================
# 6. Malformed runtime types must be refused
# ===========================================================================
def test_m6_malformed_runtime_type_guard_is_load_bearing():
    # Real behaviour: a non-observation is refused.
    assert resolve_cutoff_eligibility("not-an-observation", CUT).status is CutoffStatus.REFUSED
    # MUTATE: accept anything as an observation -> the malformed input is not
    # refused as OBSERVATION_INVALID (it falls through and crashes or passes).
    with patch.object(m4, "_is_genuine_observation", lambda o: True):
        try:
            v = resolve_cutoff_eligibility("not-an-observation", CUT)
            ok = v.status is not CutoffStatus.REFUSED or "OBSERVATION_INVALID" not in set(v.codes())
        except Exception:  # noqa: BLE001 - a crash is itself the observable defect
            ok = True
    assert ok  # defect becomes observable


# ===========================================================================
# 7. Input order must not affect candidate selection
# ===========================================================================
def test_m7_order_independence_guard_is_load_bearing():
    o = obs(FLOOR, value=100.0, accn=ACCN)
    amd_filed = date(2024, 6, 1)
    a = obs(availability_for(amd_filed), filed=amd_filed, value=110.0, form="10-K/A", accn=ACCN_AMD)
    # Real behaviour: fingerprints identical regardless of input order.
    assert (resolve_cutoff_snapshot([o, a], CUT).fingerprint()
            == resolve_cutoff_snapshot([a, o], CUT).fingerprint())
    # MUTATE: make the candidate sort key depend on input position -> fingerprints
    # differ for the same set in a different order.
    counter = {"n": 0}

    def positional(v):
        counter["n"] += 1
        return (v.concept or "", v.unit or "", str(counter["n"]))

    with patch.object(m4, "_candidate_sort_key", positional):
        fa = resolve_cutoff_snapshot([o, a], CUT).fingerprint()
        counter["n"] = 0
        fb = resolve_cutoff_snapshot([a, o], CUT).fingerprint()
    assert fa != fb  # defect becomes observable


# ===========================================================================
# 8. Fingerprint must cover all eligibility-relevant evidence
# ===========================================================================
def test_m8_fingerprint_coverage_guard_is_load_bearing():
    a = resolve_cutoff_snapshot([obs(FLOOR)], CUT)
    b = resolve_cutoff_snapshot([obs(FLOOR)], CUT + timedelta(days=1))
    # Real behaviour: different cutoffs -> different fingerprints.
    assert a.fingerprint() != b.fingerprint()
    # MUTATE: narrow the fingerprint to drop the cutoff everywhere -> the two
    # snapshots (differing only in cutoff) collapse to the same fingerprint.
    def strip_cutoff(p):
        def _strip(node):
            if isinstance(node, dict):
                return {k: _strip(v) for k, v in node.items() if k != "cutoff_utc"}
            if isinstance(node, list):
                return [_strip(v) for v in node]
            return node
        return _strip(p)

    with patch.object(m4, "_fingerprint_payload", strip_cutoff):
        fa = resolve_cutoff_snapshot([obs(FLOOR)], CUT).fingerprint()
        fb = resolve_cutoff_snapshot([obs(FLOOR)], CUT + timedelta(days=1)).fingerprint()
    assert fa == fb  # defect becomes observable (cutoff no longer covered)


# ===========================================================================
# T18-A03-M4-FIX1 — M3 identity binding + strict runtime types (patch-based)
# ===========================================================================
from data.filing_facts import FilingFactIssue, FilingFactReasonCode  # noqa: E402
from data.sec_concept_resolver import (  # noqa: E402
    ConceptIdentity,
    MappingDecision,
    MappingStatus,
)


def _md(status="exact", *, concept="Revenues", taxonomy="us-gaap"):
    ident = ConceptIdentity(qname=f"{taxonomy}:{concept}",
                            namespace="http://fasb.org/us-gaap/2023", taxonomy=taxonomy,
                            taxonomy_version="2023", source_evidence_id="e", source_sha256=SHA)
    return MappingDecision(source=ident, status=MappingStatus(status))


def _m2(eligible, codes=()):
    issues = tuple(FilingFactIssue(FilingFactReasonCode(c)) for c in codes)
    return ff.EligibilityResult(eligible=eligible, issues=issues, availability=FLOOR)


# --- 9. M3 source-identity binding must be enforced -----------------------
def test_m9_identity_binding_guard_is_load_bearing():
    # A Revenues mapping must not authorize a Liabilities observation.
    wrong = obs(FLOOR, value=1.0, accn=ACCN)
    wrong = FilingFactObservation(provenance=SecProvenance(
        cik="0000320193", accession_number=ACCN, form="10-K", filed=date(2024, 2, 15),
        period_end=date(2023, 12, 31), concept="Liabilities", unit="USD",
        source_evidence_id="e", source_sha256=SHA), value=1.0, availability=FLOOR)
    assert resolve_cutoff_eligibility(
        wrong, CUT, mapping_decision=_md("exact", concept="Revenues")).status is CutoffStatus.REFUSED
    # MUTATE: remove the identity binding -> the wrong-concept mapping authorizes.
    with patch.object(m4, "_bind_mapping_identity",
                      lambda md, prov, ev: (True, m4.PitCutoffReasonCode.CONCEPT_MAPPING_IDENTITY_MISMATCH, "", {**ev, "identity_bound": True})):
        v = resolve_cutoff_eligibility(wrong, CUT, mapping_decision=_md("exact", concept="Revenues"))
    assert v.status is CutoffStatus.ELIGIBLE  # defect becomes observable


# --- 10. strict bool validation, not truthiness coercion ------------------
def test_m10_strict_bool_guard_is_load_bearing():
    # eligible="false" (a truthy string) must be refused, never accepted.
    assert resolve_cutoff_eligibility(
        obs(FLOOR), CUT, m2_eligibility=_m2("false")).status is CutoffStatus.REFUSED
    # MUTATE: replace strict bool typing with truthiness -> "false" becomes eligible.
    with patch.object(m4, "_is_strict_bool", lambda x: bool(x) is not None):
        v = resolve_cutoff_eligibility(obs(FLOOR), CUT, m2_eligibility=_m2("false"))
    assert v.status is CutoffStatus.ELIGIBLE  # defect becomes observable


# --- 11. taxonomy identity binding must be enforced -----------------------
def test_m11_taxonomy_binding_guard_is_load_bearing():
    o = FilingFactObservation(provenance=SecProvenance(
        cik="0000320193", accession_number=ACCN, form="10-K", filed=date(2024, 2, 15),
        period_end=date(2023, 12, 31), concept="Revenues", unit="USD",
        source_evidence_id="e", source_sha256=SHA, taxonomy="dei"),
        value=1.0, availability=FLOOR)
    assert resolve_cutoff_eligibility(
        o, CUT, mapping_decision=_md("accepted", taxonomy="us-gaap")).status is CutoffStatus.REFUSED
    # MUTATE: bypass taxonomy binding (blank provenance taxonomy in the binding
    # view) -> the mismatched taxonomy no longer refuses.
    real = m4._bind_mapping_identity

    def no_tax(md, prov, ev):
        class _P:
            concept = prov.concept
            taxonomy = None
        return real(md, _P(), ev)

    with patch.object(m4, "_bind_mapping_identity", no_tax):
        v = resolve_cutoff_eligibility(o, CUT, mapping_decision=_md("accepted", taxonomy="us-gaap"))
    assert v.status is CutoffStatus.ELIGIBLE  # defect becomes observable


# --- 12. malformed M2 reason-code output must be refused ------------------
def test_m12_malformed_m2_codes_guard_is_load_bearing():
    # A genuine EligibilityResult (exact type) whose codes() returns a value that
    # is not a member of FilingFactReasonCode must be refused. The issue carries a
    # code object whose .value is not a real reason-code string (so codes() yields
    # "NOT_A_REAL_CODE" without raising).
    fake_code = type("FakeCode", (), {"value": "NOT_A_REAL_CODE"})()
    bad = ff.EligibilityResult(
        eligible=True,
        issues=(FilingFactIssue(fake_code),),
        availability=FLOOR)
    assert resolve_cutoff_eligibility(obs(FLOOR), CUT, m2_eligibility=bad).status is CutoffStatus.REFUSED
    # MUTATE: neutralise the code-value validation -> the malformed code passes.
    with patch.object(m4, "_is_valid_m2_code", lambda x: True):
        v = resolve_cutoff_eligibility(obs(FLOOR), CUT, m2_eligibility=bad)
    assert v.status is CutoffStatus.ELIGIBLE  # defect becomes observable
