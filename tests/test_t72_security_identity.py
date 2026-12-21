"""T72 — security identity cross-validation (Role A).

The identity contract is ticker-based: a declared ``security_identifier`` must
normalise to the ticker. A non-ticker identifier (FIGI, exchange-qualified) has
no trusted mapping here and is unverifiable. Real ``FinancialData`` + genuine
bridge evidence; the evidence-ingestion branch requires a declared identity and
refuses when it is absent, inconsistent or unverifiable — never QUALIFIED.
"""

from __future__ import annotations

import pytest

from analysis.evidence_context_builder import (
    build_qualification_context,
    context_provenance_digest,
    evidence_context_payload,
)
from analysis.valuation_qualification import ValuationEvidenceContext
from data.models import FinancialData, FinancialStatement, MarketData
from tests.test_t61_sec_provenance_boundary import _CUTOFF
from tests.test_t70_builder_contract import _build, _data


def _reasons(monkeypatch, data, *, ticker="AAPL"):
    built, _, _ = _build(monkeypatch, data, ticker=ticker)
    assert built.status == "REJECTED"
    assert built.status != "QUALIFIED"
    assert built.context is None
    return tuple(built.reasons)


class TestTickerCrossValidation:
    def test_matching_identifier_reaches_real_gate(self, monkeypatch):
        built, _, _ = _build(
            monkeypatch, _data(ticker="AAPL", security_identifier="AAPL")
        )
        assert built.status == "REJECTED"
        assert tuple(built.reasons) == ("CONTEXT_SHARE_CONCEPT_MISSING",)

    def test_aapl_ticker_with_msft_identifier_refused(self, monkeypatch):
        assert _reasons(
            monkeypatch, _data(ticker="AAPL", security_identifier="MSFT")
        ) == ("SECURITY_IDENTIFIER_MISMATCH",)

    def test_msft_ticker_with_aapl_identifier_refused(self, monkeypatch):
        assert _reasons(
            monkeypatch, _data(ticker="MSFT", security_identifier="AAPL"), ticker="MSFT"
        ) == ("SECURITY_IDENTIFIER_MISMATCH",)

    def test_context_copied_identifier_does_not_bypass(self, monkeypatch):
        # The builder copies data.market.security_identifier into the context; a
        # copied inconsistent value must still be refused against the ticker.
        assert _reasons(
            monkeypatch, _data(ticker="AAPL", security_identifier="MSFT")
        ) == ("SECURITY_IDENTIFIER_MISMATCH",)


class TestMissingAndUnverifiableIdentity:
    def test_missing_ticker_refused(self, monkeypatch):
        assert _reasons(
            monkeypatch, _data(ticker="", security_identifier=""), ticker=None
        ) == ("TARGET_TICKER_MISSING",)

    def test_missing_security_identifier_refused(self, monkeypatch):
        assert _reasons(
            monkeypatch, _data(ticker="AAPL", security_identifier="")
        ) == ("SECURITY_IDENTITY_UNVERIFIABLE",)

    def test_empty_identifier_refused(self, monkeypatch):
        assert _reasons(
            monkeypatch, _data(ticker="AAPL", security_identifier="   ")
        ) == ("SECURITY_IDENTITY_UNVERIFIABLE",)

    def test_whitespace_and_case_normalisation(self, monkeypatch):
        built, _, _ = _build(
            monkeypatch, _data(ticker="AAPL", security_identifier="  aapl ")
        )
        assert built.status == "REJECTED"
        assert tuple(built.reasons) == ("CONTEXT_SHARE_CONCEPT_MISSING",)

    def test_exchange_qualified_identifier_unverifiable(self, monkeypatch):
        assert _reasons(
            monkeypatch, _data(ticker="AAPL", security_identifier="AAPL:NASDAQ")
        ) == ("SECURITY_IDENTITY_UNVERIFIABLE",)

    def test_provider_specific_figi_unverifiable(self, monkeypatch):
        assert _reasons(
            monkeypatch, _data(ticker="AAPL", security_identifier="BBG000B9XRY4")
        ) == ("SECURITY_IDENTITY_UNVERIFIABLE",)

    def test_adr_vs_ordinary_refused(self, monkeypatch):
        # 9988.HK is a ticker-shaped international symbol; a distinct ADR (BABA)
        # is a different security -> mismatch (still a refusal, never QUALIFIED).
        assert _reasons(
            monkeypatch, _data(ticker="BABA", security_identifier="9988.HK"), ticker="BABA"
        ) == ("SECURITY_IDENTIFIER_MISMATCH",)

    def test_distinct_share_classes_refused(self, monkeypatch):
        assert _reasons(
            monkeypatch, _data(ticker="BRK.B", security_identifier="BRK.A"), ticker="BRK.B"
        ) == ("SECURITY_IDENTIFIER_MISMATCH",)


class TestIdentityFingerprint:
    def _ctx(self, sec_id: str) -> ValuationEvidenceContext:
        return ValuationEvidenceContext(
            cutoff=_CUTOFF,
            ticker="AAPL",
            currency="USD",
            security_identifier=sec_id,
            share_basis="ttm",
        )

    def test_payload_preserves_identity(self):
        assert evidence_context_payload(self._ctx("AAPL"))["security_identifier"] == "AAPL"

    def test_signed_payload_changes_with_security_identity(self):
        # The attestation signs ``evidence_context_payload``; a changed identity
        # must change the signed payload (so a signature cannot be reused).
        a = evidence_context_payload(self._ctx("AAPL"))
        b = evidence_context_payload(self._ctx("MSFT"))
        assert a["security_identifier"] == "AAPL"
        assert b["security_identifier"] == "MSFT"
        assert a != b

    def test_provenance_digest_stable_for_same_identity(self):
        assert context_provenance_digest(self._ctx("AAPL")) == context_provenance_digest(
            self._ctx("AAPL")
        )


