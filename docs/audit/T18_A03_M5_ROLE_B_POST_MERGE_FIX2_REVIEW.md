# T18-A03-M5 — ROLE B POST-MERGE FIX2 INDEPENDENT REVIEW

Auditor: Role B (independent)
Audited HEAD: `b326a5587887b75165acf4f3c4285e44d8178c03`
Merge commit: `b326a5587887b75165acf4f3c4285e44d8178c03`
Status: **ACCEPT — POST-MERGE FIX2 AUDIT PASSED**

Phase 1B remains **PROHIBITED** until a separate explicit authorization is issued after ACCEPT.

---

## A. Overall verdict

**ACCEPT** for the audited merged HEAD `b326a5587887b75165acf4f3c4285e44d8178c03`.

The merge is a clean union of the FIX2 branch and the external A13 collector change.
The FIX2 implementation files in the merged tree are byte-identical to the pre-merge
FIX2 HEAD `0ffbb73`; the merge did not alter the M5 composer, its tests, Phase 0
artifacts, M2/M3/M4 source, or ReverseDCF/SOTP consumers. The FIX2 correction
eliminates the original BLOCKER; no merge-introduced false-qualified path was found.

A separate **process finding** is recorded in §L: PR #12 was merged before this Role B
review. That is a process violation, not a code defect in the audited HEAD.

---

## B. Stage 0 — merge baseline and ancestry

| Item | Value |
|---|---|
| Audit branch context | `agent/t18-a03-m5-phase1a-fix2` at `0ffbb73`; audit executed in a detached worktree at `b326a55` |
| Current branch HEAD | `0ffbb734cab70e0a1365a4e651bc723244e5fbff` |
| Local `main` | `730702d772c56c3ec1150dce4a79f58e9afcb76d` |
| `origin/main` / audited HEAD | `b326a5587887b75165acf4f3c4285e44d8178c03` |
| Merge commit | `b326a5587887b75165acf4f3c4285e44d8178c03` |
| Merge parent 1 | `6ba79bab0cfb6e432578bf5255e16516ce39d6da` (pre-merge main) |
| Merge parent 2 | `0ffbb734cab70e0a1365a4e651bc723244e5fbff` (FIX2 pre-merge HEAD) |
| FIX2 implementation commit | `e2cda151777378b68516692c0d5a82a7d2d48df5` |
| FIX1 backup | `05830acda6f1289a44101f74c9822726d290f6dc` |

Ancestry verified:

- `0ffbb73` (FIX2) is an ancestor of `b326a55` — **YES**.
- `05830ac` (FIX1) is an ancestor of `b326a55` — **YES**.
- `e2cda15` (FIX2 implementation) is an ancestor of `0ffbb73` and therefore of `b326a55`.

---

## C. Merge diff review

`git diff 0ffbb73 b326a55` (merge introduced, relative to FIX2):

| File | Change |
|---|---|
| `benchmark/collector.py` | modified — A13 hostile price-timestamp serialization |
| `tests/audit/test_t18_a13_fix1_collector_hostile_timestamp.py` | added — A13 regression tests |

`git diff 6ba79bab b326a55` (merge introduced, relative to pre-merge main):

- `analysis/__init__.py`
- `analysis/historical_evidence_snapshot.py`
- `docs/audit/T18_A03_M5_PHASE0_BASELINE.md`
- `docs/audit/T18_A03_M5_PHASE1A_FIX1_IMPLEMENTATION_REPORT.md`
- `docs/audit/T18_A03_M5_PHASE1A_FIX2_IMPLEMENTATION_REPORT.md`
- `docs/audit/T18_A03_M5_TEST_SPEC.md`
- `tests/audit/test_t18_a03_m5_snapshot_composer.py`

The two file sets are disjoint: the merge is a clean union with no conflict-resolution
changes. No additional source, test, or documentation change touches the M5 audit
contract. The M5 module and test contain **no** `benchmark` references, so the A13
collector change cannot affect the composer’s qualification path.

FIX2 files in the merged tree are byte-identical to `0ffbb73`:

| File | SHA256 (FIX2 and merged) |
|---|---|
| `analysis/historical_evidence_snapshot.py` | `ffc5e66359b7f8c274f9d3742e2b44cc970d641954b779dfef6186ff149d18d5` |
| `analysis/__init__.py` | `082d2fd20f7a8139e31e55f5ea4fd80b0a17550597c5e7ccc7abbc3e2810070d` |
| `tests/audit/test_t18_a03_m5_snapshot_composer.py` | `3a7c3a16d3037a3d2417d0d1d52e5704c172b8e6895c44335c9f4dc36ec7852d` |
| `docs/audit/T18_A03_M5_PHASE1A_FIX2_IMPLEMENTATION_REPORT.md` | `3944393313f756cbf906cb1e78e0dcbfd6bb5b34f1f12ce49cebe8fed2c84def` |

