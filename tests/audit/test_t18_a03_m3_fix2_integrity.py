"""T18-A03-M3-FIX2 — adversarial tests for findings FIX-G .. FIX-L.

Each test targets one independent-review finding about taxonomy and evidence
integrity in ``data/sec_concept_resolver.py``:

* FIX-G — target taxonomy identity is mandatory and namespace-consistent.
* FIX-H — a namespace's embedded year is bound to the declared version.
* FIX-I — M2 provenance taxonomy is bound to the caller's taxonomy.
* FIX-J — extension→standard rules must license the target taxonomy version.
* FIX-K — ambiguous decisions preserve complete, order-stable evidence.
* FIX-L — audit evidence is deeply immutable; serialization is independent.

These are ordinary adversarial tests (not mutation tests).
"""
from __future__ import annotations

import json

import pytest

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
USGAAP_NS_NOYEAR = "http://fasb.org/us-gaap"
USGAAP_NS_2022 = "http://fasb.org/us-gaap/2022"
ACME_NS = "http://acme.example/2023"


# ---------------------------------------------------------------------------
# Builders
# ---------------------------------------------------------------------------
def ident(**kw) -> ConceptIdentity:
    base = dict(
        qname="us-gaap:Revenues",
        namespace=USGAAP_NS,
        taxonomy="us-gaap",
        taxonomy_version="2023",
        source_evidence_id="e",
        source_sha256=SHA,
    )
    base.update(kw)
    return ConceptIdentity(**base)


def defn(**kw) -> ConceptDefinition:
    base = dict(
        qname="us-gaap:Revenues",
        namespace=USGAAP_NS,
        taxonomy="us-gaap",
        taxonomy_version="2023",
        period_type="duration",
        balance="credit",
        data_type="monetaryItemType",
        unit="USD",
    )
    base.update(kw)
    return ConceptDefinition(**base)


def rule(**kw) -> MappingRule:
    base = dict(
        rule_id="r",
        version="1",
        source_qname="us-gaap:Revenues",
        target_qname="us-gaap:Revenues",
        taxonomy="us-gaap",
        taxonomy_version="2023",
        rationale="documented",
    )
    base.update(kw)
    return MappingRule(**base)


def ext_rule(**kw) -> MappingRule:
    base = dict(
        rule_id="ext",
        version="1",
        source_qname="acme:TotalRevenue",
        target_qname="us-gaap:Revenues",
        taxonomy="acme",
        taxonomy_version=None,
        rationale="issuer maps per 10-K note",
        target_taxonomy_version="2023",
        source_namespace=ACME_NS,
        source_version_independent=True,
    )
    base.update(kw)
    return MappingRule(**base)


def decide(i, d, cands, rules):
    return resolve_concept(
        MappingEvidence(
            source_identity=i,
            source_definition=d,
            target_candidates=tuple(cands),
            rules=tuple(rules),
        )
    )


def codes(decision) -> set:
    return {c.value for c in decision.reason_codes}


# ===========================================================================
# FIX-G — target taxonomy identity
# ===========================================================================
def test_g_target_taxonomy_none_refused():
    d = decide(ident(), defn(), [defn(taxonomy=None)], [rule()])
    assert d.status is MappingStatus.REFUSED
    assert "TARGET_TAXONOMY_MISSING" in codes(d)


def test_g_target_taxonomy_empty_refused():
    d = decide(ident(), defn(), [defn(taxonomy="")], [rule()])
    assert d.status is MappingStatus.REFUSED
    assert "TARGET_TAXONOMY_MISSING" in codes(d)


def test_g_target_taxonomy_blank_whitespace_refused():
    d = decide(ident(), defn(), [defn(taxonomy="   ")], [rule()])
    assert d.status is MappingStatus.REFUSED
    assert "TARGET_TAXONOMY_MISSING" in codes(d)


def test_g_target_taxonomy_wrong_vs_namespace_refused():
    # Namespace is the us-gaap namespace but the definition claims ``srt``.
    d = decide(ident(), defn(), [defn(taxonomy="srt")], [rule()])
    assert d.status is MappingStatus.REFUSED
    assert "TARGET_TAXONOMY_MISMATCH" in codes(d)


def test_g_target_qname_prefix_inconsistent_refused():
    # QName prefix ``acme`` but taxonomy ``us-gaap`` in a us-gaap namespace.
    d = decide(ident(), defn(),
               [defn(qname="acme:Revenues", taxonomy="us-gaap")],
               [rule(target_qname="acme:Revenues")])
    assert d.status is MappingStatus.REFUSED
    assert "QNAME_TAXONOMY_INCONSISTENT" in codes(d)


def test_g_valid_matching_target_accepted():
    d = decide(ident(), defn(), [defn()], [rule()])
    assert d.status is MappingStatus.EXACT


