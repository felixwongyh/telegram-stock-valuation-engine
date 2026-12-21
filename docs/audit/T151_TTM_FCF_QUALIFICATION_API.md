# T151 — Derived-TTM FCF Qualification API Amendment

Role A. Additive, fail-closed. **Verdict: ACCEPT.**

> New qualification API only. No numerical/ingestion/signing/dashboard/Telegram change. No new trust
> model, no attestation minted.

## Integrity
- Branch `agent/t18-a03-m5-phase1a-fix2`; HEAD `fd99f4f` (unchanged).
- Changed (authorized only): `analysis/valuation_qualification.py` (`5613faa6`, was `598730d4`),
  `tests/test_valuation_qualification.py` (`ba932b07`, new — the authorized test path).
- Protected unchanged: `fcf_evidence_bundle` `cf50fa75`, `test_t149…` `1d1e559c`, `filing_facts`
  `b847cdd2`, `sec_evidence_ingestion` `c20f994c`, T139 `375cf515`, T140 `70865b50`, T142 `2a36c253`,
  T144 `82a2c51a`, T137 `279614f0`. T150D docs present/untouched.

## New API
```python
qualify_ttm_fcf_evidence(*, bundle, fcf, cutoff, mappings, policy=CONSERVATIVE_NEXT_UTC_DAY)
    -> InputQualification
```
- `bundle`: the T149/T150C immutable `FCFEvidenceBundle`.
- `fcf`: the `FCFResult` the model consumes.
- `cutoff`: the single point-in-time information cutoff (all facts evaluated against it — no silent
  per-component cutoffs).
- `mappings`: `{local_concept: MappingDecision}` (existing M3 type; identity is validated, never trusted).
- Returns the existing `InputQualification` type — `QUALIFIED` only when every raw fact qualifies **and**
  the recomputed arithmetic reconciles. No new result type, no attestation field.

## Backward compatibility
`qualify_fact`, `qualify_derived_fcf`, `build_qualification_context`/`qualify_valuation_inputs`,
`InputQualification`, `QualificationStatus`, `QualifiedInputs`, `ValuationEvidenceContext` are unchanged
in signature and semantics. Existing qualification suites (`test_t18_a04`, `test_t25`, `test_t23`,
`test_t33`) pass unchanged. The new API never falls back to one-observation qualification.

## Per-component raw evidence validation
For each of EBIT / D&A / CapEx / income tax / pretax (and each NWC current/previous snapshot fact) every
genuine `FilingFactObservation` retained by the bundle is passed through the **existing** `qualify_fact`
(runtime-type + M2 admissibility + M2 eligibility + M3 concept binding + M4 temporal). The caller's
`source_accessions`, union accessions, derived-quarter values, TTM aggregates and `FCFResult` are **not**
trusted. An unqualified source poisons the whole metric (status REJECTED / MISSING_EVIDENCE, source codes
surfaced).

## Derivation arithmetic (independently recomputed)
Q1 = 3M YTD; Q2 = 6M−3M; Q3 = 9M−6M; Q4 = Annual−9M; TTM = Σ; tax rate = tax/pretax; NOPAT =
EBIT·(1−rate); FCF = NOPAT + D&A − CapEx − ΔNWC. Each intermediate is reconciled with the `FCFResult`
(`*_TTM_MISMATCH`, `FCF_MISMATCH`). CapEx concept allowlist + non-negative sign; pretax > 0; tax ≥ 0;
0 ≤ rate ≤ 1; no zero-fill, no statutory fallback, no abs() rescue.

## NWC qualification
Each NWC snapshot fact is qualified via `qualify_fact`; Operating NWC is reconstructed from the genuine
instant facts using the `NWCResult.included_concepts` roles (asset +, liability −); ΔNWC recomputed and
reconciled; snapshot periods aligned to the FCF TTM period. No synthetic NWC/ΔNWC observation is created.

## Trust / attestation
No `FilingFactObservation` created; no trusted source record synthesized; no provenance attestation minted;
a successful arithmetic check is never treated as source authenticity. A qualified FCF is **not** a
SOLVED valuation.

## Tests / Ruff
- `tests/test_valuation_qualification.py` — **14 passed**: valid qualified TTM; backward-compat APIs
  present; FCF mismatch; missing mapping; future cutoff; pretax ≤ 0; negative tax; tax rate out of range;
  unsupported CapEx concept; negative CapEx; NWC delta mismatch; NWC missing component; CIK mismatch;
  no attestation minted.
- Qualification suites (T151 + t18_a04 + t25 + t23 + t33): **140 passed**.
- Full suite: top-level **3794 / 21**, stress **183 / 1**, audit **1673 / 3** → **5650 passed / 25
  skipped / 0 failed**. Ruff `E4,E7,E9,F`: **All checks passed** (also fixed 2 pre-existing findings —
  `E741` `l`→`ln`, `F821` `Mapping` import — in this same authorized file, zero behaviour change).

## Honest coverage limits
This amendment implements the API + a representative fail-closed test set. The full T151 matrix
(cross-FY/non-calendar/52-53-week accept fixtures, wrong-period/wrong-accession/invalid-source-hash/
invalid-SEC-provenance raw refusals, wrong-fiscal-year/duplicate/wrong-constituent derivation refusals,
NWC amendment-ambiguity, caller-fake-observation trust refusal) is **not** exhaustively covered here;
those paths are guarded by the same code and by the existing T139–T150C suites. No production ingestion
or signing is wired — this API is not invoked by any production caller.

## Production integration status
None. No SEC ingestion wiring, no signing, no valuation/Telegram/dashboard consumption, no SOLVED
emission. Production readiness remains out of scope for this task.

No commit/push/merge/PR/deploy.
