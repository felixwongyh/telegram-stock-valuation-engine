# T174 — Conservative SEC D&A Concept Disambiguation (Role A)

**Verdict: FIXED — CONSERVATIVE D&A SELECTION.**

The M3 composer now selects the **combined** D&A measure when it is present and treats pure
`Depreciation` as a narrower **component** that is never substituted and never summed. This resolves the
T173 AAPL ambiguity deterministically. Qualification remains **UNQUALIFIED** — the live probe now advances
past D&A to a **separate, pre-existing** blocker (`DEBT_SELECTION_REFUSED`). No SOLVED. No authenticity claim.

---

## 1. Root cause
`analysis/sec_concept_mapping_composer.py` grouped every non-debt metric's annual facts per period and
called `_select_non_debt`, which refuses when a period carries **two distinct values** — regardless of
concept tier:

```python
distinct = {round(float(o.fact.value), 6) for o in same}
if len(distinct) > 1:
    refusals.append(ComposedRefusal(... CompositionStatus.AMBIGUOUS_SELECTION ...))
    continue
selected.append(min(same, key=lambda o: o.priority))
```

The D&A allowlist lists the combined concept **first** and the pure component later, but the distinct-value
guard ran over the **whole** candidate set, so AAPL FY2026
(`DepreciationDepletionAndAmortization` 13.423B **and** `Depreciation` 8.7B, same period/accession/unit)
produced `AMBIGUOUS_SELECTION` → `MISSING_MATERIAL:depreciation_amortization` → ingestion
`INCOMPLETE_ANNUAL_FACTS` → bridge `NOT_RECONCILED` → UNQUALIFIED.

## 2. Semantic evidence and selection policy
- The repo's documented concept precedence already ranks the combined concept above the pure component
  (`_METRIC_CONCEPT_PRIORITY[CanonicalMetric.DEPRECIATION_AMORTIZATION]` lists
  `DepreciationDepletionAndAmortization`, `DepreciationAmortizationAndAccretionNet`,
  `DepreciationAndAmortization`, then `Depreciation`, `DepreciationNonproduction`).
- **Component vs combined:** a pure `Depreciation` fact is a subset of a
  `DepreciationDepletionAndAmortization` amount; selecting both would double count, and substituting the
  component when the combined measure is absent would understate D&A. The conservative rule therefore:
  **prefer combined; never substitute a component; never sum; refuse when only a component exists.**
- **External taxonomy definition:** *No official source found* — the live web taxonomy definition could not
  be retrieved in this session (search quota exhausted), so the policy does **not** depend on an external
  quote. It is grounded in the repo's declared precedence plus a rule that is safe under either reading
  (combined-or-refuse; never sum; never substitute a narrower fact).
- Do **not** infer "larger value is correct": the policy keys on **concept tier**, not magnitude.

## 3. Exact change (minimum, scoped)
`analysis/sec_concept_mapping_composer.py` only:
1. New tier constants `_DA_COMBINED_CONCEPTS` / `_DA_COMPONENT_CONCEPTS`.
2. New `_select_depreciation_amortization(items)`:
   - Combined present → run the standard distinct-value check **among combined concepts only** (two
     conflicting combined concepts at one period remain `AMBIGUOUS_SELECTION` — fail closed); component
     facts are ignored (no spurious ambiguity, no summation).
   - Only components present → refuse `COMBINED_DA_MISSING` (`MISSING_METADATA`); never substitute.
3. Dispatch: D&A routes to the new selector; every other metric keeps `_select_non_debt` unchanged.

No change to FCF/NWC/TTM/share-count/qualification formulas, thresholds, signers, or trust gates.

