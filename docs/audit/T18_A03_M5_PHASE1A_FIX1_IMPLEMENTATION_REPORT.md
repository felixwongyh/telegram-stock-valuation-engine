# T18-A03-M5 — PHASE 1A FIX1 IMPLEMENTATION REPORT

Status: **PHASE 1A FIX1 IMPLEMENTATION COMPLETE — AWAITING ROLE B INDEPENDENT RE-REVIEW**

Phase 1B remains **unauthorized**. No consumer wiring was added.

---

## 1. Baseline and ending state

| Item | Value |
|---|---|
| Branch | `agent/t18-a03-m5-phase0` |
| Baseline SHA | `d6be0ce2f31902978cc16890fd6edab41844cd2a` |
| Ending SHA | `d6be0ce2f31902978cc16890fd6edab41844cd2a` (unchanged; no commit, no push) |
| `origin/main` | `38cf7abfc9e2b7f00ea4d4de5761b079e3762a25` |
| local `main` | `730702d772c56c3ec1150dce4a79f58e9afcb76d` |

Phase 0 artifact SHA256 values recorded before editing and re-verified after editing — **all unchanged**:

```
3edb68b962d7ee6b17a41037c39b724476b68d1fd72c82612d66522e475b420c  PHASE0_REVISION2.md
4a4e6af1d5bd0aff365080c3a8fff774c395d16fadca874ed9f0494f21a79707  TEST_SPEC.md
5bd13452a75010d7b8769b4024f1b53d80b3c3bc3797071578fe6547f5a181ae  PHASE0_REVISION4.md
6aafaf71ec4ef9440055058408af42b8ca1c1880212c8eba4a44abadbf9d9c3a  PHASE0_REVISION1.md
6dae1fe87995c845574803298bb910d18eb06ffa97dda4a734f9e325c121dd3b  ROLE_B_FINAL_DESIGN_REVIEW.md
78292d0619e5a80a58ad6359dc8ddc9a18818252e594a1a6ceb801172e14d66b  ROLE_B_REVIEW.md
886e1cdf4560c052ab960b3e28b941d69e49faccb005d143df1f97672c403b9d  PHASE0_BASELINE.md
a2bea79f9a45a40b4c73c1199e4d0d6fd40cda7c0db2dcafc7e897f3110e5ee3  ROLE_B_FINAL_CONTRACT_RE_REVIEW.md
bd9f3f7965b53c6598cca5adbdc9bd0432837531d3f362229223679a83ccf192  ROLE_B_REVISION4_REVIEW.md
d2ad658746bbf5a251f81bda6802729ebc85048dff0f4388a1766bb22e6872bc  ROLE_B_PHASE1A_REVIEW.md
e2f84ec2d5e327aec335c97e7d4eab0869c1348d0083c6040828a151528a2a24  ROLE_B_FINAL_CONTRACT_ACCEPTANCE.md
f47c779208a7cc26b2b84cb0ab3f6ce653733149e356b7481cb9c9ccb3cfc7d3  PHASE0_REVISION3.md
```

No M2/M3/M4 source was modified. No Phase 0 document or Role B review was modified. No ReverseDCF/SOTP consumer was wired.

---

## 2. Changed files

| File | Change |
|---|---|
| `analysis/historical_evidence_snapshot.py` | FIX-1…FIX-4 + hardening |
| `analysis/__init__.py` | lazy M5 exports (no import side effect) |
| `tests/audit/test_t18_a03_m5_snapshot_composer.py` | 84 new adversarial regression tests (191 total) |
| `docs/audit/T18_A03_M5_PHASE1A_FIX1_IMPLEMENTATION_REPORT.md` | this report (new) |

---

## 3. FIX-1 — Mapping provenance bound to the exact observation

**Implementation:** `_provenance_matches(source, provenance)` in `analysis/historical_evidence_snapshot.py`, called in `compose_snapshot` after M4 returns `ELIGIBLE` and before a fact may be `QUALIFIED`.

