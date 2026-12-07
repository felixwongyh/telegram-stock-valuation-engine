"""T18-A03-M3-FIX6 — adversarial tests for finding S.

S: ``ConceptIdentity`` was only partially immutable. FIX5 froze ``prefix_bindings``
but the other fields (declared ``str``/``bool``) still accepted mutable runtime
objects by reference, and a non-``str`` ``taxonomy_version`` was silently coerced
by the year-binding check. So an already-returned REFUSED decision's evidence or
fingerprint could change after validation, and ``hash``/``eq`` could raise
``TypeError`` on unhashable fields.

FIX6 snapshots every field at construction into a validated immutable value or an
invalid sentinel; malformed values fail closed with stable reason codes and never
raise; ``as_dict``/``qname_binding_evidence`` are always JSON-safe; ``__eq__`` and
``__hash__`` never raise; and ``MappingDecision`` keeps the exact immutable source
identity used during validation.

Groups A-H below mirror the review request. Additive only; no prior assertion is
weakened.
"""
from __future__ import annotations

import json

import pytest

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


def decide(i, d=None, cands=None, rules=()):
    return resolve_concept(MappingEvidence(
        source_identity=i,
        source_definition=d if d is not None else defn(),
        target_candidates=tuple(cands if cands is not None else (defn(),)),
        rules=tuple(rules)))


def codes(decision):
    return {c.value for c in decision.reason_codes}


def assert_stable(decision, mutate):
    """Capture evidence, run ``mutate``, assert nothing about the decision moved."""
    before = decision.as_dict()
    before_fp = decision.fingerprint()
    mutate()
    assert decision.as_dict() == before, "decision evidence changed after mutation"
    assert decision.fingerprint() == before_fp, "decision fingerprint changed"
    # And it must always serialise.
    json.dumps(decision.as_dict())


# ===========================================================================
# A — mutable QName
# ===========================================================================
def test_a_mutable_qname_refuses_and_is_stable():
    raw = ["us-gaap:Revenues"]
    i = ident(qname=raw)
    assert i.qname is scr._INVALID
    d = decide(i)
    assert d.status is MappingStatus.REFUSED
    assert "CONCEPT_QNAME_MALFORMED" in codes(d)
    assert_stable(d, lambda: raw.append("evil:Evil"))


def test_a_mutable_qname_dict_is_refused():
    raw = {"q": "us-gaap:Revenues"}
    d = decide(ident(qname=raw))
    assert d.status is MappingStatus.REFUSED
    assert "CONCEPT_QNAME_MALFORMED" in codes(d)


# ===========================================================================
# B — mutable namespace
# ===========================================================================
def test_b_mutable_namespace_refuses_and_is_stable():
    raw = [USGAAP_NS]
    i = ident(namespace=raw)
    assert i.namespace is scr._INVALID
    d = decide(i)
    assert d.status is MappingStatus.REFUSED
    assert "NAMESPACE_INVALID" in codes(d)
    assert_stable(d, lambda: raw.__setitem__(0, "http://evil.example/2023"))


def test_b_mutable_namespace_object_is_refused():
    class Mutable:
        uri = USGAAP_NS

    d = decide(ident(namespace=Mutable()))
    assert d.status is MappingStatus.REFUSED
    assert "NAMESPACE_INVALID" in codes(d)


# ===========================================================================
# C — mutable taxonomy / version (tested independently)
# ===========================================================================
def test_c_mutable_taxonomy_refuses_and_is_stable():
    raw = ["us-gaap"]
    i = ident(taxonomy=raw)
    assert i.taxonomy is scr._INVALID
    d = decide(i)
    assert d.status is MappingStatus.REFUSED
    assert "TAXONOMY_IDENTITY_MISSING" in codes(d)
    assert_stable(d, lambda: raw.append("evil"))


def test_c_mutable_version_list_is_refused_not_mismatched():
    raw = ["2023"]
    i = ident(taxonomy_version=raw)
    assert i.taxonomy_version is scr._INVALID
    d = decide(i)
    assert d.status is MappingStatus.REFUSED
    assert "TAXONOMY_VERSION_MISMATCH" in codes(d)
    assert_stable(d, lambda: raw.append("2099"))


@pytest.mark.parametrize("bad", [2023, True, {"v": "2023"}, ["2023"], 2023.0])
def test_c_non_string_version_never_coerced(bad):
    # The old code did str(bad).strip() and could silently accept e.g. 2023.
    i = ident(taxonomy_version=bad)
    assert i.taxonomy_version is scr._INVALID
    d = decide(i)
    assert d.status is MappingStatus.REFUSED
    assert "TAXONOMY_VERSION_MISMATCH" in codes(d)


