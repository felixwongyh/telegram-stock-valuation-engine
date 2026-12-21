# T144 — Independent, Fail-Closed TTM FCF Composer

Role A. Pure, isolated. **Verdict: ACCEPT.**

> T144 is an isolated, synthetic-tested FCF calculation component. It is not production SEC FCF
> evidence, not a signed qualification context, and not SOLVED readiness. It is not wired into
> production.

## Integrity
- Branch `agent/t18-a03-m5-phase1a-fix2`; HEAD `fd99f4f` before **and** after (unchanged).
- Protected unchanged: T139 `375cf515`, T140 `70865b50`, T142 `2a36c253` (T143-hardened), T137
  `279614f0`, `filing_facts` `b847cdd2`, `sec_evidence_ingestion` `c20f994c`,
  `valuation_qualification` `598730d4`, D1 `06bf8b71`, D2 `d95c0d8f`, D3 `0ffa3ab3`, D4 `57638118`,
  PIT gate `003eb0d4`.
- Files added (only two): `analysis/fcf_composer.py` (`bc7eb35f`),
  `tests/test_t144_fcf_composer.py` (`1707a053`). No existing module modified; no production caller.

## Formulas
- `NOPAT = EBIT × (1 − tax_rate)`; `tax_rate = income_tax / pretax_income`.
- `FCF = NOPAT + D&A − CapEx − ΔNWC` (ΔNWC subtracted exactly once).
- Inputs are T140 `TTMAggregate`s (EBIT, D&A, CapEx, income_tax, pretax_income) + a T142 `NWCResult`.

## Tax-rate policy
- Denominator is **pretax income**, never EBIT. `pretax_income ≤ 0` → `PRETAX_NON_POSITIVE`
  (negative/zero pretax handled conservatively by refusal). `income_tax < 0` (a benefit) →
  `TAX_BENEFIT_UNSUPPORTED`. A resulting rate outside [0, 1] → `TAX_RATE_OUT_OF_RANGE` — **never
  clamped**, never a statutory/default substitute. Unresolvable tax → refuse (no invented rate).

## TTM period alignment / ΔNWC
- All five TTMs must share CIK, unit, `period_start`, `period_end` (else `CIK_MISMATCH` /
  `UNIT_MISMATCH` / `TTM_PERIOD_MISMATCH`).
- ΔNWC must align to the TTM interval: `nwc.current_period_end == TTM.period_end` and
  `nwc.previous_period_end == TTM.period_start − 1 day` (else `NWC_CURRENT_PERIOD_MISMATCH` /
  `NWC_PREVIOUS_PERIOD_MISMATCH`). A quarter-to-quarter ΔNWC is therefore refused.

## Sign conventions
- Signs preserved exactly (no absolute values, no CapEx sign flip). `− capex` and `− delta_nwc` are
  applied literally, so a negative CapEx (net disposal) or negative ΔNWC (NWC release) increases FCF
  by the arithmetic amount.

## Availability / provenance
- Every input availability ≤ `as_of` (else `FUTURE_AVAILABILITY_*`); output availability = latest across
  all inputs. `source_accessions` = deterministic union of all TTM + NWC accessions. `derived=True`;
  `derived_inputs` names the derived constituents. No trust/attestation/signature/qualification minted.

## Output
`FCFResult(ok, ebit, tax_expense, pretax_income, tax_rate, nopat, depreciation_amortization,
capital_expenditure, current_operating_nwc, previous_operating_nwc, delta_nwc, free_cash_flow, cik,
period_start, period_end, currency, unit, source_accessions, availability,
formula="nopat_plus_da_minus_capex_minus_delta_nwc", derived=True, derived_inputs, reasons)`.

## Tests and Ruff
- `tests/test_t144_fcf_composer.py` — **27 passed**: valid FCF/NOPAT/tax-rate; missing tax/pretax;
  zero/negative pretax; tax benefit; rate out of range; missing EBIT/D&A/CapEx/NWC; NWC not ok;
  non-finite; TTM period mismatch; CIK/unit/NWC-currency mismatch; future availability; latest
  availability; negative CapEx/ΔNWC sign; lineage/derived; ΔNWC alignment (wrong current, wrong
  previous, quarter-to-quarter substituted); no trust/qualification.
- Focused regression (T144+T142/T143+T139+T140+T137+T61+T93+filing evidence): **162 passed**.
- Full suite (partitioned): top-level **3732 / 21**, stress **183 / 1**, audit **1673 / 3** →
  **5588 passed / 25 skipped / 0 failed**.
- Ruff `E4,E7,E9,F`: **All checks passed**.

## Remaining integration blockers
- No `qualify_derived_fcf` call, no SEC ingestion wiring, no signing, no qualification, no FCF→valuation.
- Tax policy is conservative (refuses loss-makers / tax benefits / out-of-band rates); a documented
  policy for those cases is future work.
- Requires upstream T139→T140 TTM and T142 ΔNWC snapshots to be genuinely available.

No commit/push/merge/PR/deploy.