## 4. Before/after behavior (live read-only probe, AAPL, real client, no `_test_seam`)
| Stage | Before (T173) | After (T174) |
|---|---|---|
| D&A selection | not selected (ambiguous) | **selected `depreciation_amortization = 13,423,000,000`** (accn 0000320193-26-000026) |
| Selected material metrics | 5 of 6 | **6 of 6** (revenue, operating_income, net_income, income_tax, capex, D&A) |
| Ingestion status | `INCOMPLETE_ANNUAL_FACTS` | **`RECONCILIATION_REFUSED`** |
| Ingestion reasons | `MISSING_MATERIAL:depreciation_amortization` | **`ANNUAL_NOT_RECONCILED`, `DEBT_SELECTION_REFUSED`** |
| Bridge | `NOT_RECONCILED` | `NOT_RECONCILED` (reasons now `RECONCILIATION_REFUSED`, `ANNUAL_NOT_RECONCILED`, `DEBT_SELECTION_REFUSED`) |
| Qualification | UNQUALIFIED | **UNQUALIFIED** |

**Pure Depreciation excluded from combined D&A: yes.** The component (8.7B) is neither selected nor summed
(selected value is 13.423B, not 22.123B).

**The next blocker is the debt family** (`DEBT_SELECTION_REFUSED`), a distinct pre-existing issue (AAPL
`CommercialPaper`/`LongTermDebt`/`LongTermDebtCurrent`/`LongTermDebtNoncurrent` overlap → mutually-exclusive
family refuses). T174 does not touch debt selection.

## 5. Regression coverage and actual results
`tests/test_t174_da_concept_disambiguation.py` (11 tests, offline; reproduces the captured T173 combination):
- combined selected when component present; component never summed; T173 AAPL combination regression;
- two combined same-value selected; pure depreciation does **not** replace combined; different-period
  component cannot be substituted;
- conflicting combined → `AMBIGUOUS_SELECTION`; incompatible unit → `UNIT_INCOMPATIBLE`; dimensional context
  → `DIMENSIONAL_CONTEXT_UNSUPPORTED`; dimensional+clean combined → clean selected;
- generic (non-D&A) ambiguity unchanged.

Executed counts (this session):
- T174 focused: **11 passed**.
- Focused regression (T174, t55, t47, t59, t61, t64, t169, t171, `test_valuation_qualification.py`,
  `test_t37_depreciation_fallback.py`, `test_t49_annual_reconciliation_hardening.py`): **296 passed**.
- Full suite: top-level **3896 passed / 21 skipped**; stress **183 passed / 1 skipped**;
  audit **1673 passed / 3 skipped** → **5752 passed / 25 skipped, 0 failed**.
- Ruff `E4,E7,E9,F` on changed Python files: **All checks passed**.

## 6. Qualification behavior after the change
Still **UNQUALIFIED**. Even with D&A fixed: no production attestation (`signer_status=UNAVAILABLE_NO_KEY`),
bridge refuses (`NOT_RECONCILED`), annual-only evidence (no 10-Q/TTM/share-count). A successful D&A selection
does **not** create a route to trusted Evidence and does **not** become SOLVED.

## 7. Protected-file hashes (unchanged)
`valuation_qualification.py` `c3ed1aa0` · `fcf_evidence_bundle.py` `cf50fa75` · `nwc_derivation.py`
`2a36c253` · `quarterly_fact_normalizer.py` `375cf515` · `ttm_composer.py` `70865b50` ·
`test_valuation_qualification.py` `1adc6f94`.

## 8. Remaining blockers
1. **Debt family selection** (`DEBT_SELECTION_REFUSED`) — the next refusal after D&A; out of T174 scope.
2. **No production signer/key** → no attestation.
3. **Annual-only** evidence (no quarterly TTM / SEC share-count).
4. **Raw filing document** not retrieved (companyfacts JSON only; `fetch_raw` unused on this path).
5. **SEC authenticity/lineage** not independently established.

## 9. Repository integrity
Branch `agent/t18-a03-m5-phase1a-fix2`; HEAD `07c9e9197c675e891199342350f4135aea90aae7`. Changed: the one M3
source file + one focused test + these two docs. All pre-existing untracked audit docs preserved and not
staged. No merge/PR/deploy.

**No SOLVED. No QUALIFIED. This does not establish SEC authenticity.**
