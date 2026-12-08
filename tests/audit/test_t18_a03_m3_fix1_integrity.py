"""T18-A03-M3-FIX1 — integrity remediation tests (FIX-A .. FIX-F).

These tests cover the six independent-review findings against the M3 concept
resolver:

  FIX-A  the supplied source definition must be *proven* to describe the source
         identity before it is used as evidence.
  FIX-B  every structural field has an explicit status; missing evidence is never
         compatibility.
  FIX-C  strict URI / hostname / taxonomy namespace validation (no substring
         markers, no lookalike or hostile domains).
  FIX-D  ``MappingRule.taxonomy_version`` participates in authorization.
  FIX-E  the M2 bridge validates real runtime types (no duck typing, no
         ``bool()`` coercion) and preserves M2's complete ``.issues()`` gate.
  FIX-F  ``MappingDecision`` carries full, deterministic audit evidence.

Each test asserts a specific, stable reason code — never a vague refusal — so a
future regression that changes *why* something is refused is caught.
"""
from __future__ import annotations

import json
from datetime import date, datetime, timezone

import pytest

from data.sec_concept_resolver import (
    NOT_APPLICABLE,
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
        rationale="documented mapping",
    )
    base.update(kw)
    return MappingRule(**base)


def decide(i, d, cands, rules) -> object:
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
# FIX-A — bind source identity to source definition
# ===========================================================================
def test_a_identity_qname_differs_from_definition_refused():
    """Identity is OperatingIncomeLoss but the definition is Revenues."""
    src = ident(qname="us-gaap:OperatingIncomeLoss")
    d = decide(src, defn(qname="us-gaap:Revenues"),
               [defn(qname="us-gaap:OperatingIncomeLoss")],
               [rule(source_qname="us-gaap:OperatingIncomeLoss")])
    assert d.status is MappingStatus.REFUSED
    assert "IDENTITY_DEFINITION_QNAME_MISMATCH" in codes(d)


def test_a_identity_namespace_differs_from_definition_refused():
    src = ident()  # us-gaap namespace
    d = decide(src, defn(namespace="http://fasb.org/us-gaap/2019"), [defn()], [rule()])
    assert d.status is MappingStatus.REFUSED
    assert "IDENTITY_DEFINITION_NAMESPACE_MISMATCH" in codes(d)


def test_a_qname_prefix_inconsistent_with_taxonomy_refused():
    """Prefix ``acme`` but taxonomy ``us-gaap`` — a forged QName/taxonomy pair."""
    src = ident(qname="acme:Revenues")
    d = decide(src, defn(qname="acme:Revenues", taxonomy="us-gaap"),
               [defn()], [rule(source_qname="acme:Revenues")])
    assert d.status is MappingStatus.REFUSED
    assert "QNAME_TAXONOMY_INCONSISTENT" in codes(d)


def test_a_forged_taxonomy_identity_refused():
    """Identity claims ``srt`` but its namespace is the us-gaap namespace."""
    src = ident(taxonomy="srt")
    d = decide(src, defn(taxonomy="srt"), [defn()], [rule(taxonomy="srt")])
    assert d.status is MappingStatus.REFUSED
    assert "NAMESPACE_TAXONOMY_MISMATCH" in codes(d)


def test_a_definition_taxonomy_missing_refused():
    src = ident()
    d = decide(src, defn(taxonomy=None), [defn()], [rule()])
    assert d.status is MappingStatus.REFUSED
    assert "IDENTITY_DEFINITION_TAXONOMY_MISMATCH" in codes(d)


def test_a_identity_version_inconsistent_with_definition_refused():
    src = ident(taxonomy_version="2023")
    d = decide(src, defn(taxonomy_version="2022"), [defn(taxonomy_version="2022")], [rule()])
    assert d.status is MappingStatus.REFUSED
    assert "IDENTITY_DEFINITION_VERSION_MISMATCH" in codes(d)


def test_a_bound_identity_and_definition_accepted():
    """Control: when the definition truly belongs to the identity, it maps."""
    d = decide(ident(), defn(), [defn()], [rule()])
    assert d.status is MappingStatus.EXACT


# ===========================================================================
# FIX-B — explicit structural field status, fail-closed
# ===========================================================================
@pytest.mark.parametrize(
    "field,bad_code",
    [
        ("period_type", "PERIOD_TYPE_MISSING"),
        ("unit", "UNIT_MISSING"),
        ("data_type", "DATA_TYPE_MISSING"),
        ("balance", "BALANCE_MISSING"),
    ],
)
def test_b_missing_field_refused(field, bad_code):
    """A missing required/declared field is a refusal, never 'compatible'."""
    d = decide(ident(), defn(**{field: None}), [defn(**{field: None})], [rule()])
    assert d.status is MappingStatus.REFUSED
    assert bad_code in codes(d)


