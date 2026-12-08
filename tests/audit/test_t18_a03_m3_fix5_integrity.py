"""T18-A03-M3-FIX5 — adversarial tests for findings R1 and R2.

FIX-R1: ``ConceptIdentity`` must be genuinely immutable. ``prefix_bindings`` is
        snapshotted at construction into a deep-frozen mapping; mutating the
        caller's dict afterwards must not change the identity, its binding
        evidence, its fingerprint, or any decision built from it. Malformed
        bindings (non-mapping, non-string key/value, blank) fail closed with a
        stable reason code and never raise. ``as_dict()`` returns an independent
        JSON-safe copy.

FIX-R2: QName binding evidence must record the namespace URI the resolver
        *actually* used and where it came from (``standard_registry`` /
        ``explicit_prefix_binding`` / ``expanded_qname``), never a value
        re-derived from mutable caller data after validation.

Additive only; no prior assertion is weakened.
"""
from __future__ import annotations

import json

import pytest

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
USGAAP_NS_2022 = "http://fasb.org/us-gaap/2022"
ACME_NS = "http://acme.example/2023"
ACME_NS_2022 = "http://acme.example/2022"
EXPANDED_GOOD = "{http://fasb.org/us-gaap/2023}Revenues"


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
# A — mutate the original dict after identity creation
# ===========================================================================
def test_a_mutating_caller_dict_does_not_change_identity():
    raw = {"acme": ACME_NS}
    i = ext_src(prefix_bindings=raw)
    before_dict = i.as_dict()
    before_ev = i.qname_binding_evidence()
    before_hash = hash(i)

    raw["acme"] = "http://evil.example/2023"
    raw["extra"] = ACME_NS

    assert i.prefix_bindings == {"acme": ACME_NS}
    assert "extra" not in i.prefix_bindings
    assert i.as_dict() == before_dict
    assert i.qname_binding_evidence() == before_ev
    assert hash(i) == before_hash
    # And the binding evidence still points at the real namespace.
    assert i.qname_binding_evidence()["effective_namespace"] == ACME_NS


def test_a_identity_still_equals_equal_content_dict_backed_identity():
    raw = {"acme": ACME_NS}
    a = ext_src(prefix_bindings=raw)
    b = ext_src(prefix_bindings={"acme": ACME_NS})
    assert a == b
    assert hash(a) == hash(b)
    raw["acme"] = "http://evil.example/2023"
    assert a == b  # mutating raw did not change a


# ===========================================================================
# B — mutate the original dict after an ACCEPTED decision
# ===========================================================================
def test_b_mutating_caller_dict_does_not_change_accepted_decision():
    raw = {"acme": ACME_NS}
    src = ext_src(prefix_bindings=raw)
    d = decide(src, ext_def(), [defn()], [ext_rule()])
    assert d.status is MappingStatus.ACCEPTED

    before_status = d.status
    before_source = d.as_dict()["source"]
    before_binding = d.as_dict()["binding_evidence"]
    before_fp = d.fingerprint()

    raw["acme"] = "http://evil.example/2023"

    assert d.status is before_status
    assert d.as_dict()["source"] == before_source
    assert d.as_dict()["binding_evidence"] == before_binding
    assert d.fingerprint() == before_fp
    assert d.binding_evidence()["qname_binding"]["effective_namespace"] == ACME_NS


# ===========================================================================
# C — mutate the original dict after a REFUSED decision
# ===========================================================================
def test_c_mutating_caller_dict_does_not_change_refusal_decision():
    raw = {"acme": ACME_NS_2022}  # binds the wrong URI -> refused
    src = ext_src(prefix_bindings=raw)
    d = decide(src, ext_def(), [defn()], [ext_rule()])
    assert d.status is MappingStatus.REFUSED
    assert "PREFIX_BINDING_CONFLICT" in codes(d)

    before_codes = codes(d)
    before_source = d.as_dict()["source"]
    before_binding = d.as_dict()["binding_evidence"]
    before_fp = d.fingerprint()

    raw["acme"] = ACME_NS  # try to "fix" it after the fact

    assert codes(d) == before_codes
    assert d.status is MappingStatus.REFUSED
    assert d.as_dict()["source"] == before_source
    assert d.as_dict()["binding_evidence"] == before_binding
    assert d.fingerprint() == before_fp


