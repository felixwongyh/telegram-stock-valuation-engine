# T18-A03-M5 — ROLE B PHASE 1A INDEPENDENT IMPLEMENTATION AUDIT

Auditor: Role B (independent implementation auditor)
Scope: Phase 1A only — capability issuance, canonicalization, snapshot composition, qualification validation.
Contract: `docs/audit/T18_A03_M5_TEST_SPEC.md`, `docs/audit/T18_A03_M5_PHASE0_REVISION4.md`, `docs/audit/T18_A03_M5_ROLE_B_REVISION4_REVIEW.md`.
Candidate: `analysis/historical_evidence_snapshot.py`, `analysis/__init__.py`, `tests/audit/test_t18_a03_m5_snapshot_composer.py`.

This audit did not rely on the implementation report or test names. Source was read directly; every finding below was independently reproduced with inline probes against the real M2/M3/M4 code.

---

## A. OVERALL VERDICT

**REJECT — PHASE 1A QUALIFICATION CONTRACT VIOLATED**

Three reachable false-qualified paths / provenance failures were reproduced (BLOCKER-1, BLOCKER-2, BLOCKER-3). Phase 1B must not begin.

---

## B. REPOSITORY INTEGRITY AND AUDIT INDEPENDENCE

| Item | Observed |
|---|---|
| Branch | `agent/t18-a03-m5-phase0` |
| Starting / ending HEAD | `d6be0ce2f31902978cc16890fd6edab41844cd2a` (unchanged) |
| `origin/main` | `38cf7abfc9e2b7f00ea4d4de5761b079e3762a25` |
| local `main` | `730702d772c56c3ec1150dce4a79f58e9afcb76d` |
| Commit / push | none (HEAD unchanged) |
| M2/M3/M4 source modified | none (`git status` shows no `data/`, `models/`, `classification/`, `valuation/`, `forecasts/`, `simulation/`, `reporting/`, `telegram_bot/`, `main.py`, `config.py` changes) |
| ReverseDCF/SOTP consumer wiring | none |
| Phase 1A source/test additions | `analysis/__init__.py` (export), `analysis/historical_evidence_snapshot.py` (new), `tests/audit/test_t18_a03_m5_snapshot_composer.py` (new) |
| Phase 0 documents | pre-existing working-tree changes (`PHASE0_BASELINE.md`, `TEST_SPEC.md` modified; Revision 1–4 and Role B docs untracked). Phase 1A added none of these. |
| Unrelated work | preserved |

The working tree contains the Phase 0 contract edits that predate Phase 1A. Phase 1A's only source/test changes are the three files listed above.

---

## C. METHOD

1. Read the complete candidate module and the M2/M3/M4 layers it delegates to (`data/filing_facts.py`, `data/sec_concept_resolver.py`, `data/pit_cutoff_resolver.py`).
2. Built adversarial inputs from the real dataclasses and exercised `compose_snapshot`, `require_qualified`, `canonicalize`, and direct `QualifiedSnapshot`/`HistoricalEvidenceSnapshot` construction paths.
3. Ran the new module tests, the audit suite, the full suite with and without the new module, and the repo-standard lint.
4. Compared the composer against the M4 snapshot resolver to identify bypassed guards.

---

## D. VERIFIED IMPLEMENTATION (what genuinely passes)

### D.1 Canonicalization (`m5-canon-v1`)

Independently reproduced:

| Case | Result |
|---|---|
| UTC-equivalent aware datetimes (`+00:00` vs `+08:00`) | identical bytes |
| Naive datetime | `CanonicalizationError` |
| Microsecond precision (`1` vs `10`) | distinct |
| `date` vs `datetime` | distinct (type tags) |
| `int` vs `bool` | distinct |
| `float` | `{"__float__": "<hex>"}` |
| NaN / +inf / -inf | `CanonicalizationError` |
| `+0.0` vs `-0.0` | distinct hex |
| Nested mapping insertion order | order-independent |
| `MappingProxyType` | treated as mapping |
| Mapping key order | UTF-8 byte order |
| `list` vs `tuple` | distinct (`__list__` / `__tuple__`) |
| `set` vs `frozenset` | distinct (`__set__` / `__frozenset__`) |
| Unicode NFC (`é` composed vs decomposed) | identical |
| `None` vs missing key | distinct |
| Unsupported object / non-string key / version mismatch | `CanonicalizationError` |
| Hash-seed determinism (subprocess `PYTHONHASHSEED=0` vs `12345`) | identical |

