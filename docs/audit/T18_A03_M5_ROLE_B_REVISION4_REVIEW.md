# T18-A03-M5 — ROLE B REVISION 4 FINAL CONTRACT ACCEPTANCE

Role: **Independent Auditor — Role B (Revision 4 acceptance)**
Reviewed: `T18_A03_M5_PHASE0_REVISION4.md`, `T18_A03_M5_TEST_SPEC.md` §2.2/§16/§17 (and the
prior Role B reports).
Branch: `agent/t18-a03-m5-phase0` @ `d6be0ce2f31902978cc16890fd6edab41844cd2a`.
Read-only: this is the only file added; no production source, existing test, Phase 0
document, `main`, `origin/main`, PR #9, or Git history was modified. No commit, no Phase 1.

Governing principle: **宁可少一个 SOLVED，也不能多一个错误的 SOLVED。**

---

## 1. Revision integrity

| Check | Result |
|---|---|
| Branch / HEAD | `agent/t18-a03-m5-phase0` @ `d6be0ce` (no commit) | ✅ |
| `origin/main` / local `main` | `38cf7ab` / `730702d` (untouched) | ✅ |
| Tracked changes | `BASELINE` + `TEST_SPEC` only | ✅ |
| Rev1–Rev4 + four prior Role B docs | preserved | ✅ |
| No source/test change | `git diff --name-only` = 2 docs | ✅ |
| Six blockers addressed | §17.1, §17.1.1, §16.3, §16.5, §2.2, §17.3 | ✅ VERIFIED |

---

## 2. C-1 — Authenticated payload completeness (C-1-B1)

**Trace, not prose.** §17.1 defines a **closed schema** and states
`fingerprint = SHA-256(canonicalize(payload, version=PAYLOAD_SCHEMA_VERSION))`, with
`MAC = HMAC-SHA256(_CAPABILITY_KEY, canonicalize({fingerprint, cutoff, entity_cik,
schema_version}))`. Every field below is a member of that closed schema, so it is in the
fingerprint and authenticated by the MAC:

| Required field | In schema | Authenticated |
|---|---|---|
| entity CIK, cutoff | `entity_cik`, `cutoff` | ✅ |
| snapshot status, reason codes | `status`, `reason_codes` | ✅ |
| required/optional classifications | `required`, `optional` | ✅ |
| missing/failed/optional_missing/optional_failed | all four | ✅ |
| diagnostics, coherence details | `diagnostics`, `coherence`, `coherence_detail` | ✅ |
| composition/period policies | `composition_policy`, `period_policy` | ✅ |
| concept/taxonomy/namespace/unit | `concept`, `taxonomy`, `taxonomy_version`, `namespace`, `unit` | ✅ |
| value + period attributes | `value`, `period_start`, `period_end`, `period_type`, `fiscal_year`, `fiscal_period`, `frame` | ✅ |
| CIK + accession | `cik`, `accession_number` | ✅ |
| filed + availability | `filed`, `availability_utc` | ✅ |
| form + amendment role | `form`, `amendment_role` | ✅ |
| source evidence ID + SHA | `source_evidence_id`, `source_sha256` | ✅ |
| M3 mapping identity/authorization | `mapping_source_*`, `mapping_authorized`, `mapping_identity_bound` | ✅ |
| qualification status/codes/detail/lineage/components | all present | ✅ |

**Completeness rule:** any field affecting qualification/eligibility/provenance/identity/
cutoff/authorization MUST be included; unknown/unsupported fields fail closed
(`CANONICALIZATION_UNSUPPORTED` / `PAYLOAD_FIELD_UNKNOWN`). **Versioning:** `schema_version`
is in the fingerprint and MAC; schema change invalidates old capabilities.

**Mapping authorization identity (special attention).** The M4 binding rule is normative:
`ident.source_sha256 == prov.source_sha256`, mismatch → fail closed
(`CONCEPT_MAPPING_IDENTITY_MISMATCH`) — §16.1 line 503–504, with tests P0-1a
(`test_mapping_source_sha256_reuse_refused`) and B12
(`test_mapping_reused_with_different_accession_refused`). A mapping authorized for one
observation therefore cannot authorize another with the same concept/value but a different
`source_sha256`. The per-fact `mapping_source_sha256` / `mapping_authorized` /
`mapping_identity_bound` fields are also in the fingerprint, so a substitution changes the
authenticated payload.

