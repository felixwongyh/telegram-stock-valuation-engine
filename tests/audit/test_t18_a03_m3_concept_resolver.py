"""T18-A03-M3 — SEC concept resolver tests (fail-closed, deterministic, offline).

These tests enforce the properties M3 exists to guarantee:

1. A mapping is only accepted when a *versioned rule* licenses exactly one
   target and every structural attribute (period type, unit, dimensions,
   balance, data type, taxonomy version, namespace) agrees.
2. Name/label similarity and value closeness never establish a mapping; they are
   at most hints.
3. Extension concepts are never auto-promoted to standard concepts.
4. Ambiguity and conflicting evidence are refused, never resolved by picking the
   first candidate or by input order.
5. Missing/malformed evidence fails closed with a specific reason code.
6. Results are deterministic — independent of candidate/dict ordering.
"""
from __future__ import annotations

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
        source_evidence_id="sec:companyfacts:0000320193",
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
        rule_id="r-revenues",
        version="1.0.0",
        source_qname="us-gaap:Revenues",
        target_qname="us-gaap:Revenues",
        taxonomy="us-gaap",
        taxonomy_version="2023",
    )
    base.update(kw)
    return MappingRule(**base)


def decide(source_ident, source_def, candidates, rules):
    return resolve_concept(
        MappingEvidence(
            source_identity=source_ident,
            source_definition=source_def,
            target_candidates=tuple(candidates),
            rules=tuple(rules),
        )
    )


def codes(decision) -> set:
    return {c.value for c in decision.reason_codes}


# ===========================================================================
# A. Positive controls
# ===========================================================================
def test_exact_standard_match_is_accepted_exact():
    d = decide(ident(), defn(), [defn()], [rule()])
    assert d.status is MappingStatus.EXACT
    assert d.accepted
    assert d.target_qname == "us-gaap:Revenues"
    assert d.rule_id == "r-revenues"
    assert d.rule_version == "1.0.0"
    assert not d.reason_codes


def test_supported_mapping_to_different_standard_qname_is_accepted():
    # A rule maps an older concept to a newer one, structurally identical.
    src = ident(qname="us-gaap:SalesRevenueNet")
    src_def = defn(qname="us-gaap:SalesRevenueNet")
    tgt_def = defn(qname="us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax")
    r = rule(source_qname="us-gaap:SalesRevenueNet",
             target_qname="us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax")
    d = decide(src, src_def, [tgt_def], [r])
    assert d.status is MappingStatus.ACCEPTED
    assert d.target_qname == "us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax"


def test_extension_mapping_with_rationale_is_accepted():
    src = ident(qname="acme:TotalRevenue", namespace=ACME_NS, taxonomy="acme", taxonomy_version=None, is_extension=True, prefix_bindings={"acme": ACME_NS})
    src_def = defn(qname="acme:TotalRevenue", namespace=ACME_NS, taxonomy="acme", taxonomy_version=None)
    tgt_def = defn()  # us-gaap:Revenues, standard namespace
    r = rule(rule_id="ext-1", source_qname="acme:TotalRevenue",
             target_qname="us-gaap:Revenues", taxonomy="acme",
             taxonomy_version=None, target_taxonomy_version="2023",
             source_namespace=ACME_NS, source_version_independent=True,
             rationale="issuer maps TotalRevenue to us-gaap:Revenues per 10-K note")
    d = decide(src, src_def, [tgt_def], [r])
    assert d.status is MappingStatus.ACCEPTED
    assert d.accepted


def test_dimensioned_match_with_equal_signature_is_accepted():
    dims = (("us-gaap:StatementBusinessSegmentsAxis", "acme:CloudSegmentMember"),)
    d = decide(ident(), defn(dimensions=dims), [defn(dimensions=dims)], [rule()])
    assert d.status is MappingStatus.EXACT


# ===========================================================================
# B. Semantic mismatch — none may produce a valid mapping
# ===========================================================================
def test_period_type_mismatch_refused():
    d = decide(ident(), defn(period_type="duration"), [defn(period_type="instant")], [rule()])
    assert d.status is MappingStatus.REFUSED
    assert "PERIOD_TYPE_MISMATCH" in codes(d)


def test_unit_incompatible_refused():
    d = decide(ident(), defn(unit="USD"), [defn(unit="shares")], [rule()])
    assert d.status is MappingStatus.REFUSED
    assert "UNIT_INCOMPATIBLE" in codes(d)


