# T18-A03-M5 — ROLE B FINAL DESIGN REVIEW

Role: **Independent Auditor — Role B (final design review)**
Reviewed: `T18_A03_M5_PHASE0_BASELINE.md`, `T18_A03_M5_TEST_SPEC.md`,
`T18_A03_M5_PHASE0_REVISION1.md`, `T18_A03_M5_ROLE_B_REVIEW.md`.
Branch: `agent/t18-a03-m5-phase0` @ `d6be0ce2f31902978cc16890fd6edab41844cd2a`.
This review is read-only: no production source, existing test, Phase 0 document, `main`, or
Git history was modified. This document is the only file added and is **not committed**.

Evidence labels: **VERIFIED** (ran/read it myself), **STATIC** (source inspection),
**NOT PROVEN**, **INCONCLUSIVE**. A defect is never accepted from another agent's text alone.

Governing principle: **宁可少一个 SOLVED，也不能多一个错误的 SOLVED。**

---

## 1. Revision integrity

### 1.1 Repository state (independently re-derived)

| Claim | Verified value | Result |
|---|---|---|
| Branch | `agent/t18-a03-m5-phase0` | ✅ |
| HEAD | `d6be0ce2f31902978cc16890fd6edab41844cd2a` | ✅ |
| `origin/main` | `38cf7abfc9e2b7f00ea4d4de5761b079e3762a25` | ✅ |
| Local `main` | `730702d772c56c3ec1150dce4a79f58e9afcb76d` (untouched) | ✅ |
| Working tree | 2 modified docs + 2 untracked (`REVISION1`, `ROLE_B_REVIEW`) | ✅ |
| Tracked changes vs HEAD | only `PHASE0_BASELINE.md`, `TEST_SPEC.md` | ✅ |
| Ending SHA == starting SHA | `d6be0ce` (no commit — history not modified) | ✅ |
| Role B review preserved | untracked, hash `78292d06…` unchanged | ✅ |
| PR #9 absent from `origin/main` | re-checked: `origin/pr9` not an ancestor of `38cf7ab` | ✅ |

### 1.2 Required Role B findings — incorporation matrix

| Required finding | In BASELINE | In TEST_SPEC | In REVISION1 | Verdict |
|---|---|---|---|---|
| PR #9 merged into `agent/t18-a03-m4-remediation`, **absent from `origin/main`** | §1.3 | — | §3 table | ✅ VERIFIED |
| GAP-M5-1 reclassified HIGH (mapping identity reuse) | §5, §7 item 11, §11.1 | P0-1a/P0-1b | §3 | ✅ VERIFIED |
| GAP-M5-2 HIGH (cross-entity contamination) | §7 item 12, §11.2 | P0-2a/P0-2b | §3 | ✅ VERIFIED |
| GAP-M5-3 HIGH (partial / cross-period) | §7 item 7, §11.3 | P0-4a/P0-4b/P0-5 | §3 | ✅ VERIFIED |
| `eligible_facts()` may return a subset while aggregate stays `ELIGIBLE` | §7 item 7, §11.3 | §13 | §5 | ✅ VERIFIED |
| Role B exact test results | §6.1 | — | — | ✅ VERIFIED |
| Q1–Q5 locked | §8 note | §12 | §4 | ✅ VERIFIED |
| Aggregate qualification contract | — | §13 | §5 | ✅ VERIFIED |
| Mandatory P0/P1 tests | — | §14 | — | ✅ VERIFIED |

### 1.3 Integrity issues found in Revision 1 (documentation-level)

| ID | Issue | Severity | Status |
|---|---|---|---|
| I-1 | The Q-numbering collision (baseline §8 Q1–Q9 = concept/policy sub-questions vs Role B Q1–Q5 = architecture) was a real ambiguity; Revision 1 disambiguates it in BASELINE §8 and TEST_SPEC §9. | LOW | ✅ resolved in Rev1 |
| I-2 | `SnapshotStatus` includes `MISSING_EVIDENCE` (§2.2) but the aggregate precedence (§13.5) omits it. | MEDIUM | ⚠ open (RDC-2) |
| I-3 | §2.2 `HistoricalEvidenceSnapshot` has only `missing`; §13.6 says `missing`/`failed`. | MEDIUM | ⚠ open (RDC-3) |
| I-4 | Q1 says "no bypass" but defines no enforcement/consumer-authorization mechanism. | HIGH (design) | ⚠ open (RDC-1) |