### D.2 Capability construction and forgery resistance

Independently reproduced:

- `QualifiedSnapshot(snapshot)` → `TypeError`.
- `HistoricalEvidenceSnapshot()` → `TypeError`; `dataclasses.replace(snapshot, status=QUALIFIED)` → `TypeError`.
- `dataclasses.replace(qs)` → `TypeError`.
- `copy.copy(qs) is qs`; `copy.deepcopy(qs) is qs`.
- `pickle.dumps(qs)` → `TypeError`.
- Subclassing `QualifiedSnapshot` → `TypeError`.
- `object.__new__(QualifiedSnapshot)` → gate raises `QualificationError`.
- Payload swap, fingerprint substitution, MAC forgery, stale cutoff, other entity → gate raises `QualificationError`.
- Changing the snapshot's `canonicalization_version` or `schema_version` after issuance → gate rejects (MAC mismatch).

### D.3 Deep immutability

- Mutating the input `FilingFactObservation` and the input `observations` dict after composition does not change the issued snapshot value or fingerprint; the capability remains valid.
- `snapshot.facts` is a `MappingProxyType`; `FactRecord` is frozen; `Diagnostic` is frozen.
- Nested mutation through `object.__setattr__(snapshot.facts["revenue"], "value", 777.0)` changes the payload; the gate rejects (`QualificationError`).

### D.4 Composer delegation (paths that work)

- Post-cutoff availability → `PARTIAL`, per-fact `FUTURE_INFORMATION` / `M2_REFUSED`.
- Mapping reused for a different concept → `PARTIAL`, `CONCEPT_MAPPING_IDENTITY_MISMATCH`.
- Entity CIK disagreement across required facts → `INCOHERENT` / `ENTITY_MISMATCH`.
- Period-end disagreement → `INCOHERENT` / `PERIOD_MISMATCH`.
- Annual/quarterly mixing → `INCOHERENT` / `MIXED_ANNUAL_QUARTERLY`.
- Instant (shares) not aligned to duration period end → `INCOHERENT` / `INSTANT_MISALIGNED`.
- TTM policy → `REFUSED` / `TTM_UNSUPPORTED`.
- Missing vs failed vs optional_missing vs optional_failed are distinct.
- Optional failure with all required eligible → `QUALIFIED`; optional-failed fact excluded from `qualified_facts()` and from `require_qualified` output.
- All 17 reason codes are reachable through the derivation path (tests + probes).
- Gate binds cutoff and entity; recomputes MAC and fingerprint; exact-type validation.
- `analysis.compose_snapshot`, `analysis.require_qualified`, `analysis.QualifiedSnapshot` are exported.

---

## E. FINDINGS

### BLOCKER-1 — Mapping source SHA / evidence-ID is not bound to the observation

- **Severity:** BLOCKER.
- **File / function:** `analysis/historical_evidence_snapshot.py::compose_snapshot` (line 844), consuming `data/pit_cutoff_resolver.py::_bind_mapping_identity` (line 960).
- **Triggering input:** observation `source_sha256 = "a"*64`, mapping `ConceptIdentity.source_sha256 = "b"*64` (same concept/taxonomy/period); or observation `source_evidence_id="e1"`, mapping `source_evidence_id="e2"`.
- **Reproduction:**
  ```python
  compose_snapshot(cutoff=CUT, entity_cik="0000320193",
      observations={"revenue": obs(sha="a"*64)},
      mappings={"revenue": mapping(sha="b"*64)},
      required=("revenue",), optional=())
  ```
  Observed: `SnapshotStatus.QUALIFIED`, fact `QUALIFIED`, `mapping_identity_bound=True`,
  `fact.mapping_source_sha256="b"*64` while `fact.source_sha256="a"*64`.
  The same result occurs for a differing `source_evidence_id`.