def test_dimension_mismatch_refused():
    dims = (("us-gaap:StatementBusinessSegmentsAxis", "acme:CloudMember"),)
    d = decide(ident(), defn(dimensions=dims), [defn()], [rule()])
    assert d.status is MappingStatus.REFUSED
    assert "DIMENSION_MISMATCH" in codes(d)


def test_balance_attribute_conflict_refused():
    d = decide(ident(), defn(balance="debit"), [defn(balance="credit")], [rule()])
    assert d.status is MappingStatus.REFUSED
    assert "BALANCE_ATTRIBUTE_CONFLICT" in codes(d)


def test_data_type_incompatible_refused():
    d = decide(ident(), defn(data_type="monetaryItemType"),
               [defn(data_type="sharesItemType")], [rule()])
    assert d.status is MappingStatus.REFUSED
    assert "DATA_TYPE_INCOMPATIBLE" in codes(d)


def test_taxonomy_version_mismatch_refused():
    d = decide(ident(taxonomy_version="2023"), defn(taxonomy_version="2023"),
               [defn(taxonomy_version="2024")], [rule()])
    assert d.status is MappingStatus.REFUSED
    assert "TAXONOMY_VERSION_MISMATCH" in codes(d)


def test_same_qname_different_namespace_refused():
    d = decide(ident(), defn(), [defn(namespace="http://fasb.org/us-gaap/2019")], [rule()])
    assert d.status is MappingStatus.REFUSED
    assert "NAMESPACE_INVALID" in codes(d)


def test_target_in_extension_namespace_refused():
    src = ident(qname="us-gaap:SalesRevenueNet")
    src_def = defn(qname="us-gaap:SalesRevenueNet")
    tgt = defn(qname="acme:Rev", namespace=ACME_NS)
    r = rule(source_qname="us-gaap:SalesRevenueNet", target_qname="acme:Rev")
    d = decide(src, src_def, [tgt], [r])
    assert d.status is MappingStatus.REFUSED
    assert "EXTENSION_TO_STANDARD_UNPROVEN" in codes(d)


def test_extension_without_rule_is_refused():
    src = ident(qname="acme:TotalRevenue", namespace=ACME_NS, taxonomy="acme", taxonomy_version=None, is_extension=True, prefix_bindings={"acme": ACME_NS})
    src_def = defn(qname="acme:TotalRevenue", namespace=ACME_NS, taxonomy="acme", taxonomy_version=None)
    d = decide(src, src_def, [defn()], [])
    assert d.status is MappingStatus.REFUSED
    assert "EXTENSION_MAPPING_UNSUPPORTED" in codes(d)


def test_extension_rule_without_rationale_refused():
    src = ident(qname="acme:TotalRevenue", namespace=ACME_NS, taxonomy="acme", taxonomy_version=None, is_extension=True, prefix_bindings={"acme": ACME_NS})
    src_def = defn(qname="acme:TotalRevenue", namespace=ACME_NS, taxonomy="acme", taxonomy_version=None)
    r = rule(rule_id="ext-2", source_qname="acme:TotalRevenue",
             target_qname="us-gaap:Revenues", taxonomy="acme",
             taxonomy_version=None, target_taxonomy_version="2023",
             source_namespace=ACME_NS, source_version_independent=True, rationale="")
    d = decide(src, src_def, [defn()], [r])
    assert d.status is MappingStatus.REFUSED
    assert "EXTENSION_TO_STANDARD_UNPROVEN" in codes(d)


def test_name_similarity_alone_never_maps():
    """Two similarly-named concepts with no rule must not map."""
    src = ident(qname="us-gaap:Revenues")
    src_def = defn()
    # A candidate with a near-identical label but no licensing rule.
    cand = defn(qname="us-gaap:RevenuesNetOfTax", documentation="Total revenues")
    d = decide(src, src_def, [cand], [])
    assert d.status is MappingStatus.REFUSED
    assert not d.accepted


# ===========================================================================
# C. Missing / malformed evidence — all fail closed
# ===========================================================================
def test_missing_taxonomy_identity_refused():
    d = decide(ident(taxonomy=""), defn(), [defn()], [rule()])
    assert d.status is MappingStatus.REFUSED
    assert "TAXONOMY_IDENTITY_MISSING" in codes(d)


def test_missing_concept_definition_refused():
    d = decide(ident(), None, [defn()], [rule()])
    assert d.status is MappingStatus.REFUSED
    assert "CONCEPT_DEFINITION_MISSING" in codes(d)


def test_missing_period_type_refused():
    d = decide(ident(), defn(period_type=None), [defn()], [rule()])
    assert d.status is MappingStatus.REFUSED
    assert "PERIOD_TYPE_MISSING" in codes(d)


