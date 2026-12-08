"""T18-A03-M3-FIX4 — adversarial tests for findings O, P and Q.

FIX-O: an extension/unknown-taxonomy *prefix* QName requires an explicit
       prefix→namespace binding; missing/conflicting/malformed bindings fail
       closed, and the M2 bridge cannot manufacture one.
FIX-P: every extension source rule must carry an explicit version scope — either
       an exact-version match or an explicit ``source_version_independent=True``
       declaration; missing/contradictory/invalid-type scope fails closed.
FIX-Q: an extension→standard mapping's source and target taxonomy versions are
       distinct axes and are authorised independently, never forced equal.

Every test asserts a specific, stable reason code or evidence invariant. These are
additive; no prior assertion is weakened (fixtures are completed only).
"""
from __future__ import annotations

from data.sec_concept_resolver import (
    ConceptDefinition,
    ConceptIdentity,
    MappingEvidence,
    MappingRule,
    MappingStatus,
    concept_identity_from_observation,
    resolve_concept,
)

SHA = "a" * 64
USGAAP_NS = "http://fasb.org/us-gaap/2023"
USGAAP_NS_2022 = "http://fasb.org/us-gaap/2022"
ACME_NS = "http://acme.example/2023"
ACME_NS_2022 = "http://acme.example/2022"


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------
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
# FIX-O — explicit extension prefix binding
# ===========================================================================
def test_o_extension_prefix_without_binding_refused():
    # No prefix_bindings at all -> the prefix text alone cannot prove the namespace.
    src = ext_src(prefix_bindings=None)
    d = decide(src, ext_def(), [defn()], [ext_rule()])
    assert d.status is MappingStatus.REFUSED
    assert "PREFIX_BINDING_MISSING" in codes(d)


def test_o_extension_prefix_with_exact_binding_may_proceed():
    # Exact binding present -> passes the prefix-binding gate; full mapping accepted
    # once every other authorisation gate is satisfied.
    src = ext_src(prefix_bindings={"acme": ACME_NS})
    d = decide(src, ext_def(), [defn()], [ext_rule()])
    assert d.status is MappingStatus.ACCEPTED
    assert d.accepted


def test_o_extension_prefix_with_hostile_binding_refused():
    src = ext_src(prefix_bindings={"acme": ACME_NS_2022})
    d = decide(src, ext_def(), [defn()], [ext_rule()])
    assert d.status is MappingStatus.REFUSED
    assert "PREFIX_BINDING_CONFLICT" in codes(d)


def test_o_extension_prefix_with_binding_for_other_prefix_refused():
    # A binding exists but not for this QName's prefix -> still missing.
    src = ext_src(prefix_bindings={"other": ACME_NS})
    d = decide(src, ext_def(), [defn()], [ext_rule()])
    assert d.status is MappingStatus.REFUSED
    assert "PREFIX_BINDING_MISSING" in codes(d)


def test_o_extension_prefix_with_malformed_container_refused():
    src = ext_src(prefix_bindings=["acme", ACME_NS])  # not a mapping
    d = decide(src, ext_def(), [defn()], [ext_rule()])
    assert d.status is MappingStatus.REFUSED
    assert "PREFIX_BINDING_INVALID" in codes(d)


def test_o_extension_prefix_with_non_string_value_refused():
    src = ext_src(prefix_bindings={"acme": 123})  # not a string URI
    d = decide(src, ext_def(), [defn()], [ext_rule()])
    assert d.status is MappingStatus.REFUSED
    assert "PREFIX_BINDING_INVALID" in codes(d)


def test_o_standard_prefix_registry_binding_preserved():
    # A standard-taxonomy prefix QName is proven by the registry; no explicit
    # binding needed, and the mapping is accepted.
    d = decide(ident(), defn(), [defn()],
               [MappingRule(rule_id="r", version="1", source_qname="us-gaap:Revenues",
                            target_qname="us-gaap:Revenues", taxonomy="us-gaap",
                            taxonomy_version="2023", rationale="documented")])
    assert d.status in (MappingStatus.ACCEPTED, MappingStatus.EXACT)


