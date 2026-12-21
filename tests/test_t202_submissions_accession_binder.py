"""T202 — fail-closed SEC Submissions accession binder (Tier 1) tests.

Deterministic offline fixtures. These exercise the real binder code path with a
routing fake client; they are NOT a live SEC connection. Tier 1 is filing-metadata
binding only.
"""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace

from analysis.submissions_accession_binder import (
    BindingStatus,
    bind_observations,
)
from data.filing_facts import SecProvenance

CIK = "320193"
ACC = "0000320193-23-000001"
END = date(2023, 9, 30)
FILED = date(2023, 11, 29)


class _Outcome:
    def __init__(self, payload=None, *, ok=True, status="OK", source_id="s", sha256="h"):
        self._payload = payload
        self.ok = ok
        self.status = SimpleNamespace(value=status)
        self.source_id = source_id
        self.sha256 = sha256

    def json(self):
        if self._payload is None:
            raise ValueError("no payload")
        return self._payload


def _record(acc=ACC, form="10-K", filed="2023-11-29", report="2023-09-30", primary="aapl-2023.htm"):
    return {"accessionNumber": acc, "form": form, "filingDate": filed,
            "reportDate": report, "primaryDocument": primary}


def _block(records):
    return {
        "accessionNumber": [r["accessionNumber"] for r in records],
        "form": [r["form"] for r in records],
        "filingDate": [r["filingDate"] for r in records],
        "reportDate": [r["reportDate"] for r in records],
        "primaryDocument": [r["primaryDocument"] for r in records],
    }


def _submissions(recent, files=None, cik=CIK):
    return {"cik": int(cik), "filings": {"recent": _block(recent), "files": files or []}}


class _FakeSec:
    """Duck-typed client: routes submissions/shard fetches by URL."""

    def __init__(self, submissions, shards=None, *, sub_ok=True, shard_ok=True):
        self._submissions = submissions
        self._shards = shards or {}
        self._sub_ok = sub_ok
        self._shard_ok = shard_ok
        self.calls = []

    def fetch_submissions(self, cik):
        self.calls.append(("submissions", str(cik)))
        if not self._sub_ok:
            return _Outcome(None, ok=False, status="NOT_FOUND")
        return _Outcome(self._submissions, source_id="sec:submissions", sha256="subhash")

    def fetch_raw(self, url, *, source_id=None):
        self.calls.append(("raw", url))
        name = url.rsplit("/", 1)[-1]
        if not self._shard_ok or name not in self._shards:
            return _Outcome(None, ok=False, status="NOT_FOUND")
        return _Outcome(self._shards[name], source_id=f"sec:raw:{name}", sha256=f"sha-{name}")


def _obs(acc=ACC, form="10-K", filed=FILED, period_end=END):
    prov = SecProvenance(
        cik=CIK, accession_number=acc, form=form, filed=filed, period_end=period_end,
        concept="Revenues", unit="USD", source_evidence_id="e", source_sha256="x" * 64,
        taxonomy="us-gaap",
    )
    return SimpleNamespace(provenance=prov, value=1.0)


class TestRecentMatch:
    def test_exact_match_in_recent(self):
        client = _FakeSec(_submissions([_record()]))
        res = bind_observations(client, CIK, [_obs()])
        assert res.ok is True
        b = res.bindings[0]
        assert b.status is BindingStatus.BOUND
        assert b.accession == ACC and b.form == "10-K"
        assert b.submissions_source_id == "sec:submissions"
        assert b.primary_document == "aapl-2023.htm"

    def test_cik_mismatch(self):
        client = _FakeSec(_submissions([_record()], cik="999999"))
        res = bind_observations(client, CIK, [_obs()])
        assert res.ok is False and "SUBMISSIONS_CIK_MISMATCH" in res.reasons

    def test_form_mismatch(self):
        client = _FakeSec(_submissions([_record(form="10-Q")]))
        res = bind_observations(client, CIK, [_obs()])
        assert res.ok is False and "FORM_MISMATCH" in res.reasons

    def test_filing_date_mismatch(self):
        client = _FakeSec(_submissions([_record(filed="2023-11-30")]))
        res = bind_observations(client, CIK, [_obs()])
        assert res.ok is False and "FILING_DATE_MISMATCH" in res.reasons

    def test_report_date_mismatch(self):
        client = _FakeSec(_submissions([_record(report="2023-06-30")]))
        res = bind_observations(client, CIK, [_obs()])
        assert res.ok is False and "REPORT_DATE_MISMATCH" in res.reasons


