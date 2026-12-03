# T12 — C-F2 Remediation Report

**Parent commit:** `730702d772c56c3ec1150dce4a79f58e9afcb76d` (merge of the T12 remediation)
**Previous verification commit:** `894be5e08c60ba1919fb3804724b13a0bad5b7b7`
**Remediation commit:** `edd60c4580e620e4bf93b1c19df3f32d076b4575` — **local only, not pushed**
**Date:** 2026-11-19
**Author:** OpenHands implementation agent

> **This is implementation-agent verification, NOT independent sign-off.**
> The author of this report also wrote `edd60c4`. Nothing here closes C-F2 or
> Gate D1. C-F2 stays **OPEN** until a separate auditor verifies the commit, and
> T12 stays incomplete until the project owner authorizes otherwise.

---

## 1. Original defect

`tests/test_history_concurrency_stability.py` froze the cache from a
module-scoped fixture that wrote straight into the process environment:

```python
@pytest.fixture(scope="module")
def frozen(module_missing_guard=None):
    import os
    os.environ.setdefault("UVE_FREEZE_CACHE", "1")
    return True
```

`UVE_FREEZE_CACHE` is read by `YahooFinanceProvider._cache_frozen()` and
`TreasuryYieldProvider._cache_frozen()`. When it is truthy and the cache is
cold, the treasury provider raises `FrozenSnapshotMissError` instead of
fetching. The variable is therefore behaviourally significant, not cosmetic.

The `module_missing_guard` parameter was dead: no fixture of that name exists
anywhere in the repository (`git log -S"def module_missing_guard"` is empty),
so pytest silently supplied `None`.

## 2. Reproduction

Reproduced before any change, from a clean clone at `730702d`.

### Case A — variable initially absent

```
before fixture : None
during fixture : '1'
after teardown : '1'
EXPECTED after : None
VERDICT        : LEAK
```

### Case B — variable initially `"0"`

```
before fixture : '0'
during fixture : '0'
EXPECTED during: '1'   (the fixture's stated intent is to freeze)
VERDICT        : FIXTURE SILENTLY DID NOT FREEZE
```

Same for `"false"`. This is a second, distinct failure mode: `setdefault` does
nothing when the key exists, so an inherited non-freeze value left the "frozen"
concurrency test running against live data while reporting success.

### Case C — execution-order pollution

```
$ env -u UVE_FREEZE_CACHE python -m pytest \
    tests/test_history_concurrency_stability.py tests/test_zz_cf2_probe.py -q -s
......FPROBE UVE_FREEZE_CACHE='1'
PROBE UVE_SNAPSHOT_ID=None
E       AssertionError: UVE_FREEZE_CACHE leaked into this module: '1'
1 failed, 7 passed
```

Control — the same probe alone:

```
$ env -u UVE_FREEZE_CACHE python -m pytest tests/test_zz_cf2_probe.py -q -s
.PROBE UVE_FREEZE_CACHE=None
2 passed
```

The downstream test passes in isolation and fails purely because of collection
order.

## 3. Root cause

The fixture used `os.environ` directly. A bare `os.environ` write is
process-global and has no finalizer, so a module-scoped fixture cannot undo it
at teardown. The C-F2 remediation in `a278065` converted the nine modules that
mutated the environment *at import time* and did not look for fixture-scoped
writes, which is why this one survived.

## 4. Minimal implementation change

The repository already has the required semantics in
`tests/_snapshot_support.snapshot_pinned()` — a context manager that uses
pytest's `MonkeyPatch` and calls `mp.undo()` in a `finally`. Ten other modules
already use it (11 modules). No new helper was introduced.

```diff
-from models.reverse_dcf import ReverseDCFModel
+from models.reverse_dcf import ReverseDCFModel
+from tests._snapshot_support import snapshot_pinned

 @pytest.fixture(scope="module")
-def frozen(module_missing_guard=None):
-    import os
-    os.environ.setdefault("UVE_FREEZE_CACHE", "1")
-    return True
+def frozen():
+    with snapshot_pinned():
+        yield True
```

