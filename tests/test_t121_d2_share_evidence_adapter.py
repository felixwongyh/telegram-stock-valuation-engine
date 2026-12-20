"""T121 — D2 ShareFact → Evidence observation adapter tests.

Positive: a genuine D1-backed ``ShareCountEvidence(qualified=True)`` becomes a faithful
``FilingFactObservation``. Negative: every trust check fails closed. Mutation: neutering
the read-side provenance gate lets a tampered provenance through, proving it is necessary.
Regression: D2 alone never produces a positive Qualification; T66/D1 paths untouched.
"""
from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace

from analysis.share_count_evidence import ShareBasis, ShareCountEvidence
from analysis.share_evidence_adapter import (
    SHARES_OUTSTANDING_INPUT,
    share_evidence_to_observation,
)
from analysis.valuation_qualification import (
    ValuationEvidenceContext,
    qualify_valuation_inputs,
)
from data.filing_facts import FilingFactObservation
from tests.test_t108_share_fact_producer import _CUTOFF_OK
from tests.test_t115_share_evidence_bridge import _bridged, _evidence


def _obs(monkeypatch):
    fact = _bridged(monkeypatch)
    return fact, _evidence(fact)


class TestPositive:
    def test_genuine_qualified_evidence_produces_observation(self, monkeypatch):
        fact, evidence = _obs(monkeypatch)
        assert isinstance(evidence, ShareCountEvidence) and evidence.qualified is True
        r = share_evidence_to_observation(evidence, fact)
        assert r.ok is True
        assert r.input_name == SHARES_OUTSTANDING_INPUT
        assert isinstance(r.observation, FilingFactObservation)

    def test_value_preserved_exactly(self, monkeypatch):
        fact, evidence = _obs(monkeypatch)
        r = share_evidence_to_observation(evidence, fact)
        assert r.observation.value == evidence.value == fact.value

    def test_metric_basis_scope_provenance_preserved(self, monkeypatch):
        fact, evidence = _obs(monkeypatch)
        r = share_evidence_to_observation(evidence, fact)
        o = r.observation
        assert o.concept == fact.concept
        assert o.unit == fact.unit
        assert o.provenance.cik == evidence.cik
        assert o.accession_number == "0000320193-24-000123"          # dashed form
        assert o.period_end.isoformat() == fact.period_end
        assert o.filed.isoformat() == fact.filing_date
        assert o.provenance.source_sha256 == fact.provenance.phase_c.payload_sha256
        assert o.provenance.dimensions == ()                         # issuer-wide
        assert r.basis == evidence.basis and r.scope == evidence.scope

    def test_period_end_basis_is_supported(self, monkeypatch):
        fact, evidence = _obs(monkeypatch)
        assert evidence.basis == ShareBasis.POINT_IN_TIME_OUTSTANDING.value
        assert share_evidence_to_observation(evidence, fact).ok is True