def test_o_standard_prefix_with_conflicting_explicit_binding_refused():
    src = ident(prefix_bindings={"us-gaap": "http://evil.example/us-gaap/2023"})
    d = decide(src, defn(), [defn()],
               [MappingRule(rule_id="r", version="1", source_qname="us-gaap:Revenues",
                            target_qname="us-gaap:Revenues", taxonomy="us-gaap",
                            taxonomy_version="2023", rationale="documented")])
    assert d.status is MappingStatus.REFUSED
    assert "PREFIX_BINDING_CONFLICT" in codes(d)


def test_o_expanded_qname_valid_needs_no_binding():
    # An expanded QName carries its own URI; no prefix_bindings required.
    exp = "{http://acme.example/2023}TotalRevenue"
    src = ident(qname=exp, namespace=ACME_NS, taxonomy="acme",
                taxonomy_version=None, is_extension=True, prefix_bindings=None)
    src_def = defn(qname=exp, namespace=ACME_NS, taxonomy="acme", taxonomy_version=None)
    d = decide(src, src_def, [defn()], [ext_rule(source_qname=exp)])
    assert d.status is MappingStatus.ACCEPTED


def test_o_expanded_qname_mismatch_still_refused():
    exp = "{http://evil.example/acme/2023}TotalRevenue"
    src = ident(qname=exp, namespace=ACME_NS, taxonomy="acme",
                taxonomy_version=None, is_extension=True, prefix_bindings=None)
    src_def = defn(qname=exp, namespace=ACME_NS, taxonomy="acme", taxonomy_version=None)
    d = decide(src, src_def, [defn()], [ext_rule(source_qname=exp)])
    assert d.status is MappingStatus.REFUSED
    assert "QNAME_NAMESPACE_MISMATCH" in codes(d)


def test_o_binding_evidence_records_actual_binding():
    d = decide(ext_src(), ext_def(), [defn()], [ext_rule()])
    ev = d.as_dict()["binding_evidence"]["qname_binding"]
    assert ev["qname_form"] == "prefix"
    assert ev["prefix_binding"] == {"prefix": "acme", "namespace": ACME_NS}


def test_o_refusal_does_not_claim_a_binding_that_was_not_supplied():
    # When no binding was supplied, the refusal evidence must record it as null,
    # never fabricate a binding from the namespace field.
    d = decide(ext_src(prefix_bindings=None), ext_def(), [defn()], [ext_rule()])
    ev = d.as_dict()["binding_evidence"]["qname_binding"]
    assert ev["prefix_binding"]["namespace"] is None
    assert d.status is MappingStatus.REFUSED


# --- M2 bridge FIX-O -------------------------------------------------------
def _obs(*, concept="Revenues"):
    from datetime import date, datetime, timezone

    from data.filing_facts import FilingFactObservation, SecProvenance

    prov = SecProvenance(cik="0000320193", accession_number="0000320193-23-000106",
                         form="10-K", filed=date(2023, 11, 3),
                         period_end=date(2023, 9, 30), concept=concept, unit="USD",
                         source_evidence_id="e", source_sha256=SHA)
    return FilingFactObservation(provenance=prov, value=1.0,
                                 availability=datetime(2023, 11, 4, 4, tzinfo=timezone.utc))


def test_o_bridge_extension_prefix_without_binding_refused():
    obj, out = concept_identity_from_observation(
        _obs(concept="acme:TotalRevenue"), taxonomy="acme", namespace=ACME_NS,
        is_extension=True)
    assert obj is None
    assert "PREFIX_BINDING_MISSING" in out


def test_o_bridge_extension_prefix_with_binding_accepted():
    obj, out = concept_identity_from_observation(
        _obs(concept="acme:TotalRevenue"), taxonomy="acme", namespace=ACME_NS,
        is_extension=True, prefix_bindings={"acme": ACME_NS})
    assert obj is not None, out
    assert obj.prefix_bindings == {"acme": ACME_NS}


def test_o_bridge_extension_prefix_with_hostile_binding_refused():
    obj, out = concept_identity_from_observation(
        _obs(concept="acme:TotalRevenue"), taxonomy="acme", namespace=ACME_NS,
        is_extension=True, prefix_bindings={"acme": ACME_NS_2022})
    assert obj is None
    assert "PREFIX_BINDING_CONFLICT" in out


