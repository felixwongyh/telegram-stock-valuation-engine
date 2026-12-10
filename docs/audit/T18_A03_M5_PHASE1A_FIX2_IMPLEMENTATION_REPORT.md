# T18-A03-M5 — PHASE 1A FIX2 IMPLEMENTATION REPORT

Status: **PHASE 1A FIX2 IMPLEMENTATION COMPLETE — AWAITING ROLE B INDEPENDENT RE-REVIEW**

Phase 1B remains **PROHIBITED**. This is not an acceptance.

---

## 1. Baseline and FIX2 branch

| Item | Value |
|---|---|
| FIX1 backup commit | `05830acda6f1289a44101f74c9822726d290f6dc` |
| FIX1 parent | `d6be0ce2f31902978cc16890fd6edab41844cd2a` |
| FIX2 branch | `agent/t18-a03-m5-phase1a-fix2` |
| FIX2 implementation commit | `e2cda151777378b68516692c0d5a82a7d2d48df5` |
| FIX2 implementation commit parent | `05830acda6f1289a44101f74c9822726d290f6dc` (FIX1) |
| FIX2 branch ending SHA | the commit that adds this report on top of `e2cda151…`; recorded in the final implementation response |

The FIX1 backup branch `backup/t18-a03-m5-phase1a-fix1` and its remote ref remain at
`05830acda6f1289a44101f74c9822726d290f6dc`. It was not modified, rebased,
amended, or force-pushed. FIX2 was created as a separate branch retaining FIX1 as
its ancestor.

---

## 2. Exact changed files

| File | Change |
|---|---|
| `analysis/historical_evidence_snapshot.py` | added `MULTIPLE_OBSERVATIONS` to the group conflict-code handling; mapped it to `SnapshotReasonCode.RESTATEMENT_CONFLICT` |
| `tests/audit/test_t18_a03_m5_snapshot_composer.py` | 6 new FIX2 regression tests (required, optional, mixed, group-code coverage, other-refusal semantics, input-order stability) |
| `docs/audit/T18_A03_M5_PHASE1A_FIX2_IMPLEMENTATION_REPORT.md` | this report |

No Phase 0 document, M2/M3/M4 source, ReverseDCF/SOTP consumer, `main`, or
unrelated test/source was modified.

---

## 3. Root cause

Role B BLOCKER-1: the composer’s group conflict-code set recognized only:

- `CONFLICTING_FILINGS`
- `DUPLICATE_ACCESSION_CONFLICT`

M4 `resolve_cutoff_snapshot` returns `CutoffStatus.REFUSED` with
`MULTIPLE_OBSERVATIONS` for a deduped group with multiple distinct filings but
**equal values** (different accessions). M4’s contract explicitly says equal
values across distinct filings are **not** equivalence; which filing owns the
number is ambiguous. The composer ignored that refusal and qualified both facts.

---

## 4. Fix

In `analysis/historical_evidence_snapshot.py::compose_snapshot`:

- The group conflict-code set now includes `MULTIPLE_OBSERVATIONS` alongside
  `CONFLICTING_FILINGS` and `DUPLICATE_ACCESSION_CONFLICT`.
- The per-fact conflict marker remains `RESTATEMENT_CONFLICT`; the snapshot
  terminal status is at least `PARTIAL`, and no capability is issued.
- `_CODE_TO_SNAPSHOT["MULTIPLE_OBSERVATIONS"] = RESTATEMENT_CONFLICT` was added
  for completeness.
- No other refusal code was added to the conflict set; all other M4 refusal
  reasons keep their per-fact semantics.

The fix does not weaken M4’s refusal: the composer now obeys the existing M4
refusal instead of overriding it.

---

## 5. Original Role B exploit reproduction

Public `compose_snapshot` API, real M2/M3/M4 dataclasses:

```
accession A: 0000320193-24-000001
accession B: 0000320193-24-000002
equal value: 1.0
```

