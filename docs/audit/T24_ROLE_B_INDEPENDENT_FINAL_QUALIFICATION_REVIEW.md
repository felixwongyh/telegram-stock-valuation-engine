# T24 — ROLE B INDEPENDENT FINAL QUALIFICATION REVIEW

Status: **REJECT — MATERIAL FALSE-SOLVED AND QUALIFICATION-BOUNDARY DEFECTS REMAIN**

Audit date: 2026-12-12 (environment clock)  
Auditor: Role B, independent adversarial production-qualification auditor  
Scope: T23 Final Qualification Engine, its production call graph, cached/serialized
records, M1–M5 evidence integration, price basis, and the 50-stock campaign.

Governing principle: **宁可少一只 Solved，也不能多一只错误的 Solved。**

> This audit did not modify production source, tests, configuration, caches,
> baselines, or previous audit reports. The only write is this new report.
> No commit, push, PR, rebase, reset, or M5 work was performed.

---

## A. Executive verdict

**REJECT — BLOCKERS FOUND.**

T23 fixes the exact T22 report-layer bypass: replaying the T19 cached facts now
yields **0 SOLVED**, and GE/NKE are `DATA_ERROR` through the report, direct model
and collector paths. That part is independently reproduced.

However, T23 is **not** a sound single authoritative qualification boundary:

1. `models/base.py::run()` **pops** `qualification_context` and does **not**
   forward it to `ReverseDCFModel.calculate()`. The model therefore solves
   without the value-binding gate, then `attach_result_final_qualification()`
   attaches the same context as evidence. With a valid context and a mismatched
   share count I reproduced `calculate()` refusing and `run()` returning
   **final `SOLVED`**. This is a false-SOLVED path on a supported production
   entry point.
2. `analysis/final_qualification.py` **trusts serialized gate booleans**. A facts
   row containing `rd_economic_validity={"passed": True}` plus
   `rd_base_fcf=-1`, `relative_gap=99`, and a complete set of forged gate flags
   returns **`SOLVED`**. This is a cached/serialized false-SOLVED path.
3. The final decision is not bound to the underlying price, shares, revenue or
   valuation cutoff. Mutating any of those in a qualified record leaves
   **`SOLVED`** unchanged. A cached qualification can be reused against another
   snapshot.
4. No production caller builds M1–M5 evidence context. `benchmark/run_benchmark.py`
   and `telegram_bot/telegram_bot.py` never pass one; the collector accepts one
   but nothing constructs it. Consequently the current production system cannot
   produce a genuine qualified `SOLVED` at all.
5. `analysis/expectation.py` publishes implied growth/margin/WACC from a
   `ReverseDCFModel.run()` result even when that result's final status is
   `UNQUALIFIED`. It never consults `breakdown["final_status"]`.

The current system therefore **cannot** satisfy the T24 question:

> Can the current system produce a genuinely qualified SOLVED through every
> supported production path, while preventing cached, serialized, legacy, and
> evidence-deficient records from bypassing qualification?

**Answer: No.** It can produce a false `SOLVED` through `run()` with context and
through forged serialized gates, and it can produce no genuine production
`SOLVED` because no production evidence context is wired.

---

## B. Baseline and repository integrity

| Item | Value |
|---|---|
| Repository | `felixwongyh/telegram-stock-valuation-engine` |
| Branch | `agent/t18-a03-m5-phase1a-fix2` |
| HEAD | `0ffbb734cab70e0a1365a4e651bc723244e5fbff` |
| Local `main` | `730702d772c56c3ec1150dce4a79f58e9afcb76d` |
| `origin/main` | `b326a5587887b75165acf4f3c4285e44d8178c03` |
| Working tree | **DIRTY** — T23 implementation is uncommitted |
| Audited object | current working tree, not HEAD |
| T23 design | `docs/design/T23_FINAL_QUALIFICATION.md` |
| T23 remediation report | `docs/audit/T23_QUALIFICATION_REMEDIATION.md` |
| T22 audit | `docs/audit/T22_INDEPENDENT_PRODUCTION_VALIDATION.md` |
| T19 artifact | `docs/audit/T19_50_STOCK_TRIAL/raw_facts.json` |

Production source SHA256 at audit time:

```text
analysis/final_qualification.py   91db442852990dac1b67be14dc2c48f19151d7d78a09593dd105d718e3e65090
models/base.py                    9c1a3df424f8794f6fd2b9c82e31724d10ba50855703d944613d8941f2c1126c
models/reverse_dcf.py             fc4757bbe4a5662f314a0e28f0a87fc7f108d75bd4d7a1de81ff947fe64cb5ad
benchmark/collector.py            9f818aad3f22fd2bb2dda53c47b9077b06dcf54bd3565d8d6d29001b1130b9cb
benchmark/report.py               9f2dd91938dd52276c7047c4d17038ad93170a4557852c9ec7bd95b86f92c135
reporting/dashboard.py            9061c5055dd38b7be0cba87d64024df2169e30afe6a4c82bd42b47dd521727c9
analysis/expectation.py           61d920553f290065e540c219112471e01e3d223c9fba6a4b7f2a8d0c09ba4f32
tests/test_t23_final_qualification.py  4170f17622b034fb5ff39d00fec2391e52563701a0be3aa787c0a0e8c50030b9
```

Audit independence:

- I did not rely on the T23 completion report as proof.
- I read the actual source and executed independent reproductions.
- I did not modify any source, test, baseline, cache or prior audit artifact.
- The working tree was already dirty before this audit; the T23 engine is not in
  HEAD.

---

## C. FinalQualification architecture review

### C.1 What is genuinely implemented

`analysis/final_qualification.py` defines one `FinalQualification` dataclass and
one `evaluate_final_qualification()` function. It is called by:

- `benchmark/report.py::_final_status()` / `build_entry()`;
- `models/base.py::run()` for `ReverseDCF` results;
- `benchmark/collector.py::_finalize_facts()`.

The gate set is present: `eligibility`, `numerical`, `economic`, `financial`,
`evidence`, `price_basis`. `FinalQualification.as_dict()` serializes gate
results, blockers and diagnostics. `stored` non-SOLVED statuses block a later
successful recomputation.

