"""T18-A03-M3-FIX2 — mutation tests for the FIX-G .. FIX-L guards (patch-based).

Each test disables exactly one *production* guard in
``data.sec_concept_resolver`` (by patching the real named callable the guard lives
in — never by weakening fixtures) and asserts that the defect the guard prevents
then becomes observable.

Guards covered (one per FIX2 finding):
  * FIX-G  ``_target_taxonomy_codes``            — mandatory target taxonomy identity
  * FIX-H  ``_namespace_version_binding``        — namespace year <-> declared version
  * FIX-I  ``_provenance_taxonomy_codes``        — M2 provenance taxonomy binding
  * FIX-J  ``_extension_target_version_licensed``— extension target-version licensing
  * FIX-K  ``_ambiguous``                        — complete ambiguity evidence
  * FIX-L  ``_deep_freeze`` / ``as_dict``        — deep immutability of evidence

These are *monkeypatch* mutations. The companion source-level verification (edit
the real source, watch the test fail, restore byte-identically) is documented
separately in the audit report; the two are not conflated.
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
    concept_identity_from_observation,
    resolve_concept,
)

SHA = "a" * 64
USGAAP_NS = "http://fasb.org/us-gaap/2023"
USGAAP_NS_2022 = "http://fasb.org/us-gaap/2022"
ACME_NS = "http://acme.example/2023"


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


def ext_rule(**kw) -> MappingRule:
    base = dict(rule_id="ext", version="1", source_qname="acme:TotalRevenue",
                target_qname="us-gaap:Revenues", taxonomy="acme",
                taxonomy_version=None, rationale="issuer maps per 10-K note",
                target_taxonomy_version="2023", source_namespace=ACME_NS,
                source_version_independent=True)
    base.update(kw)
    return MappingRule(**base)


def decide(i, d, cands, rules):
    return resolve_concept(MappingEvidence(source_identity=i, source_definition=d,
                                           target_candidates=tuple(cands), rules=tuple(rules)))


def codes(decision):
    return {c.value for c in decision.reason_codes}


def _ext_src():
    src = ident(qname="acme:TotalRevenue", namespace=ACME_NS, taxonomy="acme",
                taxonomy_version=None, is_extension=True,
                prefix_bindings={"acme": ACME_NS})
    src_def = defn(qname="acme:TotalRevenue", namespace=ACME_NS, taxonomy="acme",
                   taxonomy_version=None)
    return src, src_def


# ===========================================================================
# FIX-G — mandatory target taxonomy identity
# ===========================================================================
def test_g_target_taxonomy_guard_is_load_bearing():
    """A target with no taxonomy identity must be refused by FIX-G."""
    d = decide(ident(), defn(), [defn(taxonomy=None)], [rule()])
    assert d.status is MappingStatus.REFUSED
    assert "TARGET_TAXONOMY_MISSING" in codes(d)

    # MUTATE: disable the target-taxonomy guard.
    with patch.object(scr, "_target_taxonomy_codes", lambda tgt, resolved: []):
        admitted = decide(ident(), defn(), [defn(taxonomy=None)], [rule()])
    assert admitted.accepted, "FIX-G target taxonomy identity guard is dead"


def test_g_target_taxonomy_mismatch_guard_is_load_bearing():
    d = decide(ident(), defn(), [defn(taxonomy="srt")], [rule()])
    assert d.status is MappingStatus.REFUSED
    assert "TARGET_TAXONOMY_MISMATCH" in codes(d)

    with patch.object(scr, "_target_taxonomy_codes", lambda tgt, resolved: []):
        admitted = decide(ident(), defn(), [defn(taxonomy="srt")], [rule()])
    assert admitted.accepted, "FIX-G target taxonomy/namespace agreement guard is dead"


# ===========================================================================
# FIX-H — namespace year bound to declared version
# ===========================================================================
def test_h_source_namespace_version_guard_is_load_bearing():
    """Identity/definition namespace says 2023 but both declare 2022."""
    d = decide(ident(taxonomy_version="2022"), defn(taxonomy_version="2022"),
               [defn(taxonomy_version="2022")], [rule(taxonomy_version="2022")])
    assert d.status is MappingStatus.REFUSED
    assert "NAMESPACE_VERSION_MISMATCH" in codes(d)

    with patch.object(scr, "_namespace_version_binding", lambda ns, v, **k: []):
        admitted = decide(ident(taxonomy_version="2022"), defn(taxonomy_version="2022"),
                          [defn(taxonomy_version="2022")], [rule(taxonomy_version="2022")])
    assert admitted.accepted, "FIX-H namespace-version binding guard is dead"


def test_h_target_namespace_version_guard_is_load_bearing():
    """Target namespace says 2023 but the target definition declares 2022."""
    tgt = defn(qname="us-gaap:SalesRevenueNet", namespace=USGAAP_NS,
               taxonomy_version="2022")
    d = decide(ident(namespace=USGAAP_NS_2022, taxonomy_version="2022"),
               defn(namespace=USGAAP_NS_2022, taxonomy_version="2022"),
               [tgt],
               [rule(taxonomy_version="2022", target_qname="us-gaap:SalesRevenueNet")])
    assert d.status is MappingStatus.REFUSED
    assert "NAMESPACE_VERSION_MISMATCH" in codes(d)

    with patch.object(scr, "_namespace_version_binding", lambda ns, v, **k: []):
        admitted = decide(ident(namespace=USGAAP_NS_2022, taxonomy_version="2022"),
                          defn(namespace=USGAAP_NS_2022, taxonomy_version="2022"),
                          [tgt],
                          [rule(taxonomy_version="2022",
                                target_qname="us-gaap:SalesRevenueNet")])
    assert admitted.accepted, "FIX-H target namespace-version binding guard is dead"


# ===========================================================================
# FIX-I — M2 provenance taxonomy binding
# ===========================================================================
def _obs(*, prov_taxonomy="__missing__", concept="Revenues"):
    from datetime import date, datetime, timezone

    from data.filing_facts import FilingFactObservation, SecProvenance

    kw = dict(cik="0000320193", accession_number="0000320193-23-000106", form="10-K",
              filed=date(2023, 11, 3), period_end=date(2023, 9, 30), concept=concept,
              unit="USD", source_evidence_id="e", source_sha256=SHA)
    if prov_taxonomy != "__missing__":
        kw["taxonomy"] = prov_taxonomy
    prov = SecProvenance(**kw)
    return FilingFactObservation(provenance=prov, value=1.0,
                                 availability=datetime(2023, 11, 4, 4, tzinfo=timezone.utc))


def test_i_provenance_taxonomy_guard_is_load_bearing():
    obj, out = concept_identity_from_observation(
        _obs(prov_taxonomy="srt"), taxonomy="us-gaap", namespace=USGAAP_NS,
        taxonomy_version="2023")
    assert obj is None
    assert "PROVENANCE_TAXONOMY_MISMATCH" in out

    with patch.object(scr, "_provenance_taxonomy_codes", lambda prov, tax: []):
        admitted, out2 = concept_identity_from_observation(
            _obs(prov_taxonomy="srt"), taxonomy="us-gaap", namespace=USGAAP_NS,
            taxonomy_version="2023")
    assert admitted is not None, "FIX-I provenance taxonomy binding guard is dead"
    assert admitted.taxonomy == "us-gaap"


# ===========================================================================
# FIX-J — extension target-version licensing
# ===========================================================================
def test_j_extension_target_version_guard_is_load_bearing():
    src, src_def = _ext_src()
    # A rule that does NOT license the target version (2024 != target 2023).
    bad_rule = ext_rule(target_taxonomy_version="2024")
    d = decide(src, src_def, [defn()], [bad_rule])
    assert d.status is MappingStatus.REFUSED
    assert "RULE_TARGET_VERSION_UNSCOPED" in codes(d)

    with patch.object(scr, "_extension_target_version_licensed",
                      lambda rules, tq, tgt: True):
        admitted = decide(src, src_def, [defn()], [bad_rule])
    assert admitted.accepted, "FIX-J extension target-version licensing guard is dead"


def test_j_missing_target_version_guard_is_load_bearing():
    src, src_def = _ext_src()
    no_scope = ext_rule(target_taxonomy_version=None)
    d = decide(src, src_def, [defn()], [no_scope])
    assert d.status is MappingStatus.REFUSED
    assert "RULE_TARGET_VERSION_UNSCOPED" in codes(d)

    with patch.object(scr, "_extension_target_version_licensed",
                      lambda rules, tq, tgt: True):
        admitted = decide(src, src_def, [defn()], [no_scope])
    assert admitted.accepted, "FIX-J missing-target-version guard is dead"


# ===========================================================================
# FIX-K — complete ambiguity evidence
# ===========================================================================
def _amb_inputs():
    a = defn()
    b = defn(qname="us-gaap:SalesRevenueNet")
    r1 = rule(rule_id="r1")
    r2 = rule(rule_id="r2", target_qname="us-gaap:SalesRevenueNet")
    return a, b, r1, r2


def test_k_ambiguity_evidence_guard_is_load_bearing():
    a, b, r1, r2 = _amb_inputs()
    d = decide(ident(), defn(), [a, b], [r1, r2])
    assert d.status is MappingStatus.AMBIGUOUS
    assert len(d.candidate_qnames) == 2
    assert len(d.as_dict()["licensing_rules"]) == 2

    # MUTATE: emit an ambiguous decision stripped of candidate/rule evidence,
    # exactly the defect FIX-K fixes (a first-picked / empty record).
    def stripped(source, codes_, *, detail="", field_status=(), source_definition=None,
                 **kwargs):
        return scr.MappingDecision(
            source=source, status=MappingStatus.AMBIGUOUS,
            source_definition=scr._def_snapshot(source_definition),
            reason_codes=tuple(codes_), detail=detail)

    with patch.object(scr, "_ambiguous", stripped):
        degraded = decide(ident(), defn(), [a, b], [r1, r2])
    assert degraded.candidate_qnames == ()
    assert degraded.as_dict()["licensing_rules"] == []


def test_k_ambiguity_never_accepts_under_mutation_of_candidate_order():
    a, b, r1, r2 = _amb_inputs()
    d1 = decide(ident(), defn(), [a, b], [r1, r2])
    d2 = decide(ident(), defn(), [b, a], [r2, r1])
    # Ordering must not turn ambiguity into acceptance.
    assert d1.status is MappingStatus.AMBIGUOUS and d2.status is MappingStatus.AMBIGUOUS
    assert d1.canonical_hash() == d2.canonical_hash()


# ===========================================================================
# FIX-L — deep immutability of audit evidence
# ===========================================================================
def test_l_deep_freeze_guard_is_load_bearing():
    d = decide(ident(), defn(), [defn()], [rule()])
    # Baseline: stored evidence is immutable.
    assert isinstance(d.source_definition, type(scr.MappingProxyType({})))

    # MUTATE: make _deep_freeze a no-op, so evidence stays a mutable dict.
    with patch.object(scr, "_deep_freeze", lambda x: x):
        degraded = decide(ident(), defn(), [defn()], [rule()])
    degraded.source_definition["unit"] = "XXX"  # must now succeed
    assert degraded.source_definition["unit"] == "XXX", \
        "FIX-L deep-freeze guard is dead"


def test_l_as_dict_independence_guard_is_load_bearing():
    d = decide(ident(), defn(), [defn()], [rule()])
    before = d.canonical_hash()
    payload = d.as_dict()
    payload["source_definition"]["unit"] = "XXX"
    # Baseline: mutating the returned copy cannot alter the stored decision.
    assert d.canonical_hash() == before

    # MUTATE: make _deep_thaw return the live frozen object instead of a copy.
    with patch.object(scr, "_deep_thaw", lambda x: x):
        d2 = decide(ident(), defn(), [defn()], [rule()])
        p2 = d2.as_dict()
        # The returned evidence is the live frozen proxy, not a plain dict copy.
        assert isinstance(p2["source_definition"], type(scr.MappingProxyType({}))), \
            "FIX-L as_dict independence guard is dead"
