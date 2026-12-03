# T12 — Post-Merge Verification of Gates A–E

**Audit target:** merge commit `730702d772c56c3ec1150dce4a79f58e9afcb76d` on `main`
**Implementation commit audited inside the merge:** `a450f8946f08368357dcb751bb124951ce23b140`
**Baseline:** `5787f5e53c4a707362abfadaf46ed88a45b81972` (pre-remediation)
**Date:** 2026-11-19
**Auditor:** OpenHands agent

> **Status correction — read before relying on this document.**
> This report is a historical record of what was observed at `730702d`. It is
> **not** a sign-off, and its findings have since moved:
>
> * **C-F2 is OPEN.** The residual leak this report identified under Gate C was
>   confirmed and fixed in `edd60c4`. C-F2 cannot be closed until an auditor
>   other than the implementation agent verifies that commit. See
>   `T12_C_F2_REMEDIATION_REPORT.md`.
> * **Gate D1 remains OPEN.** No independent auditor exists in this lineage.
> * **T12 is NOT complete. T13 is NOT authorized.**
>
> The Gate C "PARTIAL" verdict and the Gate E "C-F2 status overstated" note
> below are preserved as written; they were accurate at the time and are the
> reason the remediation exists.

## Status of this document

This is a **post-merge technical verification**, not the pre-merge independent audit the
entry gate requires.

The repository owner asked that the candidate branch be audited independently *before*
merge and that T12 not be announced complete until that audit passed. The branch was
merged by `felixwongyh` at 2026-12-03T02:38:02Z into `730702d`, before any independent
Gate A–E audit existed. The governance sequence the gate document describes therefore
**was not satisfied**, and this document does not claim it was.

What this document establishes is narrower and still useful: whether the code that is
now on `main` meets the technical and evidence-integrity requirements of Gates A–E.

**Independence is not establishable.** Every commit in the candidate lineage —
`a278065`, `a450f89`, and the earlier "independent" audit commit `b80d6b8` — carries
author and committer `openhands <openhands@all-hands.dev>`, i.e. the same agent. There
is no second party in the record. A reader who requires a genuinely independent sign-off
should treat Gates A–E below as *unverified by a second party* and commission one.

---

## Merge-tree equivalence

The merge tree differs from the implementation commit by exactly one file:

```
docs/audit/T12_FINAL_INDEPENDENT_AUDIT.md | 352 +++++++++++++
1 file changed, 352 insertions(+)
```

That file arrived from the `main` side (via `8c99cb6`), not from the implementation. It
claims to be an independent audit and returns **NOT PASS — `T12_REMEDIATION_REQUIRED`**.
Its baseline is `5787f5e`, which is the *pre-remediation* commit, so its findings describe
the state before this branch's fixes and are not a verdict on `730702d`. No source file
in the merged tree differs from `a450f89`.

Consequently, every gate result below, measured on `730702d`, is also a statement about
`a450f89`.

---

## Test suite

Measured from a fresh clone with `.cache` deleted, so no seeded fixture can mask a
collection error:

| Revision | Cache state | Result |
| --- | --- | --- |
| `5787f5e` (baseline) | empty | **16 failed, 4 errors**, 2412 passed, 34 skipped |
| `5787f5e` (baseline) | seeded | 2459 passed, 7 skipped |
| `730702d` (merge) | empty | **2497 passed, 7 skipped, 0 failed** |

The 2459 figure that circulated earlier is the *seeded* baseline, not a pristine one. On
a pristine checkout the baseline does not pass at all: the failures are exactly the
unpinned modules that C-F2 remediates. This is why the branch total is 2497 and not
2522 — 2522 came from a different, uncommitted snapshot and is not reproducible from any
committed revision.

Test-ID accounting by node ID: baseline 2466 collected, branch 2504 collected, **0 removed
and 38 added** (27 in `test_mutation_harness_classification.py`, 11 in
`test_t12_1_4_r3_5_4_report_inputs.py`). 2504 collected − 7 skipped = 2497 passing, which
matches the observed count.

Order independence, using three distinct `pytest-randomly` seeds whose collection orders
were confirmed to differ:

| Seed | Result |
| --- | --- |
| 12345 | 2497 passed, 7 skipped |
| 67890 | 2497 passed, 7 skipped |
| 24680 | 2497 passed, 7 skipped |

---

## Gate A — report-input hardening

Attacked through the public `ValuationReportBuilder.build_report` entry point with the
real pipeline context, not through the helpers in isolation. Every hostile object
instruments `__float__`, `__int__`, `__index__`, `__str__`, `__repr__`, `__format__`,
`__eq__`, `__ne__`, `__lt__`, `__le__`, `__gt__`, `__ge__`, `__add__`, `__sub__`,
`__mul__`, `__truediv__`, `__bool__`, `__hash__`, `__len__`, `__iter__`, `__getitem__`,
`get`, `items`, `keys`, `values` and records every call.

**13/13 attacks rendered without crashing and invoked zero caller protocols:**

| Surface | Attack | Result |
| --- | --- | --- |
| C `breakdown` | raising `__bool__` | clean, 0 protocols |
| C `breakdown` | plain instrumented object | clean, 0 protocols |
| C `breakdown` | dict with hostile values | clean, 0 protocols |
| D `value_per_share` | lying `__float__` returning 9999 | clean, 0 protocols |
| D `value_per_share` | raising `__float__` | clean, 0 protocols |
| E optional kwargs | 4 scenario kwargs, each raising | clean, 0 protocols |
| S `scenarios` | hostile mapping | clean, 0 protocols |
| S `scenarios` | entries with hostile `value_per_share` | clean, 0 protocols |
| M `monte_carlo` | hostile object | clean, 0 protocols |
| M `monte_carlo` | hostile `n_simulations` | clean, 0 protocols |

Helper-level type preservation, 16/16 assertions, zero protocol invocations: exact `int`
and `float` pass through with type preserved; `bool`, `inf`, `nan`, `str`, `None`,
`float` subclasses, `int` subclasses and arbitrary objects all fail closed to `None`.

**A-1 (integer count renders without a decimal point).** A real `MonteCarloResult` with
`n_simulations=2000` renders `N=2000`. The string `2000.0` does not appear anywhere in
the report. `_safe_monte_carlo` accepts only the exact dataclass; a plain `dict` and
`None` both yield `None`, so a caller-supplied mapping cannot forge the block.

**A-2 (scenario dollar and percentage derive from one validated value).** A differential
test against the discount-rate scenario block: hostile `value_per_share` of `True`,
`False`, `"100"`, `inf`, `nan` and a raising subclass each add **0** scenario lines,
while a positive control of real floats adds **3**. On the positive control the rendered
dollar and percentage agree with a recomputation from the current price to within
0.003 percentage points:

```
熊市      $50.00   -72.3%   (recomputed -72.3)
基本面    $100.00  -44.6%   (recomputed -44.6)
乐观情景  $200.00  +10.8%   (recomputed +10.8)
```

A boolean or numeric string can therefore not fabricate a target price, and the two
figures on a line cannot disagree because both come from the same `_exact_float_or_none`
result.

**Gate A: PASS** (technical requirement; not independently audited).

---

## Gate B — formal evidence integrity

`is_formal_evidence()` must be a property of execution-time identity, not of mutable
state a caller can set. Attacked directly, 8/8:

| Attack | Result |
| --- | --- |
| Original stamped `DCF` result | formal (control) |
| `copy.copy` | **not** formal |
| `copy.deepcopy` | **not** formal |
| `pickle` round-trip | **not** formal |
| forged `model_name` on a clone | **not** formal |
| hand-built impostor calling the real method | raises `AttributeError` (fail closed) |
| metaclass `__instancecheck__` lie | does not alter real standing |
| `display_only=True` on a SOLVED result with a value | **not** formal |

**B3.1 consensus-weight policy**, verified clause by clause against the production
analyzer through the real identity path (`tests._identity_support.stamped`), 20/20
assertions across 9 clauses: an APPROXIMATE result is formal at weight 0.5; a
`display_only` result is never formal even when SOLVED with a value; the headline median
may include an APPROXIMATE figure while `median_value_high_conf` excludes it; the count
and any low-confidence inclusion are disclosed; low-confidence halving applies only to
APPROXIMATE; thresholds are strict at equality (confidence 0.55 and TV 0.80 do not trip);
and the terminal-value ladder is 0.5 / 0.25 / 0.10 and stacks multiplicatively with the
APPROXIMATE factor (0.5 × 0.5 = 0.25, 0.5 × 0.5 × 0.5 = 0.125).

