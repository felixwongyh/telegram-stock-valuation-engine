# T10 — Mutation Testing of Guards

TEST ID: T10
TEST NAME: Guard mutation (are the safety guards load-bearing?)
TEST DATE: 2026-12-03
GIT COMMIT: 209d7cf (+ this suite)
FILE: `tests/stress/test_t10_mutation.py`

TEST OBJECTIVE:
A guard nothing tests is decoration. Deliberately break each guard in a *copy*
of the repo and require a test to fail (mutant "killed"). A surviving mutant is
a coverage hole.

METHOD:
Each mutant is applied to a temp copy of the repo; the relevant test subset runs
there; the copy is discarded. `test_unmutated_copy_passes_baseline` proves the
copy runs green *before* mutation, so a kill is attributable to the mutation and
not to a broken harness.

## RESULT: 8 passed (7/7 mutants killed + baseline check)

| Mutation | Guard | Killed by |
|---|---|---|
| G1-signflip | Gordon TV must not turn negative terminal FCF positive | T01 |
| G2-spread-floor | WACC-g spread floor (MIN_WACC_TG_SPREAD) | T01 |
| G3-nonfinite-target | non-finite target EV -> DATA_QUALITY_ERROR | T02 |
| G4-nonfinite-outputs | _non_finite_outputs finiteness gate | T02 (added) |
| G5-multiple-roots | multiple-roots demotion in report | T08 |
| G6-out-of-band | out-of-band demotion (KI-02 fix) | T08 |
| G7-nonfinite-residual | non-finite residual -> DATA_ERROR | T08 |

## SELF-REPAIR DURING T10 (my own defect)

First T10 run reported "7 passed" - but the harness was broken: the
`reports/stress_tests/conftest.py` used `pytest_plugins=["tests.conftest"]`,
which raises `Plugin already registered` whenever a run mixes `tests/` and
`reports/` paths. Every "kill" was really a collection error. This is exactly the
false-success the protocol forbids, so I did not trust it.

Fix: moved all stress tests under `tests/stress/` so pytest's normal conftest
discovery applies; deleted the duplicate conftest. Then T10 revealed a *real*
gap - G4 survived (122 passed with the gate gutted). Added four
`_non_finite_outputs` unit tests; G4 now killed.

FALSE SOLVED COUNT: n/a (harness). But the episode is recorded as a
false-PASS that I caught and corrected before claiming success.

REMAINING RISKS:
Mutation set covers the guards exercised by T01/T02/T08. It does not yet mutate
`models/solved_eligibility.py` (ten-clause gate) or WACC clamps - those are T09.

NEXT ACTION: T09 - solved-eligibility gate clause coverage.
