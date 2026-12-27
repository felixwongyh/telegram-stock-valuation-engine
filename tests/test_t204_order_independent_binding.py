"""T204 — order-independent SEC Submissions bundle binding (Tier 1).

Deterministic offline fixtures; NOT a live SEC connection. These prove the same
observation bundle yields the same binding/refusal regardless of input ordering.
"""

from __future__ import annotations

from datetime import date
from itertools import permutations
from types import SimpleNamespace

from analysis.submissions_accession_binder import BindingStatus, bind_observations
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


def _record(acc=ACC, form="10-K", filed="2023-11-29", report="2023-09-30", primary="x.htm"):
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


def _shard_file(name, frm="2023-01-01", to="2023-12-31"):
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


def _obs(acc=ACC, form="10-K", filed=FILED, period_end=END, cik=CIK):
    prov = SecProvenance(
        cik=cik, accession_number=acc, form=form, filed=filed, period_end=period_end,
        concept="Revenues", unit="USD", source_evidence_id="e", source_sha256="x" * 64,
        taxonomy="us-gaap",
    )
    return SimpleNamespace(provenance=prov, value=1.0)


ACC_B = "0000320193-23-000777"
ACC_C = "0000320193-23-000888"


def _ab_fixture(shard_ok=True):
    """A in recent; B (2023-06-15) only in shard S, which ALSO contains a duplicate A."""
    shard = {"s1.json": _block([
        _record(),  # duplicate A in the shard
        _record(acc=ACC_B, filed="2023-06-15", report="2023-03-31"),
    ])}
    client = _FakeSec(_submissions([_record()], files=[_shard_file("s1.json")]),
                      shards=shard, shard_ok=shard_ok)
    a = _obs()
    b = _obs(acc=ACC_B, filed=date(2023, 6, 15), period_end=date(2023, 3, 31))
    return client, a, b


class TestOrderIndependence:
    def test_duplicate_revealed_by_shard_both_permutations(self):
        # Pre-fix: [A, B] marked A BOUND before the shard loaded -> bundle BOUND.
        # Post-fix: the shard is loaded in Phase A, so A is always ambiguous.
        for order in ([0, 1], [1, 0]):
            client, a, b = _ab_fixture()
            obs = [a, b]
            res = bind_observations(client, CIK, [obs[i] for i in order])
            assert res.ok is False
            assert "AMBIGUOUS_ACCESSION" in res.reasons
            statuses = {x.accession: x.status for x in res.bindings}
            assert statuses[ACC] is BindingStatus.REFUSED

    def test_both_permutations_same_overall_status(self):
        results = []
        for order in ([0, 1], [1, 0]):
            client, a, b = _ab_fixture()
            obs = [a, b]
            results.append(bind_observations(client, CIK, [obs[i] for i in order]))
        assert results[0].status is results[1].status is BindingStatus.REFUSED
        assert results[0].reasons == results[1].reasons

    def test_permutation_property_all_orderings_refuse(self):
        shard = {"s1.json": _block([
            _record(),  # duplicate A
            _record(acc=ACC_B, filed="2023-06-15", report="2023-03-31"),
            _record(acc=ACC_C, filed="2023-04-15", report="2023-01-31"),
        ])}
        a = _obs()
        b = _obs(acc=ACC_B, filed=date(2023, 6, 15), period_end=date(2023, 3, 31))
        c = _obs(acc=ACC_C, filed=date(2023, 4, 15), period_end=date(2023, 1, 31))
        for order in permutations([a, b, c]):
            client = _FakeSec(_submissions([_record()], files=[_shard_file("s1.json")]), shards=shard)
            res = bind_observations(client, CIK, list(order))
            assert res.ok is False
            assert "AMBIGUOUS_ACCESSION" in res.reasons
            statuses = {x.accession: x.status for x in res.bindings}
            assert statuses[ACC] is BindingStatus.REFUSED


class TestRequiredShardFetchCounts:
    def test_recent_only_bundle_zero_fetch(self):
        client = _FakeSec(_submissions([_record()], files=[_shard_file("s1.json")]))
        res = bind_observations(client, CIK, [_obs()])
        assert res.ok is True
        assert client.raw_calls() == []

    def test_same_shard_fetched_once_for_multiple_unresolved(self):
        shard = {"s1.json": _block([
            _record(acc=ACC_B, filed="2023-06-15", report="2023-03-31"),
            _record(acc=ACC_C, filed="2023-04-15", report="2023-01-31"),
        ])}
        client = _FakeSec(_submissions([], files=[_shard_file("s1.json")]), shards=shard)
        b = _obs(acc=ACC_B, filed=date(2023, 6, 15), period_end=date(2023, 3, 31))
        c = _obs(acc=ACC_C, filed=date(2023, 4, 15), period_end=date(2023, 1, 31))
        res = bind_observations(client, CIK, [b, c])
        assert res.ok is True
        assert client.raw_calls() == ["https://data.sec.gov/submissions/s1.json"]

    def test_different_shards_fetched_once_each(self):
        shard = {
            "s2023.json": _block([_record(acc=ACC_B, filed="2023-06-15", report="2023-03-31")]),
            "s2022.json": _block([_record(acc=ACC_C, filed="2022-06-15", report="2022-03-31")]),
        }
        client = _FakeSec(
            _submissions([], files=[
                _shard_file("s2023.json", "2023-01-01", "2023-12-31"),
                _shard_file("s2022.json", "2022-01-01", "2022-12-31"),
            ]),
            shards=shard,
        )
        b = _obs(acc=ACC_B, filed=date(2023, 6, 15), period_end=date(2023, 3, 31))
        c = _obs(acc=ACC_C, filed=date(2022, 6, 15), period_end=date(2022, 3, 31))
        res = bind_observations(client, CIK, [b, c])
        assert res.ok is True
        assert sorted(client.raw_calls()) == [
            "https://data.sec.gov/submissions/s2022.json",
            "https://data.sec.gov/submissions/s2023.json",
        ]


