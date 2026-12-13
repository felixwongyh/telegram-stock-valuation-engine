# T22 — INDEPENDENT PRODUCTION VALIDATION AFTER ECONOMIC SOLVED GATE

Status: **INDEPENDENT AUDIT COMPLETE — REJECT — BLOCKERS FOUND**

Audit date: 2026-12-12 (environment clock)
Auditor: Role B, independent validation agent
Scope: current working tree, Reverse DCF economic SOLVED gate, revenue mapping,
frozen 50-stock campaign, cached/serialized status paths, T20 qualification gap.

> Governing principle: 宁可少一只 Solved，也不能多一只错误的 Solved。

---

## A. Overall verdict

**REJECT — BLOCKERS FOUND.**

The current direct model path does reject the known false-SOLVED shapes
(`DUK`, `GOOGL`, `ORCL`, `META`, `MSFT`) and the current live/frozen campaign
is internally consistent. However, the economic gate is **not enforced at the
report/serialization boundary**:

- `TickerFacts` does not serialize `economic_validity` or the evidence verdict.
- `benchmark/report.py::_final_status` trusts `rd_status == "Solved"` and only
  checks residual, band, and finite CAGR. It does not require proof that the
  economic gate passed.
- Replaying the existing cached T19 artifact
  `docs/audit/T19_50_STOCK_TRIAL/raw_facts.json` through the current report
  layer reports **17 SOLVED**, including **GE** and **NKE** — both of which the
  current economic gate rejects (`GE` FCF gap 0.574; `NKE` gap 2.060).

That is a reproducible **cached-result false-SOLVED path**. It is material
because the user explicitly requires cached, serialized, and reconstructed
results to be unable to resurrect a false SOLVED.

The core economic gate itself is directionally correct, but the production
qualification chain is incomplete. The result is therefore **REJECT**, not
ACCEPT WITH CONDITIONS: a material false-SOLVED path remains.

---

## B. Repository integrity and audit independence

| Item | Value |
|---|---|
| Repository | `felixwongyh/telegram-stock-valuation-engine` |
| Branch | `agent/t18-a03-m5-phase1a-fix2` |
| Local HEAD | `0ffbb734cab70e0a1365a4e651bc723244e5fbff` |
| Remote branch SHA | `0ffbb734cab70e0a1365a4e651bc723244e5fbff` |
| Local `main` | `730702d772c56c3ec1150dce4a79f58e9afcb76d` |
| `origin/main` | `b326a5587887b75165acf4f3c4285e44d8178c03` |
| Cache schema | `_CACHE_SCHEMA_VERSION = 6` |
| Working tree | **DIRTY** — production, tests, and baselines are uncommitted |
| Audited implementation | uncommitted working-tree diff, not the HEAD commit |

Production source SHA256 at audit time:

```text
data/providers.py                 8f477935a9edcf75d533c80a900c3b29e249fb5b0798ca753122e4621c8b4f4a
models/reverse_dcf.py             fc4757bbe4a5662f314a0e28f0a87fc7f108d75bd4d7a1de81ff947fe64cb5ad
config.py                         8295f77894ba551b74ea4a846738961c8a0da6da9140e4e687c854c14098514e
benchmark/report.py               ecbf70cb2875e4a99f1a90e8035b0ab67be83bc07fb9cbd387303db4f7bcd254
reporting/dashboard.py            37729d0bb678bde3df633810e7937b008e60e23ab5dcf3e8457f44689e6fed01
tests/test_provider_revenue_mapping.py   e3661e34b2758e2dc8177bbd5758700304756fd18eebfeee49cd6dee28933d4d
tests/test_reverse_dcf_economic_gate.py  b12b19ab52a627e0e238c27a167e8028cdd17d03965a6c566c89da597839e0b2
```

Audit independence:

- No production source, test, baseline, cache, or existing audit artifact was
  modified by this audit.
- The only write is this new report file.
- The working tree was already dirty before the audit; the audited gate is not
  in HEAD and is not in the remote branch.
- T20 Phase 1 status is still:
  `REVISION 22 AUTHOR-COMPLETE — AWAITING TWENTY-THIRD INDEPENDENT ROLE B REVIEW — PHASE 2 REMAINS BLOCKED.`

---

## C. Complete invariant matrix