class TestHistoricalShard:
    def test_match_in_historical_shard(self):
        shard = {"CIK0000320193-submissions-001.json": _block([_record()])}
        client = _FakeSec(_submissions([], files=[{"name": "CIK0000320193-submissions-001.json", "filingFrom": "2023-01-01", "filingTo": "2023-12-31"}]), shards=shard)
        res = bind_observations(client, CIK, [_obs()])
        assert res.ok is True
        assert res.bindings[0].submissions_source_id == "sec:raw:CIK0000320193-submissions-001.json"
        # historical fallback actually exercised (shard fetched)
        assert ("raw", "https://data.sec.gov/submissions/CIK0000320193-submissions-001.json") in client.calls

    def test_recent_miss_then_shard_hit(self):
        shard = {"s1.json": _block([_record()])}
        client = _FakeSec(_submissions([_record(acc="0000320193-24-000009")], files=[{"name": "s1.json", "filingFrom": "2023-01-01", "filingTo": "2023-12-31"}]), shards=shard)
        res = bind_observations(client, CIK, [_obs()])
        assert res.ok is True

    def test_absent_from_all(self):
        client = _FakeSec(_submissions([], files=[]))
        res = bind_observations(client, CIK, [_obs()])
        assert res.ok is False and "ACCESSION_NOT_IN_SUBMISSIONS" in res.reasons

    def test_shard_fetch_failure_fails_closed(self):
        client = _FakeSec(_submissions([], files=[{"name": "s1.json", "filingFrom": "2023-01-01", "filingTo": "2023-12-31"}]), shards={}, shard_ok=False)
        res = bind_observations(client, CIK, [_obs()])
        assert res.ok is False and any(r.startswith("SUBMISSIONS_SHARD_FETCH_FAILED") for r in res.reasons)

    def test_malformed_shard_fails_closed(self):
        # A non-list parallel array is a genuine structural defect -> SHARD_MALFORMED.
        client = _FakeSec(_submissions([], files=[{"name": "s1.json", "filingFrom": "2023-01-01", "filingTo": "2023-12-31"}]),
                          shards={"s1.json": {"accessionNumber": "not-a-list"}})
        res = bind_observations(client, CIK, [_obs()])
        assert res.ok is False and any("SHARD_MALFORMED" in r for r in res.reasons)

    def test_empty_shard_shape_refused(self):
        # A shard with no expected keys yields zero records -> still fail-closed.
        client = _FakeSec(_submissions([], files=[{"name": "s1.json", "filingFrom": "2023-01-01", "filingTo": "2023-12-31"}]), shards={"s1.json": {"bad": "shape"}})
        res = bind_observations(client, CIK, [_obs()])
        assert res.ok is False and "ACCESSION_NOT_IN_SUBMISSIONS" in res.reasons

    def test_missing_files_entry_fails_closed(self):
        client = _FakeSec(_submissions([], files=[{"notname": "x"}]))
        res = bind_observations(client, CIK, [_obs()])
        assert res.ok is False and "SUBMISSIONS_FILES_MALFORMED" in res.reasons


class TestStructuralFailures:
    def test_parallel_array_length_mismatch(self):
        bad = {"accessionNumber": [ACC], "form": ["10-K", "10-Q"], "filingDate": ["2023-11-29"],
               "reportDate": ["2023-09-30"], "primaryDocument": ["x"]}
        client = _FakeSec({"cik": int(CIK), "filings": {"recent": bad, "files": []}})
        res = bind_observations(client, CIK, [_obs()])
        assert res.ok is False and any("MALFORMED" in r for r in res.reasons)

    def test_submissions_fetch_failure(self):
        client = _FakeSec(_submissions([_record()]), sub_ok=False)
        res = bind_observations(client, CIK, [_obs()])
        assert res.ok is False and any("SUBMISSIONS_FETCH_FAILED" in r for r in res.reasons)

    def test_duplicate_matching_records_ambiguous(self):
        client = _FakeSec(_submissions([_record(), _record()]))
        res = bind_observations(client, CIK, [_obs()])
        assert res.ok is False and "AMBIGUOUS_ACCESSION" in res.reasons


class TestOneFailureRefusesBundle:
    def test_one_bad_observation_refuses_whole_bundle(self):
        other = _obs(acc="0000320193-22-000005", filed=date(2022, 11, 25), period_end=date(2022, 9, 24))
        client = _FakeSec(_submissions([_record()]))  # only the 2023 accession present
        res = bind_observations(client, CIK, [_obs(), other])
        assert res.ok is False
        statuses = {b.accession: b.status for b in res.bindings}
        assert statuses[ACC] is BindingStatus.BOUND
        assert statuses["0000320193-22-000005"] is BindingStatus.REFUSED

    def test_binder_does_not_mint_provenance(self):
        client = _FakeSec(_submissions([_record()]))
        res = bind_observations(client, CIK, [_obs()])
        assert not hasattr(res, "provenance")


class TestObservationMetadataMissing:
    def test_missing_period_end_refused(self):
        # Blank the accession → metadata missing.
        prov2 = SecProvenance(cik=CIK, accession_number="", form="10-K", filed=FILED,
                              period_end=END, concept="Revenues", unit="USD",
                              source_evidence_id="e", source_sha256="x" * 64, taxonomy="us-gaap")
        client = _FakeSec(_submissions([_record()]))
        res = bind_observations(client, CIK, [SimpleNamespace(provenance=prov2)])
        assert res.ok is False and "OBSERVATION_METADATA_MISSING" in res.reasons