- Compares the authoritative M3 `ConceptIdentity` fields (`source_sha256`, `source_evidence_id`) with the M2 `SecProvenance` fields (`source_sha256`, `source_evidence_id`).
- Both must be present, non-blank, and exactly equal. Missing/unprovable or mismatched → fail closed.
- M4 continues to bind local concept name + taxonomy (`mapping_identity_bound`); the composer completes the document identity binding that M4 does not perform.
- On mismatch: per-fact status `REJECTED`, per-fact code `CONCEPT_MAPPING_PROVENANCE_MISMATCH`, snapshot code `MAPPING_NOT_AUTHORIZED`, deterministic detail. No capability is issued.

**Reproduced behavior:**

| Input | Observed |
|---|---|
| obs SHA `a*64`, mapping SHA `b*64` | `PARTIAL`, `INELIGIBLE_REQUIRED` + `MAPPING_NOT_AUTHORIZED`; fact `REJECTED` with `CONCEPT_MAPPING_PROVENANCE_MISMATCH`; `qualified=None` |
| obs evidence `e1`, mapping evidence `e2` | same refusal |
| both differ | same refusal |
| exact SHA + evidence match | `QUALIFIED`, capability issued |
| one mapping reused for two observations with different SHA | matching observation `QUALIFIED`; mismatching observation `REJECTED` with `CONCEPT_MAPPING_PROVENANCE_MISMATCH`; snapshot `PARTIAL` |

M4 source was not modified; the check is at the Phase 1A boundary using M3/M2 authoritative fields.

---

## 4. FIX-2 — M4 filing/restatement conflict resolution enforced

**Implementation:** `compose_snapshot` groups declared observations by the M4 decision key `(concept, unit, period_end)` and calls the real `data.pit_cutoff_resolver.resolve_cutoff_snapshot(...)` with `require_concept_mapping=True`, M2 eligibility, and the per-observation mappings.

- Conflict codes `CONFLICTING_FILINGS` (different accession, differing material evidence) and `DUPLICATE_ACCESSION_CONFLICT` (same accession, differing values) mark every fact in the group as `REJECTED` with `RESTATEMENT_CONFLICT`.
- Any conflict forces the snapshot to `PARTIAL` (never `QUALIFIED`) and adds `RESTATEMENT_CONFLICT`; no capability is issued.
- No silent “latest value wins” behavior: conflicting values are refused by M4 and the composer obeys it.
- Identical duplicates are deduped by M4 and are not a conflict.

**M4 integration evidence (independent probes):**

| Scenario | M4 `resolve_cutoff_snapshot` | Composer |
|---|---|---|
| same concept/period, values 1.0 / 999.0, different accessions | `REFUSED` `CONFLICTING_FILINGS` | `PARTIAL` `RESTATEMENT_CONFLICT`; both facts `REJECTED`; `qualified=None` |
| same concept/period, values 1.0 / 999.0, same accession | `REFUSED` `DUPLICATE_ACCESSION_CONFLICT` | `PARTIAL` `RESTATEMENT_CONFLICT`; both facts `REJECTED`; `qualified=None` |
| non-conflicting concepts/periods | `ELIGIBLE` | `QUALIFIED` |
| cutoff-excluded filing | per-fact `INELIGIBLE` (`FUTURE_INFORMATION`) | `PARTIAL`; fact `REJECTED`; `qualified=None` |
| identical duplicate observations | `ELIGIBLE` (deduped) | `QUALIFIED`, equal values |

---

## 5. FIX-3 — Vacuous qualification disallowed

**Implementation:** `_validate_names` + `compose_snapshot` preconditions.

