"""T131 — D4 authenticated share mapping verifier tests (reproduces T130 failures)."""
from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, timezone
from types import SimpleNamespace

import pytest

from analysis.share_count_evidence import ShareBasis, ShareScope
from analysis.share_evidence_adapter import share_evidence_to_observation
from analysis.share_mapping_composer import compose_share_mapping
from analysis.share_mapping_verifier import (
    combined_effective_availability,
    is_combined_available,
    verify_share_mapping,
)
from analysis.share_observation_composer import ShareMetric
from data.sec_concept_resolver import MappingDecision, MappingStatus
from tests.test_t115_share_evidence_bridge import _bridged, _evidence

_UTC = timezone.utc
_BASIS = ShareBasis.POINT_IN_TIME_OUTSTANDING
_SCOPE = ShareScope.ISSUER_WIDE


@pytest.fixture
def chain(monkeypatch):
    """Genuine Phase C → D1 → D2 chain (period-end)."""
    bridged = _bridged(monkeypatch)
    evidence = _evidence(bridged)
    r = share_evidence_to_observation(evidence, bridged)
    assert r.ok is True, r.reasons
    return SimpleNamespace(fact=bridged, evidence=evidence, obs=r.observation)


def _gm(obs):
    r = compose_share_mapping(obs, _BASIS, _SCOPE)
    assert r.ok is True, r.reasons
    return r.mapping_decision


def _with_prov(obs, **changes):
    return replace(obs, provenance=replace(obs.provenance, **changes))


def _verify(chain, mapping, observation=None):
    return verify_share_mapping(mapping, observation if observation is not None else chain.obs,
                                _BASIS, _SCOPE, evidence=chain.evidence, fact=chain.fact)


class TestPositive:
    def test_genuine_authenticated_mapping_verified(self, chain):
        r = _verify(chain, _gm(chain.obs))
        assert r.ok is True and r.reasons == ("VERIFIED",)
        assert r.share_metric is ShareMetric.SHARES_OUTSTANDING_PERIOD_END
        assert r.mapping is not None


class TestIdentityRelabeling:
    """T130: relabel one identity field while keeping source ids + mapping → refused."""

    @pytest.mark.parametrize("field,value", [
        ("accession_number", "0000320193-25-999999"),
        ("cik", "999999"),
        ("period_end", date(2025, 6, 30)),
        ("period_start", date(2025, 1, 1)),
        ("concept", "CommonStockSharesIssued"),
        ("taxonomy", "us-gaap"),
        ("source_evidence_id", "https://www.sec.gov/Archives/edgar/data/320193/000032019325999999/x_htm.xml"),
        ("source_sha256", "b" * 64),
    ])
    def test_relabel_rejected(self, chain, field, value):
        m = _gm(chain.obs)
        tampered = _with_prov(chain.obs, **{field: value})
        r = _verify(chain, m, tampered)
        assert r.ok is False and r.mapping is None
        assert f"OBSERVATION_NOT_AUTHENTICATED:{field}" in r.reasons

    def test_relabel_refusal_is_identity_not_other_field(self, chain):
        # Only accession changes; everything else is genuine → reason names accession.
        m = _gm(chain.obs)
        tampered = _with_prov(chain.obs, accession_number="0000320193-25-999999")
        r = _verify(chain, m, tampered)
        assert r.reasons == ("OBSERVATION_NOT_AUTHENTICATED:accession_number",)


class TestFabricatedAndCrossSource:
    def test_fabricated_observation_and_mapping_rejected(self, chain):
        # A structurally plausible but fabricated observation + matching fabricated mapping.
        fab = _with_prov(chain.obs, cik="111111", accession_number="0000000000-25-000001",
                         source_evidence_id="https://www.sec.gov/Archives/edgar/data/111111/000000000025000001/x_htm.xml",
                         source_sha256="c" * 64)
        fab_mapping = _gm(fab)
        r = _verify(chain, fab_mapping, fab)
        assert r.ok is False and r.mapping is None
        assert any(x.startswith("OBSERVATION_NOT_AUTHENTICATED") for x in r.reasons)

    def test_cross_source_substitution_rejected(self, chain):
        # Substitute a "different filing" observation (different source identity) into
        # this chain's evidence+fact → refused at the identity-binding boundary.
        other = _with_prov(chain.obs, accession_number="0000320193-24-000777",
                           source_evidence_id="https://www.sec.gov/Archives/edgar/data/320193/000032019324000777/x_htm.xml",
                           source_sha256="d" * 64)
        other_mapping = _gm(other)
        r = _verify(chain, other_mapping, other)
        assert r.ok is False and r.mapping is None
        assert any(x.startswith("OBSERVATION_NOT_AUTHENTICATED") for x in r.reasons)

    def test_substituted_fact_rejected(self, chain):
        # Tampering the underlying fact breaks the D2 re-verification.
        tampered_fact = replace(chain.fact, accession_number="0000320193-25-999999")
        r = verify_share_mapping(_gm(chain.obs), chain.obs, _BASIS, _SCOPE,
                                 evidence=chain.evidence, fact=tampered_fact)
        assert r.ok is False and r.mapping is None
        assert any("EVIDENCE_NOT_AUTHENTICATED" in x for x in r.reasons)


