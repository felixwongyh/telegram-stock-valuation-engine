# T23 — Single Final Qualification Contract

Status: implemented (production qualification remediation).

## Why this exists

Before T23, `Solved` was a mathematical statement produced by the reverse-DCF
solver. Several downstream layers treated it as an investment-grade decision:

* `benchmark/report._final_status` trusted `rd_status`, then re-derived a few
  checks (band, residual, convergence).
* `models/base.run()` attached a price-basis gate to the result, but the report
  layer did not consume it as a mandatory qualification.
* Cached/serialized facts from earlier runs could still read as `SOLVED` even
  when the evidence that authorized the solve no longer existed.
* M1–M5 evidence could be absent, malformed or unavailable without changing the
  final status.

That is the false-SOLVED failure mode the project must never publish.

## Contract

`analysis/final_qualification.py` defines the only authoritative final decision:

```python
FINAL_QUALIFICATION_SCHEMA = "t23-final-qualification-v1"
evaluate_final_qualification(facts, *, require_evidence=True,
                             require_price_basis=True) -> FinalQualification
```

`FinalQualification` contains:

* `schema_version`, `solver_status`, `final_status`, `legacy`
* `gates`: `eligibility`, `numerical`, `economic`, `financial`, `evidence`,
  `price_basis`
* `blocking_reasons`
* `diagnostics`: exact gate details and stored-status conflicts

Every gate is a `GateResult(passed, reason_code, detail, evidence)`. Only
`passed is True` is success. Missing, malformed, unverifiable or non-finite
inputs are failures.

## Mandatory gates

| Gate | Evidence required | Failure outcome |
|---|---|---|
| eligibility | serialized ten-clause `solved_eligibility.passed` and every required check `True` | not SOLVED |
| numerical | solver meta present; `converged is True`; `multiple_roots is False`; finite residual ≤ `1e-4`; finite implied CAGR | `NON_CONVERGENT`, `MULTIPLE_ROOTS`, `DATA_ERROR` |
| economic | `economic_validity.passed is True` and no failed checks | `DATA_ERROR` |
| financial | no currency mismatch and financial gate not blocked by economic | `DATA_ERROR` |
| evidence | M1–M5 qualification present, well-formed and `ok` / `QUALIFIED` | `UNQUALIFIED` or `LEGACY_UNQUALIFIED` |
| price_basis | verified per-share price basis | `UNQUALIFIED` (unverifiable), `DATA_ERROR` (blocked) |

`require_evidence` and `require_price_basis` exist for non-report contexts only.
A snapshot or report must never pass `False` to publish SOLVED.

## Final statuses

* `SOLVED` — every mandatory gate passed.
* `UNQUALIFIED` — mathematically solved or economically plausible, but
  mandatory evidence or a verified price basis is unavailable. Never publish
  this as SOLVED.
* `LEGACY_UNQUALIFIED` — a pre-contract cached record that cannot prove the
  current contract. It is requalified where complete fields exist; otherwise it
  stays explicitly legacy.
* `MODEL_NOT_APPLICABLE`, `NO_SOLUTION_MATHEMATICAL`, `DATA_ERROR`,
  `SOLVED_OUTSIDE_ECONOMIC_BAND`, `DATA_QUALITY_WARNING`, `APPROXIMATE`,
  `MULTIPLE_ROOTS`, `NON_CONVERGENT`, `SHARE_BASIS_BLOCKED` — non-solving
  terminal states with their existing meanings.

A stored non-SOLVED final status is never overwritten by a later successful
recomputation. A stored `SOLVED` label cannot override failed gates.

## Wiring

* `models/base.run()` computes `output_qualification`, threads the optional
  `valuation_cutoff`, and attaches `final_qualification` / `final_status` to
  every model result breakdown. `status` remains the solver status.
* `models/router.run_all()` accepts `valuation_cutoff`, `qualification_context`
  and `qualification`.
* `benchmark/collector._finalize_facts()` attaches the authoritative decision to
  every collected fact on every return path, including fetch failures and
  routed-out tickers.
* `benchmark/report._final_status()` delegates to the same engine. The solver
  status is an input, not the decision.
* `reporting/dashboard` renders the final qualification for ReverseDCF rows, so
  the Telegram/user-facing report and the benchmark cannot disagree.

## Evidence semantics

M1–M5 evidence is carried as structured facts. The qualification engine never
infers success from a missing field, and never turns an unavailable evidence
context into SOLVED.

For the current frozen 2026-11-23 snapshot, 15 tickers are mathematically solved
but have no production M1–M5 evidence context. They are `UNQUALIFIED`, not
`SOLVED`. The snapshot is historical and must not be back-filled with evidence
that did not exist at capture time.

## Compatibility

Legacy records are requalified when they contain complete gate inputs. Otherwise
they are `LEGACY_UNQUALIFIED`. No legacy record is promoted merely because it
contains the old `rd_status = "Solved"` string.
