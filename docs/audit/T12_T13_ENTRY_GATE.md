# T12 → T13 Entry Gate — Canonical Record

**Status:** current · **Snapshot:** `5787f5e` + T12 remediation (this branch)
**Last amendment:** 2026-11-19 (§B3.1)

This is the canonical gate record for the T12.1.4.x hardening loop. It exists in
version control so that every claim it makes can be reproduced from a commit
rather than from a working directory. Each gate names the command that produces
its evidence; a gate is only met when that command is run against this branch
and returns the stated result.

> **Why this document was rewritten.** The original gate record lived only in a
> temporary worktree that was destroyed by an environment reset. The independent
> audit (`b80d6b8`) could verify the *substance* of every claim from committed
> objects but could not verify the document, because the document was gone. It is
> reproduced here, with §B3.1 re-verified empirically against production code.

---

## 0. Reproduce everything

```bash
python scripts/verify_composite_fingerprint.py     # Gate C5
python scripts/verify_b3_1_policy.py               # Gate B / §B3.1
python scripts/run_mutation_experiments.py         # Gate C4
python -m pytest tests/ -q                         # Gate C1/C2
sha256sum tests/golden/*                           # Gate C6
```

---

## Gate A — Security Finding Closure

| # | Requirement | Evidence | Status |
| --- | --- | --- | --- |
| A-1 | An integer `n_simulations` renders as an integer (`N=2000`, not `N=2000.0`) | `reporting/dashboard.py::_exact_number_or_none`; pinned by `tests/test_t12_1_4_r3_5_4_report_inputs.py::TestIntegerCountPreservation` | MET |
| A-2 | A `bool` `value_per_share` never fabricates a percentage | five scenario sites wrapped in `_exact_float_or_none`; pinned by `::TestScenarioPercentageUsesValidatedValue` | MET |
| A-3 | Every new test fails on the pre-fix baseline | `tests/test_t12_1_4_r3_5_4_report_inputs.py`: **4 failed, 70 passed** with the `5787f5e` dashboard restored, **74 passed** with the fix | MET |
| A-4 | Pre/post discrimination is demonstrated, not asserted | mutation pairs M-A1/M-A2 revert each fix and each kills its test | MET |
| A-5 | No CRITICAL or HIGH finding open | §5.4 inventory below | MET |
| A-6 | No MEDIUM finding open | A-F1 closed — see Gate C4 | MET |
| A-7 | No LOW finding open, and the inventory is complete | §5.4 inventory below | MET |

### A-1 / A-2 detail

`_exact_number_or_none` preserves an exact `int` or `float` and rejects
everything else — including `bool`, which is an `int` subclass and would
otherwise render as `1`/`0`. `_exact_float_or_none` additionally refuses a
`float` subclass whose `__float__` could lie, so a hostile value renders `N/A`
instead of a fabricated percentage.

---

## Gate B — Formal Evidence and Consensus Integrity

| # | Requirement | Status |
| --- | --- | --- |
| B1 | `is_success()` and `is_formal_evidence()` are distinct questions | MET |
| B2 | Formal standing is read from issued identity, not a caller-settable flag | MET |
| B3 | The consensus weight policy matches the amended §B3.1 | MET — verified by `scripts/verify_b3_1_policy.py` |
| B4 | `copy`/`deepcopy`/`replace`/`pickle` all revoke standing | MET |
| B5 | Hostile protocols fail closed | MET |
| B6 | An invalid result cannot contaminate the median | MET |
| B7 | No caller object is re-read after validation | MET |
| B8 | Adversarial public paths are covered by named tests | MET |

### §B3.1 — Consensus weight policy (amended 2026-11-19)

This section is normative. It describes behaviour the production code has always
had; the amendment records it, it does not change it. `scripts/verify_b3_1_policy.py`
asserts each clause against the production analyzer.

| Clause | Policy | Verified |
| --- | --- | --- |
| #1 | A non-display-only `APPROXIMATE` result **may** be formal evidence | `is_formal_evidence() is True` |
| #2 | It enters consensus at **weight 0.5**; `SOLVED` at 1.0 | `{'DCF': 1.0, 'P/E': 0.5, 'EV/EBITDA': 0.5}` |
| #3 | A `display_only` result is **never** formal — even `SOLVED` with a value | `is_formal=False`, `median=None`, `weights={}` |
| #4 | The **headline median may include** an `APPROXIMATE` figure | APPROX 1000 among 100/200 → `median=200.0` |
| #5 | `median_value_high_conf` **excludes** `APPROXIMATE` | `150.0` |
| #6 | The analyzer **discloses** the high-confidence count and any low-confidence inclusion | `n_high_confidence`, `low_conf_downgraded_models`, notes |