**Conclusion:** Revision 1 is faithful and incorporates every required finding; the
remaining issues are design-contract precision gaps, not revision-integrity failures.

---

## 2. Contract audit — `compose_snapshot()` separation

The proposed architecture (TEST_SPEC §2.2, §12, §13) must separate six concerns:

| Concern | Where it lives in the proposal | Separation verdict |
|---|---|---|
| Individual PIT eligibility | M4 `resolve_cutoff_eligibility` (unchanged) | ✅ separated |
| Required-fact completeness | `compose_snapshot()` §13.2 | ✅ separated |
| Entity coherence | `compose_snapshot()` §13.3 (CIK) | ✅ separated (needs normalization; RDC-4) |
| Period coherence | `compose_snapshot()` §13.4 | ⚠ separated, but period_type source unspecified (RDC-5) |
| Aggregate qualification | `compose_snapshot()` §13.5 | ⚠ precedence has enum gaps (RDC-2/3) |
| Consumer authorization | Q1 prose only | ❌ **not specified** (RDC-1) |

### 2.1 Bypass routes (VERIFIED against source)

A caller can currently obtain an unqualified or partially-qualified view without going
through `compose_snapshot()`:

1. **`resolve_cutoff_snapshot(..., require_concept_mapping=False)`** (default `False`) →
   per-fact `ELIGIBLE` without concept binding, aggregate `ELIGIBLE` on a partial set, and
   `eligible_facts()` returns the subset. *Verified source default + prior reproduction.*
2. **`resolve_cutoff_eligibility(..., require_concept_mapping=False)`** (default `False`) →
   `ELIGIBLE` without a mapping.
3. **`qualify_valuation_inputs(ctx)` with `ctx.require_concept_mapping=False`** (field
   default `True`, caller-settable `False`) → qualified inputs without concept binding.
4. **`qualify_fact(..., require_concept_mapping=False)`** → same.
5. **A04 `QualifiedInputs.ok`** is not a snapshot qualification: it has no EBIT input and no
   entity/period coherence, yet a consumer could treat `ok=True` as "qualified".
6. **M4 `PitCutoffSnapshot.eligible_facts()`** returns a subset when aggregate `ELIGIBLE`
   (partial), contradicting its own docstring intent.

**Assessment:** the contract *states* "no bypass" but does not *enforce* it. This is the
single most important design gap. It is fixable without changing M4's semantics.

**Required design change RDC-1 (consumer authorization):**
- `compose_snapshot()` is the **only** producer of `SnapshotStatus.QUALIFIED`.
- Add a consumer gate, e.g. `require_qualified(snapshot)` / `snapshot.assert_qualified()`,
  that fails closed unless `status is QUALIFIED`; and expose qualified facts **only** when
  `QUALIFIED` (never a subset under `PARTIAL`/`INCOHERENT`/`REFUSED`).
- Make `qualify_valuation_inputs` delegate to `compose_snapshot()` (or be documented as
  non-qualifying and not used for M5).
- For all **required** facts, force `require_concept_mapping=True` (never inherit the
  default `False`).
- Document `resolve_cutoff_snapshot`/`eligible_facts()` as **per-fact eligibility, not a
  qualification verdict**, and forbid M5 consumers from treating them as qualified.

### 2.2 `eligible_facts()` partial hazard

Verified: aggregate `ELIGIBLE` is "any group ELIGIBLE"; `eligible_facts()` returns
`()` only when the aggregate is not `ELIGIBLE`, otherwise returns the selected eligible
verdicts. A snapshot with 1 of 2 facts eligible therefore exposes a 1-fact "eligible" set.
The M5 composer must **not** reuse this method's semantics; it must key exposure on
`SnapshotStatus.QUALIFIED` and preserve the full `missing`/`failed` set.

