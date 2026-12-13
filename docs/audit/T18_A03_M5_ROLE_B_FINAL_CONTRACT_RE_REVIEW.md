# T18-A03-M5 — ROLE B FINAL CONTRACT RE-REVIEW (Revision 3)

Role: **Independent Auditor — Role B (final contract re-review)**
Reviewed: `T18_A03_M5_PHASE0_REVISION3.md`, `T18_A03_M5_TEST_SPEC.md` §16–§17 (plus the
earlier §2.2 provisional surface for consistency), and the prior Role B reports.
Branch: `agent/t18-a03-m5-phase0` @ `d6be0ce2f31902978cc16890fd6edab41844cd2a`.
Read-only: this is the only file added; no production source, existing test, Phase 0
document, `main`, `origin/main`, PR #9, or Git history was modified. No commit, no Phase 1.

Evidence labels: **VERIFIED** (read/ran it), **STATIC**, **NOT PROVEN**.

Governing principle: **宁可少一个 SOLVED，也不能多一个错误的 SOLVED。**

---

## 1. Revision integrity

| Check | Result |
|---|---|
| Branch / HEAD | `agent/t18-a03-m5-phase0` @ `d6be0ce` (no commit) | ✅ |
| `origin/main` / local `main` | `38cf7ab` / `730702d` (untouched) | ✅ |
| Tracked changes | `BASELINE` + `TEST_SPEC` only (Phase 0 docs) | ✅ |
| Rev1/Rev2/Rev3 + prior Role B docs | preserved (untracked) | ✅ |
| No production/test change | `git diff --name-only` = 2 docs | ✅ |
| §17 present | C-1 design + C-2 table + tests + preservation | ✅ VERIFIED |
| 17 reason-code rows | present | ✅ VERIFIED |
| 15 `test_cap_*` | present | ✅ VERIFIED |

Revision 3 is a real, substantive improvement. It resolves the **core** of both blockers but
leaves several **contract-level** gaps that still permit a falsely-qualified result or an
ambiguous status. Details below.

---

## 2. C-1 — Capability security verification

### 2.1 What Revision 3 fixed (VERIFIED)

The previous design (`frozen dataclass + object() sentinel copied into a field + isinstance`)
was forgeable via `dataclasses.replace`, copy/deepcopy, pickle, subclassing, and `__new__`.
Revision 3 replaces it with:

- a **private issuance token** gating construction (`_issue(payload, *, _token)`; only
  `compose_snapshot()` passes it), and
- an **HMAC-SHA256 over a deterministic content fingerprint** bound to `cutoff` and
  `entity_cik`, with the gate using `type(qs) is QualifiedSnapshot` (not `isinstance`),
  `hmac.compare_digest`, fingerprint recomputation, and cutoff/entity binding.

This addresses the reproduced vectors: `replace` is unavailable (not a dataclass);
`copy`/`deepcopy` return `self`; pickle is refused (`__reduce__` raises); subclassing is
refused (`__init_subclass__`); `__new__` + `object.__setattr__` is caught by the MAC/type
check; nested mutation is blocked by deep-freezing. **This part is accepted.**

### 2.2 BLOCKING: fingerprint omits material evidence (C-1-B1)

The HMAC binds `payload.fingerprint()`. The fingerprint field list in §17.1 is:

> `entity_cik`; `cutoff`; `required`/`optional`; per fact: `name`, `concept`, `taxonomy`,
> `unit`, `period_end`, `period_start`, `fiscal_year`, `fiscal_period`, `period_type`,
> `value` (`float.hex()`), `source_evidence_id`, `source_sha256`, `status`, `reason_codes`;
> snapshot `status`, `reason_codes`, `composition_policy`, `period_policy`.

**Missing material fields:** per-fact `cik`, `accession_number`, `filed`,
`availability_utc`, `form`, `amendment_role`, and the M3 mapping authorization identity
(`mapping_source_qname/taxonomy/namespace/evidence_id/sha256`, `mapping_authorized`).