Four lines changed in one file. The fixture now also pins `UVE_SNAPSHOT_ID`
(part of `snapshot_pinned`'s contract). That cannot change what this test
measures: `test_concurrent_collection_matches_sequential` asserts
`seq[t] == conc[t]` — an equality between two runs inside the same pinned
snapshot — so the absolute values are irrelevant to the assertion.

## 5. Before / after environment behaviour

| Initial state | Before (defective) | After (`edd60c4`) |
| --- | --- | --- |
| absent | `'1'` after teardown — **leaks** | absent again |
| `'0'` | stays `'0'` during the test — **silently unfrozen**, `'0'` after | `'1'` during, `'0'` after |
| `'false'` | stays `'false'` during — **silently unfrozen** | `'1'` during, `'false'` after |
| body raises | no teardown, leaks | restored |

Verified directly by driving the fixture generator:

```
before  : '0'
yielded : True
during  : '1'
after   : '0'
```

## 6. Regression tests

`tests/test_c_f2_env_isolation.py` — 11 tests (9 functions, one parametrised
four ways):

| Test | What it pins |
| --- | --- |
| `test_absent_variable_is_absent_again_after_teardown` | absent → absent |
| `test_present_variable_restores_its_exact_value` | `'0'` → `'0'` |
| `test_fixture_freezes_even_when_variable_already_present[0/false/off/""]` | pin applies even when the key exists |
| `test_teardown_restores_when_the_body_raises` | restoration on exception |
| `test_repeated_setup_teardown_does_not_accumulate_state` | 5 cycles, both initial states |
| `test_nested_pins_restore_to_the_outer_value` | inner teardown keeps the outer pin |
| `test_downstream_default_state_test_is_order_independent` | the Case C failure |
| `test_no_test_module_writes_env_at_import_time` | AST guard over all of `tests/` |

**Control:** with the defective fixture restored, **9 of 11 fail**; the two that
pass are the helper-level nested test and the AST guard, neither of which
depends on the fixture. With `edd60c4`, 11/11 pass. The tests therefore detect
the original defect rather than merely passing alongside the fix.

## 7. Test execution order evidence

Modules used: `test_history_concurrency_stability.py` (the affected module),
`test_freeze_miss_refusal.py` and `test_snapshot_freeze.py` (downstream
environment-sensitive), `test_c_f2_env_isolation.py` (new).

| Order | Result |
| --- | --- |
| affected first, downstream second | 29 passed |
| downstream alone | 12 passed |
| reverse order | 29 passed |
| `--randomly-seed=11111` | 29 passed |
| `--randomly-seed=98765` | 29 passed |
| `--randomly-seed=43210` | 29 passed |
| 3 repeated runs of affected + regression | 17 passed each |

No result depends on order.

## 8. Full test-suite result

Fresh clone of `edd60c4`, no `.cache`, `UVE_FREEZE_CACHE` unset.

| Field | Value |
| --- | --- |
| Commit | `edd60c4580e620e4bf93b1c19df3f32d076b4575` |
| Python | 3.13.15 |
| pytest | 9.2.0 |
| pytest-asyncio | 1.5.0 |
| pytest-randomly | 5.1.0 |
| numpy / pandas | 2.5.5 / 3.1.1 |
| httpx / requests | 0.28.1 / 2.34.2 |
| Collected | **2515** |
| Passed | **2508** |
| Failed | **0** |
| Errors | **0** |
| Skipped | **7** |

Command:

```bash
env -u UVE_FREEZE_CACHE PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=. \
  python -B -m pytest tests/ -q -p no:cacheprovider
```

Output tail: `2508 passed, 7 skipped, 7782 warnings in 42.13s`

Full-suite randomized runs: `--randomly-seed=20261` → 2508 passed, 7 skipped;
`--randomly-seed=31337` → 2508 passed, 7 skipped.

## 9. Test ID delta

Compared by collected node ID, not by count:

| Revision | Collected IDs |
| --- | --- |
| `5787f5e` (baseline) | 2466 |
| `730702d` (target) | 2504 |
| `edd60c4` (remediation) | 2515 |

Against `730702d`: **0 removed, 11 added.** Every one of the 2504 target IDs is
still collected. The 11 additions are all in
`tests/test_c_f2_env_isolation.py` and are listed in §6. No test was deleted,
skipped, xfailed or weakened.

## 10. Golden integrity

All four Golden files are byte-identical to `730702d`. `git diff 730702d HEAD --
tests/golden/` is empty.

```
09835c38fcc9d87ca5114ed2bbb7fdfb64549b85895dee02fabd5b5fecb44a6a  tests/golden/report_fingerprints.json
409da053ec8b67b46a9c7f767de308f102a49b8bcb9c0a1d6f5e396c58e7be50  tests/golden/nwc_estimator_fingerprints.json
95be2f6ac64b9fecffc5ddbd0710a63e6744a22613f8b418e2938fc84172a014  tests/golden/routing_fingerprints.json
ab0d069da6669d33f7709a4413091cef84456e52cf280aefe7b5539d49392984  tests/golden/nwc_sensitivity_fingerprints.json
```

`tests/test_golden_report.py`: 3 passed.

## 11. Composite fingerprint

```
composite digest : 5607ca175b469c67dd4234e4b8795216e0a99d5dd3f3cbf7510346854138def8
canonical bytes  : 15564
RESULT           : MATCH
```

Unchanged from the recorded value. The fingerprint definition was not touched.

## 12. Changed files

```
docs/audit/T12_T13_ENTRY_GATE.md             | governance correction
docs/audit/T12_POST_MERGE_VERIFICATION.md    | status banner
docs/audit/T12_C_F2_REMEDIATION_REPORT.md    | this report
tests/test_c_f2_env_isolation.py             | new, 183 lines
tests/test_history_concurrency_stability.py  | 4 insertions, 4 deletions
```

No file outside `tests/` and `docs/audit/` is modified. No valuation, DCF,
Reverse DCF, NAV, Bank, SOTP or model-agreement code was touched.

## 13. Unrelated work preserved

The user's working tree held 48 pre-existing modifications (20 tracked-modified,
28 untracked). All 48 were hashed before any work and re-hashed afterwards; every
hash is unchanged. All work was performed in a separate clone under
`/workspace/t12-postmerge-audit/`; the user's workspace was never checked out,
reset, stashed or cleaned.

