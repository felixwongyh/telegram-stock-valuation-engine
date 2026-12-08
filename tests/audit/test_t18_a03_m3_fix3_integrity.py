"""T18-A03-M3-FIX3 — adversarial tests for findings M and N.

FIX-M: QName ↔ namespace URI binding (expanded + prefix forms).
FIX-N: explicit extension *source* rule scope.

Every test asserts a specific, stable reason code or evidence invariant. No
existing assertion is weakened; these are additive.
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
SRT_NS = "http://fasb.org/srt/2023"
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


# ===========================================================================
# FIX-M — QName ↔ namespace URI binding
# ===========================================================================
EXPANDED_GOOD = "{http://fasb.org/us-gaap/2023}Revenues"
EXPANDED_HOSTILE_NS = "{http://evil.example/us-gaap/2023}Revenues"
EXPANDED_OTHER_STD = "{http://fasb.org/srt/2023}Revenues"


def test_m_expanded_qname_exact_namespace_accepted():
    i = ident(qname=EXPANDED_GOOD)
    assert i.issues() == ()
    d = decide(i, defn(qname=EXPANDED_GOOD), [defn(qname=EXPANDED_GOOD)],
               [rule(source_qname=EXPANDED_GOOD, target_qname=EXPANDED_GOOD)])
    assert d.status is MappingStatus.EXACT


def test_m_trusted_namespace_hostile_expanded_qname_refused():
    # Namespace is trusted us-gaap, but the QName's braces carry evil.example.
    i = ident(qname=EXPANDED_HOSTILE_NS, namespace=USGAAP_NS)
    assert "QNAME_NAMESPACE_MISMATCH" in {c.value for c in i.issues()}
    d = decide(i, defn(), [defn()], [rule()])
    assert d.status is MappingStatus.REFUSED
    assert "QNAME_NAMESPACE_MISMATCH" in codes(d)


def test_m_hostile_namespace_trusted_expanded_qname_refused():
    # Namespace is evil.example, but the QName's braces carry the trusted URI.
    i = ident(qname=EXPANDED_GOOD, namespace="http://evil.example/us-gaap/2023")
    assert "QNAME_NAMESPACE_MISMATCH" in {c.value for c in i.issues()}


def test_m_source_identity_expanded_qname_mismatch_refused():
    i = ident(qname="{http://fasb.org/us-gaap/2022}Revenues", namespace=USGAAP_NS,
              taxonomy_version="2023")
    assert "QNAME_NAMESPACE_MISMATCH" in {c.value for c in i.issues()}


def test_m_source_definition_expanded_qname_mismatch_refused():
    d = defn(qname="{http://fasb.org/us-gaap/2022}Revenues", namespace=USGAAP_NS)
    assert "QNAME_NAMESPACE_MISMATCH" in {c.value for c in d.issues()}


def test_m_target_definition_expanded_qname_mismatch_refused():
    i = ident()
    src_def = defn()
    bad_tgt = defn(qname="{http://fasb.org/srt/2023}Revenues", namespace=USGAAP_NS,
                   taxonomy="srt")
    d = decide(i, src_def, [bad_tgt], [rule()])
    assert d.status is MappingStatus.REFUSED
    assert "QNAME_NAMESPACE_MISMATCH" in codes(d)


def test_m_both_source_and_target_same_forged_expanded_qname_refused():
    forged = "{http://evil.example/us-gaap/2023}Revenues"
    i = ident(qname=forged)
    d = decide(i, defn(qname=forged), [defn(qname=forged)],
               [rule(source_qname=forged, target_qname=forged)])
    assert d.status is MappingStatus.REFUSED
    assert "QNAME_NAMESPACE_MISMATCH" in codes(d)


def test_m_expanded_qname_unparsable_uri_refused():
    i = ident(qname="{not a uri}Revenues")
    assert "QNAME_NAMESPACE_INVALID" in {c.value for c in i.issues()}


def test_m_expanded_qname_empty_braces_refused():
    i = ident(qname="{}Revenues")
    assert i.issues()  # malformed -> CONCEPT_QNAME_MALFORMED
    assert "CONCEPT_QNAME_MALFORMED" in {c.value for c in i.issues()}


def test_m_expanded_qname_unclosed_brace_refused():
    i = ident(qname="{http://fasb.org/us-gaap/2023Revenues")
    assert "CONCEPT_QNAME_MALFORMED" in {c.value for c in i.issues()}


def test_m_expanded_qname_nested_braces_refused():
    i = ident(qname="{http://a{b}c}Revenues")
    # Nested braces: the embedded URI must equal the namespace, which it cannot.
    assert i.issues()
    assert any(c.value in ("CONCEPT_QNAME_MALFORMED", "QNAME_NAMESPACE_MISMATCH",
                           "QNAME_NAMESPACE_INVALID") for c in i.issues())


def test_m_valid_prefix_qname_with_registry_binding_accepted():
    # Standard taxonomy: the registry is the deterministic prefix binding.
    assert ident().issues() == ()


def test_m_prefix_qname_with_conflicting_explicit_binding_refused():
    i = ident(prefix_bindings={"us-gaap": "http://evil.example/us-gaap/2023"})
    assert "PREFIX_BINDING_CONFLICT" in {c.value for c in i.issues()}


def test_m_prefix_qname_with_matching_explicit_binding_accepted():
    i = ident(prefix_bindings={"us-gaap": USGAAP_NS})
    assert i.issues() == ()


def test_m_prefix_text_alone_does_not_prove_namespace():
    # A standard-taxonomy prefix that names a *different* taxonomy is refused.
    i = ident(qname="srt:Revenues", taxonomy="us-gaap")
    assert "QNAME_TAXONOMY_INCONSISTENT" in {c.value for c in i.issues()}


def test_m_extension_prefix_needs_explicit_binding_when_checked():
    # Extension identity with no binding is permitted at identity level (FIX-N is
    # the authorising gate), but a supplied conflicting binding is refused.
    i = ext_src(prefix_bindings={"acme": "http://evil.example/2023"})
    assert "PREFIX_BINDING_CONFLICT" in {c.value for c in i.issues()}


def test_m_binding_evidence_records_form_and_uri():
    d = decide(ident(qname=EXPANDED_GOOD), defn(qname=EXPANDED_GOOD),
               [defn(qname=EXPANDED_GOOD)],
               [rule(source_qname=EXPANDED_GOOD, target_qname=EXPANDED_GOOD)])
    ev = d.as_dict()["binding_evidence"]["qname_binding"]
    assert ev["qname_form"] == "expanded"
    assert ev["qname_namespace_uri"] == USGAAP_NS


def test_m_binding_evidence_records_prefix_binding():
    d = decide(ident(), defn(), [defn()], [rule()])
    ev = d.as_dict()["binding_evidence"]["qname_binding"]
    assert ev["qname_form"] == "prefix"
    assert ev["prefix_binding"]["prefix"] == "us-gaap"


# --- M2 bridge FIX-M -------------------------------------------------------
def _obs(*, concept="Revenues"):
    from datetime import date, datetime, timezone

    from data.filing_facts import FilingFactObservation, SecProvenance

    prov = SecProvenance(cik="0000320193", accession_number="0000320193-23-000106",
                         form="10-K", filed=date(2023, 11, 3),
                         period_end=date(2023, 9, 30), concept=concept, unit="USD",
                         source_evidence_id="e", source_sha256=SHA)
    return FilingFactObservation(provenance=prov, value=1.0,
                                 availability=datetime(2023, 11, 4, 4, tzinfo=timezone.utc))


def test_m_bridge_expanded_qname_namespace_mismatch_refused():
    obj, out = concept_identity_from_observation(
        _obs(concept="{http://evil.example/us-gaap/2023}Revenues"),
        taxonomy="us-gaap", namespace=USGAAP_NS, taxonomy_version="2023")
    assert obj is None
    assert "QNAME_NAMESPACE_MISMATCH" in out


def test_m_bridge_expanded_qname_namespace_match_accepted():
    obj, out = concept_identity_from_observation(
        _obs(concept="{http://fasb.org/us-gaap/2023}Revenues"),
        taxonomy="us-gaap", namespace=USGAAP_NS, taxonomy_version="2023")
    assert obj is not None, out
    assert obj.qname_form == "expanded"


# ===========================================================================
# FIX-N — extension source rule scope
# ===========================================================================
def test_n_valid_explicitly_scoped_extension_mapping_accepted():
    d = decide(ext_src(), ext_def(), [defn()], [ext_rule()])
    assert d.status is MappingStatus.ACCEPTED


def test_n_extension_source_namespace_mismatch_refused():
    # Rule binds a different extension namespace.
    d = decide(ext_src(), ext_def(), [defn()], [ext_rule(source_namespace=ACME_NS_2022)])
    assert d.status is MappingStatus.REFUSED
    assert "RULE_SOURCE_NAMESPACE_MISMATCH" in codes(d)


def test_n_extension_source_taxonomy_mismatch_refused():
    d = decide(ext_src(), ext_def(), [defn()],
               [ext_rule(taxonomy="other-ext", source_namespace=ACME_NS)])
    assert d.status is MappingStatus.REFUSED
    assert "MAPPING_RULE_TAXONOMY_MISMATCH" in codes(d)


def test_n_source_definition_namespace_mismatch_refused():
    # A source definition whose namespace disagrees with the identity is refused
    # by FIX-A (identity/definition binding) before FIX-N ever runs.
    d = decide(ext_src(), ext_def(namespace=ACME_NS_2022), [defn()], [ext_rule()])
    assert d.status is MappingStatus.REFUSED
    assert "IDENTITY_DEFINITION_NAMESPACE_MISMATCH" in codes(d)


def test_n_missing_source_scope_refused():
    d = decide(ext_src(), ext_def(), [defn()], [ext_rule(source_namespace=None)])
    assert d.status is MappingStatus.REFUSED
    assert "RULE_SOURCE_SCOPE_MISSING" in codes(d)


def test_n_source_version_mismatch_refused():
    # Source identity carries a version; the rule scopes a different one.
    src = ext_src(taxonomy_version="2023")
    src_def = ext_def(taxonomy_version="2023")
    d = decide(src, src_def, [defn()],
               [ext_rule(taxonomy_version="2022", source_namespace=ACME_NS,
                         source_version_independent=False)])
    assert d.status is MappingStatus.REFUSED
    assert "RULE_SOURCE_VERSION_MISMATCH" in codes(d)


def test_n_versioned_rule_matches_versioned_source_accepted():
    src = ext_src(taxonomy_version="2023")
    src_def = ext_def(taxonomy_version="2023")
    d = decide(src, src_def, [defn()],
               [ext_rule(taxonomy_version="2023", source_namespace=ACME_NS,
                         source_version_independent=False)])
    assert d.status is MappingStatus.ACCEPTED


def test_n_version_independent_rule_without_declaration_refused():
    # Source carries a version, rule omits its own version but does not declare
    # version-independence -> scope missing.
    src = ext_src(taxonomy_version="2023")
    src_def = ext_def(taxonomy_version="2023")
    d = decide(src, src_def, [defn()],
               [ext_rule(taxonomy_version=None, source_version_independent=False,
                         source_namespace=ACME_NS)])
    assert d.status is MappingStatus.REFUSED
    assert "RULE_SOURCE_SCOPE_MISSING" in codes(d)


def test_n_explicit_version_independent_rule_with_namespace_accepted():
    src = ext_src(taxonomy_version="2023")
    src_def = ext_def(taxonomy_version="2023")
    d = decide(src, src_def, [defn()],
               [ext_rule(taxonomy_version=None, source_version_independent=True,
                         source_namespace=ACME_NS)])
    assert d.status is MappingStatus.ACCEPTED


def test_n_rule_licenses_wrong_extension_qname_refused():
    d = decide(ext_src(), ext_def(), [defn()],
               [ext_rule(source_qname="acme:OtherRevenue")])
    assert d.status is MappingStatus.REFUSED
    # No rule for this QName -> extension unsupported.
    assert "EXTENSION_MAPPING_UNSUPPORTED" in codes(d)


def test_n_rule_licenses_wrong_target_version_refused():
    d = decide(ext_src(), ext_def(), [defn()],
               [ext_rule(target_taxonomy_version="2022")])
    assert d.status is MappingStatus.REFUSED
    assert "RULE_TARGET_VERSION_UNSCOPED" in codes(d)


def test_n_conflicting_source_scopes_refused():
    r1 = ext_rule(rule_id="ext", source_namespace=ACME_NS)
    r2 = ext_rule(rule_id="ext", source_namespace=ACME_NS_2022)
    d = decide(ext_src(), ext_def(), [defn()], [r1, r2])
    assert d.status is MappingStatus.REFUSED
    assert "CONFLICTING_MAPPING_EVIDENCE" in codes(d)


def test_n_source_and_target_versions_need_not_be_equal():
    # FIX-Q: the source is an extension taxonomy versioned 2022, the target is a
    # *standard* taxonomy versioned 2023. Distinct taxonomy identities, so the two
    # version strings must NOT be forced equal: the source version is authorised by
    # the source-side rule scope (exact 2022) and the target version by
    # target_taxonomy_version (2023).
    d = decide(ext_src(taxonomy_version="2022"), ext_def(taxonomy_version="2022"),
               [defn(taxonomy_version="2023")],
               [ext_rule(taxonomy_version="2022", source_namespace=ACME_NS,
                         source_version_independent=False,
                         target_taxonomy_version="2023")])
    assert d.status is MappingStatus.ACCEPTED
    assert d.accepted


def test_n_scope_evidence_recorded_in_decision():
    d = decide(ext_src(), ext_def(), [defn()], [ext_rule()])
    ev = d.as_dict()["binding_evidence"]
    assert ev["source_scope"]["source_namespace"] == ACME_NS
    assert ev["target_authorization"]["target_taxonomy_version"] == "2023"


def test_n_refusal_preserves_conflicting_source_scope_evidence():
    d = decide(ext_src(), ext_def(), [defn()], [ext_rule(source_namespace=ACME_NS_2022)])
    ev = d.as_dict()["binding_evidence"]
    assert ev["source_scope"]["source_namespace"] == ACME_NS_2022
    assert d.status is MappingStatus.REFUSED
