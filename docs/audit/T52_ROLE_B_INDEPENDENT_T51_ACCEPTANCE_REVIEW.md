# T52 — Role B Independent T51 Acceptance Review

**Reviewer:** Role B (independent financial-data / Reverse DCF / adversarial reviewer).
Not the implementation author.

**Governing rule:** 宁可少一只 SOLVED，也不能多一只错误的 SOLVED.

---

## 1. Verdict

**T51 implementation: ACCEPT.**
The T50 RA-A residual — the sign-blind change-in-NWC **derivation fallback** — is
independently verified **closed**. `_values_close` is removed; `_reconcile_derived_nwc`
applies a signed policy (opposite non-zero signs and zero-vs-non-zero → `SIGN_MISMATCH`;
same sign → the 1% tolerance applied only after sign consistency; non-finite / malformed /
missing derivation → refusal). A sign-flipped NWC (no SEC NWC fact) is now refused
(`RECONCILIATION_REFUSED`) on the production ingestion path; the matching-sign value still
reconciles (`EVIDENCE_READY_UNQUALIFIED`, never `QUALIFIED`).

**Production readiness: BLOCKED** (separate decision; see §8).
**M5: PROHIBITED** (separate decision; see §9).

No production source was modified (two mutation probes applied and fully restored,
md5-verified); no existing test modified; no commit / push / merge / PR / deploy; no key
provisioned; frozen trial data unchanged.

---

## 2. Repository integrity

| Item | Value |
|---|---|
| Repository | `felixwongyh/telegram-stock-valuation-engine` |
| Branch | `agent/t18-a03-m5-phase1a-fix2` |
| HEAD | `4f617bc` — "fix: enforce signed SEC debt validation (T45 accepted)" (unchanged) |
| Shallow clone | yes |
| Working tree | dirty: T47+T49+T51 uncommitted (nothing committed/pushed/merged/deployed) |
| M5 started | **no** |

**T51 changes (actual diff inspected):**

| File | Kind | Change |
|---|---|---|
| `analysis/evidence_context_builder.py` | modified (cumulative T47+T49+T51: 203/27) | import `DEFAULT_RECONCILIATION_TOLERANCE`/`_ABS_FLOOR`; remove `_values_close`; add `_reconcile_derived_nwc` (signed); route NWC fallback through it |
| `tests/test_t51_nwc_derivation_sign_consistency.py` | new | 30 tests |
| `docs/audit/T51_ROLE_A_NWC_DERIVATION_SIGN_FIX.md`, `T51_PROGRESS.md` | new | records |
| `CHANGELOG.md` | modified | T51 entry |

`analysis/metric_reconciliation.py` is **unchanged by T51** (`git diff --stat` = 96/10, the
T49 change). `_SIGN_POLICY` still maps all **17** metrics; capex = `magnitude`, operating
income = `signed`, revenue = `non_negative` — T49 controls intact.

---

## 3. Files and functions inspected

- `analysis/evidence_context_builder.py`: `_reconcile_derived_nwc` (760–846),
  `reconcile_annual_history_for_context` NWC fallback (963–984), `_derive_annual_nwc` (750),
  `_annual_refusal`.
- `analysis/metric_reconciliation.py`: `MetricReconciliationStatus`, `_SIGN_POLICY`,
  `sign_policy`, `reconcile_metric` (T49; unchanged).
- `data/nwc_utils.py`: `infer_change_in_nwc`, `effective_tax_rate`, `capex_cash_outflow`.
- `analysis/sec_evidence_ingestion.py`: `SecIngestionResult.qualified`.
- `tests/test_t51_nwc_derivation_sign_consistency.py`.

---

## 4. RA-A independent verification — signed comparison

### 4.1 Direct `_reconcile_derived_nwc` (independently reproduced)