## 14. Governance corrections

* `T12_T13_ENTRY_GATE.md` — C-F2 changed from `closed` to **OPEN**; D5 updated;
  the E3 isolation claim corrected to say it was false at `730702d` for this
  module; a D1 detail section added stating that every commit in the lineage
  shares the `openhands` identity, so self-audit cannot establish independence.
* `T12_POST_MERGE_VERIFICATION.md` — a status banner added. Its historical Gate C
  "PARTIAL" verdict and Gate E note are preserved verbatim; the banner explains
  they were accurate when written and are why this remediation exists.

## 15. Remaining open findings

| Finding | Status |
| --- | --- |
| **C-F2** | **OPEN** — fixed in `edd60c4`, awaiting independent verification |
| Gate D1 | **OPEN** — no independent auditor in the lineage |
| R3.1 defects 1–3 | closed (verified behaviourally at `730702d`) |
| A-F1, A-F2, C-F1, D-F1 | closed |

## 16. Scope statement

This report is implementation-agent verification of a fix the same agent wrote.
It is not a sign-off, not a Gate D1 audit, and not evidence of independence. It
does not claim T12 is complete and does not authorize T13. `edd60c4` is a local
commit only — nothing has been pushed, merged or opened as a PR.

A separate auditor, with no authorship of `a278065`, `a450f89`, `894be5e` or
`edd60c4`, must verify this commit before C-F2 can move to closed.