def test_malformed_qname_refused():
    d = decide(ident(qname="Revenues"), defn(), [defn()], [rule()])
    assert d.status is MappingStatus.REFUSED
    assert "CONCEPT_QNAME_MALFORMED" in codes(d)


def test_empty_namespace_refused():
    d = decide(ident(namespace=""), defn(), [defn()], [rule()])
    assert d.status is MappingStatus.REFUSED
    assert "NAMESPACE_INVALID" in codes(d)


def test_prefix_as_namespace_refused():
    # A bare prefix is not a namespace URI.
    d = decide(ident(namespace="us-gaap"), defn(), [defn()], [rule()])
    assert d.status is MappingStatus.REFUSED
    assert "NAMESPACE_INVALID" in codes(d)


def test_namespace_without_scheme_refused():
    """A namespace lacking a URI scheme is malformed and must be refused.

    This isolates the namespace-URI-validity guard: the value carries a standard
    marker but no scheme separator, so if the ':' requirement is dropped it would
    otherwise be accepted as a standard namespace.
    """
    bad = "fasb.org/us-gaap/2023"
    d = decide(ident(namespace=bad), defn(namespace=bad), [defn(namespace=bad)], [rule()])
    assert d.status is MappingStatus.REFUSED
    assert "NAMESPACE_INVALID" in codes(d)


@pytest.mark.parametrize("bad_type", [None, 42, 3.14, ["us-gaap:Revenues"], {"a": 1}])
def test_illegal_runtime_type_qname_refused(bad_type):
    d = decide(ident(qname=bad_type), defn(), [defn()], [rule()])
    assert d.status is MappingStatus.REFUSED
    assert "CONCEPT_QNAME_MALFORMED" in codes(d)


def test_incomplete_mapping_rule_refused():
    d = decide(ident(), defn(), [defn()], [rule(rule_id="")])
    assert d.status is MappingStatus.REFUSED
    assert "MAPPING_RULE_INVALID" in codes(d)


def test_missing_rule_version_refused():
    d = decide(ident(), defn(), [defn()], [rule(version="")])
    assert d.status is MappingStatus.REFUSED
    assert "MAPPING_RULE_VERSION_MISSING" in codes(d)


def test_forged_provenance_bad_sha_refused():
    d = decide(ident(source_sha256="not-a-sha"), defn(), [defn()], [rule()])
    assert d.status is MappingStatus.REFUSED
    assert "MAPPING_PROVENANCE_INVALID" in codes(d)


def test_missing_provenance_refused():
    d = decide(ident(source_evidence_id=""), defn(), [defn()], [rule()])
    assert d.status is MappingStatus.REFUSED
    assert "MAPPING_PROVENANCE_INVALID" in codes(d)


def test_empty_evidence_refused():
    d = decide(ident(), defn(), [], [])
    assert d.status is MappingStatus.REFUSED
    assert "EVIDENCE_EMPTY" in codes(d)


def test_malformed_dimension_container_refused():
    d = decide(ident(), defn(dimensions=[("a:b", "c:d")]), [defn()], [rule()])
    assert d.status is MappingStatus.REFUSED
    assert "DIMENSION_MISMATCH" in codes(d)


def test_non_definition_source_refused():
    d = decide(ident(), "not-a-definition", [defn()], [rule()])
    assert d.status is MappingStatus.REFUSED
    assert "CONCEPT_DEFINITION_INVALID" in codes(d)


# ===========================================================================
# D. Ambiguity / conflicts
# ===========================================================================
def test_multiple_licensed_targets_ambiguous():
    a = defn()
    b = defn(qname="us-gaap:SalesRevenueNet")
    d = decide(ident(), defn(), [a, b],
               [rule(rule_id="r1"), rule(rule_id="r2", target_qname="us-gaap:SalesRevenueNet")])
    assert d.status is MappingStatus.AMBIGUOUS
    assert not d.accepted
    assert "MULTIPLE_CANDIDATES" in codes(d)
    assert "AMBIGUOUS_MAPPING" in codes(d)


def test_ambiguous_result_does_not_depend_on_candidate_order():
    a = defn()
    b = defn(qname="us-gaap:SalesRevenueNet")
    r1 = rule(rule_id="r1")
    r2 = rule(rule_id="r2", target_qname="us-gaap:SalesRevenueNet")
    d1 = decide(ident(), defn(), [a, b], [r1, r2])
    d2 = decide(ident(), defn(), [b, a], [r2, r1])
    assert d1.status is MappingStatus.AMBIGUOUS and d2.status is MappingStatus.AMBIGUOUS
    assert d1.canonical_hash() == d2.canonical_hash()


