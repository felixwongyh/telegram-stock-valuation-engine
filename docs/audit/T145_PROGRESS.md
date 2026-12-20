# T145 Progress — CapEx sign & FCF integration audit (read-only)

## Status
Read-only audit complete. **No source/test changes.** Verdict: **ACCEPT WITH REQUIRED AMENDMENTS.**

## Findings
- CapEx allowlist = `PaymentsToAcquirePropertyPlantAndEquipment` / `PaymentsToAcquireProductiveAssets`
  / `PaymentsForCapitalImprovements` / `PaymentsToAcquireOtherPropertyPlantAndEquipment` (duration).
- Sign preserved end-to-end: `filing_facts`/`sec_evidence_ingestion` no `abs()`/flip; T139/T140 preserve
  sign; T144 applies literal `− capex`. So CapEx is the positive cash-paid magnitude → T144's
  subtraction is **correct for that contract**.
- T144 does **not** validate the CapEx concept/sign → a wrong concept (net investing / custom /
  negative line) would be misinterpreted.
- ΔNWC subtracted exactly once; EBIT/D&A/tax/pretax identities and TTM homogeneity are correct.

## Recommendation
Narrow T144 amendment (T146): validate CapEx concept ∈ allowlist and value ≥ 0; refuse otherwise
(`CAPEX_CONCEPT_UNSUPPORTED` / `CAPEX_SIGN_AMBIGUOUS`). No abs(), no silent flip.

## Integration
Implemented+tested (isolated): T139/T140/T142/T143/T144/T137/D1–D4/PIT. Unwired: SEC ingestion→T139,
ΔNWC, FCF→qualify_derived_fcf, combined context. Missing: production quarterly SEC ingestion path,
FCF→qualification adapter, sign_context caller. Blocked: production signing key (ops).

## Status line
Read-only · 2 docs added · no source/test change · protected/branch/HEAD unchanged · no
commit/push/merge/PR/deploy.
