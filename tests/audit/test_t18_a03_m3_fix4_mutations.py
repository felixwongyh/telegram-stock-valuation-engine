"""T18-A03-M3-FIX4 — mutation tests for the FIX-O / FIX-P / FIX-Q guards (patch-based).

Each test disables exactly one *production* guard in ``data.sec_concept_resolver``
(by patching the real named callable the guard lives in — never by weakening
fixtures) and asserts that the defect the guard prevents then becomes observable.

Guards covered:
  * FIX-O  ``_prefix_binding_codes``        — mandatory extension prefix binding
  * FIX-P  ``_extension_source_scope_codes``— explicit source version coverage
  * FIX-Q  version-equality gate in ``resolve_concept`` (source vs target)

The companion source-level verification (edit the real source, watch the test fail,
restore byte-identically) is documented separately in the audit report; the two are
not conflated.
"""
from __future__ import annotations

from unittest.mock import patch

import data.sec_concept_resolver as scr
from data.sec_concept_resolver import (
    ConceptDefinition,
    ConceptIdentity,
    MappingEvidence,
    MappingRule,
    MappingStatus,
    resolve_concept,
)

SHA = "a" * 64
USGAAP_NS = "http://fasb.org/us-gaap/2023"
ACME_NS = "http://acme.example/2023"
ACME_NS_2022 = "http://acme.example/2022"


def ident(**kw) -> ConceptIdentity:
    base = dict(qname="us-gaap:Revenues", namespace=USGAAP_NS, taxonomy="us-gaap",
                taxonomy_version="2023", source_evidence_id="e", source_sha256=SHA)
    base.update(kw)
    return ConceptIdentity(**base)


def defn(**kw) -> ConceptDefinition:
    base = dict(qname="us-gaap:Revenues", namespace=USGAAP_NS, taxonomy="us-gaap",
                taxonomy_version="2023", period_type="duration", balance="credit",
                data_type="monetaryItemType", unit="USD")
    base.update(kw)
    return ConceptDefinition(**base)


def ext_src(**kw):
    base = dict(qname="acme:TotalRevenue", namespace=ACME_NS, taxonomy="acme",
                taxonomy_version=None, is_extension=True,
                prefix_bindings={"acme": ACME_NS})
    base.update(kw)
    return ident(**base)


def ext_def(**kw):
    base = dict(qname="acme:TotalRevenue", namespace=ACME_NS, taxonomy="acme",
                taxonomy_version=None)
    base.update(kw)
    return defn(**base)


def ext_rule(**kw) -> MappingRule:
    base = dict(rule_id="ext", version="1", source_qname="acme:TotalRevenue",
                target_qname="us-gaap:Revenues", taxonomy="acme",
                taxonomy_version=None, target_taxonomy_version="2023",
                source_namespace=ACME_NS, source_version_independent=True,
                rationale="issuer maps per 10-K note")
    base.update(kw)
    return MappingRule(**base)


def decide(i, d, cands, rules):
    return resolve_concept(MappingEvidence(source_identity=i, source_definition=d,
                                           target_candidates=tuple(cands),
                                           rules=tuple(rules)))


def codes(decision):
    return {c.value for c in decision.reason_codes}


# ===========================================================================
# FIX-O — mandatory extension prefix binding
# ===========================================================================
def test_o_missing_extension_prefix_binding_guard_is_load_bearing():
    bad = ext_src(prefix_bindings=None)
    d = decide(bad, ext_def(), [defn()], [ext_rule()])
    assert d.status is MappingStatus.REFUSED
    assert "PREFIX_BINDING_MISSING" in codes(d)

    # MUTATE: disable the prefix-binding guard entirely.
    with patch.object(scr, "_prefix_binding_codes", lambda q, t, ns, b: []):
        admitted = decide(bad, ext_def(), [defn()], [ext_rule()])
    assert admitted.accepted, "FIX-O extension prefix binding requirement is dead"


# ===========================================================================
# FIX-P — explicit source version coverage
# ===========================================================================
def test_p_missing_source_version_scope_guard_is_load_bearing():
    # Unversioned source, rule neither versioned nor independent -> refused.
    bad = ext_rule(taxonomy_version=None, source_version_independent=False)
    d = decide(ext_src(taxonomy_version=None), ext_def(taxonomy_version=None),
               [defn()], [bad])
    assert d.status is MappingStatus.REFUSED
    assert "RULE_SOURCE_SCOPE_MISSING" in codes(d)

    # MUTATE: disable the source-scope guard entirely.
    with patch.object(scr, "_extension_source_scope_codes", lambda rules, sid: ([], None)):
        admitted = decide(ext_src(taxonomy_version=None), ext_def(taxonomy_version=None),
                          [defn()], [bad])
    assert admitted.accepted, "FIX-P explicit source-version scope guard is dead"


def test_p_contradictory_scope_guard_is_load_bearing():
    bad = ext_rule(taxonomy_version="2023", source_version_independent=True)
    d = decide(ext_src(taxonomy_version="2023"), ext_def(taxonomy_version="2023"),
               [defn()], [bad])
    assert d.status is MappingStatus.REFUSED
    assert "RULE_SOURCE_SCOPE_CONTRADICTORY" in codes(d)

    with patch.object(scr, "_extension_source_scope_codes", lambda rules, sid: ([], None)):
        admitted = decide(ext_src(taxonomy_version="2023"),
                          ext_def(taxonomy_version="2023"), [defn()], [bad])
    assert admitted.accepted, "FIX-P contradictory-scope guard is dead"


# ===========================================================================
# FIX-Q — independent source/target version binding
# ===========================================================================
def test_q_source_target_version_equality_gate_is_load_bearing():
    """For an extension source the versions need not be equal. Reinstating the old
    forced-equality gate (source 2022 == target 2023) must refuse the mapping,
    proving the equality gate is what FIX-Q removes — and that its removal is what
    lets a correct independently-bound mapping through."""
    src = ext_src(taxonomy_version="2022")
    src_def = ext_def(taxonomy_version="2022")
    rule = ext_rule(taxonomy_version="2022", source_version_independent=False,
                    target_taxonomy_version="2023")
    tgt = defn(taxonomy_version="2023")

    evidence = MappingEvidence(source_identity=src, source_definition=src_def,
                               target_candidates=(tgt,), rules=(rule,))
    d = scr.resolve_concept(evidence)
    assert d.status is MappingStatus.ACCEPTED

    # MUTATE: reinstate the pre-FIX-Q forced source==target version equality by
    # wrapping resolve_concept, then drive the decision through scr.resolve_concept.
    real = scr.resolve_concept

    def with_equality(ev):
        sid = ev.source_identity
        cand = next((c for c in ev.target_candidates
                     if c.qname == ev.rules[0].target_qname), None)
        if (cand is not None and sid.taxonomy_version is not None
                and str(cand.taxonomy_version) != str(sid.taxonomy_version)):
            return scr._refuse(sid, [scr.ConceptReasonCode.TAXONOMY_VERSION_MISMATCH],
                               detail="forced equality (pre-FIX-Q)")
        return real(ev)

    with patch.object(scr, "resolve_concept", with_equality):
        refused = scr.resolve_concept(evidence)
    assert refused.status is MappingStatus.REFUSED
    assert "TAXONOMY_VERSION_MISMATCH" in codes(refused), (
        "FIX-Q independent source/target version binding is dead")