### C.2 What is not authoritative

It is **not** the single decision point for every production path:

- `ReverseDCFModel.calculate()` can return `Solved` with no final qualification.
- `analysis/expectation.py` uses `run()` but ignores its `final_status`.
- `reporting/dashboard.py` reads a pre-existing `final_qualification` dict and
  does not re-evaluate it.
- `analysis/sensitivity.py` and `analysis/scenario.py` call model
  `calculate()` directly for DCF/other paths; no final qualification exists
  there.
- Cached/serialized gate booleans are trusted, so the engine is not a recompute
  boundary for those inputs.

### C.3 Gate precedence table

The actual precedence in `evaluate_final_qualification()` is:

| Order | Condition | Final status | Source |
|---:|---|---|---|
| 1 | `fetch_error` | `DATA_ERROR` | `analysis/final_qualification.py:529-531` |
| 2 | `rd_routed_out` or solver `Model Not Applicable (Eligibility)` | `MODEL_NOT_APPLICABLE` | `:532-535` |
| 3 | `rd_status is None` | `DATA_ERROR` | `:536-538` |
| 4 | `currency_mismatch` non-empty | `DATA_ERROR` | `:539-541` |
| 5 | `No Solution In Range` | `NO_SOLUTION_MATHEMATICAL` | `:542-544` |
| 6 | `Multiple Roots In Range` | `MULTIPLE_ROOTS` | `:545-547` |
| 7 | non-monotonic / flat objective | `NON_CONVERGENT` | `:548-550` |
| 8 | `Approximate` | `APPROXIMATE` | `:551-553` |
| 9 | `Share Basis Unverified` / `Price Basis Unverified` | `SHARE_BASIS_BLOCKED` | `:554-556` |
| 10 | `Data Inconsistent`, `Data Quality Error`, `Insufficient Data`, `Infeasible` | `DATA_ERROR` | `:557-559` |
| 11 | `Solved`, band outside base/extreme | `SOLVED_OUTSIDE_ECONOMIC_BAND` | `:560-566` |
| 12 | `Solved`, band `DATA_QUALITY_WARNING` | `DATA_QUALITY_WARNING` | `:567-569` |
| 13 | `Solved`, band not in solving bands | `DATA_ERROR` | `:570-572` |
| 14 | `Solved`, price gate reason `PRICE_BASIS_BLOCKED` | `DATA_ERROR` | `:573-575` |
| 15 | `Solved`, economic gate fails | `DATA_ERROR` | `:576-578` |
| 16 | `Solved`, financial gate fails | `DATA_ERROR` | `:579-581` |
| 17 | `Solved`, numerical gate fails | `LEGACY_UNQUALIFIED` / `MULTIPLE_ROOTS` / `NON_CONVERGENT` / `DATA_ERROR` | `:582-602` |
| 18 | `Solved`, evidence gate fails | `LEGACY_UNQUALIFIED` if legacy, else `UNQUALIFIED` | `:603-609` |
| 19 | `Solved`, price gate fails | `LEGACY_UNQUALIFIED` if legacy, else `UNQUALIFIED` | `:610-616` |
| 20 | `Solved`, legacy schema | `LEGACY_UNQUALIFIED` | `:617-619` |
| 21 | `Solved`, all gates pass | `SOLVED` | `:620-621` |
| 22 | unknown solver status | `DATA_ERROR` | `:622-624` |
| 23 | malformed stored qualification | `UNQUALIFIED` only if currently SOLVED | `:626-629` |
| 24 | stored non-SOLVED status | restores stored status | `:630-635` |
| 25 | stored SOLVED vs non-solved | keeps non-solved + conflict | `:636-637` |
| 26 | stored status mismatch | keeps computed status + mismatch | `:638-639` |

### C.4 Gate semantics findings

| Check | Result | Evidence |
|---|---|---|
| All mandatory gates execute for a `Solved` row | **PARTIAL** | Engine executes them, but `economic`/`numerical` may be satisfied by serialized booleans; `financial` ignores `rd_financial_qualification` |
| Gate ordering correct | **PARTIAL** | `DATA_QUALITY_WARNING` band precedes economic/financial/numerical checks; a failed economic gate can be reported as a warning |
| Blocking failures cannot be overwritten | **PARTIAL** | Stored non-SOLVED blocks; stored SOLVED does not prove gates; forged gate booleans pass |
| Unknown solver statuses fail closed | **PASS** | `UNKNOWN_SOLVER_STATUS` → `DATA_ERROR` |
| Unknown stored final status | **FAIL** | stored `"BANANA"` becomes final `"BANANA"` |
| Missing qualification fields cannot imply success | **FAIL** | `rd_economic_validity` absent is requalified from `rd_base_fcf`/gap; serialized true values are trusted |
| Malformed objects cannot imply success | **PARTIAL** | non-mapping evidence fails; non-mapping economic falls back to raw fields; `rd_financial_qualification` ignored |
| Conflicting solver/final statuses cannot produce SOLVED | **PASS** | `STORED_FINAL_STATUS_CONFLICT`; final remains non-SOLVED |
| Exceptions cannot bypass qualification | **PARTIAL** | `collector` catches; `run` catches attach; `evaluate_final_qualification` itself does not wrap every gate; `build_report` can propagate |
| Partial results cannot become qualified | **FAIL** | `rd_economic_validity`/`rd_solved_eligibility` may be omitted or forged; `rd_financial_qualification` omitted |
| Legacy records cannot regain SOLVED by old status | **PASS** | schema missing → `LEGACY_UNQUALIFIED` |
| `SHARE_BASIS_BLOCKED` consistency | **PASS for engine branch** | `Share Basis Unverified` and `Price Basis Unverified` → `SHARE_BASIS_BLOCKED`; not overwritten by `Solved` |

---

## D. Production call-graph coverage matrix

