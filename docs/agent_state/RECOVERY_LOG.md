# RECOVERY LOG

Chronological record of environment state, interruptions, and recoveries.

## 2026-12-03 — Session 1 bootstrap

**State found at start**

- Branch `main`, HEAD `730702d` (merge PR #5, t12-final-durable-reconstruction).
- Working tree: clean except untracked `.agent_tmp/` and `docs/design/`
  (the latter holds the 9 T13 design docs from a prior read-only session).
- No divergence with `origin/main` (0/0).
- Remotes reachable.
- **No** `docs/agent_state/` and **no** `reports/stress_tests/` — recovery system
  did not exist.

**Environment**

- Python 3.13.15.
- No `pytest`, `numpy`, `scipy`, `pandas` initially → nothing could be verified.
- Installed `requirements-ci.txt` pins. Versions:
  pytest 9.2.0 · numpy 2.5.5 · scipy 1.18.1 · pandas 3.1.1.

**Cache pollution found**

`.cache/yahoo_finance/` contained **59** files. The frozen manifest
(`tests/fixtures/frozen_20261123/MANIFEST.json`) lists **50** yahoo files +
1 treasury file. The 9 extras were live-fetched by an earlier session and
included `AMD_20261123.json`, which made
`tests/test_provenance_four_tickers.py::test_amd_snapshot_is_absent_and_that_is_the_expected_state`
fail — a *test-infrastructure* failure, not a product defect.

Resolution: extras **moved** (not deleted) to `.agent_tmp/cache_backup/`.
`.cache/` is gitignored, so this changes no tracked file.

**Baseline after cleanup**

```
2479 passed, 25 skipped, 0 failed in 17.48s
```

Skip reasons (all legitimate):

| Count | Reason |
| --- | --- |
| 14 | optional `lightgbm` not installed (`requirements-ml.txt`) |
| 2 | no captured facts |
| 1 | no recorded full-run facts to compare against |
| 1 | no frozen AMD snapshot (correct: AMD fixture is absent by design) |
| 1 | no captured facts; run `benchmark/run_benchmark.py` first |
| 1 | fixture does not bracket a root in both bands |
| 1 | criterion declined this point |

**Lesson**

A green suite is only meaningful on a clean `.cache/`. Any prior session that
fetched live data leaves snapshots that change provenance/freeze tests. Always
verify `.cache/yahoo_finance/` count against the manifest before trusting a run.
