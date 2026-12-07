"""T18-A03-M3-FIX7 — adversarial tests for finding T.

T: ``ConceptDefinition.taxonomy_version`` was not strictly runtime-type validated.
FIX6 fixed runtime-type coercion in ``ConceptIdentity``, but ``ConceptDefinition``
still coerced versions with ``str()`` in several comparisons
(``_namespace_version_binding``, ``_bind_source_identity``, ``_compare_fields``,
``_extension_target_version_licensed``, the target authorization path). A non-string
version (int ``2023``, float, bool, list, dict, object) therefore slipped through as
``EXACT``/``ACCEPTED``.

FIX7 snapshots ``ConceptDefinition.taxonomy_version`` to an exact ``str``/``None``
or the ``_INVALID`` sentinel at construction, refuses malformed values with
``CONCEPT_DEFINITION_INVALID``, and compares versions by exact string equality
(never ``str()``) in every source/target path.

Groups A-H below mirror the review request, testing source and target independently.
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
ACME_NS = "http://acme.example/2023"

#: The malformed version values required by the review request.
MALFORMED = [2023, 2023.0, True, ["2023"], {"v": "2023"}, object()]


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
                taxonomy_version="2023", rationale="documented mapping")
    base.update(kw)
    return MappingRule(**base)


def decide(si, sd, cands, rules):
    return resolve_concept(MappingEvidence(
        source_identity=si, source_definition=sd,
        target_candidates=tuple(cands), rules=tuple(rules)))


def codes(decision):
    return {c.value for c in decision.reason_codes}


def ext_ident(**kw) -> ConceptIdentity:
    base = dict(qname="acme:TotalRevenue", namespace=ACME_NS, taxonomy="acme",
                taxonomy_version=None, is_extension=True,
                source_evidence_id="e", source_sha256=SHA,
                prefix_bindings={"acme": ACME_NS})
    base.update(kw)
    return ConceptIdentity(**base)


def ext_defn(**kw) -> ConceptDefinition:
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


# ===========================================================================
# A — standard source definition: malformed versions refuse
# ===========================================================================
@pytest.mark.parametrize("bad", MALFORMED)
def test_a_standard_source_malformed_version_refuses(bad):
    d = decide(ident(), defn(taxonomy_version=bad), [defn()], [rule()])
    assert d.status is MappingStatus.REFUSED
    assert "CONCEPT_DEFINITION_INVALID" in codes(d)
    assert d.status not in (MappingStatus.ACCEPTED, MappingStatus.EXACT)


@pytest.mark.parametrize("bad", MALFORMED)
def test_a_concept_definition_snapshot_is_sentinel(bad):
    d = defn(taxonomy_version=bad)
    assert d.taxonomy_version is scr._INVALID
    assert "CONCEPT_DEFINITION_INVALID" in {c.value for c in d.issues()}


# ===========================================================================
# B — standard target definition: malformed versions never ACCEPTED/EXACT
# ===========================================================================
@pytest.mark.parametrize("bad", MALFORMED)
def test_b_standard_target_malformed_version_refuses(bad):
    d = decide(ident(), defn(), [defn(taxonomy_version=bad)], [rule()])
    assert d.status is MappingStatus.REFUSED
    assert "CONCEPT_DEFINITION_INVALID" in codes(d)
    assert d.status not in (MappingStatus.ACCEPTED, MappingStatus.EXACT)


@pytest.mark.parametrize("bad", MALFORMED)
def test_b_malformed_target_version_never_licensed(bad):
    # Even an extension target path must not license a malformed version.
    d = decide(ext_ident(), ext_defn(), [defn(taxonomy_version=bad)], [ext_rule()])
    assert d.status is MappingStatus.REFUSED
    assert d.status not in (MappingStatus.ACCEPTED, MappingStatus.EXACT)


# ===========================================================================
# C — source identity/definition binding: only exact valid string passes
# ===========================================================================
def test_c_identity_version_string_definition_int_refuses():
    d = decide(ident(taxonomy_version="2023"), defn(taxonomy_version=2023),
               [defn()], [rule()])
    assert d.status is MappingStatus.REFUSED
    assert "CONCEPT_DEFINITION_INVALID" in codes(d)


def test_c_identity_version_string_definition_string_accepts():
    d = decide(ident(taxonomy_version="2023"), defn(taxonomy_version="2023"),
               [defn()], [rule()])
    assert d.status is MappingStatus.EXACT


def test_c_identity_and_definition_valid_but_different_refuses():
    d = decide(ident(taxonomy_version="2023"), defn(taxonomy_version="2022"),
               [defn()], [rule()])
    assert d.status is MappingStatus.REFUSED
    assert "IDENTITY_DEFINITION_VERSION_MISMATCH" in codes(d)


# ===========================================================================
# D — namespace year binding: exact string equality only
# ===========================================================================
def test_d_namespace_year_declared_string_valid():
    d = decide(ident(), defn(taxonomy_version="2023"), [defn()], [rule()])
    assert d.status is MappingStatus.EXACT


def test_d_namespace_year_declared_int_invalid():
    d = decide(ident(), defn(taxonomy_version=2023), [defn()], [rule()])
    assert d.status is MappingStatus.REFUSED
    assert "CONCEPT_DEFINITION_INVALID" in codes(d)


def test_d_namespace_year_declared_string_mismatch_invalid():
    d = decide(ident(), defn(taxonomy_version="2022"), [defn()], [rule()])
    assert d.status is MappingStatus.REFUSED
    assert "NAMESPACE_VERSION_MISMATCH" in codes(d) or \
        "IDENTITY_DEFINITION_VERSION_MISMATCH" in codes(d)


# ===========================================================================
# E — source/target comparison: no stringification-based equality
# ===========================================================================
def test_e_malformed_source_version_refuses():
    d = decide(ident(), defn(taxonomy_version=[2023]), [defn()], [rule()])
    assert d.status is MappingStatus.REFUSED


def test_e_malformed_target_version_refuses():
    d = decide(ident(), defn(), [defn(taxonomy_version=[2023])], [rule()])
    assert d.status is MappingStatus.REFUSED


def test_e_int_source_and_int_target_do_not_compare_equal():
    # Both sides carry int 2023: naive str() coercion would make them "equal".
    d = decide(ident(), defn(taxonomy_version=2023),
               [defn(taxonomy_version=2023)], [rule()])
    assert d.status is MappingStatus.REFUSED
    assert d.status not in (MappingStatus.ACCEPTED, MappingStatus.EXACT)


def test_e_compare_fields_never_coerces():
    # Directly exercise _compare_fields with malformed versions on both sides.
    codes_, status, _, _ = scr._compare_fields(
        defn(taxonomy_version=2023), defn(taxonomy_version=2023),
        require_version=True)
    values = {c.value for c in codes_}
    assert "CONCEPT_DEFINITION_INVALID" in values
    assert status["taxonomy_version"] == "src=invalid,tgt=invalid"


# ===========================================================================
# F — extension mappings: preserve both scope kinds; independent axes
# ===========================================================================
def test_f_extension_version_independent_scope_preserved():
    d = decide(ext_ident(), ext_defn(), [defn()], [ext_rule()])
    assert d.status is MappingStatus.ACCEPTED


def test_f_extension_exact_version_scope_preserved():
    d = decide(ext_ident(taxonomy_version="2022"), ext_defn(taxonomy_version="2022"),
               [defn(taxonomy_version="2023")],
               [ext_rule(taxonomy_version="2022", source_version_independent=False,
                         target_taxonomy_version="2023")])
    assert d.status is MappingStatus.ACCEPTED


def test_f_extension_source_and_standard_target_versions_need_not_be_equal():
    # Source (extension) 2022, target (standard) 2023: distinct axes, accepted.
    d = decide(ext_ident(taxonomy_version="2022"), ext_defn(taxonomy_version="2022"),
               [defn(taxonomy_version="2023")],
               [ext_rule(taxonomy_version="2022", source_version_independent=False,
                         target_taxonomy_version="2023")])
    assert d.status is MappingStatus.ACCEPTED
    assert d.accepted


def test_f_malformed_extension_source_version_refuses():
    d = decide(ext_ident(taxonomy_version=2023), ext_defn(taxonomy_version=2023),
               [defn()], [ext_rule()])
    assert d.status is MappingStatus.REFUSED
    assert "CONCEPT_DEFINITION_INVALID" in codes(d)


# ===========================================================================
# G — evidence stability: mutate caller input after refusal
# ===========================================================================
@pytest.mark.parametrize("bad", [["2023"], {"v": "2023"}])
def test_g_refusal_evidence_stable_after_caller_mutation(bad):
    raw = bad
    d = decide(ident(), defn(taxonomy_version=raw), [defn()], [rule()])
    assert d.status is MappingStatus.REFUSED
    before = d.as_dict()
    before_fp = d.fingerprint()
    if isinstance(raw, list):
        raw.append("evil")
    else:
        raw["v"] = "evil"
    assert d.as_dict() == before
    assert d.fingerprint() == before_fp
    # The malformed list/dict must not leak into serialized evidence.
    assert "evil" not in json.dumps(d.as_dict())


def test_g_malformed_version_not_in_decision_evidence():
    d = decide(ident(), defn(taxonomy_version=["2023"]), [defn()], [rule()])
    dumped = json.dumps(d.as_dict())
    assert "['2023']" not in dumped


# ===========================================================================
# H — serialization never raises for malformed versions
# ===========================================================================
@pytest.mark.parametrize("bad", MALFORMED)
def test_h_definition_as_dict_json_safe(bad):
    json.dumps(defn(taxonomy_version=bad).as_dict())


@pytest.mark.parametrize("bad", MALFORMED)
def test_h_decision_as_dict_and_fingerprint_json_safe(bad):
    d = decide(ident(), defn(taxonomy_version=bad), [defn(taxonomy_version=bad)], [rule()])
    json.dumps(d.as_dict())
    assert isinstance(d.fingerprint(), str)


@pytest.mark.parametrize("bad", MALFORMED)
def test_h_malformed_version_serialises_to_null(bad):
    assert defn(taxonomy_version=bad).as_dict()["taxonomy_version"] is None
