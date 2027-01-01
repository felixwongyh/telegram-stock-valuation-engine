"""T169 — controlled annual SEC evidence wiring (one-ticker pilot).

Proves the annual SEC ingestion is reachable from the production wiring and that
the result remains UNQUALIFIED (no production signer). Synthetic transport-level
fixtures exercise the *plumbing*; they are NOT claimed to be genuine SEC evidence.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from types import SimpleNamespace


from analysis.production_signer import production_signer_available
from analysis.sec_evidence_bridge import BridgeStatus, bridge_sec_evidence
from analysis.sec_evidence_ingestion import (
    SecIngestionResult,
    SecIngestionStatus,
    ingest_sec_evidence,
)
from analysis.sec_evidence_pilot import (
    SecPilotOutcome,
    pilot_enabled,
    pilot_ticker,
    run_sec_evidence_pilot,
    status_line,
)
from tests.test_t61_sec_provenance_boundary import (
    CIK,
    _CUTOFF,
    _FakeHTTP,
    _payload,
)

TICKER = "AAPL"


def _pilot_data(*, cik=None):
    """t61-shaped valuation data extended with ticker/market for the pilot."""
    from tests.test_t61_sec_provenance_boundary import _data

    data = _data()
    data.cik = cik
    data.ticker = TICKER
    data.market = SimpleNamespace(security_identifier=None, currency="USD", ticker=TICKER)
    data.ttm = SimpleNamespace(period_end="2023-09-30", currency="USD")
    return data


_SUB_ENDS = (date(2022, 9, 30), date(2023, 9, 30))


class _Resp:
    def __init__(self, body, status_code=200):
        self.status_code = status_code
        self.content = body


class _RoutingHTTP:
    """A caller-controlled transport that routes by URL fragment."""

    def __init__(self, routes):
        self._routes = routes
        self.calls = []

    def get(self, url, headers=None):
        self.calls.append(url)
        for fragment, body in self._routes:
            if fragment in url:
                return _Resp(body)
        return _Resp(b"", 404)

    def close(self):
        pass


def _submissions_payload(cik=CIK):
    """Recent records matching the T61 ``_payload`` facts (two 10-K years)."""
    recent = [
        {
            "accessionNumber": f"{cik}-{end.year % 100:02d}-000001",
            "form": "10-K",
            "filingDate": (end + timedelta(days=60)).isoformat(),
            "reportDate": end.isoformat(),
            "primaryDocument": "x.htm",
        }
        for end in _SUB_ENDS
    ]
    return {
        "cik": int(cik),
        "filings": {
            "recent": {
                "accessionNumber": [r["accessionNumber"] for r in recent],
                "form": [r["form"] for r in recent],
                "filingDate": [r["filingDate"] for r in recent],
                "reportDate": [r["reportDate"] for r in recent],
                "primaryDocument": [r["primaryDocument"] for r in recent],
            },
            "files": [],
        },
    }


def _genuine_transport(monkeypatch, body=None):
    """Attach deterministic bytes to a genuine factory-authorized client.

    T356: the production factory is not monkeypatched to a fake builder. The
    fixture attaches acquisition methods to the genuine authorized client.
    """
    monkeypatch.setenv("SEC_CONTACT_EMAIL", "audit@acme-research.io")
    from data import sec_edgar_client as mod
    from tests._sec_authorized_transport import configure_controlled_tls_env

    configure_controlled_tls_env(monkeypatch)
    companyfacts = body if body is not None else _payload()
    routes = [
        ("/api/xbrl/companyfacts/", companyfacts),
        ("/submissions/", json.dumps(_submissions_payload()).encode("utf-8")),
    ]
    transport = _RoutingHTTP(routes)

    def _outcome(url):
        response = transport.get(url)
        import hashlib
        return mod.SecOutcome(
            status=mod.SecFetchStatus.OK if response.status_code == 200 else mod.SecFetchStatus.NETWORK_ERROR,
            url=url, source_id=f"sec:{url.rsplit('/', 1)[-1]}", body=response.content,
            sha256=hashlib.sha256(response.content).hexdigest(),
            http_status=response.status_code,
        )

    client = mod.build_production_sec_client()
    client.fetch_companyfacts = lambda cik: _outcome(
        f"https://data.sec.gov/api/xbrl/companyfacts/CIK{str(cik).zfill(10)}.json"
    )
    client.fetch_submissions = lambda cik: _outcome(
        f"https://data.sec.gov/submissions/CIK{str(cik).zfill(10)}.json"
    )
    client.fetch_raw = lambda url, **kwargs: _outcome(url)
    client.fetch_raw_bounded = lambda url, **kwargs: _outcome(url)
    monkeypatch.setattr(mod, "build_production_sec_client", lambda **kwargs: client)
    return client


def _run(monkeypatch, *, data=None, cutoff=_CUTOFF, body=None, pilot=True,
         cik_resolver=None):
    _genuine_transport(monkeypatch, body)
    return run_sec_evidence_pilot(
        data if data is not None else _pilot_data(),
        ticker=TICKER,
        cutoff=cutoff,
        pilot=pilot,
        cik_resolver=cik_resolver if cik_resolver is not None else (lambda _t: CIK),
        _test_seam=True,
    )


# --------------------------------------------------------------------------- #
# Positive controls
# --------------------------------------------------------------------------- #
def test_pilot_reaches_ingestion_and_bridge_but_stays_unqualified(monkeypatch):
    out = _run(monkeypatch)
    assert isinstance(out, SecPilotOutcome)
    assert out.ingestion_status == SecIngestionStatus.EVIDENCE_READY_UNQUALIFIED.value
    assert out.bridge_status == BridgeStatus.EVIDENCE_BRIDGED_UNQUALIFIED.value
    # Complete annual bridge remains explicitly unqualified.
    assert out.build_status != "QUALIFIED"
    assert out.qualified is False
    assert out.evidence.context is None
    assert out.evidence.ok is False


def test_bindings_preserved(monkeypatch):
    out = _run(monkeypatch)
    assert out.cik is not None and out.cik.lstrip("0") == CIK.lstrip("0")
    assert out.ticker == TICKER
    assert out.bridge.ticker == TICKER
    assert out.bridge.cik is not None and out.bridge.cik.lstrip("0") == CIK.lstrip("0")
    assert out.bridge.currency == "USD"
    assert out.bridge.cutoff == _CUTOFF


def test_ingestion_and_bridge_never_qualify(monkeypatch):
    out = _run(monkeypatch)
    assert out.ingestion.qualified is False
    assert out.bridge.qualified is False


def test_no_production_signer_available():
    assert production_signer_available() is False


def test_missing_quarterly_share_evidence_blocks_qualification(monkeypatch):
    # Annual-only evidence lacks the TTM/share-count evidence the builder needs.
    out = _run(monkeypatch)
    assert out.build_status == "REJECTED"
    assert any(r.startswith("CONTEXT_") for r in out.reasons)


# --------------------------------------------------------------------------- #
# Non-pilot / disabled behaviour is unchanged
# --------------------------------------------------------------------------- #
def test_non_pilot_ticker_is_unavailable(monkeypatch):
    data = _pilot_data()
    data.ticker = "MSFT"
    data.market.ticker = "MSFT"
    out = run_sec_evidence_pilot(
        data, ticker="MSFT", cutoff=_CUTOFF, pilot=True,
        cik_resolver=lambda _t: CIK, _test_seam=True,
    )
    assert out.is_pilot_ticker is False
    assert out.ingestion_status is None
    assert out.build_status == "UNAVAILABLE_NO_EVIDENCE"


def test_pilot_disabled_is_unavailable(monkeypatch):
    out = run_sec_evidence_pilot(
        _pilot_data(), ticker=TICKER, cutoff=_CUTOFF, pilot=False,
        cik_resolver=lambda _t: CIK, _test_seam=True,
    )
    assert out.build_status == "UNAVAILABLE_NO_EVIDENCE"
    assert "PILOT_DISABLED" in out.reasons


# --------------------------------------------------------------------------- #
# Negative controls — every case stays fail-closed
# --------------------------------------------------------------------------- #
def test_missing_cik_refused(monkeypatch):
    out = _run(monkeypatch, data=_pilot_data(cik=None), cik_resolver=lambda _t: None)
    assert out.ingestion_status == SecIngestionStatus.CIK_UNRESOLVED.value
    assert out.build_status != "QUALIFIED"


def test_cik_mismatch_refused(monkeypatch):
    _genuine_transport(monkeypatch)
    # data CIK conflicts with an explicitly supplied CIK -> CIK_MISMATCH.
    r = ingest_sec_evidence(
        _pilot_data(cik="0000000001"), cutoff=_CUTOFF, cik=CIK, client=None
    )
    assert r.status is SecIngestionStatus.CIK_MISMATCH
    assert r.reconciled is False


def test_sec_fetch_failure_refused(monkeypatch):
    client = _genuine_transport(monkeypatch, _payload())
    from data import sec_edgar_client as mod

    def _failed(cik):
        return mod.SecOutcome(
            status=mod.SecFetchStatus.NETWORK_ERROR,
            url=f"https://data.sec.gov/api/xbrl/companyfacts/CIK{str(cik).zfill(10)}.json",
            source_id="fixture-failure", body=b"", sha256="", http_status=500,
        )

    client.fetch_companyfacts = _failed
    out = run_sec_evidence_pilot(
        _pilot_data(), ticker=TICKER, cutoff=_CUTOFF, pilot=True,
        cik_resolver=lambda _t: CIK, _test_seam=True,
    )
    assert out.ingestion_status == SecIngestionStatus.SEC_FETCH_FAILED.value
    assert out.build_status != "QUALIFIED"


def _incomplete_payload() -> bytes:
    tree = {"cik": int(CIK), "facts": {"us-gaap": {"Revenues": {"units": {"USD": [
        {"accn": f"{CIK}-23-000001", "fy": "2023", "fp": "FY", "form": "10-K",
         "filed": "2023-11-29", "start": "2022-10-01", "end": "2023-09-30", "val": 100e9},
        {"accn": f"{CIK}-22-000001", "fy": "2022", "fp": "FY", "form": "10-K",
         "filed": "2022-11-29", "start": "2021-10-01", "end": "2022-09-30", "val": 90e9},
    ]}}}}}
    return json.dumps(tree).encode()


def test_incomplete_annual_facts_refused(monkeypatch):
    out = _run(monkeypatch, body=_incomplete_payload())
    assert out.ingestion_status in {
        SecIngestionStatus.INCOMPLETE_ANNUAL_FACTS.value,
        SecIngestionStatus.NO_ANNUAL_FACTS.value,
        SecIngestionStatus.RECONCILIATION_REFUSED.value,
    }
    assert out.build_status != "QUALIFIED"


def test_cutoff_invalid_refused(monkeypatch):
    out = _run(monkeypatch, cutoff=datetime(2023, 12, 31))  # naive
    assert out.ingestion_status == SecIngestionStatus.CUTOFF_INVALID.value
    assert out.build_status != "QUALIFIED"


def test_caller_fake_client_is_not_independent(monkeypatch):
    class _NotSecClient:
        def fetch_companyfacts(self, cik):  # pragma: no cover - never reached
            raise AssertionError

    r = ingest_sec_evidence(_pilot_data(), cutoff=_CUTOFF, client=_NotSecClient())
    assert r.status is SecIngestionStatus.SOURCE_NOT_INDEPENDENT
    assert r.independent is False


def test_reconstructed_result_has_no_provenance():
    fabricated = SecIngestionResult(
        status=SecIngestionStatus.EVIDENCE_READY_UNQUALIFIED,
        cik=CIK,
        independent=True,
        composition=SimpleNamespace(accepted=(), refusals=()),
        provenance=None,
    )
    b = bridge_sec_evidence(fabricated, cutoff=_CUTOFF, expected_cik=CIK, ticker=TICKER)
    assert b.status is BridgeStatus.PROVENANCE_INVALID
    assert b.qualified is False


def test_malformed_production_signer_stays_unqualified(monkeypatch):
    monkeypatch.setenv("UVE_ATTESTATION_PUBLIC_MODULUS", "not-hex")
    out = _run(monkeypatch)
    assert out.build_status != "QUALIFIED"
    assert out.qualified is False


# --------------------------------------------------------------------------- #
# Anti-false-SOLVED acceptance
# --------------------------------------------------------------------------- #
def test_zero_solved_and_status_line_never_claims_qualified(monkeypatch):
    out = _run(monkeypatch)
    assert out.build_status != "QUALIFIED"
    line = status_line(out)
    assert line is not None
    assert "UNQUALIFIED" in line
    assert "QUALIFIED" not in line.replace("UNQUALIFIED", "")


def test_status_line_none_for_non_pilot():
    out = SecPilotOutcome(pilot=True, ticker="MSFT", is_pilot_ticker=False, build_status="UNAVAILABLE_NO_EVIDENCE")
    assert status_line(out) is None


def test_pilot_env_gate(monkeypatch):
    monkeypatch.delenv("UVE_SEC_EVIDENCE_PILOT", raising=False)
    assert pilot_enabled() is False
    monkeypatch.setenv("UVE_SEC_EVIDENCE_PILOT", "1")
    assert pilot_enabled() is True
    monkeypatch.setenv("UVE_SEC_EVIDENCE_PILOT_TICKER", "msft")
    assert pilot_ticker() == "MSFT"
