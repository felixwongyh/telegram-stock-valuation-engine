"""T18-A03-M3-FIX6 — mutation tests for the FIX-S guards (patch-based).

Each test disables exactly one *production* guard in ``data.sec_concept_resolver``
and asserts that the defect the guard prevents then becomes observable.

Guards covered:
  * FIX-S  ``_freeze_optional_str``   — snapshot non-string single-valued fields
  * FIX-S  ``_freeze_extension_flag`` — strict bool, no truthiness coercion
  * FIX-S  ``ConceptIdentity.__post_init__`` — snapshot application (caller refs)
  * FIX-S  ``MappingDecision.__post_init__`` — deep-freeze caller-owned evidence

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
    MappingDecision,
    MappingEvidence,
    MappingStatus,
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


def decide(i):
    return resolve_concept(MappingEvidence(source_identity=i, source_definition=defn(),
                                           target_candidates=(defn(),), rules=()))


def codes(decision):
    return {c.value for c in decision.reason_codes}


# ===========================================================================
# FIX-S — snapshot of non-string single-valued fields
# ===========================================================================
def test_s_string_field_snapshot_guard_is_load_bearing():
    """If _freeze_optional_str is a no-op, a mutable qname is retained by
    reference; mutating it after a REFUSED decision changes the stored identity
    that the decision points at."""
    raw = ["us-gaap:Revenues"]
    with patch.object(scr, "_freeze_optional_str", lambda v: v):
        leaked = ident(qname=raw)
        assert leaked.qname is raw, "mutant did not retain caller object"
        d = decide(leaked)
        raw.append("evil")
        # With the guard removed the stored qname IS the mutated list: the
        # identity the decision retains has drifted from validation time.
        assert d.source.qname is raw
        assert d.source.qname == ["us-gaap:Revenues", "evil"], (
            "FIX-S string-field snapshot guard is dead")


def test_s_snapshot_disabled_is_observable_via_source_evidence():
    raw = ["e"]
    with patch.object(scr, "_freeze_optional_str", lambda v: v):
        leaked = ident(source_evidence_id=raw)
        d = decide(leaked)
        raw.append("evil")
        # The stored field is now the caller's list (not the string "e").
        assert d.source.source_evidence_id is raw
        assert d.source.source_evidence_id == ["e", "evil"], (
            "FIX-S provenance snapshot guard is dead")


# ===========================================================================
# FIX-S — strict bool for is_extension (no truthiness)
# ===========================================================================
def test_s_extension_flag_guard_is_load_bearing():
    # A real bool is fine.
    assert ident(is_extension=True).issues() == ()
    # MUTATE: accept anything truthy instead of a strict bool.
    with patch.object(scr, "_freeze_extension_flag", lambda v: bool(v)):
        coerced = ident(is_extension="false")
    # bool("false") is True -> silently accepted; the guard is what prevents this.
    assert coerced.is_extension is True, "FIX-S is_extension strict-bool guard is dead"
    assert coerced.issues() == ()


# ===========================================================================
# FIX-S — __post_init__ applies the snapshots
# ===========================================================================
def test_s_post_init_guard_is_load_bearing():
    raw = ["us-gaap:Revenues"]
    # MUTATE: skip snapshotting entirely (leave caller references in place).
    with patch.object(ConceptIdentity, "__post_init__", lambda self: None):
        leaked = ident(qname=raw)
        assert leaked.qname is raw
        raw.append("evil")
        assert leaked.qname == ["us-gaap:Revenues", "evil"], (
            "FIX-S __post_init__ snapshot guard is dead")


# ===========================================================================
# FIX-S — MappingDecision deep-freezes caller-owned evidence
# ===========================================================================
def test_s_mapping_decision_deep_freeze_guard_is_load_bearing():
    rule = {"k": ["v"]}
    md = MappingDecision(source=ident(), status=MappingStatus.REFUSED, rule=rule)
    before = md.as_dict()["rule"]
    fp = md.fingerprint()
    rule["k"].append("X")
    # Real guard: mutation of the caller dict does not reach the decision.
    assert md.as_dict()["rule"] == before
    assert md.fingerprint() == fp

    # MUTATE: skip deep-freeze -> the decision now shares the caller's structure.
    with patch.object(MappingDecision, "__post_init__", lambda self: None):
        rule2 = {"k": ["v"]}
        md2 = MappingDecision(source=ident(), status=MappingStatus.REFUSED, rule=rule2)
        rule2["k"].append("X")
        assert md2.as_dict()["rule"] == {"k": ["v", "X"]}, (
            "FIX-S MappingDecision deep-freeze guard is dead")