| Path | Final engine executes? | Evidence context available? | Final preserved? | Can another layer overwrite? | Observed result |
|---|---|---|---|---|---|
| `ReverseDCFModel.calculate()` | **No** | Only if direct caller supplies; no final attach | No | Caller can treat `status=Solved` as final | Direct `Solved` with no final qualification |
| `ReverseDCFModel.run()` | **Yes** | Context accepted but **popped, not forwarded** to `calculate` | Yes, attached | Final can be `SOLVED` on mismatched context | **False SOLVED reproduced** |
| `ModelRouter.run_all()` | Yes via `run()` | Forwards context to `run()`, which drops it | Yes | Same false path | **False SOLVED reproducible** |
| Telegram `ValuationPipeline` | Yes via `run()` | **No context built** | Yes | No context → unqualified | No genuine production SOLVED |
| `benchmark.collector.collect()` | Yes via `_finalize_facts()` | Parameters exist; **no builder** | Yes | `run()` drops context if supplied | Current 15 unqualified |
| `benchmark.run_benchmark.py` | Yes via `collect()` | **No context passed** | Yes | No context | All evidence missing |
| `benchmark.report.build_report()` | Yes | Reads serialized gates | Yes | Trusts forged/mutated gates | **False SOLVED reproducible** |
| `reporting.dashboard` | Reads `final_qualification` only | No re-evaluation | Displays cached value | A forged breakdown prints `SOLVED` | **No revalidation** |
| `analysis.expectation.implied_expectations()` | Yes via `run()` | No context | **Ignores final status** | Publishes implied values from `UNQUALIFIED` | **Bypass reproduced** |
| `analysis.sensitivity` / `analysis.scenario` | No for DCF paths | No | No | DCF `status` remains solver status | Out of T23 scope but no final boundary |
| Cached T19 facts | Yes via `build_report` | No | Yes | GE/NKE blocked | 0 SOLVED |
| Legacy API `calculate()` | No | No | No | Direct caller can publish `Solved` | **Gap** |
| Error/fetch-failure path | Yes via `_finalize_facts` | No | Yes | Fails closed | `DATA_ERROR` |
| Routed-out path | Yes | No | Yes | Fails closed | `MODEL_NOT_APPLICABLE` |

---

## E. GE/NKE historical reproduction

### E.1 Report path

Replaying `docs/audit/T19_50_STOCK_TRIAL/raw_facts.json` through
`benchmark.report.build_report()`:

```text
ticker_count: 50
status_tally: {
  DATA_ERROR: 3,
  MODEL_NOT_APPLICABLE: 9,
  NO_SOLUTION_MATHEMATICAL: 9,
  LEGACY_UNQUALIFIED: 15,
  SOLVED_OUTSIDE_ECONOMIC_BAND: 10,
  DATA_QUALITY_WARNING: 4
}
SOLVED rows: 0
```

GE and NKE:

```text
GE  | solver Solved | final DATA_ERROR |
    ECONOMIC_GATE_FAILED; SOLVED_ELIGIBILITY_MISSING;
    FINANCIAL_GATE_BLOCKED_BY_ECONOMIC; EVIDENCE_MISSING;
    PRICE_BASIS_UNVERIFIABLE
NKE | solver Solved | final DATA_ERROR |
    ECONOMIC_GATE_FAILED; SOLVED_ELIGIBILITY_MISSING;
    FINANCIAL_GATE_BLOCKED_BY_ECONOMIC; EVIDENCE_MISSING;
    PRICE_BASIS_UNVERIFIABLE
```

**T22 report-layer false SOLVED is closed.** This is independently reproduced.

### E.2 Direct model / collector path

Using the frozen 2026-11-23 snapshot:

```text
GE  calculate = Data Inconsistent (FCF Caliber) | run = same | final = DATA_ERROR
NKE calculate = Data Inconsistent (FCF Caliber) | run = same | final = DATA_ERROR
DUK calculate = Data Inconsistent (FCF Caliber) | run = same | final = DATA_ERROR
GOOGL/META/ORCL/MSFT: same shape
```

`benchmark.collector.collect()` for GE/NKE/DUK/GOOGL/ORCL/META/MSFT also returns
`DATA_ERROR` with the same economic/solver blockers.

**Conclusion:** GE/NKE cannot become final `SOLVED` through report, direct model,
collector, or cached T19 facts. PASS for the T22 regression only.

### E.3 Snapshot aggregation

T23's `evaluate_final_qualification()` is a per-observation decision. It does not
call `data.pit_cutoff_resolver.resolve_cutoff_snapshot()` and has no aggregate
fingerprint. `evidence_qualification_from_snapshot()` delegates to
`analysis.historical_evidence_snapshot.require_qualified()`, but no production
caller invokes it. The M4 aggregation suites pass (352 tests), but that is M4
infrastructure, not T23 production integration. See P2-2.

### E.4 Historical finding closure matrix

M2/M3/M4 source was not modified by T23. I executed their dedicated suites:
`509 passed` for M2/M3 and `352 passed` for M4. The table below distinguishes
“M2/M3/M4 regression PASS” from “T23 production integration”.

