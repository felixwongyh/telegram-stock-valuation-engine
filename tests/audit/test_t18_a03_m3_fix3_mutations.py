"""T18-A03-M3-FIX3 — mutation tests for the FIX-M / FIX-N guards (patch-based).

Each test disables exactly one *production* guard in ``data.sec_concept_resolver``
(by patching the real named callable the guard lives in — never by weakening
fixtures) and asserts that the defect the guard prevents then becomes observable.

Guards covered:
  * FIX-M  ``_qname_namespace_codes``        — expanded QName URI == namespace
  * FIX-M  ``_prefix_binding_codes``         — prefix QName deterministic binding
  * FIX-N  ``_extension_source_scope_codes`` — extension source rule scope

The companion source-level verification (edit the real source, watch the test fail,
restore byte-identically) is documented separately in the audit report.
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


def rule(**kw) -> MappingRule:
    base = dict(rule_id="r", version="1", source_qname="us-gaap:Revenues",
                target_qname="us-gaap:Revenues", taxonomy="us-gaap",
                taxonomy_version="2023", rationale="documented")
    base.update(kw)
    return MappingRule(**base)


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


EXPANDED_HOSTILE = "{http://evil.example/us-gaap/2023}Revenues"


# ===========================================================================
# FIX-M — expanded QName URI binding
# ===========================================================================
def test_m_expanded_qname_uri_guard_is_load_bearing():
    # The guard is enforced at identity validation; assert both the full-resolver
    # refusal and the precise identity-level reason it depends on.
    d = decide(ident(qname=EXPANDED_HOSTILE), defn(), [defn()], [rule()])
    assert d.status is MappingStatus.REFUSED
    assert "QNAME_NAMESPACE_MISMATCH" in codes(d)

    bad = ident(qname=EXPANDED_HOSTILE)
    assert "QNAME_NAMESPACE_MISMATCH" in {c.value for c in bad.issues()}
    # MUTATE: disable expanded-URI comparison.
    with patch.object(scr, "_qname_namespace_codes", lambda q, ns: []):
        mutated = {c.value for c in ident(qname=EXPANDED_HOSTILE).issues()}
    assert "QNAME_NAMESPACE_MISMATCH" not in mutated, (
        "FIX-M expanded QName namespace binding guard is dead")


def test_m_prefix_binding_conflict_guard_is_load_bearing():
    bad = ident(prefix_bindings={"us-gaap": "http://evil.example/us-gaap/2023"})
    assert "PREFIX_BINDING_CONFLICT" in {c.value for c in bad.issues()}

    # MUTATE: disable prefix-binding validation.
    with patch.object(scr, "_prefix_binding_codes", lambda q, t, ns, b: []):
        mutated = {c.value for c in ident(
            prefix_bindings={"us-gaap": "http://evil.example/us-gaap/2023"}).issues()}
    assert "PREFIX_BINDING_CONFLICT" not in mutated, (
        "FIX-M prefix binding conflict guard is dead")


def test_m_prefix_taxonomy_consistency_guard_is_load_bearing():
    bad = ident(qname="srt:Revenues", taxonomy="us-gaap")
    assert "QNAME_TAXONOMY_INCONSISTENT" in {c.value for c in bad.issues()}

    # MUTATE: disable prefix-binding validation.
    with patch.object(scr, "_prefix_binding_codes", lambda q, t, ns, b: []):
        mutated = {c.value for c in ident(qname="srt:Revenues", taxonomy="us-gaap").issues()}
    assert "QNAME_TAXONOMY_INCONSISTENT" not in mutated, (
        "FIX-M prefix taxonomy consistency guard is dead")


# ===========================================================================
# FIX-N — extension source rule scope
# ===========================================================================
def test_n_source_namespace_scope_guard_is_load_bearing():
    bad_rule = ext_rule(source_namespace=ACME_NS_2022)
    d = decide(ext_src(), ext_def(), [defn()], [bad_rule])
    assert d.status is MappingStatus.REFUSED
    assert "RULE_SOURCE_NAMESPACE_MISMATCH" in codes(d)

    # MUTATE: disable the source-scope guard entirely.
    with patch.object(scr, "_extension_source_scope_codes", lambda rules, sid: ([], None)):
        admitted = decide(ext_src(), ext_def(), [defn()], [bad_rule])
    assert admitted.accepted, "FIX-N extension source namespace scope guard is dead"


def test_n_missing_source_scope_guard_is_load_bearing():
    bad_rule = ext_rule(source_namespace=None)
    d = decide(ext_src(), ext_def(), [defn()], [bad_rule])
    assert d.status is MappingStatus.REFUSED
    assert "RULE_SOURCE_SCOPE_MISSING" in codes(d)

    with patch.object(scr, "_extension_source_scope_codes", lambda rules, sid: ([], None)):
        admitted = decide(ext_src(), ext_def(), [defn()], [bad_rule])
    assert admitted.accepted, "FIX-N missing source scope guard is dead"


def test_n_source_version_scope_guard_is_load_bearing():
    src = ext_src(taxonomy_version="2023")
    src_def = ext_def(taxonomy_version="2023")
    bad_rule = ext_rule(taxonomy_version="2022", source_namespace=ACME_NS,
                        source_version_independent=False)
    d = decide(src, src_def, [defn()], [bad_rule])
    assert d.status is MappingStatus.REFUSED
    assert "RULE_SOURCE_VERSION_MISMATCH" in codes(d)

    with patch.object(scr, "_extension_source_scope_codes", lambda rules, sid: ([], None)):
        admitted = decide(src, src_def, [defn()], [bad_rule])
    assert admitted.accepted, "FIX-N source version scope guard is dead"


def test_n_version_independence_declaration_guard_is_load_bearing():
    src = ext_src(taxonomy_version="2023")
    src_def = ext_def(taxonomy_version="2023")
    # Versionless rule that does NOT declare independence -> refused.
    bad_rule = ext_rule(taxonomy_version=None, source_version_independent=False,
                        source_namespace=ACME_NS)
    d = decide(src, src_def, [defn()], [bad_rule])
    assert d.status is MappingStatus.REFUSED
    assert "RULE_SOURCE_SCOPE_MISSING" in codes(d)

    with patch.object(scr, "_extension_source_scope_codes", lambda rules, sid: ([], None)):
        admitted = decide(src, src_def, [defn()], [bad_rule])
    assert admitted.accepted, "FIX-N version-independence declaration guard is dead"