class TestNegative:
    def test_unqualified_evidence_rejected(self, monkeypatch):
        fact, evidence = _obs(monkeypatch)
        r = share_evidence_to_observation(replace(evidence, qualified=False), fact)
        assert r.ok is False and "EVIDENCE_NOT_QUALIFIED" in r.reasons

    def test_non_evidence_rejected(self, monkeypatch):
        fact, _ = _obs(monkeypatch)
        r = share_evidence_to_observation(SimpleNamespace(qualified=True), fact)
        assert r.ok is False and "EVIDENCE_TYPE_INVALID" in r.reasons

    def test_missing_provenance_rejected(self, monkeypatch):
        fact, evidence = _obs(monkeypatch)
        r = share_evidence_to_observation(evidence, replace(fact, provenance=None))
        assert r.ok is False and "PROVENANCE_MISSING" in r.reasons

    def test_unknown_provenance_type_rejected(self, monkeypatch):
        fact, evidence = _obs(monkeypatch)
        fake = replace(fact, provenance=SimpleNamespace(phase_c=fact.provenance.phase_c))
        r = share_evidence_to_observation(evidence, fake)
        assert r.ok is False and "PROVENANCE_NOT_D1_BRIDGED" in r.reasons

    def test_substituted_accession_rejected(self, monkeypatch):
        fact, evidence = _obs(monkeypatch)
        r = share_evidence_to_observation(evidence, replace(fact, accession_number="0000320193-25-999999"))
        assert r.ok is False
        assert {"PROVENANCE_UNTRUSTED", "EVIDENCE_FACT_MISMATCH"} & set(r.reasons)

    def test_invalid_cik_rejected(self, monkeypatch):
        fact, evidence = _obs(monkeypatch)
        r = share_evidence_to_observation(replace(evidence, cik="0000000000"), fact)
        assert r.ok is False and "PROVENANCE_UNTRUSTED" in r.reasons

    def test_invalid_dimensions_rejected(self, monkeypatch):
        fact, evidence = _obs(monkeypatch)
        r = share_evidence_to_observation(evidence, replace(fact, dimensions="legacy-opaque"))
        assert r.ok is False

    def test_invalid_unit_rejected(self, monkeypatch):
        fact, evidence = _obs(monkeypatch)
        r = share_evidence_to_observation(replace(evidence, unit="USD"), fact)
        assert r.ok is False

    def test_invalid_metric_caliber_rejected(self, monkeypatch):
        fact, evidence = _obs(monkeypatch)
        r = share_evidence_to_observation(
            replace(evidence, basis=ShareBasis.WEIGHTED_AVG_DILUTED.value), fact)
        assert r.ok is False and "PROVENANCE_UNTRUSTED" in r.reasons

    def test_invalid_pit_availability_rejected(self, monkeypatch):
        fact, evidence = _obs(monkeypatch)
        r = share_evidence_to_observation(replace(evidence, availability="not-a-timestamp"), fact)
        assert r.ok is False

    def test_unsupported_share_basis_rejected(self, monkeypatch):
        fact, evidence = _obs(monkeypatch)
        r = share_evidence_to_observation(
            replace(evidence, basis=ShareBasis.WEIGHTED_AVG_BASIC.value), fact)
        assert r.ok is False

    def test_weighted_vs_period_end_distinct(self, monkeypatch):
        fact, evidence = _obs(monkeypatch)  # period-end fact
        assert share_evidence_to_observation(
            replace(evidence, basis=ShareBasis.WEIGHTED_AVG_DILUTED.value), fact).ok is False
        assert share_evidence_to_observation(evidence, fact).ok is True

    def test_no_default_share_count(self, monkeypatch):
        fact, evidence = _obs(monkeypatch)
        r = share_evidence_to_observation(replace(evidence, value=None), fact)
        assert r.ok is False and any("EVIDENCE_FIELD_MISSING" in x for x in r.reasons)


class TestNoPositiveQualification:
    def test_adapter_alone_does_not_qualify(self, monkeypatch):
        # M2 observation only; no M3 mapping and no revenue/FCF → never QUALIFIED.
        fact, evidence = _obs(monkeypatch)
        r = share_evidence_to_observation(evidence, fact)
        ctx = ValuationEvidenceContext(
            cutoff=_CUTOFF_OK, facts={"shares_outstanding": r.observation})
        verdicts = qualify_valuation_inputs(ctx)
        assert verdicts.verdicts["shares_outstanding"].status.value != "QUALIFIED"


class TestMutationOriented:
    def test_skipping_provenance_reverify_accepts_tampered_digest(self, monkeypatch):
        import analysis.share_evidence_adapter as mod
        fact, evidence = _obs(monkeypatch)
        tampered = replace(fact, provenance=replace(fact.provenance, fact_digest="0" * 64))
        # Baseline: the read-side re-verification rejects the tampered provenance.
        assert mod.share_evidence_to_observation(evidence, tampered).ok is False
        # Mutation: neuter the read-side gate → the tampered provenance slips through.
        orig = mod._trusted_provenance
        mod._trusted_provenance = lambda *a, **k: True
        try:
            assert mod.share_evidence_to_observation(evidence, tampered).ok is True
        finally:
            mod._trusted_provenance = orig

    def test_altering_basis_is_caught(self, monkeypatch):
        import analysis.share_evidence_adapter as mod
        fact, evidence = _obs(monkeypatch)
        tampered = replace(evidence, basis=ShareBasis.WEIGHTED_AVG_DILUTED.value)
        assert mod.share_evidence_to_observation(tampered, fact).ok is False