# ===========================================================================
# FIX-H — namespace version bound to declared version
# ===========================================================================
def test_h_source_namespace_2023_definition_2022_refused():
    d = decide(ident(), defn(taxonomy_version="2022"),
               [defn(taxonomy_version="2022")], [rule()])
    assert d.status is MappingStatus.REFUSED
    # Both the identity/definition disagreement and the namespace binding fail.
    assert "NAMESPACE_VERSION_MISMATCH" in codes(d)


def test_h_source_namespace_2023_definition_2023_accepted():
    d = decide(ident(), defn(taxonomy_version="2023"),
               [defn(taxonomy_version="2023")], [rule()])
    assert d.status is MappingStatus.EXACT


def test_h_namespace_without_year_with_version_accepted():
    d = decide(ident(namespace=USGAAP_NS_NOYEAR, taxonomy_version="2023"),
               defn(namespace=USGAAP_NS_NOYEAR, taxonomy_version="2023"),
               [defn(namespace=USGAAP_NS_NOYEAR, taxonomy_version="2023")], [rule()])
    assert d.status is MappingStatus.EXACT


def test_h_namespace_with_year_missing_definition_version_refused():
    # Standard taxonomy, year-bearing namespace, no declared version anywhere.
    d = decide(ident(namespace=USGAAP_NS, taxonomy_version=None),
               defn(namespace=USGAAP_NS, taxonomy_version=None),
               [defn(namespace=USGAAP_NS, taxonomy_version=None)],
               [rule(taxonomy_version=None)])
    assert d.status is MappingStatus.REFUSED
    assert "NAMESPACE_VERSION_AMBIGUOUS" in codes(d) or \
        "TAXONOMY_VERSION_MISSING" in codes(d)


def test_h_target_definition_version_inconsistent_with_target_namespace_refused():
    # Source (2022) matches FIX-D, but the target namespace says 2023 while the
    # target definition declares 2022 — internally inconsistent, must refuse.
    tgt = defn(qname="us-gaap:SalesRevenueNet", namespace=USGAAP_NS,
               taxonomy_version="2022")
    d = decide(ident(namespace=USGAAP_NS_2022, taxonomy_version="2022"),
               defn(namespace=USGAAP_NS_2022, taxonomy_version="2022"),
               [tgt],
               [rule(taxonomy_version="2022", target_qname="us-gaap:SalesRevenueNet")])
    assert d.status is MappingStatus.REFUSED
    assert "NAMESPACE_VERSION_MISMATCH" in codes(d)


def test_h_source_definition_version_inconsistent_with_source_namespace_refused():
    # Identity and definition both claim 2022 but the namespace says 2023.
    d = decide(ident(taxonomy_version="2022"), defn(taxonomy_version="2022"),
               [defn(taxonomy_version="2022")], [rule(taxonomy_version="2022")])
    assert d.status is MappingStatus.REFUSED
    assert "NAMESPACE_VERSION_MISMATCH" in codes(d)


# ===========================================================================
# FIX-I — M2 provenance taxonomy binding
# ===========================================================================
def _obs(*, prov_taxonomy="__missing__", concept="Revenues"):
    from datetime import date, datetime, timezone

    from data.filing_facts import FilingFactObservation, SecProvenance

    kw = dict(
        cik="0000320193", accession_number="0000320193-23-000106", form="10-K",
        filed=date(2023, 11, 3), period_end=date(2023, 9, 30), concept=concept,
        unit="USD", source_evidence_id="e", source_sha256=SHA,
    )
    if prov_taxonomy != "__missing__":
        kw["taxonomy"] = prov_taxonomy
    prov = SecProvenance(**kw)
    return FilingFactObservation(
        provenance=prov, value=1.0,
        availability=datetime(2023, 11, 4, 4, tzinfo=timezone.utc))


def test_i_matching_provenance_taxonomy_accepted():
    obj, out = concept_identity_from_observation(
        _obs(prov_taxonomy="us-gaap"), taxonomy="us-gaap", namespace=USGAAP_NS,
        taxonomy_version="2023")
    assert obj is not None and out == ()
    assert obj.taxonomy == "us-gaap"


def test_i_conflicting_provenance_taxonomy_refused():
    obj, out = concept_identity_from_observation(
        _obs(prov_taxonomy="srt"), taxonomy="us-gaap", namespace=USGAAP_NS,
        taxonomy_version="2023")
    assert obj is None
    assert "PROVENANCE_TAXONOMY_MISMATCH" in out


def test_i_empty_provenance_taxonomy_refused():
    obj, out = concept_identity_from_observation(
        _obs(prov_taxonomy=""), taxonomy="us-gaap", namespace=USGAAP_NS,
        taxonomy_version="2023")
    assert obj is None
    assert "PROVENANCE_TAXONOMY_MISMATCH" in out


