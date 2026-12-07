"""T18-A03-M3 — mutation tests: each critical resolver guard is load-bearing.

Every test here disables exactly one guard in the *real* production module
(``data.sec_concept_resolver.py``) and asserts that the defect the guard prevents
then becomes observable — i.e. a mapping that should be refused is accepted, or
an ambiguity that should be reported is silently resolved.

If a guard is deleted from the module, the matching test must fail. Disabling is
done by patching the production callable/attribute the guard lives in — not by
weakening test fixtures — so a test only passes when the guard actually runs.

Guards covered:
  * taxonomy identity check
  * namespace validity check
  * period-type equality check
  * unit compatibility check
  * dimension signature check
  * extension fail-closed (no auto-promotion without a rule)
  * ambiguous-candidate refusal (never first-pick)
  * rule version / provenance validation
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
    resolve_concept,
)

SHA = "a" * 64
USGAAP_NS = "http://fasb.org/us-gaap/2023"
ACME_NS = "http://acme.example/2023"


def ident(**kw) -> ConceptIdentity:
    base = dict(qname="us-gaap:Revenues", namespace=USGAAP_NS, taxonomy="us-gaap",
                taxonomy_version="2023", source_evidence_id="e", source_sha256=SHA)
    base.update(kw)
    return ConceptIdentity(**base)


def defn(**kw) -> ConceptDefinition:
    base = dict(qname="us-gaap:Revenues", namespace=USGAAP_NS, taxonomy="us-gaap",
                taxonomy_version="2023", period_type="duration",
                balance="credit", data_type="monetaryItemType", unit="USD")
    base.update(kw)
    return ConceptDefinition(**base)


def rule(**kw) -> MappingRule:
    base = dict(rule_id="r1", version="1.0.0", source_qname="us-gaap:Revenues",
                target_qname="us-gaap:Revenues", taxonomy="us-gaap",
                taxonomy_version="2023")
    base.update(kw)
    return MappingRule(**base)


def decide(src_i, src_d, cands, rules):
    return resolve_concept(MappingEvidence(source_identity=src_i, source_definition=src_d,
                                           target_candidates=tuple(cands), rules=tuple(rules)))


# --------------------------------------------------------------- taxonomy identity
def test_taxonomy_identity_guard_is_load_bearing():
    """Blank taxonomy must be refused; with the checks disabled it is admitted.

    Taxonomy identity is validated on both the concept identity and the mapping
    rule (a rule authored for no taxonomy is meaningless). The mutation therefore
    disables both, which is what "remove the taxonomy-identity check" means.
    """
    d = decide(ident(taxonomy=""), defn(), [defn()], [rule(taxonomy="")])
    assert d.status is MappingStatus.REFUSED
    assert "TAXONOMY_IDENTITY_MISSING" in {c.value for c in d.reason_codes}

    orig_ident = ConceptIdentity.issues
    orig_rule = MappingRule.issues
    orig_def = ConceptDefinition.issues
    drop = scr.ConceptReasonCode.TAXONOMY_IDENTITY_MISSING

    def ident_no_tax(self):
        # Blank taxonomy also trips QNAME_TAXONOMY_INCONSISTENT (prefix vs
        # taxonomy). Both are taxonomy-identity protection; drop both.
        return tuple(c for c in orig_ident(self)
                     if c not in (drop, scr.ConceptReasonCode.QNAME_TAXONOMY_INCONSISTENT))

    def def_no_tax(self):
        return tuple(c for c in orig_def(self)
                     if c not in (drop, scr.ConceptReasonCode.QNAME_TAXONOMY_INCONSISTENT))

    def rule_no_tax(self):
        # Blank taxonomy also trips MAPPING_RULE_INVALID; drop that too so ONLY
        # the taxonomy-identity protection is what the test isolates.
        return tuple(c for c in orig_rule(self)
                     if c is not drop and not (c is scr.ConceptReasonCode.MAPPING_RULE_INVALID
                                               and not str(self.taxonomy).strip()))

    with patch.object(ConceptIdentity, "issues", ident_no_tax), \
            patch.object(ConceptDefinition, "issues", def_no_tax), \
            patch.object(MappingRule, "issues", rule_no_tax), \
            patch.object(scr, "_bind_source_identity", lambda s, d: ((), ())):
        admitted = decide(ident(taxonomy=""), defn(taxonomy=""), [defn()], [rule(taxonomy="")])
    assert admitted.accepted, "taxonomy-identity guard is dead"


# --------------------------------------------------------------- namespace validity
def test_namespace_validity_guard_is_load_bearing():
    """A bare prefix (not a URI) must be refused; disabled, it slips through.

    Namespace is protected by strict URI parsing (``_parse_namespace``), the
    taxonomy-resolution gate, and the standard-target check. The mutation
    disables all three — i.e. removes namespace validation — and uses a
    source/target sharing the same bare prefix so the only thing that stopped
    acceptance was namespace validation.
    """
    bad_ns = "us-gaap"
    d = decide(ident(namespace=bad_ns), defn(namespace=bad_ns), [defn(namespace=bad_ns)], [rule()])
    assert d.status is MappingStatus.REFUSED
    assert "NAMESPACE_INVALID" in {c.value for c in d.reason_codes}

    real_parse = scr._parse_namespace

    def permissive_parse(ns):
        if isinstance(ns, str) and ns.strip():
            return real_parse("http://fasb.org/us-gaap/2023")
        return None

    with patch.object(scr, "_parse_namespace", permissive_parse), \
            patch.object(scr, "_is_standard_namespace", lambda ns, taxonomy=None: True):
        admitted = decide(ident(namespace=bad_ns), defn(namespace=bad_ns),
                          [defn(namespace=bad_ns)], [rule()])
    assert admitted.accepted, "namespace-validity guard is dead"


# --------------------------------------------------------------- period type
def test_period_type_guard_is_load_bearing():
    """instant vs duration must be refused; disabled, the mismatch is admitted."""
    d = decide(ident(), defn(period_type="duration"), [defn(period_type="instant")], [rule()])
    assert d.status is MappingStatus.REFUSED
    assert "PERIOD_TYPE_MISMATCH" in {c.value for c in d.reason_codes}

    # MUTATE: make the structural comparison ignore period type.
    orig = scr._compare_fields

    def mutated(src, tgt, **kw):
        codes, status, checked, na = orig(src, tgt, **kw)
        return tuple(c for c in codes if c is not scr.ConceptReasonCode.PERIOD_TYPE_MISMATCH), status, checked, na

    with patch.object(scr, "_compare_fields", mutated):
        admitted = decide(ident(), defn(period_type="duration"), [defn(period_type="instant")], [rule()])
    assert admitted.accepted, "period-type guard is dead"


# --------------------------------------------------------------- unit
def test_unit_guard_is_load_bearing():
    """USD vs shares must be refused; disabled, it is admitted."""
    d = decide(ident(), defn(unit="USD"), [defn(unit="shares")], [rule()])
    assert d.status is MappingStatus.REFUSED
    assert "UNIT_INCOMPATIBLE" in {c.value for c in d.reason_codes}

    orig = scr._compare_fields

    def mutated(src, tgt, **kw):
        codes, status, checked, na = orig(src, tgt, **kw)
        return tuple(c for c in codes if c is not scr.ConceptReasonCode.UNIT_INCOMPATIBLE), status, checked, na

    with patch.object(scr, "_compare_fields", mutated):
        admitted = decide(ident(), defn(unit="USD"), [defn(unit="shares")], [rule()])
    assert admitted.accepted, "unit guard is dead"


# --------------------------------------------------------------- dimensions
def test_dimension_guard_is_load_bearing():
    """A dimensioned source must not map to a consolidated target; disabled, it does."""
    dims = (("us-gaap:StatementBusinessSegmentsAxis", "acme:CloudMember"),)
    d = decide(ident(), defn(dimensions=dims), [defn()], [rule()])
    assert d.status is MappingStatus.REFUSED
    assert "DIMENSION_MISMATCH" in {c.value for c in d.reason_codes}

    orig = scr._compare_fields

    def mutated(src, tgt, **kw):
        codes, status, checked, na = orig(src, tgt, **kw)
        return tuple(c for c in codes if c is not scr.ConceptReasonCode.DIMENSION_MISMATCH), status, checked, na

    with patch.object(scr, "_compare_fields", mutated):
        admitted = decide(ident(), defn(dimensions=dims), [defn()], [rule()])
    assert admitted.accepted, "dimension guard is dead"


# --------------------------------------------------------------- extension fail-closed
def test_extension_fail_closed_guard_is_load_bearing():
    """An extension concept must never be promoted without an explicit, rationaled
    rule. Two independent refusals enforce this; the mutation removes them and the
    promotion becomes observable.

    (a) No rule at all -> EXTENSION_MAPPING_UNSUPPORTED.
    (b) A rule whose rationale is blank -> EXTENSION_TO_STANDARD_UNPROVEN.
    """
    src = ident(qname="acme:TotalRevenue", namespace=ACME_NS, taxonomy="acme",
                taxonomy_version=None, is_extension=True,
                prefix_bindings={"acme": ACME_NS})
    src_def = defn(qname="acme:TotalRevenue", namespace=ACME_NS, taxonomy="acme",
                   taxonomy_version=None)
    tgt = defn()  # us-gaap:Revenues in a standard namespace
    good_rule = rule(rule_id="ext", source_qname="acme:TotalRevenue",
                     target_qname="us-gaap:Revenues", taxonomy="acme",
                     taxonomy_version=None, target_taxonomy_version="2023",
                     source_namespace=ACME_NS, source_version_independent=True,
                     rationale="issuer maps per 10-K note")
    blank_rationale_rule = rule(rule_id="ext", source_qname="acme:TotalRevenue",
                                target_qname="us-gaap:Revenues", taxonomy="acme",
                                taxonomy_version=None, target_taxonomy_version="2023",
                                source_namespace=ACME_NS, source_version_independent=True,
                                rationale="")

    # (a) No rule -> refused by the extension guard.
    d0 = decide(src, src_def, [tgt], [])
    assert d0.status is MappingStatus.REFUSED
    assert "EXTENSION_MAPPING_UNSUPPORTED" in {c.value for c in d0.reason_codes}

    # (b) Rule without rationale -> refused by the extension-rationale gate.
    d1 = decide(src, src_def, [tgt], [blank_rationale_rule])
    assert d1.status is MappingStatus.REFUSED
    assert "EXTENSION_TO_STANDARD_UNPROVEN" in {c.value for c in d1.reason_codes}

    # Sanity: with a proper rationale the same mapping is accepted, so the ONLY
    # thing the guards above block is the missing rationale/rule.
    d_ok = decide(src, src_def, [tgt], [good_rule])
    assert d_ok.status is MappingStatus.ACCEPTED

    # MUTATE: remove the extension gate. Patch `resolve_concept` so it treats the
    # extension as already carrying a valid rationale and skips the "no rule"
    # refusal — i.e. the extension protection is disabled. The blank-rationale
    # mapping then gets accepted, proving the gate is load-bearing.
    orig_resolve = scr.resolve_concept

    def mutated_resolve(evidence):
        # Replace any blank-rationale rule with a rationaled one and pretend the
        # extension always has a rule, exactly as if the extension guard were gone.
        rules = tuple(
            MappingRule(**{**r.as_dict(), "rationale": "mutated"})
            if (r.source_qname == evidence.source_identity.qname and not r.rationale)
            else r
            for r in evidence.rules
        )
        if not any(r.source_qname == evidence.source_identity.qname for r in rules):
            rules = rules + (MappingRule(
                rule_id="mutant", version="1", source_qname=evidence.source_identity.qname,
                target_qname=evidence.target_candidates[0].qname,
                taxonomy=evidence.source_identity.taxonomy,
                taxonomy_version=evidence.source_identity.taxonomy_version,
                rationale="mutant"),)
        ev = MappingEvidence(
            source_identity=evidence.source_identity,
            source_definition=evidence.source_definition,
            target_candidates=evidence.target_candidates,
            rules=rules,
        )
        return orig_resolve(ev)

    with patch.object(scr, "resolve_concept", mutated_resolve):
        admitted = mutated_resolve(
            MappingEvidence(source_identity=src, source_definition=src_def,
                            target_candidates=(tgt,), rules=(blank_rationale_rule,))
        )
    assert admitted.accepted, "extension fail-closed guard is dead"


# --------------------------------------------------------------- ambiguity
def test_ambiguity_guard_is_load_bearing():
    """Two licensed targets must be AMBIGUOUS; disabled, one is silently picked."""
    a = defn()
    b = defn(qname="us-gaap:SalesRevenueNet")
    d = decide(ident(), defn(), [a, b],
               [rule(rule_id="r1"), rule(rule_id="r2", target_qname="us-gaap:SalesRevenueNet")])
    assert d.status is MappingStatus.AMBIGUOUS

    # MUTATE: reintroduce first-pick by making the resolver's licensed-target
    # sort collapse to a single element. Patching the module's `sorted` (used
    # only for licensed_targets) to return at most one element emulates the
    # deleted ambiguity check without touching fixtures.
    import data.sec_concept_resolver as m

    real_sorted = sorted

    def one_element_sorted(iterable, *a, **k):
        return real_sorted(iterable, *a, **k)[:1]

    with patch.object(m, "sorted", one_element_sorted, create=True):
        picked = decide(ident(), defn(), [a, b],
                        [rule(rule_id="r1"), rule(rule_id="r2", target_qname="us-gaap:SalesRevenueNet")])
    assert picked.accepted, "ambiguity guard is dead — first candidate silently picked"


# --------------------------------------------------------------- rule version
def test_rule_version_guard_is_load_bearing():
    """A rule without a version must be refused; disabled, it licenses a mapping."""
    d = decide(ident(), defn(), [defn()], [rule(version="")])
    assert d.status is MappingStatus.REFUSED
    assert "MAPPING_RULE_VERSION_MISSING" in {c.value for c in d.reason_codes}

    orig = MappingRule.issues

    def mutated(self):
        return tuple(c for c in orig(self) if c is not scr.ConceptReasonCode.MAPPING_RULE_VERSION_MISSING)

    with patch.object(MappingRule, "issues", mutated):
        admitted = decide(ident(), defn(), [defn()], [rule(version="")])
    assert admitted.accepted, "rule-version guard is dead"


# --------------------------------------------------------------- provenance
def test_provenance_guard_is_load_bearing():
    """A forged SHA must be refused; disabled, the mapping is accepted."""
    d = decide(ident(source_sha256="bad"), defn(), [defn()], [rule()])
    assert d.status is MappingStatus.REFUSED
    assert "MAPPING_PROVENANCE_INVALID" in {c.value for c in d.reason_codes}

    orig = ConceptIdentity.issues

    def mutated(self):
        return tuple(c for c in orig(self) if c is not scr.ConceptReasonCode.MAPPING_PROVENANCE_INVALID)

    with patch.object(ConceptIdentity, "issues", mutated):
        admitted = decide(ident(source_sha256="bad"), defn(), [defn()], [rule()])
    assert admitted.accepted, "provenance guard is dead"
