# T18-A03-M5 — PHASE 0 REVISION 3 (Role A)

Status: **PHASE 0 REVISION 3 — DOCUMENTATION ONLY**
Objective: resolve the two blocking conditions from
`T18_A03_M5_ROLE_B_FINAL_CONTRACT_ACCEPTANCE.md` — **C-1** (forge-resistant
`QualifiedSnapshot` capability) and **C-2** (normative reason-code → status mapping).
No Phase 1 work was started.

Governing principle (unchanged): **宁可少一个 SOLVED，也不能多一个错误的 SOLVED.**

Role B inputs:
- `T18_A03_M5_ROLE_B_REVIEW.md` — ACCEPT WITH REQUIRED CHANGES.
- `T18_A03_M5_ROLE_B_FINAL_DESIGN_REVIEW.md` — ACCEPT WITH REQUIRED DESIGN CHANGES.
- `T18_A03_M5_ROLE_B_FINAL_CONTRACT_ACCEPTANCE.md` — **ACCEPT WITH CONDITIONS** (C-1, C-2 blocking).

---

## 1. Baseline verification

| Item | Value |
|---|---|
| Branch | `agent/t18-a03-m5-phase0` |
| Starting HEAD SHA | `d6be0ce2f31902978cc16890fd6edab41844cd2a` |
| Ending HEAD SHA | `d6be0ce2f31902978cc16890fd6edab41844cd2a` (**unchanged — no commit**) |
| `origin/main` | `38cf7abfc9e2b7f00ea4d4de5761b079e3762a25` |
| Local `main` | `730702d772c56c3ec1150dce4a79f58e9afcb76d` (untouched) |
| History | not reset, rebased, cherry-picked, committed, or pushed |
| PR #9 | not modified / not cherry-picked |

Working tree before this revision: `BASELINE` + `TEST_SPEC` modified; `REVISION1`,
`REVISION2`, both Role B docs untracked. Both Role B documents are preserved unchanged.

---

## 2. Exact files changed

| File | Change |
|---|---|
| `docs/audit/T18_A03_M5_TEST_SPEC.md` | Header → Revision 3; C-1/C-2 notes at §16.1/§16.2/§16.7; **new §17** — C-1 hardened capability design, C-2 normative 17-code mapping, test obligations, preservation confirmation. |
| `docs/audit/T18_A03_M5_PHASE0_REVISION3.md` | **New** (this file) — Revision 3 report. |
| `docs/audit/T18_A03_M5_PHASE0_BASELINE.md` | Unchanged in Rev3 (carries Rev1 edits). |
| `docs/audit/T18_A03_M5_PHASE0_REVISION1.md` | Unchanged in Rev3. |
| `docs/audit/T18_A03_M5_PHASE0_REVISION2.md` | Unchanged in Rev3. |
| Both Role B docs | Unchanged (preserved). |

No production source or existing test was modified.

---

## 3. C-1 design decisions

**Problem (from Role B):** the `frozen dataclass + object() sentinel + isinstance` design is
forgeable through standard API operations — reproduced: `dataclasses.replace` (seal copied,
hand-built `QUALIFIED` snapshot accepted), `copy`/`deepcopy` (mutable nested facts), pickle
(`__post_init__` skipped), subclass (`isinstance`), `__new__` (bypasses `__post_init__`).

**Resolution — two independent mechanisms (not a sentinel-in-dataclass):**

1. **Private issuance token** gates construction: only `compose_snapshot()` can create a
   `QualifiedSnapshot`; `HistoricalEvidenceSnapshot` has no public constructor that accepts a
   `status` (only classmethods for non-qualified statuses + a module-private `_qualified`).
2. **HMAC over a deterministic content fingerprint** binds the capability to the exact
   payload: `_mac = HMAC-SHA256(_CAPABILITY_KEY, fingerprint + canonical(cutoff, entity_cik))`.
   The gate re-derives the MAC and fingerprint and compares with `hmac.compare_digest`.

**Operation contract (expected behaviour, each with a test):**