# ===========================================================================
# D — mutable provenance fields
# ===========================================================================
def test_d_mutable_source_evidence_id_refuses_and_is_stable():
    raw = ["e"]
    i = ident(source_evidence_id=raw)
    assert i.source_evidence_id is scr._INVALID
    d = decide(i)
    assert d.status is MappingStatus.REFUSED
    assert "MAPPING_PROVENANCE_INVALID" in codes(d)
    assert_stable(d, lambda: raw.append("x"))


def test_d_mutable_source_sha256_refuses_and_is_stable():
    raw = [SHA]
    i = ident(source_sha256=raw)
    assert i.source_sha256 is scr._INVALID
    d = decide(i)
    assert d.status is MappingStatus.REFUSED
    assert "MAPPING_PROVENANCE_INVALID" in codes(d)
    assert_stable(d, lambda: raw.__setitem__(0, "b" * 64))


def test_d_no_mutable_reference_leaks_into_evidence():
    raw = ["e"]
    i = ident(source_evidence_id=raw)
    d = decide(i)
    # The decision's source snapshot must not carry the list anywhere.
    dumped = json.dumps(d.as_dict())
    assert "['e']" not in dumped
    assert d.as_dict()["source"]["source_evidence_id"] is None


# ===========================================================================
# E — invalid is_extension (list, dict, integer, string) — no truthiness
# ===========================================================================
@pytest.mark.parametrize("bad", [[], [True], {}, {"x": 1}, 0, 1, "true", "false", "1", 1.0])
def test_e_invalid_is_extension_never_truthy_coerced(bad):
    i = ident(is_extension=bad)
    assert i.is_extension is scr._INVALID
    d = decide(i)
    assert d.status is MappingStatus.REFUSED
    assert "MAPPING_PROVENANCE_INVALID" in codes(d)


def test_e_real_bool_still_accepted():
    # A genuine bool is not rejected (regression guard against over-strictness).
    assert ident(is_extension=False).issues() == ()
    assert ident(is_extension=True).issues() == ()


# ===========================================================================
# F — hash / equality never raise, deterministic
# ===========================================================================
@pytest.mark.parametrize("field,bad", [
    ("qname", ["us-gaap:Revenues"]),
    ("namespace", [USGAAP_NS]),
    ("taxonomy", ["us-gaap"]),
    ("taxonomy_version", ["2023"]),
    ("source_evidence_id", ["e"]),
    ("source_sha256", [SHA]),
    ("is_extension", [True]),
    ("prefix_bindings", ["not-a-mapping"]),
])
def test_f_hash_and_equality_never_raise(field, bad):
    i = ident(**{field: bad})
    h1 = hash(i)              # must not raise
    h2 = hash(ident(**{field: bad}))
    assert isinstance(h1, int)
    assert h1 == h2           # deterministic across equal malformed identities
    assert i == ident(**{field: bad})
    assert not (i != ident(**{field: bad}))
    # Comparing against a non-identity returns NotImplemented -> False, no raise.
    assert (i == object()) is False


def test_f_equality_hash_stable_after_source_mutation():
    raw = ["us-gaap:Revenues"]
    i = ident(qname=raw)
    h = hash(i)
    raw.append("evil")
    assert hash(i) == h
    assert i == ident(qname=["us-gaap:Revenues"])


# ===========================================================================
# G — accepted and refused decisions stable after mutating every input
# ===========================================================================
def test_g_refused_decision_stable_after_mutating_all_inputs():
    qn = ["us-gaap:Revenues"]
    ns = [USGAAP_NS]
    tx = ["us-gaap"]
    tv = ["2023"]
    ev = ["e"]
    sh = [SHA]
    ie = [False]
    pb = {"us-gaap": USGAAP_NS}
    i = ident(qname=qn, namespace=ns, taxonomy=tx, taxonomy_version=tv,
              source_evidence_id=ev, source_sha256=sh, is_extension=ie,
              prefix_bindings=pb)
    d = decide(i)
    assert d.status is MappingStatus.REFUSED

    def mutate_everything():
        qn.append("evil")
        ns.append("evil")
        tx.append("evil")
        tv.append("evil")
        ev.append("evil")
        sh.append("evil")
        ie.append(True)
        pb["us-gaap"] = "http://evil.example/2023"

    assert_stable(d, mutate_everything)


