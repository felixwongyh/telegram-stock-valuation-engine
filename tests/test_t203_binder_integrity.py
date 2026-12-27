"""T203 — SEC Submissions accession binder integrity repairs (Tier 1).

Deterministic offline fixtures with a routing fake client; NOT a live SEC
connection. Tier 1 is filing-metadata binding only; no attestation is minted.
"""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace

from analysis.submissions_accession_binder import BindingStatus, bind_observations
from data.filing_facts import SecProvenance

CIK = "320193"
OTHER_CIK = "999999"
ACC = "0000320193-23-000001"
ACC2 = "0000320193-22-000005"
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
    def __init__(self, submissions, shards=None, *, sub_raise=None, shard_raise=None, shard_ok=True):
        self._submissions = submissions
        self._shards = shards or {}
        self._sub_raise = sub_raise
        self._shard_raise = shard_raise
        self._shard_ok = shard_ok
        self.calls = []

    def fetch_submissions(self, cik):
        self.calls.append(("submissions", str(cik)))
        if self._sub_raise is not None:
            raise self._sub_raise
        return _Outcome(self._submissions, source_id="sec:submissions", sha256="subhash")

    def fetch_raw(self, url, *, source_id=None):
        self.calls.append(("raw", url))
        if self._shard_raise is not None:
            raise self._shard_raise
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


# ---------------------------------------------------------------------------
# Phase 1 — observation CIK binding
# ---------------------------------------------------------------------------
class TestObservationCikBinding:
    def test_exact_observation_cik_succeeds(self):
        client = _FakeSec(_submissions([_record()]))
        res = bind_observations(client, CIK, [_obs(cik=CIK)])
        assert res.ok is True

    def test_observation_cik_differs_refused(self):
        client = _FakeSec(_submissions([_record()]))
        res = bind_observations(client, CIK, [_obs(cik=OTHER_CIK)])
        assert res.ok is False and "OBSERVATION_CIK_MISMATCH" in res.reasons

    def test_observation_cik_missing_refused(self):
        client = _FakeSec(_submissions([_record()]))
        res = bind_observations(client, CIK, [_obs(cik="")])
        assert res.ok is False and "OBSERVATION_CIK_MISSING" in res.reasons

    def test_observation_cik_malformed_refused(self):
        client = _FakeSec(_submissions([_record()]))
        res = bind_observations(client, CIK, [_obs(cik="not-a-cik")])
        assert res.ok is False and "OBSERVATION_CIK_MISSING" in res.reasons

    def test_mixed_issuer_bundle_refused_as_whole(self):
        client = _FakeSec(_submissions([_record()]))
        res = bind_observations(client, CIK, [_obs(cik=CIK), _obs(acc=ACC2, cik=OTHER_CIK)])
        assert res.ok is False
        assert "OBSERVATION_CIK_MISMATCH" in res.reasons
        # the valid observation is still BOUND; the bundle is REFUSED overall
        statuses = {b.accession: b.status for b in res.bindings}
        assert statuses[ACC] is BindingStatus.BOUND


