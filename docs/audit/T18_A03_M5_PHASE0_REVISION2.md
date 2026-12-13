# T18-A03-M5 — PHASE 0 REVISION 2 (Role A)

Status: **PHASE 0 REVISION 2 — DOCUMENTATION ONLY**
Task: incorporate Role B final-design required changes **RDC-1…RDC-7** into the M5
specification and lock the final contract. No production fix and no Phase 1 work.

Governing principle (unchanged): **宁可少一个 SOLVED，也不能多一个错误的 SOLVED.**

Role B inputs:
- `T18_A03_M5_ROLE_B_REVIEW.md` — verdict **ACCEPT WITH REQUIRED CHANGES**.
- `T18_A03_M5_ROLE_B_FINAL_DESIGN_REVIEW.md` — verdict **ACCEPT WITH REQUIRED DESIGN
  CHANGES** (RDC-1…RDC-7).

---

## 1. Baseline preservation

| Item | Value |
|---|---|
| Branch | `agent/t18-a03-m5-phase0` |
| Starting HEAD SHA | `d6be0ce2f31902978cc16890fd6edab41844cd2a` |
| Ending HEAD SHA | `d6be0ce2f31902978cc16890fd6edab41844cd2a` (**unchanged — no commit**) |
| `origin/main` | `38cf7abfc9e2b7f00ea4d4de5761b079e3762a25` |
| Local `main` | `730702d772c56c3ec1150dce4a79f58e9afcb76d` (untouched) |
| Tracked (committed) M5 docs | `PHASE0_BASELINE.md`, `TEST_SPEC.md` |
| Untracked before Rev2 | `PHASE0_REVISION1.md`, `ROLE_B_REVIEW.md`, `ROLE_B_FINAL_DESIGN_REVIEW.md` |
| History | not reset, rebased, cherry-picked, committed, or pushed |

The Revision 2 edits are working-tree changes to `TEST_SPEC.md` and `PHASE0_REVISION1.md`
plus this new untracked file. Because the directive forbids modifying Git history, **no
commit was made**; the ending SHA equals the starting SHA.

---

## 2. Files changed

| File | Change |
|---|---|
| `docs/audit/T18_A03_M5_TEST_SPEC.md` | Header → Revision 2; §12 precedence note; **new §16** — final contract lock: RDC-1…RDC-7, bypass inventory B1–B11, Phase 1 dependency plan, acceptance criteria, deferred items. |
| `docs/audit/T18_A03_M5_PHASE0_REVISION1.md` | **New §9** — Revision 2 addendum mapping RDC-1…RDC-7 to TEST_SPEC §16. |
| `docs/audit/T18_A03_M5_PHASE0_REVISION2.md` | **New** (this file) — Revision 2 report. |
| `docs/audit/T18_A03_M5_PHASE0_BASELINE.md` | **Unchanged** in Rev2 (already revised in Rev1). |
| `docs/audit/T18_A03_M5_ROLE_B_REVIEW.md` / `..._ROLE_B_FINAL_DESIGN_REVIEW.md` | **Unchanged** (preserved). |

No production source or existing test was modified.

---

## 3. RDC-1…RDC-7 decisions (final)

### RDC-1 — Consumer authorization (runtime enforcement)

