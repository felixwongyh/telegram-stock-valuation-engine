"""T125 — D3 share mapping composer tests."""
from __future__ import annotations

from datetime import date, datetime, timezone
from types import SimpleNamespace

import pytest

from analysis.share_count_evidence import ShareBasis, ShareScope
from analysis.share_mapping_composer import (
    ShareMappingResult,
    _ACCEPTED_CONCEPTS,
    compose_share_mapping,
)
from analysis.evidence_context_builder import _SHARE_BASIS_CONCEPTS
from analysis.share_observation_composer import ShareMetric
from data.filing_facts import FilingFactObservation, SecProvenance
from data.sec_concept_resolver import MappingDecision, MappingStatus

_SHA = "a" * 64
_EVID = "https://www.sec.gov/Archives/edgar/data/320193/000032019324000123/x_htm.xml"
_PERIOD_END = "EntityCommonStockSharesOutstanding"
_WA_BASIC = "WeightedAverageNumberOfSharesOutstandingBasic"
_WA_DILUTED = "WeightedAverageNumberOfDilutedSharesOutstanding"


def _obs(concept, *, taxonomy=None, unit="shares", value=1000.0,
         period_end=date(2025, 9, 30), filed=date(2025, 10, 30),
         period_start=None, dimensions=(), source_evidence_id=_EVID,
         source_sha256=_SHA):
    prov = SecProvenance(
        cik="320193", accession_number="0000320193-24-000123", form="10-K",
        filed=filed, period_end=period_end, concept=concept, unit=unit,
        source_evidence_id=source_evidence_id, source_sha256=source_sha256,
        taxonomy=taxonomy, period_start=period_start, dimensions=dimensions,
    )
    return FilingFactObservation(provenance=prov, value=value,
                                 availability=datetime(2025, 10, 31, 4, 0, tzinfo=timezone.utc))


def _wa(concept):
    return _obs(concept, period_start=date(2025, 1, 1))


class TestPositive:
    def test_period_end_maps_distinctly(self):
        r = compose_share_mapping(_obs(_PERIOD_END), ShareBasis.POINT_IN_TIME_OUTSTANDING,
                                  ShareScope.ISSUER_WIDE)
        assert r.ok is True and r.share_metric is ShareMetric.SHARES_OUTSTANDING_PERIOD_END
        assert isinstance(r.mapping_decision, MappingDecision)
        assert r.mapping_decision.status is MappingStatus.EXACT

    def test_weighted_basic_maps_distinctly(self):
        r = compose_share_mapping(_wa(_WA_BASIC), ShareBasis.WEIGHTED_AVG_BASIC,
                                  ShareScope.ISSUER_WIDE)
        assert r.ok is True and r.share_metric is ShareMetric.WEIGHTED_AVG_SHARES_BASIC

    def test_weighted_diluted_maps_distinctly(self):
        r = compose_share_mapping(_wa(_WA_DILUTED), ShareBasis.WEIGHTED_AVG_DILUTED,
                                  ShareScope.ISSUER_WIDE)
        assert r.ok is True and r.share_metric is ShareMetric.WEIGHTED_AVG_SHARES_DILUTED

    def test_dei_period_end_vs_usgaap_weighted(self):
        pe = compose_share_mapping(_obs(_PERIOD_END), ShareBasis.POINT_IN_TIME_OUTSTANDING,
                                   ShareScope.ISSUER_WIDE)
        wa = compose_share_mapping(_wa(_WA_BASIC), ShareBasis.WEIGHTED_AVG_BASIC,
                                   ShareScope.ISSUER_WIDE)
        assert pe.mapping_decision.source.taxonomy == "dei"
        assert wa.mapping_decision.source.taxonomy == "us-gaap"
        assert pe.mapping_decision.source.qname == f"dei:{_PERIOD_END}"

    def test_source_qname_local_name_binds_observation(self):
        obs = _obs(_PERIOD_END)
        r = compose_share_mapping(obs, ShareBasis.POINT_IN_TIME_OUTSTANDING, ShareScope.ISSUER_WIDE)
        assert r.mapping_decision.source.qname.split(":")[-1] == obs.provenance.concept

    def test_instant_vs_duration_semantics(self):
        # period-end concept is instant (period_start None); weighted is duration.
        assert compose_share_mapping(_obs(_PERIOD_END),
                                     ShareBasis.POINT_IN_TIME_OUTSTANDING,
                                     ShareScope.ISSUER_WIDE).ok is True
        assert compose_share_mapping(_wa(_WA_DILUTED),
                                     ShareBasis.WEIGHTED_AVG_DILUTED,
                                     ShareScope.ISSUER_WIDE).ok is True

    def test_class_scope_with_dimensions(self):
        r = compose_share_mapping(
            _obs(_PERIOD_END, dimensions=(("us-gaap:StatementClassOfStockAxis", "us-gaap:CommonClassAMember"),)),
            ShareBasis.POINT_IN_TIME_OUTSTANDING, ShareScope.CLASS_SPECIFIC)
        assert r.ok is True