| Operation | Expected |
|---|---|
| `QualifiedSnapshot(payload)` | `TypeError` (no public ctor) |
| `HistoricalEvidenceSnapshot(status=QUALIFIED)` | `TypeError`/`ValueError` (`init=False`) |
| `dataclasses.replace(qs, ...)` | `TypeError` (not a dataclass) |
| `dataclasses.replace(snapshot, status=...)` | `TypeError` |
| `copy.copy(qs)` / `copy.deepcopy(qs)` | returns `self` (same identity) |
| `pickle.dumps(qs)` | `TypeError` (no serialization) |
| `pickle.loads(crafted)` | cannot reconstruct; gate rejects |
| `class Evil(QualifiedSnapshot)` | `TypeError` (`__init_subclass__`) |
| `__new__` + `object.__setattr__` | gate rejects (MAC mismatch / type exact) |
| mutate `payload.facts` | `TypeError` (deep-frozen) |
| swap payload | MAC mismatch |
| stale cutoff / entity | gate rejects |
| fingerprint substitution | gate recomputes → mismatch |
| forged MAC | `compare_digest` fails |

**Gate:** `type(qs) is QualifiedSnapshot` (not `isinstance`); status `QUALIFIED`; recompute
MAC + fingerprint; check cutoff/entity binding; fail closed otherwise.

**Fingerprint commits to:** entity CIK, cutoff, required/optional, per-fact concept/taxonomy/
unit/period attributes/value (`float.hex()`)/source_evidence_id/source_sha256/status/codes,
snapshot status/codes, composition/period policy. Deterministic canonicalization (sorted
keys, tuples, ISO dates, `float.hex()`).

**Protection scope:** protects against accidental misuse, public construction, replace/copy/
pickle/subclass/`__new__`, mutable nested state, stale reuse, fingerprint substitution, and
ordinary consumer bypasses. **Does not** protect against arbitrary malicious code in the same
process (it can import `_CAPABILITY_KEY` or monkeypatch); that is explicitly out of scope.

---

## 4. C-2 complete normative mapping table (all 17 codes)

Status derivation (in order; precedence unchanged `REFUSED > PARTIAL > INCOHERENT > QUALIFIED`):
empty → REFUSED(`NO_OBSERVATIONS`); invalid cutoff → REFUSED; internal error → REFUSED;
invalid declared CIK → REFUSED; cross-accession policy → REFUSED; TTM → REFUSED; any required
fact missing/failed → PARTIAL; all required eligible but entity/period incoherent →
INCOHERENT; otherwise QUALIFIED.

| Code | Kind | Terminal/diag | Status | Coexists | Contributes | Blocks QUALIFIED | Precedence |
|---|---|---|---|---|---|---|---|
| `NO_OBSERVATIONS` | snapshot-policy | terminal | REFUSED | none | — | yes | REFUSED |
| `INVALID_CUTOFF` | snapshot-policy | terminal | REFUSED | per-fact `CUTOFF_INVALID` | `failed` | yes | REFUSED |
| `SNAPSHOT_ERROR` | snapshot-policy | terminal | REFUSED | any diagnostic | — | yes | REFUSED |
| `MISSING_REQUIRED` | aggregate | terminal | PARTIAL | `INELIGIBLE_REQUIRED` | `missing` | yes | PARTIAL |
| `INELIGIBLE_REQUIRED` | aggregate | terminal | PARTIAL | `MISSING_REQUIRED` | `failed` | yes | PARTIAL |
| `ENTITY_MISMATCH` | coherence | terminal | INCOHERENT / PARTIAL (incomplete) | `PERIOD_*` | `diagnostics` | yes | INCOHERENT |
| `ACCESSION_CIK_MISMATCH` | per-fact | terminal | PARTIAL (required) | per-fact codes | `failed` | yes | PARTIAL |
| `CIK_INVALID` | snapshot-policy | terminal | REFUSED | any diagnostic | — | yes | REFUSED |
| `PERIOD_TYPE_UNPROVEN` | per-fact | terminal | PARTIAL (required) | per-fact codes | `failed` | yes | PARTIAL |
| `PERIOD_MISMATCH` | coherence | terminal | INCOHERENT | `MIXED_*`, `INSTANT_*` | `diagnostics` | yes | INCOHERENT |
| `MIXED_ANNUAL_QUARTERLY` | coherence | terminal | INCOHERENT | `PERIOD_MISMATCH` | `diagnostics` | yes | INCOHERENT |
| `INSTANT_MISALIGNED` | coherence | terminal | INCOHERENT | `PERIOD_MISMATCH` | `diagnostics` | yes | INCOHERENT |
| `TTM_UNSUPPORTED` | snapshot-policy | terminal | REFUSED | any diagnostic | — | yes | REFUSED |
| `RESTATEMENT_CONFLICT` | per-fact | terminal | PARTIAL (required) | per-fact codes | `failed` | yes | PARTIAL |
| `UNIT_MISMATCH` | per-fact | terminal | PARTIAL (required) | per-fact codes | `failed` | yes | PARTIAL |
| `CROSS_ACCESSION` | snapshot-policy | terminal | REFUSED | any diagnostic | — | yes | REFUSED |
| `MAPPING_NOT_AUTHORIZED` | per-fact | terminal | PARTIAL (required) | per-fact codes | `failed` | yes | PARTIAL |