- `analysis.compose_snapshot(...)` is the **only** producer of `SnapshotStatus.QUALIFIED`.
- It calls M4 with **`require_concept_mapping=True`** for every required fact (never inherits
  M4's `False` default).
- A **sealed `QualifiedSnapshot` capability** is produced only on `QUALIFIED`:
  module-private `_QUALIFIED_SEAL`; `__post_init__` rejects any other seal and any non-
  `QUALIFIED` snapshot; no public constructor; not exported.
- The downstream valuation gate accepts **only** `QualifiedSnapshot`; it rejects
  `HistoricalEvidenceSnapshot`, `PitCutoffSnapshot`, `PitObservationVerdict`,
  `eligible_facts()`, `QualifiedInputs`, and caller-built `ValuationEvidenceContext`.
- `qualify_valuation_inputs` is internal/non-qualifying, or delegates to `compose_snapshot()`.
- M4 `resolve_cutoff_snapshot()` / `eligible_facts()` are individual PIT utilities, **not**
  qualified-snapshot APIs.
- **Bypass tests B1–B11 are mandatory** (§16.8).

### RDC-2 — Aggregate precedence (locked)

```
REFUSED     # refusal, policy violation, invalid state, error, empty
PARTIAL     # any required fact missing or ineligible
INCOHERENT  # all required facts eligible but entity/period coherence fails
QUALIFIED   # complete + entity-coherent + period-coherent
```
- PARTIAL + incoherence ⇒ **PARTIAL** (coherence retained as a diagnostic).
- Empty ⇒ **REFUSED / NO_OBSERVATIONS**.
- `MISSING_EVIDENCE` is **per-fact**, not a top-level status (maps to PARTIAL + `missing`).

### RDC-3 — Missing / failed / optional / diagnostics

- Explicit `required` and `optional` declarations.
- `missing` (required not supplied / `MISSING_EVIDENCE`), `failed` (supplied but
  `REJECTED`/`UNRESOLVED`), `optional_missing`, `diagnostics`.
- Optional-missing facts never satisfy required completeness; optional never blocks
  `QUALIFIED`.

### RDC-4 — Entity identity (locked)

- Canonical CIK = 10 zero-padded ASCII digits; accept 1..10-digit int/str, normalize
  (strip, zero-pad), reject blank/non-digit/len>10.
- Compare normalized CIK only; `accession[:10] == normalize_cik(entity_cik)`.
- CIK mismatch ⇒ **REFUSED / ENTITY_MISMATCH**; `entity_cik` declared explicitly.
- Consolidated vs subsidiary: different CIK ⇒ refused. Co-registrant/guarantor,
  successor/predecessor, multi-class share structures **unsupported in Phase 1**.

### RDC-5 — Period type (locked)

- `period_type` sourced **only** from `mapping_decision.source_definition["period_type"]`.
- Never inferred from labels/concept names/value shape/unit.
- Absent/ambiguous/unsupported ⇒ **REFUSED / PERIOD_TYPE_UNPROVEN**.
- DURATION requires `period_end` (+`period_start`); INSTANT requires as-of; mixing ⇒
  `PERIOD_MISMATCH` / `INSTANT_MISALIGNED`.

### RDC-6 — Period policy (locked)

- Annual/quarterly mixing refused by default (`MIXED_ANNUAL_QUARTERLY`); Phase 1 supports
  only `ANNUAL_ONLY`.
- TTM unsupported (`TTM_UNSUPPORTED`).
- Restatement conflict refused (`RESTATEMENT_CONFLICT`).
- Shares = instant; exact `period_end`/as-of equality; no tolerance windows
  (`share_asof_tolerance_days = 0`).

### RDC-7 — `SnapshotReasonCode` (closed enum)

`NO_OBSERVATIONS`, `INVALID_CUTOFF`, `SNAPSHOT_ERROR`, `MISSING_REQUIRED`,
`INELIGIBLE_REQUIRED`, `ENTITY_MISMATCH`, `ACCESSION_CIK_MISMATCH`, `CIK_INVALID`,
`PERIOD_TYPE_UNPROVEN`, `PERIOD_MISMATCH`, `MIXED_ANNUAL_QUARTERLY`, `INSTANT_MISALIGNED`,
`TTM_UNSUPPORTED`, `RESTATEMENT_CONFLICT`, `UNIT_MISMATCH`, `CROSS_ACCESSION`,
`MAPPING_NOT_AUTHORIZED`. Terminal codes only from this enum; `detail` is free text.

---

## 4. Consumer bypass inventory (from source)

| ID | Public path | Individual eligibility? | Snapshot qualification? | Authorizes downstream? | Planned test |
|---|---|---|---|---|---|
| B1 | `resolve_cutoff_eligibility(..., require_concept_mapping=False)` | **Yes** (no mapping) | No | No | `test_bypass_b1_eligibility_without_mapping_not_qualified` |
| B2 | `resolve_cutoff_snapshot(..., require_concept_mapping=False)` | Yes (per-fact) | **No** (`ELIGIBLE` ≠ `QUALIFIED`) | No | `test_bypass_b2_m4_snapshot_not_accepted_by_gate` |
| B3 | `PitCutoffSnapshot.eligible_facts()` | Yes (subset) | No | No | `test_bypass_b3_eligible_facts_subset_rejected` |
| B4 | `qualify_fact(..., require_concept_mapping=False)` | Yes | No | No | `test_bypass_b4_qualify_fact_not_qualified` |
| B5 | `qualify_valuation_inputs(ctx)` with `require_concept_mapping=False` | Yes | No (no EBIT/entity/period) | No | `test_bypass_b5_a04_ok_not_snapshot_qualification` |
| B6 | `QualifiedInputs.ok` | — | No | **Yes today** (`ReverseDCFModel._qualification_gate`) | `test_bypass_b6_qualified_inputs_ok_rejected` |
| B7 | `ReverseDCFModel.calculate(qualification_context=None)` | — | No | **Yes today** (opt-in; status unchanged) | `test_bypass_b7_missing_context_not_qualified` |
| B8 | `analysis.verified_fact.build_production_verifier` → `models/sotp.py` | separate verifier | No (SOTP-specific) | **Yes for SOTP** | `test_bypass_b8_sotp_verifier_not_m5_qualification` |
| B9 | `price_basis_gate` / `share_basis_gate` | No | No (price basis only) | Gate only | `test_bypass_b9_price_basis_not_evidence_qualification` |
| B10 | `SolvedEligibility.ok` | No | No (SOLVED gate) | Gate only | `test_bypass_b10_solved_eligibility_distinct` |
| B11 | caller-constructed `ValuationEvidenceContext(...)` | — | No | **Yes if passed** | `test_bypass_b11_forged_context_rejected` |

Production consumers (STATIC): A04 `valuation_qualification.py` → `resolve_cutoff_eligibility`;
`models/reverse_dcf.py` → `qualify_valuation_inputs` + `qualified.ok`; `models/sotp.py` →
`build_production_verifier`; `analysis/sensitivity.py` / `analysis/scenario.py` /
`models/base.py` → `price_basis_gate`/`share_basis_gate`; `models/reverse_dcf.py` →
`SolvedEligibility.ok`. `resolve_cutoff_snapshot` / `eligible_facts()` have **no production
consumer** (tests only). B8/B9/B10 are adjacent gates, not M5 qualification.

---

## 5. Final snapshot contract (summary)

`HistoricalEvidenceSnapshot` (immutable):
- `cutoff` (canonical UTC), `status` ∈ {REFUSED, PARTIAL, INCOHERENT, QUALIFIED},
  `entity_cik`, `facts`, `coherence`, `coherence_detail`, `composition_policy`,
  `required`, `optional`, `missing`, `failed`, `optional_missing`, `diagnostics`,
  `reason_codes` (closed enum), `fingerprint()`.
- `QualifiedSnapshot` (sealed capability) is the **only** input accepted by the valuation
  gate; produced only by `compose_snapshot()` on `QUALIFIED`.
- Precedence: `REFUSED > PARTIAL > INCOHERENT > QUALIFIED`; empty ⇒ `REFUSED/NO_OBSERVATIONS`.
- A snapshot with any required fact missing/ineligible is **never** `QUALIFIED`.

---

## 6. Remaining explicitly deferred items

1. `source_evidence_id` binding scope (observation- vs definition-scoped) — Q4a.
2. Cross-entity exceptions (co-registrant/guarantor, successor/predecessor, multi-class).
3. Shares as-of tolerance beyond exact equality.
4. TTM policy.
5. "Latest admissible restatement wins".
6. EBIT / shares / FCF concept identities and FCF arithmetic.
7. SOTP `verified_fact` integration with M5 (B8) — integrate vs explicitly separate.
8. Whether the legacy no-context `ReverseDCFModel` path is refused outright (policy); Rev2
   requires only that it never claim M5 qualification.

None is assumed in Phase 0.

---

## 7. Safety confirmation

- **No production source change.** ✅
- **No existing test change.** ✅
- **No `main` modification.** ✅ (`main` = `730702d`, `origin/main` = `38cf7ab`).
- **No Git history modification** — no reset/rebase/cherry-pick/**commit**/push; ending SHA
  == starting SHA. ✅
- **PR #9 not modified/cherry-picked.** ✅
- **Unrelated/untracked work preserved** (both Role B docs unchanged). ✅
- **Documentation-only; no Phase 1 implementation started.** ✅

---

## 8. Verdict

**PHASE 0 REVISION 2 COMPLETE — READY FOR ROLE B FINAL CONTRACT ACCEPTANCE.**

RDC-1…RDC-7 are explicitly specified in TEST_SPEC §16; the aggregate precedence is
unambiguous; consumer authorization has a concrete runtime enforcement design (sealed
`QualifiedSnapshot` + downstream gate); every identified bypass B1–B11 has a planned test;
CIK normalization is deterministic; period type has an authoritative source; missing/failed/
optional semantics are distinct; reason codes are closed; and the Phase 1 dependency order
is updated. No production source or existing test was modified, and no Phase 1 work began.