def test_o_bridge_malformed_binding_container_refused():
    obj, out = concept_identity_from_observation(
        _obs(concept="acme:TotalRevenue"), taxonomy="acme", namespace=ACME_NS,
        is_extension=True, prefix_bindings=["acme", ACME_NS])
    assert obj is None
    assert "PREFIX_BINDING_INVALID" in out


# ===========================================================================
# FIX-P — explicit source version coverage
# ===========================================================================
def test_p_unversioned_source_no_independence_refused():
    # source version None + rule version None + independent False -> REFUSED.
    src = ext_src(taxonomy_version=None)
    src_def = ext_def(taxonomy_version=None)
    rule = ext_rule(taxonomy_version=None, source_version_independent=False)
    d = decide(src, src_def, [defn()], [rule])
    assert d.status is MappingStatus.REFUSED
    assert "RULE_SOURCE_SCOPE_MISSING" in codes(d)


def test_p_unversioned_source_with_independence_accepted():
    src = ext_src(taxonomy_version=None)
    src_def = ext_def(taxonomy_version=None)
    rule = ext_rule(taxonomy_version=None, source_version_independent=True)
    d = decide(src, src_def, [defn()], [rule])
    assert d.status is MappingStatus.ACCEPTED


def test_p_versioned_source_exact_rule_accepted():
    src = ext_src(taxonomy_version="2023")
    src_def = ext_def(taxonomy_version="2023")
    rule = ext_rule(taxonomy_version="2023", source_version_independent=False)
    d = decide(src, src_def, [defn()], [rule])
    assert d.status is MappingStatus.ACCEPTED


def test_p_versioned_source_rule_mismatch_refused():
    src = ext_src(taxonomy_version="2023")
    src_def = ext_def(taxonomy_version="2023")
    rule = ext_rule(taxonomy_version="2022", source_version_independent=False)
    d = decide(src, src_def, [defn()], [rule])
    assert d.status is MappingStatus.REFUSED
    assert "RULE_SOURCE_VERSION_MISMATCH" in codes(d)


def test_p_versioned_source_rule_without_version_refused():
    # source version 2023 + rule version None + independent False -> REFUSED.
    src = ext_src(taxonomy_version="2023")
    src_def = ext_def(taxonomy_version="2023")
    rule = ext_rule(taxonomy_version=None, source_version_independent=False)
    d = decide(src, src_def, [defn()], [rule])
    assert d.status is MappingStatus.REFUSED
    assert "RULE_SOURCE_SCOPE_MISSING" in codes(d)


def test_p_invalid_independence_runtime_type_refused():
    # source_version_independent must be a real bool; a truthy string is refused.
    src = ext_src(taxonomy_version=None)
    src_def = ext_def(taxonomy_version=None)
    rule = ext_rule(taxonomy_version=None, source_version_independent="yes")
    d = decide(src, src_def, [defn()], [rule])
    assert d.status is MappingStatus.REFUSED
    assert "MAPPING_RULE_INVALID" in codes(d)


def test_p_contradictory_scope_metadata_refused():
    # independent True *and* a pinned version is contradictory -> REFUSED.
    src = ext_src(taxonomy_version="2023")
    src_def = ext_def(taxonomy_version="2023")
    rule = ext_rule(taxonomy_version="2023", source_version_independent=True)
    d = decide(src, src_def, [defn()], [rule])
    assert d.status is MappingStatus.REFUSED
    assert "RULE_SOURCE_SCOPE_CONTRADICTORY" in codes(d)


def test_p_version_independent_covers_versioned_source():
    # independent True covers a versioned source (no rule version pinned).
    src = ext_src(taxonomy_version="2023")
    src_def = ext_def(taxonomy_version="2023")
    rule = ext_rule(taxonomy_version=None, source_version_independent=True)
    d = decide(src, src_def, [defn()], [rule])
    assert d.status is MappingStatus.ACCEPTED