**Why this is a false-qualified path.** The gate recomputes `payload.fingerprint()` and
verifies the MAC over that fingerprint. If two payloads differ **only** in fields the
fingerprint omits, they produce the **same fingerprint and therefore the same valid MAC**.
An attacker (or a buggy caller) that holds a legitimate capability can pair the legitimate
MAC with a forged payload that changes an omitted field (e.g., `accession_number`, `cik`,
`filed`), and the gate will accept it: type is exact, status is `QUALIFIED`, MAC matches,
fingerprint matches, cutoff/entity match. This is precisely the "substituted capability"
case the contract claims to reject.

This is a **contract defect** independent of the threat model: a fingerprint that does not
commit to all qualification-relevant fields cannot detect substitution of those fields.
It must be fixed by adding every material field (at minimum the list above; also
`coherence`, structured `diagnostics`, and `missing`/`failed`/`optional_missing` for
completeness) to the fingerprint payload.

**Status:** NOT RESOLVED. **Blocking.**

### 2.3 BLOCKING: canonical serialization is underspecified (C-1-B2)

§17.1 says only: "sorted keys, tuples for sequences, ISO dates, `float.hex()`; SHA-256 hex."

Not specified and required for deterministic cross-environment fingerprints:

- **datetime**: UTC normalization and `isoformat(timespec=...)` (e.g., `microseconds`);
  otherwise `2024-01-01T00:00:00` vs `…+00:00` / microsecond variants differ.
- **enum**: `SnapshotReasonCode` / `CoherenceKind` must serialize by `.value` (a `str, Enum`
  is not JSON-stable by default).
- **frozenset/set**: `required`/`optional` are `frozenset`; must be sorted tuples.
- **MappingProxyType**: must be converted to a sorted plain dict for JSON.
- **None vs absent**: must be distinguished explicitly.
- **JSON settings**: `sort_keys`, `separators`, `ensure_ascii` must be pinned.
- **float**: `float.hex()` is deterministic (good), but NaN/inf must be rejected before
  fingerprinting.

Without these, a capability issued under one canonicalization may fail under another
(fail-closed, but non-deterministic), and tests cannot assert a stable fingerprint. This is
a correctness/implementability gap, not a process-security one.

**Status:** NOT RESOLVED. **Blocking (small, precise fix).**

### 2.4 Non-blocking C-1 observations

- **Key lifetime/rotation:** `_CAPABILITY_KEY` is per-process. Module reload regenerates it,
  invalidating old capabilities (fail-closed — acceptable, but must be documented).
- **"Module-private" is not access control:** `_ISSUANCE_TOKEN` and `_CAPABILITY_KEY` are
  importable by any in-process code. The threat model correctly excludes arbitrary malicious
  same-process code; the report should state this explicitly (it mostly does).
- **`Diagnostic` type** is referenced (`diagnostics: tuple[Diagnostic, ...]`) but not defined.
  Minor; define it or use an explicit tuple shape.
- **Fingerprint should also commit to `coherence` and structured `diagnostics`** (derived,
  but safer and avoids two snapshots with identical facts but different non-derived notes
  colliding).

### 2.5 C-1 verdict

**The mechanism is sound; the fingerprint contract is incomplete.** The HMAC/type-exact gate
closes the previously reproduced vectors, but an incomplete fingerprint (2.2) and
underspecified canonicalization (2.3) mean the capability can still be substituted in the
omitted fields or behave non-deterministically. **C-1 is NOT fully resolved.**

---

## 3. C-2 — Reason-code mapping verification

### 3.1 All 17 codes (normative table check)

Each code must have (a) one normative status rule, (b) explicit contribution, (c) explicit
precedence, (d) no undefined status. §17.2 provides all three for every row; the following
table records the check and any issue.

