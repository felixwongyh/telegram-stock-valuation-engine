# T12.1.4R3.5.1 — Identity API Hardening and Status-Decision Repair

**Scope:** harden the identity API that R3.5 introduced, and close two defects
found by a targeted bug hunt on the *consumer* side of the boundary. Not a
redesign of Result Integrity; not an expansion of valuation scope.

**Predecessor:** `docs/audit/T12_1_4_R3_5_IDENTITY_ONLY_TYPE_VERIFICATION.md`
(audited PASS at `df6ebb1`).

**Status:** implementation complete, **awaiting a new independent adversarial
audit**. This report does **not** declare a final security PASS.

---

## 1. What R3.5 left open

R3.5 made every *type* decision identity-only. It touched the type policy and
the containers that hold it. It did not touch the **value** decisions that run
on the same payload — in particular, how a result's ``status`` is interpreted.
That gap is the subject of this round.

Two defects were reproduced before any fix was written.

### R-1 — status interpreted by equality (grant direction)

`ValuationResult.is_success()` read:

```python
return self.status in (SolverStatus.SOLVED, SolverStatus.APPROXIMATE)
```

`in` is `==` against each element. When ``status`` is not a `str` subclass,
`SolverStatus.SOLVED == status` returns `NotImplemented` and Python falls back
to the **reflected** `status.__eq__`. A caller-supplied object that merely claims
equality therefore read as a completed calculation — and its `__eq__` ran inside
the security path.

Reproduced: a non-enum object whose `__eq__` returns `True` gave
`is_success() is True` (attacker `__eq__` invoked once). This matters because
`is_formal_evidence()` consults `is_success()` **first**, before the payload type
policy, and every consumer (agreement, dashboard, scenario, sensitivity, Monte
Carlo) branches on it.

This is the *grant* half of the status decision. The *deny* half,
`is_share_basis_blocked`, already used `is`.

### R-2 — one malformed status aborts the whole computation

Once R-1 was fixed, an unapproved status correctly classified as "not a
success" and fell into the analyzer's failure bucket, whose reason text was:

```python
reason = "; ".join(r.notes) if r.notes else r.status.value
```

An arbitrary object has no `.value`. `AttributeError` propagated out of
`analyze()`, so a single substituted status denied service for **every other
model in the basket**. Reproduced with a bare `str` status:
`AttributeError: 'str' object has no attribute 'value'`.

The same shape existed in `reporting/dashboard.py`, whose per-model render loop
read `r.status.value`.

---

## 2. The fix

**Rule added to the boundary contract:**

> A value that crossed the consumer boundary is interpreted by **identity**, and
> described by a **total** (never-raising) function. No equality test and no
> unguarded attribute read on caller-supplied status.

### 2.1 `is_success()` decides by identity

```python
status = self.status
return status is SolverStatus.SOLVED or status is SolverStatus.APPROXIMATE
```

Zero attacker `__eq__` invocations; only the project's own enum members qualify.

### 2.2 `.value` reads replaced by `models.base._status_label()`

One canonical helper, total on hostile input: guarded `getattr` for `value` and
`name`, `type(x) is str` rather than `isinstance` (a hostile object can spoof
`__class__`), and `type(status).__name__` as the last resort. Used by:

* `analysis/model_agreement.py` — failure-bucket reason text.
* `reporting/dashboard.py` — per-model status label.
* `models/base.py` — `ValuationResult.summary()`.

### 2.3 Producer-side comparisons aligned

`models/reverse_dcf.py` (two sites) compared a producer local with `==`. The
local is not caller-supplied, so it was not exploitable; converted to `is` anyway
so the rule has no exceptions and the static guard below can be absolute.

---

## 3. Verification

### 3.1 Full suite

`2319 passed, 7 skipped`. Baseline was 2268 passed; +45 new tests (50 in the
R3.5.1 file minus 5 that existed before this round, plus one formerly-skipped
test that now runs).