---

## 3. Aggregate precedence assessment

Proposed: **`REFUSED` > `PARTIAL` > `INCOHERENT` > `QUALIFIED`** (TEST_SPEC §13.5).

| Question | Assessment | Recommendation |
|---|---|---|
| Is the precedence logically complete? | Mostly. `REFUSED` first is correct; `QUALIFIED` last is correct. But `MISSING_EVIDENCE` is in the enum and absent from the precedence. | RDC-2 |
| Can a snapshot be both PARTIAL and INCOHERENT? | Under the stated definitions, `INCOHERENT` requires *all facts eligible*, so it cannot co-occur with `PARTIAL`. But the real case — *some required facts ineligible **and** the eligible subset incoherent* — is undefined. | Define: status = `PARTIAL` (precedence); still populate the `coherence` finding as a diagnostic; never `QUALIFIED`. |
| Which status takes precedence? | `PARTIAL` over `INCOHERENT` per the list, but only meaningful if the co-occurrence case is defined. | State explicitly. |
| Are missing and failed facts preserved? | §13.6 says `missing`/`failed`; §2.2 has only `missing`. | RDC-3: two explicit fields: `missing` (`MISSING_EVIDENCE`) and `failed` (`REJECTED`/`UNRESOLVED`), plus the underlying per-fact `reason_codes`. |
| Can an empty snapshot become QUALIFIED? | No — M4 returns `REFUSED`/`NO_OBSERVATIONS` for empty (verified). The composer must mirror this and must never map empty → `PARTIAL`/`QUALIFIED`. | State explicitly (empty ⇒ `REFUSED`, reason `NO_OBSERVATIONS`). |
| Can optional facts be distinguished from required? | Only `required` is defined; optional facts are not modelled. | RDC-3: explicit `required` set; optional facts recorded but never affect status; document that an ineligible optional fact does not block `QUALIFIED` (and is reported). |
| Are reason codes stable and machine-readable? | Prose codes only (`ENTITY_MISMATCH`, `PERIOD_MISMATCH`, `MIXED_ANNUAL_QUARTERLY`, `INSTANT_MISALIGNED`); no closed enum. | RDC-7: closed `SnapshotReasonCode(str, Enum)` with stable values, including `NO_OBSERVATIONS`, `MISSING_REQUIRED`, `INELIGIBLE_REQUIRED`, `ENTITY_MISMATCH`, `ACCESSION_CIK_MISMATCH`, `PERIOD_MISMATCH`, `MIXED_ANNUAL_QUARTERLY`, `INSTANT_MISALIGNED`, `UNIT_MISMATCH`, `CROSS_ACCESSION`, `SNAPSHOT_ERROR`. |

**Exact semantics recommended for RDC-2/3:**
```
status =
  REFUSED     if any layer refused / policy violation / error / empty
  PARTIAL     elif any required fact is missing or not qualified
  INCOHERENT  elif required facts all qualified but entity/period incoherent
  QUALIFIED   else (complete + entity-coherent + period-coherent)
```
`coherence` is computed over the qualified required facts and reported even when status is
`PARTIAL` (diagnostic only). `MISSING_EVIDENCE` is **not** a top-level status; it is a
per-fact state that maps to `PARTIAL` (with `missing` populated). This removes the enum/
precedence inconsistency.

---

## 4. Entity coherence assessment

| Check | Finding | Verdict |
|---|---|---|
| CIK authority | CIK is the SEC registrant; correct authority for consolidated statements. | ✅ |
| CIK normalization | M2 accepts **1..10 digits** (`_is_cik`), not a forced 10-digit form; `_normalise_cik` exists. The composer must normalize to 10-digit zero-padded before comparison. | ⚠ RDC-4 |
| Accession→CIK binding | M2 validates accession format `NNNNNNNNNN-NN-NNNNNN`; the leading 10 digits are the filer CIK. Comparing `accession[:10]` to the normalized CIK is valid. | ✅ (with RDC-4) |
| Consolidated vs subsidiary | Different CIK ⇒ refused; parent/subsidiary mixing cannot pass. | ✅ |
| Cross-CIK refusal | Required and reproduced as currently missing. | ✅ (design) |
| Identity propagation M1–M4 | M1 `EvidenceRecord`/`SecOutcome` carry CIK; M2 `SecProvenance.cik`; M4 verdict carries `cik` (verified). The composer can read it from the verdict. | ✅ |
| Exceptions | Co-registrant/guarantor, successor/predecessor, multi-class share structures are named and deferred. | ✅ (deferred) |