| Historical finding | Current source | Public API test | Independent reproduction | Result |
|---|---|---|---|---|
| M3 identity mismatch | `data/sec_concept_resolver.py` (unchanged) | M3 suite | 509 passed | PASS (M3 unchanged) |
| Runtime type coercion | M2/M3 exact-type guards (unchanged) | M2/M3 suite | 509 passed | PASS (M2/M3 unchanged) |
| Status-only MappingDecision | M3 tests (unchanged) | M3 suite | 509 passed | PASS (M3 unchanged) |
| Missing taxonomy | M3 tests (unchanged) | M3 suite | 509 passed | PASS (M3 unchanged) |
| M2 eligible/codes contradiction | M2 tests (unchanged) | M2 suite | 509 passed | PASS (M2 unchanged) |
| Authorizer not on public path | `analysis/final_qualification.py::evidence_qualification_from_snapshot` | none in production | no caller | **FAIL for T23 integration** |
| Authorization evidence discarded | `benchmark/collector.py:445-450` + final engine | T23 tests do not exercise context | context dropped in `run()` | **FAIL (P0-1)** |
| Downstream refusal evidence loss | `analysis/final_qualification.py::_financial_gate` | no test for `rd_financial_qualification` | `{"passed": False}` → `SOLVED` | **FAIL (P1-3)** |
| Fingerprint evidence omission | T23 `FinalQualification` | none | no `fingerprint()`/`_payload()` | **FAIL (P0-4)** |
| Unresolved floor branch not exercised | M4 resolver (unchanged) | M4 suite | 352 passed | PASS (M4 unchanged) |
| Empty snapshot | M4 resolver (unchanged) | M4 suite | 352 passed | PASS (M4 unchanged) |
| Invalid-cutoff snapshot evidence loss | M4 resolver (unchanged) | M4 suite | 352 passed | PASS (M4 unchanged) |
| Invalid-cutoff M2/M3 evidence loss | M4 resolver (unchanged) | M4 suite | 352 passed | PASS (M4 unchanged) |
| Missing M2_REFUSED | M2/M4 (unchanged) | M2/M4 suites | 509/352 passed | PASS (unchanged) |
| Missing CONCEPT_MAPPING_NOT_ACCEPTED | M3 (unchanged) | M3 suite | 509 passed | PASS (unchanged) |
| Missing CONCEPT_MAPPING_MISSING | M3 (unchanged) | M3 suite | 509 passed | PASS (unchanged) |
| T19 cached false SOLVED | `benchmark/report.py::_final_status` | T19 replay | 0 SOLVED; GE/NKE DATA_ERROR | **PASS** |

---

## F. Previous T19 false-SOLVED regression

T19 cached replay is fixed. However, T19 is a **pre-contract** artifact and does
not exercise the T23 context path. The following T19-adjacent cases are not
closed:

- `COST` is `SOLVED_OUTSIDE_ECONOMIC_BAND`, not `DATA_ERROR`; correct as a band
  outcome, but the row also carries `EVIDENCE_MISSING` and
  `PRICE_BASIS_UNVERIFIABLE`.
- `DUK`, `GOOGL`, `META`, `ORCL` are `DATA_QUALITY_WARNING`, not `DATA_ERROR`,
  despite `ECONOMIC_GATE_FAILED` in their reason string. No false `SOLVED`, but
  the precedence makes a failed economic gate read as a warning.
- All 15 T19 legacy rows carry `SOLVED_ELIGIBILITY_MISSING`,
  `EVIDENCE_MISSING`, and `PRICE_BASIS_UNVERIFIABLE`.

**Status:** T19 false-SOLVED **PASS**; T19 qualification completeness **FAIL**
(the 15 rows are not genuinely qualified).

---

## G. M1–M5 evidence integration

### G.1 Four distinct achievements

| Achievement | Status | Evidence |
|---|---|---|
| Evidence infrastructure exists | **PASS** | `analysis/valuation_qualification.py`, `analysis/historical_evidence_snapshot.py`, `data/pit_cutoff_resolver.py`, `data/filing_facts.py`, `data/sec_concept_resolver.py` |
| Evidence context can be constructed | **PASS** | test helper `_context()` in `tests/audit/test_t18_a04_valuation_qualification.py`; `compose_snapshot()` in `analysis/historical_evidence_snapshot.py:917` |
| Evidence context is wired into production | **FAIL** | `grep -R qualification_context` finds only tests/docs and the optional `run()` parameters; no production builder |
| Evidence context successfully qualifies a real stock | **FAIL** | no production path supplies it; current 15 are `UNAVAILABLE_NO_EVIDENCE` |

### G.2 Production callers

- `telegram_bot/telegram_bot.py:161-164` calls `router.run_all(...)` with only
  `valuation_cutoff`; no `qualification_context`.
- `benchmark/run_benchmark.py:48` calls `collect(t, valuation_cutoff=...)`; no
  context.
- `benchmark/collector.py:237-243` accepts `qualification_context` and
  `qualified_snapshot`, but nothing constructs either.
- `models/base.py:2479-2481` pops both and never passes them to `calculate`.

### G.3 The context-binding bypass (P0)

Reproduction using the real T18-A04 helper:

```python
ctx = t18a04._context()  # valid M1–M4 context: revenue 383.285B, shares 15.2B
data = t18a04._model_data(revenue=383_285_000_000.0, shares=5_000_000_000.0)
data.market.price_timestamp = datetime.now(timezone.utc)

calc = ReverseDCFModel().calculate(data, profile, qualification_context=ctx)
run  = ReverseDCFModel().run(
    data, profile,
    valuation_cutoff=datetime.now(timezone.utc),
    qualification_context=ctx,
)
```

Observed for the 5B-share input:

```text
calculate: Data Quality Error (Non-Finite Projection)
           fcf_source = evidence_value_mismatch
           note: shares_outstanding: evidence=15200000000.0 statement=5000000000.0

run:       status = Solved
           evidence_qualification.ok = True
           final_status = SOLVED
           reason = all mandatory qualification gates passed
```

A separate 1B-share probe produces the same refusal in `calculate()`, and
`run()` reports `SOLVED_OUTSIDE_ECONOMIC_BAND` rather than `SOLVED`. The point is
invariant: `calculate()` refuses a value mismatch, `run()` does not, and the
final gate blesses the mismatched context.

**Cause:** `models/base.py:2481` pops `qualification_context`; `:2508` calls
`calculate(data, profile, **kwargs)` without it; `:2520-2526` uses the context
only for `attach_result_final_qualification()`. The internal
`ReverseDCFModel._qualification_gate()` at `models/reverse_dcf.py:313-438` never
runs on the `run()` path.

**Required correction:** forward `qualification_context` and
`qualified_snapshot` into `calculate()` for `ReverseDCF`, or make the final gate
independently bind every qualified value to the exact model input. Add a test
where `calculate()` refuses and `run()` must also refuse.

---

## H. Price-basis integration

