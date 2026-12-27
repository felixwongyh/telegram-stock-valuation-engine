"""T205 — Phase A must resolve each observation's own filing date, independent of
mutable loaded records (no order-dependent shard-selection bypass).

Deterministic offline fixtures; NOT a live SEC connection. Tier 1 only.
"""

from __future__ import annotations

from datetime import date
from itertools import permutations
from types import SimpleNamespace

from analysis.submissions_accession_binder import BindingStatus, bind_observations
from data.filing_facts import SecProvenance

CIK = "320193"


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


def _record(acc, form="10-K", filed="2023-09-15", report="2023-06-30", primary="x.htm"):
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


def _shard_file(name, frm, to):
    return {"name": name, "filingFrom": frm, "filingTo": to}


class _FakeSec:
    def __init__(self, submissions, shards=None, *, shard_ok=True):
        self._submissions = submissions
        self._shards = shards or {}
        self._shard_ok = shard_ok
        self.calls = []

    def fetch_submissions(self, cik):
        self.calls.append(("submissions", str(cik)))
        return _Outcome(self._submissions, source_id="sec:submissions", sha256="subhash")

    def fetch_raw(self, url, *, source_id=None):
        self.calls.append(("raw", url))
        name = url.rsplit("/", 1)[-1]
        if not self._shard_ok or name not in self._shards:
            return _Outcome(None, ok=False, status="NOT_FOUND")
        return _Outcome(self._shards[name], source_id=f"sec:raw:{name}", sha256=f"sha-{name}")

    def raw_calls(self):
        return [url for kind, url in self.calls if kind == "raw"]


def _obs(acc, filed, report="2023-06-30", form="10-K", cik=CIK):
    prov = SecProvenance(
        cik=cik, accession_number=acc, form=form, filed=filed, period_end=report,
        concept="Revenues", unit="USD", source_evidence_id="e", source_sha256="x" * 64,
        taxonomy="us-gaap",
    )
    return SimpleNamespace(provenance=prov, value=1.0)


ACC_X = "0000320193-23-0000X1"
ACC_Y = "0000320193-23-0000Y1"
ACC_Z = "0000320193-23-0000Z1"
X_FILED = date(2023, 9, 15)
Y_FILED = date(2023, 5, 15)
Z_FILED = date(2023, 8, 15)


def _xy_overlap_fixture():
    """X's date -> S1 only; Y's date -> S1 AND S2 (overlap); S1 contains X and Y."""
    s1 = _block([
        _record(ACC_X, filed="2023-09-15", report="2023-06-30"),
        _record(ACC_Y, filed="2023-05-15", report="2023-02-28"),
    ])
    s2 = _block([_record("0000320193-23-0000W1", filed="2023-02-15", report="2022-11-30")])
    client = _FakeSec(
        _submissions([], files=[
            _shard_file("s1.json", "2023-01-01", "2023-12-31"),
            _shard_file("s2.json", "2022-01-01", "2023-06-30"),
        ]),
        shards={"s1.json": s1, "s2.json": s2},
    )
    x = _obs(ACC_X, X_FILED, report=date(2023, 6, 30))
    y = _obs(ACC_Y, Y_FILED, report=date(2023, 2, 28))
    return client, x, y


