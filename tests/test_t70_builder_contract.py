"""T70 — qualification builder evidence-contract closure (Role A).

Real ``FinancialData`` + genuine bridge evidence. Verifies the builder binds
currency / security identity / CIK and refuses annual-only evidence (no TTM,
no balance sheet, no signer) — never QUALIFIED. Some deeper gates (CIK match,
attestation, TTM) sit behind the share-concept / attestation gates and are
structurally unreachable for annual-only evidence without a production signer;
those cases assert the refusal outcome (REJECTED, never QUALIFIED) rather than
an unreachable specific reason.
"""

from __future__ import annotations

from dataclasses import replace

from analysis.evidence_context_builder import build_qualification_context
from analysis.metric_reconciliation import CanonicalMetric
from analysis.sec_evidence_bridge import BridgeStatus
from data.models import FinancialData, FinancialStatement, MarketData
from tests.test_t61_sec_provenance_boundary import _CUTOFF
from tests.test_t64_sec_evidence_bridge import (
    _bridge,
    _genuine,
    _mutate,
    _replace_obs,
)


def _data(
    *,
    ticker: str = "AAPL",
    currency: str = "USD",
    ttm_currency: str = "USD",
    market_currency: str = "USD",
    security_identifier: str = "__default__",
) -> FinancialData:
    market = MarketData(currency=market_currency, current_price=180.0)
    market.security_identifier = ticker if security_identifier == "__default__" else security_identifier
    return FinancialData(
        ticker=ticker,
        market=market,
        ttm=FinancialStatement(
            period_end="2023-09-30",
            currency=ttm_currency,
            revenue=100e9,
            shares_outstanding=15e9,
        ),
        annual_income=[
            FinancialStatement(period_end="2023-09-30", currency=currency, revenue=100e9),
            FinancialStatement(period_end="2022-09-30", currency=currency, revenue=90e9),
        ],
    )


def _build(monkeypatch, data, *, target_cik="__default__", ticker="AAPL",
           observations=None, mappings=None, cutoff=_CUTOFF):
    r = _genuine(monkeypatch)
    b = _bridge(r)
    cik = r.cik if target_cik == "__default__" else target_cik
    return build_qualification_context(
        data,
        ticker=ticker,
        cutoff=cutoff,
        observations=dict(observations if observations is not None else b.observations),
        mappings=dict(mappings if mappings is not None else b.mappings),
        target_cik=cik,
    ), r, b


