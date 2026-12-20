# T146 — Harden T144 CapEx Concept and Sign Validation

Role A. Minimal, isolated amendment to T144. **Verdict: ACCEPT.**

> Isolated, synthetic-tested component. Not production readiness, not SOLVED readiness.

## Integrity
- Branch `agent/t18-a03-m5-phase1a-fix2`; HEAD `fd99f4f` before **and** after (unchanged).
- Changed (only the two authorized): `analysis/fcf_composer.py` (`82a2c51a`, was `bc7eb35f`),
  `tests/test_t144_fcf_composer.py` (`cc873c58`, was `1707a053`).
- Protected unchanged: T140 `70865b50`, T139 `375cf515`, T142/T143 `2a36c253`, T137 `279614f0`,
  D4 `57638118`, PIT gate `003eb0d4`. No production caller of `compose_ttm_fcf`.

## CapEx concept validation
Added `_CAPEX_CONCEPTS` = {`PaymentsToAcquirePropertyPlantAndEquipment`, `PaymentsToAcquireProductiveAssets`,
`PaymentsForCapitalImprovements`, `PaymentsToAcquireOtherPropertyPlantAndEquipment`}. In
`compose_ttm_fcf`, after TTM homogeneity, the CapEx `TTMAggregate.concept` must be in that set — else
`CAPEX_CONCEPT_UNSUPPORTED` (missing/empty concept, net-investing concepts, disposal proceeds, custom
extensions all refused). No name-substring matching.

## Negative / zero CapEx behavior
- `capex.value < 0` → `CAPEX_SIGN_AMBIGUOUS` (no `abs()`, no silent flip, no "disposal proceeds" guess).
- `capex.value == 0` → accepted **only** if it has source lineage (`source_accessions` non-empty);
  otherwise `CAPEX_ZERO_UNSOURCED` (a default/unavailable zero is not silently trusted).
- `capex.value > 0` → accepted and subtracted as before.
- NOPAT/tax/EBIT/D&A/period/CIK/unit/availability/ΔNWC logic, lineage, derived flags unchanged.

## New test coverage
37 tests in `tests/test_t144_fcf_composer.py`, incl.: each of the 4 approved concepts accepted;
net-investing concept refused; disposal-proceeds refused; custom extension refused; missing concept
refused; empty concept refused; negative CapEx refused (`CAPEX_SIGN_AMBIGUOUS`); positive CapEx still
calculates; sourced zero accepted; unsourced zero refused (`CAPEX_ZERO_UNSOURCED`); NOPAT/ΔNWC/FCF
unchanged for valid inputs; existing provenance/availability/derived intact. (The prior unsafe
`test_negative_capex_sign_preserved` was replaced by `test_negative_capex_refused`.)

## Results
- T144/T146: **37 passed**. Focused regression (T144/T146+T142/T143+T139+T140+T137+T61+T93+filing
  evidence): **172 passed**.
- Full suite (partitioned): top-level **3742 / 21**, stress **183 / 1**, audit **1673 / 3** →
  **5598 passed / 25 skipped / 0 failed**.
- Ruff `E4,E7,E9,F`: **All checks passed**.

## No production integration
No SEC ingestion wiring, no qualification builder, no signing, no valuation/Telegram/dashboard, no
trust/attestation minted.

No commit/push/merge/PR/deploy.