| Check | Result | Evidence |
|---|---|---|
| Direct model with no cutoff | `UNQUALIFIED` | `output_qualification(..., cutoff=None)` → unverifiable; final fails price gate |
| Direct model with cutoff + genuine timestamp | Can qualify | tested with `data.market.price_timestamp = now` and cutoff `now` |
| Frozen T19/current cached records | `UNVERIFIABLE` | no `price_timestamp` in T19 facts; current 15 also unverifiable |
| Price-basis string bound to price value | **FAIL** | `_price_gate()` reads only `price_qualification`; mutating `price`, `shares_ttm`, `revenue`, or `valuation_cutoff` leaves `SOLVED` |
| Historical qualification reused with newer price | **FAIL** | mutation test below returns `SOLVED` |
| `SHARE_BASIS_BLOCKED` mapping | **PASS** | `Share Basis Unverified` / `Price Basis Unverified` → `SHARE_BASIS_BLOCKED` |
| Price-basis qualification survives serialization | **PARTIAL** | field survives, but no cutoff/snapshot/fingerprint; not verifiable |

Reproduction (cached mutation):

```text
original facts:                         SOLVED
price changed to 999999.0:              SOLVED
price changed to None:                  SOLVED
shares_ttm changed to 1.0:              SOLVED
revenue changed to 1.0:                 SOLVED
valuation_cutoff changed to 2027-01-01: SOLVED
```

**Finding P0-4:** price-basis and all other qualification evidence are
unbound strings/booleans. A currently qualified price can be reused to qualify a
different historical/frozen result.

---

## I. Serialization and cache integrity

`TickerFacts` (`benchmark/collector.py:17-190`) serializes:

- `qualification_contract_version`
- `rd_economic_validity`
- `rd_solved_eligibility`
- `rd_evidence_qualification`
- `rd_financial_qualification`
- `final_qualification`
- `final_status` / `final_status_reason`

It does **not** serialize:

- the valuation cutoff;
- the data snapshot identity (only `snapshot_id` computed later from
  `data_as_of` + risk-free rate in `benchmark/report.py:146-180`);
- the M1–M5 evidence fingerprint (only optional inside an evidence payload);
- a qualification fingerprint/MAC over the facts.

`FinalQualification` (`analysis/final_qualification.py:96-132`) has
`as_dict()` but **no `fingerprint()` / `_payload()`**. `grep` finds
`fingerprint` only in `analysis/historical_evidence_snapshot.py` and the M5
helper, not in the final qualification contract.

### I.1 Forged serialized gates

Reproduction:

```python
facts = {
  "rd_status": "Solved",
  "rd_solver_meta": {"converged": True, "relative_residual": 1e-12,
                     "multiple_roots": False},
  "rd_growth_band_verdict": "SOLVED_WITHIN_BASE_BAND",
  "rd_implied_revenue_cagr": 0.08,
  "qualification_contract_version": FINAL_QUALIFICATION_SCHEMA,
  "rd_base_fcf": -1.0,
  "rd_projection_vs_reported_fcf": {"relative_gap": 99.0},
  "rd_economic_validity": {"passed": True, "failed": []},
  "rd_solved_eligibility": {"passed": True, "checks": {all 10: True}},
  "rd_evidence_qualification": {"status": "QUALIFIED", "ok": True},
  "price_qualification": "qualified",
}
```

Observed: **`SOLVED`**, economic gate evidence `{"source": "serialized",
"passed": True}`, blockers empty.

Expected: `DATA_ERROR` / not `SOLVED` because `rd_base_fcf` is negative and the
FCF gap is 99× the tolerance.

### I.2 Ignored financial qualification

`rd_financial_qualification` is serialized by the collector
(`benchmark/collector.py:448-450`) but never read by
`analysis/final_qualification.py::_financial_gate()` (`:316-342`).

```text
facts with rd_financial_qualification = {"passed": False, "reason": "FAILED"}
→ SOLVED
```

Expected: `DATA_ERROR` or `UNQUALIFIED`.

### I.3 Unknown stored status

```text
final_qualification.final_status = "BANANA"
→ final_status = "BANANA" (STORED_FINAL_STATUS_BLOCK)
```

Expected: closed-set rejection (`DATA_ERROR` or `UNQUALIFIED`); `FinalStatus` is
not enforced on stored values.

### I.4 Round-trip

`FinalQualification.as_dict()` JSON round-trip is stable
(`tests/test_t23_final_qualification.py:199-207`). That proves serialization
stability, not evidence binding.

**Findings P0-2/P0-4:** a stored `SOLVED` string is not proof, but a stored
`passed=True` gate is treated as proof; a mutated facts row remains `SOLVED`.

---

## J. Fifteen LEGACY_UNQUALIFIED audits

T19 cached artifact (pre-contract) and current frozen re-collection differ:

- **T19 cached artifact**: `LEGACY_UNQUALIFIED` because no
  `qualification_contract_version`, no `rd_solved_eligibility`, no economic gate,
  no evidence, no price timestamp.
- **Current frozen re-collection** (2026-11-23): eligibility and economic gates
  now pass, but evidence is `UNAVAILABLE_NO_EVIDENCE` and price is
  `unverifiable`; final is `UNQUALIFIED`.

| Ticker | Base FCF | FCF gap | Cached T19 | Current re-collect | Missing | Legitimate block? | Resolvable without fabrication? |
|---|---:|---:|---|---|---|---|---|
| AVGO | 30.921B | 0.3634 | `LEGACY_UNQUALIFIED` | `UNQUALIFIED` | M1–M5 context, quote timestamp | Yes | Only with M5 builder / fresh quote |
| BKNG | 8.643B | 0.1113 | `LEGACY_UNQUALIFIED` | `UNQUALIFIED` | same | Yes | same |
| COP | 11.114B | 0.1148 | `LEGACY_UNQUALIFIED` | `UNQUALIFIED` | same | Yes | same |
| CRM | 11.489B | 0.0984 | `LEGACY_UNQUALIFIED` | `UNQUALIFIED` | same | Yes | same |
| CVX | 34.074B | 0.2120 | `LEGACY_UNQUALIFIED` | `UNQUALIFIED` | same | Yes | same |
| JNJ | 18.171B | 0.4027 | `LEGACY_UNQUALIFIED` | `UNQUALIFIED` | same | Yes | same |
| MCD | 7.309B | 0.4999909 | `LEGACY_UNQUALIFIED` | `UNQUALIFIED` | same | Yes, but threshold-fragile | same |
| NVDA | 119.765B | 0.2343 | `LEGACY_UNQUALIFIED` | `UNQUALIFIED` | same | Yes | same |
| PFE | 10.678B | 0.2229 | `LEGACY_UNQUALIFIED` | `UNQUALIFIED` | same | Yes | same |
| SLB | 3.940B | 0.2228 | `LEGACY_UNQUALIFIED` | `UNQUALIFIED` | same | Yes | same |
| UNP | 6.694B | 0.3392 | `LEGACY_UNQUALIFIED` | `UNQUALIFIED` | same | Yes | same |
| UPS | 6.224B | 0.3022 | `LEGACY_UNQUALIFIED` | `UNQUALIFIED` | same | Yes | same |
| V | 21.129B | 0.0914 | `LEGACY_UNQUALIFIED` | `UNQUALIFIED` | same | Yes | same |
| VZ | 17.882B | 0.1671 | `LEGACY_UNQUALIFIED` | `UNQUALIFIED` | same | Yes | same |
| XOM | 42.964B | 0.0412 | `LEGACY_UNQUALIFIED` | `UNQUALIFIED` | same | Yes | same |