def test_g_accepted_decision_stable_after_mutating_inputs():
    pb = {"acme": "http://acme.example/2023"}
    i = ident(qname="acme:TotalRevenue", namespace="http://acme.example/2023",
              taxonomy="acme", taxonomy_version=None, is_extension=True,
              prefix_bindings=pb)
    from data.sec_concept_resolver import MappingRule
    rule = MappingRule(rule_id="ext", version="1", source_qname="acme:TotalRevenue",
                       target_qname="us-gaap:Revenues", taxonomy="acme",
                       taxonomy_version=None, target_taxonomy_version="2023",
                       source_namespace="http://acme.example/2023",
                       source_version_independent=True, rationale="issuer maps")
    d = resolve_concept(MappingEvidence(
        source_identity=i,
        source_definition=defn(qname="acme:TotalRevenue", namespace="http://acme.example/2023",
                               taxonomy="acme", taxonomy_version=None),
        target_candidates=(defn(),), rules=(rule,)))
    assert d.status in (MappingStatus.ACCEPTED, MappingStatus.EXACT)

    assert_stable(d, lambda: pb.__setitem__("acme", "http://evil.example/2023"))


# ===========================================================================
# H — serialization independence
# ===========================================================================
def test_h_as_dict_is_json_safe_for_malformed_identity():
    for field, bad in [("qname", ["x"]), ("namespace", {"a": 1}),
                       ("taxonomy", ["t"]), ("taxonomy_version", 2023),
                       ("is_extension", "true"), ("prefix_bindings", ["x"])]:
        i = ident(**{field: bad})
        payload = i.as_dict()
        json.dumps(payload)  # must not raise
        # qname_binding_evidence must also be JSON-safe.
        json.dumps(i.qname_binding_evidence())


def test_h_mutating_as_dict_output_does_not_affect_identity_or_decision():
    i = ident()
    d = decide(i)
    view = i.as_dict()
    view["qname"] = "evil:Evil"
    view["namespace"] = "http://evil.example/2023"
    dec_view = d.as_dict()
    dec_view["source"]["qname"] = "evil:Evil"
    dec_view["source_definition"]["unit"] = "EVIL"
    assert i.qname == "us-gaap:Revenues"
    assert d.as_dict()["source"]["qname"] == "us-gaap:Revenues"
    assert d.as_dict()["source_definition"]["unit"] == "USD"


def test_h_as_dict_fresh_copy_each_call():
    i = ident()
    a, b = i.as_dict(), i.as_dict()
    assert a == b and a is not b


# ===========================================================================
# MappingDecision preserves the exact immutable source identity
# ===========================================================================
def test_mapping_decision_source_is_the_identity_object():
    i = ident()
    d = decide(i)
    assert d.source is i
    assert d.as_dict()["source"] == i.as_dict()


def test_mapping_decision_deep_freezes_caller_owned_nested_evidence():
    rule = {"k": ["v"]}
    md = MappingDecision(source=ident(), status=MappingStatus.REFUSED, rule=rule)
    before = md.as_dict()["rule"]
    fp = md.fingerprint()
    rule["k"].append("X")
    assert md.as_dict()["rule"] == before
    assert md.fingerprint() == fp


# ===========================================================================
# I — hostile str subclasses cannot break hash/eq/serialization
# ===========================================================================
class _EvilStr(str):
    def __hash__(self):  # noqa: D401 - deliberately hostile
        raise TypeError("boom")

    def __eq__(self, other):
        raise TypeError("boom")

    def __ne__(self, other):
        raise TypeError("boom")

    def __str__(self):
        raise TypeError("boom")


@pytest.mark.parametrize("field", [
    "qname", "namespace", "taxonomy", "taxonomy_version",
    "source_evidence_id", "source_sha256",
])
def test_i_str_subclass_normalised_to_plain_str(field):
    kw = dict(qname="us-gaap:Revenues", namespace=USGAAP_NS, taxonomy="us-gaap",
              taxonomy_version="2023", source_evidence_id="e", source_sha256=SHA)
    kw[field] = _EvilStr(kw[field])
    i = ConceptIdentity(**kw)
    # Snapshot is a plain str, not the hostile subclass.
    assert type(getattr(i, field)) is str
    assert isinstance(hash(i), int)      # never raises
    assert (i == i) is True              # never raises
    json.dumps(i.as_dict())              # never raises


def test_i_hostile_bindings_keys_values_normalised():
    from collections.abc import Mapping

    class _EvilMapping(Mapping):
        def __init__(self, items):
            self._i = items

        def __getitem__(self, k):
            return dict(self._i)[k]

        def __iter__(self):
            return iter([k for k, _ in self._i])

        def __len__(self):
            return len(self._i)

        def items(self):
            return iter(self._i)

    m = _EvilMapping([(_EvilStr("acme"), _EvilStr("http://acme.example/2023"))])
    i = ident(qname="acme:X", namespace="http://acme.example/2023",
              taxonomy="acme", taxonomy_version=None, prefix_bindings=m)
    assert dict(i.prefix_bindings) == {"acme": "http://acme.example/2023"}
    assert type(next(iter(i.prefix_bindings))) is str
    assert type(i.prefix_bindings["acme"]) is str
    assert isinstance(hash(i), int)
    json.dumps(i.as_dict())
