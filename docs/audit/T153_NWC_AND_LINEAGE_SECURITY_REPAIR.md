# T153 — NWC Role Substitution & T150C Lineage Bypass Security Repair

Role A. Minimal, fail-closed repair of the two T152-demonstrated false-accepts in
`qualify_ttm_fcf_evidence`. **Verdict: ACCEPT (repair complete).**

## Integrity
- Branch `agent/t18-a03-m5-phase1a-fix2`; HEAD `fd99f4f` (unchanged).
- Changed (authorized only): `analysis/valuation_qualification.py` (`f1a21f00`),
  `tests/test_valuation_qualification.py` (`46aeb9e1`).
- Protected unchanged: `fcf_evidence_bundle` `cf50fa75`, `test_t149…` `1d1e559c`, `filing_facts`
  `b847cdd2`, `sec_evidence_ingestion` `c20f994c`, T139 `375cf515`, T140 `70865b50`, T142 `2a36c253`,
  T144 `82a2c51a`, T137 `279614f0`. T152 docs present/untouched.

## Exact code changes (`analysis/valuation_qualification.py`)
1. **Fixed NWC concept→role allowlist** (`_TTM_NWC_ASSETS`, `_TTM_NWC_LIABILITIES`, `_TTM_NWC_ROLE`,
   `_TTM_NWC_OVERLAP`, `_TTM_NWC_CORE_ASSET`, `_TTM_NWC_CORE_LIABILITY`) — transcribed verbatim from
   T142/T143 `analysis/nwc_derivation.py` (`_OP_ASSETS`, `_OP_LIABILITIES`, `_OVERLAP_GROUPS`,
   `_CORE_ASSET`, `_CORE_LIABILITY`). No invented concepts; accounting semantics unchanged.
2. **`_ttm_reconstruct_nwc` rewritten**: semantic role comes only from the allowlist. Declared
   `included_concepts` are validated for support (`NWC_CONCEPT_UNSUPPORTED:<c>`) and role consistency
   (`NWC_ROLE_MISMATCH:<c>`); reconstruction sums the **qualified raw facts** with fixed roles; duplicate
   concept → `NWC_DUPLICATE_COMPONENT:<c>`; overlap-group violation → `AMBIGUOUS_AR/AP/CONTRACT_LIABILITY`;
   missing core AR/AP → `NWC_MISSING_CORE_ASSET/LIABILITY`.
3. **Caller NWC reconciliation hardened**: declared-but-unsourced concept → `NWC_MISSING_COMPONENT:<c>`;
   reconstructed current/previous must equal `NWCResult.current_nwc`/`previous_nwc`
   (`NWC_CURRENT_MISMATCH`/`NWC_PREVIOUS_MISMATCH`); ΔNWC recomputed (`NWC_DELTA_MISMATCH`); period
   alignment kept. `NWCResult`/`FCFResult` are never the source of semantic truth.
4. **`_ttm_component_total` re-applies the full T150C lineage invariants** (independent narrow path,
   no upstream change): duplicate `period_end` (`DUPLICATE_SOURCE_PERIOD`), required-period-end set
   (`UNRELATED_SOURCE`), Q1 `period_start` + duration, Q2/Q3/Q4 exact prior boundary
   (`q.period_start − 1d`) + `period_start` consistency + duration (`Q4_DURATION_MISMATCH`), and
   arithmetic. This blocks a directly-constructed bundle that bypasses the T150C builder.

## How the attacks are prevented
- **Role substitution**: the fixed allowlist decides asset/liability; a flipped AP role in
  `included_concepts` → `NWC_ROLE_MISMATCH:AccountsPayableCurrent`.
- **Omission**: reconstruction reads the raw facts, not `included_concepts`; omitting AP while its raw
  fact is present leaves it subtracted → reconstructed current ≠ manipulated `NWCResult` →
  `NWC_CURRENT_MISMATCH`; omitting AP entirely (no core liability) → `NWC_MISSING_CORE_LIABILITY`.
- **Unsupported concept / duplicate**: `NWC_CONCEPT_UNSUPPORTED` / `NWC_DUPLICATE_COMPONENT`.
- **Descriptor value injection**: descriptors cannot introduce a value; the total is summed from
  qualified raw facts and reconciled against the derived objects.
- **Direct-construction lineage bypass**: lineage is re-validated from the raw observations on every
  call, so a caller-constructed `FCFEvidenceBundle` (or duck-typed stand-in) cannot obtain QUALIFIED
  without passing the T150C invariants.

## Adversarial regression results (T153)
All refused with the exact code and `status is REJECTED`: AP role substitution; AP omission
(current mismatch); unsupported concept; duplicate component; declared-unsourced; wrong Q1 period_start;
wrong prior boundary; unrelated intervening raw; duplicate constituent; wrong FY-start; invalid duration.
Positive controls (`test_nwc_valid_positive_control`, `test_lineage_valid_positive_control`) return
`QUALIFIED`.

## Tests / Ruff
- `tests/test_valuation_qualification.py` — **27 passed** (14 prior + 13 T153).
- Qualification + evidence suites (T151/T153 + t18_a04 + t25 + t23 + t33 + T149): **191 passed**.
- Full suite: top-level **3807 / 21**, stress **183 / 1**, audit **1673 / 3** → **5663 passed / 25
  skipped / 0 failed**. Ruff `E4,E7,E9,F`: **All checks passed**.

## Remaining limitations / known false-accepts
- **Mapping provenance**: `MappingDecision` origin remains an upstream trust assumption; a caller-supplied
  mapping decision is **not** independent proof of SEC authenticity. T153 does **not** solve mapping
  provenance.
- **Cross-FY / 52-53-week positive controls** at the qualifier level are not separately instantiated here;
  the rules are identical to T150C (covered by the T149/T150C suites) and the within-FY positive control
  passes. No weaker rule was substituted.
- No known false-accept remains for the two T152 categories (NWC role/omission, lineage bypass) within the
  exercised surface.

## Production boundary
No production integration; no SEC-authenticity or cryptographic-attestation claim; FCF qualification does
not produce SOLVED; no valuation/Telegram/dashboard wiring. No commit/push/merge/PR/deploy.
