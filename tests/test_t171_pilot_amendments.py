"""T171 — LOW-only amendments to the annual SEC pilot (T170 findings).

Covers: test-only dependency-injection clarity/guard, non-persistent security
identifier binding, and exception observability. Uses injected fakes (no network)
and reuses the T169 transport seam for the real-chain fail-closed case.
"""

from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from analysis.evidence_context_builder import EvidenceBuildResult
from analysis.sec_evidence_pilot import (
    error_status_line,
    run_sec_evidence_pilot,
    status_line,
)

TICKER = "AAPL"
CIK = "0000320193"
_CUTOFF = datetime(2023, 12, 31, tzinfo=timezone.utc)


class _St:
    def __init__(self, v):
        self.value = v


def _data(*, ticker=TICKER, ident=None):
    return SimpleNamespace(
        ticker=ticker, market=SimpleNamespace(security_identifier=ident, currency="USD")
    )


def _ing(*, reconciled=True, cik=CIK, status="EVIDENCE_READY_UNQUALIFIED", reasons=()):
    return SimpleNamespace(reconciled=reconciled, status=_St(status), cik=cik, reasons=tuple(reasons))


def _br(*, ready=True, cik=CIK, status="EVIDENCE_BRIDGED_UNQUALIFIED", reasons=(), refusals=()):
    return SimpleNamespace(
        evidence_ready=ready, status=_St(status), observations={}, mappings={},
        cik=cik, reasons=tuple(reasons), refusals=tuple(refusals),
        ticker=TICKER, currency="USD", cutoff=None,
    )


def _recorder(seen, *, status="REJECTED", reasons=("CONTEXT_SHARE_CONCEPT_MISSING",)):
    def _build(data, **_kw):
        seen.append(getattr(getattr(data, "market", None), "security_identifier", None))
        return EvidenceBuildResult(status=status, reasons=reasons)
    return _build


def _run(data, *, ingest=None, bridge=None, build=None, pilot=True):
    return run_sec_evidence_pilot(
        data, ticker=data.ticker, cutoff=_CUTOFF, pilot=pilot,
        ingest_fn=ingest or (lambda *_a, **_k: _ing()),
        bridge_fn=bridge or (lambda *_a, **_k: _br()),
        build_fn=build or (lambda *_a, **_k: EvidenceBuildResult(status="REJECTED")),
        _test_seam=True,
    )


# --------------------------------------------------------------------------- #
# Phase 1 — dependency-injection clarity
# --------------------------------------------------------------------------- #
def test_production_default_path_uses_defaults_and_is_unavailable(monkeypatch):
    monkeypatch.delenv("UVE_SEC_EVIDENCE_PILOT", raising=False)
    out = run_sec_evidence_pilot(_data(), ticker=TICKER, cutoff=_CUTOFF)
    assert out.build_status == "UNAVAILABLE_NO_EVIDENCE"
    assert out.ingestion_status is None
    assert "PILOT_DISABLED" in out.reasons


@pytest.mark.parametrize("kwargs", [
    {"build_fn": lambda *_a, **_k: EvidenceBuildResult(status="REJECTED")},
    {"ingest_fn": lambda *_a, **_k: _ing()},
    {"bridge_fn": lambda *_a, **_k: _br()},
    {"cik_resolver": lambda _t: CIK},
    {"pilot": True},
])
def test_injection_without_test_seam_raises(kwargs):
    with pytest.raises(ValueError):
        run_sec_evidence_pilot(_data(), ticker=TICKER, cutoff=_CUTOFF, **kwargs)


def test_injection_with_test_seam_reaches_build():
    seen = []
    out = _run(_data(), build=_recorder(seen, status="REJECTED", reasons=("CONTEXT_SHARE_CONCEPT_MISSING",)))
    assert out.ingestion_status == "EVIDENCE_READY_UNQUALIFIED"
    assert out.bridge_status == "EVIDENCE_BRIDGED_UNQUALIFIED"
    assert out.build_status == "REJECTED"