def test_b_unit_malformed_runtime_type_refused():
    d = decide(ident(), defn(unit=123), [defn(unit=123)], [rule()])
    assert d.status is MappingStatus.REFUSED
    assert "UNIT_INVALID" in codes(d)


def test_b_data_type_malformed_runtime_type_refused():
    d = decide(ident(), defn(data_type=42), [defn(data_type=42)], [rule()])
    assert d.status is MappingStatus.REFUSED
    assert "DATA_TYPE_INVALID" in codes(d)


def test_b_balance_invalid_value_refused():
    d = decide(ident(), defn(balance="neither"), [defn(balance="neither")], [rule()])
    assert d.status is MappingStatus.REFUSED
    assert "BALANCE_INVALID" in codes(d)


def test_b_balance_not_applicable_both_accepted():
    """Explicit NOT_APPLICABLE on both sides is honoured (e.g. per-share amounts)."""
    d = decide(ident(), defn(balance=NOT_APPLICABLE),
               [defn(balance=NOT_APPLICABLE)], [rule()])
    assert d.status is MappingStatus.EXACT
    assert "balance" in dict(d.field_status).keys()


def test_b_balance_not_applicable_one_side_conflict():
    d = decide(ident(), defn(balance=NOT_APPLICABLE),
               [defn(balance="credit")], [rule()])
    assert d.status is MappingStatus.REFUSED
    assert "BALANCE_ATTRIBUTE_CONFLICT" in codes(d)


def test_b_dimensions_malformed_refused():
    d = decide(ident(), defn(dimensions="not-a-tuple"),
               [defn(dimensions="not-a-tuple")], [rule()])
    assert d.status is MappingStatus.REFUSED
    assert "DIMENSION_MISMATCH" in codes(d)


def test_b_dimension_pair_wrong_arity_refused():
    d = decide(ident(), defn(dimensions=(("a",),)), [defn(dimensions=(("a",),))], [rule()])
    assert d.status is MappingStatus.REFUSED
    assert "DIMENSION_MISMATCH" in codes(d)


def test_b_taxonomy_version_missing_on_source_standard_refused():
    """A standard taxonomy requires a version; missing → refused."""
    src = ident(taxonomy_version=None)
    d = decide(src, defn(taxonomy_version=None), [defn(taxonomy_version=None)], [rule()])
    assert d.status is MappingStatus.REFUSED
    assert "TAXONOMY_VERSION_MISSING" in codes(d)


# ===========================================================================
# FIX-C — strict namespace / taxonomy validation
# ===========================================================================
def test_c_genuine_standard_namespace_accepted():
    d = decide(ident(), defn(), [defn()], [rule()])
    assert d.status is MappingStatus.EXACT


def test_c_hostile_host_with_marker_in_subdomain_refused():
    """``fasb.org.evil.example`` merely *contains* the trusted host."""
    ns = "http://fasb.org.evil.example/us-gaap/2023"
    d = decide(ident(namespace=ns), defn(namespace=ns), [defn()], [rule()])
    assert d.status is MappingStatus.REFUSED
    assert "TAXONOMY_UNKNOWN" in codes(d)


def test_c_marker_in_path_only_refused():
    """A trusted marker appearing only in the path must not match."""
    ns = "http://evil.example/fasb.org/us-gaap/2023"
    d = decide(ident(namespace=ns), defn(namespace=ns), [defn()], [rule()])
    assert d.status is MappingStatus.REFUSED
    assert "TAXONOMY_UNKNOWN" in codes(d)


def test_c_trailing_junk_path_segment_refused():
    """``.../us-gaap/2023.evil.example`` has the right host but a junk tail."""
    ns = "http://fasb.org/us-gaap/2023.evil.example"
    d = decide(ident(namespace=ns), defn(namespace=ns), [defn()], [rule()])
    assert d.status is MappingStatus.REFUSED
    assert "TAXONOMY_UNKNOWN" in codes(d)


def test_c_extra_path_segments_refused():
    ns = "http://fasb.org/us-gaap/2023/extra"
    d = decide(ident(namespace=ns), defn(namespace=ns), [defn()], [rule()])
    assert d.status is MappingStatus.REFUSED
    assert "TAXONOMY_UNKNOWN" in codes(d)