| Tree | M4 `resolve_cutoff_snapshot` | M5 composer |
|---|---|---|
| FIX1 `05830ac` (temp archive) | `REFUSED ['MULTIPLE_OBSERVATIONS']` | **`QUALIFIED`, `qualified=True`**, facts a/b `QUALIFIED` |
| FIX2 `e2cda15` (working tree) | `REFUSED ['MULTIPLE_OBSERVATIONS']` | **`PARTIAL`**, `INELIGIBLE_REQUIRED` + `RESTATEMENT_CONFLICT`, facts a/b `REJECTED`, `qualified=False` |

The FIX1 vulnerability is independently reproduced; FIX2 eliminates it.

---

## 6. Required regression results

| Scenario | FIX2 result |
|---|---|
| Required same-value multi-filing (different accessions) | `PARTIAL`; `RESTATEMENT_CONFLICT`; both facts `REJECTED`; `qualified=None` |
| Optional same-value multi-filing (independent required fact) | `PARTIAL`; `RESTATEMENT_CONFLICT`; optional facts `REJECTED`; required fact `QUALIFIED`; `qualified=None` |
| Mixed required + optional conflict groups + valid independent group | `PARTIAL`; `RESTATEMENT_CONFLICT`; all conflict facts `REJECTED`; valid required fact `QUALIFIED`; `qualified=None` |
| Input order reversed | identical status, facts, reason codes, and fingerprint |
| Other refusal reason (`FUTURE_INFORMATION`) required | fact `REJECTED`, `FUTURE_INFORMATION`, no `RESTATEMENT_CONFLICT`; `PARTIAL`; no capability |
| Other refusal reason (`FUTURE_INFORMATION`) optional | fact `REJECTED`, `FUTURE_INFORMATION`, no `RESTATEMENT_CONFLICT`; existing optional semantics preserved; the refused fact is **not** `QUALIFIED` |

The optional `FUTURE_INFORMATION` case intentionally preserves the existing
optional-fact contract: a non-conflict optional failure is `optional_failed` and
does not block the required capability, but the refused fact is never
`QUALIFIED`. Conflict/ambiguity groups (including optional ones) now block
`QUALIFIED` and issue no capability.

---

## 7. Complete M4 REFUSED reason-code audit

`PitCutoffReasonCode` members (from `data/pit_cutoff_resolver.py`):

**Group-level conflict/ambiguity refusals** (produced by `_conflict_code` /
`_resolve_group`; now all handled as group conflicts):

- `CONFLICTING_FILINGS`
- `DUPLICATE_ACCESSION_CONFLICT`
- `MULTIPLE_OBSERVATIONS` ← newly handled by FIX2

**Per-fact / container refusals** (handled by the per-fact loop or the
container/cutoff refusal path; never mapped to `RESTATEMENT_CONFLICT`):

`FUTURE_INFORMATION`, `AVAILABILITY_MISSING`, `AVAILABILITY_BEFORE_FILING`,
`AVAILABILITY_UNRESOLVABLE`, `AVAILABILITY_POLICY_INVALID`, `NAIVE_TIMESTAMP`,
`UNKNOWN_PUBLICATION_TIME`, `AMENDMENT_SCOPE_UNKNOWN`, `PERIOD_END_SUBSTITUTED`,
`FILING_DATE_MISSING`, `FILING_DATE_INVALID`, `FILING_DATE_BEFORE_PERIOD_END`,
`PERIOD_END_MISSING`, `PERIOD_END_INVALID`, `CIK_MISSING`, `CIK_INVALID`,
`ACCESSION_MISSING`, `ACCESSION_MALFORMED`, `FORM_MISSING`, `CONCEPT_MISSING`,
`UNIT_MISSING`, `SOURCE_EVIDENCE_MISSING`, `SOURCE_SHA256_MISSING`,
`SOURCE_SHA256_MALFORMED`, `SOURCE_PROVENANCE_MISSING`, `DATA_VERSION_MISSING`,
`VALUE_MISSING`, `VALUE_NON_FINITE`, `CUTOFF_INVALID`, `NON_UTC_TIMEZONE`,
`NO_OBSERVATIONS`, `OBSERVATION_INVALID`, `POLICY_INVALID`, `M2_REFUSED`,
`M2_INVALID`, `CONCEPT_MAPPING_INVALID`, `CONCEPT_MAPPING_NOT_ACCEPTED`,
`CONCEPT_MAPPING_MISSING`, `CONCEPT_MAPPING_IDENTITY_MISMATCH`,
`CONCEPT_MAPPING_IDENTITY_UNPROVABLE`, `CONCEPT_MAPPING_UNAUTHORIZED`,
`AMENDMENT_UNCERTAIN`.

