# T50 — Role B Independent T49 Acceptance Review

**Reviewer:** Role B (independent financial-data / Reverse DCF / adversarial reviewer).
Not the implementation author.

**Governing rule:** 宁可少一只 SOLVED，也不能多一只错误的 SOLVED.

**T49 implementation verdict: ACCEPT WITH REQUIRED AMENDMENTS.**

**RA-B is independently verified fully closed.** Every invalid provider annual value —
`None`, NaN, `+inf`, `-inf`, malformed string, bool, all-NaN snapshot, `< 2` periods, empty
input — is refused (`RECONCILIATION_REFUSED`), never a vacuous `ok=True`.

**RA-A is only partially closed.** The `reconcile_metric` path (SEC annual fact present)
is correctly sign-aware (`SIGN_MISMATCH` / `IMPLAUSIBLE_VALUE` / capex-only `MAGNITUDE`).
But the **change-in-NWC derivation fallback** — used when the SEC facts carry no NWC fact —
still compares with the sign-blind helper `_values_close` (`abs(abs(a)-abs(b))`). A
**sign-flipped change-in-NWC is accepted** (`EVIDENCE_READY_UNQUALIFIED`). The T49 report
claims RA-A is "FIXED"; that is an **overstatement**: the derivation path is untouched and
untested by T49.

No *current* false-SOLVED results: the ingestion returns `EVIDENCE_READY_UNQUALIFIED`
(`qualified` is structurally `False`) or `RECONCILIATION_REFUSED`, and the production path
returns `UNAVAILABLE_NO_EVIDENCE`. But the derivation-path sign-blindness is a **latent
critical blocker** for production wiring.

**Production Readiness verdict: BLOCKED.** **M5 must not start.**

No production source was modified (two mutation probes were applied and fully restored,
md5-verified); no existing test modified; no commit / push / merge / PR / deploy; no key
provisioned; frozen trial data unchanged.

---

## 1. Repository integrity and baseline

| Item | Value |
|---|---|
| Repository | `felixwongyh/telegram-stock-valuation-engine` |
| Branch | `agent/t18-a03-m5-phase1a-fix2` |
| HEAD | `4f617bc` — "fix: enforce signed SEC debt validation (T45 accepted)" (unchanged) |
| Shallow clone | yes |
| Working tree | dirty: T47+T49 uncommitted (nothing committed/pushed/merged/deployed) |
| M5 started | **no** |

**T49 changes (actual diff inspected, not just the report):**

| File | Kind | Change |
|---|---|---|
| `analysis/metric_reconciliation.py` | modified (+106/−… ) | `MetricReconciliationStatus.SIGN_MISMATCH`; `_SignPolicy` enum; `_SIGN_POLICY` (17 metrics); `sign_policy()`; policy-aware step 8 in `reconcile_metric` |
| `analysis/evidence_context_builder.py` | modified (+122/−…) | `_annual_refusal()`; `reconcile_annual_history_for_context` loop: explicit missing/malformed/non-finite refusals; `<2` and empty refusals |
| `tests/test_t49_annual_reconciliation_hardening.py` | new | 54 tests |
| `CHANGELOG.md`, `docs/audit/T49_…md` | modified/new | records |

`git diff --stat` = 206 insertions / 22 deletions across the two production files. No model,
solver, WACC, bridge, routing, dashboard, ingestion, or signer code changed. T47 files remain
untracked (not reverted). No unrelated production change.

---

## 2. Files and functions inspected

- `analysis/metric_reconciliation.py`: `MetricReconciliationStatus`, `_SignPolicy`,
  `_SIGN_POLICY`, `sign_policy()`, `reconcile_metric` (concept/period/fiscal preconditions +
  policy-aware value comparison), `detect_operating_income_substitution`.
- `analysis/evidence_context_builder.py`: `reconcile_annual_history_for_context`,
  `_annual_refusal`, `_values_close`, `_derive_annual_nwc`, `ANNUAL_MATERIAL_METRICS`,
  `_ANNUAL_FIELD`, `_annual_sec_observations`, `build_qualification_context`,
  `reconcile_material_metrics_for_context`, `reconcile_balance_sheet_for_context`.
- `analysis/sec_evidence_ingestion.py`: `SecIngestionResult.qualified`, `ingest_sec_evidence`.
- `data/nwc_utils.py`: `infer_change_in_nwc`.
- `tests/test_t49_annual_reconciliation_hardening.py`.

---

## 3. RA-A — independent sign-policy audit

### 3.1 Policy coverage (independently verified)

`_SIGN_POLICY` maps **all 17** `CanonicalMetric` values (`sign_policy(m)` returns non-`None`
for every metric; no unmapped metric can reach the magnitude branch). Unmapped → 
`CONCEPT_UNRECOGNISED` (refuse). No metric can silently default to magnitude matching.