- **Expected:** fail closed (`PARTIAL` / `INELIGIBLE_REQUIRED` / `MAPPING_NOT_AUTHORIZED`) because the mapping authorizes a different source document, not this observation.
- **Impact:** reachable false-qualified path; provenance failure. A fact extracted from document A is authorized by a mapping for document B. The M4 binding checks local name and taxonomy but not `source_sha256` / `source_evidence_id`.
- **False ELIGIBLE possible:** yes.
- **Minimum required correction:** in `compose_snapshot`, compare `mapping.source.source_sha256` and `mapping.source.source_evidence_id` with `observation.provenance.source_sha256` / `source_evidence_id`; if both are present and differ, fail closed with `MAPPING_NOT_AUTHORIZED` and a per-fact identity code. Alternatively, fix `_bind_mapping_identity` in a separate M4 remediation (M4 is outside Phase 1A edit scope); the Phase 1A boundary must enforce it regardless.
- **Regression test required:** `test_source_sha256_mismatch_refused`, `test_source_evidence_id_mismatch_refused`.

### BLOCKER-2 — Restatement / duplicate-accession conflicts are not detected

- **Severity:** BLOCKER.
- **File / function:** `analysis/historical_evidence_snapshot.py::compose_snapshot` (line 844). It calls `resolve_cutoff_eligibility` per fact and never `resolve_cutoff_snapshot` (`data/pit_cutoff_resolver.py`, line 1712).
- **Triggering input:** two observations with the same concept/unit/period and conflicting values, supplied as two required facts. Same accession → `DUPLICATE_ACCESSION_CONFLICT`; different accessions → `CONFLICTING_FILINGS`.
- **Reproduction:**
  ```python
  a = obs(value=1.0,   accession="0000320193-24-000001")
  b = obs(value=999.0, accession="0000320193-24-000002")
  resolve_cutoff_snapshot([a, b], CUT).status      # CutoffStatus.REFUSED
  resolve_cutoff_snapshot([a, b], CUT).codes()     # ['CONFLICTING_FILINGS']
  compose_snapshot(..., observations={"revenue_a": a, "revenue_b": b},
                   mappings={"revenue_a": mapping(), "revenue_b": mapping()},
                   required=("revenue_a", "revenue_b")).snapshot.status
  # SnapshotStatus.QUALIFIED, values [('revenue_a', 1.0), ('revenue_b', 999.0)]
  ```
  The same-accession variant produces `DUPLICATE_ACCESSION_CONFLICT` in M4 and `QUALIFIED` in the composer.
- **Expected:** `REFUSED` or `PARTIAL` with `RESTATEMENT_CONFLICT`; no capability. §16.6 requires restatement conflicts to be refused.
- **Impact:** reachable false-qualified path; two contradictory values are both qualified; a consumer may use either.
- **False ELIGIBLE possible:** yes.
- **Minimum required correction:** group observations by `(concept, unit, period_end, period_type)` and run M4 `resolve_cutoff_snapshot` per group (or add an equivalent conflict check) before marking the snapshot `QUALIFIED`; map `CONFLICTING_FILINGS` / `DUPLICATE_ACCESSION_CONFLICT` to `RESTATEMENT_CONFLICT` and fail closed.
- **Regression test required:** `test_conflicting_filings_refused`, `test_duplicate_accession_conflict_refused`.

### BLOCKER-3 — `required=()` (all-optional) issues a QUALIFIED capability with no required facts

- **Severity:** BLOCKER.
- **File / function:** `analysis/historical_evidence_snapshot.py::compose_snapshot` (line 844), terminal status derivation.
- **Triggering input:** `required=(), optional=("revenue",)`, one valid observation/mapping.
- **Reproduction:**
  ```python
  r = compose_snapshot(..., required=(), optional=("revenue",))
  r.snapshot.status          # SnapshotStatus.QUALIFIED
  r.qualified is not None    # True
  require_qualified(r.qualified, ...)  # returns ('revenue',)
  ```
- **Expected:** fail closed. A valuation snapshot with no required facts is incomplete; `required` must be non-empty (or at least one qualified required fact must exist before `QUALIFIED`).
- **Impact:** reachable false-qualified path; authorizes a valuation with no mandatory evidence.
- **False ELIGIBLE possible:** yes.
- **Minimum required correction:** reject an empty `required` set, or require at least one qualified required fact before `QUALIFIED`. Add a test.
- **Regression test required:** `test_empty_required_refused`, `test_all_optional_cannot_qualify`.

### HIGH-1 — Malformed inputs raise uncaught exceptions or silently default instead of failing closed