class TestMissingInvalidAuthenticatedInputs:
    def test_missing_evidence_rejected(self, chain):
        r = verify_share_mapping(_gm(chain.obs), chain.obs, _BASIS, _SCOPE,
                                 evidence=None, fact=chain.fact)
        assert r.ok is False and "EVIDENCE_REQUIRED" in r.reasons

    def test_missing_fact_rejected(self, chain):
        r = verify_share_mapping(_gm(chain.obs), chain.obs, _BASIS, _SCOPE,
                                 evidence=chain.evidence, fact=None)
        assert r.ok is False and "FACT_REQUIRED" in r.reasons

    def test_non_evidence_rejected(self, chain):
        r = verify_share_mapping(_gm(chain.obs), chain.obs, _BASIS, _SCOPE,
                                 evidence=SimpleNamespace(qualified=True), fact=chain.fact)
        assert r.ok is False and "EVIDENCE_TYPE_INVALID" in r.reasons

    def test_unqualified_evidence_rejected(self, chain):
        r = verify_share_mapping(_gm(chain.obs), chain.obs, _BASIS, _SCOPE,
                                 evidence=replace(chain.evidence, qualified=False), fact=chain.fact)
        assert r.ok is False and any("EVIDENCE_NOT_AUTHENTICATED" in x for x in r.reasons)

    def test_missing_basis_rejected(self, chain):
        r = verify_share_mapping(_gm(chain.obs), chain.obs, None, _SCOPE,
                                 evidence=chain.evidence, fact=chain.fact)
        assert r.ok is False and "BASIS_REQUIRED" in r.reasons

    def test_missing_scope_rejected(self, chain):
        r = verify_share_mapping(_gm(chain.obs), chain.obs, _BASIS, None,
                                 evidence=chain.evidence, fact=chain.fact)
        assert r.ok is False and "SCOPE_REQUIRED" in r.reasons