### 3.2 Direct `reconcile_metric` semantics (code read)

- `SIGNED` (operating income, pretax, net income, income tax, change-in-NWC): non-zero
  opposite signs → `SIGN_MISMATCH`; equal-sign → `|p−s|/max(|p|,|s|)`.
- `NON_NEGATIVE` (revenue, D&A, gross debt, cash, …): provider or SEC `< 0` → `IMPLAUSIBLE_VALUE`.
- `MAGNITUDE` (**capex only**): `| |p|−|s| |`.

### 3.3 Production annual-path reproduction (real `ingest_sec_evidence` + real reconciler)

| Mutation (provider value; SEC fact unchanged) | Result | Correct? |
|---|---|---|
| revenue ×−1 (sign flip) | `RECONCILIATION_REFUSED` | ✓ (NON_NEGATIVE) |
| operating_income ×−1 | `RECONCILIATION_REFUSED` | ✓ (SIGNED) |
| income_tax ×−1 | `RECONCILIATION_REFUSED` | ✓ (SIGNED) |
| change_in_nwc ×−1 (**SEC NWC fact present**) | `RECONCILIATION_REFUSED` | ✓ (SIGNED) |
| capex ×−1 | `EVIDENCE_READY_UNQUALIFIED` | ✓ (documented MAGNITUDE exception) |
| **change_in_nwc = −derived, NO SEC NWC fact (derivation path)** | **`EVIDENCE_READY_UNQUALIFIED`** | **✗ sign-blind** |
| change_in_nwc = +derived, NO SEC NWC fact (derivation path) | `EVIDENCE_READY_UNQUALIFIED` | ✓ |

### 3.4 Finding — RA-A **partially closed** (NWC derivation path sign-blind)

`reconcile_annual_history_for_context` (line ~888) verifies change-in-NWC by its derivation
`infer_change_in_nwc(stmt)` (NOPAT + D&A + capex − FCF) when the SEC facts carry **no** NWC
fact, and compares with:

```python
def _values_close(a, b, *, tolerance=0.01, abs_floor=1e6):
    denom = max(abs(a), abs(b), abs_floor)
    return abs(abs(a) - abs(b)) / denom <= tolerance      # sign-blind
```

A provider `change_in_nwc` that is the **sign flip** of the derivation (inflow vs outflow)
matches on absolute magnitude and is accepted. This is the same `abs(abs(..)-abs(..))`
defect RA-A targets, surviving on the one path RA-A did not touch. `_values_close` is used
**only** at this line (grep: 2 references — definition + single use). The T49 test file
contains **no** reference to `derivation`, `_values_close`, `infer_change_in_nwc`, or
`free_cash_flow` — the path is untested.

**Severity / scope:** bounded — only change-in-NWC, only when the SEC payload has no NWC
fact, and only the derivation fallback. It does **not** produce a current qualified SOLVED
(ingestion `qualified` is always `False`; production `UNAVAILABLE_NO_EVIDENCE`), but it is a
**latent** false-SOLVED path (the model consumes `change_in_nwc` in the FCF projection, so a
flipped sign yields the wrong marginal-NWC ratio).

### 3.5 CapEx exception (independently verified)

The `MAGNITUDE` policy is applied **only** to `CAPEX`; `capex ×−1` reconciles (documented
provider-outflow vs SEC-payment convention), while `capex ×1.5` → `MATERIAL_DIVERGENCE`.
No other metric inherits magnitude matching (§3.1 exhaustive map). Non-finite/missing capex
is refused by RA-B (§4). Correct.

---

## 4. RA-B — non-finite / missing audit (independently verified fully closed)

Production annual path (`ingest_sec_evidence` → real `reconcile_annual_history_for_context`):

| Input | Result |
|---|---|
| revenue = NaN | `RECONCILIATION_REFUSED` |
| revenue = +inf | `RECONCILIATION_REFUSED` |
| revenue = None | `RECONCILIATION_REFUSED` |
| revenue = "abc" (malformed) | `RECONCILIATION_REFUSED` |
| revenue = True (bool) | `RECONCILIATION_REFUSED` |
| all six drivers = NaN | `RECONCILIATION_REFUSED` |
| only ONE annual period | `RECONCILIATION_REFUSED` (`ANNUAL_HISTORY_INSUFFICIENT`) |
| empty annual_income | `RECONCILIATION_REFUSED` |

