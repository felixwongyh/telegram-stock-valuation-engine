"""T76 — QualifiedSnapshot security identity binding (Role A).

A snapshot capability must bind the exact security (ticker), not merely the
issuer CIK. A snapshot for GOOG must not qualify GOOGL even with the same CIK,
cutoff and facts. Real ``compose_snapshot`` capabilities; refusal is a
qualification outcome, never QUALIFIED.
"""

from __future__ import annotations

from datetime import date

import pytest

from analysis.evidence_context_builder import (
    build_qualification_context,
    validate_snapshot_values,
)
from analysis.historical_evidence_snapshot import (
    QualificationError,
    QualifiedSnapshot,
    require_qualified,
)
from data.models import FinancialData, FinancialStatement, MarketData
from tests.audit.test_t18_a03_m5_snapshot_composer import CUT, ENTITY, PE, _compose


def _data(*, ticker: str, period_end=PE) -> FinancialData:
    data = FinancialData(
        ticker=ticker,
        market=MarketData(currency="USD", current_price=180.0),
        ttm=FinancialStatement(period_end=period_end, currency="USD", revenue=1.0),
        annual_income=[
            FinancialStatement(period_end=period_end, currency="USD", revenue=1.0)
        ],
    )
    data.cik = ENTITY
    return data


def _snap(ticker):
    snap = _compose(ticker=ticker).qualified
    assert snap is not None
    return snap


class TestSameCikDifferentSecurities:
    def test_goog_snapshot_rejected_for_googl(self):
        snap = _snap("GOOG")
        result = validate_snapshot_values(
            snap, _data(ticker="GOOGL"), target_cik=ENTITY, cutoff=CUT,
            target_ticker="GOOGL",
        )
        assert "SNAPSHOT_SECURITY_MISMATCH" in result
        with pytest.raises(QualificationError):
            require_qualified(snap, cutoff=CUT, entity_cik=ENTITY, ticker="GOOGL")

    def test_googl_snapshot_rejected_for_goog(self):
        snap = _snap("GOOGL")
        result = validate_snapshot_values(
            snap, _data(ticker="GOOG"), target_cik=ENTITY, cutoff=CUT,
            target_ticker="GOOG",
        )
        assert "SNAPSHOT_SECURITY_MISMATCH" in result
        with pytest.raises(QualificationError):
            require_qualified(snap, cutoff=CUT, entity_cik=ENTITY, ticker="GOOG")

    def test_builder_rejects_snapshot_for_other_security(self):
        snap = _snap("GOOG")
        built = build_qualification_context(
            _data(ticker="GOOGL"), ticker="GOOGL", cutoff=CUT,
            qualified_snapshot=snap, target_cik=ENTITY,
        )
        assert built.status == "REJECTED"
        assert built.status != "QUALIFIED"
        assert "SNAPSHOT_SECURITY_MISMATCH" in built.reasons


class TestSameSecurity:
    def test_same_security_identity_passes(self):
        snap = _snap("GOOG")
        facts = require_qualified(snap, cutoff=CUT, entity_cik=ENTITY, ticker="GOOG")
        assert facts  # identity + authority passed

    def test_identity_passing_does_not_bypass_later_gate(self):
        # Identity passes (GOOG==GOOG) but the fact period does not match the
        # target statement period -> refused for a non-identity reason.
        snap = _snap("GOOG")
        built = build_qualification_context(
            _data(ticker="GOOG", period_end=date(1999, 12, 31)), ticker="GOOG",
            cutoff=CUT, qualified_snapshot=snap, target_cik=ENTITY,
        )
        assert built.status == "REJECTED"
        for identity_reason in (
            "SNAPSHOT_SECURITY_MISMATCH",
            "SNAPSHOT_SECURITY_MISSING",
            "SNAPSHOT_TICKER_MISSING",
        ):
            assert identity_reason not in built.reasons


class TestMissingIdentity:
    def test_cik_only_snapshot_rejected_for_ticker(self):
        snap = _snap(None)  # no ticker bound
        with pytest.raises(QualificationError):
            require_qualified(snap, cutoff=CUT, entity_cik=ENTITY, ticker="GOOG")
        result = validate_snapshot_values(
            snap, _data(ticker="GOOG"), target_cik=ENTITY, cutoff=CUT,
            target_ticker="GOOG",
        )
        assert "SNAPSHOT_SECURITY_MISSING" in result

    def test_whitespace_snapshot_identity_is_empty(self):
        snap = _snap("   ")  # normalises to empty
        with pytest.raises(QualificationError):
            require_qualified(snap, cutoff=CUT, entity_cik=ENTITY, ticker="GOOG")
        result = validate_snapshot_values(
            snap, _data(ticker="GOOG"), target_cik=ENTITY, cutoff=CUT,
            target_ticker="GOOG",
        )
        assert "SNAPSHOT_SECURITY_MISSING" in result

    def test_missing_target_ticker_fails_closed(self):
        snap = _snap("GOOG")
        result = validate_snapshot_values(
            snap, _data(ticker=""), target_cik=ENTITY, cutoff=CUT, target_ticker=None
        )
        assert "SNAPSHOT_TICKER_MISSING" in result


class TestChangedIdentity:
    def test_different_security_changes_fingerprint_and_mac(self):
        goog = _snap("GOOG")
        googl = _snap("GOOGL")
        assert goog.payload.fingerprint() != googl.payload.fingerprint()
        assert goog._mac != googl._mac

    def test_forged_ticker_with_original_mac_rejected(self):
        # A GOOGL payload carrying GOOG's MAC must be rejected (MAC binds ticker).
        goog = _snap("GOOG")
        googl = _snap("GOOGL")
        forged = object.__new__(QualifiedSnapshot)
        object.__setattr__(forged, "_payload", googl.payload)
        object.__setattr__(forged, "_fingerprint", googl.payload.fingerprint())
        object.__setattr__(forged, "_mac", goog._mac)
        with pytest.raises(QualificationError):
            require_qualified(forged, cutoff=CUT, entity_cik=ENTITY, ticker="GOOGL")