# ===========================================================================
# T74 R1 — international (exchange-suffixed, numeric-leading) ticker formats
# ===========================================================================
class TestInternationalTickers:
    @pytest.mark.parametrize(
        "tkr", ["AAPL", "BRK.B", "9988.HK", "0700.HK", "600519.SS", "7203.T"]
    )
    def test_consistent_identifier_passes_identity(self, monkeypatch, tkr):
        built, _, _ = _build(
            monkeypatch, _data(ticker=tkr, security_identifier=tkr), ticker=tkr
        )
        assert built.status == "REJECTED"
        assert tuple(built.reasons) == ("CONTEXT_SHARE_CONCEPT_MISSING",)

    def test_7203T_suffix_intact_and_distinct(self, monkeypatch):
        # Different exchange suffix, same numeric root -> mismatch (suffix kept).
        assert _reasons(
            monkeypatch,
            _data(ticker="7203.T", security_identifier="7203.SZ"),
            ticker="7203.T",
        ) == ("SECURITY_IDENTIFIER_MISMATCH",)
        # Bare numeric root (no suffix) is not a supported ticker -> unverifiable
        # (never int-coerced into a match).
        assert _reasons(
            monkeypatch,
            _data(ticker="7203.T", security_identifier="7203"),
            ticker="7203.T",
        ) == ("SECURITY_IDENTITY_UNVERIFIABLE",)

    def test_numeric_leading_distinct_refused(self, monkeypatch):
        assert _reasons(
            monkeypatch,
            _data(ticker="9988.HK", security_identifier="0700.HK"),
            ticker="9988.HK",
        ) == ("SECURITY_IDENTIFIER_MISMATCH",)

    def test_leading_zero_not_stripped(self, monkeypatch):
        # 0700.HK must not collapse to 700.HK (no int conversion / zero stripping).
        assert _reasons(
            monkeypatch,
            _data(ticker="0700.HK", security_identifier="700.HK"),
            ticker="0700.HK",
        ) == ("SECURITY_IDENTIFIER_MISMATCH",)

    def test_exchange_qualified_colon_unverifiable(self, monkeypatch):
        assert _reasons(
            monkeypatch, _data(ticker="AAPL", security_identifier="AAPL:NASDAQ")
        ) == ("SECURITY_IDENTITY_UNVERIFIABLE",)

    def test_figi_like_unverifiable(self, monkeypatch):
        assert _reasons(
            monkeypatch, _data(ticker="AAPL", security_identifier="BBG000B9XRY4")
        ) == ("SECURITY_IDENTITY_UNVERIFIABLE",)


# ===========================================================================
# T74 R3 — data-side identity mismatch via the qualification_context branch
# ===========================================================================
def _minimal_data(*, market_security: str) -> FinancialData:
    data = FinancialData(
        ticker="AAPL",
        market=MarketData(currency="USD", current_price=180.0),
        ttm=FinancialStatement(period_end="2023-09-30", currency="USD", revenue=100e9),
        annual_income=[
            FinancialStatement(period_end="2023-09-30", currency="USD", revenue=100e9)
        ],
    )
    data.market.security_identifier = market_security
    return data


def _minimal_context(*, sec_id: str) -> ValuationEvidenceContext:
    return ValuationEvidenceContext(
        cutoff=_CUTOFF,
        ticker="AAPL",
        currency="USD",
        security_identifier=sec_id,
        share_basis="ttm",
        source_records={
            "0000320193-23-000106": {
                "cik": "320193",
                "period_end": "2023-09-30",
                "filed": "2023-11-03",
                "source_sha256": "x",
                "unit": "USD",
            }
        },
    )


class TestDataSideIdentityMismatch:
    def test_data_side_mismatch_refused(self):
        # Context consistent (AAPL), data inconsistent (MSFT) -> the data-side
        # identity check must independently refuse. Reaches the identity gate
        # (currency/cutoff/CIK/ticker pass) — not an unrelated missing-data gate.
        built = build_qualification_context(
            _minimal_data(market_security="MSFT"),
            ticker="AAPL",
            cutoff=_CUTOFF,
            qualification_context=_minimal_context(sec_id="AAPL"),
            target_cik="320193",
        )
        assert tuple(built.reasons) == ("SECURITY_IDENTIFIER_MISMATCH",)
        assert built.status == "REJECTED"
        assert built.status != "QUALIFIED"
        assert built.context is None

    def test_context_side_mismatch_refused(self):
        # Context inconsistent (MSFT), data consistent (AAPL) -> the context-side
        # identity check must independently refuse.
        built = build_qualification_context(
            _minimal_data(market_security="AAPL"),
            ticker="AAPL",
            cutoff=_CUTOFF,
            qualification_context=_minimal_context(sec_id="MSFT"),
            target_cik="320193",
        )
        assert tuple(built.reasons) == ("SECURITY_IDENTIFIER_MISMATCH",)
        assert built.status == "REJECTED"
        assert built.context is None