# ---------------------------------------------------------------------------
# Phase 2 — duplicate accession ambiguity
# ---------------------------------------------------------------------------
class TestDuplicateAccession:
    def test_one_exact_candidate_succeeds(self):
        client = _FakeSec(_submissions([_record()]))
        assert bind_observations(client, CIK, [_obs()]).ok is True

    def test_two_identical_records_refused(self):
        client = _FakeSec(_submissions([_record(), _record()]))
        res = bind_observations(client, CIK, [_obs()])
        assert res.ok is False and "AMBIGUOUS_ACCESSION" in res.reasons

    def test_exact_plus_conflicting_form_refused(self):
        client = _FakeSec(_submissions([_record(), _record(form="10-Q")]))
        res = bind_observations(client, CIK, [_obs()])
        assert "AMBIGUOUS_ACCESSION" in res.reasons and "FORM_MISMATCH" not in res.reasons

    def test_exact_plus_conflicting_filing_date_refused(self):
        client = _FakeSec(_submissions([_record(), _record(filed="2023-11-30")]))
        res = bind_observations(client, CIK, [_obs()])
        assert "AMBIGUOUS_ACCESSION" in res.reasons and "FILING_DATE_MISMATCH" not in res.reasons

    def test_exact_plus_conflicting_report_date_refused(self):
        client = _FakeSec(_submissions([_record(), _record(report="2023-06-30")]))
        res = bind_observations(client, CIK, [_obs()])
        assert "AMBIGUOUS_ACCESSION" in res.reasons and "REPORT_DATE_MISMATCH" not in res.reasons

    def test_duplicate_within_shard_refused(self):
        shard = {"s1.json": _block([_record(), _record()])}
        client = _FakeSec(_submissions([], files=[_shard_file("s1.json")]), shards=shard)
        res = bind_observations(client, CIK, [_obs()])
        assert res.ok is False and "AMBIGUOUS_ACCESSION" in res.reasons

    def test_duplicate_across_recent_and_shard_refused(self):
        # A is in recent; B is only in shard S (filing date inside S's range).
        # Fetching S (for B) reveals A there too, so A must be refused as a
        # duplicate once S is checked.
        acc_b = "0000320193-23-000777"
        shard = {"s1.json": _block([
            _record(),  # A (same accession as recent)
            _record(acc=acc_b, filed="2023-06-15", report="2023-03-31"),
        ])}
        client = _FakeSec(
            _submissions([_record()], files=[_shard_file("s1.json")]),
            shards=shard,
        )
        obs_b = _obs(acc=acc_b, filed=date(2023, 6, 15), period_end=date(2023, 3, 31))
        res = bind_observations(client, CIK, [obs_b, _obs()])  # B first triggers shard S
        assert res.ok is False
        statuses = {b.accession: b.status for b in res.bindings}
        assert statuses[ACC] is BindingStatus.REFUSED  # duplicate across recent + shard
        assert "AMBIGUOUS_ACCESSION" in res.reasons


# ---------------------------------------------------------------------------
# Phase 3 — lazy historical shard loading
# ---------------------------------------------------------------------------
class TestLazyShards:
    def test_recent_match_performs_zero_shard_fetches(self):
        client = _FakeSec(_submissions([_record()], files=[_shard_file("s1.json")]))
        assert bind_observations(client, CIK, [_obs()]).ok is True
        assert client.raw_calls() == []

    def test_unrelated_shard_not_fetched_for_recent_match(self):
        # Shard range provably excludes the filing date; recent already matches.
        client = _FakeSec(_submissions([_record()],
                                       files=[_shard_file("old.json", "2020-01-01", "2020-12-31")]),
                          shard_ok=False)
        assert bind_observations(client, CIK, [_obs()]).ok is True
        assert client.raw_calls() == []

    def test_recent_miss_fetches_correct_range_shard(self):
        shard = {"s2023.json": _block([_record()])}
        client = _FakeSec(
            _submissions([], files=[
                _shard_file("s2020.json", "2020-01-01", "2020-12-31"),
                _shard_file("s2023.json", "2023-01-01", "2023-12-31"),
            ]),
            shards=shard,
        )
        res = bind_observations(client, CIK, [_obs()])
        assert res.ok is True
        assert client.raw_calls() == ["https://data.sec.gov/submissions/s2023.json"]

    def test_out_of_range_shard_failure_does_not_block(self):
        # Recent matches; a failing out-of-range shard must never be fetched.
        client = _FakeSec(
            _submissions([_record()], files=[_shard_file("old.json", "2020-01-01", "2020-12-31")]),
            shard_ok=False,
        )
        assert bind_observations(client, CIK, [_obs()]).ok is True
        assert client.raw_calls() == []

    def test_relevant_shard_failure_refuses(self):
        client = _FakeSec(_submissions([], files=[_shard_file("s1.json")]), shards={}, shard_ok=False)
        res = bind_observations(client, CIK, [_obs()])
        assert res.ok is False and any(r.startswith("SUBMISSIONS_SHARD_FETCH_FAILED") for r in res.reasons)

    def test_missing_range_metadata_refuses_unresolved(self):
        client = _FakeSec(_submissions([], files=[{"name": "s1.json"}]))  # no filingFrom/To
        res = bind_observations(client, CIK, [_obs()])
        assert res.ok is False and "SUBMISSIONS_FILES_MALFORMED" in res.reasons

    def test_malformed_range_metadata_refuses_unresolved(self):
        client = _FakeSec(_submissions([], files=[_shard_file("s1.json", "not-a-date", "2023-12-31")]))
        res = bind_observations(client, CIK, [_obs()])
        assert res.ok is False and "SUBMISSIONS_FILES_MALFORMED" in res.reasons

    def test_overlapping_ranges_ambiguous(self):
        client = _FakeSec(_submissions([], files=[
            _shard_file("a.json", "2023-01-01", "2023-12-31"),
            _shard_file("b.json", "2023-06-01", "2023-12-31"),
        ]))
        res = bind_observations(client, CIK, [_obs()])
        assert res.ok is False and "SHARD_RANGE_AMBIGUOUS" in res.reasons

    def test_no_guessed_filename_exact_name_used(self):
        weird = "CIK0000320193-submissions-042.json"
        client = _FakeSec(_submissions([], files=[_shard_file(weird)]), shards={weird: _block([_record()])})
        res = bind_observations(client, CIK, [_obs()])
        assert res.ok is True
        assert client.raw_calls() == [f"https://data.sec.gov/submissions/{weird}"]


