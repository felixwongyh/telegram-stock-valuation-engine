"""T18-A03-M3-FIX7 — mutation tests for the FIX-T guards (patch-based).

Each test disables exactly one *production* guard and asserts the defect the guard
prevents becomes observable. Companion real source-level mutation verification
(edit the real module, watch the test fail, restore byte-identically) is documented
separately in the audit report; the two are not conflated.

FIX-T is defence-in-depth: a malformed ``taxonomy_version`` is caught first by the
``ConceptDefinition.__post_init__`` snapshot, then by the strict type checks in the
comparison helpers. To show each *downstream* guard is independently load-bearing,
these tests bypass the upstream snapshot (patch ``__post_init__`` to a no-op) so the
raw malformed value reaches the specific helper under test.
"""
from __future__ import annotations

from unittest.mock import patch

import data.sec_concept_resolver as scr
from data.sec_concept_resolver import ConceptDefinition, MappingRule

SHA = "a" * 64
USGAAP_NS = "http://fasb.org/us-gaap/2023"
ACME_NS = "http://acme.example/2023"


def raw_def(**kw) -> ConceptDefinition:
    """A definition with the version snapshot bypassed (raw malformed value kept)."""
    base = dict(qname="us-gaap:Revenues", namespace=USGAAP_NS, taxonomy="us-gaap",
                taxonomy_version="2023", period_type="duration", balance="credit",
                data_type="monetaryItemType", unit="USD")
    base.update(kw)
    with patch.object(ConceptDefinition, "__post_init__", lambda self: None):
        return ConceptDefinition(**base)


# ===========================================================================
# FIX-T — ConceptDefinition version snapshot (the primary guard)
# ===========================================================================
def test_t_definition_version_snapshot_guard_is_load_bearing():
    # MUTATE: skip the snapshot -> a list is retained by reference and never
    # refused by issues() (it is not the _INVALID sentinel).
    with patch.object(ConceptDefinition, "__post_init__", lambda self: None):
        leaked = ConceptDefinition(
            qname="us-gaap:Revenues", namespace=USGAAP_NS, taxonomy="us-gaap",
            taxonomy_version=["2023"], period_type="duration", balance="credit",
            data_type="monetaryItemType", unit="USD")
        assert leaked.taxonomy_version == ["2023"]
        assert "CONCEPT_DEFINITION_INVALID" not in {c.value for c in leaked.issues()}
    # With the real guard, the same input is refused.
    assert "CONCEPT_DEFINITION_INVALID" in {
        c.value for c in ConceptDefinition(
            qname="us-gaap:Revenues", namespace=USGAAP_NS, taxonomy="us-gaap",
            taxonomy_version=["2023"], period_type="duration", balance="credit",
            data_type="monetaryItemType", unit="USD").issues()}


# ===========================================================================
# FIX-T — strict type check in _namespace_version_binding
# ===========================================================================
def test_t_namespace_version_binding_type_guard_is_load_bearing():
    # Real guard: an int 2023 is malformed (not a string), refused.
    real = scr._namespace_version_binding(
        USGAAP_NS, 2023,
        malformed_code=scr.ConceptReasonCode.CONCEPT_DEFINITION_INVALID)
    assert scr.ConceptReasonCode.CONCEPT_DEFINITION_INVALID in real

    # MUTATE: restore the old str()-coercion behavior -> int 2023 matches /2023.
    # Capture the original before patching so the wrapper does not recurse.
    orig = scr._namespace_version_binding

    def coerced(namespace, declared_version, *, require_declared=False, malformed_code=None):
        return orig(
            namespace,
            str(declared_version) if declared_version is not None else None,
            require_declared=require_declared)

    with patch.object(scr, "_namespace_version_binding", coerced):
        mutated = scr._namespace_version_binding(
            USGAAP_NS, 2023,
            malformed_code=scr.ConceptReasonCode.CONCEPT_DEFINITION_INVALID)
        assert mutated == [], "FIX-T namespace version type guard is dead"


# ===========================================================================
# FIX-T — exact (non-coerced) equality in _compare_fields
# ===========================================================================
def test_t_compare_fields_equality_guard_is_load_bearing():
    src, tgt = raw_def(taxonomy_version=2023), raw_def(taxonomy_version=2023)

    # Real guard: raw int versions on both sides are refused as malformed.
    codes_real, status_real, _, _ = scr._compare_fields(src, tgt, require_version=True)
    assert scr.ConceptReasonCode.CONCEPT_DEFINITION_INVALID in codes_real
    assert status_real["taxonomy_version"] == "src=invalid,tgt=invalid"

    # MUTATE: stringify both versions before the comparison -> int 2023 "equals"
    # int 2023 and no malformed/mismatch code is raised. Capture the original
    # before patching so the wrapper does not recurse.
    orig = scr._compare_fields

    def stringified(a, b, *, require_version=True):
        a2 = raw_def(**{**a.__dict__, "taxonomy_version":
                        None if a.taxonomy_version is None else str(a.taxonomy_version)})
        b2 = raw_def(**{**b.__dict__, "taxonomy_version":
                        None if b.taxonomy_version is None else str(b.taxonomy_version)})
        return orig(a2, b2, require_version=require_version)

    with patch.object(scr, "_compare_fields", stringified):
        codes_mut, _, _, _ = scr._compare_fields(src, tgt, require_version=True)
        assert scr.ConceptReasonCode.CONCEPT_DEFINITION_INVALID not in codes_mut, (
            "FIX-T compare-fields exact-equality guard is dead")


# ===========================================================================
# FIX-T — malformed target version is never licensed (extension path)
# ===========================================================================
def test_t_extension_target_version_licensed_guard_is_load_bearing():
    rule = MappingRule(rule_id="ext", version="1", source_qname="acme:TotalRevenue",
                       target_qname="us-gaap:Revenues", taxonomy="acme",
                       taxonomy_version=None, target_taxonomy_version="2023",
                       source_namespace=ACME_NS, source_version_independent=True,
                       rationale="issuer")
    tgt_bad = raw_def(taxonomy_version=["2023"])

    # Real guard: a malformed (list) target version is not licensed.
    assert scr._extension_target_version_licensed(
        [rule], "us-gaap:Revenues", tgt_bad) is False

    # MUTATE: manufacture a match regardless of the malformed target version.
    def coerced_licensed(matched_rules, target_qname, tgt_def):
        return any(r.target_qname == target_qname
                   and r.target_taxonomy_version == "2023"
                   for r in matched_rules)

    with patch.object(scr, "_extension_target_version_licensed", coerced_licensed):
        assert scr._extension_target_version_licensed(
            [rule], "us-gaap:Revenues", tgt_bad) is True, (
            "FIX-T target-version license guard is dead")