class TestNegative:
    def test_explicit_basis_required(self):
        r = compose_share_mapping(_obs(_PERIOD_END), None, ShareScope.ISSUER_WIDE)
        assert r.ok is False and "BASIS_REQUIRED" in r.reasons

    def test_explicit_scope_required(self):
        r = compose_share_mapping(_obs(_PERIOD_END), ShareBasis.POINT_IN_TIME_OUTSTANDING, None)
        assert r.ok is False and "SCOPE_REQUIRED" in r.reasons

    def test_invalid_observation_rejected(self):
        r = compose_share_mapping(SimpleNamespace(provenance=None),
                                  ShareBasis.POINT_IN_TIME_OUTSTANDING, ShareScope.ISSUER_WIDE)
        assert r.ok is False and "OBSERVATION_INVALID" in r.reasons

    def test_unsupported_concept_rejected(self):
        r = compose_share_mapping(_obs("Revenues"), ShareBasis.POINT_IN_TIME_OUTSTANDING,
                                  ShareScope.ISSUER_WIDE)
        assert r.ok is False and "UNSUPPORTED_CONCEPT" in r.reasons

    def test_period_end_cannot_claim_weighted_basis(self):
        r = compose_share_mapping(_obs(_PERIOD_END), ShareBasis.WEIGHTED_AVG_DILUTED,
                                  ShareScope.ISSUER_WIDE)
        assert r.ok is False and "BASIS_MISMATCH" in r.reasons

    def test_basic_cannot_claim_diluted(self):
        r = compose_share_mapping(_wa(_WA_BASIC), ShareBasis.WEIGHTED_AVG_DILUTED,
                                  ShareScope.ISSUER_WIDE)
        assert r.ok is False and "BASIS_MISMATCH" in r.reasons

    def test_period_type_mismatch_rejected(self):
        # period-end concept declared with a period_start (duration) → mismatch.
        r = compose_share_mapping(_wa(_PERIOD_END), ShareBasis.POINT_IN_TIME_OUTSTANDING,
                                  ShareScope.ISSUER_WIDE)
        assert r.ok is False and "PERIOD_TYPE_MISMATCH" in r.reasons

    def test_invalid_unit_rejected(self):
        r = compose_share_mapping(_obs(_PERIOD_END, unit="USD"),
                                  ShareBasis.POINT_IN_TIME_OUTSTANDING, ShareScope.ISSUER_WIDE)
        assert r.ok is False and "UNIT_INCOMPATIBLE" in r.reasons

    @pytest.mark.parametrize("value", [0.0, -5.0, float("nan"), float("inf")])
    def test_invalid_value_rejected(self, value):
        r = compose_share_mapping(_obs(_PERIOD_END, value=value),
                                  ShareBasis.POINT_IN_TIME_OUTSTANDING, ShareScope.ISSUER_WIDE)
        assert r.ok is False and "VALUE_INVALID" in r.reasons

    def test_issuer_wide_with_dimensions_rejected(self):
        r = compose_share_mapping(
            _obs(_PERIOD_END, dimensions=(("us-gaap:StatementClassOfStockAxis", "us-gaap:CommonClassAMember"),)),
            ShareBasis.POINT_IN_TIME_OUTSTANDING, ShareScope.ISSUER_WIDE)
        assert r.ok is False and "SCOPE_MISMATCH" in r.reasons

    def test_class_scope_without_dimensions_rejected(self):
        r = compose_share_mapping(_obs(_PERIOD_END), ShareBasis.POINT_IN_TIME_OUTSTANDING,
                                  ShareScope.CLASS_SPECIFIC)
        assert r.ok is False and "SCOPE_MISMATCH" in r.reasons

    def test_missing_source_evidence_id_rejected(self):
        r = compose_share_mapping(_obs(_PERIOD_END, source_evidence_id=None),
                                  ShareBasis.POINT_IN_TIME_OUTSTANDING, ShareScope.ISSUER_WIDE)
        assert r.ok is False and any(x.startswith("IDENTITY_INVALID") for x in r.reasons)

    def test_malformed_source_sha_rejected(self):
        r = compose_share_mapping(_obs(_PERIOD_END, source_sha256="not-a-sha"),
                                  ShareBasis.POINT_IN_TIME_OUTSTANDING, ShareScope.ISSUER_WIDE)
        assert r.ok is False and any(x.startswith("IDENTITY_INVALID") for x in r.reasons)

    def test_taxonomy_mismatch_rejected(self):
        r = compose_share_mapping(_obs(_PERIOD_END, taxonomy="us-gaap"),
                                  ShareBasis.POINT_IN_TIME_OUTSTANDING, ShareScope.ISSUER_WIDE)
        assert r.ok is False and "TAXONOMY_MISMATCH" in r.reasons


