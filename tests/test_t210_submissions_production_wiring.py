"""T210 — narrow production integration of the Tier-1 Submissions binder.

Exercises the REAL ``SecEdgarClient`` construction path (``client=None``) with a
routing fake transport serving companyfacts + submissions (+ historical shards),
so the real client response construction, hashing, source IDs and the binder
invocation are all exercised. Tier-1 only; no QUALIFIED/SOLVED is ever produced.
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from analysis.production_signer import production_signer_status
from analysis.sec_evidence_ingestion import (
    SecIngestionStatus,
    ingest_sec_evidence,
    verify_production_provenance,
)
from analysis.sec_evidence_pilot import run_sec_evidence_pilot
from analysis.submissions_accession_binder import BindingStatus
from data.sec_edgar_client import TEST_USER_AGENT, SecEdgarClient
from tests.test_t61_sec_provenance_boundary import CIK, _CUTOFF, _data, _payload

_CF_FRAG = "/api/xbrl/companyfacts/"
_SUB_FRAG = "/submissions/"
_KEYS = ("accessionNumber", "form", "filingDate", "reportDate", "primaryDocument")


class _Resp:
    def __init__(self, body, status_code=200):
        self.status_code = status_code
        self.content = body


class _Transport:
    """Routing fake HTTP transport (companyfacts / submissions / shards)."""

    def __init__(self, *, companyfacts, submissions, shards=None):
        self._cf = companyfacts
        self._sub = submissions
        self._shards = shards or {}
        self.calls = []

    def get(self, url, headers=None):
        self.calls.append(url)
        name = url.rsplit("/", 1)[-1]
        if _CF_FRAG in url:
            return _Resp(self._cf[1], self._cf[0])
        if _SUB_FRAG in url:
            status, body = self._shards.get(name, self._sub)
            return _Resp(body, status)
        return _Resp(b"", 404)

    def close(self):
        pass


def _as_pair(value):
    if isinstance(value, tuple):
        return value
    if isinstance(value, (bytes, bytearray)):
        return (200, bytes(value))
    return (200, json.dumps(value).encode("utf-8"))


def _recent(*, years=(2022, 2023), cik=CIK, form="10-K", filing=None, report=None, dup=False):
    recs = [
        {
            "accessionNumber": f"{cik}-{y % 100:02d}-000001",
            "form": form,
            "filingDate": filing if filing is not None else f"{y}-11-29",
            "reportDate": report if report is not None else f"{y}-09-30",
            "primaryDocument": "x.htm",
        }
        for y in years
    ]
    if dup and recs:
        recs.append(dict(recs[-1]))
    return recs


def _block(recs):
    return {k: [r[k] for r in recs] for k in _KEYS}


def _submissions(recs, *, files=None, cik=CIK):
    return {"cik": int(cik), "filings": {"recent": _block(recs), "files": files or []}}


def _ingest(monkeypatch, *, companyfacts=None, submissions=None, shards=None, **kw):
    from data import sec_edgar_client as mod
    from tests._sec_authorized_transport import configure_controlled_tls_env

    configure_controlled_tls_env(monkeypatch)
    monkeypatch.setenv("SEC_CONTACT_EMAIL", "audit@acme-research.io")
    cf = _as_pair(companyfacts if companyfacts is not None else _payload())
    sub = _as_pair(submissions if submissions is not None else _submissions(_recent()))
    shard_pairs = {name: _as_pair(v) for name, v in (shards or {}).items()}
    transport = _Transport(companyfacts=cf, submissions=sub, shards=shard_pairs)

    def _outcome(url):
        response = transport.get(url)
        body = response.content
        import hashlib
        return mod.SecOutcome(
            status=mod.SecFetchStatus.OK if response.status_code == 200 else mod.SecFetchStatus.NETWORK_ERROR,
            url=url, source_id=f"sec:{url.rsplit('/', 1)[-1]}", body=body,
            sha256=hashlib.sha256(body).hexdigest(), http_status=response.status_code,
        )

    # T356: use the genuine production factory, then attach fixture acquisition
    # methods. The factory grant, not a monkeypatched class builder, supplies
    # production authority.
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
    monkeypatch.setattr(mod.SecEdgarClient, "_throttle", lambda self: None)
    kw.setdefault("cutoff", _CUTOFF)
    kw.setdefault("client", None)
    kw.setdefault("verify_submissions", True)
    return ingest_sec_evidence(_data(), **kw), transport


# ---------------------------------------------------------------------------
# A. Successful production binding
# ---------------------------------------------------------------------------
def test_successful_production_binding(monkeypatch):
    r, _t = _ingest(monkeypatch)
    assert r.status is SecIngestionStatus.EVIDENCE_READY_UNQUALIFIED
    assert r.independent is True
    b = r.submissions_binding
    assert b is not None and b.ok is True
    assert b.bindings and all(x.status is BindingStatus.BOUND for x in b.bindings)
    # Company Facts provenance preserved and distinct from Submissions provenance.
    assert r.source_id and r.source_id.startswith("sec:")
    assert r.payload_sha256
    sub_ids = {x.submissions_source_id for x in b.bindings}
    assert sub_ids and all(s and s.startswith("sec:") for s in sub_ids)
    assert verify_production_provenance(r) is True


# ---------------------------------------------------------------------------
# B. Historical shard binding (fetch once)
# ---------------------------------------------------------------------------
def test_historical_shard_binding(monkeypatch):
    files = [{"name": "s2022.json", "filingFrom": "2022-01-01", "filingTo": "2022-12-31"}]
    sub = _submissions(_recent(years=(2023,)), files=files)
    shards = {"s2022.json": _block(_recent(years=(2022,)))}
    r, t = _ingest(monkeypatch, submissions=sub, shards=shards)
    assert r.status is SecIngestionStatus.EVIDENCE_READY_UNQUALIFIED
    assert r.submissions_binding is not None and r.submissions_binding.ok is True
    assert sum("s2022.json" in u for u in t.calls) == 1


# ---------------------------------------------------------------------------
# C. Submissions acquisition failure
# ---------------------------------------------------------------------------
def test_submissions_acquisition_failure(monkeypatch):
    r, _t = _ingest(monkeypatch, submissions=(500, b""))
    assert r.status is SecIngestionStatus.SUBMISSIONS_BINDING_FAILED
    assert any("SUBMISSIONS_FETCH_FAILED" in x for x in r.reasons)
    assert r.provenance is None
    assert r.reconciled is False
    assert r.submissions_binding is not None and r.submissions_binding.ok is False


# ---------------------------------------------------------------------------
# D. Company Facts acquisition failure (no submissions fetch)
# ---------------------------------------------------------------------------
def test_companyfacts_failure_does_not_fetch_submissions(monkeypatch):
    r, t = _ingest(monkeypatch, companyfacts=(404, b""))
    assert r.status is SecIngestionStatus.SEC_FETCH_FAILED
    assert not any(_SUB_FRAG in u for u in t.calls)
    assert r.provenance is None


# ---------------------------------------------------------------------------
# E. Metadata mismatch (all fail closed)
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "submissions",
    [
        _submissions(_recent(form="10-Q")),                 # form mismatch
        _submissions(_recent(filing="2020-01-01")),         # filing date mismatch
        _submissions(_recent(report="2020-01-01")),         # report date mismatch
        _submissions(_recent(dup=True)),                    # duplicate accession
        _submissions(_recent(), cik="999999"),              # submissions CIK mismatch
        _submissions(_recent(years=(2023,)), files=[]),     # accession absent (no shard)
    ],
)
def test_metadata_mismatch_fails_closed(monkeypatch, submissions):
    r, _t = _ingest(monkeypatch, submissions=submissions)
    assert r.status is SecIngestionStatus.SUBMISSIONS_BINDING_FAILED
    assert r.provenance is None
    assert r.submissions_binding is not None and r.submissions_binding.ok is False


# ---------------------------------------------------------------------------
# F. Recent payload failures (all fail closed)
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "submissions",
    [
        {"cik": int(CIK), "filings": {"files": []}},                         # missing recent
        {"cik": int(CIK), "filings": {"recent": {"accessionNumber": []}, "files": []}},  # malformed
        (200, b"not json"),                                                  # unparseable payload
    ],
)
def test_recent_payload_failures_fail_closed(monkeypatch, submissions):
    r, _t = _ingest(monkeypatch, submissions=submissions)
    assert r.status is SecIngestionStatus.SUBMISSIONS_BINDING_FAILED
    assert r.provenance is None
    assert r.submissions_binding is not None and r.submissions_binding.ok is False


# ---------------------------------------------------------------------------
# G. Whole-bundle shard failure refuses everything
# ---------------------------------------------------------------------------
def test_whole_bundle_shard_failure_refuses(monkeypatch):
    files = [{"name": "s2022.json", "filingFrom": "2022-01-01", "filingTo": "2022-12-31"}]
    sub = _submissions(_recent(years=(2023,)), files=files)
    shards = {"s2022.json": (500, b"")}
    r, _t = _ingest(monkeypatch, submissions=sub, shards=shards)
    assert r.status is SecIngestionStatus.SUBMISSIONS_BINDING_FAILED
    assert r.submissions_binding is not None
    assert r.submissions_binding.bindings
    assert all(x.status is BindingStatus.REFUSED for x in r.submissions_binding.bindings)
    assert r.provenance is None


# ---------------------------------------------------------------------------
# H. Fake-client isolation
# ---------------------------------------------------------------------------
def test_fake_object_with_verify_refused():
    r = ingest_sec_evidence(_data(), cutoff=_CUTOFF, client=object(), verify_submissions=True)
    assert r.status is SecIngestionStatus.SOURCE_NOT_INDEPENDENT
    assert r.provenance is None


def test_caller_client_with_verify_is_refused_before_any_fetch():
    # T211: a caller-injected ACTUAL SecEdgarClient (injected transport) is not
    # production-independent, so verify_submissions=True must fail closed BEFORE
    # any Company Facts or Submissions fetch.
    transport = _Transport(
        companyfacts=_as_pair(_payload()),
        submissions=_as_pair(_submissions(_recent())),
    )
    client = SecEdgarClient(
        user_agent=TEST_USER_AGENT,
        allow_test_user_agent=True,
        client=transport,
        max_retries=1,
        min_interval_seconds=0.0,
        sleep_fn=lambda _s: None,
    )
    r = ingest_sec_evidence(_data(), cutoff=_CUTOFF, client=client, verify_submissions=True)
    assert r.status is SecIngestionStatus.SOURCE_NOT_INDEPENDENT
    assert "SUBMISSIONS_VERIFICATION_REQUIRES_PRODUCTION_INDEPENDENCE" in r.reasons
    assert r.independent is False
    assert r.provenance is None
    assert r.submissions_binding is None
    # No Company Facts and no Submissions request occurred.
    assert transport.calls == []


def test_generic_fake_client_with_verify_without_real_client_check_refused():
    # require_real_client=False must not let verify_submissions accept a fake.
    r = ingest_sec_evidence(
        _data(), cutoff=_CUTOFF, client=object(),
        require_real_client=False, verify_submissions=True,
    )
    assert r.status is SecIngestionStatus.SOURCE_NOT_INDEPENDENT
    assert "SUBMISSIONS_VERIFICATION_REQUIRES_PRODUCTION_INDEPENDENCE" in r.reasons
    assert r.provenance is None
    assert r.submissions_binding is None


def test_default_off_preserves_legacy_behavior():
    transport = _Transport(
        companyfacts=_as_pair(_payload()),
        submissions=_as_pair(_submissions(_recent())),
    )
    client = SecEdgarClient(
        user_agent=TEST_USER_AGENT,
        allow_test_user_agent=True,
        client=transport,
        max_retries=1,
        min_interval_seconds=0.0,
        sleep_fn=lambda _s: None,
    )
    from data.sec_edgar_client import authorize_test_transport
    authorize_test_transport(client)
    r = ingest_sec_evidence(_data(), cutoff=_CUTOFF, client=client)  # verify_submissions default False
    assert r.status is SecIngestionStatus.EVIDENCE_READY_UNQUALIFIED
    assert r.submissions_binding is None


# ---------------------------------------------------------------------------
# I. Pilot wiring
# ---------------------------------------------------------------------------
def _recorder(captured):
    def _ingest_fn(data, **kw):
        captured.update(kw)
        return SimpleNamespace(status="X", reconciled=False, cik=None, reasons=())
    return _ingest_fn


def _safe_build(*_a, **_k):
    return SimpleNamespace(status="UNAVAILABLE_NO_EVIDENCE")


def test_real_pilot_passes_verify_submissions(monkeypatch):
    captured = {}
    import analysis.sec_evidence_ingestion as ing_mod

    monkeypatch.setattr(ing_mod, "ingest_sec_evidence", _recorder(captured))
    monkeypatch.setenv("UVE_SEC_EVIDENCE_PILOT_TICKER", "AAPL")
    data = _data()
    data.ticker = "AAPL"
    run_sec_evidence_pilot(
        data, ticker="AAPL", cutoff=_CUTOFF, pilot=True,
        build_fn=_safe_build, _test_seam=True,
    )
    assert captured.get("verify_submissions") is True


def test_injected_ingest_keeps_signature(monkeypatch):
    captured = {}
    data = _data()
    data.ticker = "AAPL"
    run_sec_evidence_pilot(
        data, ticker="AAPL", cutoff=_CUTOFF, pilot=True,
        ingest_fn=_recorder(captured), build_fn=_safe_build, _test_seam=True,
    )
    assert "verify_submissions" not in captured


# ---------------------------------------------------------------------------
# J. No qualification regression
# ---------------------------------------------------------------------------
def test_no_qualification_from_tier1_binding(monkeypatch):
    r, _t = _ingest(monkeypatch)
    assert r.status is SecIngestionStatus.EVIDENCE_READY_UNQUALIFIED
    assert r.qualified is False
    assert r.provenance is not None
    assert production_signer_status().value == "UNAVAILABLE_NO_KEY"