def test_c_wrong_taxonomy_path_refused():
    """Namespace is the srt path but the taxonomy claims us-gaap."""
    ns = "http://fasb.org/srt/2023"
    d = decide(ident(namespace=ns), defn(namespace=ns), [defn()], [rule()])
    assert d.status is MappingStatus.REFUSED
    assert "NAMESPACE_TAXONOMY_MISMATCH" in codes(d)


def test_c_empty_namespace_refused():
    d = decide(ident(namespace=""), defn(namespace=""), [defn()], [rule()])
    assert d.status is MappingStatus.REFUSED
    assert "NAMESPACE_INVALID" in codes(d)


def test_c_prefix_only_namespace_refused():
    d = decide(ident(namespace="us-gaap"), defn(namespace="us-gaap"), [defn()], [rule()])
    assert d.status is MappingStatus.REFUSED
    assert "NAMESPACE_INVALID" in codes(d)


@pytest.mark.parametrize("bad_ns", ["http://", "ftp://fasb.org/us-gaap/2023",
                                    "http://user@fasb.org/us-gaap/2023",
                                    "http://fasb.org:80/us-gaap/2023",
                                    "http://fasb.org/us-gaap/2023?x=1"])
def test_c_malformed_uri_refused(bad_ns):
    d = decide(ident(namespace=bad_ns), defn(namespace=bad_ns), [defn()], [rule()])
    assert d.status is MappingStatus.REFUSED
    assert "NAMESPACE_INVALID" in codes(d)


def test_c_namespace_version_disagrees_with_declared_version_refused():
    ns = "http://fasb.org/us-gaap/2022"
    d = decide(ident(namespace=ns, taxonomy_version="2023"),
               defn(namespace=ns, taxonomy_version="2023"), [defn()], [rule()])
    assert d.status is MappingStatus.REFUSED
    assert "NAMESPACE_VERSION_MISMATCH" in codes(d)


def test_c_unknown_taxonomy_refused():
    """A well-formed but unrecognised taxonomy is refused, not assumed standard."""
    ns = "http://example.org/mytax/2023"
    d = decide(ident(namespace=ns, taxonomy="mytax"), defn(namespace=ns, taxonomy="mytax"),
               [defn()], [rule(taxonomy="mytax")])
    assert d.status is MappingStatus.REFUSED
    assert "TAXONOMY_UNKNOWN" in codes(d)


# ===========================================================================
# FIX-D — bind MappingRule to taxonomy version
# ===========================================================================
def test_d_rule_taxonomy_mismatch_refused():
    d = decide(ident(), defn(), [defn()], [rule(taxonomy="srt")])
    assert d.status is MappingStatus.REFUSED
    assert "MAPPING_RULE_TAXONOMY_MISMATCH" in codes(d)


def test_d_rule_version_missing_refused():
    d = decide(ident(), defn(), [defn()], [rule(taxonomy_version=None)])
    assert d.status is MappingStatus.REFUSED
    assert "TAXONOMY_VERSION_MISSING" in codes(d)


def test_d_rule_version_mismatch_refused():
    d = decide(ident(), defn(), [defn()], [rule(taxonomy_version="2022")])
    assert d.status is MappingStatus.REFUSED
    assert "MAPPING_RULE_VERSION_MISMATCH" in codes(d)


def test_d_target_version_missing_refused():
    d = decide(ident(), defn(), [defn(taxonomy_version=None)], [rule()])
    assert d.status is MappingStatus.REFUSED
    assert "TAXONOMY_VERSION_MISSING" in codes(d)


def test_d_target_version_mismatch_refused():
    d = decide(ident(), defn(), [defn(taxonomy_version="2022")], [rule()])
    assert d.status is MappingStatus.REFUSED
    assert "TAXONOMY_VERSION_MISMATCH" in codes(d)


def test_d_conflicting_rule_versions_refused():
    d = decide(ident(), defn(), [defn()],
               [rule(version="1"), rule(version="2")])
    assert d.status is MappingStatus.REFUSED
    assert "CONFLICTING_MAPPING_EVIDENCE" in codes(d)


def test_d_version_compatible_accepted():
    d = decide(ident(), defn(), [defn()], [rule()])
    assert d.status is MappingStatus.EXACT


