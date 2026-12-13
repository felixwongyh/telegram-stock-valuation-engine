# T18-A03-M5 — PHASE 0 REVISION 1 (Role A)

Status: **PHASE 0 REVISION 1 — DOCUMENTATION ONLY**
Task: incorporate the independent Role B audit and finalize the M5 design contract.
Role: Role A (M5 Test Architect). This revision implements **no** production fix and starts
**no** Phase 1 work.

Governing principle (unchanged): **宁可少一个 SOLVED，也不能多一个错误的 SOLVED.**

---

## 1. Baseline preservation

| Item | Value |
|---|---|
| Branch | `agent/t18-a03-m5-phase0` |
| Starting HEAD SHA | `d6be0ce2f31902978cc16890fd6edab41844cd2a` |
| Ending HEAD SHA | `d6be0ce2f31902978cc16890fd6edab41844cd2a` (**unchanged — no commit**) |
| `origin/main` | `38cf7abfc9e2b7f00ea4d4de5761b079e3762a25` |
| Local `main` | `730702d772c56c3ec1150dce4a79f58e9afcb76d` (untouched) |
| Working tree before | only untracked `docs/audit/T18_A03_M5_ROLE_B_REVIEW.md` (preserved) |
| History | not reset, not rewritten, no force-push, no new commit |

The two Phase 0 documents were edited in the working tree; this revision record is a new
untracked file. Because the directive forbids modifying Git history, **no commit was made**;
the ending SHA therefore equals the starting SHA. All changes are reviewable as working-tree
diffs plus the new untracked files.

---

## 2. Changed file list

| File | Change |
|---|---|
| `docs/audit/T18_A03_M5_PHASE0_BASELINE.md` | Revised: Revision 1 header; **§1.3 PR #9** (merged into `agent/t18-a03-m4-remediation`, **absent from `origin/main`**); **§5** GAP-M5-1 reclassified to **CONFIRMED DEFECT (HIGH)**; **§6.1** Role B test results; **§7** item 7 expanded (partial→aggregate `ELIGIBLE`; `eligible_facts()` subset) + new items 11–12 (mapping-identity, entity-coherence defects); **§11** Role B findings (three gaps reproduced, severity, confirmed vs unresolved). |
| `docs/audit/T18_A03_M5_TEST_SPEC.md` | Revised: Revision 1 header; **§12** locked Q1–Q5 architecture; **§13** aggregate qualification contract; **§14** mandatory P0/P1 test additions; **§15** Role B reference. |
| `docs/audit/T18_A03_M5_PHASE0_REVISION1.md` | New (this file): revision record, finalized decisions, aggregate contract, remaining ambiguities, safety confirmation. |
| `docs/audit/T18_A03_M5_ROLE_B_REVIEW.md` | **Unchanged** (Role B deliverable; preserved). |

No production source, existing test, `main`, or history was modified. PR #9 was not
cherry-picked.

---

## 3. Role B findings incorporated

Source: `T18_A03_M5_ROLE_B_REVIEW.md` (verdict **ACCEPT WITH REQUIRED CHANGES**). All three
mandatory gaps were **independently REPRODUCED** by Role B against the real public APIs.

| ID | Finding | Severity | Disposition in this revision |
|---|---|---|---|
| GAP-M5-1 | Mapping identity reuse: `source_sha256`/`source_evidence_id` from a different observation/entity is accepted as `ELIGIBLE` (M4 `_bind_mapping_identity` checks only local name + taxonomy) | **HIGH** | Reclassified from "test gap" to **confirmed defect**; recorded in BASELINE §5/§7/§11; P0-1a/P0-1b tests added; Q4 decision locked. |
| GAP-M5-2 | Cross-entity contamination: different-concept facts from different CIKs compose to aggregate `ELIGIBLE`; A04 `ok=True` across CIKs | **HIGH** | Recorded; P0-2a/P0-2b tests added; Q2 decision locked. |
| GAP-M5-3 | Partial/cross-period: snapshot `ELIGIBLE` with 2/3 facts `INELIGIBLE`; `eligible_facts()` returns a subset; all-eligible period-incoherent → `ELIGIBLE` | **HIGH** | Recorded; P0-4a/P0-4b/P0-5 tests added; aggregate contract (§5 below) and Q3 decision locked. |
| Unit binding | Observation `unit=EUR` authorized by a `USD` mapping | MEDIUM | P0-3 test added; Q4 integration-boundary unit check. |
| PR #9 | Merged into `agent/t18-a03-m4-remediation` (`d9c47c4`), **not `main`**; fix absent from `origin/main` | MEDIUM (baseline) | Recorded in BASELINE §1.3; `main` is explicitly **not** described as containing PR #9. |
| Doc accuracy | GAP-M5-1/partial behaviour under-classified | MEDIUM | Corrected inline (§5, §7, §11) and in this record. |

