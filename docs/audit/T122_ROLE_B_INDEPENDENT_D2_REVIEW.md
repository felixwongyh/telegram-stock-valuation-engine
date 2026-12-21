# T122 — Role B Independent Audit: T121 D2 ShareFact→Evidence Adapter

**Role:** Independent Reviewer (Role B). Read-only. No production/test files changed.
**Governing rule:** 宁可少一只 SOLVED，也不能多一只错误的 SOLVED.

---

## 1. Repository integrity

- Branch `agent/t18-a03-m5-phase1a-fix2`; **HEAD `fd99f4f`**.
- T121 new files **match**: adapter `analysis/share_evidence_adapter.py` `d95c0d8f…`; test `tests/test_t121_d2_share_evidence_adapter.py` `da50fc7b…`. T121 docs present.
- Protected baseline **intact**: bridge `06bf8b71…`, `share_count_evidence` `b69e123e…`, T115 test `3b4047ad…`, `share_fact_producer` `cc834614…`, `share_observation_composer` `4d6d5919…`, `filing_share_extractor` `eb474a27…`, `share_count_engine` `ed19a68a…`, `sec_evidence_ingestion` `c20f994c…`, `evidence_context_builder` `b1cdfa67…`, `telegram_bot` `e4403721…`. No destructive git; no commit/push.

## 2. Adapter contract (`analysis/share_evidence_adapter.py`)

`share_evidence_to_observation(evidence, fact, *, target_ticker=None, target_share_class=None)`:
- **Input type**: `isinstance(evidence, ShareCountEvidence)` else `EVIDENCE_TYPE_INVALID`; `evidence.qualified is not True` → `EVIDENCE_NOT_QUALIFIED`.
- **Required fields** (basis/scope/value/unit/concept/cik/accession/period_end/availability) must be non-empty → else `EVIDENCE_FIELD_MISSING:<f>`.
- **Provenance**: `fact.provenance` must be present (`PROVENANCE_MISSING`) and of type `BridgedShareFactProvenance` (`PROVENANCE_NOT_D1_BRIDGED`).
- **Read-side re-verification**: calls `_trusted_provenance(fact, basis=evidence.basis, scope=evidence.scope, cik=evidence.cik, availability=evidence.availability, target_ticker, target_share_class)` — the D1 branch, which re-runs the **full Phase C `pc.verify`** and re-derives the T93 digest. Failure → `PROVENANCE_UNTRUSTED`.
- **Fact↔evidence binding**: `_consistent` compares value/concept/accession/period_end/unit → `EVIDENCE_FACT_MISMATCH`.
- **Observation build**: `_build_sec_provenance` from the fact's `phase_c` (cik/accession/form/filed/period/concept/unit/source_evidence_id=instance_url/source_sha256=payload_sha256/dimensions) → `FilingFactObservation`; `sec.issues()` must be empty (`PROVENANCE_INVALID`); value finite & > 0; availability tz-aware.
- **No minting, no synthetic M3 mapping, no default/inferred count**; any failure returns `ShareObservationResult(ok=False, reasons=(...))`. Confirmed.

## 3. Provenance / mutation probes (independent)
Using the T115 `_bridged`/`_evidence` helpers:
| Case | Result |
|---|---|
| baseline genuine | `ok=True` (ACCEPTED) |
| unqualified evidence | `EVIDENCE_NOT_QUALIFIED` |
| provenance=None | `PROVENANCE_MISSING` |
| evidence value changed | `EVIDENCE_FACT_MISMATCH` |
| evidence accession changed | `EVIDENCE_FACT_MISMATCH` |
| evidence unit changed | `EVIDENCE_FACT_MISMATCH` |
| fact value transplant | `PROVENANCE_UNTRUSTED` |
| wrong provenance type | `PROVENANCE_NOT_D1_BRIDGED` |

The "equal value, different provenance identity" concern is covered: a differing accession is caught by `_consistent`; a differing cik is caught by the `_trusted_provenance` cik bind; a differing payload/fact is caught by the Phase C `pc.verify` recomputation.

## 4. Mutation reproduction (independent, no source change)
Tampered `fact.provenance.fact_digest="0"*64`:
- **baseline** → `ok=False`;
- neuter `_trusted_provenance` (module attr, restored in `finally`) → `ok=True`;
- **restore** → `ok=False`; genuine fact → `ok=True`.

Confirms the read-side `_trusted_provenance` gate is load-bearing (matches T121's `test_skipping_provenance_reverify_accepts_tampered_digest`).

## 5. Share basis / semantics
The adapter consumes `evidence.basis`/`evidence.scope` (already validated caliber↔basis by `build_share_count_evidence`) and passes them into `_trusted_provenance` (whose T93 `_fact_digest` binds basis/scope). Altering the basis is caught (T121 `test_altering_basis_is_caught` → False). Period-end vs weighted and basic vs diluted remain distinct (the basis/caliber sets in `_BASIS_TO_CALIBER`); unsupported metrics fail closed. The `FilingFactObservation` carries concept/unit/dimensions/period/source ids, sufficient for a later D4 mapping.

## 6. Availability / PIT
D2 preserves the evidence's availability exactly (`_as_date(evidence.availability)` → observation availability); it does not advance or re-stamp it. The M2 financial policy (04:00) vs share Evidence availability (00:00) difference remains a **D4 reconciliation requirement** (not a D2 defect); D2 only requires availability present + tz-aware. Recorded for D4.

## 7. No false Qualification / production wiring
- No production caller of `share_evidence_adapter`/`share_evidence_to_observation` (module itself only).
- The adapter does not import `qualify_valuation_inputs`/`build_qualification_context`/`MappingDecision`/`ValuationEvidenceContext` (docstring only).
- It returns a `FilingFactObservation`, not a qualified input; `qualify_valuation_inputs` still requires `revenue` + `shares_outstanding` + `free_cash_flow`, so D2 alone cannot produce a positive Qualification. The downstream Qualification path remains independently gated.

## 8. Regression / Ruff (reconciled)
- Focused D2 + D1 + Phase C + T93/T66: **165 passed** (D2 20 + D1 28 + 117).
- Full suite: `[a-m]` 772/19; `[n-z]` 2767/2 (=3539 top-level, +20 for D2); stress 183/1; audit 1673/3 → **5395 passed / 25 skipped / 0 failed** (matches the T121 baseline).
- Ruff `E4,E7,E9,F` clean on the adapter + D2 test.

## 9. Verdict: **ACCEPT**

No material false-trust path; provenance re-verification intact (full Phase C chain + mutation reproduced); evidence-to-fact binding intact; share metric/basis semantics intact; no PIT/availability bypass (preserved; D4 reconciliation noted); no unauthorized production wiring; no false Qualification path. The D2 implementation independently preserves the accepted D1/Phase C trust boundaries.

## 10. Final status
- **D1: FINAL ACCEPTED.**
- **D2 implementation: independently verified.**
- **D2 independent review: ACCEPT.**
- **D3–D6: NOT AUTHORIZED.**
- **Financial Evidence production wiring: ABSENT** (separate blocker).
- **Qualification Builder / Router / Telegram / Dashboard: NOT AUTHORIZED.**
- **Production SOLVED: NOT AUTHORIZED.**
- **M5: PROHIBITED.**
- **Production readiness: BLOCKED.**

No production source or tests were modified; nothing committed. D3/D4 not implemented.

**Report SHA256:** `a5ac5cfd95925542a6a7aeb5d24946afb6f0fe8837109508577c4202cf30c56c`