- **Severity:** HIGH.
- **File / function:** `analysis/historical_evidence_snapshot.py::compose_snapshot` (line 844), pre-loop and `_result`.
- **Triggers / observed:**
  | Input | Observed |
  |---|---|
  | `observations=[obs()]` | `AttributeError: 'list' object has no attribute 'get'` |
  | `mappings=[...]` (non-empty list) | `AttributeError` |
  | `required=None` | `TypeError: 'NoneType' object is not iterable` |
  | `period_policy="ttm"` | `AttributeError: 'str' object has no attribute 'value'` |
  | `composition_policy="required_and_optional"` | `AttributeError` |
  | `observations={1: obs()}, mappings={1: mapping()}, required=(1,)` | `CanonicalizationError: mapping key 1 is not a string` at issuance (uncaught) |
  | `cross_accession_policy="single_accession"` | silently treated as `ALLOW`; `QUALIFIED` |
- **Expected:** fail closed (`REFUSED` / `SNAPSHOT_ERROR` with a reason code); policy strings rejected or explicitly coerced; non-string names rejected.
- **Impact:** contract violation ("every malformed input fails closed"). The exception cases do not produce an authorized capability, but they are not fail-closed. The `cross_accession_policy` string is a silent policy bypass: a caller intending `SINGLE_ACCESSION` gets `ALLOW`.
- **False ELIGIBLE possible:** not demonstrated for the exception cases; the silent `cross_accession_policy` default can allow cross-accession when the caller intended to refuse (HIGH).
- **Minimum required correction:** validate `observations`/`mappings` are `Mapping`s, `required`/`optional` are sequences of non-empty strings, policies are the enum types (or coerce explicitly and reject unknown); wrap the entire composer (including `_result`) in try/except → `REFUSED` / `SNAPSHOT_ERROR`.
- **Regression test required:** `test_malformed_observations_fail_closed`, `test_malformed_required_fail_closed`, `test_policy_string_rejected`, `test_non_string_names_rejected`, `test_non_mapping_mappings_fail_closed`.

### MEDIUM-1 — `HistoricalEvidenceSnapshot._build` is externally callable and constructs a QUALIFIED snapshot

- **Severity:** MEDIUM.
- **File / function:** `_build` (line 359).
- **Trigger:** `HistoricalEvidenceSnapshot._build(status=SnapshotStatus.QUALIFIED, facts={}, ...)`.
- **Observed:** a `QUALIFIED` snapshot with arbitrary fields; no `QualifiedSnapshot` capability is issued, and the gate rejects it.
- **Expected:** only the composer produces a `QUALIFIED` snapshot; `_build` should require the issuance token or be name-mangled.
- **Impact:** invariant weakening; a consumer that accepts `HistoricalEvidenceSnapshot` directly could be fooled. No authorized capability.
- **False ELIGIBLE possible:** no (the gate requires `QualifiedSnapshot`).
- **Minimum required correction:** require the issuance token in `_build` (or name-mangle it) and/or make `status` private.
- **Regression test required:** `test_build_cannot_construct_qualified_externally`.

### MEDIUM-2 — Required/optional overlap is accepted

- **Severity:** MEDIUM.
- **File / function:** `compose_snapshot` (line 844).
- **Trigger:** `required=("revenue",), optional=("revenue",)`.
- **Observed:** `QUALIFIED`; `snapshot.required` and `snapshot.optional` both contain `"revenue"`.
- **Expected:** reject overlap (fail closed) or normalize.
- **Impact:** ambiguous classification; a consumer could treat a required fact as optional.
- **False ELIGIBLE possible:** no (the fact is required), but the classification is inconsistent.
- **Minimum required correction:** reject overlapping names.
- **Regression test required:** `test_required_optional_overlap_refused`.

### MEDIUM-3 — Undeclared observations are silently ignored

- **Severity:** MEDIUM.
- **File / function:** `compose_snapshot` (line 844).
- **Trigger:** `observations={"revenue": obs, "extra": obs2}`, `required=("revenue",)`.
- **Observed:** `QUALIFIED`; `snapshot.facts` contains only `"revenue"`; `"extra"` is absent from the payload and diagnostics.
- **Expected:** reject undeclared observation names or record them explicitly.
- **Impact:** silent drop; a caller may believe the extra fact is included.
- **False ELIGIBLE possible:** no.
- **Minimum required correction:** reject unknown observation names or record them in diagnostics.
- **Regression test required:** `test_undeclared_observation_refused_or_recorded`.

### MEDIUM-4 — Canonicalizer accepts non-`str` enums and collapses enum classes with the same value

