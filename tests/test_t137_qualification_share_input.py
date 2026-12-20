"""T137 — pure share-count adapter tests."""
from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace

import pytest

from analysis.qualification_share_input import assemble_shares_outstanding
from analysis.share_count_evidence import ShareBasis, ShareScope
from analysis.share_evidence_adapter import share_evidence_to_observation
from analysis.share_mapping_composer import compose_share_mapping
from tests.test_t115_share_evidence_bridge import _bridged, _evidence

_BASIS = ShareBasis.POINT_IN_TIME_OUTSTANDING
_SCOPE = ShareScope.ISSUER_WIDE


@pytest.fixture
def chain(monkeypatch):
    bridged = _bridged(monkeypatch)
    evidence = _evidence(bridged)
    r = share_evidence_to_observation(evidence, bridged)
    assert r.ok is True, r.reasons
    return SimpleNamespace(fact=bridged, evidence=evidence, obs=r.observation, cik=r.observation.provenance.cik)


def _assemble(chain, **kw):
    kw.setdefault("target_share_basis", _BASIS)
    kw.setdefault("target_share_scope", _SCOPE)
    kw.setdefault("target_cik", chain.cik)
    ev = kw.pop("evidence", chain.evidence)
    fact = kw.pop("fact", chain.fact)
    return assemble_shares_outstanding(ev, fact, **kw)


class TestPositive:
    def test_valid_period_end_assembly(self, chain):
        r = _assemble(chain)
        assert r.ok is True and r.reasons == ("ASSEMBLED",)
        assert r.basis == _BASIS.value and r.scope == _SCOPE.value
        assert r.observations["shares_outstanding"] == chain.obs
        assert r.mappings["shares_outstanding"] is not None
        assert set(r.observations) == {"shares_outstanding"} == set(r.mappings)

    def test_no_false_trust_created(self, chain):
        # The returned observation carries exactly the D2 producer provenance (no new trust),
        # and the mapping equals the D3 genuine mapping (re-verified by D4).
        r = _assemble(chain)
        obs = r.observations["shares_outstanding"]
        assert obs.provenance == chain.obs.provenance
        assert obs.provenance.cik == chain.cik
        genuine = compose_share_mapping(chain.obs, _BASIS, _SCOPE).mapping_decision
        assert r.mappings["shares_outstanding"].fingerprint() == genuine.fingerprint()


class TestFailClosed:
    def test_missing_observation(self, chain):
        r = _assemble(chain, evidence=None, fact=None)
        assert r.ok is False and any("OBSERVATION_UNAVAILABLE" in x for x in r.reasons)
        assert r.observations == {} and r.mappings == {}

    def test_cik_mismatch(self, chain):
        r = _assemble(chain, target_cik="999999")
        assert r.ok is False and r.reasons == ("CIK_MISMATCH",)

    def test_unit_incompatible(self, chain):
        r = _assemble(chain, evidence=replace(chain.evidence, unit="USD"))
        assert r.ok is False and any("UNIT_INCOMPATIBLE" in x or "OBSERVATION_UNAVAILABLE" in x for x in r.reasons)

    def test_basis_mismatch(self, chain):
        # Period-end evidence cannot satisfy a diluted target basis (no silent conversion).
        r = _assemble(chain, target_share_basis=ShareBasis.WEIGHTED_AVG_DILUTED)
        assert r.ok is False and any("BASIS_MISMATCH" in x for x in r.reasons)

    def test_accession_mismatch(self, chain):
        tampered_fact = replace(chain.fact, accession_number="0000320193-25-999999")
        r = _assemble(chain, fact=tampered_fact)
        assert r.ok is False and any("OBSERVATION_UNAVAILABLE" in x or "VERIFICATION_FAILED" in x for x in r.reasons)

    def test_invalid_provenance(self, chain):
        r = _assemble(chain, fact=replace(chain.fact, provenance=None))
        assert r.ok is False and any("OBSERVATION_UNAVAILABLE" in x for x in r.reasons)

    def test_conflicting_evidence(self, chain):
        # A different filing's evidence against the original fact → refused.
        r = _assemble(chain, evidence=replace(chain.evidence, accession="0000320193-24-000777"))
        assert r.ok is False and any("OBSERVATION_UNAVAILABLE" in x or "VERIFICATION_FAILED" in x for x in r.reasons)

    def test_missing_basis(self, chain):
        r = _assemble(chain, target_share_basis=None)
        assert r.ok is False and r.reasons == ("TARGET_BASIS_REQUIRED",)

    def test_missing_scope(self, chain):
        r = _assemble(chain, target_share_scope=None)
        assert r.ok is False and r.reasons == ("TARGET_SCOPE_REQUIRED",)

    def test_missing_cik(self, chain):
        r = _assemble(chain, target_cik="")
        assert r.ok is False and r.reasons == ("TARGET_CIK_REQUIRED",)

    def test_no_shares_fabricated_on_failure(self, chain):
        for kw in ({"target_cik": "999999"}, {"target_share_basis": ShareBasis.WEIGHTED_AVG_DILUTED}):
            r = _assemble(chain, **kw)
            assert r.ok is False and r.observations == {} and r.mappings == {}