class TestBindingAndRefusals:
    def test_matching_identity_and_currency_reaches_real_gate(self, monkeypatch):
        built, _, _ = _build(monkeypatch, _data())
        assert built.status == "REJECTED"
        assert tuple(built.reasons) == ("CONTEXT_SHARE_CONCEPT_MISSING",)
        assert built.status != "QUALIFIED"
        assert built.context is None

    def test_missing_market_currency_refused(self, monkeypatch):
        built, _, _ = _build(monkeypatch, _data(market_currency=None))
        assert built.status == "REJECTED"
        assert "CURRENCY:MARKET_CURRENCY_MISSING" in built.reasons
        assert built.status != "QUALIFIED"

    def test_missing_ttm_currency_refused(self, monkeypatch):
        built, _, _ = _build(monkeypatch, _data(ttm_currency=None))
        assert built.status == "REJECTED"
        assert "CURRENCY:TTM_CURRENCY_MISSING" in built.reasons
        assert built.status != "QUALIFIED"

    def test_data_vs_evidence_currency_mismatch_refused(self, monkeypatch):
        # Data is EUR, the bridge evidence is USD -> a currency disagreement.
        built, _, _ = _build(
            monkeypatch,
            _data(currency="EUR", ttm_currency="EUR", market_currency="EUR"),
        )
        assert built.status == "REJECTED"
        assert any(str(x).startswith("CURRENCY:") for x in built.reasons)
        assert built.status != "QUALIFIED"

    def test_bridge_refuses_mixed_evidence_units(self, monkeypatch):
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

    def test_mismatched_ticker_refused(self, monkeypatch):
        built, _, _ = _build(monkeypatch, _data(ticker="AAPL"), ticker="MSFT")
        assert built.status == "REJECTED"
        assert tuple(built.reasons) == ("TARGET_TICKER_CONFLICT",)

    def test_missing_ticker_refused(self, monkeypatch):
        built, _, _ = _build(monkeypatch, _data(ticker=""), ticker=None)
        assert built.status == "REJECTED"
        assert "TARGET_TICKER_MISSING" in built.reasons
        assert built.status != "QUALIFIED"

    def test_missing_cik_refused(self, monkeypatch):
        built, _, _ = _build(monkeypatch, _data(), target_cik=None)
        assert built.status == "REJECTED"
        assert "TARGET_CIK_MISSING" in built.reasons
        assert built.status != "QUALIFIED"

    def test_mismatched_cik_refused(self, monkeypatch):
        # The CIK-match gate sits behind the (unprovisioned) attestation gate, so
        # annual-only evidence is refused earlier — the outcome is still a refusal.
        built, _, _ = _build(monkeypatch, _data(), target_cik="0000999999")
        assert built.status == "REJECTED"
        assert built.status != "QUALIFIED"
        assert built.context is None

    def test_orphan_mapping_refused(self, monkeypatch):
        _, _, b = _build(monkeypatch, _data())  # warm a genuine bridge
        built, _, _ = _build(
            monkeypatch,
            _data(),
            mappings={**dict(b.mappings), "annual:revenue:1999-12-31": None},
        )
        assert built.status == "REJECTED"
        assert tuple(built.reasons) == ("MAPPING_OBSERVATION_MISMATCH:ORPHAN_MAPPING",)

    def test_unmapped_observation_refused(self, monkeypatch):
        _, _, b = _build(monkeypatch, _data())
        some_key = next(iter(b.mappings))
        reduced = {k: v for k, v in b.mappings.items() if k != some_key}
        built, _, _ = _build(monkeypatch, _data(), mappings=reduced)
        assert built.status == "REJECTED"
        assert tuple(built.reasons) == ("MAPPING_OBSERVATION_MISMATCH:UNMAPPED_OBSERVATION",)


class TestAnnualOnlyNeverQualifies:
    def test_annual_only_without_ttm_or_balance_sheet_refused(self, monkeypatch):
        built, _, _ = _build(monkeypatch, _data())
        assert built.status == "REJECTED"
        assert built.status != "QUALIFIED"
        assert built.context is None

    def test_missing_annual_driver_bridge_refuses(self, monkeypatch):
        r = _genuine(monkeypatch)
        comp = replace(
            r.composition,
            accepted=tuple(o for o in r.composition.accepted if o.metric is not CanonicalMetric.CAPEX),
        )
        b = _bridge(_mutate(r, comp))
        assert b.status is BridgeStatus.INCOMPLETE_ANNUAL_EVIDENCE

    def test_post_cutoff_evidence_bridge_refuses(self, monkeypatch):
        r = _genuine(monkeypatch)
        early = __import__("datetime").datetime(2023, 11, 15, tzinfo=__import__("datetime").timezone.utc)
        b = _bridge(r, cutoff=early)
        assert b.status is BridgeStatus.CUTOFF_INVALID

    def test_duplicate_mapping_bridge_refuses(self, monkeypatch):
        r = _genuine(monkeypatch)
        from tests.test_t64_sec_evidence_bridge import _first

        base = _first(r.composition, "revenue")
        dup = replace(base, concept="us-gaap:RevenuesDuplicate")
        comp = replace(r.composition, accepted=tuple(r.composition.accepted) + (dup,))
        b = _bridge(_mutate(r, comp))
        assert b.status is BridgeStatus.DUPLICATE_OBSERVATION


class TestSerializedEvidenceCannotQualify:
    def test_reconstructed_result_loses_provenance(self, monkeypatch):
        from analysis.sec_evidence_ingestion import SecIngestionResult, SecIngestionStatus

        r = _genuine(monkeypatch)
        assert "provenance" not in r.as_dict()
        reconstructed = SecIngestionResult(
            status=SecIngestionStatus.EVIDENCE_READY_UNQUALIFIED,
            cik=r.cik,
            accession=r.accession,
            payload_sha256=r.payload_sha256,
            composition=r.composition,
            independent=True,
        )
        b = _bridge(reconstructed)
        assert b.status is BridgeStatus.PROVENANCE_INVALID
        assert b.qualified is False
