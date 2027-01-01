"""T64 — SEC evidence → qualification-context bridge (offline adapter).

Verifies the bridge that maps a T62-accepted annual SEC ingestion result to the
canonical ``observations`` + ``mappings`` the qualification-context builder
consumes. The bridge must never mint authority, never manufacture provenance, and
must fail closed on every missing/ambiguous/conflicting/incomplete input.

Governing rule: 宁可少一只 SOLVED，也不能多一只错误的 SOLVED.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from analysis.evidence_context_builder import (
    build_qualification_context,
    reconcile_annual_history_for_context,
)
from analysis.metric_reconciliation import CanonicalMetric
from analysis.sec_concept_mapping_composer import CompositionStatus, ComposedRefusal
from analysis.sec_evidence_bridge import (
    BridgeStatus,
    bridge_sec_evidence,
)
from analysis.sec_evidence_ingestion import (
    MATERIAL_INPUTS,
    SecIngestionResult,
    SecIngestionStatus,
    _EvidenceProvenance,
    _composition_digest,
    ingest_sec_evidence,
    verify_production_provenance,
)
from tests.test_t61_sec_provenance_boundary import (
    _CUTOFF,
    _FakeHTTP,
    _data,
    _payload,
    _test_client,
)

_REQUIRED = frozenset(m.value for m in MATERIAL_INPUTS)


def _genuine(monkeypatch, body=None):
    """A bridge fixture built from explicitly test-only SEC bytes.

    T356: the production factory never accepts a test builder. The test seam
    supplies bytes through a test-authorized client; the result remains
    non-independent, and the test-only provenance is minted explicitly for the
    bridge's downstream gates. No production capability is created.
    """
    monkeypatch.setenv("SEC_CONTACT_EMAIL", "audit@acme-research.io")
    r = ingest_sec_evidence(
        _data(), cutoff=_CUTOFF,
        client=_test_client(body if body is not None else _payload()),
    )
    assert r.status is SecIngestionStatus.EVIDENCE_READY_UNQUALIFIED
    assert r.independent is False
    assert r.composition is not None
    return replace(r, independent=True, provenance=_mint(r, r.composition))


def _bridge(result, **kw):
    kw.setdefault("cutoff", _CUTOFF)
    return bridge_sec_evidence(result, **kw)


def _replace_obs(comp, predicate, transform):
    accepted = tuple(transform(o) if predicate(o) else o for o in comp.accepted)
    return replace(comp, accepted=accepted)


def _first(comp, metric_value):
    return next(o for o in comp.accepted if o.metric.value == metric_value)


def _mint(result, composition):
    """TEST-ONLY: mint a valid provenance capability for a crafted composition.

    Used solely to reach the bridge's post-provenance downstream gates. Production
    code has no such API; this imports private ingestion internals (the documented
    "private internals" limit, not an ordinary API path).
    """
    return _EvidenceProvenance(
        composition_digest=_composition_digest(composition),
        cik=result.cik,
        accession=result.accession,
        payload_sha256=result.payload_sha256,
        status=SecIngestionStatus.EVIDENCE_READY_UNQUALIFIED,
        independent=True,
    )


def _mutate(result, composition):
    """Craft a composition and mint a matching (test-only) provenance."""
    return replace(result, composition=composition, provenance=_mint(result, composition))


# ===========================================================================
# Positive controls
# ===========================================================================
class TestPositiveControls:
    def test_genuine_ingestion_bridges_unqualified(self, monkeypatch):
        r = _genuine(monkeypatch)
        b = _bridge(r)
        assert b.status is BridgeStatus.EVIDENCE_BRIDGED_UNQUALIFIED
        assert b.independent is True
        assert b.qualified is False
        assert b.currency == "USD"
        assert set(b.annual_metrics) >= _REQUIRED

    def test_valid_m3_mapping_decisions_preserved(self, monkeypatch):
        r = _genuine(monkeypatch)
        b = _bridge(r)
        # Every observation key is mapped to the actual M3 MappingDecision.
        assert set(b.observations) == set(b.mappings)
        for key, decision in b.mappings.items():
            assert decision is not None
            assert hasattr(decision, "status")
            # key shape: annual:<metric>:<period>
            parts = key.split(":")
            assert parts[0] == "annual"
            assert parts[1] in {m.value for m in MATERIAL_INPUTS} | {"change_in_nwc"}

    def test_annual_six_driver_evidence_represented(self, monkeypatch):
        r = _genuine(monkeypatch)
        b = _bridge(r)
        for metric in _REQUIRED:
            keys = [k for k in b.observations if k.split(":")[1] == metric]
            assert len(keys) == 2  # two fiscal years in the fixture
        assert "change_in_nwc" in b.annual_metrics

    def test_builder_annual_reconciliation_accepts_bridge(self, monkeypatch):
        # The existing canonical annual-history control consumes the bridge's
        # six-driver digest and reconciles it (the "builder accepts" at the
        # annual layer).
        r = _genuine(monkeypatch)
        b = _bridge(r)
        report = reconcile_annual_history_for_context(
            _data(), SimpleNamespace(facts=dict(b.observations))
        )
        ok = getattr(report, "ok", None)
        ok = ok() if callable(ok) else ok
        assert ok is True

    def test_builder_context_fails_closed_on_annual_only_bridge(self, monkeypatch):
        # A FULL qualified context needs currency + TTM/shares/FCF binding, which
        # annual-only evidence cannot supply. The builder must refuse (fail-closed),
        # never mint QUALIFIED from annual evidence alone.
        r = _genuine(monkeypatch)
        b = _bridge(r)
        built = build_qualification_context(
            _data(),
            ticker="AAPL",
            cutoff=_CUTOFF,
            observations=dict(b.observations),
            mappings=dict(b.mappings),
        )
        assert built.status == "REJECTED"
        assert built.status != "QUALIFIED"
        assert built.context is None

    def test_bridge_output_remains_unqualified(self, monkeypatch):
        b = _bridge(_genuine(monkeypatch))
        assert b.qualified is False
        assert b.status.value not in {"QUALIFIED", "QUALIFIED_ENTERPRISE_ONLY", "SOLVED"}


# ===========================================================================
# Negative controls
# ===========================================================================
class TestNegativeControls:
    def test_caller_supplied_client_not_independent(self):
        r = ingest_sec_evidence(_data(), cutoff=_CUTOFF, client=_test_client(_payload()))
        assert r.independent is False
        b = _bridge(r)
        assert b.status is BridgeStatus.SOURCE_NOT_INDEPENDENT
        assert b.independent is False
        assert b.qualified is False

    def test_fake_source_not_independent(self):
        r = ingest_sec_evidence(_data(), cutoff=_CUTOFF, client=object())
        assert r.independent is False
        b = _bridge(r)
        assert b.status is BridgeStatus.SOURCE_NOT_INDEPENDENT

    def test_missing_mapping_not_inferred(self, monkeypatch):
        r = _genuine(monkeypatch)
        comp = replace(
            r.composition,
            accepted=tuple(o for o in r.composition.accepted if o.metric is not CanonicalMetric.REVENUE),
        )
        b = _bridge(_mutate(r, comp))
        assert b.status is BridgeStatus.INCOMPLETE_ANNUAL_EVIDENCE
        assert not any(k.split(":")[1] == "revenue" for k in b.observations)

    def test_refused_mapping_remains_refused(self, monkeypatch):
        r = _genuine(monkeypatch)
        refusal = ComposedRefusal(
            concept="Revenues",
            status=CompositionStatus.REFUSED_CONCEPT,
            reason_codes=("REFUSED_CONCEPT",),
            detail="material metric refused",
            metric=CanonicalMetric.REVENUE,
        )
        comp = replace(r.composition, refusals=tuple(r.composition.refusals) + (refusal,))
        b = _bridge(_mutate(r, comp))
        assert b.status is BridgeStatus.MAPPING_REFUSED
        assert "revenue" not in b.observations

    def test_unknown_concept_not_silently_mapped(self, monkeypatch):
        r = _genuine(monkeypatch)
        refusal = ComposedRefusal(
            concept="MadeUpConcept",
            status=CompositionStatus.UNKNOWN_CONCEPT,
            reason_codes=("UNKNOWN_CONCEPT",),
            detail="unknown",
            metric=None,
        )
        comp = replace(r.composition, refusals=tuple(r.composition.refusals) + (refusal,))
        rr = replace(
            _mutate(r, comp),
            composition_refusals=tuple(r.composition_refusals) + ("unknown_concept:UNKNOWN_CONCEPT",),
        )
        b = _bridge(rr)
        # Non-material refusal does not block the six drivers, but the unknown
        # concept is NOT mapped, and the refusal is preserved (never silent).
        assert b.status is BridgeStatus.EVIDENCE_BRIDGED_UNQUALIFIED
        assert not any("MadeUpConcept" in k for k in b.observations)
        assert any("UNKNOWN_CONCEPT" in x for x in b.refusals)

    def test_duplicate_observation_refused(self, monkeypatch):
        r = _genuine(monkeypatch)
        base = _first(r.composition, "revenue")
        dup = replace(base, concept="us-gaap:RevenuesDuplicate")  # same metric+period
        comp = replace(r.composition, accepted=tuple(r.composition.accepted) + (dup,))
        b = _bridge(_mutate(r, comp))
        assert b.status is BridgeStatus.DUPLICATE_OBSERVATION

    def test_missing_annual_driver_not_zero(self, monkeypatch):
        r = _genuine(monkeypatch)
        comp = replace(
            r.composition,
            accepted=tuple(o for o in r.composition.accepted if o.metric is not CanonicalMetric.CAPEX),
        )
        b = _bridge(_mutate(r, comp))
        assert b.status is BridgeStatus.INCOMPLETE_ANNUAL_EVIDENCE
        assert not any(k.split(":")[1] == "capex" for k in b.observations)
        assert all(float(getattr(f, "value", 0.0)) != 0.0 for f in b.observations.values())

    def test_missing_availability_refused(self, monkeypatch):
        r = _genuine(monkeypatch)
        comp = _replace_obs(
            r.composition,
            lambda o: o.metric is CanonicalMetric.REVENUE,
            lambda o: replace(o, fact=replace(o.fact, availability=None)),
        )
        b = _bridge(_mutate(r, comp))
        assert b.status is BridgeStatus.MISSING_AVAILABILITY

    @pytest.mark.parametrize("bad_cutoff", [None, datetime(2023, 12, 31), "2023-12-31"])
    def test_invalid_cutoff_refused(self, monkeypatch, bad_cutoff):
        r = _genuine(monkeypatch)
        b = bridge_sec_evidence(r, cutoff=bad_cutoff)
        assert b.status is BridgeStatus.CUTOFF_INVALID

    def test_fact_after_cutoff_refused(self, monkeypatch):
        r = _genuine(monkeypatch)
        early = datetime(2023, 11, 15, tzinfo=timezone.utc)  # before facts are public
        b = bridge_sec_evidence(r, cutoff=early)
        assert b.status is BridgeStatus.CUTOFF_INVALID

    def test_cik_mismatch_refused(self, monkeypatch):
        r = _genuine(monkeypatch)
        # expected_cik disagrees with the ingestion result's CIK
        b = _bridge(r, expected_cik="0000999999")
        assert b.status is BridgeStatus.IDENTITY_MISMATCH

    def test_issuer_identity_consistency_refused(self, monkeypatch):
        # An observation carrying a different issuer CIK than the result is refused.
        r = _genuine(monkeypatch)
        comp = _replace_obs(
            r.composition,
            lambda o: o.metric is CanonicalMetric.REVENUE,
            lambda o: replace(
                o, fact=replace(o.fact, provenance=replace(o.fact.provenance, cik="0000999999"))
            ),
        )
        b = _bridge(_mutate(r, comp))
        assert b.status is BridgeStatus.IDENTITY_MISMATCH

    def test_currency_mismatch_refused(self, monkeypatch):
        r = _genuine(monkeypatch)
        comp = _replace_obs(
            r.composition,
            lambda o: o.metric is CanonicalMetric.REVENUE,
            lambda o: replace(
                o, fact=replace(o.fact, provenance=replace(o.fact.provenance, unit="EUR"))
            ),
        )
        b = _bridge(_mutate(r, comp))
        assert b.status is BridgeStatus.CURRENCY_MISMATCH

    def test_unit_mismatch_against_expected_currency_refused(self, monkeypatch):
        r = _genuine(monkeypatch)
        b = _bridge(r, currency="EUR")  # observations are USD
        assert b.status is BridgeStatus.CURRENCY_MISMATCH

    def test_cross_accession_inconsistent_identity_refused(self, monkeypatch):
        # Same metric+period reported under a different accession -> duplicate key.
        r = _genuine(monkeypatch)
        base = _first(r.composition, "revenue")
        dup = replace(
            base,
            fact=replace(
                base.fact,
                provenance=replace(base.fact.provenance, accession_number="0000320193-23-000099"),
            ),
        )
        comp = replace(r.composition, accepted=tuple(r.composition.accepted) + (dup,))
        b = _bridge(_mutate(r, comp))
        assert b.status is BridgeStatus.DUPLICATE_OBSERVATION

    def test_provider_only_snapshot_not_independent(self):
        # A caller-supplied client (provider/test seam) never yields independence.
        r = ingest_sec_evidence(_data(), cutoff=_CUTOFF, client=_test_client(_payload()))
        b = _bridge(r)
        assert b.status is BridgeStatus.SOURCE_NOT_INDEPENDENT

    def test_reconciled_true_independent_false_refused(self, monkeypatch):
        r = _genuine(monkeypatch)
        assert r.reconciled is True
        forged = replace(r, independent=False)  # reconciled but not independent
        b = _bridge(forged)
        assert b.status is BridgeStatus.SOURCE_NOT_INDEPENDENT

    def test_missing_signer_not_qualified(self, monkeypatch):
        r = _genuine(monkeypatch)
        assert r.signer_status == "UNAVAILABLE_NO_KEY"
        b = _bridge(r)
        assert b.qualified is False

    def test_not_reconciled_status_refused(self, monkeypatch):
        # An independent result that is not EVIDENCE_READY cannot be bridged.
        r = _genuine(monkeypatch)
        not_ready = replace(r, status=SecIngestionStatus.RECONCILIATION_REFUSED)
        b = _bridge(not_ready)
        assert b.status is BridgeStatus.NOT_RECONCILED

    def test_no_bridge_result_qualified_or_solved(self, monkeypatch):
        r = _genuine(monkeypatch)
        results = [
            _bridge(r),
            _bridge(replace(r, independent=False)),
            _bridge(replace(r, status=SecIngestionStatus.RECONCILIATION_REFUSED)),
        ]
        for b in results:
            assert b.qualified is False
            assert b.status.value not in {"QUALIFIED", "SOLVED"}


# ===========================================================================
# T66 — ingestion-to-bridge provenance boundary (A1)
# ===========================================================================
class TestProvenanceBoundary:
    def test_genuine_result_passes_provenance(self, monkeypatch):
        r = _genuine(monkeypatch)
        assert verify_production_provenance(r) is True
        assert _bridge(r).status is BridgeStatus.EVIDENCE_BRIDGED_UNQUALIFIED

    def test_caller_created_result_with_independent_true_refused(self, monkeypatch):
        r = _genuine(monkeypatch)
        # Same genuine composition + fields, but constructed by a caller (no capability).
        forged = SecIngestionResult(
            status=SecIngestionStatus.EVIDENCE_READY_UNQUALIFIED,
            cik=r.cik,
            accession=r.accession,
            payload_sha256=r.payload_sha256,
            composition=r.composition,
            independent=True,
        )
        assert verify_production_provenance(forged) is False
        assert _bridge(forged).status is BridgeStatus.PROVENANCE_INVALID

    def test_missing_provenance_fails_closed(self, monkeypatch):
        r = _genuine(monkeypatch)
        assert _bridge(replace(r, provenance=None)).status is BridgeStatus.PROVENANCE_INVALID

    def test_value_mutated_composition_refused(self, monkeypatch):
        r = _genuine(monkeypatch)
        mutated = _replace_obs(
            r.composition,
            lambda o: o.metric is CanonicalMetric.REVENUE,
            lambda o: replace(o, fact=replace(o.fact, value=float(o.fact.value) + 1.0)),
        )
        stale = replace(r, composition=mutated)  # genuine provenance now stale
        assert verify_production_provenance(stale) is False
        assert _bridge(stale).status is BridgeStatus.PROVENANCE_INVALID

    def test_post_ingestion_composition_replacement_refused(self, monkeypatch):
        r = _genuine(monkeypatch)
        other = replace(r.composition, accepted=tuple(r.composition.accepted)[:-1])
        assert _bridge(replace(r, composition=other)).status is BridgeStatus.PROVENANCE_INVALID

    def test_decision_replacement_refused(self, monkeypatch):
        r = _genuine(monkeypatch)
        other_decision = _first(r.composition, "capex").decision
        swapped = _replace_obs(
            r.composition,
            lambda o: o.metric is CanonicalMetric.REVENUE,
            lambda o: replace(o, decision=other_decision),
        )
        assert _bridge(replace(r, composition=swapped)).status is BridgeStatus.PROVENANCE_INVALID

    def test_serialization_cannot_recreate_provenance(self, monkeypatch):
        import pickle

        r = _genuine(monkeypatch)
        assert "provenance" not in r.as_dict()  # capability never serialised
        with pytest.raises(TypeError):
            pickle.dumps(r)
        assert _bridge(replace(r, provenance=None)).status is BridgeStatus.PROVENANCE_INVALID

    def test_caller_supplied_client_remains_non_independent(self):
        r = ingest_sec_evidence(_data(), cutoff=_CUTOFF, client=_test_client(_payload()))
        assert r.independent is False
        assert verify_production_provenance(r) is False
        assert _bridge(r).status is BridgeStatus.SOURCE_NOT_INDEPENDENT

    def test_provenance_valid_result_remains_unqualified(self, monkeypatch):
        r = _genuine(monkeypatch)
        assert verify_production_provenance(r) is True
        b = _bridge(r)
        assert b.qualified is False
        assert b.status is BridgeStatus.EVIDENCE_BRIDGED_UNQUALIFIED


# ===========================================================================
# T70 — real FinancialData reaches the builder's real (post-binding) gate
# ===========================================================================
class TestRealFinancialDataBuilderRefusal:
    def test_real_financial_data_reaches_builder_refusal(self, monkeypatch):
        from data.models import FinancialData, FinancialStatement, MarketData

        r = _genuine(monkeypatch)
        b = _bridge(r)
        assert b.status is BridgeStatus.EVIDENCE_BRIDGED_UNQUALIFIED
        # Matching currency + supplied issuer CIK: currency and identity bind, so
        # the builder reaches the real evidence gate. Annual-only evidence has no
        # shares fact, so the share-concept gate refuses — never QUALIFIED.
        data = FinancialData(
            ticker="AAPL",
            market=MarketData(currency="USD", current_price=180.0),
            ttm=FinancialStatement(
                period_end="2023-09-30", currency="USD", revenue=100e9, shares_outstanding=15e9
            ),
            annual_income=[
                FinancialStatement(period_end="2023-09-30", currency="USD", revenue=100e9),
                FinancialStatement(period_end="2022-09-30", currency="USD", revenue=90e9),
            ],
        )
        data.market.security_identifier = "AAPL"
        built = build_qualification_context(
            data,
            ticker="AAPL",
            cutoff=_CUTOFF,
            observations=dict(b.observations),
            mappings=dict(b.mappings),
            target_cik=r.cik,
        )
        # Exact tuple: an unexpected extra reason cannot silently pass.
        assert tuple(built.reasons) == ("CONTEXT_SHARE_CONCEPT_MISSING",)
        assert not any(
            "IdentityError" in x or "CONTEXT_CONSTRUCTION_ERROR" in x for x in built.reasons
        )
        assert built.status == "REJECTED"
        assert built.status != "QUALIFIED"
        assert built.context is None