class TestShardFailureRefusesWholeBundle:
    def _assert_both_orders_refused(self, make_client):
        for order in ([0, 1], [1, 0]):
            client, a, b = make_client()
            obs = [a, b]
            res = bind_observations(client, CIK, [obs[i] for i in order])
            assert res.ok is False
            statuses = {x.accession: x.status for x in res.bindings}
            # A is valid in recent but MUST NOT be BOUND when a required shard fails.
            assert statuses[ACC] is BindingStatus.REFUSED
            assert all(x.status is BindingStatus.REFUSED for x in res.bindings)

    def test_required_shard_fetch_failure_refuses_bundle(self):
        def make():
            client, a, b = _ab_fixture(shard_ok=False)  # s1.json will fail to fetch
            return client, a, b
        self._assert_both_orders_refused(make)

    def test_malformed_range_refuses_bundle(self):
        def make():
            client = _FakeSec(_submissions([_record()], files=[{"name": "s1.json"}]))
            return client, _obs(), _obs(acc=ACC_B, filed=date(2023, 6, 15), period_end=date(2023, 3, 31))
        self._assert_both_orders_refused(make)

    def test_overlapping_range_refuses_bundle(self):
        def make():
            client = _FakeSec(_submissions([_record()], files=[
                _shard_file("a.json", "2023-01-01", "2023-12-31"),
                _shard_file("b.json", "2023-06-01", "2023-12-31"),
            ]))
            return client, _obs(), _obs(acc=ACC_B, filed=date(2023, 6, 15), period_end=date(2023, 3, 31))
        self._assert_both_orders_refused(make)


class TestMaterialization:
    def test_generator_materialized_once(self):
        counter = []

        def gen():
            for o in [_obs()]:
                counter.append(1)
                yield o

        client = _FakeSec(_submissions([_record()]))
        res = bind_observations(client, CIK, gen())
        assert res.ok is True
        assert len(counter) == 1  # consumed exactly once


class TestExistingBehaviorIntact:
    def test_exact_match_bound(self):
        client = _FakeSec(_submissions([_record()]))
        assert bind_observations(client, CIK, [_obs()]).ok is True

    def test_empty_refused(self):
        client = _FakeSec(_submissions([_record()]))
        assert "OBSERVATIONS_EMPTY" in bind_observations(client, CIK, []).reasons

    def test_cik_mismatch_refused(self):
        client = _FakeSec(_submissions([_record()]))
        res = bind_observations(client, CIK, [_obs(cik="999999")])
        assert "OBSERVATION_CIK_MISMATCH" in res.reasons


class TestFullPermutationMap:
    def test_complete_status_map_identical_across_permutations(self):
        # Mixed bundle: A in recent; B, C only in shard S; S also duplicates A.
        # Every permutation must yield the SAME complete {accession: status} map.
        acc_b = ACC_B
        acc_c = ACC_C
        shard = {"s1.json": _block([
            _record(),  # duplicate A (also in recent)
            _record(acc=acc_b, filed="2023-06-15", report="2023-03-31"),
            _record(acc=acc_c, filed="2023-04-15", report="2023-01-31"),
        ])}
        a = _obs()
        b = _obs(acc=acc_b, filed=date(2023, 6, 15), period_end=date(2023, 3, 31))
        c = _obs(acc=acc_c, filed=date(2023, 4, 15), period_end=date(2023, 1, 31))
        maps = []
        reason_sets = []
        for order in permutations([a, b, c]):
            client = _FakeSec(_submissions([_record()], files=[_shard_file("s1.json")]), shards=shard)
            res = bind_observations(client, CIK, list(order))
            assert res.ok is False
            maps.append({bd.accession: bd.status for bd in res.bindings})
            reason_sets.append(res.reasons)
        assert all(m == maps[0] for m in maps)
        assert maps[0][ACC] is BindingStatus.REFUSED  # duplicated across recent + shard
        assert maps[0][acc_b] is BindingStatus.BOUND
        assert maps[0][acc_c] is BindingStatus.BOUND
        assert all(rs == reason_sets[0] for rs in reason_sets)
        assert "AMBIGUOUS_ACCESSION" in reason_sets[0]