# --------------------------------------------------------------------------- #
# Phase 2 — non-persistent security identifier binding
# --------------------------------------------------------------------------- #
def test_empty_identifier_transiently_set_then_restored():
    data = _data(ident=None)
    seen = []
    _run(data, build=_recorder(seen))
    assert seen == [TICKER]                 # set to ticker during the build
    assert data.market.security_identifier is None  # restored afterwards


def test_preexisting_identifier_preserved():
    data = _data(ident="XYZ")
    seen = []
    _run(data, build=_recorder(seen))
    assert seen == ["XYZ"]                   # not overwritten
    assert data.market.security_identifier == "XYZ"


def test_conflicting_identifier_not_overwritten():
    # A pre-existing conflicting identifier is left intact so the builder's own
    # identity gate (ticker vs security_identifier) can reject it.
    data = _data(ident="ZZZZ")
    seen = []
    _run(data, build=_recorder(seen))
    assert seen == ["ZZZZ"]
    assert data.market.security_identifier == "ZZZZ"


# --------------------------------------------------------------------------- #
# Fallback / fail-closed behaviour
# --------------------------------------------------------------------------- #
def test_ingestion_not_reconciled_falls_back():
    seen = []
    out = _run(
        _data(),
        ingest=lambda *_a, **_k: _ing(reconciled=False, status="SEC_FETCH_FAILED", reasons=("SEC_FETCH_FAILED",)),
        build=_recorder(seen, status="UNAVAILABLE_NO_EVIDENCE", reasons=("NO_EVIDENCE_CONTEXT",)),
    )
    assert out.ingestion_status == "SEC_FETCH_FAILED"
    assert out.bridge_status is None
    assert out.build_status == "UNAVAILABLE_NO_EVIDENCE"


def test_bridge_not_ready_falls_back():
    seen = []
    out = _run(
        _data(),
        bridge=lambda *_a, **_k: _br(ready=False, status="INCOMPLETE_ANNUAL_EVIDENCE", refusals=("MISSING_MATERIAL:x",)),
        build=_recorder(seen, status="UNAVAILABLE_NO_EVIDENCE"),
    )
    assert out.bridge_status == "INCOMPLETE_ANNUAL_EVIDENCE"
    assert out.build_status == "UNAVAILABLE_NO_EVIDENCE"


def test_outcome_never_qualified():
    out = _run(_data(), build=_recorder([], status="REJECTED"))
    assert out.qualified is False
    assert out.build_status != "QUALIFIED"


def test_disabled_and_non_pilot_unchanged():
    off = run_sec_evidence_pilot(_data(), ticker=TICKER, cutoff=_CUTOFF, pilot=False, _test_seam=True)
    assert off.build_status == "UNAVAILABLE_NO_EVIDENCE"
    non = run_sec_evidence_pilot(_data(ticker="MSFT"), ticker="MSFT", cutoff=_CUTOFF, pilot=True, _test_seam=True)
    assert non.build_status == "UNAVAILABLE_NO_EVIDENCE"
    assert non.is_pilot_ticker is False


# --------------------------------------------------------------------------- #
# Phase 3 — exception observability (non-sensitive)
# --------------------------------------------------------------------------- #
def test_error_status_line_non_sensitive():
    line = error_status_line("RuntimeError")
    assert line is not None
    assert "RuntimeError" in line
    assert "UNQUALIFIED" in line
    assert "Traceback" not in line
    assert error_status_line(None) is None


def test_status_line_never_claims_qualified():
    out = _run(_data(), build=_recorder([], status="REJECTED", reasons=("CONTEXT_SHARE_CONCEPT_MISSING",)))
    line = status_line(out)
    assert line is not None
    assert "QUALIFIED" not in line.replace("UNQUALIFIED", "")


# --------------------------------------------------------------------------- #
# Missing production attestation still fails closed (real chain, transport seam)
# --------------------------------------------------------------------------- #
def test_missing_attestation_fails_closed_real_chain(monkeypatch):
    from tests.test_t169_sec_evidence_pilot import _run as t169_run

    out = t169_run(monkeypatch)
    assert out.build_status != "QUALIFIED"
    assert out.qualified is False
    assert out.evidence.ok is False