Observed current re-collection reason for every row:

```text
EVIDENCE_UNAVAILABLE; PRICE_BASIS_UNVERIFIABLE
```

`elig= True econ= True evid= UNAVAILABLE_NO_EVIDENCE priceq= unverifiable`.

**Assessment:** all 15 are correctly **not** `SOLVED`. The block is legitimate
under the T23 contract, but it is not a production qualification success: there
is no M1–M5 context builder and no verified quote timestamp. None has enough
actual evidence to be promoted. `MCD` at 0.4999909 is within 9.1e-6 of the 0.50
tolerance and should be treated as a boundary risk, not a stable pass.

---

## K. False Rejected analysis

| Ticker | Current final | Is this excessive rejection? |
|---|---|---|
| COST | `SOLVED_OUTSIDE_ECONOMIC_BAND` | No; band outcome, not `DATA_ERROR` |
| LIN | `SOLVED_OUTSIDE_ECONOMIC_BAND` | No; band outcome |
| NFLX | `SOLVED_OUTSIDE_ECONOMIC_BAND` | No; band outcome |
| WMT | `SOLVED_OUTSIDE_ECONOMIC_BAND` | No; band outcome |
| MSFT | `SOLVED_OUTSIDE_ECONOMIC_BAND` | No; band outcome |
| DUK | `DATA_QUALITY_WARNING` | Not `DATA_ERROR`; warning is appropriate, but economic failure is also present |
| GOOGL / META / ORCL | `DATA_QUALITY_WARNING` | Not `DATA_ERROR`; warning precedence masks failed economic gate |
| GE / NKE | `DATA_ERROR` | Correct: FCF gaps 0.574 / 2.060 exceed tolerance |
| AVGO…XOM (15) | `UNQUALIFIED` | Not `DATA_ERROR`; evidence missing, not invalid source data |

T23 does **not** classify every failed qualification as `DATA_ERROR`; that part is
sound. The material false-rejection risk is different: the 15 legitimate,
economically plausible names cannot be qualified because production has no M1–M5
builder. That is a **P0 integration gap**, not a reason to weaken gates.

---

## L. Adversarial scenario results

| Scenario | Expected | Actual | Result |
|---|---|---|---|
| Solver `Solved`, economic gate fails | not SOLVED | `DATA_ERROR` | PASS |
| Solver `Solved`, evidence missing | not SOLVED | `UNQUALIFIED` / `LEGACY_UNQUALIFIED` | PASS |
| Solver `Solved`, price invalid | not SOLVED | `DATA_ERROR` (blocked) / `UNQUALIFIED` (unverifiable) | PASS |
| Evidence passes, numerical gate fails | not SOLVED | `NON_CONVERGENT` / `LEGACY_UNQUALIFIED` | PASS |
| Price passes, financial gate fails | not SOLVED | `DATA_ERROR` for currency mismatch | PASS |
| Cached SOLVED with missing qualification object, but all gate fields present | not SOLVED / requalify | `SOLVED` | **FAIL** (trusts gates) |
| Serialized SOLVED with conflicting final status | not SOLVED | non-SOLVED + conflict | PASS |
| Valid qualification reused against another snapshot | not SOLVED | `SOLVED` | **FAIL** |
| Historical qualification reused with newer price | not SOLVED | `SOLVED` | **FAIL** |
| Unknown gate status | fail closed | `BANANA` (stored status) | **FAIL** |
| Unknown warning reason | fail closed or explicit | `SOLVED` | **FAIL** |
| Exception during mandatory gate | fail closed | engine propagates; report may crash | **PARTIAL** |
| Direct model invocation without context | not final SOLVED | solver `Solved`, no final | **FAIL** |
| Batch fallback without context | not SOLVED | `UNQUALIFIED` | PASS |
| Dashboard reconstruction from incomplete record | no SOLVED | no re-evaluation; displays stored | **FAIL** |
| Legacy record with all solver fields but no proof | not SOLVED | `LEGACY_UNQUALIFIED` | PASS |
| Qualified record with mutated financial data | not SOLVED | `SOLVED` | **FAIL** |
| Qualified record with mutated evidence provenance | not SOLVED | `SOLVED` | **FAIL** |
| `run()` with valid context but mismatched shares | same refusal as `calculate()` | `SOLVED` | **FAIL — P0** |

---

## M. Test-suite results

Independently executed:

```text
python -m pytest -q
4326 passed, 23 skipped, 0 failed, 0 errors in 90.61s

python -m pytest tests/audit/test_t18_a03_m4_cutoff_integrity.py \
  tests/audit/test_t18_a03_m4_cutoff_mutations.py -q
352 passed

python -m pytest tests/audit/test_t18_a03_m2_*.py \
  tests/audit/test_t18_a03_m3_*.py -q
509 passed

python -m pytest scripts/test_phase1_refactoring.py -q
2 passed
```

The historical `scripts/test_phase1_refactoring.py::test_share_count` collection
error is resolved (module helper renamed; 2 tests pass).