The weight computation was read directly in `analysis/model_agreement.py` and matches the
documented policy, including that weights are published only for models that survive the
share-basis and comparability gates.

**Gate B: PASS** (technical requirement; not independently audited).

---

## Gate C — mutation harness and test isolation

**C2 / A-F1 (the classifier).** The original defect recorded any non-zero pytest exit as
`CAUGHT`, so a build failure, usage error or empty collection counted as a kill. The
replacement parses JUnit XML and requires the named target to be collected, executed and
failed in its own body. Adversarially tested, 10/10 non-catches correctly rejected:

| Scenario | Verdict |
| --- | --- |
| genuine assertion failure | caught (control) |
| build failure, rc=2, no XML | `TARGET_NODE_NOT_COLLECTED` |
| collection error, rc=2, empty XML | `TARGET_NODE_NOT_COLLECTED` |
| target node absent, rc=1 | `TARGET_NODE_NOT_COLLECTED` |
| target skipped | `TARGET_TEST_NOT_EXECUTED` |
| unexpected pass | `UNEXPECTED_PASS` |
| target errored | `COLLECTION_ERROR` |
| usage error, rc=4 | `TARGET_NODE_NOT_COLLECTED` |
| no tests collected, rc=5 | `TARGET_NODE_NOT_COLLECTED` |
| rc=0 with no XML | `TARGET_NODE_NOT_COLLECTED` |

**Mutation run.** All 18 mutations executed against `a450f89` in a throwaway clone:
**18/18 `CAUGHT_BY_EXPECTED_ASSERTION`**, with 18/18 unmutated controls reporting
`UNEXPECTED_PASS` (i.e. the target passed unmutated). No `BUILD_FAILURE`,
`COLLECTION_ERROR`, `TARGET_NODE_NOT_COLLECTED`, `TARGET_TEST_NOT_EXECUTED` or
`EXECUTION_ERROR` verdict appeared. Source was restored: `git status --porcelain` empty
and HEAD unchanged at `a450f89` afterwards. The two T12-specific mutations are
included — re-coercing `n_simulations` to float and re-reading a boolean
`value_per_share` — and both are caught.

**C4 / test isolation — one residual leak found.** The C-F2 remediation converted nine
modules from import-time `os.environ` mutation to the scoped
`tests._snapshot_support.snapshot_pinned()` context manager, which uses `MonkeyPatch`
and undoes on exit. That claim checks out exactly: the baseline has ten
`os.environ.setdefault(...)` statements across nine files at true module level, and the
merged tree has none. An AST scan of `tests/` finds no remaining module-level
`os.environ[...]` assignment.

However `tests/test_history_concurrency_stability.py:82` still sets the variable directly
inside a module-scoped fixture:

```python
@pytest.fixture(scope="module")
def frozen(module_missing_guard=None):
    import os
    os.environ.setdefault("UVE_FREEZE_CACHE", "1")
    return True
```

This fixture was not among the nine converted, and `setdefault` has no restore. The leak
is real and order-dependent, demonstrated directly:

* with `test_history_concurrency_stability.py` collected before a probe module, the probe
  observes `UVE_FREEZE_CACHE=1`; with the probe run alone it observes `None`;
* a test asserting the default state (`UVE_FREEZE_CACHE is None`) **fails** when run
  after that module and passes when run before it.

The variable is not cosmetic: `YahooFinanceProvider._cache_frozen()` and
`TreasuryYieldProvider._cache_frozen()` both read it, and the treasury provider raises
`FrozenSnapshotMissError` rather than fetching when it is set and the cache is cold. A
later module that expects to be allowed to fetch would therefore fail depending on
collection order. The full suite passes under three randomized seeds today, so this does
not currently break the build, but it is the same defect class C-F2 was raised to close
and the claim "test infrastructure isolation is complete" is **not** accurate.

**Gate C: PASS on the mutation harness (A-F1 genuinely closed); PARTIAL on isolation —
one residual leak survives, of the exact class the finding describes.**

