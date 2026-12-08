# T16 Phase 4 — Independent Mutation Audit

AUDIT DATE: 2026-12-03
BASE COMMIT: `87488c9`

## 1. Original harness (T10) — independently re-run

`tests/stress/test_t10_mutation.py`: **18 passed** = 17 mutants (G1–G17) + 1
unmutated-baseline guard. Every mutant was killed by a genuine assertion failure.
The 17/17 claim is **independently confirmed**, not taken on trust.

The T10 kill criterion is sound: it parses the pytest summary and requires
`N failed` with no `error`, so a collection error cannot masquerade as a kill. It
also runs an unmutated copy first, so a broken copy cannot make all mutants look
killed.

## 2. Independent harness (new) — 13 mutants, 12 new guards

The T10 mutants were written by the implementer against the implementer's own
tests. `tests/audit/test_t16_mutation_audit.py` adds 13 mutants aimed at guards
T10 did not touch, and runs them against the **auditor's** adversarial suite.
Result: **13 passed** (12 mutants + baseline).

The kill criterion here is stricter than T10's: a mutant counts as killed only if
the *intended* suite fails with a genuine `FAILED` line and no `error`. A failure
in an unrelated suite does not count.

| Mutant | Guard broken | Killed by |
|---|---|---|
| A1-report-allowlist | `_final_status` changed from blacklist to allowlist | adversarial oracle |
| A2-convergence-unrecorded | trust a solver that never recorded convergence | adversarial oracle |
| A3-wacc-clamp-direction | WACC clamp bounds inverted | KI-03 clamp test |
| A4-clamp-disclosure | `wacc_clamped` always False | KI-03 clamp test |
| A5-routing-bypass | run every model regardless of applicability | adversarial oracle |
| A6-evidence-dropped | FCF warning evidence never reaches report | KI-04 evidence test |
| A7-verdict-dropped | growth-band verdict dropped in collector | adversarial oracle |
| A8-convergence-dropped | solver_meta dropped in collector | adversarial oracle |
| A9-eligibility-recompute | eligibility skips independent recompute | T09 eligibility |
| A10-multiple-roots | multiple-roots demotion removed | adversarial oracle |
| A11-nonfinite-residual | non-finite residual accepted | adversarial oracle |
| A12-serialization-loss | `final_status` dropped from JSON | report-status tests |

## 3. Mutants that initially survived — and what that proved

The first run killed 10/12; **A3 and A4 survived.** Both were gaps in *my own*
audit tests, not in the product:

- **A4:** my clamp test looped over tickers whose `rd_wacc_clamped` was truthy. A
  mutant that sets the flag to False makes the loop body run zero times, so the
  test passed vacuously. This is the exact failure mode the protocol targets.
  Fixed by pinning `KNOWN_CLAMPED = {NEE, DUK, SO}` and asserting those are still
  detected.
- **A3:** I never asserted the clamp *bounds*, only that raw != used. A bounds
  inversion kept raw != used and survived. Fixed by asserting the clamped value
  lands on `min_wacc`/`max_wacc` with the raw value on the correct side.

Both fixes are in `tests/audit/test_t16_ki_audit.py`. After them, 13/13 killed.

This is the most important result of the phase: an independent mutant found a
vacuous test in the audit suite itself. It is recorded rather than quietly fixed,
because "the tests were never actually checking this" is precisely the class of
problem under audit.

## 4. Totals

| Harness | Mutants | Killed | Survived | Collection errors |
|---|---|---|---|---|
| T10 (original, re-run) | 17 | 17 | 0 | 0 |
| T16 audit (new) | 12 | 12 | 0 | 0 |
| **total** | **29** | **29** | **0** | **0** |

Every load-bearing guard touched by these 29 mutants is exercised by at least one
test that fails when the guard is removed. A surviving mutant means a decorative
guard; none survived.