No per-fact refusal is treated as a restatement conflict. The per-fact loop never
marks a refused fact `QUALIFIED`; required refusals produce `PARTIAL`, optional
refusals produce `optional_failed` under the existing contract. The only
group-level refusals are the three listed above, and all three now block
`QUALIFIED` and capability issuance.

---

## 8. Test and lint results

| Command | Result |
|---|---|
| `pytest -q tests/audit/test_t18_a03_m5_snapshot_composer.py` | **197 passed** (191 FIX1 + 6 FIX2) |
| `pytest -q tests/audit` | **1612 passed** |
| Focused M2/M3/M4/A04 (`test_t18_a03_m2_*`, `test_t18_a03_m3_concept_resolver.py`, `test_t18_a03_m4_*`, `test_t18_a04_valuation_qualification.py`) | **553 passed** |
| `pytest -q` | **4287 passed, 25 skipped, 2 failed, 1 error** |
| `pytest -q --ignore=tests/audit/test_t18_a03_m5_snapshot_composer.py` | **4090 passed, 25 skipped, same 2 failed, 1 error** |
| `ruff check --select E4,E7,E9,F` (changed files) | **All checks passed** |

Pre-existing failures independently reproduced at the FIX1 parent `d6be0ce` in a
temporary archive:

- `tests/test_c_f2_env_isolation.py::test_no_test_module_writes_env_at_import_time`
  — 1 failed, 10 passed at `d6be0ce`; same at FIX2.
- `tests/test_c_f2_env_isolation.py::test_nested_pins_restore_to_the_outer_value`
  — 2 failed, 41 passed when `tests/audit/test_t16_adversarial_solved.py` is
  collected first; same at `d6be0ce` and FIX2.
- `scripts/test_phase1_refactoring.py::test_share_count` — `fixture 'ticker' not
  found`; same at `d6be0ce` and FIX2.

FIX2 adds 6 passing tests and does not introduce new failures.

---

## 9. Remaining risks

- **M4 binding gap (MEDIUM):** `data/pit_cutoff_resolver.py::_bind_mapping_identity`
  still does not compare `source_sha256` / `source_evidence_id`; the composer
  compensates at the Phase 1A boundary. Other M4 consumers remain exposed.
- **Evidence-ID alignment (MEDIUM):** production M2/M3 `source_evidence_id`
  formats must align; otherwise the composer refuses all mappings (fail-closed,
  non-functional). Verify in Phase 1B.
- **Hostile same-process containers (LOW):** a malicious `Mapping`/iterable can
  raise unexpected `RuntimeError`; it cannot produce `QUALIFIED` and is outside
  the accepted threat model.
- **`required`/`optional` dict/set permissiveness (LOW):** keys are accepted as
  names; not a false-qualified path.
- **INVALID_CUTOFF diagnostics (LOW):** identify the invalid field but do not
  echo the rejected value.
- **Same-process token surfaces (LOW):** `_ISSUANCE_TOKEN` / `_CAPABILITY_KEY`
  and `object.__new__(HistoricalEvidenceSnapshot)` are outside the threat model.

---

## 10. Integrity confirmation

- Phase 0 artifacts: unchanged (SHA256 verified).
- M2/M3/M4 source: unchanged.
- ReverseDCF/SOTP consumers: unchanged.
- FIX1 backup branch and remote ref: unchanged at `05830ac`.
- `main`: not modified.
- Phase 1B: not started; still prohibited.

**PHASE 1A FIX2 IMPLEMENTATION COMPLETE — AWAITING ROLE B INDEPENDENT RE-REVIEW.**