| Code | One status rule? | Contribution | Precedence | Issue |
|---|---|---|---|---|
| `NO_OBSERVATIONS` | ✅ REFUSED | — | REFUSED | none |
| `INVALID_CUTOFF` | ✅ REFUSED | failed (all) | REFUSED | none |
| `SNAPSHOT_ERROR` | ✅ REFUSED | — | REFUSED | none |
| `MISSING_REQUIRED` | ✅ PARTIAL | missing | PARTIAL | none |
| `INELIGIBLE_REQUIRED` | ✅ PARTIAL | failed | PARTIAL | none |
| `ENTITY_MISMATCH` | ⚠ two values | diagnostics | INCOHERENT | see A |
| `ACCESSION_CIK_MISMATCH` | ✅ PARTIAL | failed | PARTIAL | see B |
| `CIK_INVALID` | ✅ REFUSED | — | REFUSED | none |
| `PERIOD_TYPE_UNPROVEN` | ⚠ §16.5 says REFUSED | failed | PARTIAL | see C |
| `PERIOD_MISMATCH` | ✅ INCOHERENT | diagnostics | INCOHERENT | none |
| `MIXED_ANNUAL_QUARTERLY` | ✅ INCOHERENT | diagnostics | INCOHERENT | none |
| `INSTANT_MISALIGNED` | ✅ INCOHERENT | diagnostics | INCOHERENT | none |
| `TTM_UNSUPPORTED` | ✅ REFUSED | — | REFUSED | none |
| `RESTATEMENT_CONFLICT` | ✅ PARTIAL | failed | PARTIAL | none |
| `UNIT_MISMATCH` | ✅ PARTIAL | failed | PARTIAL | none |
| `CROSS_ACCESSION` | ✅ REFUSED | — | REFUSED | none |
| `MAPPING_NOT_AUTHORIZED` | ✅ PARTIAL | failed | PARTIAL | none |

### 3.2 Special cases

