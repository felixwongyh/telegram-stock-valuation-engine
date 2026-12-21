# T143 — Harden T142 Operating NWC Taxonomy Classification

Role A. Narrow safety amendment to T142. **Verdict: ACCEPT.**

> Isolated, synthetic-tested calculation component. Not production evidence, not qualification
> readiness, not SOLVED readiness. No FCF integration, no signing, no qualification changes.

## Integrity
- Branch `agent/t18-a03-m5-phase1a-fix2`; HEAD `fd99f4f` before **and** after (unchanged).
- Protected unchanged: T139 `375cf515`, T140 `70865b50`, T137 `279614f0`, `filing_facts` `b847cdd2`,
  `sec_evidence_ingestion` `c20f994c`, D1 `06bf8b71`, D2 `d95c0d8f`, D3 `0ffa3ab3`, D4 `57638118`,
  PIT gate `003eb0d4`.
- Changed files (only the two allowed): `analysis/nwc_derivation.py` (`2a36c253`, was `5a0e927e`),
  `tests/test_t142_nwc_derivation.py` (`8a7365e1`, was `e888c28f`). No other module touched.

## AR selection / ambiguity policy
- AR family = `AccountsReceivableNetCurrent`, `AccountsReceivableGrossCurrent`, `ReceivablesNetCurrent`
  (these can represent the same economic AR balance; gross vs net differ only by allowance).
- **At most one** AR concept per snapshot is counted. Two or more → `AMBIGUOUS_AR:<concepts>` (never
  summed, never picked by size/recency). Gross AR alone and net AR alone each follow the same policy.
- The selected concept and accession are preserved in `included_concepts` / `source_accessions`.

## OtherCurrent policy
- `OtherAssetsCurrent` / `OtherLiabilitiesCurrent` are **not** auto-classified as operating. If present
  they produce `UNCLASSIFIED_COMPONENT:<concept>` — refused, never silently discarded nor included.

## Cross-component overlap policy
- AP family {`AccountsPayableCurrent`, `AccountsPayableTradeCurrent`} → ≤1 (`AMBIGUOUS_AP`).
- Contract-liability family {`ContractWithCustomerLiabilityCurrent`, `DeferredRevenueCurrent`} → ≤1
  (`AMBIGUOUS_CONTRACT_LIABILITY`).
- A snapshot may not count the same economic balance twice; where overlap cannot be ruled out → refuse.

## Tests / regression / quality
- T142+T143: **31 passed** (22 original + 9 new: gross AR alone, net AR alone, gross+net refused,
  net+receivables refused, OtherAssetsCurrent/OtherLiabilitiesCurrent unclassified, AP overlap, contract-
  liability overlap, duplicate-source deterministic). Existing valid AR/AP tests unchanged and pass.
- Focused regression (T142/T143+T139+T140+T137+T61+T93+filing evidence): **135 passed**.
- Full suite (partitioned): top-level **3705 / 21**, stress **183 / 1**, audit **1673 / 3** →
  **5561 passed / 25 skipped / 0 failed**.
- Ruff `E4,E7,E9,F`: **All checks passed**.

## Remaining accounting limitations
- Allowlist intentionally narrow; variant/combined concepts (e.g. `AccountsPayableAndAccruedLiabilitiesCurrent`,
  custom extensions) are refused.
- Gross-vs-net resolution is by *exclusivity* (refuse when both present), not by an allowance-based
  reconciliation (not derivable from the supplied contract).
- No FCF/qualification/signing/SEC wiring.

No commit/push/merge/PR/deploy.