@pytest.mark.parametrize("bad", [123, 1.5, ["us-gaap"], {"t": "us-gaap"}])
def test_i_malformed_provenance_taxonomy_type_refused(bad):
    obj, out = concept_identity_from_observation(
        _obs(prov_taxonomy=bad), taxonomy="us-gaap", namespace=USGAAP_NS,
        taxonomy_version="2023")
    assert obj is None
    assert "PROVENANCE_TAXONOMY_MISMATCH" in out


def test_i_missing_provenance_taxonomy_accepted_from_caller():
    # Documented: a missing M2 taxonomy is accepted because the caller supplies
    # it and it is independently validated against the namespace.
    obj, out = concept_identity_from_observation(
        _obs(), taxonomy="us-gaap", namespace=USGAAP_NS, taxonomy_version="2023")
    assert obj is not None and out == ()
    assert obj.taxonomy == "us-gaap"


def test_i_prefixed_concept_inconsistent_with_taxonomy_refused():
    obj, out = concept_identity_from_observation(
        _obs(prov_taxonomy="us-gaap", concept="acme:Revenues"),
        taxonomy="us-gaap", namespace=USGAAP_NS, taxonomy_version="2023")
    assert obj is None
    assert "QNAME_TAXONOMY_INCONSISTENT" in out


# ===========================================================================
# FIX-J — extension rule + target version policy
# ===========================================================================
def _ext_src():
    src = ident(qname="acme:TotalRevenue", namespace=ACME_NS, taxonomy="acme",
                taxonomy_version=None, is_extension=True,
                prefix_bindings={"acme": ACME_NS})
    src_def = defn(qname="acme:TotalRevenue", namespace=ACME_NS, taxonomy="acme",
                   taxonomy_version=None)
    return src, src_def


def test_j_extension_missing_target_version_refused():
    src, src_def = _ext_src()
    d = decide(src, src_def, [defn()], [ext_rule(target_taxonomy_version=None)])
    assert d.status is MappingStatus.REFUSED
    assert "RULE_TARGET_VERSION_UNSCOPED" in codes(d)


def test_j_extension_wrong_target_version_refused():
    src, src_def = _ext_src()
    d = decide(src, src_def, [defn()], [ext_rule(target_taxonomy_version="2022")])
    assert d.status is MappingStatus.REFUSED
    assert "RULE_TARGET_VERSION_UNSCOPED" in codes(d)


def test_j_extension_target_namespace_version_mismatch_refused():
    src, src_def = _ext_src()
    # Target namespace says 2023 but the definition declares 2022.
    tgt = defn(namespace=USGAAP_NS, taxonomy_version="2022")
    d = decide(src, src_def, [tgt], [ext_rule(target_taxonomy_version="2022")])
    assert d.status is MappingStatus.REFUSED
    assert "NAMESPACE_VERSION_MISMATCH" in codes(d)


def test_j_extension_rule_not_authorizing_target_version_refused():
    src, src_def = _ext_src()
    # Rule licenses 2024; the target definition/namespace is 2023.
    d = decide(src, src_def, [defn()], [ext_rule(target_taxonomy_version="2024")])
    assert d.status is MappingStatus.REFUSED
    assert "RULE_TARGET_VERSION_UNSCOPED" in codes(d)


def test_j_extension_conflicting_target_version_rules_refused():
    src, src_def = _ext_src()
    r1 = ext_rule(target_taxonomy_version="2023")
    r2 = ext_rule(target_taxonomy_version="2024")
    d = decide(src, src_def, [defn()], [r1, r2])
    assert d.status is MappingStatus.REFUSED
    assert "CONFLICTING_MAPPING_EVIDENCE" in codes(d)


def test_j_valid_explicitly_scoped_extension_mapping_accepted():
    src, src_def = _ext_src()
    d = decide(src, src_def, [defn()], [ext_rule(target_taxonomy_version="2023")])
    assert d.status is MappingStatus.ACCEPTED
    assert d.accepted
    # The recorded rule names the version it licensed.
    assert d.as_dict()["rule"]["target_taxonomy_version"] == "2023"


# ===========================================================================
# FIX-K — complete ambiguity evidence
# ===========================================================================
def _ambiguous_decision():
    a = defn()
    b = defn(qname="us-gaap:SalesRevenueNet")
    r1 = rule(rule_id="r1")
    r2 = rule(rule_id="r2", target_qname="us-gaap:SalesRevenueNet")
    return decide(ident(), defn(), [a, b], [r1, r2])


def test_k_ambiguity_retains_all_candidate_qnames():
    d = _ambiguous_decision()
    assert d.status is MappingStatus.AMBIGUOUS
    assert set(d.candidate_qnames) == {"us-gaap:Revenues", "us-gaap:SalesRevenueNet"}


