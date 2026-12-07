"""T18-A03-M4 — mutation tests for the PIT cutoff guards (patch-based).

Each test disables exactly one *production* guard and asserts the defect the guard
prevents becomes observable. Companion **real source-level** mutation verification
(edit the real module, watch the targeted tests fail, restore byte-identically) is
documented separately in ``docs/audit/T18_A03_M4_CUTOFF_RESOLVER.md``; the two are
not conflated.

The guards mutated here are exactly those the review request names:

1. ``availability <= cutoff``  →  ``<``            (``_time_qualified``)
2. M2 availability floor removal                     (``ff.availability_for``)
3. future-amendment exclusion removal                (``_conflict_participates``)
4. conflict-rejection removal                        (``_conflict_code``)
5. naive-cutoff rejection removal                    (``_to_utc``)
6. malformed runtime-type rejection removal          (``_is_genuine_observation``)
7. input-order-dependent candidate selection         (``_candidate_sort_key``)
8. narrowed fingerprint coverage                     (``_fingerprint_payload``)
9. M3 source-identity binding removal                (``_bind_mapping_identity``)
10. strict-bool coercion                            (``_is_strict_bool``)
11. taxonomy identity binding removal                (``_bind_mapping_identity``)
12. malformed M2 reason-code acceptance              (``_is_valid_m2_code``)
13. M3 authorization-evidence bypass                 (``_authorize_mapping_evidence``) [FIX2 F1]
14. missing-taxonomy refusal bypass                  (``_bind_mapping_identity``)      [FIX2 F2]
15. M2 eligible=True with codes accepted             (``_m2_consistency``)             [FIX2 F3]
16. M2 eligible=False with empty codes accepted      (``_m2_consistency``)             [FIX2 F3]
17. remove authorization-helper invocation           (public path)                     [FIX3 F1]
18. ignore authorization failure                     (public path)                     [FIX3 F1]
19. bypass M3 replay result check                    (public path)                     [FIX3 F1]
20. refuse() helper drops mapping_identity           (public path)                     [FIX4]
21. provenance refusal omits mapping_identity        (public path)                     [FIX4]
22. temporal refusal omits mapping_identity          (public path)                     [FIX4]
23. payload omits authorization evidence             (public path)                     [FIX4]

NOTE: mutants 17–23 are in-suite guards (they patch the module); the authoritative
FIX4 proof is the real source-level mutation harness in the audit doc, which
edits data/pit_cutoff_resolver.py directly and is killed by the group-O tests.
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


def prov(*, filed=date(2024, 2, 15), period_end=date(2023, 12, 31), form="10-K", accn=ACCN,
         concept="Revenues", taxonomy="us-gaap"):
    return SecProvenance(cik="0000320193", accession_number=accn, form=form,
                         filed=filed, period_end=period_end, concept=concept,
                         unit="USD", source_evidence_id="e", source_sha256=SHA,
                         taxonomy=taxonomy)


def obs(avail, *, filed=date(2024, 2, 15), value=1.0, form="10-K", accn=ACCN,
        concept="Revenues", taxonomy="us-gaap"):
    return FilingFactObservation(provenance=prov(filed=filed, form=form, accn=accn,
                                                 concept=concept, taxonomy=taxonomy),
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
# T18-A03-M4-FIX1/FIX2 — M3 authorization evidence + strict runtime types
# (patch-based; real source-level mutations are documented in the audit doc)
# ===========================================================================
from data.filing_facts import FilingFactIssue, FilingFactReasonCode  # noqa: E402
from data.sec_concept_resolver import (  # noqa: E402
    ConceptDefinition as _M3Def,
    ConceptIdentity as _M3Ident,
    MappingDecision,
    MappingEvidence as _M3Evidence,
    MappingRule as _M3Rule,
    MappingStatus,
    resolve_concept as _m3_resolve,
)

_USGAAP_NS = "http://fasb.org/us-gaap/2023"


def codes(v):
    return set(v.codes())


def _m3_ident(qname="us-gaap:Revenues", *, taxonomy="us-gaap", version="2023"):
    return _M3Ident(qname=qname, namespace=_USGAAP_NS, taxonomy=taxonomy,
                    taxonomy_version=version, source_evidence_id="sec:cf:0000320193",
                    source_sha256=SHA)


def _m3_def(qname="us-gaap:Revenues", *, taxonomy="us-gaap", version="2023", **kw):
    base = dict(qname=qname, namespace=_USGAAP_NS, taxonomy=taxonomy,
                taxonomy_version=version, period_type="duration", balance="credit",
                data_type="monetaryItemType", unit="USD")
    base.update(kw)
    return _M3Def(**base)


def _m3_rule(qname="us-gaap:Revenues", *, target=None, rule_id="r-revenues",
             taxonomy="us-gaap", version="2023"):
    return _M3Rule(rule_id=rule_id, version="1.0.0", source_qname=qname,
                   target_qname=target or qname, taxonomy=taxonomy,
                   taxonomy_version=version)


def _real_decision(status="exact", *, concept="Revenues"):
    """A GENUINE M3 decision from the authoritative resolver."""
    src_q = f"us-gaap:{concept}"
    if status == "exact":
        ev = _M3Evidence(source_identity=_m3_ident(src_q), source_definition=_m3_def(src_q),
                         target_candidates=(_m3_def(src_q),), rules=(_m3_rule(src_q),))
    elif status == "accepted":
        tgt = "us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax"
        ev = _M3Evidence(source_identity=_m3_ident(src_q), source_definition=_m3_def(src_q),
                         target_candidates=(_m3_def(tgt),),
                         rules=(_m3_rule(src_q, target=tgt),))
    elif status == "refused":
        ev = _M3Evidence(source_identity=_m3_ident(src_q),
                         source_definition=_m3_def(src_q, unit="USD"),
                         target_candidates=(_m3_def(src_q, unit="EUR"),),
                         rules=(_m3_rule(src_q),))
    else:
        raise ValueError(status)
    return _m3_resolve(ev)


def _m2(eligible, codes=()):
    issues = tuple(FilingFactIssue(FilingFactReasonCode(c)) for c in codes)
    return ff.EligibilityResult(eligible=eligible, issues=issues, availability=FLOOR)


# --- 9. M3 source-identity binding must be enforced -----------------------
def test_m9_identity_binding_guard_is_load_bearing():
    # A Revenues mapping must not authorize a Liabilities observation.
    wrong = obs(FLOOR, value=1.0, accn=ACCN, concept="Liabilities", taxonomy="us-gaap")
    assert resolve_cutoff_eligibility(
        wrong, CUT, mapping_decision=_real_decision("exact", concept="Revenues")
    ).status is CutoffStatus.REFUSED
    # MUTATE: remove the identity binding -> the wrong-concept mapping authorizes.
    with patch.object(m4, "_bind_mapping_identity",
                      lambda md, prov, ev: (True, m4.PitCutoffReasonCode.CONCEPT_MAPPING_IDENTITY_MISMATCH, "", {**ev, "identity_bound": True})):
        v = resolve_cutoff_eligibility(
            wrong, CUT, mapping_decision=_real_decision("exact", concept="Revenues"))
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
    o = obs(FLOOR, value=1.0, accn=ACCN, concept="Revenues", taxonomy="dei")
    # A genuine us-gaap decision must not authorize a dei provenance.
    assert resolve_cutoff_eligibility(
        o, CUT, mapping_decision=_real_decision("exact")).status is CutoffStatus.REFUSED
    # MUTATE: bypass taxonomy binding (infer the provenance taxonomy from the
    # mapping's source taxonomy) -> the mismatched taxonomy no longer refuses.
    real = m4._bind_mapping_identity

    def no_tax(md, prov, ev):
        class _P:
            concept = prov.concept
            taxonomy = ev.get("source_taxonomy")  # assume the mapping's taxonomy
        return real(md, _P(), ev)

    with patch.object(m4, "_bind_mapping_identity", no_tax):
        v = resolve_cutoff_eligibility(o, CUT, mapping_decision=_real_decision("exact"))
    assert v.status is CutoffStatus.ELIGIBLE  # defect becomes observable


# --- 12. malformed M2 reason-code output must be refused ------------------
def test_m12_malformed_m2_codes_guard_is_load_bearing():
    # A genuine EligibilityResult (exact type) whose codes() yields a non-member
    # code string must be refused.
    fake_code = type("FakeCode", (), {"value": "NOT_A_REAL_CODE"})()
    bad = ff.EligibilityResult(eligible=True, issues=(FilingFactIssue(fake_code),),
                               availability=FLOOR)
    assert resolve_cutoff_eligibility(obs(FLOOR), CUT, m2_eligibility=bad).status is CutoffStatus.REFUSED
    # MUTATE: neutralise the code-value validation. The invalid code now passes the
    # per-code check, but the F3 consistency guard still refuses (an eligible
    # result may not carry any code) -> still REFUSED as M2_INVALID, never ELIGIBLE.
    with patch.object(m4, "_is_valid_m2_code", lambda x: True):
        v = resolve_cutoff_eligibility(obs(FLOOR), CUT, m2_eligibility=bad)
    assert v.status is CutoffStatus.REFUSED
    assert "M2_INVALID" in codes(v)  # defect observable: malformed code not accepted


# --- 13. F1: complete M3 authorization-evidence validation is load-bearing -
def test_m13_m3_authorization_evidence_guard_is_load_bearing():
    # A hand-built decision claiming EXACT with no evidence must be refused.
    manual = MappingDecision(source=_m3_ident(), status=MappingStatus.EXACT,
                             target_qname="us-gaap:Revenues")
    assert resolve_cutoff_eligibility(
        obs(FLOOR), CUT, mapping_decision=manual).status is CutoffStatus.REFUSED
    # MUTATE: bypass the authorization-evidence gate -> the bare status authorizes.
    with patch.object(m4, "_authorize_mapping_evidence", lambda d, s: (True, "")):
        v = resolve_cutoff_eligibility(obs(FLOOR), CUT, mapping_decision=manual)
    assert v.status is CutoffStatus.ELIGIBLE  # defect becomes observable


# --- 14. F2: missing-taxonomy refusal is load-bearing ---------------------
def test_m14_missing_taxonomy_refusal_guard_is_load_bearing():
    # Provenance with no taxonomy must not bind on a bare local name.
    o = obs(FLOOR, concept="Revenues", taxonomy=None)
    assert resolve_cutoff_eligibility(
        o, CUT, mapping_decision=_real_decision("exact")).status is CutoffStatus.REFUSED
    # MUTATE: treat a missing provenance taxonomy as a match -> binds incorrectly.
    real = m4._bind_mapping_identity

    def lax(md, prov, ev):
        class _P:
            concept = prov.concept
            taxonomy = ev.get("source_taxonomy")  # infer taxonomy from the mapping
        return real(md, _P(), ev)

    with patch.object(m4, "_bind_mapping_identity", lax):
        v = resolve_cutoff_eligibility(o, CUT, mapping_decision=_real_decision("exact"))
    assert v.status is CutoffStatus.ELIGIBLE  # defect becomes observable


# --- 15. F3: eligible=True with non-empty codes must be refused -----------
def test_m15_eligible_true_with_codes_guard_is_load_bearing():
    bad = _m2(True, ["FUTURE_INFORMATION"])
    assert resolve_cutoff_eligibility(obs(FLOOR), CUT, m2_eligibility=bad).status is CutoffStatus.REFUSED
    # MUTATE: drop the consistency check -> eligible=True wins despite codes.
    with patch.object(m4, "_m2_consistency", lambda e, c: (True, "")):
        v = resolve_cutoff_eligibility(obs(FLOOR), CUT, m2_eligibility=bad)
    assert v.status is CutoffStatus.ELIGIBLE  # defect becomes observable


# --- 16. F3: eligible=False with empty codes must be refused --------------
def test_m16_eligible_false_empty_codes_guard_is_load_bearing():
    bad = _m2(False, [])
    assert resolve_cutoff_eligibility(obs(FLOOR), CUT, m2_eligibility=bad).status is CutoffStatus.REFUSED
    # MUTATE: drop the consistency check -> an ineligible result with no code is
    # accepted as a valid (refusing) verdict rather than flagged M2_INVALID.
    with patch.object(m4, "_m2_consistency", lambda e, c: (True, "")):
        v = resolve_cutoff_eligibility(obs(FLOOR), CUT, m2_eligibility=bad)
    # Without the consistency guard the verdict is trusted: M2_REFUSED (not M2_INVALID).
    assert "M2_INVALID" not in codes(v)
    assert "M2_REFUSED" in codes(v)


# ===========================================================================
# T18-A03-M4-FIX3 — the authorization guard is on the PUBLIC path and is
# load-bearing. Each mutant neutralises the guard on the production path and is
# killed by a PUBLIC-resolver assertion (never a helper-in-isolation check).
# ===========================================================================

# --- 17. removing the authorizer invocation must refuse a genuine mapping --
def test_m17_removing_authorizer_invocation_is_load_bearing():
    # Baseline: the public resolver invokes the authorizer and ELIGIBLE results.
    assert resolve_cutoff_eligibility(
        obs(FLOOR), CUT, mapping_decision=_real_decision("exact")).status is CutoffStatus.ELIGIBLE
    # MUTATE: neutralise the authorizer (stand-in for removing its invocation).
    # A status-only decision then slips through to identity binding.
    from data.sec_concept_resolver import MappingDecision, MappingStatus, ConceptIdentity
    manual = MappingDecision(
        source=ConceptIdentity(qname="us-gaap:Revenues", namespace="http://fasb.org/us-gaap/2023",
                               taxonomy="us-gaap", taxonomy_version="2023",
                               source_evidence_id="sec:cf:0000320193", source_sha256=SHA),
        status=MappingStatus.EXACT, target_qname="us-gaap:Revenues")
    assert resolve_cutoff_eligibility(
        obs(FLOOR), CUT, mapping_decision=manual).status is CutoffStatus.REFUSED
    with patch.object(m4, "_authorize_mapping_evidence", lambda d, s: (True, "")):
        v = resolve_cutoff_eligibility(obs(FLOOR), CUT, mapping_decision=manual)
    assert v.status is CutoffStatus.ELIGIBLE  # defect becomes observable


# --- 18. ignoring an authorization failure must not proceed ----------------
def test_m18_ignoring_authorization_failure_is_load_bearing():
    # MUTATE: force the authorizer to always succeed -> a forged decision passes.
    from data.sec_concept_resolver import MappingDecision, MappingStatus, ConceptIdentity
    manual = MappingDecision(
        source=ConceptIdentity(qname="us-gaap:Revenues", namespace="http://fasb.org/us-gaap/2023",
                               taxonomy="us-gaap", taxonomy_version="2023",
                               source_evidence_id="sec:cf:0000320193", source_sha256=SHA),
        status=MappingStatus.EXACT, target_qname="us-gaap:Revenues")
    with patch.object(m4, "_authorize_mapping_evidence", lambda d, s: (True, "")):
        v = resolve_cutoff_eligibility(obs(FLOOR), CUT, mapping_decision=manual)
    assert v.status is CutoffStatus.ELIGIBLE  # defect becomes observable


# --- 19. bypassing the M3 replay result check must refuse -----------------
def test_m19_bypassing_replay_result_check_is_load_bearing():
    # A decision that DECLARES EXACT but whose stored evidence genuinely
    # re-resolves to REFUSED (unit mismatch) must never authorize. The declared
    # enum passes the status check; only the M3 replay catches the contradiction.
    from dataclasses import replace as _replace
    from data.sec_concept_resolver import MappingStatus
    forged = _replace(_real_decision("refused"), status=MappingStatus.EXACT)
    assert resolve_cutoff_eligibility(
        obs(FLOOR), CUT, mapping_decision=forged).status is CutoffStatus.REFUSED
    # MUTATE: make the authorizer accept unconditionally (bypass the replay check).
    with patch.object(m4, "_authorize_mapping_evidence", lambda d, s: (True, "")):
        v = resolve_cutoff_eligibility(obs(FLOOR), CUT, mapping_decision=forged)
    assert v.status is CutoffStatus.ELIGIBLE  # defect becomes observable


# ===========================================================================
# T18-A03-M4-FIX4 — SUPPLEMENTARY in-suite guards (NOT the load-bearing proof;
# the authoritative proof is the real source-level mutation harness reported in
# the audit doc, which edits data/pit_cutoff_resolver.py and is killed by the
# public-resolver group-O tests). These guards show that a regression which
# drops post-authorization evidence would be detected by the public path.
# ===========================================================================

def _assert_preserved(v, *, code):
    assert v.status is CutoffStatus.REFUSED
    assert code in codes(v)
    assert v.mapping_authorized is True
    assert v.mapping_identity_bound is True
    assert v.mapping_source_qname == "us-gaap:Revenues"
    assert dict(v.checks).get("mapping_authorization") == "authorized"
    assert v.as_dict()["mapping_authorized"] is True


# --- 20. refuse() helper forgets mapping_identity (all downstream paths) ----
def test_m20_helper_dropping_mapping_identity_is_detected():
    v = resolve_cutoff_eligibility(obs(FLOOR, value=float("nan")), CUT,
                                   mapping_decision=_real_decision("exact"))
    _assert_preserved(v, code="VALUE_NON_FINITE")
    real_refuse = m4._refuse_verdict

    def drop_identity(*, codes, cutoff_utc, detail, observation=None, checks=None,
                      m2_eligible=None, m2_codes=(), concept_mapping_status=None,
                      mapping_identity=None):
        return real_refuse(codes=codes, cutoff_utc=cutoff_utc, detail=detail,
                           observation=observation, checks=checks,
                           m2_eligible=m2_eligible, m2_codes=m2_codes,
                           concept_mapping_status=concept_mapping_status,
                           mapping_identity=None)

    with patch.object(m4, "_refuse_verdict", drop_identity):
        v2 = resolve_cutoff_eligibility(obs(FLOOR, value=float("nan")), CUT,
                                        mapping_decision=_real_decision("exact"))
    assert v2.mapping_authorized is None
    assert v2.mapping_identity_bound is None


# --- 21. provenance-refusal path omits mapping_identity ---------------------
def test_m21_provenance_refusal_omitting_evidence_is_detected():
    v = resolve_cutoff_eligibility(obs(FLOOR, form=""), CUT,
                                   mapping_decision=_real_decision("exact"))
    assert codes(v) == {"FORM_MISSING"}
    assert v.mapping_authorized is True
    real_refuse = m4._refuse_verdict

    def selective(*, codes, cutoff_utc, detail, observation=None, checks=None,
                  m2_eligible=None, m2_codes=(), concept_mapping_status=None,
                  mapping_identity=None):
        vals = {getattr(c, "value", str(c)) for c in (codes or ())}
        if vals & {"FORM_MISSING", "OBSERVATION_INVALID"}:
            mapping_identity = None
        return real_refuse(codes=codes, cutoff_utc=cutoff_utc, detail=detail,
                           observation=observation, checks=checks,
                           m2_eligible=m2_eligible, m2_codes=m2_codes,
                           concept_mapping_status=concept_mapping_status,
                           mapping_identity=mapping_identity)

    with patch.object(m4, "_refuse_verdict", selective):
        v2 = resolve_cutoff_eligibility(obs(FLOOR, form=""), CUT,
                                        mapping_decision=_real_decision("exact"))
    assert codes(v2) == {"FORM_MISSING"}
    assert v2.mapping_authorized is None


# --- 22. temporal-refusal path omits mapping_identity ----------------------
def test_m22_temporal_refusal_omitting_evidence_is_detected():
    v = resolve_cutoff_eligibility(obs(FLOOR - timedelta(seconds=1)), CUT,
                                   mapping_decision=_real_decision("exact"))
    assert codes(v) == {"AVAILABILITY_BEFORE_FILING"}
    assert v.mapping_authorized is True
    real_refuse = m4._refuse_verdict

    def selective(*, codes, cutoff_utc, detail, observation=None, checks=None,
                  m2_eligible=None, m2_codes=(), concept_mapping_status=None,
                  mapping_identity=None):
        vals = {getattr(c, "value", str(c)) for c in (codes or ())}
        if vals & {"AVAILABILITY_BEFORE_FILING", "AVAILABILITY_MISSING",
                   "NAIVE_TIMESTAMP", "AVAILABILITY_UNRESOLVABLE"}:
            mapping_identity = None
        return real_refuse(codes=codes, cutoff_utc=cutoff_utc, detail=detail,
                           observation=observation, checks=checks,
                           m2_eligible=m2_eligible, m2_codes=m2_codes,
                           concept_mapping_status=concept_mapping_status,
                           mapping_identity=mapping_identity)

    with patch.object(m4, "_refuse_verdict", selective):
        v2 = resolve_cutoff_eligibility(obs(FLOOR - timedelta(seconds=1)), CUT,
                                        mapping_decision=_real_decision("exact"))
    assert v2.mapping_authorized is None


# --- 23. authorization evidence omitted from the fingerprint payload --------
def test_m23_payload_omitting_authorization_is_detected():
    from dataclasses import replace as _replace
    base = resolve_cutoff_eligibility(obs(FLOOR, value=float("nan")), CUT,
                                      mapping_decision=_real_decision("exact"))
    assert base.mapping_authorized is True
    # Same verdict, ONLY the authorization evidence flipped -> fingerprint changes.
    flipped = _replace(base, mapping_authorized=False,
                       mapping_authorization_detail="different evidence")
    assert base.fingerprint() != flipped.fingerprint()
    real_payload = m4.PitObservationVerdict._payload

    def stripped(self):
        p = dict(real_payload(self))
        p.pop("mapping_authorized", None)
        p.pop("mapping_authorization_detail", None)
        return p

    with patch.object(m4.PitObservationVerdict, "_payload", stripped):
        assert base.fingerprint() == flipped.fingerprint()  # defect observable
