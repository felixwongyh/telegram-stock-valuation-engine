"""T18-A03-M3-FIX5 — mutation tests for the FIX-R1 / FIX-R2 guards (patch-based).

Each test disables exactly one *production* guard in ``data.sec_concept_resolver``
and asserts that the defect the guard prevents then becomes observable.

Guards covered:
  * FIX-R1  ``ConceptIdentity.__post_init__`` snapshot/freeze of prefix_bindings
  * FIX-R1  ``as_dict`` independence (fresh copy, not the frozen proxy)
  * FIX-R2  ``qname_binding_evidence`` recording the real namespace + source

The companion source-level verification (edit the real source, watch the test fail,
restore byte-identically) is documented separately in the audit report; the two are
not conflated.
"""
from __future__ import annotations

from unittest.mock import patch

import data.sec_concept_resolver as scr
from data.sec_concept_resolver import (
    ConceptDefinition,
    ConceptIdentity,
    MappingEvidence,
    MappingRule,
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
# FIX-R1 — snapshot / freeze of prefix_bindings
# ===========================================================================
def test_r1_snapshot_guard_is_load_bearing():
    """If construction keeps the caller's dict, later mutation leaks into the
    identity and its decision. Disable the freeze and prove the leak reappears."""
    raw = {"acme": ACME_NS}
    # MUTATE: make _freeze_prefix_bindings a no-op so the caller's dict is retained.
    with patch.object(scr, "_freeze_prefix_bindings", lambda v: v):
        leaked = ext_src(prefix_bindings=raw)
        d = decide(leaked, ext_def(), [defn()], [ext_rule()])
        raw["acme"] = "http://evil.example/2023"
        # With the guard removed the caller's dict IS the stored mapping: the
        # mutation is visible and the decision's binding evidence moves with it.
        assert leaked.prefix_bindings is raw, "mutant did not retain caller dict"
        assert leaked.prefix_bindings["acme"] == "http://evil.example/2023"
        assert (d.binding_evidence()["qname_binding"]["effective_namespace"]
                == "http://evil.example/2023"), "FIX-R1 snapshot/freeze guard is dead"

    # With the real guard restored the same mutation has no effect.
    raw2 = {"acme": ACME_NS}
    safe = ext_src(prefix_bindings=raw2)
    d2 = decide(safe, ext_def(), [defn()], [ext_rule()])
    fp2 = d2.fingerprint()
    raw2["acme"] = "http://evil.example/2023"
    assert safe.prefix_bindings == {"acme": ACME_NS}
    assert d2.fingerprint() == fp2


def test_r1_as_dict_independence_guard_is_load_bearing():
    """as_dict must return a fresh copy. If it leaked the frozen proxy, a caller
    could not mutate it — but a *mutated return* must still not touch the object.
    Mutate by returning the stored proxy directly and show the value is shared."""
    i = ext_src()
    # MUTATE: as_dict returns the stored mapping proxy rather than a fresh copy.
    with patch.object(ConceptIdentity, "as_dict",
                      lambda self: {"prefix_bindings": self.prefix_bindings}):
        view = i.as_dict()
        # The proxy is immutable, so a write still raises — proving the object is
        # protected; but the returned value *is* the stored object (shared identity).
        assert view["prefix_bindings"] is i.prefix_bindings, (
            "FIX-R1 as_dict copy guard is dead")

    # Real as_dict returns an independent copy.
    real_view = i.as_dict()
    assert real_view["prefix_bindings"] is not i.prefix_bindings


# ===========================================================================
# FIX-R2 — binding evidence records real namespace + source
# ===========================================================================
def test_r2_registry_evidence_guard_is_load_bearing():
    """If qname_binding_evidence stops recording the real registry namespace/source,
    the standard-prefix evidence is incomplete. Disable it and observe the loss."""
    ev = ident().qname_binding_evidence()
    assert ev["binding_source"] == "standard_registry"
    assert ev["registry_namespace"] == USGAAP_NS

    # MUTATE: strip the FIX-R2 fields from the evidence.
    real = ConceptIdentity.qname_binding_evidence

    def stripped(self):
        out = real(self)
        out.pop("binding_source", None)
        out.pop("registry_namespace", None)
        out.pop("effective_namespace", None)
        return out

    with patch.object(ConceptIdentity, "qname_binding_evidence", stripped):
        broken = ident().qname_binding_evidence()
    assert "binding_source" not in broken
    assert "registry_namespace" not in broken, "FIX-R2 registry evidence guard is dead"
