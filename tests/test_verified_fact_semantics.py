"""Pins the two-level contract of ``SecVerifiedFactVerifier``.

``verify()`` answers two independent questions:

1. filing level — does this accession resolve to *this issuer's* real filing?
2. fact level — does that filing state the segment's revenue, and is the valued
   amount equal to it?

Collapsing them is the failure mode this file guards: if a period mismatch made
``verified`` false, a real filing would read as "does not exist"; if association
alone made ``verified_values`` true, a caller could pair any number with a real
accession.

The source is stubbed at the seam, so no SEC artifact is read and nothing here
can reach the network.
"""
from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from analysis.verified_fact import (  # noqa: E402
    FactRefusal,
    SecVerifiedFactVerifier,
    VerifiedSegmentFact,
)

_ACCESSION = "0001403161-26-000134"
_FILING_PERIOD = "2026-10-29"
_TICKER = "V"


class _StubSource:
    """A ``SecVerifiedFactSource`` stand-in: returns fixed answers, no I/O."""

    def __init__(self, *, filing=None, refusal=None, fact=None, fact_refusal=None):
        self._filing = filing
        self._refusal = refusal
        self._fact = fact
        self._fact_refusal = fact_refusal
        self.load_calls = []
        self.read_calls = []

    def load(self, *, ticker, accession):
        self.load_calls.append({"ticker": ticker, "accession": accession})
        if self._refusal is not None:
            return None, self._refusal
        return self._filing, None

    def read_from_filing(self, filing, *, ticker, label, metric="revenue", period=None):
        self.read_calls.append(
            {"ticker": ticker, "label": label, "metric": metric, "period": period}
        )
        if self._fact_refusal is not None:
            return self._fact_refusal
        return self._fact


def _filing():
    return SimpleNamespace(
        cik="0001403161",
        accession=_ACCESSION,
        reporting_period=_FILING_PERIOD,
        form="10-K",
    )


def _fact(value=1.0e10, label="Data Processing"):
    return VerifiedSegmentFact(
        issuer_cik="0001403161",
        ticker=_TICKER,
        accession_number=_ACCESSION,
        source_url="https://www.sec.gov/example.xml",
        artifact_sha256="0" * 64,
        fiscal_period=_FILING_PERIOD,
        period_type="duration",
        segment_axis="us-gaap:StatementBusinessSegmentsAxis",
        segment_member="v:DataProcessingMember",
        segment_label=label,
        metric="revenue",
        concept="us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax",
        value=value,
        unit="USD",
        currency="USD",
        context_id="c_dp",
        decimals=-6,
    )


def test_unknown_accession_is_unverified():
    """Filing level fails -> nothing else is claimed."""
    src = _StubSource(refusal=FactRefusal(("FILING_UNUSABLE",), ("no such filing",)))
    v = SecVerifiedFactVerifier(src).verify(
        reference=f"SEC: {_ACCESSION}", ticker=_TICKER, claimed_period=_FILING_PERIOD
    )
    assert v.verified is False
    assert v.segment_associated is False
    assert v.verified_values == {}
    # The period is NOT forwarded to load(): period is a separate dimension.
    assert "period" not in src.load_calls[0]


def test_real_filing_whose_segment_is_absent_is_verified_but_unassociated():
    """Filing level passes, fact level fails -> citation real, segment not shown."""
    src = _StubSource(
        filing=_filing(),
        fact_refusal=FactRefusal(("SEGMENT_NOT_FOUND",), ("no such segment",)),
    )
    v = SecVerifiedFactVerifier(src).verify(
        reference=f"SEC: {_ACCESSION}", ticker=_TICKER, claimed_period=_FILING_PERIOD,
        label="Nonexistent",
    )
    assert v.verified is True
    assert v.segment_associated is False
    assert v.verified_values == {}


def test_period_mismatch_keeps_filing_verified_but_withholds_association():
    """The T5 fix: a real filing for another period is still a real filing."""
    src = _StubSource(filing=_filing(), fact=_fact())
    v = SecVerifiedFactVerifier(src).verify(
        reference=f"SEC: {_ACCESSION}", ticker=_TICKER, claimed_period="2019-01-31",
        label="Data Processing",
    )
    assert v.verified is True
    assert v.resolved_period == _FILING_PERIOD
    assert v.segment_associated is False
    assert v.verified_values == {}
    assert any("does not match the filing's period" in r for r in v.reasons)


def test_full_agreement_states_the_filing_value_for_binding():
    """Both levels pass -> the filing's own value is exposed for the gate."""
    src = _StubSource(filing=_filing(), fact=_fact(value=1.0e10))
    v = SecVerifiedFactVerifier(src).verify(
        reference=f"SEC: {_ACCESSION}", ticker=_TICKER, claimed_period=_FILING_PERIOD,
        label="Data Processing",
    )
    assert v.verified is True
    assert v.segment_associated is True
    assert v.verified_values == {"revenue": 1.0e10}
    assert v.verified_fact is not None
    assert v.verified_fact.accession_number == _ACCESSION


def test_fail_closed_verifier_never_verifies():
    from analysis.verified_fact import FailClosedVerifier

    v = FailClosedVerifier("boom").verify(
        reference=f"SEC: {_ACCESSION}", ticker=_TICKER, claimed_period=_FILING_PERIOD
    )
    assert v.verified is False
    assert v.segment_associated is False


def test_production_verifier_is_offline_when_replaying(monkeypatch):
    """A pinned snapshot is a replay: the SEC source must not fetch.

    Guards the regression where constructing ``SOTPModel()`` during a pinned
    run reached SEC. Offline here means the source is built with
    ``offline=True``, so it can only read artifacts already on disk.
    """
    from analysis import verified_fact as vf

    monkeypatch.setenv("UVE_SNAPSHOT_ID", "20261123")
    monkeypatch.delenv("UVE_SEC_ALLOW_NETWORK", raising=False)
    verifier = vf.build_production_verifier()
    assert isinstance(verifier, vf.SecVerifiedFactVerifier)
    assert verifier.source._resolver._store._offline is True


def test_production_verifier_follows_an_explicit_network_opt_in(monkeypatch):
    from analysis import verified_fact as vf

    monkeypatch.setenv("UVE_SNAPSHOT_ID", "20261123")
    monkeypatch.setenv("UVE_SEC_ALLOW_NETWORK", "1")
    verifier = vf.build_production_verifier()
    assert verifier.source._resolver._store._offline is False
