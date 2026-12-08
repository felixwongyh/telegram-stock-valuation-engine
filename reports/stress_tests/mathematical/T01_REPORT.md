# T01 — Mathematical Correctness

TEST ID: T01
TEST NAME: Forward-DCF math vs independent oracle
TEST DATE: 2026-12-03
GIT COMMIT: 17d8fe7 (+ uncommitted test file)
ENVIRONMENT: Python 3.13.15; pytest 9.2.0; numpy 2.5.5; scipy 1.18.1
FILE: `reports/stress_tests/mathematical/test_t01_math_correctness.py`

TEST OBJECTIVE:
Prove the forward DCF's numbers are right *without* using the production code as
its own oracle. If forward DCF is wrong, reverse DCF inverts a wrong function.

METHOD (independence):
- Constant-growth EV re-derived as a **closed-form geometric series** + single
  Gordon term, 5 parameter sets, `rel=1e-12`.
- DCF declining-path EV reconstructed from first principles (own FCFF/PV loop
  over `dcf_growth_path`/`dcf_margin_path`), compared to
  `project_enterprise_value_shaped` (which rebuilds revenue via
  `(1+eff_cagr)^t·shape[t]`) — `rel=1e-10`.
- Zero-growth/zero-NWC case checked against a hand annuity.
- Gordon TV: negative/zero FCF suppressed (never sign-flipped), `WACC≤g` floored
  at `MIN_WACC_TG_SPREAD`, normal case = textbook `FCF·(1+g)/(W−g)`.
- Monotonicity: EV strictly decreasing in WACC, increasing in accretive growth.
- WACC/CAPM textbook identities; EV→equity→per-share bridge arithmetic.

EXPECTED: all pass.
ACTUAL: `19 passed`.

PASS / FAIL: PASS

BUGS DISCOVERED: none in product code. One **test-authoring** error (mine): the
shaped-parity test initially called `project_enterprise_value_shaped` with
`(base_growth, base_margin)` instead of the `(eff_cagr, shape_rev, m_off,
om_center)` contract from `dcf_projection_shape`; produced a 6372 vs 4532
mismatch. Fixed the test, not the product.

FALSE SOLVED COUNT: n/a (no solver here)
FALSE UNSOLVED COUNT: n/a
EVIDENCE QUALITY: n/a

REMAINING RISKS / SCOPE LIMIT:
T01 proves the implementation matches the *documented formula*. It does not prove
the formula is economically correct (e.g. NWC sign convention, capex always
subtracted). That is a modelling judgement, out of scope for a math check.

NEXT ACTION: T02 — reverse-DCF correctness (forward/backward consistency, root
uniqueness, band verdicts).
