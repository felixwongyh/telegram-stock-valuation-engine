# T16 Phase 6 — Recovery & GitHub Persistence

AUDIT DATE: 2026-12-03
BASE COMMIT: `92a7750`

## 1. Branch and push state

| Check | Result |
|---|---|
| local HEAD | `92a7750` |
| `origin/agent/reverse-dcf-stress-test` | `92a7750` |
| ahead / behind | 0 / 0 |
| unpushed commits | **0** |
| `origin/main` | `730702d` (untouched) |

Audit commits on the branch: `ea917d5` → `78fa76c` → `87488c9` → `ac9aad8` →
`92a7750`. Nothing was pushed to `main`.

## 2. Is the audit work recoverable from GitHub? Yes

Fresh clone from the remote (`https://github.com/felixwongyh/...`,
`--branch agent/reverse-dcf-stress-test`) into `/tmp/t16_verify`:

- HEAD matches `92a7750` exactly;
- all five audit reports present under `reports/final_audit/`;
- all three audit test modules present under `tests/audit/`.

## 3. Can a fresh clone *reproduce* the audit? Only partly — and this is the key risk

`git clone` + run of `test_ki03_report_exposes_raw_and_clamped_wacc` in the fresh
clone **passed in 4.68 s** — far too fast to be real frozen work. Investigation:

- `.cache/` is gitignored (`.gitignore` lines 49–55), so a fresh clone has **no
  frozen snapshot**.
- The test nevertheless passed because the provider fell through to **live Yahoo
  fetch** and wrote **52 new cache files** into the clone
  (`AMT_20261123.json` … ) — data that did not exist a moment earlier.
- So on a clean machine the audit "reproduces" by silently re-downloading today's
  data, not by using the frozen snapshot. Verdicts then depend on the network and
  the calendar, not on the audit baseline.

This is the same class as T16-02 (freeze is opt-in) but worse in consequence: it
means the numbers in this audit are reproducible **on this machine only** unless
the snapshot is restored first.

## 4. Recovery IS possible — the snapshot is content-addressed and committed

- `tests/fixtures/frozen_20261123/MANIFEST.json` is committed and lists
  **51 files** with `path`, `sha256`, and `bytes` for each.
- Verified against the live cache: **51/51 sha256 match, 0 mismatched, 0 missing**.
- `data/shadow_snapshots/shadow-20261128/AMD/` (manifest, provenance, raw
  chart/quote/sec/timeseries, statement) is committed, so the AMD gap (KI-05) is
  also recoverable from git.

So the audit is recoverable, but only by a reader who (a) knows to restore the
snapshot and (b) has the bytes somewhere — the cache itself is not in git. The
manifest proves *integrity*, not *availability*.

## 5. Pollution introduced and removed during this audit

Running probes without the freeze env caused the provider to live-fetch into the
**real** working tree, creating 50 `*_20261206.json` files alongside the 50
baseline `*_20261123.json` files (100 total). These were **my** artifacts, not the
author's.

- Removed all 50 `*_20261206.json` files; count returned to 50.
- Re-ran the full 49-ticker scan afterwards: identical distribution
  (SOLVED 17, OUTSIDE 10, NO_SOLUTION 9, NOT_APPLICABLE 9, DQW 4), so the Phase 3
  numbers were not contaminated.
- Earlier in Phase 2 I also created and removed a `raw_facts.json` in the stale
  sibling checkout; that checkout was returned to its prior state.

## 6. Classification

- **T16-06 (MEDIUM) — audit reproducibility depends on an uncommitted cache.**
  The committed manifest guarantees integrity but not availability; a fresh clone
  silently falls back to live data. Either the snapshot should be shipped as a
  release artifact, or the freeze should fail closed (refuse to fetch) when the
  snapshot is absent.
- **Recovery path exists and is verifiable** (manifest + sha256 + committed AMD
  shadow snapshot). Recorded as sufficient for recovery, insufficient for
  out-of-the-box reproducibility.