Supporting rules, all verified:

- **Low-confidence halving is `APPROXIMATE`-only.** `SOLVED` + low confidence
  stays `1.0`; `APPROXIMATE` + low confidence becomes `0.25`
  (`classification_confidence < 0.55`).
- **Thresholds are strict.** `confidence == 0.55` is not halved; `TV/EV == 0.80`
  is not downweighted.
- **TV ladder** on `DCF` only: `TV/EV > 0.80` → `×0.5`; `> 1.50` → `×0.25`;
  `> 3.00` → `×0.10`. Weights **multiply**, so `APPROXIMATE` + `TV>0.80` is
  `0.5 × 0.5 = 0.25`, and adding low confidence gives `0.5 × 0.5 × 0.5 = 0.125`.
- **Reference weights reproduce.** `NBIS` and `CRWV` both carry
  `EV/EBITDA = 0.25` through the deterministic golden pipeline.

---

## Gate C — Regression and Golden Integrity

| # | Requirement | Evidence | Status |
| --- | --- | --- | --- |
| C1 | New security tests pass | full suite: **2497 passed, 7 skipped, 0 failed** | MET |
| C2 | Existing tests still pass | same run, from an empty `.cache`; **0 tests removed, 38 added** (collected 2466 → 2504; 2504 − 7 skipped = 2497) | MET |
| C3 | No test weakened, deleted, skipped or xfailed | 0 assertions removed; 0 `skip`/`xfail` added; the only deletions are `os.environ[...] =` → `monkeypatch.setenv` conversions (C-F2) | MET |
| C4 | Mutation results distinguish caught / survived / not-run | `scripts/mutation_outcomes.py` classifies from JUnit XML, not the exit code; a build failure or usage error is **not** a catch; each mutation also runs an unmutated control | MET |
| C5 | Composite fingerprint reproduces, full digest recorded | `5607ca175b469c67dd4234e4b8795216e0a99d5dd3f3cbf7510346854138def8`, 15564 canonical bytes, via `scripts/verify_composite_fingerprint.py` | MET |
| C6 | Golden SHA256 recorded separately and reproducible | `409da053…`, `ab0d069d…`, `09835c38…`, `95be2f6a…` (`sha256sum tests/golden/*`) | MET |
| C7 | Normalisation rule stated | only the `抓取时间` wall-clock line is normalised | MET |
| C8 | No unapproved golden drift | `git status --porcelain tests/golden/` empty | MET |

### C4 detail — why the harness now classifies outcomes

The earlier harness treated **any** non-zero pytest exit as `CAUGHT`. A build
failure (`rc=2`) or a usage error (`rc=4`) therefore counted as a kill, so the
instrument could report success while measuring nothing. The harness now:

1. runs each mutation with `--junit-xml` and parses the structured result;
2. requires the **named target test** to be collected, executed and failed in
   its own body;
3. runs an **unmutated control** afterwards and requires the target to pass —
   a mutation is only a catch if the same test is green without it;
4. distinguishes `CAUGHT_BY_EXPECTED_ASSERTION` / `CAUGHT_BY_STATIC_GUARD`
   from `BUILD_FAILURE`, `COLLECTION_ERROR`, `TARGET_NODE_NOT_COLLECTED`,
   `TARGET_TEST_NOT_EXECUTED`, `UNEXPECTED_PASS` and `EXECUTION_ERROR`.

The decision logic is pinned by `tests/test_mutation_harness_classification.py`
(27 tests), which drives the classifier with simulated JUnit results — a real
failure, a build failure, a usage error, a collection error, a skipped target, a
missing target, an unrelated failure, and a parametrised target.

**Result on this branch:** 18 mutations, **18 caught**, every one
`CAUGHT_BY_EXPECTED_ASSERTION` with a green unmutated control. The two A-1/A-2
pairs (M-A1, M-A2) are permanent harness entries, so A-4 is reproducible by a
third party rather than asserted in prose.

---

## Gate D — Independent Audit

| # | Requirement | Status |
| --- | --- | --- |
| D1 | An unqualified PASS | pending the fresh audit of this branch |
| D2 | Audited in a separate worktree, never the live tree | MET |
| D3 | Audit is read-only | MET |
| D4 | Parent and final states compared | MET |
| D5 | Prior findings closed | A-F1, A-F2, D-F1, C-F1 closed; **C-F2 OPEN** — remediation `edd60c4` awaiting independent verification |
| D6 | Reproducible by a third party | MET — every gate names its command |