23 skipped tests are optional/fixture-dependent:

- `lightgbm` optional dependency: `tests/test_ml_classifier.py`,
  `tests/test_classification_identity.py`;
- no frozen AMD snapshot / no root in a fixture:
  `tests/test_bank_ebitda_suppression.py`,
  `tests/stress/test_t09_solved_eligibility.py`,
  `tests/test_reverse_dcf_two_layer_band.py`;
- a growth-direction criterion declined a point:
  `tests/test_growth_direction.py`.

No tests were disabled by T23. However:

- `tests/test_t23_final_qualification.py:243-251` is named
  `test_run_accepts_qualification_context_without_forwarding` and explicitly
  asserts the bug (“must not leak into `calculate`”). It codifies the P0-1 bypass
  instead of detecting it.
- `_facts()` in the same file (`:38-57`) constructs forged serialized gate
  booleans and uses them as “proof”; `test_all_mandatory_gates_are_required_for_solved`
  therefore proves only that the engine trusts those booleans.
- `tests/stress/t03_status_golden.json` now has 15 `UNQUALIFIED` and **0
  `SOLVED`** rows. The change is economically justified (false-SOLVED removal),
  but it means the suite no longer exercises a real qualified SOLVED path.

Tooling:

- `ruff` is not installed in this environment (`ruff: command not found`).
- `npx pyright` did not return within the audit timeout; type-check status is
  **NOT PROVEN**, not “clean”.

---

## N. Remaining P0/P1/P2 findings

### P0-1 — `run()` drops the evidence context and can publish a false SOLVED

- Severity: **P0**
- File/function: `models/base.py::ValuationModel.run` lines 2479-2526;
  `models/reverse_dcf.py::ReverseDCFModel._qualification_gate` lines 313-438;
  `analysis/final_qualification.py::attach_result_final_qualification` lines 726-783.
- Reproduction: valid `_context()`, data shares 5.0B vs evidence 15.2B,
  `price_timestamp=now`, cutoff=now.
- Expected: `run()` refuses exactly as `calculate()` does
  (`Data Quality Error (Non-Finite Projection)`, `evidence_value_mismatch`).
- Actual: `calculate()` refuses; `run()` returns `Solved` and final `SOLVED`.
- False ELIGIBLE possible: **YES.**
- Remediation: forward context/snapshot into `calculate`; add regression test.

### P0-2 — Serialized gate booleans are trusted as proof

- Severity: **P0**
- File/function: `analysis/final_qualification.py::_economic_gate` lines 169-222;
  `_numerical_gate` 225-313; `_evidence_gate` 345-400; `evaluate_final_qualification`
  478-662.
- Reproduction: `rd_base_fcf=-1`, `relative_gap=99`, forged
  `rd_economic_validity.passed=True`, forged eligibility/evidence/price.
- Expected: `DATA_ERROR` / not `SOLVED`.
- Actual: `SOLVED`.
- False ELIGIBLE possible: **YES.**
- Remediation: recompute gates from raw evidence; require a signed/digested
  evidence payload; reject unbound `passed=True`.

### P0-3 — No production M1–M5 evidence builder; no genuine production SOLVED

- Severity: **P0** (product qualification)
- File/function: `telegram_bot/telegram_bot.py:161-164`;
  `benchmark/run_benchmark.py:48`; `benchmark/collector.py:237-243`;
  `models/base.py:2479-2481`.
- Reproduction: all 15 current re-collected names show
  `UNAVAILABLE_NO_EVIDENCE`; `grep` finds no production context builder.
- Expected: at least one production path constructs evidence and qualifies a real
  stock.
- Actual: none; zero genuine production SOLVED.
- False ELIGIBLE possible: no (it fails closed), but **production qualification
  is impossible**.
- Remediation: wire an M1–M5 snapshot builder into collector/Telegram or
  explicitly declare no production SOLVED.

### P0-4 — No snapshot/cutoff/fingerprint binding; cache reuse preserves SOLVED

- Severity: **P0**
- File/function: `analysis/final_qualification.py` (no `fingerprint`),
  `TickerFacts` lines 123-139, `benchmark/report.py:146-180`.
- Reproduction: mutate `price`, `shares_ttm`, `revenue`, `valuation_cutoff` in a
  qualified facts row; all remain `SOLVED`.
- Expected: qualification invalidated / not `SOLVED`.
- Actual: `SOLVED`.
- False ELIGIBLE possible: **YES.**
- Remediation: bind to exact snapshot/cutoff/input values with a fingerprint and
  reject mismatch.

### P1-1 — `analysis/expectation.py` publishes implied values from an UNQUALIFIED result

- Severity: **P1**
- File/function: `analysis/expectation.py::implied_expectations` lines 113-160.
- Reproduction: AAPL synthetic; `run()` final
  `UNQUALIFIED (EVIDENCE_UNAVAILABLE; PRICE_BASIS_UNVERIFIABLE)`, yet
  `implied_revenue_cagr=0.3316`, `implied_operating_margin=0.2604`,
  `implied_fcf_margin=0.2032`, `reverse_dcf_status=Solved`.
- Expected: withhold implied values when final status is not `SOLVED`.
- Actual: publishes them.
- False ELIGIBLE possible: not a final SOLVED, but a qualified-looking valuation
  driver is published. Remediation: check final qualification.

### P1-2 — Dashboard trusts a cached final qualification without re-evaluation

- Severity: **P1**
- File/function: `reporting/dashboard.py:1283-1292`.
- Reproduction: a breakdown with a forged `final_qualification.final_status`
  prints `SOLVED`; no engine call.
- Expected: re-evaluate or require a trusted capability.
- Actual: displays stored value.
- Remediation: re-run the engine from facts, or reject unbound payloads.

### P1-3 — `rd_financial_qualification` is serialized but ignored

- Severity: **P1**
- File/function: `benchmark/collector.py:448-450`;
  `analysis/final_qualification.py::_financial_gate` 316-342.