class TestXYOverlappingRangeCounterexample:
    def test_both_orders_refused_ambiguous(self):
        for order in ([0, 1], [1, 0]):
            client, x, y = _xy_overlap_fixture()
            obs = [x, y]
            res = bind_observations(client, CIK, [obs[i] for i in order])
            assert res.ok is False
            assert "SHARD_RANGE_AMBIGUOUS" in res.reasons
            assert all(b.status is BindingStatus.REFUSED for b in res.bindings)
            # S1 (which contains Y) is fetched for X, yet Y is still refused:
            # Y's own filing-date range resolution was NOT bypassed by its presence
            # in the already-loaded shard.
            assert "https://data.sec.gov/submissions/s1.json" in client.raw_calls()

    def test_both_orders_identical_status_and_reasons(self):
        results = []
        for order in ([0, 1], [1, 0]):
            client, x, y = _xy_overlap_fixture()
            obs = [x, y]
            results.append(bind_observations(client, CIK, [obs[i] for i in order]))
        assert results[0].status is results[1].status is BindingStatus.REFUSED
        assert results[0].reasons == results[1].reasons

    def test_three_observation_permutations_all_refused(self):
        s1 = _block([
            _record(ACC_X, filed="2023-09-15", report="2023-06-30"),
            _record(ACC_Y, filed="2023-05-15", report="2023-02-28"),
            _record(ACC_Z, filed="2023-08-15", report="2023-05-31"),
        ])
        x = _obs(ACC_X, X_FILED, report=date(2023, 6, 30))
        y = _obs(ACC_Y, Y_FILED, report=date(2023, 2, 28))
        z = _obs(ACC_Z, Z_FILED, report=date(2023, 5, 31))
        for order in permutations([x, y, z]):
            client = _FakeSec(
                _submissions([], files=[
                    _shard_file("s1.json", "2023-01-01", "2023-12-31"),
                    _shard_file("s2.json", "2022-01-01", "2023-06-30"),
                ]),
                shards={"s1.json": s1, "s2.json": _block([])},
            )
            res = bind_observations(client, CIK, list(order))
            assert res.ok is False
            assert "SHARD_RANGE_AMBIGUOUS" in res.reasons


class TestOwnRangeResolution:
    def test_historical_accession_in_loaded_shard_still_resolves_own_range(self):
        # X -> S1 (loaded). Y also appears in S1, but Y's OWN date selects S2.
        # Y must be resolved to S2 and loaded -> duplicate across S1+S2 -> AMBIGUOUS.
        s1 = _block([
            _record(ACC_X, filed="2023-09-15", report="2023-06-30"),
            _record(ACC_Y, filed="2022-05-15", report="2022-02-28"),
        ])
        s2 = _block([_record(ACC_Y, filed="2022-05-15", report="2022-02-28")])
        x = _obs(ACC_X, X_FILED, report=date(2023, 6, 30))
        y = _obs(ACC_Y, date(2022, 5, 15), report=date(2022, 2, 28))
        for order in ([x, y], [y, x]):
            client = _FakeSec(
                _submissions([], files=[
                    _shard_file("s1.json", "2023-07-01", "2023-12-31"),
                    _shard_file("s2.json", "2022-01-01", "2022-12-31"),
                ]),
                shards={"s1.json": s1, "s2.json": s2},
            )
            res = bind_observations(client, CIK, list(order))
            assert res.ok is False
            assert "AMBIGUOUS_ACCESSION" in res.reasons
            statuses = {b.accession: b.status for b in res.bindings}
            assert statuses[ACC_Y] is BindingStatus.REFUSED


class TestFetchCounts:
    def test_recent_only_zero_historical_fetches(self):
        client = _FakeSec(_submissions([_record(ACC_X, filed="2023-09-15", report="2023-06-30")],
                                       files=[_shard_file("s1.json", "2023-01-01", "2023-12-31")]))
        res = bind_observations(client, CIK, [_obs(ACC_X, X_FILED, report=date(2023, 6, 30))])
        assert res.ok is True
        assert client.raw_calls() == []

    def test_same_shard_fetched_once(self):
        s1 = _block([
            _record(ACC_X, filed="2023-09-15", report="2023-06-30"),
            _record(ACC_Z, filed="2023-08-15", report="2023-05-31"),
        ])
        client = _FakeSec(_submissions([], files=[_shard_file("s1.json", "2023-01-01", "2023-12-31")]),
                          shards={"s1.json": s1})
        res = bind_observations(client, CIK, [
            _obs(ACC_X, X_FILED, report=date(2023, 6, 30)),
            _obs(ACC_Z, Z_FILED, report=date(2023, 5, 31)),
        ])
        assert res.ok is True
        assert client.raw_calls() == ["https://data.sec.gov/submissions/s1.json"]

    def test_different_shards_each_fetched_once(self):
        s1 = _block([_record(ACC_X, filed="2023-09-15", report="2023-06-30")])
        s2 = _block([_record(ACC_Y, filed="2022-05-15", report="2022-02-28")])
        client = _FakeSec(_submissions([], files=[
            _shard_file("s1.json", "2023-01-01", "2023-12-31"),
            _shard_file("s2.json", "2022-01-01", "2022-12-31"),
        ]), shards={"s1.json": s1, "s2.json": s2})
        res = bind_observations(client, CIK, [
            _obs(ACC_X, X_FILED, report=date(2023, 6, 30)),
            _obs(ACC_Y, date(2022, 5, 15), report=date(2022, 2, 28)),
        ])
        assert res.ok is True
        assert sorted(client.raw_calls()) == [
            "https://data.sec.gov/submissions/s1.json",
            "https://data.sec.gov/submissions/s2.json",
        ]