### 3.2 New tests are load-bearing

Each fix was reverted in place and the corresponding test re-run:

| Reverted | Result |
| --- | --- |
| `is_success()` → `in (...)` | 3 R-1 tests fail |
| `_status_label` → `r.status.value` | R-2 analyzer test fails with the exact `AttributeError` |
| dashboard label → `r.status.value` | static guard flags `dashboard.py` line 717 |

### 3.3 Static guards (non-vacuous)

Two AST guards pin the rule so it cannot regress:

* `TestNoEqualityStatusDecision` — no `==`, `!=`, `in`, `not in` against a
  `SolverStatus` / `ShareCountBasis` member in the security-relevant modules.
  Reverting `is_success()` to its original `in (...)` form makes it fail with
  `base.py compares an enum member with ==/!=/in at [2004]`.
* `TestNoBlindStatusValueRead` — no `.status.value` in consumer modules.

Both have self-tests that feed synthetic source and assert the expected lines are
flagged, so a guard cannot silently become a no-op.

### 3.4 No over-rejection (positive controls)

18-ticker basket through the real pipeline:

```
tickers=18  results=112  type_violations=0
unintended formal rejections (success but not formal): 0
golden rows identical: True
```

Identical to the R3.5 audit baseline.

### 3.5 Golden artifacts

* `tests/golden/report_fingerprints.json` —
  `09835c38fcc9d87ca5114ed2bbb7fdfb64549b85895dee02fabd5b5fecb44a6a`,
  **byte-identical** to baseline.
* Order-independence: the R3.5 + R3.5.1 suites pass under random ordering,
  three consecutive runs, `106 passed` each time.
* `pyflakes` clean on all changed files.

---

## 4. Residual risk and limits

1. **Still reachable by `object.__setattr__`.** A caller with arbitrary in-process
   code execution can place any status on a result. R-1/R-2 make that status
   *safe to interpret* (no grant, no crash); they do not make it *authorized*.
   Finalization and the payload fingerprint remain the authority for standing.
2. **Producer-only paths left as-is.** `analysis/expectation.py` reads
   `result.status.value` on a result it built itself via the gated `run()`; it is
   not caller-supplied, so it is out of scope here. If that result ever becomes
   caller-supplied, it must move to `_status_label`.
3. **Module-global rebinding and code-execution paths** are unchanged from R3.5
   and remain out of scope for the same reason.
4. **Display strings are not sanitized.** `_status_label` guarantees a `str` and
   never raises; it does not guarantee the text is meaningful. A forged status
   may render as its class name in a report. That is a cosmetic outcome, not an
   authorization one.

## 5. What an independent audit should try to break

1. A status object that raises from `__eq__`, `__ne__`, `__hash__`, `__getattr__`,
   or `__class__`, through `is_success()`, `summary()`, `analyze()` and the
   dashboard.
2. A status object that returns `True` from `__eq__` for **every** operand,
   including `SolverStatus.SOLVED`, and confirm it never reads as success.
3. `ShareCountBasis` and `RiskSeverity` members reached by the same pattern in
   code paths this round did not convert.
4. A malformed status combined with otherwise-valid payload, checking whether it
   can influence weights, the median, or the formal-evidence verdict.
5. Positive controls: every genuine `SolverStatus` member classified as before.

## 6. Files changed

* `models/base.py` — `is_success()` identity test; `_status_label()` helper;
  `summary()` uses it.
* `analysis/model_agreement.py` — identity status comparisons; defensive reason
  text.
* `reporting/dashboard.py` — defensive status label in the render loop.
* `models/reverse_dcf.py` — two producer-side comparisons to `is`.
* `tests/test_t12_1_4_r3_5_1_identity_api.py` — R-1/R-2 regression tests and two
  static guards.
* `docs/audit/T12_1_4_R3_5_1_IDENTITY_API_HARDENING.md` — this report.