# ===========================================================================
# D — the internal mapping cannot be mutated directly
# ===========================================================================
def test_d_internal_bindings_are_read_only():
    i = ext_src()
    with pytest.raises(TypeError):
        i.prefix_bindings["acme"] = "http://evil.example/2023"  # type: ignore[index]
    with pytest.raises(AttributeError):
        i.prefix_bindings.update({"acme": "http://evil.example/2023"})  # type: ignore[attr-defined]
    # Dataclass itself is frozen too.
    with pytest.raises(Exception):
        i.prefix_bindings = {"acme": "http://evil.example/2023"}  # type: ignore[misc]
    assert i.prefix_bindings == {"acme": ACME_NS}


# ===========================================================================
# E — mutating as_dict() output cannot change the identity or a decision
# ===========================================================================
def test_e_mutating_as_dict_output_does_not_change_identity_or_decision():
    src = ext_src()
    d = decide(src, ext_def(), [defn()], [ext_rule()])
    assert d.status is MappingStatus.ACCEPTED

    ident_view = src.as_dict()
    ident_view["prefix_bindings"]["acme"] = "http://evil.example/2023"
    ident_view["qname"] = "us-gaap:Evil"

    dec_view = d.as_dict()
    dec_view["source"]["prefix_bindings"]["acme"] = "http://evil.example/2023"
    dec_view["binding_evidence"]["qname_binding"]["effective_namespace"] = "http://evil.example/2023"

    assert src.qname == "acme:TotalRevenue"
    assert src.prefix_bindings == {"acme": ACME_NS}
    assert d.status is MappingStatus.ACCEPTED
    assert d.binding_evidence()["qname_binding"]["effective_namespace"] == ACME_NS
    # as_dict output is JSON-serialisable.
    json.dumps(d.as_dict())


def test_e_as_dict_is_a_fresh_copy_each_call():
    i = ext_src()
    a = i.as_dict()
    b = i.as_dict()
    assert a == b
    assert a is not b
    assert a["prefix_bindings"] is not b["prefix_bindings"]


# ===========================================================================
# F — malformed bindings fail closed, never raise
# ===========================================================================
@pytest.mark.parametrize("bad", [
    ["acme", ACME_NS],                 # list, not a mapping
    "acme",                            # bare string
    123,                               # scalar
    {"acme": 123},                     # non-string value
    {"acme": {"nested": ACME_NS}},     # nested mapping value
    {("acme",): ACME_NS},              # non-string key
    {"acme": ""},                      # blank value
    {"": ACME_NS},                     # blank key
    {"acme": "   "},                   # whitespace-only value
])
def test_f_malformed_bindings_fail_closed_without_raising(bad):
    # Construction must not raise.
    i = ext_src(prefix_bindings=bad)
    issue_values = {c.value for c in i.issues()}
    assert "PREFIX_BINDING_INVALID" in issue_values

    # A decision built on it is refused, not accepted, and never raises.
    d = decide(i, ext_def(), [defn()], [ext_rule()])
    assert d.status is MappingStatus.REFUSED
    assert "PREFIX_BINDING_INVALID" in codes(d)


def test_f_nested_mutable_value_never_reaches_storage():
    inner = {"uri": ACME_NS}
    i = ext_src(prefix_bindings={"acme": inner})
    # Invalid -> sentinel; nothing mutable retained.
    assert i.prefix_bindings is scr._INVALID_BINDINGS
    assert "PREFIX_BINDING_INVALID" in {c.value for c in i.issues()}
    # as_dict is still JSON-safe.
    json.dumps(i.as_dict())