The loop no longer `continue`s on a non-finite/missing value; it appends an explicit refusal
(`ANNUAL_METRIC_MISSING` / `_MALFORMED` / `_NON_FINITE`). `all([])` vacuity is closed by the
`<2` and zero-row refusals. Validation occurs before conversion to `MetricObservation`, so no
normalization/fallback can hide an invalid input. **RA-B: independently verified closed.**

---

## 5. End-to-end qualification-boundary audit

| Boundary | Result |
|---|---|
| `SecIngestionResult.qualified` | structurally `False` (property returns `False`; unchanged by T49) |
| Sign-flip (SEC-fact path) | `RECONCILIATION_REFUSED`, `qualified=False` |
| RA-B invalid snapshot | `RECONCILIATION_REFUSED`, `qualified=False` |
| NWC derivation sign flip | `EVIDENCE_READY_UNQUALIFIED`, `qualified=False` (gap returns unqualified, not QUALIFIED) |
| Positive path | `EVIDENCE_READY_UNQUALIFIED` (never `QUALIFIED`) |
| `build_qualification_context` with no evidence/snapshot/observations | `UNAVAILABLE_NO_EVIDENCE` (`NO_EVIDENCE_CONTEXT`) |
| Test-only signing/fixtures mistaken for production evidence | No — production path supplies no context; signer `UNAVAILABLE_NO_KEY`; production-mode rejects test-signed contexts (T47/T48 verified) |

No exception handler converts a refusal into success; a refusal cannot become qualified
evidence downstream because the ingestion result is never qualified and the production path
builds no context. The NWC derivation gap is **latent** (returns unqualified), not a current
qualified SOLVED.

---

## 6. Regression tests and failure classification

| Batch | Result |
|---|---|
| T49 suite (`test_t49_annual_reconciliation_hardening.py`) | **54 passed** |
| Accepted controls (T33, T35, T37×5, T39, T41, T43, T47×3, T18-a04) | **300 passed** |
| Non-stress RA-5 (non_finite_chain, false_solved_prevention, share_class_basis_gate, reporting_integrity_repair, mutation_guards) | **22 failed / 200 passed** |
| Stress t02 + t06 + t05 + t11 | **11 failed / 42 passed** |
| Stress t10 (`test_unmutated_copy_passes_baseline`) | **1 failed / 17 passed** |

Total **34 failed** — identical to the T42/T44/T46/T48 RA-5 set (same names). None are T49
files; no new failure. Classification: **pre-existing baseline failures** (stale T37/T39
status-string expectations), not T49 regressions, not environment/dependency failures.

**Mutation verification (applied, tested, restored, md5-verified):**
- Mutation 1 — disable the `SIGN_MISMATCH` check → **6** T49 tests fail (tests effective).
  (The T49 report stated 2; the exact count differs because the mutation scope differs, but
  the tests are demonstrably effective.)
- Mutation 2 — restore the old `if not finite: continue` silent-skip → **18** T49 tests fail
  (per-driver non-finite tests effective).
- After restore: `md5sum -c` OK for both files; no `T50-MUTATION` markers; `git diff --stat`
  unchanged (206/22).

---

## 7. Frozen 50-stock regression trial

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

Matches T45/T47/T48 exactly. **Final-qualified SOLVED: 0** (no production evidence context;
0/50). The trial exercises no SEC ingestion and no signer, so it **does not** prove
production qualification correctness — it only confirms T49 did not change solver behavior.
No new SOLVED appeared without valid production evidence.

---

## 8. Large-file / modularization assessment (recommendation only — no split performed)

| File | Lines | Responsibilities |
|---|---:|---|
| `analysis/final_qualification.py` | 1728 | final qualification, execution lifecycle, serialization/revalidation |
| `analysis/evidence_context_builder.py` | 1612 | context construction, validation, provenance/attestation, annual/material/balance-sheet reconciliation |
| `analysis/metric_reconciliation.py` | 1115 | concept→metric table, metric definitions, reconciliation, sign policy, debt selection |

`evidence_context_builder.py` and `metric_reconciliation.py` each hold several independent
responsibilities and are the most likely to contribute to large-context / output-size
pressure (one host restart occurred in T48 during a long `t10` run, not necessarily
file-size related). **Possible** topic boundaries: (a) SEC fact extraction/normalization,
(b) annual metric selection, (c) metric reconciliation + sign policy, (d) qualification
context construction, (e) evidence provenance/verification. **Caveats:** `wacc.py` already
needed a lazy import to avoid a `models.dcf → valuation.wacc → analysis → … → models.dcf`
cycle; a naive split of `evidence_context_builder.py` risks new cycles. Any split must
preserve import paths/public interfaces and pass behavior-equivalence tests. **Recommendation:
not required for T49 acceptance; consider only if it demonstrably reduces execution failures.**
Do not split during T50.

---

## 9. Remaining production blockers