# ---------------------------------------------------------------------------
# Phase 4 — empty input and transport exceptions
# ---------------------------------------------------------------------------
class TestEmptyAndTransport:
    def test_empty_list_refused(self):
        client = _FakeSec(_submissions([_record()]))
        res = bind_observations(client, CIK, [])
        assert res.ok is False and "OBSERVATIONS_EMPTY" in res.reasons

    def test_none_input_refused(self):
        client = _FakeSec(_submissions([_record()]))
        res = bind_observations(client, CIK, None)
        assert res.ok is False and "OBSERVATIONS_EMPTY" in res.reasons

    def test_empty_generator_refused(self):
        client = _FakeSec(_submissions([_record()]))
        res = bind_observations(client, CIK, (o for o in []))
        assert res.ok is False and "OBSERVATIONS_EMPTY" in res.reasons

    def test_fetch_submissions_raises_refused(self):
        client = _FakeSec(None, sub_raise=RuntimeError("boom"))
        res = bind_observations(client, CIK, [_obs()])
        assert res.ok is False
        assert any(r.startswith("SUBMISSIONS_FETCH_FAILED:RuntimeError") for r in res.reasons)

    def test_relevant_fetch_raw_raises_refused(self):
        client = _FakeSec(_submissions([], files=[_shard_file("s1.json")]),
                          shard_raise=RuntimeError("boom"))
        res = bind_observations(client, CIK, [_obs()])
        assert res.ok is False
        assert any(r.startswith("SUBMISSIONS_SHARD_FETCH_FAILED:RuntimeError") for r in res.reasons)

    def test_exception_does_not_mint_provenance(self):
        client = _FakeSec(None, sub_raise=RuntimeError("boom"))
        res = bind_observations(client, CIK, [_obs()])
        assert res.ok is False
        assert not hasattr(res, "provenance")

    def test_exception_reason_does_not_leak_message(self):
        client = _FakeSec(None, sub_raise=RuntimeError("Authorization: Bearer SECRET-TOKEN"))
        res = bind_observations(client, CIK, [_obs()])
        joined = " ".join(res.reasons)
        assert "RuntimeError" in joined
        assert "SECRET-TOKEN" not in joined and "Bearer" not in joined