# ===========================================================================
# FIX-E — harden the M2 bridge
# ===========================================================================
def _obs(*, concept="Revenues", availability=True, sha=SHA):
    from data.filing_facts import FilingFactObservation, SecProvenance

    prov = SecProvenance(
        cik="1", accession_number="0000000000-23-000001", form="10-K",
        filed=date(2023, 11, 3), period_end=date(2023, 9, 30), concept=concept,
        unit="USD", source_evidence_id="e", source_sha256=sha,
    )
    return FilingFactObservation(
        provenance=prov, value=1.0,
        availability=datetime(2023, 11, 4, 12, tzinfo=timezone.utc) if availability else None,
    )


def test_e_valid_fact_builds_identity():
    identity, cs = concept_identity_from_observation(
        _obs(), taxonomy="us-gaap", namespace=USGAAP_NS, taxonomy_version="2023")
    assert identity is not None
    assert identity.qname == "us-gaap:Revenues"
    assert cs == ()


def test_e_fake_object_with_issues_returns_empty_refused():
    class Fake:
        provenance = object()

        def issues(self):
            return ()

    identity, cs = concept_identity_from_observation(
        Fake(), taxonomy="us-gaap", namespace=USGAAP_NS, taxonomy_version="2023")
    assert identity is None
    assert "MAPPING_PROVENANCE_INVALID" in cs


def test_e_object_with_fake_provenance_refused():
    """A real observation whose provenance is not a SecProvenance."""
    class Fake:
        provenance = object()

        def issues(self):
            return ()

    identity, cs = concept_identity_from_observation(
        Fake(), taxonomy="us-gaap", namespace=USGAAP_NS, taxonomy_version="2023")
    assert identity is None


def test_e_malformed_issues_return_type_refused():
    """issues() returning a non-tuple must not be trusted."""
    class Fake:
        provenance = object()

        def issues(self):
            return []

    identity, cs = concept_identity_from_observation(
        Fake(), taxonomy="us-gaap", namespace=USGAAP_NS, taxonomy_version="2023")
    assert identity is None
    assert "MAPPING_PROVENANCE_INVALID" in cs


def test_e_issues_raising_refused():
    class Fake:
        provenance = object()

        def issues(self):
            raise RuntimeError("boom")

    identity, cs = concept_identity_from_observation(
        Fake(), taxonomy="us-gaap", namespace=USGAAP_NS, taxonomy_version="2023")
    assert identity is None
    assert "MAPPING_PROVENANCE_INVALID" in cs


@pytest.mark.parametrize("bad", ["false", 1, 0, None, "true"])
def test_e_is_extension_not_bool_refused(bad):
    identity, cs = concept_identity_from_observation(
        _obs(), taxonomy="us-gaap", namespace=USGAAP_NS,
        taxonomy_version="2023", is_extension=bad)
    assert identity is None
    assert "MAPPING_PROVENANCE_INVALID" in cs


def test_e_mapping_evidence_rejects_duck_typed_source_identity():
    """FIX-E: MappingEvidence.issues() must reject a non-ConceptIdentity source.

    A caller can construct MappingEvidence directly (bypassing the M2 bridge), so
    the runtime-type check lives in MappingEvidence.issues() itself. A duck-typed
    object that mimics every ConceptIdentity attribute must NOT be accepted: it is
    refused with MAPPING_PROVENANCE_INVALID, and resolve_concept never returns
    EXACT/ACCEPTED. Without this guard a forged identity could be treated as a
    genuine one and produce a false mapping.
    """

    class DuckIdentity:
        # Mimics every attribute ConceptIdentity exposes, but is not one.
        qname = "us-gaap:Revenues"
        namespace = USGAAP_NS
        taxonomy = "us-gaap"
        taxonomy_version = "2023"
        is_extension = False
        source_evidence_id = "e"
        source_sha256 = SHA
        prefix_bindings = None

        def issues(self):  # pragma: no cover - must never be trusted
            return ()

    ev = MappingEvidence(
        source_identity=DuckIdentity(),
        source_definition=defn(),
        target_candidates=(defn(),),
        rules=(rule(),),
    )
    assert "MAPPING_PROVENANCE_INVALID" in {c.value for c in ev.issues()}

    d = resolve_concept(ev)
    assert d.status is MappingStatus.REFUSED
    assert "MAPPING_PROVENANCE_INVALID" in codes(d)
    assert not d.accepted


def test_e_empty_taxonomy_refused():
    identity, cs = concept_identity_from_observation(
        _obs(), taxonomy="", namespace=USGAAP_NS, taxonomy_version="2023")
    assert identity is None
    assert "TAXONOMY_IDENTITY_MISSING" in cs