| Provider | Derived | Expected | Actual |
|---|---|---|---|
| +X | −X | REFUSED | `SIGN_MISMATCH` ✓ |
| −X | +X | REFUSED | `SIGN_MISMATCH` ✓ |
| +X | +X | RECONCILE | `RECONCILED` ✓ |
| −X | −X | RECONCILE | `RECONCILED` ✓ |
| 0 | 0 | RECONCILE | `RECONCILED` ✓ |
| 0 | +X | REFUSED | `SIGN_MISMATCH` ✓ |
| 0 | −X | REFUSED | `SIGN_MISMATCH` ✓ |
| +X | +X·1.005 (within 1%) | RECONCILE | `RECONCILED` ✓ |
| +X | +X·1.5 (outside 1%) | REFUSE | `MATERIAL_DIVERGENCE` ✓ |
| −X | −X·1.005 (within 1%) | RECONCILE | `RECONCILED` ✓ |
| NaN provider | X | REFUSE | `UNAVAILABLE` ✓ |
| X | +inf derived | REFUSE | `UNAVAILABLE` ✓ |
| X | None derived | REFUSE | `None` (→ `reconcile_metric(provider, None)` → UNAVAILABLE) ✓ |
| X | "abc" derived | REFUSE | `UNAVAILABLE` ✓ |

The implementation never uses absolute magnitudes to accept a sign disagreement.

### 4.2 Production ingestion path (real `ingest_sec_evidence` + real reconciler)

No SEC NWC fact (derivation fallback), two annual periods, `free_cash_flow` present:

| Provider NWC | Derived | Result |
|---|---|---|
| `+derived` (25e9) | 25e9 | `EVIDENCE_READY_UNQUALIFIED`, `qualified=False` ✓ |
| `−derived` (sign flip) | 25e9 | **`RECONCILIATION_REFUSED`**, `qualified=False` ✓ |

This is the exact T50 gap; it is now refused. **RA-A: independently verified CLOSED.**

---

## 5. NWC derivation formula (independently derived)

`data/nwc_utils.py`:
```
NOPAT          = operating_income × (1 − effective_tax_rate)
capex_outflow  = −|capex|
change_in_nwc  = NOPAT + D&A + capex_outflow − FCF
```
`effective_tax_rate` = `income_tax / operating_income` when `0 ≤ tr ≤ 0.50` (else the
configured default). Independent numeric check: `operating_income=30e9`, `income_tax=6e9`
→ tr=0.20 → NOPAT=24e9; `D&A=5e9`; `capex=4e9` → capex_outflow=−4e9; `FCF=0` →
`change_in_nwc = 24 + 5 − 4 − 0 = 25e9`. The implementation returns `25e9`. The formula is
the algebraic inversion of the FCF identity; the derivation is a pure function of the
provider's own bound inputs (compatible periods/units; no annual/YTD/TTM mixing introduced).
The defect was the **comparison**, not the formula; the formula is unchanged. Correct.

---

## 6. Tolerance and input validity

- Tolerance constants `DEFAULT_RECONCILIATION_TOLERANCE` (1%) and `DEFAULT_RECONCILIATION_ABS_FLOOR`
  ($1e6) are imported from `metric_reconciliation`; the tolerance is applied **only after**
  sign consistency (`rel = |p−d|/max(|p|,|d|,1e6)`); a sign flip cannot be made acceptable by
  tolerance (it is refused before the tolerance step). Boundary behaviour deterministic
  (§4.1: 1.005× reconciles, 1.5× refuses).
- Input validity (refused, fail-closed): NaN provider → `UNAVAILABLE`; ±inf derived →
  `UNAVAILABLE`; malformed derived ("abc") → `UNAVAILABLE`; `None` derived (missing
  derivation inputs, e.g. no operating income) → `None` → UNAVAILABLE; overflow
  (`operating_income=1e308`) → derived `inf` → `UNAVAILABLE`. Bool provider values are
  rejected upstream by the RA-B loop (unchanged).
- **LOW observation (non-issue):** `_reconcile_derived_nwc` does `p = float(provider_value)`
  without a local try/except (only `derived` is guarded). The single caller passes `raw_f`,
  already validated finite by the RA-B loop, so this is unreachable in practice. Not a defect.

---

## 7. Metric-policy isolation (T49 controls intact)

- `_SIGN_POLICY`: **17/17** `CanonicalMetric` mapped; `CAPEX` = `magnitude`, `OPERATING_INCOME`
  = `signed`, `REVENUE` = `non_negative`, `DEPRECIATION_AMORTIZATION` = `non_negative`.
- `reconcile_metric` unchanged by T51 (diff stat 96/10 = T49). CapEx-only magnitude exception,
  revenue/OI/tax/debt/cash policies all unchanged.
- Consolidated regression **384 passed** (T51 30 + T49 54 + accepted controls 300), covering
  T33/T35/T37×5/T39/T41/T43/T47×3/T18-a04 and T49. No prior control weakened or reclassified.

---

## 8. End-to-end qualification boundary