| # | Invariant | Result | Evidence |
|---|---|---|---|
| 1 | Annual `OperatingRevenue` fallback works | PASS | `tests/test_provider_revenue_mapping.py`; adversarial `_build_statements` |
| 2 | Quarterly `OperatingRevenue` fallback works | PASS | quarterly test; TTM sum = 100.0 |
| 3 | `TotalRevenue` wins when present | PASS | explicit precedence test |
| 4 | Missing periods alone are filled | PASS | `TotalRevenue` 2025 + `OperatingRevenue` 2024 → 2025=100, 2024=90 |
| 5 | No duplicate revenue row is created | PASS | one row per period; `_merge_by_period` |
| 6 | Annual/quarterly periods do not contaminate | PASS | separate `annual`/`quarterly` prefixes |
| 7 | Currency/fiscal period preserved | PASS | currency passed through; period_end retained |
| 8 | Cache schema v6 rejects older schema | PASS (code) | temp-file test: v5 → `_cache_read` None |
| 9 | TTM with missing revenue is a cache miss | PASS | temp-file v6 with `revenue=None` → None |
| 10 | Frozen run fails closed on missing data | PASS | AMD frozen rerun raises `FrozenSnapshotMissError` |
| 11 | Model eligibility precedes economic gate | PASS | JPM/BAC/GS/CB/BRK-B/PLD/O/AMT/VICI → `Model Not Applicable (Eligibility)` |
| 12 | Base FCF is finite and positive for SOLVED | PASS (current campaign) | all 15 solved base FCF > 0 |
| 13 | FCF reconciliation formula exact | PASS | independently recomputed all gaps; no mismatch |
| 14 | Threshold boundary at 0.50 | PASS | 0.50 passes, 0.5000001 fails; **fragile** (MCD 0.499991) |
| 15 | Residual independent of solver claim | PASS | `solved_eligibility` clause 7; all 15 recomputed |
| 16 | Extreme implied growth is rejected | PASS | `EXTREME_GROWTH` → failure; WMT data error |
| 17 | Rejected result cannot expose unqualified CAGR | PASS | `implied_revenue_cagr=None`; `rejected_implied_revenue_cagr` retained |
| 18 | Every observation retains economic evidence | **FAIL** | `TickerFacts` has no `economic_validity`; collector does not serialize it |
| 19 | Report layer rechecks economic evidence | **FAIL** | `benchmark/report.py::_final_status` trusts `rd_status` |
| 20 | Cached/serialized results cannot resurrect SOLVED | **FAIL** | T19 cached facts → GE/NKE SOLVED |
| 21 | Exact 50-stock count and tally | PASS | frozen: 15+6+11+9+9 = 50; live: 15+5+12+9+9 = 50 |
| 22 | No observation silently dropped | PASS | registry 50, report 50, tally sum 50 |
| 23 | Price basis verified | **FAIL for frozen** | all frozen solved `unverifiable`; live `qualified` |
| 24 | M1–M5 evidence qualification enforced | **FAIL** | all solved `UNAVAILABLE_NO_EVIDENCE` |
| 25 | Final Qualification Engine exists | **FAIL** | no FQE symbols; T20 Phase 2 blocked |
| 26 | Full test suite integrity | PASS with known error | 4304 passed / 23 skipped / 1 error |

---

## D. Public control-flow analysis

### D.1 Direct model path

`ReverseDCFModel.calculate()` order (current working tree):

1. Input, price/share, WACC, terminal growth, and projection checks.
2. Solver produces a numerical candidate.
3. `check_solved_eligibility()` runs ten clauses; only an affirmative in-band
   solve can remain `SOLVED`.
4. `_economic_solved_gate()` runs **after** eligibility. It demotes to
   `DATA_INCONSISTENT` on negative/zero base FCF, missing/non-finite
   reconciliation evidence, gap > 0.50, or extreme growth.
5. Rejected `implied_revenue_cagr` is moved to
   `rejected_implied_revenue_cagr` and the public field is set to `None`.

This direct path is correct for the five T19 names tested.

### D.2 Router path

`ModelRouter.run_all()` invokes the same model. Banks, insurers, and REITs are
routed out before the solver; direct probes return
`Model Not Applicable (Eligibility)`, not a data error. Verified for
JPM/BAC/GS/CB/BRK-B/PLD/O/AMT/VICI.

### D.3 Benchmark/report path

`benchmark/collector.py` captures `rd_status`, `rd_base_fcf`,
`rd_projection_vs_reported_fcf`, `rd_growth_band_verdict`, and
`rd_solver_meta`, but **not** `breakdown["economic_validity"]` and **not**
`breakdown["evidence_qualification"]`.

`benchmark/report.py::_final_status()` then:

- maps `"Solved"` → `SOLVED`;
- checks multiple roots, `converged is True`, finite residual;
- maps outside/extreme bands to `OUT_OF_BAND`;
- maps `DATA_QUALITY_WARNING` to that status;
- requires `WITHIN_BASE_BAND` and finite CAGR;
- **returns `SOLVED` without checking base FCF, FCF reconciliation, or
  economic evidence.**

This is the failing boundary. A pre-gate serialized record with
`rd_status="Solved"`, `rd_growth_band_verdict="SOLVED_WITHIN_BASE_BAND"`, and
a finite CAGR passes even if its base FCF is negative or its FCF gap is
materially above 0.50.

### D.4 Cached T19 reproduction

Input artifact:
`docs/audit/T19_50_STOCK_TRIAL/raw_facts.json`

Observed through the current `build_report`:

```text
T19 cached tally: SOLVED=17, SOLVED_OUTSIDE_ECONOMIC_BAND=10,
                  DATA_QUALITY_WARNING=4, NO_SOLUTION=9,
                  MODEL_NOT_APPLICABLE=9, DATA_ERROR=1
```

False-SOLVED cases from that cached artifact:

| Ticker | Base FCF | FCF gap | CAGR | Current gate | Report output |
|---|---:|---:|---:|---|---|
| GE | 8.018B | 0.574453 | 0.202140 | would be DATA_INCONSISTENT | **SOLVED** |
| NKE | 1.417B | 2.060162 | 0.051423 | would be DATA_INCONSISTENT | **SOLVED** |

This is independently reproduced, not inferred.

---

## E. Historical finding closure matrix

