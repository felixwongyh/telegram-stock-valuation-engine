"""T78 — evidence_qualification_from_snapshot enforces security identity (R1/R2).

`final_qualification.evidence_qualification_from_snapshot` must independently
validate the current target ticker even when called directly (without the
builder). A GOOG snapshot must not qualify a GOOGL target and vice versa;
missing identity fails closed. Same-security identity must not bypass the
evidence-completeness gate.
"""

from __future__ import annotations

import analysis.evidence_context_builder as ecb
from analysis.final_qualification import evidence_qualification_from_snapshot
from analysis.historical_evidence_snapshot import _compute_mac
from tests.audit.test_t18_a03_m5_snapshot_composer import CUT, ENTITY, _compose


def _snap(ticker):
    snap = _compose(ticker=ticker).qualified
    assert snap is not None
    return snap


class TestEvidenceQualificationFromSnapshot:
    def test_goog_snapshot_rejected_for_googl_direct(self):
        out = evidence_qualification_from_snapshot(_snap("GOOG"), ticker="GOOGL")
        assert out["status"] == "REJECTED"
        assert out["ok"] is False

    def test_googl_snapshot_rejected_for_goog_direct(self):
        out = evidence_qualification_from_snapshot(_snap("GOOGL"), ticker="GOOG")
        assert out["status"] == "REJECTED"
        assert out["ok"] is False

    def test_same_security_passes_identity_but_not_evidence_gate(self):
        # Identity passes (GOOG==GOOG) but required facts are incomplete ->
        # MISSING_EVIDENCE, never a silent QUALIFIED.
        out = evidence_qualification_from_snapshot(_snap("GOOG"), ticker="GOOG")
        assert out["status"] == "MISSING_EVIDENCE"
        assert out["ok"] is False

    def test_missing_ticker_fails_closed(self):
        out = evidence_qualification_from_snapshot(_snap("GOOG"), ticker=None)
        assert out["status"] == "REJECTED"

    def test_whitespace_ticker_fails_closed(self):
        out = evidence_qualification_from_snapshot(_snap("GOOG"), ticker="   ")
        assert out["status"] == "REJECTED"

    def test_cik_only_snapshot_rejected_for_ticker(self):
        out = evidence_qualification_from_snapshot(_snap(None), ticker="GOOG")
        assert out["status"] == "REJECTED"


class _FakePayload:
    """Minimal payload with a constant fingerprint to isolate the MAC input."""

    def __init__(self, ticker: str) -> None:
        self.ticker = ticker
        self.cutoff = CUT
        self.entity_cik = ENTITY
        self.schema_version = "v"
        self.canonicalization_version = "c"

    def fingerprint(self) -> str:
        return "constant-fingerprint"


class TestComputeMacBindsTicker:
    def test_mac_changes_with_ticker_holding_fingerprint(self):
        # If "ticker" were removed from _compute_mac, both MACs would be equal.
        assert _compute_mac(_FakePayload("GOOG")) != _compute_mac(_FakePayload("GOOGL"))


class TestReverseDcfPropagatesTargetTicker:
    def test_reverse_dcf_passes_independent_target_ticker(self, monkeypatch):
        from models.reverse_dcf import ReverseDCFModel
        from tests.audit import test_t18_a04_valuation_qualification as t18

        captured = []
        real = ecb.validate_snapshot_values

        def spy(snapshot, data, *, target_cik=None, cutoff=None, target_ticker=None):
            captured.append(target_ticker)
            return real(
                snapshot, data, target_cik=target_cik, cutoff=cutoff,
                target_ticker=target_ticker,
            )

        monkeypatch.setattr(ecb, "validate_snapshot_values", spy)
        data = t18._model_data()
        # Mismatched snapshot ticker -> reverse_dcf's own pre-solve check runs
        # first. Every validate call on this path must carry the independent
        # target ticker; dropping reverse_dcf's pass yields a None here.
        ReverseDCFModel().run(
            data, t18._profile(), valuation_cutoff=t18.CUTOFF,
            qualified_snapshot=_snap("GOOG"),
        )
        assert captured
        assert all(tt == data.ticker for tt in captured)