| Boundary | Result |
|---|---|
| NWC derivation sign flip (production ingestion) | `RECONCILIATION_REFUSED`, `qualified=False` |
| `SecIngestionResult.qualified` | structurally `False` (property `return False`) |
| `build_qualification_context` with no evidence | `UNAVAILABLE_NO_EVIDENCE` |
| `_derive_annual_nwc` callers | single caller in `reconcile_annual_history_for_context` (no bypass) |
| Test-only signer / fixture creating production qualification | No — production path supplies no context; signer `UNAVAILABLE_NO_KEY`; production-mode rejects test-signed contexts |
| Serialization restoring a refused result to SOLVED | No — refusal is in the annual reconciliation report; the result stays `RECONCILIATION_REFUSED` |

An NWC sign mismatch cannot become qualified downstream: the ingestion returns unqualified,
and the production path builds no context (`UNAVAILABLE_NO_EVIDENCE`). No current
false-SOLVED; the derivation-path gap is now closed (not merely latent).

---

## 9. Regression results and failure classification

| Batch | Result |
|---|---|
| T51 (`test_t51_nwc_derivation_sign_consistency.py`) | **30 passed** |
| Consolidated (T51 30 + T49 54 + accepted controls 300) | **384 passed** |
| Non-stress RA-5 (non_finite_chain, false_solved_prevention, share_class_basis_gate, reporting_integrity_repair, mutation_guards) | **22 failed / 200 passed** |
| Stress t02 + t06 + t05 + t11 | **11 failed / 42 passed** |
| Stress t10 (`test_unmutated_copy_passes_baseline`) | **1 failed** (known baseline; see note) |

Total **34 failed** — identical to the T42/T44/T46/T48/T50 RA-5 set (same names); none in any
T51 or touched suite; classification = pre-existing baseline (stale T37/T39 status-string
expectations), not T51 regressions. Skipped tests were not counted as passed.

**Note on t10:** re-running `tests/stress/test_t10_mutation.py` in this environment triggered
the known host restart ("A restart occurred while this tool was in progress…") — the same
memory-pressure harness behaviour recorded in T48/T50. The file is unchanged by T51 and its
single failure (`test_unmutated_copy_passes_baseline`) is the known RA-5 baseline item; it
was previously reproduced in T48 and T50. The 22 + 11 + 1 = 34 total is consistent.

---

## 10. Mutation verification (applied, tested, restored, md5-verified)

| Mutation | Result |
|---|---|
| A — remove the NWC sign-consistency check | **6** T51 tests fail (sign flips become `MATERIAL_DIVERGENCE` instead of `SIGN_MISMATCH`; value still refused) |
| B — restore old absolute-magnitude comparison (`abs(abs(p)−abs(d))`) | **7** T51 tests fail (sign flips reconcile) |

Both reverted: `md5sum -c` OK (`evidence_context_builder.py` = `6b49d8b8…`); no `T52-MUTATION`
markers; `git diff --stat` unchanged (203/27). The T51 report stated 4 and 3 failures
respectively; the exact counts differ because the mutation scope differs, but the tests are
demonstrably effective (they fail when the guard is removed). No production mutation left behind.

---

## 11. Frozen 50-stock regression trial

Snapshot `20261212`, cutoff `2026-12-12T23:59:59Z`, same universe/price basis/model config:

| Status | Count |
|---|---:|
| Solver-Solved | **19** |
| FCF Reconciliation Uncertainty | 9 |
| No Solution In Range | 9 |
| Routed out (None) | 9 |
| Negative Base FCF | 3 |
| Historical Input Unverified | 1 |
| Errors | 0 |

Identical to T45/T47/T48/T50. **Final-qualified SOLVED: 0** (no production evidence context).
The trial exercises no SEC ingestion and no signer, so it does not prove production
qualification — it only confirms T51 did not change solver behaviour. No new SOLVED without
valid production evidence.

---

## 12. Findings