| Finding | Current source | Public API test | Independent reproduction | Result |
|---|---|---|---|---|
| M3 identity mismatch | M3 tests | `test_t18_a03_m3_*` | M3 suite 574 passed with M4/M5 | PASS |
| Runtime type coercion | M2/M3 exact-type guards | M2/M3 suites | full suite | PASS |
| Status-only MappingDecision | M3 tests | M3 suite | full suite | PASS |
| Missing taxonomy | M3 tests | M3 suite | full suite | PASS |
| M2 eligible/codes contradiction | M2 tests | M2 suite | full suite | PASS |
| Authorizer not on public path | M4 tests | M4 suite | full suite | PASS |
| Authorization evidence discarded | M4 tests | M4 suite | full suite | PASS |
| Downstream refusal evidence loss | M4 tests | M4 suite | full suite | PASS |
| Fingerprint evidence omission | M4 tests | M4 suite | full suite | PASS |
| Unresolved floor branch not exercised | M4 tests | M4 suite | full suite | PASS |
| Empty snapshot | M4 tests | M4 suite | full suite | PASS |
| Invalid-cutoff snapshot evidence loss | M4 tests | M4 suite | full suite | PASS |
| Invalid-cutoff M2/M3 evidence loss | M4 tests | M4 suite | full suite | PASS |
| Missing M2_REFUSED | M2/M4 tests | M2/M4 suites | full suite | PASS |
| Missing CONCEPT_MAPPING_NOT_ACCEPTED | M3 tests | M3 suite | full suite | PASS |
| Missing CONCEPT_MAPPING_MISSING | M3 tests | M3 suite | full suite | PASS |
| **T19 false SOLVED via cached result** | `benchmark/report.py::_final_status` | T19 cached facts | **reproduced GE/NKE SOLVED** | **FAIL** |

The T19 direct-path names are closed:

| Ticker | Direct model | Router | Serialized current facts |
|---|---|---|---|
| DUK | `Data Inconsistent (FCF Caliber)` | same | DATA_ERROR |
| GOOGL | `Data Inconsistent (FCF Caliber)` | same | DATA_ERROR |
| ORCL | `Data Inconsistent (FCF Caliber)` | same | DATA_ERROR |
| META | `Data Inconsistent (FCF Caliber)` | same | DATA_ERROR |
| MSFT | `Data Inconsistent (FCF Caliber)` | same | DATA_ERROR |

The cached T19 path remains open for GE/NKE.

---

## F. Exact 50-stock results

### F.1 Frozen campaign (documented snapshot 20261123)

Independently rerun with `UVE_SNAPSHOT_ID=20261123` and
`UVE_FREEZE_CACHE=1`. The frozen snapshot contains 50 registry names; AMD has
no cached file and fails closed.

| Final status | Count |
|---|---:|
| SOLVED | 15 |
| SOLVED_OUTSIDE_ECONOMIC_BAND | 6 |
| DATA_ERROR | 11 |
| NO_SOLUTION_MATHEMATICAL | 9 |
| MODEL_NOT_APPLICABLE | 9 |
| **Total** | **50** |

### F.2 Live campaign (snapshot 20261212, schema v6)

| Final status | Count |
|---|---:|
| SOLVED | 15 |
| SOLVED_OUTSIDE_ECONOMIC_BAND | 5 |
| DATA_ERROR | 12 |
| NO_SOLUTION_MATHEMATICAL | 9 |
| MODEL_NOT_APPLICABLE | 9 |
| **Total** | **50** |

The difference is **COST**: frozen gap 0.402730 → outside band;
live gap 0.558067 → DATA_ERROR. This is a snapshot-sensitive threshold
boundary, not a stable economic conclusion.

---

## G. Fifteen SOLVED audits (frozen campaign)

All frozen rows have `price_qualification = unverifiable` because the frozen
cache has no `price_timestamp`. The live 20261212 cache has a genuine
`price_timestamp` for all 15 and reports `qualified`. All rows have
`evidence_qualification = UNAVAILABLE_NO_EVIDENCE` on both paths.

