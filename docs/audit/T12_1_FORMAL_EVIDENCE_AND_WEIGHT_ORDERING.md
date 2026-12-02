# T12.1 — Formal Evidence API & Model Weight Ordering Hardening

Scope: close the two bounded maintenance risks recorded by the T12R
independent adversarial audit. **No expansion into T13 or peer-data
integration.**

Baseline: branch `fix/t12-1-formal-eligibility-and-weight-ordering`, commit
`69465f9` plus the seven uncommitted T12 files (SHA-256 verified on import).

---

## 1. The two risks as recorded by T12R

| # | Risk | Consequence if triggered |
|---|------|--------------------------|
| R1 | `ValuationResult.is_success()` returns True for `APPROXIMATE` | A consumer testing only status publishes a diagnostic figure as a formal target. The defence lived in two ad-hoc `breakdown["display_only"]` checks, one per consumer. |
| R2 | `model_weights` assigned **before** the comparability gate | A model excluded from the median keeps a published weight. Demonstrated: `{"DCF": 1.0, "SOTP": 1.0}` with `n_solved == 1`. |

Both were reproduced before any edit. R2 was reproduced against three
independent exclusion dimensions (peer validity, currency, data quality) and
against the IQR outlier filter.

---

## 2. R1 — a distinct formal-valuation eligibility API

`models/base.py` gains `ValuationResult.is_formal_evidence()`. `is_success()`
keeps its meaning exactly (SOLVED or APPROXIMATE — "was a number produced?")
and is now documented as a *calculation completion* test, not an eligibility
test.

The new method answers the other question: *does this number have formal
standing?* It is false unless every one of the following holds:

1. `status` is a completion state (`is_success()`);
2. the result does not declare `display_only=True`;
3. if the result declares `formal_evidence`, that value is `True`;
4. if the result carries a `segment_provenance` assessment, that assessment
   reports `all_formally_eligible is True`.

Condition 4 is what makes the verdict non-forgeable at the flag level. The
provenance assessment is produced by
`analysis.segment_provenance.assess_segment_set` from the underlying evidence,
so it is not a value the caller controls. This matters because conditions 2–3
alone can be defeated by rewriting *both* booleans at once:

```
display_only -> False          is_formal_evidence=False   (blocked by 3)
formal_evidence -> True        is_formal_evidence=False   (blocked by 2)
both permissive                is_formal_evidence=False   (blocked by 4)
delete both keys               is_formal_evidence=False   (blocked by 4)
status -> SOLVED               is_formal_evidence=False   (blocked by 2)
```

Residual bypass, stated plainly: a caller who rewrites the provenance record
itself (`all_formally_eligible=True`) or deletes it can still force `True`.
That is deliberate and out of scope — the provenance record is the *evidence*
channel, and rewriting evidence is a different (and much larger) threat than
rewriting a convenience flag. It is recorded in §5.

### Consumers switched to the canonical API

| File | Before | After |
|------|--------|-------|
| `analysis/model_agreement.py` | `breakdown.get("display_only") is True` | `not r.is_formal_evidence()` |
| `reporting/dashboard.py` | `bool(breakdown.get("display_only"))` | `not r.is_formal_evidence()` |

The dashboard change is behaviour-preserving for every model that exists
today: only SOTP sets a top-level `display_only`, and it sets it in exactly the
cases where `formal_evidence` is also False. The nested `display_only` key
inside `reverse_dcf`'s `solver_input_dependencies` is a different dictionary and
is untouched.

---

## 3. R2 — weights built from the surviving set

The candidate loop no longer writes the published map. It writes
`candidate_weights[name] = w`, and the published `weights` is derived *after*
every exclusion has been applied:

```python
weights = {k: candidate_weights[k] for k in solved_filtered if k in candidate_weights}
```

`solved_filtered` is the exact pool the median and the weighted median are
computed from, so the derivation sits downstream of all four exclusion
mechanisms:

1. share-basis gate (`_incomp_names`),
2. valuation comparability gate (`_comp_names`),
3. IQR outlier filter (`removed_outliers`),
4. display-only / non-formal exclusion (never enters `solved`).

