"""T82 — adversarial tests for the security-identity contract.

These drive the production builders (``build_security_identity`` /
``verified_identifier``) and the ``MarketData`` integration, not hand-built
expectations. No live provider calls: the Yahoo identity is exercised through the
same builder the provider uses.
"""

from __future__ import annotations


from analysis.security_identity import (
    SecurityIdentityStatus,
    build_security_identity,
    normalize_ticker,
    verified_identifier,
)
from analysis.valuation_input_identity import _object_fields
from data.models import MarketData


class TestLevels:
    def test_valid_verified_identity(self):
        ident = build_security_identity(
            original_ticker="AAPL", issuer_cik="0000320193",
            share_class="CommonStock", source="sec",
        )
        assert ident.validation_status is SecurityIdentityStatus.VERIFIED
        assert ident.is_verified()
        assert verified_identifier(ident) == "AAPL"

    def test_missing_identifier_is_absent(self):
        ident = build_security_identity(original_ticker="", source="yahoo")
        assert ident.validation_status is SecurityIdentityStatus.ABSENT
        assert verified_identifier(ident) is None

    def test_cik_only_is_not_a_security_identity(self):
        ident = build_security_identity(
            original_ticker="AAPL", issuer_cik="0000320193", source="sec",
        )
        assert ident.validation_status is SecurityIdentityStatus.ISSUER_ONLY
        assert "CIK_NOT_SHARE_CLASS" in ident.reasons
        assert verified_identifier(ident) is None

    def test_ticker_only_is_not_independent_proof(self):
        ident = build_security_identity(original_ticker="AAPL", source="yahoo")
        assert ident.validation_status is SecurityIdentityStatus.TICKER_ONLY
        assert "TICKER_NOT_INDEPENDENT_PROOF" in ident.reasons
        assert verified_identifier(ident) is None


class TestConflicts:
    def test_conflicting_ticker_is_ambiguous(self):
        ident = build_security_identity(
            original_ticker="AAPL", conflicting_ticker="MSFT", source="yahoo",
        )
        assert ident.validation_status is SecurityIdentityStatus.AMBIGUOUS
        assert "TICKER_CONFLICT" in ident.reasons

    def test_conflicting_cik_is_ambiguous(self):
        ident = build_security_identity(
            original_ticker="AAPL", issuer_cik="0000320193",
            conflicting_cik="0000789019", source="sec",
        )
        assert ident.validation_status is SecurityIdentityStatus.AMBIGUOUS
        assert "CIK_CONFLICT" in ident.reasons

    def test_same_cik_different_share_class_are_distinct(self):
        a = build_security_identity(
            original_ticker="BRK.A", issuer_cik="0001067983",
            share_class="ClassA", source="sec",
        )
        b = build_security_identity(
            original_ticker="BRK.B", issuer_cik="0001067983",
            share_class="ClassB", source="sec",
        )
        # Same issuer CIK, but the identities are NOT interchangeable.
        assert a.issuer_cik == b.issuer_cik
        assert (a.share_class, a.normalized_ticker) != (b.share_class, b.normalized_ticker)
        # And a CIK-only record cannot stand in for either share class.
        cik_only = build_security_identity(original_ticker="BRK.B", issuer_cik="0001067983")
        assert cik_only.validation_status is SecurityIdentityStatus.ISSUER_ONLY


class TestTickerFidelity:
    def test_international_suffix_preserved(self):
        for t in ("0700.HK", "9988.HK", "600519.SS", "7203.T"):
            assert normalize_ticker(t) == t
            assert build_security_identity(original_ticker=t).normalized_ticker == t

    def test_leading_zeroes_not_coerced_to_int(self):
        ident = build_security_identity(original_ticker="0700.HK")
        assert ident.normalized_ticker == "0700.HK"
        assert isinstance(ident.normalized_ticker, str)
        # A pure-numeric token keeps its leading zero (never int()).
        assert normalize_ticker("00700") == "00700"


class TestMarketDataIntegration:
    def test_marketdata_defaults_fail_closed(self):
        m = MarketData()
        assert m.security_identifier is None
        assert m.security_identity is None

    def test_identity_attrs_excluded_from_valuation_input_fingerprint(self):
        # Adding the identity must not perturb the hashed valuation-input fields.
        assert "security_identifier" not in _object_fields(MarketData())
        assert "security_identity" not in _object_fields(MarketData())

    def test_synthetic_marketdata_carries_no_verified_identity(self):
        from data.providers import SyntheticDataProvider

        data = SyntheticDataProvider().get_financial_data("AAPL")
        # Synthetic data is not a verified security → identity must be absent.
        assert getattr(data.market, "security_identifier", None) is None