def test_e_wrong_namespace_refused():
    identity, cs = concept_identity_from_observation(
        _obs(), taxonomy="us-gaap", namespace="http://acme.example/2023",
        taxonomy_version="2023")
    assert identity is None
    assert "TAXONOMY_UNKNOWN" in cs


def test_e_invalid_concept_name_refused():
    identity, cs = concept_identity_from_observation(
        _obs(concept="Rev enues"), taxonomy="us-gaap", namespace=USGAAP_NS,
        taxonomy_version="2023")
    assert identity is None
    assert "CONCEPT_QNAME_MALFORMED" in cs


def test_e_m2_rejection_propagated():
    """A fact M2 rejects (no availability) is never mapped."""
    identity, cs = concept_identity_from_observation(
        _obs(availability=False), taxonomy="us-gaap", namespace=USGAAP_NS,
        taxonomy_version="2023")
    assert identity is None
    assert "AVAILABILITY_MISSING" in cs


def test_e_fake_object_never_becomes_identity():
    """Belt-and-braces: a duck-typed object must not yield a ConceptIdentity."""
    class Duck:
        def __init__(self):
            self.provenance = type("P", (), {
                "concept": "Revenues", "source_evidence_id": "e", "source_sha256": SHA})()

        def issues(self):
            return ()

    identity, _ = concept_identity_from_observation(
        Duck(), taxonomy="us-gaap", namespace=USGAAP_NS, taxonomy_version="2023")
    assert identity is None


# ===========================================================================
# FIX-F — complete, deterministic audit evidence
# ===========================================================================
def test_f_accepted_decision_carries_full_evidence():
    d = decide(ident(), defn(), [defn()], [rule()])
    assert d.accepted
    payload = d.as_dict()
    # Source identity, both definitions' attribute values, the exact rule.
    assert payload["source"]["qname"] == "us-gaap:Revenues"
    assert payload["source_definition"]["unit"] == "USD"
    assert payload["target_definition"]["period_type"] == "duration"
    assert payload["rule"]["rule_id"] == "r"
    assert payload["rule"]["version"] == "1"
    assert payload["rule"]["taxonomy"] == "us-gaap"
    assert payload["rule"]["taxonomy_version"] == "2023"
    assert payload["rule"]["rationale"] == "documented mapping"
    # Per-field status of the compared attributes is recorded.
    fields = dict(payload["field_status"])
    for f in ("period_type", "unit", "data_type", "balance", "dimensions",
              "taxonomy_version", "namespace"):
        assert f in fields


def test_f_serialization_is_deterministic_and_json_safe():
    d = decide(ident(), defn(), [defn()], [rule()])
    a = json.dumps(d.as_dict(), sort_keys=True)
    b = json.dumps(d.as_dict(), sort_keys=True)
    assert a == b
    assert d.canonical_hash() == d.canonical_hash() == d.fingerprint()


def test_f_materially_different_evidence_distinguishable():
    """Two different evidence sets must not share an audit record."""
    d_usd = decide(ident(), defn(unit="USD"), [defn(unit="USD")], [rule()])
    d_eur = decide(ident(), defn(unit="EUR"), [defn(unit="EUR")], [rule()])
    assert d_usd.as_dict() != d_eur.as_dict()
    assert d_usd.canonical_hash() != d_eur.canonical_hash()


def test_f_candidate_order_does_not_change_accepted_record():
    a = defn()
    b = defn(qname="us-gaap:OtherConcept")
    d1 = decide(ident(), defn(), [a, b], [rule()])
    d2 = decide(ident(), defn(), [b, a], [rule()])
    assert d1.status is d2.status is MappingStatus.EXACT
    assert d1.canonical_hash() == d2.canonical_hash()


def test_f_refusal_also_records_evidence():
    """Even a refusal must record the source definition it was judged against."""
    d = decide(ident(), defn(unit="USD"), [defn(unit="shares")], [rule()])
    assert d.refused
    payload = d.as_dict()
    assert payload["source_definition"]["unit"] == "USD"
    assert payload["target_definition"]["unit"] == "shares"
    assert payload["reason_codes"]


def test_f_not_applicable_attributes_recorded():
    d = decide(ident(), defn(balance=NOT_APPLICABLE),
               [defn(balance=NOT_APPLICABLE)], [rule()])
    payload = d.as_dict()
    assert "balance" in payload["not_applicable_attributes"]