def test_conflicting_rule_versions_refused():
    d = decide(ident(), defn(), [defn()], [rule(version="1.0.0"), rule(version="2.0.0")])
    assert d.status is MappingStatus.REFUSED
    assert "CONFLICTING_MAPPING_EVIDENCE" in codes(d)


def test_conflicting_duplicate_candidate_definitions_refused():
    a = defn()
    b = defn(unit="shares")  # same qname, different structure
    d = decide(ident(), defn(), [a, b], [rule()])
    assert d.status is MappingStatus.REFUSED
    assert "CONFLICTING_MAPPING_EVIDENCE" in codes(d)


def test_licensed_target_without_definition_refused():
    r = rule(target_qname="us-gaap:Revenues")
    d = decide(ident(), defn(), [], [r])
    assert d.status is MappingStatus.REFUSED
    assert "CONCEPT_DEFINITION_MISSING" in codes(d)


def test_candidates_without_rule_refused():
    d = decide(ident(), defn(), [defn()], [])
    assert d.status is MappingStatus.REFUSED
    assert "MAPPING_RULE_INVALID" in codes(d)


def test_rule_for_other_concept_is_unknown():
    r = rule(source_qname="us-gaap:SalesRevenueNet")
    d = decide(ident(), defn(), [defn()], [r])
    assert d.status is MappingStatus.REFUSED
    assert "UNKNOWN_CONCEPT" in codes(d)


# ===========================================================================
# E. Determinism
# ===========================================================================
def test_same_input_same_result_and_hash():
    d1 = decide(ident(), defn(), [defn()], [rule()])
    d2 = decide(ident(), defn(), [defn()], [rule()])
    assert d1.canonical_hash() == d2.canonical_hash()
    assert d1.as_dict() == d2.as_dict()


def test_candidate_order_does_not_change_accepted_result():
    a = defn()
    b = defn(qname="us-gaap:OtherConcept", unit="shares")
    d1 = decide(ident(), defn(), [a, b], [rule()])
    d2 = decide(ident(), defn(), [b, a], [rule()])
    assert d1.status is d2.status is MappingStatus.EXACT
    assert d1.canonical_hash() == d2.canonical_hash()


def test_reason_codes_are_stable_sorted():
    d = decide(ident(), defn(period_type="duration"), [defn(period_type="instant")], [rule()])
    payload = d.as_dict()
    assert payload["reason_codes"] == sorted(payload["reason_codes"])


# ===========================================================================
# F. M2 bridge — never bypass M2's fail-closed gate
# ===========================================================================
def _m2_observation(availability, *, concept="Revenues"):
    from datetime import date, datetime, timezone

    from data.filing_facts import FilingFactObservation, SecProvenance

    prov = SecProvenance(
        cik="0000320193", accession_number="0000320193-23-000106", form="10-K",
        filed=date(2023, 11, 3), period_end=date(2023, 9, 30), concept=concept,
        unit="USD", source_evidence_id="e", source_sha256=SHA,
    )
    return FilingFactObservation(provenance=prov, value=1.0,
                                 availability=datetime(2023, 11, 4, 4, tzinfo=timezone.utc)
                                 if availability else None)


def test_bridge_builds_identity_for_valid_fact():
    ident_obj, codes_out = concept_identity_from_observation(
        _m2_observation(True), taxonomy="us-gaap", namespace=USGAAP_NS, taxonomy_version="2023")
    assert ident_obj is not None
    assert ident_obj.qname == "us-gaap:Revenues"
    assert codes_out == ()


def test_bridge_refuses_fact_m2_rejects():
    ident_obj, codes_out = concept_identity_from_observation(
        _m2_observation(False), taxonomy="us-gaap", namespace=USGAAP_NS)
    assert ident_obj is None
    assert "AVAILABILITY_MISSING" in codes_out


def test_bridge_requires_namespace():
    ident_obj, codes_out = concept_identity_from_observation(
        _m2_observation(True), taxonomy="us-gaap", namespace="")
    assert ident_obj is None
    assert "NAMESPACE_INVALID" in codes_out


def test_bridge_rejects_non_observation():
    ident_obj, codes_out = concept_identity_from_observation(
        object(), taxonomy="us-gaap", namespace=USGAAP_NS)
    assert ident_obj is None
    assert "MAPPING_PROVENANCE_INVALID" in codes_out