**Assessment:** the Phase 1 entity contract is precise enough **provided** RDC-4 (explicit
normalization) is added. No exception implementation is required in Phase 1; exceptions
remain explicitly unsupported (refused).

---

## 5. Period coherence assessment

| Dimension | Source available | Finding | Verdict |
|---|---|---|---|
| Annual vs quarterly | M2/M4 `fiscal_year`, `fiscal_period` | Comparable; must not be silently mixed. | ✅ lock: same `fiscal_year`+`fiscal_period`, else `MIXED_ANNUAL_QUARTERLY`. |
| Duration vs instant | M3 `ConceptDefinition.period_type` | **Not on the M4 verdict**; must be read from the M3 mapping's `source_definition` (deep-frozen dict). The composer must accept mappings. | ⚠ RDC-5 |
| Shares outstanding | `dei` concept, instant | Must be an instant fact; default alignment to the duration `period_end` with tolerance 0 unless an explicit policy says otherwise. | ⚠ RDC-6 |
| Fiscal period identity | `fiscal_year`/`fiscal_period`/`frame` | Comparable; `frame` optional. | ✅ |
| Restatement | M2/M4 same-key conflict | Refuse on conflict; "latest admissible wins" is Phase 2. | ✅ lock (refuse) |
| Availability vs cutoff | M4 `availability_utc`/`filed` | PIT uses availability, never `period_end`. | ✅ |
| TTM | none | Out of scope; must be **explicitly unsupported** (no heuristic). | ✅ lock (unsupported) |

**Assessment:** period coherence can be locked now **except** the period-type source
(RDC-5) and the shares tolerance (RDC-6). Both are precise, small additions. No
undocumented heuristic is permitted: if `period_type` is unavailable, the snapshot must
refuse (`PERIOD_TYPE_UNPROVEN`) rather than guess.

---

## 6. M4 identity correction assessment

Planned: bind `ident.source_sha256 == prov.source_sha256` in `_bind_mapping_identity`
(mismatch → `CONCEPT_MAPPING_IDENTITY_MISMATCH`).

| Check | Finding | Verdict |
|---|---|---|
| Attached to the actual observation | `_bind_mapping_identity(mapping_decision, prov, evidence)` receives the observation's `SecProvenance`; `prov.source_sha256` is the observation digest. | ✅ |
| Cannot be bypassed via an alternative public API | Both `resolve_cutoff_eligibility` and `resolve_cutoff_snapshot` funnel through `_bind_mapping_identity` **when a mapping is required**. But both default `require_concept_mapping=False`, and A04's context is caller-settable `False` → a "no mapping" bypass remains. | ⚠ requires RDC-1 (force `True` for required facts) |
| Preserves valid existing fixtures | Verified: M4/A04 fixtures use the **same** `source_sha256` for identity and observation; the `PROV_SHA2` provenance tests pass **no mapping**, so the new bind does not fire. Binding `source_evidence_id` would break fixtures (`"e"` vs `"sec:cf:…"`), which is why it is deferred. | ✅ for `source_sha256` |
| Explicit machine-readable refusal | `PitCutoffReasonCode.CONCEPT_MAPPING_IDENTITY_MISMATCH` exists. | ✅ |
| CIK/accession/unit placement | M4's identity binding is concept-level; it does not carry accession/unit. CIK + accession belong in the **M5 composition boundary**; unit can be checked in M5 (and optionally M4 as defense-in-depth if the mapping's target unit is compared to `prov.unit`). | ✅ M5 owns CIK/accession/unit |

**Assessment:** the `source_sha256` bind is correct, minimal, and fixture-compatible. It
must be paired with forcing `require_concept_mapping=True` for required facts, otherwise the
"no mapping" path remains a bypass. Do **not** bind `source_evidence_id` until Q4a is decided.

