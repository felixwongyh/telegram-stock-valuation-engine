"""T72 — security identity cross-validation (Role A).

The identity contract is ticker-based: a declared ``security_identifier`` must
normalise to the ticker. A non-ticker identifier (FIGI, exchange-qualified) has
no trusted mapping here and is unverifiable. Real ``FinancialData`` + genuine
bridge evidence; the evidence-ingestion branch requires a declared identity and
refuses when it is absent, inconsistent or unverifiable — never QUALIFIED.
"""

from __future__ import annotations

from analysis.evidence_context_builder import (
    context_provenance_digest,
    evidence_context_payload,
)
from analysis.valuation_qualification import ValuationEvidenceContext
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

    def test_adr_vs_ordinary_unverifiable(self, monkeypatch):
        assert _reasons(
            monkeypatch, _data(ticker="BABA", security_identifier="9988.HK"), ticker="BABA"
        ) == ("SECURITY_IDENTITY_UNVERIFIABLE",)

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