| Ticker | Business | Revenue | Base FCF | FCF gap | Implied CAGR | Hist. rev CAGR | Residual | Band | Frozen price | Live price | Economic verdict |
|---|---:|---:|---:|---:|---:|---:|---:|---|---|---|---|
| AVGO | Semiconductor | 89.10B | 30.921B | 0.363384 | 42.534% | 24.378% | 2.0e-15 | [-10%,60%] | unverifiable | qualified | PASS (aggressive) |
| BKNG | ConsumerCyclical | 28.13B | 8.643B | 0.111349 | -1.569% | 16.349% | 2.1e-14 | [-5%,30%] | unverifiable | qualified | PASS |
| COP | Energy | 67.75B | 11.114B | 0.114795 | 9.300% | -9.106% | 4.8e-14 | [-10%,25%] | unverifiable | qualified | PASS (cyclical) |
| CRM | MatureTech | 43.94B | 11.489B | 0.098378 | 11.178% | 9.820% | 2.9e-13 | [-8%,35%] | unverifiable | qualified | PASS |
| CVX | Energy | 225.78B | 34.074B | 0.212001 | 2.493% | -7.853% | 2.8e-16 | [-10%,25%] | unverifiable | qualified | PASS |
| JNJ | Healthcare | 99.34B | 18.171B | 0.402689 | 9.018% | 5.599% | 3.0e-11 | [-5%,35%] | unverifiable | qualified | PASS |
| MCD | ConsumerCyclical | 27.78B | 7.309B | **0.499991** | 21.974% | 5.064% | 8.3e-14 | [-5%,30%] | unverifiable | qualified | **PASS-WITH-CONCERN** |
| NVDA | Semiconductor | 302.97B | 119.765B | 0.234291 | 15.734% | 100.045% | 2.1e-15 | [-10%,60%] | unverifiable | qualified | PASS |
| PFE | Healthcare | 63.62B | 10.678B | 0.222934 | 1.388% | -14.798% | 6.8e-11 | [-5%,35%] | unverifiable | qualified | PASS |
| SLB | Energy | 36.89B | 3.940B | 0.222799 | 0.771% | 8.326% | 6.6e-11 | [-10%,25%] | unverifiable | qualified | PASS |
| UNP | Industrial | 26.36B | 6.694B | 0.339166 | **24.891%** | **-0.492%** | 9.7e-15 | [-5%,25%] | unverifiable | qualified | **PASS-WITH-CONCERN** |
| UPS | Industrial | 91.37B | 6.224B | 0.302166 | 9.139% | -4.040% | 2.7e-16 | [-5%,25%] | unverifiable | qualified | PASS |
| V | FinTech | 45.90B | 21.129B | 0.091381 | 28.457% | 12.023% | 3.3e-13 | [-5%,70%] | unverifiable | qualified | PASS (aggressive) |
| VZ | Telecom | 139.39B | 17.882B | 0.167149 | **7.890%** | **0.329%** | 1.3e-14 | [-3%,10%] | unverifiable | qualified | **PASS-WITH-CONCERN** |
| XOM | Energy | 388.23B | 42.964B | 0.041181 | 4.610% | -6.689% | 3.6e-11 | [-10%,25%] | unverifiable | qualified | PASS |

### G.1 Key observations

1. **All 15 revenue inputs are present and positive.** TTM revenue is between
   1.0× and 1.4× the latest annual, consistent with fiscal-year/TTM alignment.
2. **All 15 base FCF values are positive and finite.**
3. **All 15 FCF gaps were independently recomputed** from
   `|projection_year1 − reported_ttm| / |reported_ttm|`; no mismatch.
4. **All 15 residuals are far below 1e-4.**
5. **All 15 share counts are TTM and equal the market share count**
   (`shares_ttm == shares_mkt`); `shares_reliable=True`.
6. **MCD is a boundary fragility:** gap 0.499991 passes by 9e-6. A tiny data
   change moves it to DATA_ERROR.
7. **UNP, MCD, VZ are economically aggressive within their configured bands.**
   UNP implies 24.891% revenue CAGR against -0.492% historical; MCD 21.974%
   against 5.064%; VZ 7.890% against 0.329%. The gate accepts them because the
   business-type band is wide, not because history supports the rate.
8. **All 15 are not fully qualified:** no M1–M5 evidence context
   (`UNAVAILABLE_NO_EVIDENCE`), and the frozen price basis is unverifiable.
   The live run improves only the price-basis field to `qualified`.

A passing economic gate is therefore **not** a fully qualified production
result.

---

## H. Twelve DATA_ERROR audits (live campaign)

Frozen note: the exact frozen campaign has 11 DATA_ERROR; COST is outside-band
there. The live campaign has 12 because COST’s gap crosses 0.50.

| Ticker | Exact error | Base FCF | FCF gap | Root cause | Genuine invalid? | Approximate instead? | Classification |
|---|---|---:|---:|---|---|---|---|
| AMD | `Data Inconsistent (FCF Caliber)` | 5.057B | 1.057847 | projection/reported FCF mismatch | yes for SOLVED | possible | legitimate refusal; frozen also has no AMD snapshot |
| COST | `Data Inconsistent (FCF Caliber)` | 8.458B | **0.558067** | gap just over 0.50 | not proven | **yes, likely** | **false-rejected candidate** |
| DUK | `Data Inconsistent (FCF Caliber)` | -5.162B | 2.163759 | negative base FCF, capex/OCF 1.447 | yes for SOLVED | possible | legitimate refusal; status severity high |
| GE | `Data Inconsistent (FCF Caliber)` | 8.018B | 0.594144 | projection/reported FCF mismatch | not proven | **yes, possible** | conservative refusal |
| GOOGL | `Data Inconsistent (FCF Caliber)` | -10.662B | 9.841091 | negative base FCF, capex/OCF 0.890 | yes for SOLVED | no | legitimate false-SOLVED refusal |
| LIN | `Data Inconsistent (FCF Caliber)` | 4.945B | 0.791348 | projection/reported FCF mismatch | not proven | possible | conservative refusal |
| META | `Data Inconsistent (FCF Caliber)` | 1.706B | 32.846526 | heavy capex, tiny base | yes for SOLVED | no | legitimate false-SOLVED refusal |
| MSFT | `Data Inconsistent (FCF Caliber)` | 47.401B | 1.443582 | projection/reported FCF mismatch | yes for SOLVED | no | legitimate false-SOLVED refusal |
| NFLX | `Data Inconsistent (FCF Caliber)` | 10.835B | 1.502912 | D&A/content amortisation mismatch | yes for SOLVED | possible | conservative refusal |
| NKE | `Data Inconsistent (FCF Caliber)` | 1.417B | 2.014110 | projection/reported FCF mismatch | not proven | possible | conservative refusal |
| ORCL | `Data Inconsistent (FCF Caliber)` | -33.534B | 1.308659 | negative base FCF, capex/OCF 1.612 | yes for SOLVED | no | legitimate false-SOLVED refusal |
| WMT | `Data Inconsistent (FCF Caliber)` | 13.509B | 0.771547 | projection/reported FCF mismatch | not proven | possible | conservative refusal |