Phase 0 artifacts, `data/pit_cutoff_resolver.py`, `data/filing_facts.py`,
`data/sec_concept_resolver.py`, `models/reverse_dcf.py`, and `models/sotp.py` are
unchanged between `0ffbb73` and `b326a55` (empty diff).

---

## D. Repository integrity

- Phase 0 artifacts: unchanged in the merge tree.
- M2/M3/M4 source: unchanged.
- ReverseDCF/SOTP consumers: unchanged.
- FIX1 and FIX2 history: preserved; FIX1 `05830ac` and FIX2 `0ffbb73` are ancestors of the merged HEAD.
- FIX1 backup branch and remote ref: still `05830acda6f1289a44101f74c9822726d290f6dc`.
- No accidental unrelated modification in the M5 files; the only unrelated merge addition is the A13 collector change, which does not touch the M5 contract.

---

## E. Independent exploit reproduction

Public `compose_snapshot` API, real M2/M3/M4 dataclasses:

```
accession A: 0000320193-24-000001
accession B: 0000320193-24-000002
equal value: 1.0
```

| Tree | M4 `resolve_cutoff_snapshot` | M5 composer |
|---|---|---|
| FIX1 `05830ac` (archive) | `REFUSED ['MULTIPLE_OBSERVATIONS']` | **`QUALIFIED`, `qualified=True`** — original BLOCKER reproduced |
| Merged `b326a55` (worktree) | `REFUSED ['MULTIPLE_OBSERVATIONS']` | **`PARTIAL`**, `INELIGIBLE_REQUIRED` + `RESTATEMENT_CONFLICT`, `qualified=False` — corrected |

---

## F. Adversarial test results

Independent probes against the merged worktree (`b326a55`): **22 passed / 0 failed**.

Covered and independently reproduced:

- `MULTIPLE_OBSERVATIONS` required group → `PARTIAL`, `RESTATEMENT_CONFLICT`, both facts `REJECTED`, no capability.
- `MULTIPLE_OBSERVATIONS` optional group (independent required fact) → `PARTIAL`, optional facts `REJECTED`, no capability.
- Mixed required + optional conflict groups + valid independent group → `PARTIAL`, all conflict facts `REJECTED`, no capability.
- `CONFLICTING_FILINGS` and `DUPLICATE_ACCESSION_CONFLICT` → no capability.
- Exact provenance match → `QUALIFIED`.
- SHA mismatch and evidence-ID mismatch → `CONCEPT_MAPPING_PROVENANCE_MISMATCH`, no capability.
- `required=()`, required/optional overlap, undeclared observation, string `cross_accession_policy` → `CompositionInputError`.
- Missing required fact → `PARTIAL`, no capability.
- Canonicalization exception → `REFUSED`, `SNAPSHOT_ERROR`, no capability.
- External `_build` without token → `QualificationError`.
- Fact mutation after issuance → `require_qualified` rejects.
- Enum-class collision distinct; non-`str` enum rejected.
- `FUTURE_INFORMATION` required → fact `REJECTED`, `FUTURE_INFORMATION` (not `RESTATEMENT_CONFLICT`), no capability.
- `FUTURE_INFORMATION` optional → fact `REJECTED`, not `QUALIFIED`; existing optional semantics preserved.
- Input-order reversal → identical status and fingerprint.
- All three M4 group-level conflict codes present in `PitCutoffReasonCode`.

---

## G. Regression results

Executed against the merged worktree at `b326a55` (clean Git tree; `.cache`/`.env` copied from the working repository):

| Command | Result |
|---|---|
| Phase 1A module `tests/audit/test_t18_a03_m5_snapshot_composer.py` | **197 passed** |
| `tests/audit` (includes external A13 test) | **1638 passed** |
| Focused M2/M3/M4/A04 | **553 passed** |
| Full suite | **4313 passed, 25 skipped, 2 failed, 1 error** |
| Lint `E4,E7,E9,F` (FIX2 + external files) | **All checks passed** |

The two failures and one error are the known pre-existing ones and reproduce at the
FIX1 parent `d6be0ce` in a temporary archive:

- `tests/test_c_f2_env_isolation.py::test_no_test_module_writes_env_at_import_time`
  — 1 failed, 10 passed alone at `d6be0ce`; same at `b326a55`.
