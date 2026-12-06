# T16 Phase 8 — Release Qualification Decision

AUDIT DATE: 2026-12-03
BASE COMMIT: `76f079c`
BRANCH: `agent/reverse-dcf-stress-test` (main untouched at `730702d`)

## Decision

# PARTIALLY VERIFIED

Not VERIFIED, not FAILED, not BLOCKED.

## What is verified (and I checked it myself, not from the summary)

| Claim | Status | How I checked |
|---|---|---|
| 2,662 pass / 25 skip / 0 fail | **VERIFIED** | JUnit XML parse of the full suite, independent of the summary line |
| 182 stress tests, 13 suites | **VERIFIED** | collected count |
| 17/17 mutants killed | **VERIFIED** | re-ran T10 myself: 18 passed = 17 + baseline |
| 0 false-SOLVED on frozen universe | **VERIFIED** | independent allowlist oracle, 49/49 agreement |
| 0 unpushed commits | **VERIFIED** | `rev-list` 0/0, remote == local |
| KI-02/03/04 fixed | **VERIFIED** | drove the real code paths |
| 25 skips are legitimate | **VERIFIED** | categorised each; zero in stress suites |

The engineering work is real. The numbers are honest. Nothing was overstated.

## Why not VERIFIED

Two HIGH-severity fail-open paths can produce a wrong SOLVED, and one of them
(T16-01) sits in the exact function whose job is to decide SOLVED:

- **T16-01** — `_final_status` default-allows SOLVED. A `NO_ROOT_IN_EXPANDED_RANGE`
  verdict, an unknown verdict, or a NaN/Inf CAGR all report SOLVED. It is latent
  today only because three other layers happen to mask it.
- **T16-03** — no currency guard. A single currency field change turns OUTSIDE into
  SOLVED.

Under the governing principle — *宁可少一只 Solved，也不能多一只错误的 Solved* —
a fail-open status function is disqualifying **even when latent**, because the
entire point of the protocol is that latent becomes live silently. The audit found
no wrong SOLVED in today's data, but it also proved the code would produce one
under conditions that are one data change away.

## Why not FAILED

- No false SOLVED exists in the actual 49-ticker output.
- Every load-bearing guard that is exercised (29 mutants) is genuinely tested.
- The defects are in *unreached* paths and in *environment/reproducibility*, not in
  the produced valuations.

## Why not BLOCKED

The defects are fixable with small, local changes (allowlist inversion in
`_final_status`, a currency-equality check, a staleness limit, a coverage gate).
Nothing requires new data, new infrastructure, or an unavailable dependency.

## Merge recommendation

**Do not merge to `main` as-is.**

Minimum changes to reach VERIFIED, in priority order:

1. **T16-01** — invert `_final_status` to an allowlist. This alone closes the
   false-SOLVED class and is a ~10-line change. Flip the 5 strict xfails to passing.
2. **T16-03** — reject when `ttm.currency != market.currency` (or convert). Flip
   the currency xfail.
3. **T16-05** — make eligibility clause 10 require a *solving* verdict, so the gate
   is the backstop it claims.
4. **KI-06** — make `run_benchmark.py` path-independent; this activates the five
   skipped whole-run tests and surfaces KI-05 automatically.
5. **KI-05** — restore the AMD snapshot from `.agent_tmp/cache_backup` or the
   committed shadow snapshot, so coverage is a true 50/50.
6. **T16-02/T16-04/T16-06** — make the freeze fail closed and enforce a data
   freshness limit; ship or document snapshot restoration.

Items 1–3 are the correctness-critical ones. Items 4–6 are reproducibility and
coverage; they matter because without them the "green suite" is not portable.

## Confidence

High on every measured claim (all re-derived independently). The decision rests on
latent-but-proven fail-open behaviour, not on speculation: each HIGH item has a
reproduction that flips a verdict to SOLVED.