**A. `ENTITY_MISMATCH` — conditional rule (acceptable if stated as precedence).**
The table says `INCOHERENT (all required eligible) / PARTIAL (incomplete)`. This is a
**conditional**, not two independent statuses. The condition is exact and the resulting
status is deterministic: if any required fact is missing/failed → `PARTIAL`; else →
`INCOHERENT`. This satisfies "one normative status rule" **only if** it is written as a
single precedence rule (e.g., "ENTITY_MISMATCH ⇒ INCOHERENT unless PARTIAL takes precedence
because a required fact is missing/failed"). The current two-value cell is ambiguous to a
literal implementer. **Non-blocking clarification** (the semantics are deterministic).

**B. `ACCESSION_CIK_MISMATCH` — PARTIAL is defensible.**
It is a **per-fact identity failure** (the fact's accession prefix does not bind to its CIK),
so the fact is `failed`; a required fact → `PARTIAL`. It is correctly distinguished from
`ENTITY_MISMATCH` (snapshot-level cross-fact coherence → `INCOHERENT`). This does not relax
RDC-4's accession-prefix binding; it classifies the failure. **Accepted**, but the report
should state explicitly that it is per-fact, not snapshot-level.

**C. `PERIOD_TYPE_UNPROVEN` — BLOCKING inconsistency.**
§17.2 assigns **PARTIAL** (per-fact `failed`), and its note claims to supersede §16.5.
However, **§16.5 still says** "Absent / ambiguous / unsupported ⇒ `REFUSED` +
`PERIOD_TYPE_UNPROVEN`" (verified, line 749). A reader implementing §16.5 gets REFUSED; a
reader implementing §17.2 gets PARTIAL. The specification is **not consistent throughout**,
which the mission explicitly requires. §16.5 must be edited to PARTIAL (or annotated with
the supersession at the point of use). **Blocking.**

**D. `UNIT_MISMATCH` — consistent.**
§17.2 assigns PARTIAL; no other section assigns a different status; PARTIAL cannot produce
QUALIFIED. **Accepted.**

**E. `MISSING_EVIDENCE` — BLOCKING inconsistency.**
§16.2 and §17.2 correctly make it a per-fact `QualificationStatus` (not a snapshot code).
But **§2.2's provisional `SnapshotStatus` enum still lists `MISSING_EVIDENCE`** (verified),
contradicting §16.2's "It is removed from the top-level SnapshotStatus enum." A caller could
mistake it for a snapshot-level status. §2.2 must be updated (remove it) or annotated.
**Blocking.**

**F. PARTIAL + coherence diagnostics — consistent.**
§17.2 says PARTIAL wins and coherence codes remain in `diagnostics`; §16.2 says the same.
The test `test_status_mapping_partial_keeps_coherence_diagnostics` covers it. **Accepted.**

### 3.3 BLOCKING: optional-fact `failed` is undefined (C-2-B5)

§16.3 defines `optional_missing` only. An **optional fact that is present but refused**
(`REJECTED`/`UNRESOLVED`) has no collection. It must not block `QUALIFIED` (optional), but it
must be reported. As written, an implementer could silently drop it, or (worse) treat it as
required. Add `optional_failed` (or include optional failed in `diagnostics`) and state it
never blocks `QUALIFIED`. This is required by "the mapping agrees with the required/optional
semantics." **Blocking.**

### 3.4 C-2 verdict

The 17-code table is a major improvement and resolves PERIOD_TYPE_UNPROVEN/UNIT_MISMATCH
semantically, empty-input, MISSING_EVIDENCE (in §16.2/§17.2), and PARTIAL+coherence. But it is
**not consistent throughout the specification** (§16.5, §2.2) and **optional-failed is
undefined**. **C-2 is NOT fully resolved.**

---

## 4. Test obligations verification

### 4.1 C-1 tests (15)

The 15 `test_cap_*` tests prove: direct construction refused, public QUALIFIED snapshot
refused, replace refused, copy/deepcopy return self, pickle refused/unpickle rejected,
subclass refused, `__new__` rejected, nested mutation refused, payload swap MAC mismatch,
stale cutoff rejected, fingerprint substitution rejected, forged MAC rejected. **Good.**

**Missing adversarial cases (required):**
- `test_cap_fingerprint_includes_all_material_fields` — per-fact `cik`, `accession_number`,
  `filed`, `availability_utc`, `form`, `amendment_role`, mapping authorization identity.
- `test_cap_altered_metadata_without_value_change_changes_fingerprint`.
- `test_cap_changed_source_provenance_changes_fingerprint`.
- `test_cap_changed_required_optional_changes_fingerprint`.
- `test_cap_mac_key_reuse_is_safe` — same key, different payloads → different MACs; same
  payload → same MAC.
- `test_cap_token_and_key_not_exposed_by_public_api`.
- `test_cap_canonicalization_deterministic_across_processes` (subprocess / different
  `PYTHONHASHSEED`).
- `test_cap_datetime_float_enum_frozenset_none_canonicalization`.
- `test_cap_malformed_canonical_payload_rejected` (NaN/inf, non-JSON types).
- `test_cap_entity_substitution_rejected` (explicit, beyond cutoff).
- `test_cap_multiple_reason_codes_in_fingerprint`.

### 4.2 C-2 tests (10)

The 10 `test_status_mapping_*` tests prove: 17-code coverage, one status per code,
REFUSED precedence, PARTIAL keeps diagnostics, ENTITY_MISMATCH both cases,
PERIOD_TYPE_UNPROVEN, UNIT_MISMATCH, empty, MISSING_EVIDENCE. **Good but incomplete.**

**Missing cases (required):**
- `test_status_mapping_accession_cik_mismatch_partial`.
- `test_status_mapping_optional_failed_does_not_block_qualified`.
- `test_status_mapping_mixed_multiple_reason_codes` (precedence across codes).
- `test_status_mapping_every_code_exercised_through_derivation` (not just table presence).
- `test_status_mapping_no_undefined_status_for_any_combination` (parametrized/property).
- `test_status_mapping_required_vs_optional_contribution`.

### 4.3 Verdict on tests

The existing tests are directionally correct but **do not prove the specified properties**
for fingerprint completeness, canonicalization, MAC/key reuse, or the optional-failed and
mixed-code paths. The missing tests are **blocking conditions** for the test contract.

---

## 5. Preservation of prior decisions

RDC-1…RDC-7 are retained. No relaxation found in: CIK normalization, accession-prefix
binding, period-type source, annual/quarterly refusal, shares exact alignment, restatement
refusal, TTM unsupported, required/optional semantics, B1–B11 inventory, or SOTP/legacy
ReverseDCF non-M5-qualified boundaries.

One **status-assignment change** was made: RDC-4's "CIK mismatch ⇒ REFUSED" is superseded by
§17.2's `ENTITY_MISMATCH ⇒ INCOHERENT/PARTIAL`. This is a necessary resolution of the
RDC-4-vs-§16.2 contradiction; it does not relax normalization/binding and never yields
QUALIFIED. **Accepted as a necessary correction**, but it must be documented at RDC-4 (not
only in §17.2) so the contract has a single reading.

---

## 6. Phase 1 readiness

**Not ready.** C-1 and C-2 are not fully resolved at contract level. Phase 1 may begin only
after the blocking conditions below are incorporated into the Phase 0 contract. The
mandatory Phase 1 obligations (gate wiring, concept-identity restrictions, B1–B11 real-path
tests, mutation tests) remain as specified in §16.9/§17 and are **not** part of this
re-review's acceptance.

---

## 7. Verdict

**ACCEPT WITH CONDITIONS — PHASE 1 BLOCKED UNTIL CONDITIONS RESOLVED.**

### Resolved blockers
- C-1 mechanism: issuance token + HMAC + type-exact gate + no replace/copy/pickle/subclass/
  `__new__` + deep-freeze — the previously reproduced forgery vectors are addressed.
- C-2 semantics: 17-code normative table; PERIOD_TYPE_UNPROVEN/UNIT_MISMATCH → PARTIAL;
  empty → REFUSED; MISSING_EVIDENCE per-fact; PARTIAL+coherence preserved.

### Remaining blocking conditions
1. **C-1-B1:** fingerprint must include per-fact `cik`, `accession_number`, `filed`,
   `availability_utc`, `form`, `amendment_role`, mapping authorization identity, and
   structured `coherence`/`diagnostics`/`missing`/`failed`/`optional_missing`.
2. **C-1-B2:** pin canonicalization (datetime timespec/UTC, enum `.value`, frozenset sorting,
   MappingProxyType, None/absent, JSON separators/ensure_ascii, NaN/inf rejection).
3. **C-2-B3:** edit §16.5 so `PERIOD_TYPE_UNPROVEN` is PARTIAL (consistent with §17.2).
4. **C-2-B4:** remove `MISSING_EVIDENCE` from §2.2 `SnapshotStatus` (consistent with §16.2).
5. **C-2-B5:** define optional-fact `failed` (`optional_failed` or diagnostics) and state it
   never blocks QUALIFIED.
6. **Test-B6:** add the missing C-1/C-2 adversarial tests listed in §4.

### Non-blocking implementation obligations (Phase 1)
- Gate wiring (accept only `QualifiedSnapshot`); B6/B7/B11 closed; SOTP/legacy marked
  non-M5-qualified; concept identities (EBIT/shares/FCF) locked before a four-fact
  QUALIFIED; mutation tests MT-1…MT-12; full regression.

### Deferred items that must not become bypasses
- `source_evidence_id` scope; cross-entity exceptions; shares tolerance; TTM;
  latest-restatement-wins; EBIT/shares/FCF concepts; SOTP `verified_fact`; legacy no-context
  ReverseDCF. None may be presented as M5-qualified until explicitly resolved.

**Phase 0 is NOT closed.** Phase 1 is blocked until conditions 1–6 are incorporated and
re-reviewed.

*End of Role B final contract re-review. Read-only; no source/test/Phase 0/main/history
change; no commit, no push.*