def test_k_ambiguity_retains_all_candidate_definitions():
    d = _ambiguous_decision()
    payload = d.as_dict()
    assert len(payload["candidate_definitions"]) == 2
    names = {c["qname"] for c in payload["candidate_definitions"]}
    assert names == {"us-gaap:Revenues", "us-gaap:SalesRevenueNet"}


def test_k_ambiguity_retains_all_licensing_rules():
    d = _ambiguous_decision()
    ids = {r["rule_id"] for r in d.as_dict()["licensing_rules"]}
    assert ids == {"r1", "r2"}


def test_k_ambiguity_is_never_accepted():
    d = _ambiguous_decision()
    assert not d.accepted
    assert d.refused
    assert d.as_dict()["status"] == "ambiguous"


def test_k_candidate_ordering_does_not_change_canonical_output():
    a = defn()
    b = defn(qname="us-gaap:SalesRevenueNet")
    r1 = rule(rule_id="r1")
    r2 = rule(rule_id="r2", target_qname="us-gaap:SalesRevenueNet")
    d1 = decide(ident(), defn(), [a, b], [r1, r2])
    d2 = decide(ident(), defn(), [b, a], [r2, r1])
    assert d1.status is d2.status is MappingStatus.AMBIGUOUS
    assert d1.as_dict() == d2.as_dict()
    assert d1.canonical_hash() == d2.canonical_hash()


def test_k_conflicting_candidate_evidence_remains_visible():
    # Two candidates with different units — both definitions stay in the record.
    a = defn(unit="USD")
    b = defn(qname="us-gaap:SalesRevenueNet", unit="shares")
    r1 = rule(rule_id="r1")
    r2 = rule(rule_id="r2", target_qname="us-gaap:SalesRevenueNet")
    d = decide(ident(), defn(), [a, b], [r1, r2])
    units = {c["qname"]: c["unit"] for c in d.as_dict()["candidate_definitions"]}
    assert units["us-gaap:Revenues"] == "USD"
    assert units["us-gaap:SalesRevenueNet"] == "shares"


def test_k_ambiguity_serializes_json_safely():
    d = _ambiguous_decision()
    json.dumps(d.as_dict())  # must not raise


# ===========================================================================
# FIX-L — deep immutability of audit evidence
# ===========================================================================
def test_l_cannot_mutate_source_definition_evidence():
    d = decide(ident(), defn(), [defn()], [rule()])
    with pytest.raises(TypeError):
        d.source_definition["unit"] = "XXX"


def test_l_cannot_mutate_target_definition_evidence():
    d = decide(ident(), defn(), [defn()], [rule()])
    with pytest.raises(TypeError):
        d.target_definition["unit"] = "XXX"


def test_l_cannot_mutate_rule_evidence():
    d = decide(ident(), defn(), [defn()], [rule()])
    with pytest.raises(TypeError):
        d.rule["rule_id"] = "forged"


def test_l_cannot_mutate_nested_dimensions_list():
    dims = (("us-gaap:Axis", "acme:Member"),)
    d = decide(ident(), defn(dimensions=dims), [defn(dimensions=dims)], [rule()])
    with pytest.raises(TypeError):
        d.source_definition["dimensions"][0] = ["x", "y"]


def test_l_cannot_mutate_ambiguity_candidate_definitions():
    d = _ambiguous_decision()
    with pytest.raises(TypeError):
        d.candidate_definitions[0]["unit"] = "XXX"


def test_l_serialization_returns_independent_copy():
    d = decide(ident(), defn(), [defn()], [rule()])
    a = d.as_dict()
    a["source_definition"]["unit"] = "XXX"
    b = d.as_dict()
    assert b["source_definition"]["unit"] == "USD"


def test_l_mutating_returned_dict_does_not_change_stored_decision():
    d = decide(ident(), defn(), [defn()], [rule()])
    before = d.canonical_hash()
    payload = d.as_dict()
    payload["rule"]["rule_id"] = "forged"
    payload["target_definition"]["unit"] = "EUR"
    assert d.canonical_hash() == before


def test_l_fingerprint_stable_after_attempted_mutations():
    d = decide(ident(), defn(), [defn()], [rule()])
    h = d.fingerprint()
    for target in (d.source_definition, d.target_definition, d.rule):
        try:
            target["x"] = "y"
        except TypeError:
            pass
    try:
        d.as_dict()["source_definition"]["unit"] = "XXX"
    except TypeError:
        pass
    assert d.fingerprint() == h


def test_l_no_unserializable_objects_in_serialization():
    d = decide(ident(), defn(), [defn()], [rule()])
    json.dumps(d.as_dict())  # MappingProxyType must be thawed to plain dicts