No current DATA_ERROR is a false SOLVED. Several are **possible false
rejected** if the projection FCF is economically valid and only the reported
FCF convention differs (COST most clearly; GE/LIN/NFLX/NKE/WMT next).

---

## I. Five SOLVED_OUTSIDE_ECONOMIC_BAND audits (frozen)

| Ticker | Base FCF | FCF gap | Implied CAGR | Band | Residual | Assessment |
|---|---:|---:|---:|---|---:|---|
| CAT | 9.616B | 0.069310 | 30.240% | [-5%,25%] | 1.1e-11 | valid root; correctly outside |
| ISRG | 2.763B | 0.062388 | 38.715% | [-5%,35%] | 6.4e-12 | valid root; correctly outside |
| KO | 14.013B | 0.035538 | 16.365% | [-3%,15%] | 5.5e-16 | valid root; correctly outside |
| NUE | 2.498B | 0.471830 | 30.550% | [-15%,25%] | 4.0e-15 | valid root; outside, gap near 0.50 |
| PG | 14.839B | 0.381917 | 17.347% | [-3%,15%] | 5.1e-12 | valid root; correctly outside |

All five have positive base FCF, finite residuals, and mathematically valid
roots. They should **not** be promoted to SOLVED. NUE’s 0.4718 gap is close
enough to the 0.50 threshold that a small data change could move it to
DATA_ERROR.

Frozen COST is also outside-band (19.521%, gap 0.402730); live COST is
DATA_ERROR (gap 0.558067). This is the same threshold fragility.

---

## J. Previous T19 false-SOLVED regression results

### J.1 Direct and routed paths

Independently run with the frozen snapshot:

| Ticker | Direct model | Router | Public CAGR | Rejected CAGR |
|---|---|---|---|---|
| DUK | `Data Inconsistent (FCF Caliber)` | same | None | 0.486510 |
| GOOGL | `Data Inconsistent (FCF Caliber)` | same | None | 0.595577 |
| ORCL | `Data Inconsistent (FCF Caliber)` | same | None | 0.799774 |
| META | `Data Inconsistent (FCF Caliber)` | same | None | 0.574460 |
| MSFT | `Data Inconsistent (FCF Caliber)` | same | None | 0.377159 |

Current `TickerFacts` JSON round-trip and `build_report` also keep these five
as DATA_ERROR.

### J.2 Cached T19 artifact

The pre-gate cached artifact `docs/audit/T19_50_STOCK_TRIAL/raw_facts.json`
replayed through the current report layer produces:

- **GE → SOLVED** (base 8.018B, gap 0.574453, CAGR 0.202140)
- **NKE → SOLVED** (base 1.417B, gap 2.060162, CAGR 0.051423)

This is a **false-SOLVED path** and is the primary blocker.

### J.3 Other cached T19 names

DUK/GOOGL/ORCL/META map to `DATA_QUALITY_WARNING` (not SOLVED) because their
cached band verdict is `DATA_QUALITY_WARNING`; MSFT maps to
`SOLVED_OUTSIDE_ECONOMIC_BAND`. They still expose a rejected CAGR as a
diagnostic value, but they do not claim SOLVED.

---

## K. Test-suite results

### K.1 Full suite

```text
4304 passed, 23 skipped, 1 error in 89.81s
```

The single error is independently reproduced:

```text
scripts/test_phase1_refactoring.py::test_share_count
E   fixture 'ticker' not found
```

Diagnosis: `scripts/test_phase1_refactoring.py` defines
`def test_share_count(ticker: str) -> Dict[str, Any]:` as a helper function.
Pytest collects it as a test because of the `test_` prefix and then requires a
`ticker` fixture. This is a **test-harness/fixture defect**, not a product
regression. It does not reproduce in production code and is independent of the
economic gate. It should still be fixed before release (rename to
`_share_count` or exclude `scripts/` from collection).

### K.2 Static checks

| Check | Result |
|---|---|
| `python -m py_compile` on changed production/test files | PASS |
| `git diff --check` | PASS |
| `ruff check` | **NOT RUN — ruff not installed** |
| `pyright` | **NOT RUN — not installed** |

No packages were installed; the audit was read-only.

### K.3 Skipped tests and significance

| Skip | Reason | Significance |
|---|---|---|
| `tests/stress/test_t09_solved_eligibility.py:179` | MSFT did not solve under this snapshot; wiring untestable | The solved-eligibility wiring test no longer exercises MSFT; should be moved to a currently solved name |
| `tests/test_bank_ebitda_suppression.py:134` | no frozen AMD snapshot | AMD frozen coverage gap; same gap causes AMD frozen DATA_ERROR |
| `tests/test_classification_identity.py` (5 + 4) | optional `lightgbm` missing | ML path is not exercised; rule-classifier fallback is used |
| `tests/test_ml_classifier.py` (10) | optional `lightgbm` missing | ML model behavior unverified in this environment |
| `tests/test_growth_direction.py:64` | criterion declined this point | Expected conditional skip; not a product failure |
| `tests/test_reverse_dcf_two_layer_band.py:139,212` | fixture does not bracket a root / no root on perturbed base | Conditional fixture skips; boundary-band coverage is incomplete |