- `tests/test_c_f2_env_isolation.py::test_nested_pins_restore_to_the_outer_value`
  — 2 failed, 41 passed when `tests/audit/test_t16_adversarial_solved.py` is collected
  first; same at `d6be0ce` and `b326a55`.
- `scripts/test_phase1_refactoring.py::test_share_count` — `fixture 'ticker' not found`;
  same at `d6be0ce` and `b326a55`.

**Archive artifact note:** running the full suite in a plain `git archive` of the merge
produced a third failure, `test_shadow_phase_invariants.py::test_golden_fingerprints_are_unchanged_this_phase`,
because that test runs `git diff HEAD` and the archive has no `.git`. In the detached
worktree at `b326a55` the test passes. This is an audit-environment artifact, not a
merge regression.

---

## H. Test-quality assessment

- The merged Phase 1A test file is byte-identical to FIX2: 116 test functions / 197 cases.
- The FIX2 tests cover required, optional, mixed required/optional, all three M4 group
  conflict codes, other-refusal semantics, and input-order stability.
- The FIX1 test gap for `MULTIPLE_OBSERVATIONS` is closed.
- No vacuous assertion was found; the “all reason codes” test genuinely asserts each
  snapshot reason code through derivation.
- The optional `FUTURE_INFORMATION` test deliberately preserves the existing optional
  contract: the refused optional fact is not `QUALIFIED`, while the required fact can
  still authorize the snapshot. This is not a conflict-group acceptance.
- Residual test gaps: missing/blank/wrong-type provenance and resolver-exception paths
  are independently probe-covered but not dedicated regression tests; hostile
  same-process containers are outside the threat model.

---

## I. Remaining findings

| ID | Severity | Finding |
|---|---|---|
| MEDIUM-1 | MEDIUM | M4 `_bind_mapping_identity` still does not compare `source_sha256` / `source_evidence_id`; the composer compensates at the Phase 1A boundary. Other M4 consumers remain exposed (out of Phase 1A scope). |
| MEDIUM-2 | MEDIUM | Production M2/M3 `source_evidence_id` formats must align; otherwise the composer refuses all mappings (fail-closed, non-functional). Verify in Phase 1B. |
| MEDIUM-3 | MEDIUM | Missing dedicated regression tests for missing/blank/wrong-type provenance and resolver-exception paths (currently probe-covered). |
| LOW-1 | LOW | Hostile same-process `Mapping`/iterable can raise unexpected `RuntimeError`; it cannot produce `QUALIFIED` and is outside the accepted threat model. |
| LOW-2 | LOW | `required`/`optional` accept dict/set keys as names; permissive but not a false-qualified path. |
| LOW-3 | LOW | `INVALID_CUTOFF` / `CIK_INVALID` diagnostics identify the invalid field but do not echo the rejected value. |
| LOW-4 | LOW | `_ISSUANCE_TOKEN` / `_CAPABILITY_KEY` and `object.__new__(HistoricalEvidenceSnapshot)` are same-process bypass surfaces outside the threat model. |

No MEDIUM or LOW finding above produces a false-qualified path in the merged HEAD.

---

## J. Process finding — premature merge

PR #12 (base `main`, head `agent/t18-a03-m5-phase1a-fix2`) was merged at
`2026-12-10T11:59:21Z`, before this Role B review. The PR author/merger is
`felixwongyh`; the user confirmed they merged it. This is a process violation
relative to the earlier “do not merge into main / awaiting Role B independent
re-review” constraint.

This is **not** a code defect in the audited HEAD, and no merge-introduced
false-qualified path was found. It is recorded so future phases do not treat the
merge as a substitute for independent review.

---

## K. Verdict

**ACCEPT** for the audited merged HEAD `b326a5587887b75165acf4f3c4285e44d8178c03`.

- No false-`QUALIFIED` path was found in the merged implementation.
- `MULTIPLE_OBSERVATIONS` is handled as a group conflict; required, optional, and
  mixed conflict groups cannot issue a capability.
- Other M4 refusal reasons retain per-fact semantics and never mark a refused fact
  `QUALIFIED`.
- Provenance, required-facts, fail-closed, canonicalization, determinism, capability
  issuance, and regression checks pass.
- The merge introduced only the unrelated A13 collector change + test; the M5 files
  are byte-identical to the reviewed FIX2 HEAD.

**ACCEPT does not authorize Phase 1B.** Phase 1B remains prohibited until a separate
explicit authorization is issued after this ACCEPT.