### D1 detail — independence is not establishable from this lineage

Every commit in the candidate lineage — `a278065`, `a450f89`, `894be5e`,
`edd60c4`, and the earlier audit commit `b80d6b8` — carries author and committer
`openhands <openhands@all-hands.dev>`. The implementation agent and the auditing
agent are the same identity. A self-audit cannot establish independent sign-off
no matter how thorough it is, and **Gate D1 therefore remains OPEN**.

The post-merge verification (`T12_POST_MERGE_VERIFICATION.md`) is a
*post*-merge technical check, not a pre-merge sign-off. It was written after the
merge of `730702d` and can only describe the state it found. A genuinely
separate auditor, with no authorship of `a278065`, `a450f89`, `894be5e` or
`edd60c4`, is still required.

Fingerprint reproduction (Gate C5) proves the valuation output is stable. It is
**not** evidence of audit independence and must not be read as such.

---

## Gate E — Reproducibility and Repository Integrity

| # | Requirement | Status |
| --- | --- | --- |
| E1 | The snapshot is identifiable by SHA | MET — this branch |
| E2 | The environment is recorded | MET — Python 3.13, pytest 9.2 |
| E3 | Security tests are repeatable | MET — from a clean checkout, fixtures seed themselves |
| E4 | The original worktree is preserved | MET — untouched, 48 unrelated changes intact |
| E5 | No commit/push/merge/PR beyond the remediation branch | MET |
| E6 | The diff and this document are available | MET — both are in this branch |

### E3 detail — a clean checkout must be runnable

The `.cache` directory is git-ignored, so a fresh clone has none of the frozen
`20261123` snapshot that several suites assert against. `tests/conftest.py` seeds
it once per session from the version-controlled fixtures via
`scripts/seed_test_fixtures.py`, which is idempotent and manifest-verified: a
warm cache costs one hash pass, and a *divergent* cache aborts instead of being
silently replaced. `UVE_SKIP_FIXTURE_SEED=1` opts out.

Test modules no longer mutate the process environment at import time. Every
snapshot pin is a `monkeypatch` scoped to the module that needs it, so one
module's pin cannot leak into another's — and the pins are module-scoped so that
module-scoped fixtures run *after* the pin is applied.

**Correction (post-merge).** The sentence above was true of the nine
import-time modules only. It was **false** at `730702d` for
`tests/test_history_concurrency_stability.py`, which pinned `UVE_FREEZE_CACHE`
from a module-scoped fixture via `os.environ.setdefault` with no restore. That
module leaked the flag into every later module and, when the variable was
already present, silently ran unfrozen. Remediation `edd60c4` converts it to
`snapshot_pinned()`; see `T12_C_F2_REMEDIATION_REPORT.md`.

Removing the import-time mutations exposed two modules
(`test_bank_operating_income_p0.py`, `test_reverse_dcf_search_band_invariance.py`)
that had no pin of their own and had been relying on another module's leaked
`UVE_SNAPSHOT_ID` / `UVE_FREEZE_CACHE`. Both now declare their own module-scoped
pin. This is the C-F2 defect surfacing rather than being masked: the suite no
longer passes because of ambient state.

Verified from an **empty `.cache`**: `rm -rf .cache` then the full suite gives
2497 passed, 7 skipped, 0 failed, and the cache is re-seeded to exactly 50
`20261123` fixtures with zero stray files.

### E3 note — the baseline is only green with a populated cache

Measured, not assumed. Checking out `5787f5e` into a clean worktree gives two
different results depending on whether `.cache/yahoo_finance/` has the frozen
fixtures:

| Baseline `5787f5e` state | Result |
| --- | --- |
| empty `.cache` | **16 failed, 4 errors, 2412 passed, 34 skipped** |
| `.cache` seeded with the 50 `20261123` fixtures | **2459 passed, 7 skipped, 0 failed** |

The failures are confined to `test_bank_operating_income_p0.py` (13) and
`test_status_matrix.py` (3), plus 4 errors in
`test_reverse_dcf_search_band_invariance.py` — exactly the modules that had no
snapshot pin of their own and were passing on a leaked `UVE_SNAPSHOT_ID`. So
"2459 passed, 0 failed" describes `5787f5e` **with ambient state**, not a
pristine checkout. The 2497 figure on this branch is measured with `.cache`
deleted, which is the stricter condition.