---

## 7. Phase 1 implementation plan (dependency-ordered)

Test-first, fail-closed, mutation-backed. No new parallel evidence model; reuse M2/M3/M4/A04
types.

1. **Freeze contract types (no logic).** `SnapshotStatus` (REFUSED/PARTIAL/INCOHERENT/
   QUALIFIED only), `CoherenceKind`, `SnapshotReasonCode` (closed enum), `CompositionPolicy`,
   `EntityPolicy` (normalization + accession rule), `PeriodPolicy` (annual/quarterly,
   shares tolerance, restatement=refuse, TTM=unsupported). *Depends on RDC-2/3/6/7.*
2. **M4 `source_sha256` bind.** Add the equality check in `_bind_mapping_identity`; unit
   tests: mismatch → REFUSED, equal → unchanged, no-mapping path unaffected. *Depends on
   Step 1 only for reason-code naming; isolated from the composer.*
3. **Composer skeleton + completeness.** `compose_snapshot()` delegates per-fact to M4 with
   `require_concept_mapping=True`; computes completeness; empty ⇒ `REFUSED/NO_OBSERVATIONS`;
   invalid cutoff ⇒ `REFUSED`. *Depends on Step 1.*
4. **Entity coherence.** Normalize CIK to 10 digits; compare all required facts; verify
   `accession[:10] == normalized_cik`; cross-CIK ⇒ `REFUSED/ENTITY_MISMATCH`. *Depends on
   Step 3 + RDC-4.*
5. **Period coherence.** Read `period_type` from the M3 mapping's `source_definition`;
   compare `fiscal_year`/`fiscal_period`; enforce annual/quarterly policy; align shares
   instant; missing period type ⇒ `REFUSED/PERIOD_TYPE_UNPROVEN`. *Depends on Step 3 +
   RDC-5/6.*
6. **Aggregate precedence + missing/failed/optional.** Implement the exact semantics in §3;
   never `QUALIFIED` with any required fact unqualified; preserve `missing` and `failed`.
   *Depends on Steps 3–5.*
7. **Snapshot fingerprint.** Commit to facts + mappings + cutoff + policy + entity + period
   + reason codes; stable across input ordering and `PYTHONHASHSEED`. *Depends on Step 6.*
8. **Consumer gate.** `require_qualified()` / `assert_qualified()`; expose qualified facts
   only under `QUALIFIED`; make A04 delegate or be documented non-qualifying. *Depends on
   Step 7 + RDC-1.*
9. **Adversarial P0/P1 tests.** The §14 P0-1a…P0-7 and P1-1…P1-5 suites, against the real
   APIs. *Depends on Steps 2–8.*
10. **Mutation tests.** MT-1…MT-12 (coherence bypass, policy bypass, partial→qualified,
    fingerprint omission, M4 bypass, duck-type, order dependence, acceptance substitution,
    look-ahead, unit bypass, entity bypass). Each must be killed; restore byte-identically.
11. **Regression.** `pytest tests/audit` (1415 baseline) and full suite; disclose the
    pre-existing failures honestly; golden zero-drift (docs-only + new module; no valuation
    change).

**Avoid unnecessary abstractions:** do not introduce a second evidence/identity model, do
not re-wrap M2/M3/M4 dataclasses, do not add a new "snapshot" type parallel to A02. The
composer is a thin, pure aggregation over existing verdicts.

---

## 8. Remaining ambiguities (must be resolved before/within the steps above)

1. **Q4a `source_evidence_id` scope** — observation- vs definition-scoped; if observation-
   scoped, bind it and update fixtures; otherwise keep it unbound and rely on CIK/accession.
2. **Q2a legitimate exceptions** — co-registrant/guarantor, successor/predecessor,
   multi-class shares. Phase 1: unsupported (refused), documented.
3. **Q3a shares instant tolerance** — default 0 (exact `period_end`) unless an explicit
   policy is supplied.