**Verdict:** C-1-B1 **RESOLVED**.

---

## 3. C-1 — Canonicalization (C-1-B2)

§17.1.1 (`m5-canon-v1`) is pure/deterministic/versioned and covers:

| Requirement | Normative rule | Check |
|---|---|---|
| tz-aware datetimes, UTC, fixed precision | tz-aware required; normalize UTC; `…THH:MM:SS.ffffff+00:00` | ✅ |
| naive rejection | naive → refuse | ✅ |
| dates | `YYYY-MM-DD`; datetime-as-date refused | ✅ |
| enums | `.value` (str, Enum); unknown refused | ✅ |
| floats / NaN / inf | `float.hex()`; NaN/inf refused | ✅ |
| int vs bool | distinct JSON types; `type(x) is bool` first | ✅ |
| None vs absent | closed schema; None→null; absent is a schema error | ✅ |
| mappings / MappingProxyType | str keys; UTF-8 byte sort; duplicates refused; proxy as mapping | ✅ |
| list/tuple | order significant | ✅ |
| set/frozenset | canonicalize then sort by canonical bytes | ✅ |
| strings | UTF-8, NFC | ✅ |
| JSON | `sort_keys=True`, `separators=(",",":")`, `ensure_ascii=False`, `allow_nan=False` | ✅ |
| unknown/malformed | refuse | ✅ |

**Equivalence/collapse.** For the closed schema, the encoding is injective across the
supported types: float vs int vs bool are distinct; None is explicit; mappings are sorted;
sets are sorted. Two semantically equivalent payloads yield the same fingerprint; two
different payloads do not collapse, **provided the schema fixes each field's type** (see
§9 clarification 3). Fact keys are ASCII, so the UTF-8-vs-Unicode sort-order nuance is not
material (clarification 2).

**Verdict:** C-1-B2 **RESOLVED**, with non-blocking clarifications in §9.

---

## 4. HMAC and issuance security

| Property | Finding |
|---|---|
| Key owner | module-private `_CAPABILITY_KEY` (32 bytes, `secrets.token_bytes`) |
| Generation / lifetime | per-process; module reload regenerates (old capabilities fail closed) |
| Process-local | yes |
| Public API retrieval | not exported; a same-process attacker can `import` it (out of threat model) |
| MAC reuse with modified payload | rejected — fingerprint changes |
| Replay with different cutoff/entity | rejected — MAC binds `cutoff`/`entity_cik`, gate checks both |
| Schema version change | invalidates (schema_version in MAC) |
| Canonicalization version change | invalidates via fingerprint change (see clarification 1) |
| Gate recomputes fingerprint + MAC | yes (`type` exact, status, MAC, fingerprint, cutoff/entity) |

**Threat model.** The design protects ordinary API misuse (public construction, replace,
copy/deepcopy, pickle, subclass, `__new__`, nested mutation, stale/substituted capabilities).
It does **not** defend against arbitrary malicious code in the same process; the contract
states this explicitly. Accurate.

**Verdict:** HMAC/issuance **ACCEPTED**.

---

## 5. C-2 — All 17 reason codes

The §17.2 table assigns every code a kind, terminal/diagnostic status, permitted status,
coexistence, contribution, QUALIFIED-blocking, and precedence; the derivation order is
`REFUSED > PARTIAL > INCOHERENT > QUALIFIED`.