---

## Gate D — golden fingerprints

`tests/test_golden_report.py` passes at `730702d` (3 passed). The composite report
fingerprint is unchanged from the recorded value:

```
5607ca175b469c67dd4234e4b8795216e0a99d5dd3f3cbf7510346854138def8
canonical bytes: 15564
```

The four golden files (`report_fingerprints.json`, `nwc_estimator_fingerprints.json`,
`nwc_sensitivity_fingerprints.json`, `routing_fingerprints.json`) are semantic maps of
per-ticker expected values, not digests; they are unchanged in the merged tree.

**Gate D: PASS** for fingerprint stability. The gate's *process* requirement — a fresh
independent audit of the pushed commit — is **NOT MET**, because no independent auditor
exists in the record.

---

## Gate E — documentation integrity

The three R3.1 fingerprint defects were verified closed in *behaviour*, not merely marked
closed in prose, 6/6:

| Defect | Check | Result |
| --- | --- | --- |
| 1 — opaque object committed by `type + repr` | `_canonical(Opaque())` | `FingerprintError`, refuses |
| 2 — depth truncation collapsed distinct payloads | nesting beyond the limit | `FingerprintError`, fails closed |
| 3 — `float` subclass committed by overridable `repr` | `LyingFloat(1.0)` vs `1.0` | identical canonical form `{'__float__': '1.0'}`; lying `__float__` cannot reach `999.0` |
| — | distinct payloads stay distinct | differ |
| — | reference cycle | `FingerprintError` |

The LOW inventory in `docs/audit/T12_T13_ENTRY_GATE.md` now lists four LOW findings
(C-F2 and R3.1 defects 1–3), correctly retracting the earlier "exactly one" claim and
explaining that the earlier scope omitted R3.1 whose baseline is an ancestor of the
audited commit. All four are genuinely closed except that C-F2's remediation is
incomplete as noted under Gate C — the inventory says "closed" for C-F2, and that
statement is too strong while the residual leak above survives.

The gate document's own sign-off section is honest: it states that Gates A–C and E are
met on the branch, that Gate D1 requires a fresh independent audit, and that the document
"does not sign itself off". It does not overclaim.

**Gate E: PASS on defect closure and inventory completeness; the C-F2 "closed" status is
overstated by one file.**

---

## Verdict

| Gate | Technical requirement | Independently audited |
| --- | --- | --- |
| A — report-input hardening | PASS (13/13 attacks, 0 protocols) | No |
| B — formal evidence integrity | PASS (8/8 attacks, B3.1 20/20) | No |
| C — mutation harness | PASS (18/18 caught, 18/18 controls; classifier 10/10) | No |
| C — test isolation | **PARTIAL** — residual env leak in `test_history_concurrency_stability.py:82` | No |
| D — fingerprints | PASS (`5607ca17…38def8`, 15564 bytes) | No |
| E — documentation | PASS on R3.1 closure and inventory; C-F2 status overstated | No |

**The merged implementation meets the technical substance of Gates A, B, C (mutation
harness), D and E.** Two qualifications must travel with that statement:

1. **Gate C isolation is partial.** One module still leaks `UVE_FREEZE_CACHE`
   process-wide through a module-scoped fixture with no restore. It is the same defect
   class as C-F2 and should be converted to `snapshot_pinned()` before the isolation
   claim is repeated.
2. **Independence is not establishable.** No commit in the lineage was authored or
   committed by anyone other than `openhands <openhands@all-hands.dev>`. The pre-merge
   independent audit that the entry gate requires did not happen before the merge; the
   branch was merged by the repository owner at 2026-12-03T02:38:02Z. Gate D1 therefore
   remains open, and this document does not close it.

## Recommended follow-up

1. Convert the `frozen` fixture in `tests/test_history_concurrency_stability.py` to
   `tests._snapshot_support.snapshot_pinned()` so the leak is scoped and restored.
2. Correct the C-F2 row in the LOW inventory from "closed" to reflect that the
   remediation missed one module, or close the leak and keep "closed".
3. Commission a Gate D1 audit by a party other than the agent that produced the code,
   against `730702d`, before T12 is announced complete.