class TestShardFailureAndRanges:
    def _assert_both_orders_refused(self, make_client, reason):
        for order in ([0, 1], [1, 0]):
            client, a, b = make_client()
            obs = [a, b]
            res = bind_observations(client, CIK, [obs[i] for i in order])
            assert res.ok is False
            assert any(reason in r for r in res.reasons)
            assert all(bd.status is BindingStatus.REFUSED for bd in res.bindings)

    def test_required_shard_failure_refuses_bundle(self):
        acc_a = "0000320193-23-0000A1"
        acc_b = "0000320193-23-0000B1"

        def make():
            client = _FakeSec(
                _submissions([_record(acc_a, filed="2023-09-15", report="2023-06-30")],
                             files=[_shard_file("s1.json", "2023-01-01", "2023-12-31")]),
                shards={}, shard_ok=False,
            )
            return client, _obs(acc_a, X_FILED, report=date(2023, 6, 30)), _obs(acc_b, date(2023, 6, 15), report=date(2023, 3, 31))
        self._assert_both_orders_refused(make, "SUBMISSIONS_SHARD_FETCH_FAILED")

    def test_malformed_range_refuses_both_orders(self):
        def make():
            client = _FakeSec(_submissions([], files=[{"name": "s1.json"}]))
            return client, _obs(ACC_X, X_FILED, report=date(2023, 6, 30)), _obs(ACC_Y, Y_FILED, report=date(2023, 2, 28))
        self._assert_both_orders_refused(make, "SUBMISSIONS_FILES_MALFORMED")

    def test_overlapping_range_refuses_both_orders(self):
        def make():
            client = _FakeSec(_submissions([], files=[
                _shard_file("s1.json", "2023-01-01", "2023-12-31"),
                _shard_file("s2.json", "2023-01-01", "2023-12-31"),
            ]))
            return client, _obs(ACC_X, X_FILED, report=date(2023, 6, 30)), _obs(ACC_Y, Y_FILED, report=date(2023, 2, 28))
        self._assert_both_orders_refused(make, "SHARD_RANGE_AMBIGUOUS")


class TestPreserved:
    def test_generator_consumed_once(self):
        counter = []

        def gen():
            for o in [_obs(ACC_X, X_FILED, report=date(2023, 6, 30))]:
                counter.append(1)
                yield o

        client = _FakeSec(_submissions([_record(ACC_X, filed="2023-09-15", report="2023-06-30")]))
        assert bind_observations(client, CIK, gen()).ok is True
        assert len(counter) == 1

    def test_duplicate_across_recent_and_shard_still_refused(self):
        # A in recent; B in shard S; S also duplicates A -> A ambiguous.
        acc_a = "0000320193-23-0000A1"
        acc_b = "0000320193-23-0000B1"
        shard = {"s1.json": _block([
            _record(acc_a, filed="2023-09-15", report="2023-06-30"),
            _record(acc_b, filed="2023-06-15", report="2023-03-31"),
        ])}
        client = _FakeSec(_submissions([_record(acc_a, filed="2023-09-15", report="2023-06-30")],
                                       files=[_shard_file("s1.json", "2023-01-01", "2023-12-31")]),
                          shards=shard)
        res = bind_observations(client, CIK, [
            _obs(acc_b, date(2023, 6, 15), report=date(2023, 3, 31)),
            _obs(acc_a, X_FILED, report=date(2023, 6, 30)),
        ])
        assert res.ok is False
        statuses = {b.accession: b.status for b in res.bindings}
        assert statuses[acc_a] is BindingStatus.REFUSED
        assert "AMBIGUOUS_ACCESSION" in res.reasons