**Explicit resolutions:**
- `PERIOD_TYPE_UNPROVEN` → per-fact `failed` → **PARTIAL** (supersedes §16.5's "REFUSED"
  wording; the period-type *source* rule is unchanged).
- `UNIT_MISMATCH` → per-fact `failed` → **PARTIAL**.
- `MISSING_EVIDENCE` → per-fact `QualificationStatus`, not a snapshot code; contributes to
  `missing`/`optional_missing`.
- Empty → **REFUSED/NO_OBSERVATIONS**.
- PARTIAL + coherence → **PARTIAL**; coherence codes in `diagnostics`.
- Entity contradiction (RDC-4 "REFUSED" vs §16.2 "INCOHERENT"): `ENTITY_MISMATCH` is a
  **coherence** code → **INCOHERENT** when all required eligible, **PARTIAL** when incomplete;
  `CIK_INVALID` remains REFUSED. RDC-4 normalization/binding unchanged.

No code has an undefined or ambiguous status. No new status values were introduced.

---

## 5. Test obligations added

**C-1 (15):** `test_cap_direct_construction_refused`, `test_cap_public_snapshot_qualified_refused`,
`test_cap_replace_refused`, `test_cap_snapshot_replace_refused`, `test_cap_copy_returns_self`,
`test_cap_deepcopy_returns_self`, `test_cap_pickle_refused`, `test_cap_unpickle_rejected`,
`test_cap_subclass_refused`, `test_cap_new_bypass_rejected`, `test_cap_nested_mutation_refused`,
`test_cap_payload_swap_mac_mismatch`, `test_cap_stale_cutoff_rejected`,
`test_cap_fingerprint_substitution_rejected`, `test_cap_forged_mac_rejected`.

**C-2 (10):** `test_status_mapping_covers_all_17_codes`,
`test_status_mapping_every_code_has_exactly_one_status`, `test_status_mapping_refused_precedence`,
`test_status_mapping_partial_keeps_coherence_diagnostics`,
`test_status_mapping_entity_mismatch_incoherent_when_all_eligible`,
`test_status_mapping_entity_mismatch_partial_when_incomplete`,
`test_status_mapping_period_type_unproven_partial`, `test_status_mapping_unit_mismatch_partial`,
`test_status_mapping_empty_refused_no_observations`,
`test_status_mapping_missing_evidence_not_a_snapshot_code`.

---

## 6. Preservation confirmation

RDC-2…RDC-7 and all previously accepted rules are retained. Only (a) the capability design
(C-1) and (b) the per-code status assignment (C-2) changed. Unchanged: CIK normalization and
accession-prefix binding; period-type source; annual/quarterly refusal; shares exact-date
alignment; restatement conflict refusal; TTM unsupported; required-vs-optional semantics;
B1–B11 bypass inventory; deferred-risk boundaries. EBIT/shares/FCF concept identities remain
explicitly deferred; SOTP and legacy no-context ReverseDCF remain explicitly non-M5-qualified.

**No implementation work began.** No production source, existing test, `main`, `origin/main`,
PR #9, or unrelated file was modified; no commit or push was made.

---

## 7. Status

**PHASE 0 REVISION 3 COMPLETE — AWAITING ROLE B INDEPENDENT RE-REVIEW.**

Phase 0 is **not** declared closed. Role B must re-review C-1/C-2 before Phase 1 is
authorized.