4. **Q3b annual/quarterly/TTM** — `period_policy` enum; TTM explicitly unsupported.
5. **Q3c restatement** — Phase 1 refuse-on-conflict; "latest admissible wins" Phase 2.
6. **Concept identities** — EBIT (`OperatingIncomeLoss` vs derived; banks excluded), shares
   (`dei:EntityCommonStockSharesOutstanding`), FCF source concepts/arithmetic.
7. **`MISSING_EVIDENCE` semantics** — per-fact state, not a top-level snapshot status (RDC-2).
8. **Consumer gate shape** — function vs method vs token; must be enforceable, not advisory.

None of these is implemented or assumed in Phase 0.

---

## 9. Explicit acceptance criteria for Phase 1

Phase 1 is acceptable only if all hold:

1. `compose_snapshot()` is the **only** producer of `QUALIFIED`; a consumer gate exists and
   is enforced (RDC-1).
2. A snapshot with any required fact missing/unqualified is **never** `QUALIFIED`
   (status `PARTIAL`/`REFUSED`).
3. Cross-CIK composition fails closed (`ENTITY_MISMATCH`), with normalized CIK and
   accession-prefix checks (RDC-4).
4. Period coherence uses `period_type` from the M3 mapping; missing type ⇒ refuse, never
   guess (RDC-5); annual/quarterly mixing refused; shares instant aligned (RDC-6).
5. `missing` and `failed` are distinct and preserved; optional facts never block
   `QUALIFIED` (RDC-3).
6. Reason codes are a closed, machine-readable enum (RDC-7).
7. M4 `source_sha256` bind is present, fixture-compatible, and cannot be bypassed by the
   `require_concept_mapping=False` path for required facts (RDC-1 + §6).
8. Snapshot fingerprint commits to facts+mappings+cutoff+policy+entity+period and is stable
   across ordering and `PYTHONHASHSEED`.
9. All P0/P1 tests call real public APIs and assert exact statuses/codes; all M5 mutation
   targets are killed with byte-identical restore.
10. `pytest tests/audit` remains green (≥1415) and the full-suite pre-existing failures are
    disclosed, not hidden. No valuation/WACC/DCF/SOLVED/Telegram/backtesting change.

---

## 10. Verdict

**ACCEPT WITH REQUIRED DESIGN CHANGES.**

Revision 1 is faithful and complete on the Role B findings: PR #9 is correctly documented
as absent from `origin/main`; GAP-M5-1/2/3 are correctly HIGH; the three defects are
re-confirmed live (mapping `source_sha256` mismatch → `ELIGIBLE`; cross-CIK → `ELIGIBLE`;
partial → aggregate `ELIGIBLE` with `eligible_facts()` returning a subset); no production or
test change was introduced; unrelated files are preserved; SHAs and working-tree claims are
accurate; Q1–Q5 are locked; the aggregate contract and P0/P1 tests are specified.

The contract is **directionally safe and ready for Phase 1 once the following required
design changes are recorded** (documentation-level, before implementation):

- **RDC-1 (HIGH):** define and enforce consumer authorization; `compose_snapshot()` the only
  `QUALIFIED` producer; force `require_concept_mapping=True` for required facts; document
  M4 `resolve_cutoff_snapshot`/`eligible_facts()` as non-qualifying.
- **RDC-2:** reconcile `MISSING_EVIDENCE` with the aggregate precedence; define the
  PARTIAL+incoherent case (status `PARTIAL`, coherence diagnostic).
- **RDC-3:** distinct `missing` vs `failed`; explicit optional-fact handling.
- **RDC-4:** CIK normalization (10-digit) + accession-prefix comparison.
- **RDC-5:** `period_type` sourced from the M3 mapping; refuse when unproven.
- **RDC-6:** shares instant alignment policy (default exact) + annual/quarterly policy enum.
- **RDC-7:** closed `SnapshotReasonCode` enum.

No blocker prevents Phase 1 after these design changes; none of them requires altering M4's
existing fail-closed behaviour. Do **not** start Phase 1 implementation until the design
changes are recorded and this review is acknowledged.

*End of Role B final design review. Read-only; no source/test/Phase 0/main/history change;
no commit, no push.*
