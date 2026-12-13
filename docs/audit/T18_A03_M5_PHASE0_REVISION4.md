# T18-A03-M5 — PHASE 0 REVISION 4 (Role A)

Status: **PHASE 0 REVISION 4 — DOCUMENTATION ONLY**
Objective: resolve the six blocking conditions from
`T18_A03_M5_ROLE_B_FINAL_CONTRACT_RE_REVIEW.md`:
**C-1-B1** (fingerprint omissions), **C-1-B2** (canonicalization), **C-2-B3** (§16.5
contradiction), **C-2-B4** (§2.2 `SnapshotStatus`), **C-2-B5** (`optional_failed`),
**Test-B6** (test obligations). No Phase 1 work was started.

Governing principle (unchanged): **宁可少一个 SOLVED，也不能多一个错误的 SOLVED.**

---

## 1. Baseline and ending SHA

| Item | Value |
|---|---|
| Branch | `agent/t18-a03-m5-phase0` |
| Starting HEAD SHA | `d6be0ce2f31902978cc16890fd6edab41844cd2a` |
| Ending HEAD SHA | `d6be0ce2f31902978cc16890fd6edab41844cd2a` (**unchanged — no commit**) |
| `origin/main` | `38cf7abfc9e2b7f00ea4d4de5761b079e3762a25` |
| Local `main` | `730702d772c56c3ec1150dce4a79f58e9afcb76d` (untouched) |
| History | not reset, rebased, cherry-picked, committed, or pushed |
| PR #9 | not modified / not cherry-picked |

Working tree before: `BASELINE` + `TEST_SPEC` modified; Rev1/Rev2/Rev3 and the four prior
Role B documents untracked. All are preserved.

---

## 2. Exact files changed

| File | Change |
|---|---|
| `docs/audit/T18_A03_M5_TEST_SPEC.md` | Header → Revision 4; §2.2 `SnapshotStatus` removes `MISSING_EVIDENCE`; §16.3 adds `optional_failed`; §16.5 `PERIOD_TYPE_UNPROVEN` → PARTIAL; §17.1 complete authenticated payload schema; §17.1.1 deterministic canonicalization; §17.2 `optional_failed` semantics + §16.5 alignment; §17.3 expanded test obligations; §17.4 preservation. |
| `docs/audit/T18_A03_M5_PHASE0_REVISION4.md` | **New** (this file) — Revision 4 report. |
| `PHASE0_BASELINE.md`, `REVISION1/2/3.md`, prior Role B docs | Unchanged / preserved. |

No production source or existing test was modified.

---

## 3. Resolution of all six blockers

### C-1-B1 — Complete authenticated payload schema (RESOLVED)

§17.1 now defines a **closed schema** (`PAYLOAD_SCHEMA_VERSION = "m5-snapshot-v1"`). The
fingerprint is `SHA-256(canonicalize(payload))`; the MAC is over
`{fingerprint, cutoff, entity_cik, schema_version}`.

**Snapshot-level fields:** `schema_version`, `entity_cik`, `cutoff`, `status`, `required`,
`optional`, `missing`, `failed`, `optional_missing`, `optional_failed`, `diagnostics`,
`reason_codes`, `composition_policy`, `period_policy`, `coherence`, `coherence_detail`.

**Per-fact fields (for every required/optional fact, including missing/failed):** `name`,
`concept`, `taxonomy`, `taxonomy_version`, `namespace`, `unit`, `value`, `period_start`,
`period_end`, `period_type`, `fiscal_year`, `fiscal_period`, `frame`, `cik`,
`accession_number`, `filed`, `availability_utc`, `form`, `amendment_role`,
`source_evidence_id`, `source_sha256`, `mapping_source_qname`,
`mapping_source_local_name`, `mapping_source_taxonomy`, `mapping_source_namespace`,
`mapping_source_taxonomy_version`, `mapping_source_evidence_id`, `mapping_source_sha256`,
`mapping_authorized`, `mapping_identity_bound`, `qualification_status`, `reason_codes`,
`detail`, `lineage`, `components` (recursive).

**Completeness rule:** any field affecting qualification/eligibility/provenance/identity/
cutoff/authorization MUST be included; unknown/unsupported fields fail closed
(`CANONICALIZATION_UNSUPPORTED` / `PAYLOAD_FIELD_UNKNOWN`). **Versioning:** `schema_version`
is in the fingerprint and MAC; schema changes invalidate old capabilities (no silent
migration; unknown version refused).

### C-1-B2 — Deterministic canonicalization (RESOLVED)

§17.1.1 defines `CANONICALIZATION_VERSION = "m5-canon-v1"`: pure/deterministic/versioned,
independent of `repr`/`id`/hash seeds/locale. Rules: tz-aware datetimes normalized to UTC
with fixed `YYYY-MM-DDTHH:MM:SS.ffffff+00:00` (naive refused); dates `YYYY-MM-DD`; enums by
`.value`; floats `float.hex()` with NaN/inf refused; int/bool distinct; closed-schema
`None`→`null` (absent refused); mappings sorted by UTF-8 byte order (str keys only,
duplicates refused, `MappingProxyType` as mapping); lists/tuples order-significant;
sets/frozensets sorted by canonical bytes; strings UTF-8 NFC; JSON `sort_keys=True`,
`separators=(",",":")`, `ensure_ascii=False`, `allow_nan=False`; unknown types/malformed
input refused.