---

## 4. Finalized Q1–Q5 decisions

### Q1 — Composition (LOCKED)

- A single guarded **`compose_snapshot()`** entry point in `analysis/`.
- **M4 stays responsible for individual PIT eligibility**; unchanged.
- The composition layer owns **cross-fact coherence and aggregate qualification**.
- **No bypass**: `compose_snapshot()` is the only API that can return `QUALIFIED`;
  `resolve_cutoff_snapshot` (M4) is per-fact eligibility only, not a qualification verdict.
- Composer must not import `models/`, `reporting/`, `telegram_bot/`, and must not create a
  `data → analysis` cycle.

### Q2 — Entity identity (LOCKED)

- **CIK is authoritative** for consolidated snapshots; snapshot declares `entity_cik`
  explicitly.
- **Cross-CIK composition fails closed** (`ENTITY_MISMATCH`).
- **Accession→CIK consistency** verified (accession prefix = CIK).
- Exceptions (co-registrant/guarantor, successor/predecessor, share classes under one CIK)
  are documented separately and out of Phase 1; no silent cross-entity mixing.

### Q3 — Period coherence (LOCKED)

Five non-conflated dimensions: (1) period boundaries, (2) fiscal period + period type,
(3) duration vs instant semantics, (4) disclosure/availability time, (5) historical cutoff.
- Annual/quarterly not silently mixed (explicit `period_policy`; TTM out of scope).
- Shares outstanding = **instant** fact with explicit as-of alignment.
- Restatements conservative: conflicting versions refused, not silently selected.

### Q4 — M4 mapping identity (LOCKED; implementation deferred)

- Minimal M4 correction **authorized for the future implementation phase**.
- **At minimum bind `source_sha256`** (`ident.source_sha256 == prov.source_sha256`) →
  fail closed on mismatch.
- **Do not blindly bind `source_evidence_id`** until its scope (observation- vs
  definition-scoped) and fixture compatibility are documented.
- Add **CIK, accession, unit** checks at the integration boundary (M5 composer for
  CIK/accession; M4 for `source_sha256`).
- All mismatches fail closed with machine-readable reasons. **Not implemented here.**

### Q5 — A02 (LOCKED)

- `data/pit_contracts.py` stays **outside M5 core scope** absent a demonstrated dependency.
- A02 `PitValuationSnapshot` (valuation vintage) is distinct from the M5 evidence snapshot;
  reference, do not reuse.

---

## 5. Aggregate qualification contract (summary)

Full contract: TEST_SPEC §13.

- **Individual eligibility** (M4, unchanged): genuine M2 observation + empty `issues()` +
  `check_eligibility` + accepted/bound M3 mapping + `availability <= cutoff` + no
  conflict refusal.
- **Complete**: every required fact (`revenue`, `ebit`, `free_cash_flow`,
  `shares_outstanding`) individually eligible.
- **Entity-coherent**: all facts share the declared `entity_cik`; accession prefix = CIK.
- **Period-coherent**: duration facts share boundaries; period types consistent; instant
  shares aligned; no silent annual/quarterly mixing.
- **Aggregate precedence (fail-closed):** `REFUSED` > `PARTIAL` > `INCOHERENT` >
  `QUALIFIED`.
- **A snapshot containing ineligible required facts must never report `QUALIFIED`.**
- **Partial snapshots** may be returned as `PARTIAL` with a named `missing`/`failed` list,
  and are never consumed as qualified. M4's per-fact fail-closed behaviour is not weakened.

---

## 6. Remaining ambiguities (explicitly deferred, not blocking this revision)

These are recorded so Phase 1 does not silently assume an answer:

1. **Q4a — `source_evidence_id` scope.** Observation-scoped (bind it, update fixtures) vs
   definition-scoped (do not bind; enforce entity/accession in M5). `source_sha256` is bound
   regardless.
2. **Q2a — legitimate cross-entity exceptions.** Exact rules for co-registrant/guarantor
   sets, successor/predecessor entities, and multi-class share structures.
3. **Q3a — instant-fact as-of tolerance.** The numeric tolerance for aligning shares to the
   period boundary.
4. **Q3b — annual/quarterly/TTM policy.** `period_policy` semantics; TTM construction is out
   of M5 scope but must be named.