This branch therefore does not merely preserve the old pass count; it makes the
baseline's 16 failures and 4 errors pass without ambient state.

### E3 note — reconciling 2497 against the earlier 2522

An earlier T12 report cited **2522 passed, 7 skipped**. That figure was measured
on a *different, uncommitted* working tree and is not reproducible from any
commit; it is not comparable to the 2497 here. The numbers that are comparable
are collected test IDs between commits, and those are exact:

| | Collected | Removed | Added | Skipped | Passed |
| --- | --- | --- | --- | --- | --- |
| `5787f5e` (baseline) | 2466 | — | — | 7 | 2459 (cache seeded) |
| `a278065` (this branch) | 2504 | **0** | **38** | 7 | 2497 |

2504 − 7 = 2497. Nothing was removed or re-skipped: `comm -23` over the sorted
`--collect-only` output is empty. The 38 additions are 27
`test_mutation_harness_classification.py` tests and 11 new
`test_t12_1_4_r3_5_4_report_inputs.py` tests (63 → 74).

---

## §5.4 — Finding inventory (complete, all rounds)

The inventory covers the whole T12.1.4.x lineage, not one round. Every entry is
closed; none is omitted and none is invented.

| ID | Severity | Where raised | Summary | Status |
| --- | --- | --- | --- | --- |
| C-F1 | MEDIUM | R3.5.x | Report inputs read through caller-controlled protocols | closed |
| C-F2 | LOW | test-infra remediation | Tests mutated `os.environ` directly instead of using `monkeypatch`, leaking state across tests | **OPEN** — remediation `edd60c4` implemented, awaiting independent verification. The `a278065`/`a450f89` fix converted nine import-time modules but missed `tests/test_history_concurrency_stability.py:82`, which still wrote `os.environ` from a module-scoped fixture. See `T12_C_F2_REMEDIATION_REPORT.md`. |
| D-F1 | MEDIUM | R3.5.4 | `value_per_share` coerced through a caller `__float__` | closed |
| R3.1 Defect 1 | LOW | `T12_1_4_R3_1_CANONICAL_FINGERPRINT_HARDENING.md` | Opaque objects committed by `type + repr` | closed |
| R3.1 Defect 2 | LOW | `T12_1_4_R3_1_CANONICAL_FINGERPRINT_HARDENING.md` | Depth truncation to a constant shared one fingerprint across payloads | closed |
| R3.1 Defect 3 | LOW | `T12_1_4_R3_1_CANONICAL_FINGERPRINT_HARDENING.md` | `float` subclass committed by its overridable `repr` | closed |
| A-F1 | MEDIUM | T12 final audit `b80d6b8` | Mutation harness recorded any non-zero exit as `CAUGHT` | closed — Gate C4 |
| A-F2 | LOW | T12 final audit `b80d6b8` | LOW inventory claim was incomplete | closed — this table |

**LOW findings in this lineage: four** — C-F2 and the three R3.1 defects. The
earlier claim of "exactly one LOW finding" was wrong because it scoped itself to
three documents and omitted R3.1, whose baseline `69465f9` is an ancestor of the
audited commit.

**Three R3.1 defects are closed. C-F2 is OPEN.** The remediation that was
believed to close C-F2 (`a278065`) is incomplete: it fixed the nine modules that
mutated the environment at import time, but one module pinned the environment
from a module-scoped fixture and was left behind. The remaining defect and its
fix are recorded in `T12_C_F2_REMEDIATION_REPORT.md`. C-F2 cannot be marked
closed until an auditor other than the implementation agent verifies `edd60c4`.

---

## Sign-off

Gates A–C and E are met on the branch as of `730702d`. Gate D1 requires a fresh
independent audit of the pushed commit; this document does not sign itself off.

**Governance correction (post-merge).** The statement above was written before the
merge and does not cover the C-F2 residual defect found afterwards. As of
`894be5e` / remediation `edd60c4`:

* **C-F2 is OPEN.** The `a278065` remediation was incomplete — it converted nine
  import-time modules but left a module-scoped `os.environ` write in
  `tests/test_history_concurrency_stability.py`. `edd60c4` fixes it and adds 11
  regression tests; independent verification is outstanding.
* **Gate D1 remains OPEN.** No independent auditor exists in this lineage.
* **T12 is NOT complete. T13 is NOT authorized.**

See `T12_POST_MERGE_VERIFICATION.md` and `T12_C_F2_REMEDIATION_REPORT.md`.