The invariant is therefore structural rather than corrective: a model absent
from the statistics pool has no weight *by construction*, not because a later
statement deleted it. A weight the reader can see always belongs to a model
that shaped the estimate.

### Verified behaviour

| Scenario | Excluded from median | `model_weights` |
|----------|---------------------|-----------------|
| `peer_valid=False` SOTP | yes | `{"DCF": 1.0}` |
| EUR-denominated model vs USD reference | yes | `{"DCF": 1.0}` |
| annual-period model vs TTM reference | yes | `{"DCF": 1.0}` |
| quality score 10 | yes | `{"DCF": 1.0}` |
| IQR outlier at 500 vs cluster ~101 | yes | 4 survivors only |
| all eight exclusion kinds at once | 4 of 8 | 4 survivors only |
| everything excluded | all | `{}`, `median=None`, no crash |

---

## 4. Tests added

`tests/test_t12_1_formal_evidence_and_weight_ordering.py` — 11 tests:

1. APPROXIMATE diagnostic separates `is_success` from `is_formal_evidence`
   (on a real external-SOTP fixture).
2. Genuine SOLVED **and** non-display-only APPROXIMATE remain formal — the API
   is not a blanket refusal.
3. A display-only SOTP cannot become formal by rewriting flags (4 forgery
   attempts, all rejected).
4. External unverified multiple stays out of the median and the weight map.
5. Comparability rejection precedes weight construction.
6. No excluded model remains in `model_weights`, across four dimensions.
7. Median, consensus and `n_solved` use the same surviving set.
7b. An IQR outlier is not published with a weight, and the weighted median
   agrees with the plain median.
8. Every non-SOTP model in the real router output keeps its formal standing
   (no silent demotion).
9. Repeated analysis retains no stale weight, including when the same analyzer
   instance is reused with a clean input.
10. Twelve randomized input orderings produce an identical outcome.

---

## 5. Residual risks (explicitly out of scope)

* **Provenance-record forgery.** `is_formal_evidence()` trusts
  `breakdown["segment_provenance"]` as the evidence channel. A caller who
  rewrites that record can force eligibility. Defending it requires re-deriving
  provenance inside the accessor (holding segment objects), which is a T13-class
  change.
* **No production deserializer.** A repository-wide search found no code path
  that constructs a `ValuationResult` from JSON or a dict, so no persisted
  `display_only` / `formal_evidence` value can enter the process. The cache
  loaders in `analysis/segment_provenance.py` read `SourceVerification`
  records, whose `segment_associated` is always `False`, so they cannot grant
  eligibility either. If a deserializer is ever added, it must recompute the
  formal verdict rather than trust the stored booleans.
* **`peer_valid` remains a declared field.** A model that declares
  `peer_valid=True` without independent peer evidence is still caught by the
  *provenance* condition for SOTP, but a hypothetical future model could lie
  here. Unchanged from T12.

---

## 6. Regression

Canonical command: `pytest tests/ -q`.

| Run | Result |
|-----|--------|
| Baseline (before any T12.1 edit) | 1873 passed, 7 skipped |
| After R1 + R2 | 1873 passed, 7 skipped |
| After R1 + R2 + IQR derivation | 1884 passed, 7 skipped |
| Shuffled file order, seed 20260101 | 1884 passed, 7 skipped |
| Shuffled file order, seed 424242 | 1884 passed, 7 skipped |
| Shuffled file order, seed 7 | 1884 passed, 7 skipped |
| Shuffled file order, seed 90210 | 1884 passed, 7 skipped |

Delta is exactly the 11 new tests. The seven skips are unchanged
environmental/data-absence skips (AMD snapshot, benchmark facts, determinism
facts, growth criterion), unrelated to this work.

Snapshot drift: `git diff 69465f9 -- tests/golden tests/fixtures` is empty. No
golden fingerprint was regenerated.

Assertion integrity: zero assertions removed from any existing test file; the
six T12 test files carried into this worktree are byte-identical to their
Phase 0 hashes.

Note: bare `pytest -q` collects one extra file, `scripts/test_phase1_refactoring.py`,
which errors on a missing `ticker` fixture. That is pre-existing and outside
`tests/`; the baseline measurement uses `tests/` only.
