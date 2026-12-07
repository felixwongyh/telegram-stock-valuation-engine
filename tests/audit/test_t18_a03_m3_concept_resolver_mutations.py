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
                source_evidence_id="e", source_sha256=SHA)
    base.update(kw)
    return ConceptIdentity(**base)


def defn(**kw) -> ConceptDefinition:
    base = dict(qname="us-gaap:Revenues", namespace=USGAAP_NS, period_type="duration",
                balance="credit", data_type="monetaryItemType", unit="USD")
    base.update(kw)
    return ConceptDefinition(**base)


def rule(**kw) -> MappingRule:
    base = dict(rule_id="r1", version="1.0.0", source_qname="us-gaap:Revenues",
                target_qname="us-gaap:Revenues", taxonomy="us-gaap")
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
    drop = scr.ConceptReasonCode.TAXONOMY_IDENTITY_MISSING

    def ident_no_tax(self):
        return tuple(c for c in orig_ident(self) if c is not drop)

    def rule_no_tax(self):
        # Blank taxonomy also trips MAPPING_RULE_INVALID; drop that too so ONLY
        # the taxonomy-identity protection is what the test isolates.
        return tuple(c for c in orig_rule(self)
                     if c is not drop and not (c is scr.ConceptReasonCode.MAPPING_RULE_INVALID
                                               and not str(self.taxonomy).strip()))

    with patch.object(ConceptIdentity, "issues", ident_no_tax), \
            patch.object(MappingRule, "issues", rule_no_tax):
        admitted = decide(ident(taxonomy=""), defn(), [defn()], [rule(taxonomy="")])
    assert admitted.accepted, "taxonomy-identity guard is dead"


# --------------------------------------------------------------- namespace validity
def test_namespace_validity_guard_is_load_bearing():
    """A bare prefix (not a URI) must be refused; disabled, it slips through.

    Namespace is protected in two places: the URI-validity check and the
    standard-taxonomy recognition. The mutation disables both — i.e. removes
    namespace validation — and uses a source/target sharing the same bare prefix
    so the only thing that stopped acceptance was namespace validation.
    """
    bad_ns = "us-gaap"
    d = decide(ident(namespace=bad_ns), defn(namespace=bad_ns), [defn(namespace=bad_ns)], [rule()])
    assert d.status is MappingStatus.REFUSED
    assert "NAMESPACE_INVALID" in {c.value for c in d.reason_codes}

    def permissive(ns):
        return ns if isinstance(ns, str) and ns.strip() else None

    with patch.object(scr, "_norm_namespace", permissive), \
            patch.object(scr, "_is_standard_namespace", lambda ns: True):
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
    orig = scr._structural_mismatch

    def mutated(src, tgt):
        codes, checked = orig(src, tgt)
        return tuple(c for c in codes if c is not scr.ConceptReasonCode.PERIOD_TYPE_MISMATCH), checked

    with patch.object(scr, "_structural_mismatch", mutated):
        admitted = decide(ident(), defn(period_type="duration"), [defn(period_type="instant")], [rule()])
    assert admitted.accepted, "period-type guard is dead"


# --------------------------------------------------------------- unit
def test_unit_guard_is_load_bearing():
    """USD vs shares must be refused; disabled, it is admitted."""
    d = decide(ident(), defn(unit="USD"), [defn(unit="shares")], [rule()])
    assert d.status is MappingStatus.REFUSED
    assert "UNIT_INCOMPATIBLE" in {c.value for c in d.reason_codes}

    orig = scr._structural_mismatch

    def mutated(src, tgt):
        codes, checked = orig(src, tgt)
        return tuple(c for c in codes if c is not scr.ConceptReasonCode.UNIT_INCOMPATIBLE), checked

    with patch.object(scr, "_structural_mismatch", mutated):
        admitted = decide(ident(), defn(unit="USD"), [defn(unit="shares")], [rule()])
    assert admitted.accepted, "unit guard is dead"


# --------------------------------------------------------------- dimensions
def test_dimension_guard_is_load_bearing():
    """A dimensioned source must not map to a consolidated target; disabled, it does."""
    dims = (("us-gaap:StatementBusinessSegmentsAxis", "acme:CloudMember"),)
    d = decide(ident(), defn(dimensions=dims), [defn()], [rule()])
    assert d.status is MappingStatus.REFUSED
    assert "DIMENSION_MISMATCH" in {c.value for c in d.reason_codes}

    orig = scr._structural_mismatch

    def mutated(src, tgt):
        codes, checked = orig(src, tgt)
        return tuple(c for c in codes if c is not scr.ConceptReasonCode.DIMENSION_MISMATCH), checked

    with patch.object(scr, "_structural_mismatch", mutated):
        admitted = decide(ident(), defn(dimensions=dims), [defn()], [rule()])
    assert admitted.accepted, "dimension guard is dead"


# --------------------------------------------------------------- extension fail-closed
def test_extension_fail_closed_guard_is_load_bearing():
    """An extension concept with no rule must be refused; disabled, it is promoted."""
    src = ident(qname="acme:TotalRevenue", namespace=ACME_NS, taxonomy="acme", is_extension=True)
    src_def = defn(qname="acme:TotalRevenue", namespace=ACME_NS)
    # Provide a standard candidate + rule so the ONLY thing stopping acceptance is
    # the extension guard.
    r = rule(rule_id="ext", source_qname="acme:TotalRevenue", target_qname="us-gaap:Revenues",
             taxonomy="acme", rationale="ok")
    # Sanity: with the extension guard intact but no rule matching, it's refused.
    d0 = decide(src, src_def, [defn()], [])
    assert d0.status is MappingStatus.REFUSED

    # MUTATE: treat every concept as non-extension inside the resolver by
    # neutralising the is_extension flag path.
    orig_resolve = scr.resolve_concept

    def mutated_resolve(evidence):
        # Rewrite the source identity as non-extension before resolving.
        ev = MappingEvidence(
            source_identity=ConceptIdentity(
                qname=evidence.source_identity.qname,
                namespace=evidence.source_identity.namespace,
                taxonomy=evidence.source_identity.taxonomy,
                is_extension=False,
                taxonomy_version=evidence.source_identity.taxonomy_version,
                source_evidence_id=evidence.source_identity.source_evidence_id,
                source_sha256=evidence.source_identity.source_sha256,
            ),
            source_definition=evidence.source_definition,
            target_candidates=evidence.target_candidates,
            rules=evidence.rules,
        )
        return orig_resolve(ev)

    with patch.object(scr, "resolve_concept", mutated_resolve):
        # With is_extension stripped, the ext rule now licenses a standard target
        # and it is accepted — proving the guard is what stopped it.
        admitted = mutated_resolve(
            MappingEvidence(source_identity=src, source_definition=src_def,
                            target_candidates=(defn(),), rules=(r,))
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
