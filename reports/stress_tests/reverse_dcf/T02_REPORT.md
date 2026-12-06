# T02 — Reverse-Valuation Correctness

TEST ID: T02
TEST NAME: Inverse-problem correctness (round-trip, roots, taxonomy, guards)
TEST DATE: 2026-12-03
GIT COMMIT: 376df80 (+ uncommitted test file)
ENVIRONMENT: Python 3.13.15; pytest 9.2.0; scipy 1.18.1
FILE: `reports/stress_tests/reverse_dcf/test_t02_reverse_correctness.py`

TEST OBJECTIVE:
Prove the reverse solver recovers the growth that generates a given EV, refuses
honestly when it cannot, and never fabricates a root.

METHOD:
- **Round-trip on a real monotone surface** (MSFT, frozen 20261123): for
  `g* ∈ {-5%, 0, 5%, 12%, 25%}`, set target = `_project_ev(g*)` and require the
  solver to return `g*` (`abs=1e-5`) with status SOLVED, plus a residual check
  against `price_residual_tol`.
- **Boundary roots**: target exactly at an endpoint EV → SOLVED with
  `root_at_bound=True`.
- **No-root taxonomy**: above-ceiling → `SEARCH_DOMAIN_INSUFFICIENT`;
  below-floor; decreasing surface → `ev_decreasing_in_growth`; and a unit test
  proving all four `_classify_no_root` outcomes are reachable & distinct.
- **Multiple roots**: convex EV curve crossing the target twice must yield ≥2
  roots from `_scan_roots`.
- **Non-finite guards**: NaN/±inf/None/"x" target, and non-finite WACC/TG →
  `DATA_QUALITY_ERROR`, never SOLVED.

EXPECTED: all pass.
ACTUAL: `21 passed`.

PASS / FAIL: PASS

BUGS DISCOVERED: none in product code. Test-harness note: MSFT has no
`msft_profile` fixture, so the profile is built with `BusinessClassifier()` in
test — same construction `tests/conftest.py` uses for AAPL/XOM.

FALSE SOLVED COUNT: 0 (no case produced SOLVED for a non-root target; all
no-root targets returned None + a non-SOLVED status).
FALSE UNSOLVED COUNT: 0 on the monotone round-trip (all 5 recovered exactly).
EVIDENCE QUALITY: n/a

REMAINING RISKS:
Round-trip is proven only on MSFT (monotone). Decreasing/non-monotone surfaces
are proven via the synthetic polynomial harness, not real tickers. Real
decreasing-surface behaviour is covered next in T08 against the 50-ticker set.

NEXT ACTION: T08 — false-SOLVED adversarial stress.