- `required` must be a non-empty iterable of valid names; `required=()` raises `CompositionInputError`.
- `required` / `optional` must be disjoint; overlap raises `CompositionInputError`.
- Duplicate names within either collection raise `CompositionInputError`.
- Invalid names (non-string / blank) raise `CompositionInputError`.
- Undeclared observation names and undeclared mapping names raise `CompositionInputError` (no silent ignoring).
- Missing required observations produce `PARTIAL` (`MISSING_REQUIRED`), never `QUALIFIED`.
- Optional-only input is rejected because `required` must be non-empty.

---

## 6. FIX-4 — Fail-closed validation for malformed inputs

**Implementation:** explicit validation at the top of `compose_snapshot`, plus a final fail-closed wrapper around snapshot issuance.

- `observations` must be a `Mapping`; `mappings` must be a `Mapping` (or `None`).
- `period_policy` must be a `PeriodPolicy`; `composition_policy` a `CompositionPolicy`; `cross_accession_policy` a `CrossAccessionPolicy`.
- Unknown/string policy values raise `CompositionInputError`; `cross_accession_policy="single_accession"` can no longer silently become `ALLOW`.
- Invalid names raise `CompositionInputError` (documented).
- Canonicalization/issuance failures are caught at the issuance boundary and returned as `REFUSED` / `SNAPSHOT_ERROR`; they do not escape as `AttributeError`/`TypeError`/`KeyError`.
- Explicit validation is used rather than broadening exception handling; diagnostics preserve the exception message.

---

## 7. Additional hardening

| Finding | Disposition |
|---|---|
| `_build` externally callable | `_build` now requires the module-private issuance token (default `None` → `QualificationError`). Only `_result` (inside `compose_snapshot`) passes the token. |
| required/optional overlap | Rejected with `CompositionInputError` (FIX-3). |
| Undeclared observations ignored | Rejected with `CompositionInputError` (FIX-3). |
| Enum canonicalization | `_tag` now requires `str` enums and commits `type(obj).__qualname__`; distinct enum classes with the same `.value` no longer collapse; non-`str` enums raise `CanonicalizationError`. |
| INVALID_CUTOFF sentinel | Snapshot remains `REFUSED`; diagnostics record the rejected cutoff/entity; no capability is issued. The sentinel cannot authorize anything. |
| `analysis/__init__.py` import side effect | Replaced direct import with PEP 562 lazy `__getattr__`; `analysis.compose_snapshot` etc. resolve on demand. |
| `canonicalize` stale default version | `version` defaults to `None` and resolves `CANONICALIZATION_VERSION` at call time; explicit mismatches raise `CanonicalizationError`. |

---

## 8. Tests added (84 new; 191 total)

| Group | Tests | Key assertions |
|---|---|---|
| Provenance (FIX-1) | 5 | SHA mismatch, evidence-ID mismatch, both, exact match, mapping reuse across observations; status/codes/gate/`qualified=None` |
| M4 conflict (FIX-2) | 6 | different-accession `CONFLICTING_FILINGS`; same-accession `DUPLICATE_ACCESSION_CONFLICT`; non-conflicting qualified; cutoff-excluded; identical duplicates; fail-closed restatement policy |
| Qualification preconditions (FIX-3) | 7 | empty required; overlap; duplicate required/optional; undeclared observation; missing required → PARTIAL; optional-only |
| Malformed inputs/policies (FIX-4) | 11 | observations list; non-Mapping mappings; required `None`; invalid names; string/unknown policy; invalid cross-accession policy; canonicalization failure → REFUSED; enum class identity; non-`str` enum |
| Issuance boundary | 55 | external `_build` without/with forged token; lazy package export; 33 fact-field mutations invalidate the capability; 18 snapshot-field mutations invalidate the capability; prior forgery attacks still fail |

Each test asserts status, reason codes, gate behavior, and absence of a false `QUALIFIED` capability where applicable.

---

## 9. Regression results