# ---------------------------------------------------------------------------
# T206 amendment B — no fabricated Submissions source metadata on refusal
# ---------------------------------------------------------------------------
class TestNoFabricatedSourceOnRefusal:
    def test_cik_mismatch_refusal_has_no_source_metadata(self):
        client = _FakeSec(_submissions([_record()]))
        res = bind_observations(client, CIK, [_obs(cik=OTHER_CIK)])
        assert res.ok is False
        b = res.bindings[0]
        assert b.status is BindingStatus.REFUSED
        assert b.submissions_source_id is None and b.submissions_sha256 is None

    def test_form_mismatch_refusal_has_no_source_metadata(self):
        client = _FakeSec(_submissions([_record(form="10-Q")]))
        res = bind_observations(client, CIK, [_obs()])
        assert res.ok is False
        b = res.bindings[0]
        assert b.status is BindingStatus.REFUSED
        assert b.submissions_source_id is None and b.submissions_sha256 is None

    def test_whole_bundle_shard_failure_refusal_has_no_source_metadata(self):
        # A would match recent, but B needs a failing shard -> whole bundle refused.
        acc_b = "0000320193-23-0000B1"
        client = _FakeSec(_submissions([_record()], files=[_shard_file("s1.json")]),
                          shards={}, shard_ok=False)
        b_obs = _obs(acc=acc_b, filed=date(2023, 6, 15), period_end=date(2023, 3, 31))
        res = bind_observations(client, CIK, [_obs(), b_obs])
        assert res.ok is False
        assert all(b.status is BindingStatus.REFUSED for b in res.bindings)
        assert all(
            b.submissions_source_id is None and b.submissions_sha256 is None
            for b in res.bindings
        )


# ---------------------------------------------------------------------------
# T206 amendment C — unparseable historical shard JSON
# ---------------------------------------------------------------------------
class TestUnparseableShard:
    def test_unparseable_shard_json_refuses_whole_bundle_both_orders(self):
        acc_b = "0000320193-23-0000B1"
        for order in (0, 1):
            # shard payload None -> .json() raises -> SUBMISSIONS_SHARD_UNPARSABLE
            client = _FakeSec(_submissions([_record()], files=[_shard_file("s1.json")]),
                              shards={"s1.json": None})
            a = _obs()
            b = _obs(acc=acc_b, filed=date(2023, 6, 15), period_end=date(2023, 3, 31))
            obs = [a, b] if order == 0 else [b, a]
            res = bind_observations(client, CIK, obs)
            assert res.ok is False
            assert any("SUBMISSIONS_SHARD_UNPARSABLE" in r for r in res.reasons)
            assert all(bd.status is BindingStatus.REFUSED for bd in res.bindings)


# ---------------------------------------------------------------------------
# T206 amendment D / T207 — recent payload integrity (fail closed)
# ---------------------------------------------------------------------------
class TestRecentPayloadIntegrity:
    def test_missing_recent_key_refused(self):
        # No "recent" key; a historical shard contains an exact match. Must refuse
        # and never fetch the shard to manufacture a BOUND.
        payload = {"cik": int(CIK), "filings": {"files": [_shard_file("s1.json")]}}
        client = _FakeSec(payload, shards={"s1.json": _block([_record()])})
        res = bind_observations(client, CIK, [_obs()])
        assert res.ok is False
        assert "SUBMISSIONS_RECENT_MISSING" in res.reasons
        assert not any(b.status is BindingStatus.BOUND for b in res.bindings)
        assert client.raw_calls() == []

    def test_malformed_recent_missing_arrays_refused(self):
        payload = {"cik": int(CIK), "filings": {"recent": {"accessionNumber": []}, "files": []}}
        client = _FakeSec(payload)
        res = bind_observations(client, CIK, [_obs()])
        assert res.ok is False
        assert "SUBMISSIONS_RECENT_MALFORMED" in res.reasons
        assert not any(b.status is BindingStatus.BOUND for b in res.bindings)

    def test_recent_wrong_type_refused(self):
        payload = {"cik": int(CIK), "filings": {"recent": "not-a-block", "files": []}}
        client = _FakeSec(payload)
        res = bind_observations(client, CIK, [_obs()])
        assert res.ok is False
        assert "SUBMISSIONS_RECENT_MALFORMED" in res.reasons

    def test_empty_but_valid_recent_accepted(self):
        # recent present with all five empty arrays; historical shard has the match.
        client = _FakeSec(_submissions([], files=[_shard_file("s1.json")]),
                          shards={"s1.json": _block([_record()])})
        res = bind_observations(client, CIK, [_obs()])
        assert res.ok is True
        assert res.bindings[0].status is BindingStatus.BOUND