| Code | Status | Deterministic | Notes |
|---|---|---|---|
| `NO_OBSERVATIONS` | REFUSED | ✅ | empty |
| `INVALID_CUTOFF` | REFUSED | ✅ | all facts failed |
| `SNAPSHOT_ERROR` | REFUSED | ✅ | — |
| `MISSING_REQUIRED` | PARTIAL | ✅ | `missing` |
| `INELIGIBLE_REQUIRED` | PARTIAL | ✅ | `failed` |
| `ENTITY_MISMATCH` | INCOHERENT / PARTIAL | ✅ | conditional on completeness (clarification 5) |
| `ACCESSION_CIK_MISMATCH` | PARTIAL | ✅ | per-fact `failed` |
| `CIK_INVALID` | REFUSED | ✅ | — |
| `PERIOD_TYPE_UNPROVEN` | PARTIAL | ✅ | consistent with §16.5 |
| `PERIOD_MISMATCH` | INCOHERENT | ✅ | diagnostics |
| `MIXED_ANNUAL_QUARTERLY` | INCOHERENT | ✅ | diagnostics |
| `INSTANT_MISALIGNED` | INCOHERENT | ✅ | diagnostics |
| `TTM_UNSUPPORTED` | REFUSED | ✅ | — |
| `RESTATEMENT_CONFLICT` | PARTIAL | ✅ | per-fact `failed` |
| `UNIT_MISMATCH` | PARTIAL | ✅ | per-fact `failed` |
| `CROSS_ACCESSION` | REFUSED | ✅ | — |
| `MAPPING_NOT_AUTHORIZED` | PARTIAL | ✅ | per-fact `failed` |

**Special cases:** `ENTITY_MISMATCH` complete→INCOHERENT, incomplete→PARTIAL;
`ACCESSION_CIK_MISMATCH`→PARTIAL (per-fact, distinct from snapshot coherence);
`PERIOD_TYPE_UNPROVEN`→PARTIAL; `UNIT_MISMATCH`→PARTIAL; `MISSING_EVIDENCE` is per-fact only;
empty→REFUSED/NO_OBSERVATIONS; PARTIAL+coherence→PARTIAL with diagnostics.

**Consistency:** §2.2 `SnapshotStatus` = {QUALIFIED, PARTIAL, INCOHERENT, REFUSED} (no
`MISSING_EVIDENCE`); §16.5 = PARTIAL; §17.2 = PARTIAL. No contradiction found.

**Verdict:** C-2 **RESOLVED**.

---

## 6. Optional-failed semantics

§16.3/§17.2 define `optional_failed` as a separate immutable collection: absent→
`optional_missing`, refused→`optional_failed`; identity/status/codes preserved; never merged
with required `failed`; never promoted to satisfy required; never dropped; does not block
`QUALIFIED` when the optional fact may be omitted; visible in diagnostics and fingerprint; if
consumed downstream it must independently qualify; required/optional classification is
immutable and authenticated. The per-fact-code contribution rule (required→`failed`,
optional→`optional_failed`) is explicit.

**Verdict:** C-2-B5 **RESOLVED**, with clarification 4 (gate return excludes
`optional_failed`/`optional_missing`).

---

## 7. Test obligations

§17.3 covers: capability (15), fingerprint completeness per field + metadata-only control +
MAC-invalidation parametrized, canonicalization (16), MAC/issuance (7), optional semantics
(8), reason-code derivation (16). The mission's mandatory cases map as follows:

| Mandatory case | Covered by |
|---|---|
| each fingerprint field changed independently | §17.3 B (`test_fp_changed_*`) |
| metadata-only mutation | `test_fp_metadata_only_change_does_not_change_fingerprint` |
| source provenance mutation | `test_fp_changed_source_evidence_id/sha256` |
| mapping authorization substitution | P0-1a `test_mapping_source_sha256_reuse_refused`, B12, `test_fp_changed_mapping_identity` |
| required/optional classification mutation | `test_fp_changed_required_optional_classification`, `test_required_optional_classification_mutation_invalidates_capability` |
| cutoff/entity substitution | `test_fp_changed_cutoff/entity_cik`, `test_cap_stale_cutoff_rejected` |
| malformed canonical serialization | `test_canon_malformed_mapping_rejected`, `test_canon_unsupported_type_rejected`, `test_canon_nan_inf_rejected` |
| HMAC/key reuse and replay | §17.3 D |
| all 17 codes via actual derivation | `test_status_mapping_every_code_exercised_through_derivation` |
| mixed reason-code precedence | `test_status_mapping_mixed_multiple_reason_codes` |
| optional_missing + required missing | `test_optional_missing_plus_required_missing` |
| optional_failed + required failure | `test_optional_failed_plus_required_failed` |
| coherence retained under PARTIAL | `test_status_mapping_partial_keeps_coherence_diagnostics` |