| Command | Result |
|---|---|
| `python -m pytest tests/audit/test_t18_a03_m5_snapshot_composer.py -q` | **191 passed** |
| `python -m pytest tests/audit -q` | **1606 passed** |
| Focused M2/M3/M4/A04 (`test_t18_a03_m2_*`, `test_t18_a03_m3_concept_resolver.py`, `test_t18_a03_m4_*`, `test_t18_a04_valuation_qualification.py`) | **553 passed** |
| `python -m pytest -q` (full suite) | **4281 passed, 25 skipped, 2 failed, 1 error** |
| `python -m pytest -q --ignore=tests/audit/test_t18_a03_m5_snapshot_composer.py` | **4090 passed, 25 skipped, same 2 failed, 1 error** |
| `python -m pytest tests/test_c_f2_env_isolation.py -q` | **1 failed, 10 passed** |
| `python -m pytest tests/audit/test_t16_adversarial_solved.py tests/test_c_f2_env_isolation.py -q` | **2 failed, 41 passed** |
| `python -m pytest scripts/test_phase1_refactoring.py::test_share_count -q` | **1 error** (`fixture 'ticker' not found`) |
| `python -m ruff check --select E4,E7,E9,F analysis/historical_evidence_snapshot.py analysis/__init__.py tests/audit/test_t18_a03_m5_snapshot_composer.py` | **All checks passed** |

### Pre-existing failures — independently reproduced, not Phase 1A

1. `tests/test_c_f2_env_isolation.py::test_nested_pins_restore_to_the_outer_value` — passes when run alone (`1 passed`); fails when `tests/audit/test_t16_adversarial_solved.py` is collected first. That module writes `os.environ.setdefault("UVE_SNAPSHOT_ID", "20261123")` and `os.environ.setdefault("UVE_FREEZE_CACHE", "1")` at import time (lines 24-25), polluting the process environment.
2. `tests/test_c_f2_env_isolation.py::test_no_test_module_writes_env_at_import_time` — same offenders; the test explicitly reports `['test_t16_adversarial_solved.py:24', 'test_t16_adversarial_solved.py:25']`.
3. `scripts/test_phase1_refactoring.py::test_share_count` — historical fixture error: `fixture 'ticker' not found`.

Both failures and the error reproduce **without** the new Phase 1A module (`4090 passed`, same 2 failed + 1 error), and the offender is unrelated to M5.

---

## 10. Known residual risks

- **M4 `_bind_mapping_identity` still does not compare `source_sha256` / `source_evidence_id`.** Phase 1A compensates at the composer boundary. A future M4 remediation should incorporate the same document-identity binding; until then, any other M4 consumer that relies on `mapping_identity_bound` alone does not get this check.
- **Conflict grouping key is `(concept, unit, period_end)`**, matching M4. `period_type` is sourced from the M3 mapping; two observations with the same concept/unit/period but different mapping period types are grouped by M4, which does not use `period_type`. The composer follows M4 and does not invent a second grouping rule.
- **`_build` token is module-private.** Ordinary API misuse is blocked; arbitrary malicious same-process Python code is outside the accepted threat model.
- **INVALID_CUTOFF sentinel** (`1970-01-01Z`, empty entity) remains for schema-valid REFUSED snapshots; the rejected input is recorded in diagnostics and no capability is issued.
- **Identical duplicate observations** may be supplied under two declared names; M4 dedupes them and the composer qualifies both with equal values. This is redundant evidence, not contradictory evidence; it is not a false-qualified path.
- **`CompositionInputError` is a documented exception**, not a REFUSED snapshot, for malformed public inputs. Callers must handle it; the exception is deterministic and carries a useful message.
- **Same-accession, different-concept observations** fall into different M4 groups; the per-fact loop uses each fact’s own mapping. The conflict-check map is keyed by accession, matching the M4 contract.

---

## 11. Phase 1B

Phase 1B remains **unauthorized**. No ReverseDCF/SOTP consumer wiring was introduced. No commit or push was performed.

**PHASE 1A FIX1 IMPLEMENTATION COMPLETE — AWAITING ROLE B INDEPENDENT RE-REVIEW.**