5. **Q3c — restatement policy.** Phase 1 = refuse-on-conflict; "latest admissible wins" is a
   Phase 2 decision requiring provenance retention.
6. **EBIT concept identity.** `us-gaap:OperatingIncomeLoss` vs a derived EBIT; banks excluded.
7. **Shares concept.** `dei:EntityCommonStockSharesOutstanding` (instant) and its period-type
   binding.
8. **FCF material source concepts** (OCF, CapEx, …) and the exact arithmetic the snapshot
   binds.

None of these is implemented or assumed in this revision; they are inputs to the Phase 1
test-first implementation.

---

## 7. Safety confirmation

- **No production source change.** ✅
- **No existing test change.** ✅
- **No `main` modification.** ✅ (`main` = `730702d`, `origin/main` = `38cf7ab`).
- **No Git history modification** — no reset, no rewrite, no force-push, **no commit**
  (ending SHA == starting SHA `d6be0ce`). ✅
- **PR #9 not cherry-picked.** ✅
- **Unrelated/untracked files preserved** (Role B review untouched). ✅
- **Documentation-only.** No Phase 1 implementation started. ✅

---

## 8. Verdict

**PHASE 0 REVISION 1 COMPLETE — READY FOR ROLE B FINAL DESIGN REVIEW.**

The Role B findings are incorporated: PR #9 is recorded and explicitly **not** attributed to
`main`; GAP-M5-1 is reclassified HIGH as a confirmed behavioural defect; partial-snapshot
aggregate `ELIGIBLE` and the `eligible_facts()` subset behaviour are documented; the three
gaps are recorded as independently reproduced; the exact Role B test results are recorded;
Q1–Q5 are locked; the aggregate qualification contract is defined; and the mandatory P0/P1
tests are specified. Remaining ambiguities are enumerated for Phase 1. No production fix or
Phase 1 work was performed.

---

## 9. Revision 2 addendum — RDC-1…RDC-7 incorporated

Role B's final design review (`T18_A03_M5_ROLE_B_FINAL_DESIGN_REVIEW.md`) returned
**ACCEPT WITH REQUIRED DESIGN CHANGES** and raised seven required design changes (RDC-1…RDC-7).
They are now incorporated into `T18_A03_M5_TEST_SPEC.md` **§16** (final contract lock):

| RDC | Resolution (TEST_SPEC §16) |
|---|---|
| RDC-1 Consumer authorization | `compose_snapshot()` is the only `QUALIFIED` producer; a **sealed `QualifiedSnapshot` capability** (module-private seal, no public constructor) is the only input accepted by the valuation gate; `require_concept_mapping=True` is forced; M4 snapshot/`eligible_facts()`/`QualifiedInputs.ok` are explicitly non-qualifying. §16.1 |
| RDC-2 Aggregate precedence | `REFUSED > PARTIAL > INCOHERENT > QUALIFIED`; PARTIAL+incoherence ⇒ PARTIAL with coherence diagnostic; empty ⇒ `REFUSED/NO_OBSERVATIONS`; `MISSING_EVIDENCE` is per-fact, not a top-level status. §16.2 |
| RDC-3 Missing/failed/optional | Distinct `missing` / `failed` / `optional_missing` / `diagnostics`; explicit `required`/`optional`; optional never satisfies required completeness. §16.3 |
| RDC-4 Entity identity | Canonical 10-digit CIK; 1..10-digit input normalized; accession-prefix = CIK; mismatch ⇒ `ENTITY_MISMATCH`; consolidated≠subsidiary; exceptions unsupported in Phase 1. §16.4 |
| RDC-5 Period type | Sourced only from `mapping_decision.source_definition["period_type"]`; never inferred; absent/ambiguous ⇒ `REFUSED/PERIOD_TYPE_UNPROVEN`. §16.5 |
| RDC-6 Period policy | Annual/quarterly refused by default; TTM unsupported; restatement conflict refused; shares instant with exact as-of equality (no tolerance). §16.6 |
| RDC-7 Reason codes | Closed `SnapshotReasonCode` enum; terminal codes only from the enum. §16.7 |

Also added: the consumer-bypass inventory **B1–B11** with planned tests (§16.8), the updated
Phase 1 dependency order (§16.9), Revision 2 acceptance criteria (§16.10), and explicitly
deferred items (§16.11).

Revision 1 §4 (Q1–Q5) remains locked; where §16 is more specific than Revision 1, **§16
governs**. No production source, existing test, `main`, or history was modified; no commit,
no Phase 1 implementation.

*Revision 2 status: see `T18_A03_M5_PHASE0_REVISION2.md`.*
