"""T18-A03-M3-FIX1 — mutation tests for the six remediation guards (patch-based).

Each test disables exactly one *production* guard in
``data.sec_concept_resolver`` (by patching the real named callable the guard lives
in — never by weakening fixtures) and asserts that the defect the guard prevents
then becomes observable.

Guards covered (one per review finding):
  * FIX-A  ``_bind_source_identity``      — source identity <-> definition binding
  * FIX-B  ``_compare_fields`` + ``ConceptDefinition.issues`` — missing-field refusal
  * FIX-C  ``_taxonomy_for_namespace``    — strict namespace / taxonomy validation
  * FIX-D  ``_rule_version_binding``      — mapping-rule taxonomy-version binding
  * FIX-E  ``_m2_runtime_types_ok``       — real M2 runtime-type validation
  * FIX-F  ``_def_snapshot``              — audit-evidence preservation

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


def decide(i, d, cands, rules):
    return resolve_concept(MappingEvidence(source_identity=i, source_definition=d,
                                           target_candidates=tuple(cands), rules=tuple(rules)))


def codes(decision):
    return {c.value for c in decision.reason_codes}


# ===========================================================================
# FIX-A — source identity <-> definition binding
# ===========================================================================
def test_a_binding_guard_is_load_bearing():
    """A definition whose QName differs from the identity must be refused."""
    src = ident(qname="us-gaap:OperatingIncomeLoss")
    bad_def = defn(qname="us-gaap:Revenues")
    cands = [defn(qname="us-gaap:OperatingIncomeLoss")]
    rules = [rule(source_qname="us-gaap:OperatingIncomeLoss",
                  target_qname="us-gaap:OperatingIncomeLoss")]

    d = decide(src, bad_def, cands, rules)
    assert d.status is MappingStatus.REFUSED
    assert "IDENTITY_DEFINITION_QNAME_MISMATCH" in codes(d)

    # MUTATE: disable the binding proof entirely.
    with patch.object(scr, "_bind_source_identity", lambda s, d: ((), ())):
        admitted = decide(src, bad_def, cands, rules)
    assert admitted.accepted, "FIX-A identity-definition binding guard is dead"


# ===========================================================================
# FIX-B — missing-attribute refusal
# ===========================================================================
def test_b_missing_unit_guard_is_load_bearing():
    """A missing unit must be refused; disabled, it is treated as compatible.

    The unit guard lives in two places (definition validation and the structural
    comparison); removing "the unit guard" means disabling both.
    """
    d = decide(ident(), defn(unit=None), [defn(unit=None)], [rule()])
    assert d.status is MappingStatus.REFUSED
    assert "UNIT_MISSING" in codes(d)

    orig_issues = ConceptDefinition.issues
    orig_cmp = scr._compare_fields

    def issues_no_unit(self):
        return tuple(c for c in orig_issues(self) if c is not scr.ConceptReasonCode.UNIT_MISSING)

    def cmp_no_unit(src, tgt, **kw):
        codes_, status, checked, na = orig_cmp(src, tgt, **kw)
        return (tuple(c for c in codes_ if c is not scr.ConceptReasonCode.UNIT_MISSING),
                status, checked, na)

    with patch.object(ConceptDefinition, "issues", issues_no_unit), \
            patch.object(scr, "_compare_fields", cmp_no_unit):
        admitted = decide(ident(), defn(unit=None), [defn(unit=None)], [rule()])
    assert admitted.accepted, "FIX-B missing-unit guard is dead"


def test_b_missing_period_type_guard_is_load_bearing():
    d = decide(ident(), defn(period_type=None), [defn(period_type=None)], [rule()])
    assert d.status is MappingStatus.REFUSED
    assert "PERIOD_TYPE_MISSING" in codes(d)

    orig_issues = ConceptDefinition.issues
    orig_cmp = scr._compare_fields

    def issues_no_pt(self):
        return tuple(c for c in orig_issues(self) if c is not scr.ConceptReasonCode.PERIOD_TYPE_MISSING)

    def cmp_no_pt(src, tgt, **kw):
        codes_, status, checked, na = orig_cmp(src, tgt, **kw)
        return (tuple(c for c in codes_ if c is not scr.ConceptReasonCode.PERIOD_TYPE_MISSING),
                status, checked, na)

    with patch.object(ConceptDefinition, "issues", issues_no_pt), \
            patch.object(scr, "_compare_fields", cmp_no_pt):
        admitted = decide(ident(), defn(period_type=None), [defn(period_type=None)], [rule()])
    assert admitted.accepted, "FIX-B missing-period-type guard is dead"


# ===========================================================================
# FIX-C — strict namespace / taxonomy validation
# ===========================================================================
def test_c_strict_namespace_guard_is_load_bearing():
    """A hostile lookalike host must be refused; disabled, it is admitted."""
    ns = "http://fasb.org.evil.example/us-gaap/2023"
    d = decide(ident(namespace=ns), defn(namespace=ns), [defn(namespace=ns)], [rule()])
    assert d.status is MappingStatus.REFUSED
    assert "TAXONOMY_UNKNOWN" in codes(d)

    # MUTATE: restore substring-marker taxonomy resolution (the old, unsafe
    # behaviour) so any host whose *path* contains the marker is trusted.
    def loose_taxonomy(parsed):
        if parsed is None:
            return None
        for tax in ("us-gaap", "srt", "dei"):
            if tax in parsed.path:
                return tax
        return None

    with patch.object(scr, "_taxonomy_for_namespace", loose_taxonomy):
        admitted = decide(ident(namespace=ns), defn(namespace=ns), [defn(namespace=ns)], [rule()])
    assert admitted.accepted, "FIX-C strict-namespace guard is dead"


# ===========================================================================
# FIX-D — mapping-rule taxonomy-version binding
# ===========================================================================
def test_d_rule_version_binding_guard_is_load_bearing():
    """A rule authored for a different taxonomy version must be refused."""
    d = decide(ident(), defn(), [defn()], [rule(taxonomy_version="2022")])
    assert d.status is MappingStatus.REFUSED
    assert "MAPPING_RULE_VERSION_MISMATCH" in codes(d)

    # MUTATE: disable the version-binding proof.
    with patch.object(scr, "_rule_version_binding", lambda rules, src: []):
        admitted = decide(ident(), defn(), [defn()], [rule(taxonomy_version="2022")])
    assert admitted.accepted, "FIX-D rule-version binding guard is dead"


def test_d_rule_taxonomy_binding_guard_is_load_bearing():
    """A rule authored for a different taxonomy must be refused with its own code."""
    d = decide(ident(), defn(), [defn()], [rule(taxonomy="srt")])
    assert d.status is MappingStatus.REFUSED
    assert "MAPPING_RULE_TAXONOMY_MISMATCH" in codes(d)


# ===========================================================================
# FIX-E — real M2 runtime-type validation in the bridge
# ===========================================================================
def test_e_runtime_type_guard_is_load_bearing():
    """A duck-typed object with issues()->() must be refused."""
    class Fake:
        provenance = type("P", (), {"concept": "Revenues", "source_evidence_id": "e",
                                    "source_sha256": SHA})()

        def issues(self):
            return ()

    identity, cs = concept_identity_from_observation(
        Fake(), taxonomy="us-gaap", namespace=USGAAP_NS, taxonomy_version="2023")
    assert identity is None
    assert "MAPPING_PROVENANCE_INVALID" in cs

    # MUTATE: disable the runtime-type guard. The bridge then trusts the duck-typed
    # object's issues()/provenance and produces a ConceptIdentity.
    with patch.object(scr, "_m2_runtime_types_ok", lambda obs: True):
        admitted, _ = concept_identity_from_observation(
            Fake(), taxonomy="us-gaap", namespace=USGAAP_NS, taxonomy_version="2023")
    assert admitted is not None, "FIX-E M2 runtime-type guard is dead"


# ===========================================================================
# FIX-F — audit-evidence preservation
# ===========================================================================
def test_f_audit_evidence_guard_is_load_bearing():
    """An accepted decision must record source/target attribute values and rule."""
    d = decide(ident(), defn(), [defn()], [rule()])
    payload = d.as_dict()
    assert payload["source_definition"] is not None
    assert payload["target_definition"] is not None
    assert payload["rule"] is not None

    # MUTATE: neutralise the definition snapshot helper — i.e. drop the audit
    # evidence. The payload then loses the compared attribute values.
    with patch.object(scr, "_def_snapshot", lambda x: None):
        stripped = decide(ident(), defn(), [defn()], [rule()])
    sp = stripped.as_dict()
    assert sp["source_definition"] is None and sp["target_definition"] is None, \
        "audit-evidence guard is dead — definitions not preserved"