class TestNoTrustClaim:
    def test_result_is_not_a_capability(self):
        # The composer returns a structural result — no `trusted`/`qualified` claim.
        r = compose_share_mapping(_obs(_PERIOD_END), ShareBasis.POINT_IN_TIME_OUTSTANDING,
                                  ShareScope.ISSUER_WIDE)
        assert isinstance(r, ShareMappingResult)
        assert not hasattr(r, "trusted") and not hasattr(r, "qualified")
        # MappingDecision is a plain dataclass (not a minted capability).
        assert type(r.mapping_decision) is MappingDecision

    def test_share_composer_does_not_touch_financial_concepts(self):
        # A financial concept is refused — D3 does not leak into the financial path.
        r = compose_share_mapping(_obs("Revenues"), ShareBasis.POINT_IN_TIME_OUTSTANDING,
                                  ShareScope.ISSUER_WIDE)
        assert r.ok is False and "UNSUPPORTED_CONCEPT" in r.reasons


class TestMutationOriented:
    def test_neutering_basis_map_would_allow_period_end_as_weighted(self, monkeypatch):
        import analysis.share_mapping_composer as mod
        # Baseline: period-end concept + weighted basis is refused.
        assert compose_share_mapping(_obs(_PERIOD_END), ShareBasis.WEIGHTED_AVG_DILUTED,
                                     ShareScope.ISSUER_WIDE).ok is False
        # Mutation: make every basis accept every caliber → the confusion slips through.
        orig = mod._BASIS_TO_CALIBER
        mod._BASIS_TO_CALIBER = {b: frozenset({"period_end", "period_end_dei", "period_end_common",
                                               "period_end_issued", "weighted_basic",
                                               "weighted_avg_basic", "weighted_diluted",
                                               "weighted_avg_diluted"}) for b in ShareBasis}
        try:
            assert compose_share_mapping(_obs(_PERIOD_END), ShareBasis.WEIGHTED_AVG_DILUTED,
                                         ShareScope.ISSUER_WIDE).ok is True
        finally:
            mod._BASIS_TO_CALIBER = orig

    def test_swapping_concept_metric_is_caught(self, monkeypatch):
        import analysis.share_mapping_composer as mod
        # Baseline: basic concept + basic basis accepted; diluted basis refused.
        assert compose_share_mapping(_wa(_WA_BASIC), ShareBasis.WEIGHTED_AVG_BASIC,
                                     ShareScope.ISSUER_WIDE).ok is True
        # Mutation: relabel the basic concept as diluted → basic basis no longer matches.
        orig = dict(mod._CONCEPT_SHARE_METRIC)
        mod._CONCEPT_SHARE_METRIC = dict(orig)
        mod._CONCEPT_SHARE_METRIC[_WA_BASIC] = ("weighted_avg_diluted",
                                                ShareMetric.WEIGHTED_AVG_SHARES_DILUTED, "duration")
        try:
            assert compose_share_mapping(_wa(_WA_BASIC), ShareBasis.WEIGHTED_AVG_BASIC,
                                         ShareScope.ISSUER_WIDE).ok is False
        finally:
            mod._CONCEPT_SHARE_METRIC = orig


class TestIssuedSharesRejected:
    """T127 / T125-1: issued shares are NOT outstanding shares (treasury shares)."""

    _ISSUED = "CommonStockSharesIssued"

    def test_common_stock_shares_issued_cannot_map_to_period_end(self):
        r = compose_share_mapping(_obs(self._ISSUED), ShareBasis.POINT_IN_TIME_OUTSTANDING,
                                  ShareScope.ISSUER_WIDE)
        assert r.ok is False
        assert "UNSUPPORTED_CONCEPT" in r.reasons
        # A refusal must expose no usable MappingDecision and never a period-end metric.
        assert r.mapping_decision is None
        assert r.share_metric is not ShareMetric.SHARES_OUTSTANDING_PERIOD_END

    def test_accepted_concepts_align_with_authoritative_catalog(self):
        authoritative = set().union(*_SHARE_BASIS_CONCEPTS.values())
        assert _ACCEPTED_CONCEPTS <= authoritative
        assert self._ISSUED not in _ACCEPTED_CONCEPTS

    def test_other_four_concepts_still_map(self):
        assert compose_share_mapping(_obs(_PERIOD_END), ShareBasis.POINT_IN_TIME_OUTSTANDING,
                                     ShareScope.ISSUER_WIDE).share_metric is \
            ShareMetric.SHARES_OUTSTANDING_PERIOD_END
        assert compose_share_mapping(_obs("CommonStockSharesOutstanding"),
                                     ShareBasis.POINT_IN_TIME_OUTSTANDING,
                                     ShareScope.ISSUER_WIDE).share_metric is \
            ShareMetric.SHARES_OUTSTANDING_PERIOD_END
        assert compose_share_mapping(_wa(_WA_BASIC), ShareBasis.WEIGHTED_AVG_BASIC,
                                     ShareScope.ISSUER_WIDE).share_metric is \
            ShareMetric.WEIGHTED_AVG_SHARES_BASIC
        assert compose_share_mapping(_wa(_WA_DILUTED), ShareBasis.WEIGHTED_AVG_DILUTED,
                                     ShareScope.ISSUER_WIDE).share_metric is \
            ShareMetric.WEIGHTED_AVG_SHARES_DILUTED