- Reproduction: `rd_financial_qualification={"passed": False}` → `SOLVED`.
- Expected: `DATA_ERROR` / `UNQUALIFIED`.
- Actual: `SOLVED`.
- Remediation: consume the serialized financial gate or remove it.

### P1-4 — Unknown financial warning reason fails open

- Severity: **P1**
- File/function: `_financial_gate` `_BLOCKING_FCF_QUALITY` at
  `analysis/final_qualification.py:73`, `:332-342`.
- Reproduction: `rd_fcf_base_quality={"reason":"new_blocking_reason"}` → `SOLVED`.
- Expected: unknown reason fails closed or is explicitly non-blocking.
- Actual: treated as non-blocking.
- Remediation: closed allowlist; unknown reason → refusal.

### P1-5 — Direct `calculate()` has no final qualification

- Severity: **P1**
- File/function: `models/reverse_dcf.py::calculate` lines 440-457.
- Reproduction: `ReverseDCFModel().calculate(data, profile)` returns
  `status=Solved` with no `final_qualification`; legacy/direct consumers can
  treat it as final.
- Expected: direct path either attaches final qualification or is documented as
  non-authoritative and not used by production.
- Actual: no final boundary.
- Remediation: attach in `calculate` or remove direct consumers.

### P1-6 — Unknown stored final status is not rejected

- Severity: **P1/P2**
- File/function: `evaluate_final_qualification` lines 492-505, 630-639.
- Reproduction: stored `"BANANA"` → final `"BANANA"`.
- Expected: closed `FinalStatus` set; unknown → `DATA_ERROR`/`UNQUALIFIED`.
- Actual: arbitrary string propagates.
- Remediation: validate stored status against `FinalStatus`.

### P2-1 — T23 tests encode the bypass / forged proof

- Severity: **P1 test integrity**
- File/function: `tests/test_t23_final_qualification.py:38-57`, `:243-251`.
- `_facts()` uses forged serialized gates; the `run()` test asserts context is
  not forwarded. A passing test therefore does not prove the claimed production
  behavior.
- Remediation: replace with real context/value-binding tests and mismatched-data
  refusal tests.

### P2-2 — M4 snapshot aggregation is not integrated into T23

- Severity: **P2**
- `analysis/final_qualification.py::evidence_qualification_from_snapshot`
  delegates to `analysis.historical_evidence_snapshot.require_qualified`, but no
  production caller uses it. T23 has no aggregate fingerprint and no
  multi-observation aggregation.
- M4 suites pass (352), but this is **M4 infrastructure**, not T23 production
  integration.
- Remediation: wire the snapshot capability and bind its fingerprint into the
  final qualification.

### P2-3 — Status precedence can mask an economic failure as a warning

- Severity: **P2**
- `DATA_QUALITY_WARNING` band is checked before economic/financial/numerical
  gates (`analysis/final_qualification.py:567-569`). T19 `DUK/GOOGL/META/ORCL`
  show `DATA_QUALITY_WARNING` with `ECONOMIC_GATE_FAILED` in the reason.
- No false `SOLVED`, but the status is less severe than the evidence warrants.
- Remediation: make the warning terminal only if no harder gate failed, or
  encode “warning + failed economic” distinctly.

### P2-4 — Documentation/implementation drift

- `docs/design/T23_FINAL_QUALIFICATION.md` says `models/router.run_all()` accepts
  `qualification`; actual signature has no such parameter (`models/router.py:54-63`).
- It says `models/base.run()` threads the optional context; actual code pops it
  and does not forward to `calculate`.
- Remediation: correct docs after code fix; do not treat docs as proof.

---

## O. Explicit production qualification decision

**T23 is NOT VERIFIED for production.**

- The T22 cached/report false-SOLVED path is closed: T19 replay has 0 `SOLVED`,
  and GE/NKE are `DATA_ERROR` through report, direct model, and collector.
- But a false `SOLVED` remains reachable through `run()` with a valid but
  mismatched context (P0-1), and through forged/mutated serialized gates
  (P0-2/P0-4).
- No production path builds M1–M5 evidence, so no genuine qualified `SOLVED` is
  currently possible (P0-3).
- Downstream `analysis/expectation.py` and `reporting/dashboard.py` can publish
  or display qualification-derived values without honoring the final decision
  (P1-1/P1-2).

**Formal verdict: REJECT — MATERIAL FALSE-SOLVED AND QUALIFICATION-BOUNDARY
DEFECTS REMAIN.**

**T20 Phase 2 remains blocked.** T23 does not authorize production deployment.

---

## P. Required remediation tasks (do not implement here)

1. **R1 (P0-1):** Forward `qualification_context` and `qualified_snapshot` from
   `models/base.run()` into `ReverseDCFModel.calculate()`; add a regression where
   a mismatched qualified share count makes both `calculate()` and `run()` refuse.
2. **R2 (P0-2):** Make `evaluate_final_qualification()` recompute economic,
   numerical and eligibility gates from raw facts, or require a
   signed/digested evidence payload. Reject arbitrary `passed=True`.
3. **R3 (P0-4):** Bind qualification to the exact data snapshot, valuation
   cutoff, price, shares and revenue; add a fingerprint/MAC and invalidate on
   mutation.
4. **R4 (P0-3):** Wire an M1–M5 `QualifiedSnapshot` builder into the production
   collector/Telegram path, or explicitly declare that no production `SOLVED` is
   available. Do not fabricate evidence for the 15 legacy names.
5. **R5 (P1-1/P1-2):** Make `analysis/expectation.py` and `reporting/dashboard.py`
   consume `final_status`/`final_qualification`; withhold implied values and
   re-evaluate cached payloads.
6. **R6 (P1-3/P1-4):** Consume or remove `rd_financial_qualification`; make
   unknown blocking reasons fail closed.
7. **R7 (P1-5/P1-6):** Give `calculate()` a final boundary or mark it
   non-authoritative; validate stored statuses against the closed `FinalStatus`
   set.
8. **R8 (P2):** Replace the T23 test that asserts context is not forwarded; add
   real context/value-binding, cache mutation, unknown-status and downstream
   consumer tests. Correct the design/remediation documentation.

No production code, test, baseline or cache was changed by this audit.