| ID | Severity | File / function | Reproduction | Expected | Actual | False SOLVED today? | Correction |
|---|---|---|---|---|---|---|---|
| F1 | — (closed) | `evidence_context_builder._reconcile_derived_nwc` | sign flip NWC, no SEC fact, production ingest | refuse | `RECONCILIATION_REFUSED` | No (unqualified) | none |
| F2 | — (closed) | same | direct sign table (§4.1) | per table | matches | No | none |
| F3 | — (closed) | same | NaN/inf/None/malformed/missing/overflow | refuse | `UNAVAILABLE`/None | No | none |
| F4 | — (closed) | same | 1.005× / 1.5× | reconcile / refuse | reconcile / `MATERIAL_DIVERGENCE` | No | none |
| F5 | — (closed) | `metric_reconciliation._SIGN_POLICY` | inspect 17 metrics | unchanged | 17/17; capex magnitude | No | none |
| F6 | — (closed) | `SecIngestionResult.qualified`, `build_qualification_context` | no evidence | unqualified | `False` / `UNAVAILABLE_NO_EVIDENCE` | No | none |
| F7 | LOW (non-issue) | `_reconcile_derived_nwc` `p=float(provider_value)` | pass a malformed provider | refuse | caller passes validated `raw_f`; unreachable | No | optional try/except for defence-in-depth |
| F8 | LOW (report accuracy) | T51 report §5 mutation counts (4/3) | reproduce | — | observed 6/7 | No | correct the report counts (cosmetic) |

No finding can cause a false SOLVED today. The T50 RA-A residual is closed.

---

## 13. Production readiness (separate decision)

**BLOCKED.** Unchanged, out of T51 scope:

1. M3 annual-concept mapping composer / complete point-in-time evidence composer — **absent**.
2. TTM SEC extraction and balance-sheet SEC extraction — **not built**.
3. Production evidence-ingestion wiring (`telegram_bot`/`collector` call `build_qualification_context`
   with no evidence → `UNAVAILABLE_NO_EVIDENCE`) — **not wired**.
4. Production signer provisioning — **`UNAVAILABLE_NO_KEY`**.
5. RA-5 — 34 pre-existing baseline failures.

Acceptance of T51 is **not** production readiness.

---

## 14. M5 decision

**M5 remains PROHIBITED.** T51 implementation is accepted, but production ingestion,
qualification and evidence requirements are not independently accepted (no M3 composer, no
TTM/BS extraction, no signer, no wiring). The governing rule forbids starting M5.

---

## 15. Files inspected / changed

- **Inspected:** `analysis/evidence_context_builder.py`, `analysis/metric_reconciliation.py`,
  `data/nwc_utils.py`, `analysis/sec_evidence_ingestion.py`,
  `tests/test_t51_nwc_derivation_sign_consistency.py`,
  `docs/audit/T51_ROLE_A_NWC_DERIVATION_SIGN_FIX.md`, `T51_PROGRESS.md`.
- **Changed by this audit:** only the new report
  `docs/audit/T52_ROLE_B_INDEPENDENT_T51_ACCEPTANCE_REVIEW.md` (and `docs/audit/T52_PROGRESS.md`
  recovery note). No production source, no existing test. Two mutation probes were applied to
  `evidence_context_builder.py` and restored byte-for-byte (md5 verified, no markers, diff
  stat unchanged).

---

## 16. Three separate decisions

1. **T51 implementation: ACCEPT.**
2. **Production readiness: BLOCKED.**
3. **Authorization to start M5: NO.**

---

### Test commands and results

```
pytest tests/test_t51_nwc_derivation_sign_consistency.py                                      -> 30 passed
pytest <T51 + T49 + T33/T35/T37×5/T39/T41/T43/T47×3/T18-a04>                                  -> 384 passed
pytest <5 non-stress failing files>                                                          -> 22 failed / 200 passed
pytest tests/stress/test_t02 t06 t05 t11                                                      -> 11 failed / 42 passed
pytest tests/stress/test_t10                                                                  -> 1 failed (known; host restart on re-run)
/tmp/t52_direct.py (sign table)            -> SIGN_MISMATCH/RECONCILED/MATERIAL_DIVERGENCE per §4.1
/tmp/t52_prod.py (production NWC)          -> +derived accepted; -derived (sign flip) RECONCILIATION_REFUSED
mutation A (remove sign check)             -> 6 T51 tests fail (restored)
mutation B (old abs-magnitude)             -> 7 T51 tests fail (restored)
/tmp/t52_trial.py (frozen 50)              -> 19 Solved / 9 FCF / 9 NoSolution / 3 NegBase / 1 Hist / 9 None; 0 errors
```

**Report SHA256:** recorded below (of the body above).

**Report SHA256 (of the body above):** `8b90970c7a139d962c043c94e3498bc9a08deac6347aba1f9ba6e74578f6335c`
