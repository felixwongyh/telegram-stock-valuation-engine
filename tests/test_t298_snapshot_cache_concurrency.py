"""T298 — Snapshot acquisition cache concurrency (single-flight) tests.

Deterministic: synchronization via Event/Barrier with bounded timeouts; no
sleep-based racing. Threads are daemons and always joined with a timeout so a
failed assertion cannot hang the process.
"""

from __future__ import annotations

import threading



from analysis.production_sec_evidence import SnapshotSecEvidenceAcquirer


class _Base:
    def __init__(self, *, fail_first: bool = False, barrier: threading.Barrier | None = None):
        self.calls = 0
        self.started = threading.Event()
        self.release = threading.Event()
        self.fail_first = fail_first
        self.barrier = barrier
        self._lock = threading.Lock()

    def acquire(self, cik, accession, **kwargs):
        with self._lock:
            self.calls += 1
            call_no = self.calls
        self.started.set()
        if self.barrier is not None:
            self.barrier.wait(timeout=5)
        if not self.release.wait(5):
            raise AssertionError("owner never released")
        if self.fail_first and call_no == 1:
            raise RuntimeError("boom")
        return {"cik": str(cik), "acc": str(accession), "n": call_no}


def _run(target, n):
    threads = [threading.Thread(target=target, args=(i,), daemon=True) for i in range(n)]
    for t in threads:
        t.start()
    return threads


def _join(threads, timeout=10):
    for t in threads:
        t.join(timeout=timeout)
    assert all(not t.is_alive() for t in threads), "thread leaked / deadlock"


def test_same_key_single_flight_one_acquisition():
    base = _Base()
    acq = SnapshotSecEvidenceAcquirer(base)
    results, errors = [], []

    def call(i):
        try:
            results.append(acq.acquire("0000000001", "ACC-1"))
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)

    threads = _run(call, 6)
    assert base.started.wait(5)
    assert "0000000001" not in {str(k[0]) for k in acq._cache}  # no partial entry
    base.release.set()
    _join(threads)
    assert errors == []
    assert base.calls == 1
    assert len(results) == 6 and all(r == results[0] for r in results)


def test_different_keys_acquire_concurrently():
    barrier = threading.Barrier(2)
    base = _Base(barrier=barrier)
    acq = SnapshotSecEvidenceAcquirer(base)
    results, errors = [], []

    def call(key):
        try:
            results.append(acq.acquire("0000000002", key))
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)

    t1 = threading.Thread(target=call, args=("ACC-A",), daemon=True)
    t2 = threading.Thread(target=call, args=("ACC-B",), daemon=True)
    t1.start()
    t2.start()
    # Barrier(2) only passes if both acquisitions are in flight simultaneously.
    assert base.started.wait(5)
    base.release.set()
    _join([t1, t2])
    assert errors == []
    assert base.calls == 2
    assert {r["acc"] for r in results} == {"ACC-A", "ACC-B"}


def test_failure_wakes_waiters_and_allows_retry():
    base = _Base(fail_first=True)
    acq = SnapshotSecEvidenceAcquirer(base)
    errors = []

    def call(i):
        try:
            acq.acquire("0000000003", "ACC-F")
        except RuntimeError as exc:
            errors.append(str(exc))

    threads = _run(call, 4)
    assert base.started.wait(5)
    base.release.set()
    _join(threads)
    # Owner + waiters all observe the failure; nothing published.
    assert errors and all(e == "boom" for e in errors)
    assert acq._cache == {}
    assert acq._inflight == {}
    # A later call retries and succeeds.
    assert acq.acquire("0000000003", "ACC-F")["acc"] == "ACC-F"
    assert base.calls == 2


def test_cache_hit_does_not_reacquire():
    base = _Base()
    base.release.set()
    acq = SnapshotSecEvidenceAcquirer(base)
    first = acq.acquire("0000000004", "ACC-H")
    second = acq.acquire("0000000004", "ACC-H")
    assert first == second
    assert base.calls == 1


def test_repeated_concurrent_runs_are_consistent():
    for _ in range(5):
        base = _Base()
        base.release.set()
        acq = SnapshotSecEvidenceAcquirer(base)
        results = []

        def call(i):
            results.append(acq.acquire("0000000005", "ACC-R"))

        threads = _run(call, 8)
        _join(threads)
        assert base.calls == 1
        assert len(results) == 8 and all(r == results[0] for r in results)