- **Severity:** MEDIUM.
- **File / function:** `_tag` (line 155).
- **Trigger:** `canonicalize(SnapshotStatus.QUALIFIED) == canonicalize(Other.Q)` where `Other` is a different `str, Enum` with value `"qualified"`; `canonicalize(NonStr.Q)` where `NonStr` is a plain `Enum` with a string value.
- **Observed:** same canonical bytes for different enum classes; non-`str` enum accepted.
- **Expected:** enum type identity committed (or `str, Enum` enforced); non-`str` enums rejected. The contract says enums must be `str, Enum`.
- **Impact:** distinct semantic payloads can collapse; contract deviation.
- **False ELIGIBLE possible:** not in the current fixed schema, but a canonicalization contract deviation.
- **Minimum required correction:** require `isinstance(obj, str)` for enums and/or include `type(obj).__qualname__` in the tag.
- **Regression test required:** `test_enum_class_identity_committed`, `test_non_str_enum_rejected`.

### MEDIUM-5 — Fingerprint tests are white-box; no end-to-end MAC invalidation per field

- **Severity:** MEDIUM.
- **File:** `tests/audit/test_t18_a03_m5_snapshot_composer.py`.
- **Observation:** the 33 field mutations test `canonicalize(FactRecord.as_payload())`, not a previously issued capability. The MAC is a function of the fingerprint, so a field change implies a MAC change, but the tests do not prove gate rejection for each field.
- **Expected:** for each material field, issue a capability, change the field via a new composition, and assert the old capability is rejected (or the fingerprint/MAC differs).
- **Minimum required correction:** add end-to-end mutation tests.
- **Regression test required:** `test_capability_invalidated_for_each_material_field`.

### MEDIUM-6 — Missing negative tests for the blockers and malformed inputs

- **Severity:** MEDIUM.
- **File:** `tests/audit/test_t18_a03_m5_snapshot_composer.py`.
- **Missing:** source SHA/evidence-ID mismatch; restatement/duplicate-accession conflicts; empty `required`; malformed `observations`/`mappings`/`required`/policies; required/optional overlap; undeclared observations; non-string names; external `_build` construction.
- **Impact:** the 107 tests pass while three BLOCKERs remain.
- **Minimum required correction:** add the tests listed under each finding.

### LOW-1 — INVALID_CUTOFF snapshot uses a sentinel cutoff/entity

- **Severity:** LOW.
- **File / function:** `_result` calls for `INVALID_CUTOFF` in `compose_snapshot`.
- **Observation:** the REFUSED snapshot carries `cutoff = 1970-01-01T00:00:00Z` and `entity_cik = ""`. No capability is issued.
- **Impact:** a consumer reading the snapshot sees a synthetic cutoff/entity; status is REFUSED.
- **Minimum required correction:** document the sentinel or carry the rejected input in diagnostics.

### LOW-2 — `analysis/__init__` import side effect

- **Severity:** LOW.
- **Observation:** every `import analysis` now imports the new module (and its M2/M3/M4 dependencies). No behavior change observed; acceptable for the contract's `analysis.compose_snapshot` notation.

### LOW-3 — `canonicalize` default version is bound at definition time

- **Severity:** LOW.
- **Observation:** `canonicalize(obj, *, version=CANONICALIZATION_VERSION)` binds the default at import. A runtime constant change does not alter the default; a code-version change does. The snapshot's `canonicalization_version` is in the MAC, so a changed snapshot version invalidates the capability (verified).
- **Impact:** none in normal deployment; a runtime monkeypatch of the constant is not reflected in the default.

---

## F. TEST QUALITY REVIEW

- 107 tests collected and passing.
- The tests use the real M2/M3/M4 dataclasses and call the real `resolve_concept` / `check_eligibility` / `resolve_cutoff_eligibility`; only the `SNAPSHOT_ERROR` case monkeypatches `resolve_cutoff_eligibility` (appropriate).
- Strong areas: capability construction/forgery, canonicalization determinism, optional semantics, all 17 reason codes, entity/period/instant coherence, gate binding.
- Weak areas:
  - Fingerprint field tests are white-box (`FactRecord.as_payload`), not end-to-end capability rejection (MEDIUM-5).
  - No negative tests for the three BLOCKERs (source SHA/evidence-ID, restatement conflicts, empty `required`) (MEDIUM-6).
  - No malformed-input fail-closed tests (HIGH-1).
  - No required/optional overlap, undeclared observation, non-string name, or external `_build` tests (MEDIUM-1/2/3).
  - Some tests assert a status/code but do not assert the absence of a capability or the gate rejection in the same scenario; the security boundary is proven only for the covered cases.