def test_f_valid_bindings_are_deep_frozen_not_the_caller_dict():
    raw = {"acme": ACME_NS}
    i = ext_src(prefix_bindings=raw)
    assert i.prefix_bindings is not raw
    assert isinstance(i.prefix_bindings, type(scr.MappingProxyType({})))
    assert dict(i.prefix_bindings) == raw


# ===========================================================================
# FIX-R2 — QName binding evidence records the real source
# ===========================================================================
def test_r2_standard_prefix_records_registry_namespace_and_source():
    ev = ident().qname_binding_evidence()
    assert ev["qname_form"] == "prefix"
    assert ev["prefix"] == "us-gaap"
    assert ev["local_name"] == "Revenues"
    assert ev["binding_source"] == "standard_registry"
    assert ev["registry_namespace"] == USGAAP_NS
    assert ev["effective_namespace"] == USGAAP_NS
    assert "explicit_corroboration" not in ev


def test_r2_standard_prefix_explicit_corroboration_recorded_separately():
    ev = ident(prefix_bindings={"us-gaap": USGAAP_NS}).qname_binding_evidence()
    # Registry stays authoritative; the agreeing explicit binding is corroboration.
    assert ev["binding_source"] == "standard_registry"
    assert ev["registry_namespace"] == USGAAP_NS
    assert ev["explicit_corroboration"] == USGAAP_NS


def test_r2_standard_prefix_conflict_preserves_both_namespaces():
    conflicting = "http://evil.example/us-gaap/2023"
    i = ident(prefix_bindings={"us-gaap": conflicting})
    assert "PREFIX_BINDING_CONFLICT" in {c.value for c in i.issues()}
    ev = i.qname_binding_evidence()
    assert ev["binding_source"] == "standard_registry"
    assert ev["explicit_conflict"] == {
        "expected_registry_namespace": USGAAP_NS,
        "conflicting_explicit_namespace": conflicting,
    }


def test_r2_extension_prefix_records_explicit_binding_source():
    ev = ext_src().qname_binding_evidence()
    assert ev["qname_form"] == "prefix"
    assert ev["binding_source"] == "explicit_prefix_binding"
    assert ev["effective_namespace"] == ACME_NS
    assert ev["registry_namespace"] is None


def test_r2_extension_prefix_missing_binding_manufactures_nothing():
    ev = ext_src(prefix_bindings=None).qname_binding_evidence()
    assert ev["binding_source"] is None
    assert ev["effective_namespace"] is None
    assert ev["registry_namespace"] is None


def test_r2_expanded_qname_records_embedded_uri_as_source():
    ev = ident(qname=EXPANDED_GOOD).qname_binding_evidence()
    assert ev["qname_form"] == "expanded"
    assert ev["binding_source"] == "expanded_qname"
    assert ev["qname_namespace_uri"] == USGAAP_NS
    assert ev["effective_namespace"] == USGAAP_NS
    assert ev["prefix_binding"] is None


def test_r2_evidence_present_on_refusal_and_acceptance():
    ok = decide(ext_src(), ext_def(), [defn()], [ext_rule()])
    bad = decide(ext_src(prefix_bindings=None), ext_def(), [defn()], [ext_rule()])
    assert ok.binding_evidence()["qname_binding"]["binding_source"] == "explicit_prefix_binding"
    assert bad.binding_evidence()["qname_binding"]["binding_source"] is None
    assert bad.status is MappingStatus.REFUSED


def test_r2_evidence_does_not_reflect_post_validation_mutation():
    # Evidence must be derived from the frozen identity, not re-read from caller
    # data after validation.
    raw = {"acme": ACME_NS}
    i = ext_src(prefix_bindings=raw)
    d = decide(i, ext_def(), [defn()], [ext_rule()])
    raw["acme"] = "http://evil.example/2023"
    assert d.binding_evidence()["qname_binding"]["effective_namespace"] == ACME_NS
    assert d.binding_evidence()["qname_binding"]["binding_source"] == "explicit_prefix_binding"