The ML skips are optional-dependency skips, not hidden failures. They do mean
the ML classification path was not verified in this run.

---

## L. T20 architecture gap assessment

The T20 contract is documentation-only at Revision 22; Phase 2 is explicitly
blocked. The current economic gate is not a substitute for the T20
Qualification Contract.

| T20 requirement | Classification | Evidence |
|---|---|---|
| Mandatory M1–M5 evidence qualification | **PARTIALLY IMPLEMENTED** | M1–M4 modules and tests exist; M5 Phase 1A composer exists; default Reverse DCF has no `qualification_context`, so all 15 report `UNAVAILABLE_NO_EVIDENCE` |
| Price Basis Qualification | **IMPLEMENTED BUT NOT VERIFIED** | `analysis/price_basis_qualification.py` exists; live 15 are `qualified`; frozen 15 are `unverifiable`; report carries the field but does not block UNVERIFIABLE |
| Financial Qualification | **PARTIALLY IMPLEMENTED** | `analysis/valuation_qualification.py` can qualify inputs when a context is supplied; no production producer wires it into the default path |
| Industry/model compatibility | **IMPLEMENTED AND VERIFIED** | banks/insurers/REITs return `Model Not Applicable (Eligibility)` through direct and routed paths |
| Final Qualification Engine (FQE) | **NOT IMPLEMENTED** | no `FinalQualification`/FQE symbols in source; T20 Phase 2 blocked |
| Enterprise-only qualification | **NOT IMPLEMENTED / N/A** | personal single-user app; no enterprise gating exists |
| Consistent serialization | **PARTIALLY IMPLEMENTED** | `TickerFacts` serializes status/base/gap/band but not `economic_validity` or evidence qualification |
| Public API enforcement | **PARTIALLY IMPLEMENTED** | `ReverseDCFModel` returns SOLVED without a qualification context and records `UNAVAILABLE_NO_EVIDENCE`; no public final-qualification API |
| Fallback-path enforcement | **PARTIALLY IMPLEMENTED** | economic gate runs in the model; no M1–M5 context; synthetic fallback is not qualification-gated |

---

## M. False-SOLVED register

| ID | Ticker / path | Severity | Evidence | Status |
|---|---|---|---|---|
| FS-01 | GE via cached T19 `raw_facts.json` + current `build_report` | **P0** | base 8.018B, gap 0.574453, CAGR 0.202140 → report SOLVED | **reproduced** |
| FS-02 | NKE via cached T19 `raw_facts.json` + current `build_report` | **P0** | base 1.417B, gap 2.060162, CAGR 0.051423 → report SOLVED | **reproduced** |
| FS-03 | UNP current SOLVED | P1 | implied 24.891% vs historical -0.492%; within 25% band | **potential**, not proven false |
| FS-04 | MCD current SOLVED | P1 | implied 21.974% vs historical 5.064%; gap 0.499991 | **potential**, not proven false |
| FS-05 | VZ current SOLVED | P1 | implied 7.890% vs historical 0.329%; within 10% band | **potential**, not proven false |
| FS-06 | DUK/GOOGL/ORCL/META/MSFT direct paths | — | all DATA_INCONSISTENT | **closed** |

FS-01/FS-02 are the blocking false-SOLVED cases. FS-03/04/05 are economic
plausibility concerns; they are not proven false under the current contract
because the configured band accepts them.

---

## N. False-Rejected register

| ID | Ticker | Severity | Evidence | Status |
|---|---|---|---|---|
| FR-01 | COST | P1 | live gap 0.558067 → DATA_ERROR; frozen gap 0.402730 → outside-band; positive base, valid root | **likely false rejected** |
| FR-02 | DUK | P2 | negative base -5.162B; no defensible growth base | legitimate no-SOLVED; DATA_ERROR severity questionable |
| FR-03 | GE | P2 | positive base, gap 0.594144, valid root | possible false rejected; should be APPROXIMATE at most |
| FR-04 | LIN | P2 | positive base, gap 0.791348, valid root | possible false rejected |
| FR-05 | NFLX | P2 | positive base, gap 1.502912; content amortisation mismatch | possible false rejected |
| FR-06 | NKE | P2 | positive base, gap 2.014110, valid root | possible false rejected |
| FR-07 | WMT | P2 | positive base, gap 0.771547, valid root | possible false rejected |
| FR-08 | AMD | P2 | frozen snapshot missing; live gap 1.057847 | frozen coverage defect, live legitimate refusal |
| FR-09 | MSFT/GOOGL/META/ORCL | — | negative base or massive gap | legitimate false-SOLVED refusals |

The 50% threshold is not economically calibrated. It is a policy boundary, not
a proven property of FCF comparability. COST demonstrates that a snapshot
change can move a name from outside-band to DATA_ERROR.

---

## O. Outstanding P0/P1/P2 findings

### P0-1 — Cached/serialized results can resurrect false SOLVED

- **File/function:** `benchmark/report.py::_final_status` (lines 239–288);
  `benchmark/collector.py::TickerFacts` (lines 91–121) and capture block
  (lines 371–382).