class TestExistingProtectionsRetained:
    def test_manual_accepted_mapping_rejected(self, chain):
        g = _gm(chain.obs)
        manual = MappingDecision(source=g.source, status=MappingStatus.ACCEPTED,
                                 target_qname=g.target_qname, rule=g.rule,
                                 field_status=g.field_status)
        assert manual.accepted is True
        r = _verify(chain, manual)
        assert r.ok is False and "MAPPING_MISMATCH" in r.reasons

    def test_wrong_target_metric_rejected(self, chain):
        g = _gm(chain.obs)
        forged = MappingDecision(source=g.source, status=MappingStatus.EXACT,
                                 target_qname="us-gaap:Revenues", rule=g.rule,
                                 field_status=g.field_status)
        r = _verify(chain, forged)
        assert r.ok is False and "MAPPING_MISMATCH" in r.reasons

    def test_period_end_for_weighted_basis_rejected(self, chain):
        # The authenticated period-end observation cannot satisfy a weighted basis.
        r = verify_share_mapping(_gm(chain.obs), chain.obs, ShareBasis.WEIGHTED_AVG_DILUTED, _SCOPE,
                                 evidence=chain.evidence, fact=chain.fact)
        assert r.ok is False and any("OBSERVATION_NOT_MAPPABLE" in x for x in r.reasons)

    def test_issued_concept_cannot_be_smuggled(self, chain):
        # A fabricated issued observation cannot authenticate against the period-end chain.
        issued = _with_prov(chain.obs, concept="CommonStockSharesIssued")
        r = _verify(chain, _gm(chain.obs), issued)
        assert r.ok is False and "OBSERVATION_NOT_AUTHENTICATED:concept" in r.reasons

    def test_unit_mismatch_rejected(self, chain):
        r = _verify(chain, _gm(chain.obs), _with_prov(chain.obs, unit="USD"))
        assert r.ok is False and "OBSERVATION_NOT_AUTHENTICATED:unit" in r.reasons

    def test_dimensions_mismatch_rejected(self, chain):
        r = _verify(chain, _gm(chain.obs),
                    _with_prov(chain.obs, dimensions=(("us-gaap:StatementClassOfStockAxis",
                                                      "us-gaap:CommonClassAMember"),)))
        assert r.ok is False and "OBSERVATION_NOT_AUTHENTICATED:dimensions" in r.reasons

    def test_availability_mismatch_rejected(self, chain):
        # A changed availability (not the authenticated 00:00 share timestamp) is refused.
        genuine = chain.obs.availability
        changed = datetime(2025, 10, 30, 12, 0, tzinfo=_UTC)
        assert changed != genuine
        r = _verify(chain, _gm(chain.obs), replace(chain.obs, availability=changed))
        assert r.ok is False and "OBSERVATION_NOT_AUTHENTICATED:availability" in r.reasons

    def test_not_accepted_mapping_rejected(self, chain):
        g = _gm(chain.obs)
        m = MappingDecision(source=g.source, status=MappingStatus.AMBIGUOUS, target_qname=g.target_qname)
        r = _verify(chain, m)
        assert r.ok is False and "MAPPING_NOT_ACCEPTED" in r.reasons


class TestMutationOriented:
    def test_skipping_observation_auth_accepts_relabeled(self, chain, monkeypatch):
        import analysis.share_mapping_verifier as mod
        m = _gm(chain.obs)
        tampered = _with_prov(chain.obs, accession_number="0000320193-25-999999")
        # Baseline: relabel refused.
        assert _verify(chain, m, tampered).ok is False
        # Mutation: neuter the observation-authentication comparison → relabel slips through.
        orig = mod._observation_mismatch
        mod._observation_mismatch = lambda supplied, auth: None
        try:
            assert _verify(chain, m, tampered).ok is True
        finally:
            mod._observation_mismatch = orig


class TestPointInTime:
    def test_combined_is_max(self):
        share = datetime(2025, 10, 31, 0, 0, tzinfo=_UTC)
        fin = datetime(2025, 10, 31, 4, 0, tzinfo=_UTC)
        c = combined_effective_availability(share, fin)
        assert c.ok is True and c.effective == fin

    def test_inputs_preserved_no_silent_advancement(self):
        share = datetime(2025, 10, 31, 0, 0, tzinfo=_UTC)
        fin = datetime(2025, 10, 31, 4, 0, tzinfo=_UTC)
        combined_effective_availability(share, fin)
        assert share == datetime(2025, 10, 31, 0, 0, tzinfo=_UTC)
        assert fin == datetime(2025, 10, 31, 4, 0, tzinfo=_UTC)

    def test_cutoff_before_04_refused(self):
        assert is_combined_available(datetime(2025, 10, 31, 3, 59, tzinfo=_UTC),
                                     datetime(2025, 10, 31, 0, 0, tzinfo=_UTC),
                                     datetime(2025, 10, 31, 4, 0, tzinfo=_UTC)) is False

    @pytest.mark.parametrize("h,m", [(4, 0), (5, 30)])
    def test_cutoff_at_or_after_04_available(self, h, m):
        assert is_combined_available(datetime(2025, 10, 31, h, m, tzinfo=_UTC),
                                     datetime(2025, 10, 31, 0, 0, tzinfo=_UTC),
                                     datetime(2025, 10, 31, 4, 0, tzinfo=_UTC)) is True

    def test_missing_timestamp_refused(self):
        assert combined_effective_availability(datetime(2025, 10, 31, 0, 0, tzinfo=_UTC), None).ok is False

    def test_naive_timestamp_refused(self):
        assert combined_effective_availability(datetime(2025, 10, 31, 0, 0)).ok is False

    def test_naive_cutoff_refused(self):
        assert is_combined_available(datetime(2025, 10, 31, 4, 0),
                                     datetime(2025, 10, 31, 4, 0, tzinfo=_UTC)) is False