### C-2-B3 — §16.5 `PERIOD_TYPE_UNPROVEN` (RESOLVED)

§16.5 now says: absent/ambiguous/unsupported ⇒ per-fact `failed`; a required fact yields
`PARTIAL` (`PERIOD_TYPE_UNPROVEN`). Consistent with §17.2. The period-type **source** rule
(`mapping_decision.source_definition["period_type"]`) is unchanged. A grep confirms no
remaining `PERIOD_TYPE_UNPROVEN … REFUSED` occurrence.

### C-2-B4 — §2.2 `SnapshotStatus` (RESOLVED)

§2.2's enum now contains only `QUALIFIED`, `PARTIAL`, `INCOHERENT`, `REFUSED`.
`MISSING_EVIDENCE` is explicitly noted as a per-fact `QualificationStatus`, never a
top-level status. Consistent with §16.2/§17.2.

### C-2-B5 — `optional_failed` (RESOLVED)

§16.3 adds `optional_failed: tuple[str, ...]` (separate immutable collection). Semantics:
optional absent → `optional_missing`; optional present but refused/ineligible →
`optional_failed`; identity/status/reason codes preserved (in `facts`/`diagnostics`); never
merged with required `failed`; never promoted to satisfy required; never silently dropped;
does **not** block `QUALIFIED` when the optional fact may be omitted from the qualified
payload; remains visible in diagnostics and the fingerprint; if consumed downstream it must
independently qualify; required/optional classification is immutable and authenticated.
§17.2 adds the per-fact-code contribution rule (required → `failed`, optional →
`optional_failed`).

### Test-B6 — Expanded test obligations (RESOLVED at contract level)

§17.3 now specifies:
- **A. Capability (15):** construction/replace/copy/deepcopy/pickle/subclass/`__new__`/
  nested mutation/payload swap/stale/fingerprint/forged MAC.
- **B. Fingerprint completeness (29):** every qualification-relevant field changed
  independently (concept/taxonomy/namespace/unit/value/period/period_type/fiscal/cik/
  accession/filed/availability/form/amendment/source id/sha/mapping identity/required-
  optional/reason codes/diagnostics/optional_failed/missing-failed-optional_missing/
  cutoff/entity/policies/coherence) + metadata-only control + MAC-invalidation parametrized.
- **C. Canonicalization (16):** tz equivalence, naive rejection, date format, enum value,
  mapping/set order, list order, None vs absent, NaN/inf, unsupported/malformed, NFC,
  version mismatch, purity across hash seeds, float hex, bool vs int.
- **D. MAC/issuance (7):** reuse, token reuse, key lifecycle, forged MAC, altered payload,
  unknown schema version, invalidation on version change.
- **E. Optional semantics (8):** optional missing + required missing; optional failed + all
  required eligible; optional failed + required failed; not consumed; consumed must qualify;
  classification mutation invalidates; preserved in diagnostics/fingerprint; not merged.
- **F. Reason-code derivation (16):** all 17 via derivation, one status each, precedence,
  PARTIAL+coherence, entity mismatch complete/incomplete, period-type, unit, accession-cik,
  empty, missing-evidence, mixed codes, no undefined status, required-vs-optional, missing/
  failed distinct.

Every test asserts the actual snapshot `status`, collections, diagnostics, fingerprint/MAC
change, and gate authorization — not helper constants.

---

## 4. Canonical payload and serialization rules (summary)

- **Payload version:** `m5-snapshot-v1`; included in fingerprint and MAC; unknown version →
  `PAYLOAD_VERSION_UNSUPPORTED`; schema change invalidates old capabilities.
- **Canonicalization version:** `m5-canon-v1`; pure/deterministic; unknown version refused.
- **Fingerprint:** SHA-256 over the canonical payload.
- **MAC:** HMAC-SHA256 over `{fingerprint, cutoff, entity_cik, schema_version}`.
- **Gate:** `type(qs) is QualifiedSnapshot`; status QUALIFIED; recompute MAC + fingerprint;
  cutoff/entity binding; fail closed.

Full normative schema and canonicalization table: TEST_SPEC §17.1/§17.1.1.

---

## 5. `optional_failed` contract (summary)

Separate immutable collection; optional-absent → `optional_missing`; optional-refused →
`optional_failed`; identity/status/codes preserved; never merged with required `failed`;
never promoted; never dropped; does not block `QUALIFIED` when omissible; visible in
diagnostics + fingerprint; downstream consumption requires independent qualification;
required/optional classification immutable and authenticated.

---

## 6. Preservation confirmation

RDC-1…RDC-7 and all previously accepted rules are retained. No relaxation of: CIK
normalization; accession-prefix binding; M3 period-type source; annual/quarterly refusal;
exact shares instant alignment; restatement conflict refusal; TTM unsupported; consumer
authorization boundary; B1–B11 inventory; SOTP and legacy ReverseDCF non-M5-qualified
boundaries. EBIT/shares/FCF concept identities remain explicitly deferred.

**No implementation work began.** No production source, existing test, `main`, `origin/main`,
PR #9, or unrelated file was modified; no commit or push.

---

## 7. Status

**PHASE 0 REVISION 4 COMPLETE — AWAITING ROLE B INDEPENDENT RE-REVIEW.**

Phase 0 is **not** declared closed. Phase 1 remains unauthorized until Role B re-reviews
C-1-B1/C-1-B2/C-2-B3/C-2-B4/C-2-B5/Test-B6.