- **Reproduction:** `build_report(json.load(open(
  "docs/audit/T19_50_STOCK_TRIAL/raw_facts.json")))` → GE and NKE `SOLVED`.
- **Actual:** GE `SOLVED` with base 8.018B and gap 0.574453; NKE `SOLVED` with
  base 1.417B and gap 2.060162.
- **Expected:** both `DATA_ERROR` / `DATA_INCONSISTENT`, never SOLVED.
- **False ELIGIBLE possible:** **yes**.
- **Remediation:** require serialized `economic_validity.passed is True` (and
  base FCF/gap evidence) before reporting SOLVED; fail closed when the evidence
  is absent. Add a regression using the T19 artifact.

### P0-2 — Economic evidence is not serialized

- **File/function:** `benchmark/collector.py::TickerFacts`; collector capture
  block.
- **Reproduction:** current `raw_facts.json` has no `economic_validity` field;
  `rd_breakdown_keys` contains the key but the value is not captured.
- **Actual:** report cannot distinguish a pre-gate `Solved` record from a
  post-gate economic pass.
- **Expected:** `economic_validity` and `evidence_qualification` travel with
  every serialized row.
- **False ELIGIBLE possible:** **yes**, through P0-1.
- **Remediation:** add `rd_economic_validity` and
  `rd_evidence_qualification` fields to `TickerFacts`; capture
  `bd.get("economic_validity")` and `bd.get("evidence_qualification")`.

### P1-1 — All 15 SOLVED lack M1–M5 evidence qualification

- **File/function:** `models/reverse_dcf.py` qualification block (lines
  1261–1279); `analysis/valuation_qualification.py` exists but no production
  context producer.
- **Reproduction:** direct AVGO (frozen and live) returns
  `evidence_qualification = {"status": "UNAVAILABLE_NO_EVIDENCE", ...}`.
- **Actual:** all 15 report SOLVED without evidence authorization.
- **Expected:** not fully qualified; T20 final qualification should block or
  mark `UNQUALIFIED`.
- **False ELIGIBLE possible:** not a false numerical SOLVED, but a false
  *production qualification* if the label is read as fully qualified.
- **Remediation:** wire M1–M5 context into the public path or introduce a
  separate `QUALIFIED`/`UNQUALIFIED` status.

### P1-2 — Frozen price basis is unverifiable

- **File/function:** `analysis/price_basis_qualification.py::output_qualification`.
- **Reproduction:** all 15 frozen rows have `price_timestamp=None` and
  `price_qualification="unverifiable"`; live rows are `qualified`.
- **Actual:** frozen SOLVED outputs are not price-basis qualified.
- **Expected:** if price basis is unavailable, do not call fully qualified.
- **False ELIGIBLE possible:** no for a definite violation; unverifiable is
  recorded but not blocking.
- **Remediation:** carry the same qualification distinction into the final
  status vocabulary; do not let `SOLVED` imply a verified price.

### P1-3 — Economic band is too wide for mature companies

- **File/function:** `config.py::classify_growth_band` and
  `REVERSE_DCF_BY_TYPE` bands; `models/reverse_dcf.py::_economic_solved_gate`.
- **Reproduction:** UNP implied 24.891% vs historical -0.492%; MCD 21.974% vs
  5.064%; VZ 7.890% vs 0.329%; all `SOLVED_WITHIN_BASE_BAND`.
- **Actual:** SOLVED with economically aggressive implied growth.
- **Expected:** a within-band but history-inconsistent growth should be at
  least APPROXIMATE or outside-band.
- **False ELIGIBLE possible:** **potential**.
- **Remediation:** add a historical-growth or margin-expansion plausibility
  clause; do not rely only on business-type band width.

### P1-4 — 0.50 FCF reconciliation threshold is snapshot-sensitive

- **File/function:** `config.py::ReverseDCFConfig.solved_fcf_reconciliation_tol`
  (line 246); `models/reverse_dcf.py::_economic_solved_gate`.
- **Reproduction:** COST frozen gap 0.402730 (outside-band) vs live gap
  0.558067 (DATA_ERROR); MCD 0.499991 passes by 9e-6.
- **Actual:** a valid solve can be refused by a small data change.
- **Expected:** threshold should be calibrated or accompanied by a
  sensitivity/Approximate path.
- **False ELIGIBLE possible:** no; false-rejection risk.
- **Remediation:** calibrate the tolerance; use `APPROXIMATE` for borderline
  gaps rather than binary DATA_ERROR.

### P2-1 — AMD frozen snapshot missing

- **File/artifact:** `.cache/yahoo_finance/AMD_20261123.json` absent.
- **Reproduction:** frozen collect raises `FrozenSnapshotMissError`.
- **Actual:** AMD DATA_ERROR in frozen campaign; live has data.
- **Expected:** document the missing snapshot or add it.
- **False ELIGIBLE possible:** no; coverage defect.
- **Remediation:** add AMD to the frozen manifest or mark it explicitly
  out-of-universe.

### P2-2 — `scripts/test_phase1_refactoring.py::test_share_count` fixture error

- **File/function:** `scripts/test_phase1_refactoring.py:39`.
- **Reproduction:** pytest collects `def test_share_count(ticker: str)` and
  fails with `fixture 'ticker' not found`.
- **Actual:** 1 error in full suite.
- **Expected:** not collected as a test.
- **False ELIGIBLE possible:** no.
- **Remediation:** rename to `_share_count` or exclude `scripts/` from pytest.