1. **RA-A remainder (this audit):** make the change-in-NWC **derivation** path sign-aware
   (`_values_close` → signed comparison, or route the derivation through the `SIGNED`
   policy). Add a regression test (sign-flipped NWC with no SEC NWC fact → refused).
2. **M3** production concept-mapping composer / complete point-in-time evidence composer.
3. **TTM + balance-sheet SEC extraction/reconciliation** (T48 §7/§11).
4. **Production signer provisioning** + production ingestion wiring.
5. **RA-5** 34 stale failures (separate maintenance).

---

## 10. Exact files inspected / changed

- **Inspected:** `analysis/metric_reconciliation.py`, `analysis/evidence_context_builder.py`,
  `analysis/sec_evidence_ingestion.py`, `analysis/production_signer.py`, `data/nwc_utils.py`,
  `tests/test_t49_annual_reconciliation_hardening.py`, `tests/test_t47_*`,
  `docs/audit/T49_ROLE_A_ANNUAL_RECONCILIATION_HARDENING.md`.
- **Changed by this audit:** only the new report
  `docs/audit/T50_ROLE_B_INDEPENDENT_T49_ACCEPTANCE_REVIEW.md`. No production source, no
  existing test. (Two mutation probes were applied to `metric_reconciliation.py` /
  `evidence_context_builder.py` and restored byte-for-byte — md5 verified, no markers, diff
  stat unchanged.)

---

## 11. Repository integrity / final HEAD

- HEAD `4f617bc` (unchanged); branch `agent/t18-a03-m5-phase1a-fix2`; shallow clone.
- T47+T49 changes remain uncommitted; T48/T50 reviews untracked. No reset/checkout/clean/
  stash. Final `git diff --stat` for the two production files = 206/22 (unchanged).
- Mutation probes fully reverted (`md5sum -c` OK).

---

## 12. M5 decision

**M5 is prohibited.** T49 implementation is accepted **with required amendments** (RA-A
derivation-path sign-consistency), and Production Readiness is **BLOCKED** (RA-A remainder,
M3, TTM/BS extraction, signer provisioning, wiring). No production path can mint a qualified
SOLVED; the governing rule forbids starting M5 until the relevant production ingestion,
qualification, and evidence requirements are independently accepted.

---

## 13. Findings summary (closed / partial / open / untested)

| Item | Status |
|---|---|
| RA-A `reconcile_metric` sign policy (SEC-fact path) | **Independently verified closed** |
| RA-A capEx magnitude exception (capex only) | **Independently verified closed** |
| RA-A exhaustive policy coverage (17/17 mapped; unmapped refused) | **Independently verified closed** |
| RA-A change-in-NWC **derivation** path sign handling | **Partially closed — STILL OPEN** (sign-blind `_values_close`; untested by T49) |
| RA-B non-finite / missing / malformed / `<2` / empty (six drivers) | **Independently verified closed** |
| End-to-end qualification boundary (no current false-SOLVED) | **Independently verified closed** (ingestion unqualified; production `UNAVAILABLE_NO_EVIDENCE`) |
| T49 report claim "RA-A FIXED" | **Overstated** (derivation path not fixed) |
| Mutation effectiveness (sign check / silent-skip) | **Independently verified** (6 / 18 tests fail; restored) |
| RA-5 baseline (34) | **Pre-existing, unchanged** |

---

### Test commands and results

```
pytest tests/test_t49_annual_reconciliation_hardening.py                                      -> 54 passed
pytest <T33/T35/T37×5/T39/T41/T43/T47×3/T18-a04>                                              -> 300 passed
pytest <5 non-stress failing files>                                                          -> 22 failed / 200 passed
pytest tests/stress/test_t02 t06 t05 t11                                                      -> 11 failed / 42 passed
pytest tests/stress/test_t10                                                                  -> 1 failed / 17 passed
/tmp/t50_annual.py (sign + NWC derivation)  -> OI/tax/NWC(SEC)/revenue refused; capex magnitude ok; NWC=-derived (derivation) ACCEPTED
/tmp/t50_rab.py (invalid inputs)            -> nan/inf/None/malformed/bool/all-nan/<2/empty all refused
mutation 1 (disable sign check)             -> 6 T49 tests fail (restored)
mutation 2 (silent-skip)                    -> 18 T49 tests fail (restored)
/tmp/t50_trial.py (frozen 50)               -> 19 Solved / 9 FCF / 9 NoSolution / 3 NegBase / 1 Hist / 9 None; 0 errors
```

**Report SHA256:** recorded below (of the body above).

**Report SHA256 (of the body above):** `1f15508dd0f72e03ed1da31fdfec0c16ffa8fe3e1541669d3047a78f28d342df`