---

## G. REGRESSION RESULTS (independently run)

| Command | Result |
|---|---|
| `python -m pytest tests/audit/test_t18_a03_m5_snapshot_composer.py -q` | **107 passed** |
| `python -m pytest tests/audit/ -q` | **1522 passed** |
| `python -m pytest -q` | **4197 passed, 25 skipped, 2 failed, 1 error** |
| `python -m pytest -q --ignore=tests/audit/test_t18_a03_m5_snapshot_composer.py` | **4090 passed, 25 skipped, same 2 failed, 1 error** |
| `python -m pytest tests/test_c_f2_env_isolation.py -q` | **1 failed, 10 passed** |
| `python -m ruff check --select E4,E7,E9,F analysis/historical_evidence_snapshot.py analysis/__init__.py tests/audit/test_t18_a03_m5_snapshot_composer.py` | **All checks passed** |

**Pre-existing failures (not caused by Phase 1A; reproduced with the new test module excluded):**

1. `tests/test_c_f2_env_isolation.py::test_nested_pins_restore_to_the_outer_value` — ordering-dependent; reproduces without the new test module.
2. `tests/test_c_f2_env_isolation.py::test_no_test_module_writes_env_at_import_time` — offenders `test_t16_adversarial_solved.py:24-25` write `os.environ` at import time.
3. `scripts/test_phase1_refactoring.py::test_share_count` — historical fixture error: `fixture 'ticker' not found`.

Phase 1A adds 107 passes and does not introduce new failures. The new test module can shift global test ordering, but the failures reproduce without it.

---

## H. CONSUMER-BOUNDARY VALIDATION

- Exported: `analysis.compose_snapshot`, `analysis.require_qualified`, `analysis.QualifiedSnapshot`.
- `require_qualified` uses exact-type validation, recomputes MAC and fingerprint, binds cutoff/entity, and returns only `QUALIFICATION_STATUS.QUALIFIED` facts.
- `optional_failed` / `optional_missing` are excluded from `qualified_facts()` and from the gate output (verified).
- No exported API issues a capability except `compose_snapshot`; `QualifiedSnapshot._issue` requires the module-private issuance token; `_CAPABILITY_KEY` is module-private. Ordinary API protection is intact.
- Caveat: `HistoricalEvidenceSnapshot._build` can construct a `QUALIFIED` snapshot without the composer (MEDIUM-1); it does not produce an authorized capability.

---

## I. PHASE 1B STATUS

Phase 1B is **not authorized**. The following must be resolved first:

1. BLOCKER-1: bind mapping `source_sha256` / `source_evidence_id` to the exact observation (composer or a separate M4 remediation).
2. BLOCKER-2: detect restatement / duplicate-accession conflicts (use M4 `resolve_cutoff_snapshot`).
3. BLOCKER-3: reject empty `required` / require at least one qualified required fact.
4. HIGH-1: make malformed inputs fail closed.
5. MEDIUM-1…6: `_build` hardening, overlap, undeclared observations, enum canonicalization, end-to-end fingerprint tests, and the missing negative tests.

---

## J. EXPLICIT DISTINCTION

- **Verified implementation:** canonicalization matrix, capability construction/forgery resistance, deep immutability, gate MAC/fingerprint/cutoff/entity binding, optional semantics, 17 reason codes, entity/period/instant coherence, post-cutoff refusal, concept-reuse refusal.
- **Remaining blockers:** BLOCKER-1, BLOCKER-2, BLOCKER-3.
- **Non-blocking findings:** HIGH-1, MEDIUM-1…6, LOW-1…3.
- **Pre-existing regression failures:** `test_nested_pins_restore_to_the_outer_value`, `test_no_test_module_writes_env_at_import_time`, `scripts/test_phase1_refactoring.py::test_share_count`.
- **Mandatory Phase 1B obligations:** none may begin until the three BLOCKERs and HIGH-1 are resolved and the missing negative tests are added.

---

**FINAL VERDICT: REJECT — PHASE 1A QUALIFICATION CONTRACT VIOLATED.**