### P2-3 — Skipped MSFT solved-eligibility test

- **File/test:** `tests/stress/test_t09_solved_eligibility.py:179`.
- **Reproduction:** skip reason "MSFT did not solve under this snapshot".
- **Actual:** the solved-eligibility wiring test no longer exercises MSFT.
- **Expected:** use a currently solved name or a synthetic eligible fixture.
- **False ELIGIBLE possible:** no, but coverage gap.

### P2-4 — Optional ML dependency skips

- **File/tests:** `tests/test_ml_classifier.py`,
  `tests/test_classification_identity.py`.
- **Reproduction:** `lightgbm` missing; 19 tests skip.
- **Actual:** ML path unverified; rule fallback used.
- **Expected:** install `requirements-ml.txt` in the validation environment or
  keep the skip explicit.
- **False ELIGIBLE possible:** no direct; classification confidence may differ.

### P2-5 — Duplicate same-period revenue is last-write-wins

- **File/function:** `data/providers.py::_build_statements._add_alias`.
- **Reproduction:** duplicate `annualTotalRevenue` rows for the same
  `period_end` produce one row with the last value (100.0 → 101.0).
- **Actual:** conflicting duplicate facts are silently resolved by input order.
- **Expected:** reject or deterministically resolve with evidence.
- **False ELIGIBLE possible:** no observed; data-integrity risk.

---

## P. Residual risks

1. **50% threshold is policy, not calibration.** It is not derived from a
   distribution of projection-vs-reported FCF gaps.
2. **Business-type bands are wide.** They allow mature companies to carry
   growth rates far above history.
3. **SBC-normalized base FCF** is used for reconciliation while the projection
   uses an operating-margin path; the two are intended to be comparable but the
   equivalence is not independently proven for every sector.
4. **Frozen snapshot lacks price timestamps**, so all frozen SOLVED rows are
   price-basis unverifiable.
5. **No M1–M5 evidence context** in the default path.
6. **Cache migration was manual.** The code rejects v5; the workspace’s
   existing v5 files were migrated to v6 in a prior session, so the workspace
   no longer demonstrates invalidation on those files.
7. **ML path not exercised** because `lightgbm` is absent.
8. **T20 Phase 2 is blocked**; no FQE exists.

---

## Q. Recommended next actions

Narrowly scoped remediation tasks (do not implement in this audit):

1. **R1 (P0):** Add `rd_economic_validity` and
   `rd_evidence_qualification` to `TickerFacts`; capture them in
   `benchmark/collector.py`.
2. **R2 (P0):** In `benchmark/report.py::_final_status`, require
   `economic_validity.passed is True` (and base FCF/gap evidence) before
   returning SOLVED; fail closed when absent. Add a regression using
   `docs/audit/T19_50_STOCK_TRIAL/raw_facts.json` that asserts GE/NKE are not
   SOLVED.
3. **R3 (P1):** Introduce a final qualification status separate from the
   mathematical `SOLVED`; `UNAVAILABLE_NO_EVIDENCE` and `UNVERIFIABLE` price
   must not be presented as fully qualified.
4. **R4 (P1):** Add a historical-growth/margin-expansion plausibility clause
   for within-band solves; review UNP/MCD/VZ.
5. **R5 (P1):** Calibrate `solved_fcf_reconciliation_tol`; provide an
   APPROXIMATE path for borderline gaps such as COST and MCD.
6. **R6 (P2):** Add AMD to the frozen snapshot manifest or document it as
   out-of-universe.
7. **R7 (P2):** Rename `scripts/test_phase1_refactoring.py::test_share_count`
   to `_share_count` or exclude `scripts/` from pytest collection.
8. **R8 (P2):** Move the skipped MSFT solved-eligibility test to a currently
   solved ticker.
9. **R9 (P2):** Install `requirements-ml.txt` in the validation environment or
   accept the explicit ML skips.

---

## R. Authorization decision

**REJECT — BLOCKERS FOUND.**

- The core economic gate is working on the direct model/router path and the
  current live/frozen campaign.
- But a **cached pre-gate result can still be reported as SOLVED** for GE and
  NKE, and the report layer has no economic-evidence requirement.
- The 15 current SOLVED names are not fully qualified under T20: no M1–M5
  evidence, and frozen price basis is unverifiable.
- T20 Phase 2 remains blocked; no Final Qualification Engine exists.

No production source, test, baseline, cache, or existing audit artifact was
modified by this audit. The only write is this report.

**M5 / production qualification is not authorized by this audit.**

---

## S. Reproduction commands used

```text
git branch --show-current
git rev-parse HEAD
git ls-remote origin refs/heads/agent/t18-a03-m5-phase1a-fix2 refs/heads/main
UVE_SNAPSHOT_ID=20261123 UVE_FREEZE_CACHE=1 python - <<'PY' ... collect all 50 ...
python -m pytest -q
python -m pytest -q -rs
python -m pytest scripts/test_phase1_refactoring.py::test_share_count -q
python -m py_compile data/providers.py models/reverse_dcf.py config.py \
  benchmark/report.py reporting/dashboard.py \
  tests/test_provider_revenue_mapping.py tests/test_reverse_dcf_economic_gate.py
git diff --check
python - <<'PY' ... build_report(T19 raw_facts) ...
PY
```

---

**END OF T22 REPORT**