**Verdict:** Test-B6 **RESOLVED**. No mandatory test is missing.

---

## 8. Preservation and readiness

RDC-1…RDC-7 are intact. No weakening of CIK normalization/accession-prefix binding, M3
period-type source, annual/quarterly refusal, exact shares alignment, restatement refusal,
TTM unsupported, consumer authorization, B1–B11 inventory, or SOTP/legacy non-M5-qualified
boundaries. EBIT/shares/FCF concepts remain explicitly deferred.

**Phase 1 obligations (not blockers):** implement §17.1/§17.1.1 exactly; wire the gate to
accept only `QualifiedSnapshot` and close B6/B7/B11; lock EBIT/shares/FCF concept identities
before a four-fact `QUALIFIED`; run B1–B11 real-path tests; run mutation tests MT-1…MT-12;
full regression (≥1415 audit + full suite, disclosing pre-existing failures); golden
zero-drift.

---

## 9. Non-blocking clarifications (Phase 1 obligations, not blockers)

1. **Canonicalization version in the MAC.** `CANONICALIZATION_VERSION` is defined but not a
   field of the authenticated payload; a canonicalization change invalidates old capabilities
   via fingerprint change (fail-closed). Recommend adding it to the payload or stating the
   invalidation explicitly.
2. **Mapping key sort order.** "UTF-8 byte order" vs JSON `sort_keys=True` (Unicode code
   point) differ for non-ASCII keys; pick one. Fact keys are ASCII, so no practical impact.
3. **Collection type injectivity.** A set and a list with the same elements can both encode
   as a JSON array; the closed schema fixes each field's type, so no current collision.
   Recommend stating "no polymorphic fields" or adding collection type tags.
4. **Gate return semantics.** State explicitly that the gate's returned qualified facts
   exclude `optional_failed`/`optional_missing` (exposed only as diagnostics), so a consumer
   cannot accidentally treat them as qualified.
5. **`ENTITY_MISMATCH` phrasing.** The two-value cell is deterministic; rewrite as a single
   precedence rule ("INCOHERENT unless PARTIAL takes precedence") for literal implementers.

None of these permits a falsely-qualified result; they are precision/portability
improvements.

---

## 10. Verdict

**ACCEPT — PHASE 0 CLOSED, PHASE 1 AUTHORIZED.**

### Resolved blockers
- C-1-B1 (complete authenticated payload; mapping binding to the exact observation)
- C-1-B2 (deterministic canonicalization)
- C-2-B3 (§16.5 `PERIOD_TYPE_UNPROVEN` → PARTIAL)
- C-2-B4 (§2.2 `SnapshotStatus` without `MISSING_EVIDENCE`)
- C-2-B5 (`optional_failed`)
- Test-B6 (expanded adversarial/derivation tests)

### Remaining blockers
None.

### Phase 1 implementation obligations
- Implement §17.1/§17.1.1 exactly (closed schema, canonicalization, versioning).
- Gate wiring: accept only `QualifiedSnapshot`; close B6/B7/B11; mark SOTP/legacy
  ReverseDCF non-M5-qualified.
- Lock EBIT/shares/FCF concept identities before a four-fact `QUALIFIED`.
- B1–B11 real-path tests; mutation tests MT-1…MT-12; full regression; golden zero-drift.
- Address the five non-blocking clarifications in §9.

### Deferred risks (must never become qualification bypasses)
`source_evidence_id` scope; cross-entity exceptions; shares tolerance; TTM;
latest-restatement-wins; EBIT/shares/FCF concepts; SOTP `verified_fact` integration; legacy
no-context ReverseDCF policy. None may be presented as M5-qualified until resolved.

*End of Role B Revision 4 acceptance. Read-only; no source/test/Phase 0/main/history change;
no commit, no push.*
