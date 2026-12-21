# T155 — Fiscal Calendar Positive Controls & Quarter Arithmetic Consistency

Role A. Bounded amendments to close T154's MEDIUM + LOW findings. **Verdict: ACCEPT.**

## Integrity
- Branch `agent/t18-a03-m5-phase1a-fix2`; HEAD `fd99f4f` (unchanged).
- Changed (authorized only): `analysis/valuation_qualification.py` (`c3ed1aa0`),
  `tests/test_valuation_qualification.py` (`0ac1aadb`).
- Protected unchanged: `fcf_evidence_bundle` `cf50fa75`, `test_t149…` `1d1e559c`, `nwc_derivation`
  `2a36c253`, `ttm_composer` `70865b50`, `fcf_composer` `82a2c51a`, `quarterly_fact_normalizer`
  `375cf515`, `qualification_share_input` `279614f0`, `filing_facts` `b847cdd2`. T154 docs untouched.

## MEDIUM — qualification-layer positive controls
Added end-to-end tests that invoke the **real** `qualify_ttm_fcf_evidence()` and assert
`QualificationStatus.QUALIFIED`:
- **Cross-fiscal-year TTM** — `(FY2023 Q2,Q3,Q4, FY2024 Q1)` with two FY starts.
- **Non-calendar fiscal year** — FY start 2023-02-01.
- **52-week fiscal year** — annual period 363 days (Saturdays).
- **53-week fiscal year** — annual period 370 days.

Each fixture builds genuine, internally consistent evidence (five components via
`_mk_component`, NWC snapshots, FCF) through the real T150C builder, then runs the qualifier. They
exercise the exact T150C duration rules, prior-boundary rules, FY-start consistency, required
period-end set, no unrelated sources, Q1–Q4 arithmetic, TTM continuity, CIK/unit consistency, and
raw-fact qualification/availability. No lineage or calendar rule was weakened to make them pass. (The
fixtures use a later filing date so `FILING_DATE_BEFORE_PERIOD_END` is not tripped by the cross-FY
period end — a fixture-construction detail, not a rule change.)

## LOW — normalized-quarter q.value consistency
`_ttm_component_total` now independently recomputes each quarter from the raw facts and compares it to
the normalized descriptor's `q.value` (tolerance 1e-6):
- Q1 = raw 3M; Q2 = 6M − 3M; Q3 = 9M − 6M; Q4 = Annual − 9M.
A mismatch → `*_Q{n}_NORMALIZED_QUARTER_VALUE_MISMATCH` (caller prefixes the component, e.g.
`EBIT_Q2_NORMALIZED_QUARTER_VALUE_MISMATCH`). `q.value` is never used as the arithmetic source; the total
is still summed from the recomputed raw values. No broader float tolerance was introduced.

## Adversarial results (q.value)
`test_q1/q2/q3/q4_normalized_value_mismatch` — each returns `status is REJECTED` with the exact
`EBIT_Q{n}_NORMALIZED_QUARTER_VALUE_MISMATCH` code.

## Positive controls (retained)
`test_nwc_valid_positive_control`, `test_lineage_valid_positive_control`, and the four calendar tests
return `QUALIFIED`; the pre-existing valid fixtures are unchanged.

## T153 security guarantees preserved
Fixed NWC concept→role allowlist, raw-fact NWC reconstruction, role-substitution / omission / unsupported /
duplicate / alias-ambiguity rejection, current/previous/ΔNWC reconciliation, T150C lineage revalidation,
raw-fact qualification (M2/M3/M4), cutoff, tax/CapEx policy, no synthetic observations, no attestation —
all unchanged. `MappingDecision` trust model untouched.

## Backward compatibility
`qualify_fact`, `qualify_derived_fcf`, `build_qualification_context`, `qualify_valuation_inputs`, and the
`qualify_ttm_fcf_evidence` public signature are unchanged; result types unchanged.

## Tests / Ruff
- `tests/test_valuation_qualification.py` — **35 passed** (27 prior + 8 T155).
- Qualification + evidence suites (T155 + t18_a04 + t25 + t23 + t33 + T149): **199 passed**.
- Full suite: top-level **3815 / 21**, stress **183 / 1**, audit **1673 / 3** → **5671 passed / 25
  skipped / 0 failed**. Ruff `E4,E7,E9,F`: **All checks passed**.

## Remaining limitations
- `MappingDecision` provenance remains an upstream trust assumption; not proof of SEC authenticity.
- The 53-week fixture uses a 370-day annual period (within the T150C ≥350-day rule); exact 371-day
  calendars are representable by the same rule and are not separately enumerated.
- No known false-accept remains for the T154 MEDIUM/LOW categories within the exercised surface.

## Production boundary
No production integration; no SEC-authenticity/signing/SOLVED claim; fail-closed preserved.
No commit/push/merge/PR/deploy.