# ===========================================================================
# FIX-Q — independent source/target version binding
# ===========================================================================
def test_q_extension_source_version_2022_target_2023_accepted():
    # Source extension v2022, target standard v2023, source rule scoped to 2022,
    # target rule scoped to 2023 -> ACCEPTED (versions need not be equal).
    src = ext_src(taxonomy_version="2022")
    src_def = ext_def(taxonomy_version="2022")
    rule = ext_rule(taxonomy_version="2022", source_version_independent=False,
                    target_taxonomy_version="2023")
    d = decide(src, src_def, [defn(taxonomy_version="2023")], [rule])
    assert d.status is MappingStatus.ACCEPTED
    assert d.accepted


def test_q_same_versions_valid_behavior_preserved():
    src = ext_src(taxonomy_version="2023")
    src_def = ext_def(taxonomy_version="2023")
    rule = ext_rule(taxonomy_version="2023", source_version_independent=False,
                    target_taxonomy_version="2023")
    d = decide(src, src_def, [defn(taxonomy_version="2023")], [rule])
    assert d.status is MappingStatus.ACCEPTED


def test_q_source_scope_mismatch_refused_even_with_correct_target():
    src = ext_src(taxonomy_version="2022")
    src_def = ext_def(taxonomy_version="2022")
    rule = ext_rule(taxonomy_version="2021", source_version_independent=False,
                    target_taxonomy_version="2023")
    d = decide(src, src_def, [defn(taxonomy_version="2023")], [rule])
    assert d.status is MappingStatus.REFUSED
    assert "RULE_SOURCE_VERSION_MISMATCH" in codes(d)


def test_q_target_version_mismatch_refused_even_with_correct_source():
    src = ext_src(taxonomy_version="2022")
    src_def = ext_def(taxonomy_version="2022")
    # Source scope is correct (2022); target rule licenses 2022 but target is 2023.
    rule = ext_rule(taxonomy_version="2022", source_version_independent=False,
                    target_taxonomy_version="2022")
    d = decide(src, src_def, [defn(taxonomy_version="2023")], [rule])
    assert d.status is MappingStatus.REFUSED
    assert "RULE_TARGET_VERSION_UNSCOPED" in codes(d)


def test_q_missing_target_version_refused():
    src = ext_src(taxonomy_version="2022")
    src_def = ext_def(taxonomy_version="2022")
    rule = ext_rule(taxonomy_version="2022", source_version_independent=False,
                    target_taxonomy_version="2023")
    d = decide(src, src_def, [defn(taxonomy_version=None)], [rule])
    assert d.status is MappingStatus.REFUSED
    assert "TAXONOMY_VERSION_MISSING" in codes(d)


def test_q_missing_source_scope_refused():
    src = ext_src(taxonomy_version="2022")
    src_def = ext_def(taxonomy_version="2022")
    rule = ext_rule(taxonomy_version=None, source_version_independent=False,
                    target_taxonomy_version="2023")
    d = decide(src, src_def, [defn(taxonomy_version="2023")], [rule])
    assert d.status is MappingStatus.REFUSED
    assert "RULE_SOURCE_SCOPE_MISSING" in codes(d)


def test_q_standard_source_strict_version_behavior_preserved():
    # A standard source keeps the strict source==target version requirement.
    d = decide(ident(taxonomy_version="2023"), defn(taxonomy_version="2023"),
               [defn(taxonomy_version="2024")],
               [MappingRule(rule_id="r", version="1", source_qname="us-gaap:Revenues",
                            target_qname="us-gaap:Revenues", taxonomy="us-gaap",
                            taxonomy_version="2023", rationale="documented")])
    assert d.status is MappingStatus.REFUSED
    assert "TAXONOMY_VERSION_MISMATCH" in codes(d)


def test_q_evidence_records_source_and_target_versions_independently():
    src = ext_src(taxonomy_version="2022")
    src_def = ext_def(taxonomy_version="2022")
    rule = ext_rule(taxonomy_version="2022", source_version_independent=False,
                    target_taxonomy_version="2023")
    d = decide(src, src_def, [defn(taxonomy_version="2023")], [rule])
    ev = d.as_dict()["binding_evidence"]
    assert ev["source_scope"]["taxonomy_version"] == "2022"
    assert ev["source_scope"]["source_version_independent"] is False
    assert ev["target_authorization"]["target_taxonomy_version"] == "2023"
    assert ev["target_authorization"]["target_taxonomy_version_resolved"] == "2023"
