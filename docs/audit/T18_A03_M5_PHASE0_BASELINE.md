# T18-A03-M5 — PHASE 0 BASELINE (REVISION 1)

Status: **PHASE 0 REVISION 1 — ROLE A (M5 TEST ARCHITECT), INCORPORATING ROLE B FINDINGS**
Task: T18-A03-M5 — End-to-End Historical Evidence Qualification & PIT Snapshot Integration
Phase: **Phase 0 only** (baseline, scope lock, test design). No production code and no
existing test was modified. This document and `T18_A03_M5_TEST_SPEC.md` were added in
Revision 0 and revised in Revision 1; `T18_A03_M5_PHASE0_REVISION1.md` records the change
set. Independent Role B audit: `T18_A03_M5_ROLE_B_REVIEW.md` (verdict **ACCEPT WITH
REQUIRED CHANGES**).

> **Revision 1 note.** This revision incorporates the independent Role B audit. The three
> mandatory gaps (GAP-M5-1/2/3) were **independently reproduced by Role B** and are
> reclassified below; PR #9 is recorded; partial-snapshot aggregate `ELIGIBLE` and the
> `eligible_facts()` subset behaviour are documented. See §1.3, §6.1, §7, §11.

Governing principle (unchanged): **宁可少一个 SOLVED，也不能多一个错误的 SOLVED.**

---

## 1. Repository and branch baseline

All commands were run in the repository root. SHAs were re-derived at audit time; no
historical SHA from a previous report was assumed current.

| Item | Value |
|---|---|
| Repository | `github.com/felixwongyh/telegram-stock-valuation-engine` |
| Clone type | **shallow** (`git rev-parse --is-shallow-repository` → `true`) |
| Branch at start | `agent/reverse-dcf-stress-test` @ `b67289de2ddc83909c3ad341addd8081e07f17d3` |
| Working tree at start | **clean** (`git status --porcelain` empty) |
| `origin` | `https://github.com/felixwongyh/telegram-stock-valuation-engine.git` |
| `origin/main` (fetched) | **`38cf7abfc9e2b7f00ea4d4de5761b079e3762a25`** |
| Local `main` (stale) | `730702d772c56c3ec1150dce4a79f58e9afcb76d` |
| `origin/agent/reverse-dcf-stress-test` | `b67289de2ddc83909c3ad341addd8081e07f17d3` |
| M4 branch ancestor of main? | **YES** — `git merge-base --is-ancestor b67289d origin/main` succeeds; merge-base = `b67289d` |
| **Phase 0 branch** | **`agent/t18-a03-m5-phase0`** created from `origin/main` @ `38cf7ab` |
| Branch conflict | None — no local/remote branch named `agent/t18-a03-m5-phase0` existed |

`git fetch origin --prune` advanced `origin/main` from `730702d` → `38cf7ab`
(`730702d..38cf7ab  main -> origin/main`). Local `main` was **not** moved or modified.

### 1.1 Branch-placement decision (explicit)

The task says "create or use a dedicated branch `agent/t18-a03-m5-phase0`". The Phase 0
branch was created from **`origin/main` (`38cf7ab`)**, not from the previous active branch
(`b67289d`), for a verified reason:

* The four mandated audit files
  (`test_t18_a04_valuation_qualification.py`, `test_t18_a07_residual_consumer_enforcement.py`,
  `test_t18_a08_cutoff_consistency.py`, `test_t18_a09_benchmark_cutoff.py`) **do not exist**
  on `b67289d` (verified with `git cat-file -e HEAD:<path>` → absent) and **do exist** on
  `origin/main` (`38cf7ab` → present).
* `b67289d` is already **merged into** `origin/main`, so basing M5 on it would omit the
  M4 remediation and the A04–A13 integration that M5 must build upon.

`git diff --stat origin/main` on the new branch is empty: the Phase 0 branch is identical to
`origin/main` until the two audit documents are added.

### 1.2 Commits of record (from `git log origin/main`)

Post-merge / remediation history relevant to M5 (newest first):

```
38cf7ab Merge pull request #8 from felixwongyh/agent/t18-a03-m4-remediation
06989aa T18-A13: full-field evidence-state preservation & public-boundary hardening
7215cc6 T18-A08: thread one valuation cutoff through every consumer
6e9444e T18-A07: residual market-data consumer enforcement & cross-model integrity
98149e8 T18-A06: market-data temporal integrity & display enforcement
b81e64e T18-A05: universal price-basis qualification gate + explicit evidence marker
d4400e5 T18-A04: integrate M1-M4 evidence qualification into reverse DCF
784bcfc docs(m3): record M3 VERIFIED (Role B + Role C PASSED); close M5 entry gate
9394e91 test(m3): add regression test for duck-typed MappingEvidence.source_identity
f20e697 fix(m4): REM-M4-G-FIX2 UTC-only boundary durability + verified status
afc9636 fix(m4): exact-type trust boundary, floor fail-closed, deterministic duplicates, iteration/eligible_facts safety
309a041 test(m4): regression tests for REM-M4-A-E (groups S/T/U/V/W)
...
4aa3e07 Merge pull request #7 from felixwongyh/agent/reverse-dcf-stress-test
58e8e12 Merge pull request #6 from felixwongyh/post-merge-audit
b67289d T18-A03-M4-FIX4-FIX2-FIX1-FIX1 docs: rejection-code completeness
```

**Important baseline fact:** M4 on `origin/main` already includes the remediation that a
prior independent M4 audit flagged — `afc9636` adds the exact-type trust boundary
(`_is_genuine_observation` uses `type(obj) is FilingFactObservation and type(prov) is
SecProvenance`), iteration/`eligible_facts` safety, deterministic duplicates, and
`f20e697` adds UTC-only cutoff normalisation (`_to_utc_for`, `_is_canonical_utc`). M5
therefore builds on a **remediated** M4, not the `b67289d` snapshot.

### 1.3 PR #9 — merged, but its fix is ABSENT from `origin/main` (Role B finding B-0)

Role B independently inspected PR #9 via the GitHub API and by fetching `pull/9/head`.

| Field | Value |
|---|---|
| Title | `fix(benchmark): T18-A13-FIX1 fail-closed hostile price_timestamp serialization (F-R1-2)` |
| State | merged |
| Base | `agent/t18-a03-m4-remediation` @ `06989aa` — **not `main`** |
| Head | `agent/t18-a13-fix1-hostile-price-timestamp` @ `d9c47c49566b537370c8f317d8107344a7d18272` |
| Merge commit | `2ce73b173375866cedef4b0b75456361c3dce5f3` |
| In `origin/main`? | **NO** — head and merge commit are not ancestors of `38cf7ab`; the added test `tests/audit/test_t18_a13_fix1_collector_hostile_timestamp.py` is absent |
| Files | `benchmark/collector.py` (+58/−9), the new audit test |

**Impact.** PR #9 is the benchmark-collector price-basis serialization layer (T18-A13-FIX1),
orthogonal to the M1–M4 SEC evidence chain, so it does not affect the M5 gap reproductions.
However, `origin/main` (`38cf7ab`) is **not** the full integration tip: a merged remediation
commit exists that `main` does not contain. **`main` must not be described as containing
PR #9.** M5 Phase 1 must decide whether to rebase onto PR #9 once it lands on `main`; it is
not cherry-picked in Phase 0.

---

## 2. M1–M4 implementation inventory (actual source)

### 2.1 M1 — Raw SEC evidence acquisition & durable store

| Field | Content |
|---|---|
| Module | `data/sec_edgar_client.py` (657 lines) |
| Public API | `SecEdgarClient` (`fetch_submissions`, `fetch_companyconcept`, `fetch_companyfacts`, `normalize_cik`), `SecRawEvidenceStore` (`put`, `get_bytes`, `records`, `divergences`), `SecOutcome`, `EvidenceRecord`, `SecFetchStatus`, `EvidenceIntegrityError`, `fetch_and_store`, `TEST_USER_AGENT` |
| Input contract | CIK `1..10` digits (`_CIK_RE`); taxonomy/tag identifiers `^[A-Za-z][A-Za-z0-9_-]{0,127}$` (`_NAME_RE`, path-traversal rejected); a User-Agent with a genuine non-placeholder contact (else construction fails closed); for offline tests an injected HTTP client + `TEST_USER_AGENT` + `allow_test_user_agent=True`; `SecOutcome.body` bytes + declared `sha256` |
| Output contract | `SecOutcome` (status enum, **never raises**; verbatim body preserved even on 4xx/5xx; `sha256`; `retrieved_at`; `http_status`; `attempts`); `SecRawEvidenceStore.put` writes content-addressed `raw/<sha256>.bin` **write-once** and appends to `manifest.jsonl`; `EvidenceIntegrityError` if declared digest ≠ bytes (nothing written); `divergences()` detects a URL that returned two bodies |
| Existing adversarial coverage | `tests/audit/test_t18_a03_m1_sec_fetcher.py` (45 tests) + `test_t18_a03_m1_sec_fetcher_mutations.py` (11) |
| Known gaps for M5 | No single test feeds M1 **stored bytes** into M2 `extract_facts` and onward. M1 produces bytes/`SecOutcome`; M2 expects a parsed `companyfacts` mapping plus `source_evidence_id`/`source_sha256` strings. The **M1→M2 digest linkage** (provenance `source_sha256` must equal the M1 artifact digest) is not asserted end-to-end. |

### 2.2 M2 — Filing fact extraction & admissibility

| Field | Content |
|---|---|
| Module | `data/filing_facts.py` (1176 lines) |
| Public API | `extract_facts(payload, *, source_evidence_id, source_sha256, expected_cik=None, policy=...) -> FilingFactExtraction`; `resolve_observations(...)`; `check_eligibility(observation, cutoff) -> EligibilityResult`; `eligible_observations(...)`; `availability_for(filed, *, policy=...)`; `classify_form(form) -> AmendmentRole`; dataclasses `SecProvenance`, `FilingFactObservation`, `FilingFactExtraction`, `FilingFactRefusal`, `EligibilityResult`, `EligibleFact`, `FilingFactIssue`; enums `FilingFactReasonCode`, `AmendmentRole`, `FilingAvailabilityPolicy` |
| Input contract | SEC `companyfacts` JSON shape (`{"cik":…, "facts": {taxonomy: {tag: {"units": {unit: [ {accn,fy,fp,form,filed,start,end,val,frame}, … ]}}}}}`); `source_evidence_id` + `source_sha256` (from M1); optional `expected_cik` must match payload `cik` |
| Output contract | `FilingFactExtraction` with **only admissible** `observations` plus **every** `refusals` entry (never a silent shorter list). `FilingFactObservation` carries `SecProvenance` (cik/accession/form/filed/period_end/concept/unit/source_evidence_id/source_sha256/taxonomy/period_start/…), `value`, `availability`, `availability_policy`; `issues()` is the single authoritative validator; `check_eligibility` is fail-closed (naive/missing cutoff refused; forged early availability refused; `availability <= cutoff`). `availability_for` is the conservative floor (end of filing day, US/Eastern), returns `None` if tz db unavailable |
| Existing adversarial coverage | `test_t18_a03_m2_filing_facts.py` (71) + `test_t18_a03_m2_filing_facts_mutations.py` (14); plus `test_t18_a02_pit_contracts.py` (43) / `_mutations` (13) / `_r1_remediation` (40) / `_reason_code_coverage` (4) cover the adjacent PIT contract |
| Known gaps for M5 | `source_sha256` is a carried string; no test binds it to the M1 artifact. No period-**type** field on `SecProvenance` (period_type is inferred by M3). No cross-fact (multi-concept) coherence concept at M2. |

### 2.3 M3 — SEC concept identity resolution

| Field | Content |
|---|---|
| Module | `data/sec_concept_resolver.py` (2208 lines) |
| Public API | `resolve_concept(evidence: MappingEvidence) -> MappingDecision`; `concept_identity_from_observation(observation, *, taxonomy, namespace, is_extension=False, taxonomy_version=None, prefix_bindings=None) -> (ConceptIdentity|None, codes)`; dataclasses `ConceptIdentity`, `ConceptDefinition`, `MappingRule`, `MappingEvidence`, `MappingDecision`; enums `MappingStatus`, `PeriodType`, `FieldStatus`, `ConceptReasonCode` |
| Input contract | `MappingEvidence` = source `ConceptIdentity` + `ConceptDefinition` + target candidate definitions + licensed `MappingRule`s + label hints. `concept_identity_from_observation` requires a **genuine** M2 `FilingFactObservation`/`SecProvenance` (exact runtime types; no duck typing) and a caller-supplied `taxonomy` + `namespace` (+ `taxonomy_version` / `prefix_bindings` for prefix QNames) |
| Output contract | `MappingDecision` with `status ∈ {EXACT, ACCEPTED, AMBIGUOUS, REFUSED}`; **only EXACT/ACCEPTED are usable** (`accepted` property). Deep-frozen nested evidence; `binding_evidence()`; stable `reason_codes`; deterministic `as_dict()`/fingerprint; AMBIGUOUS retains **all** licensed candidates |
| Existing adversarial coverage | `test_t18_a03_m3_concept_resolver.py` (44) + FIX1–FIX7 integrity suites (52+40+35+32+18+23+23 = 223) + matching mutation suites (9+8+11+7+4+3+5+4 = 51) |
| Known gaps for M5 | The bridge `concept_identity_from_observation` needs caller-supplied namespace/taxonomy_version/prefix bindings; **no single end-to-end test** goes M2 observation → `concept_identity_from_observation` → `resolve_concept` → M4. A04 constructs `ConceptIdentity`/`ConceptDefinition` directly. Mapping **reuse across observations** that share a concept (same local name, different accession/entity) is not exercised at the M5 level. |

### 2.4 M4 — Point-in-time cutoff eligibility

| Field | Content |
|---|---|
| Module | `data/pit_cutoff_resolver.py` (1880 lines) |
| Public API | `resolve_cutoff_eligibility(observation, cutoff, *, m2_eligibility=None, mapping_decision=None, policy=…, require_concept_mapping=False) -> PitObservationVerdict`; `resolve_cutoff_snapshot(observations, cutoff, *, m2_eligibility=None, mapping_decisions=None, policy=…, require_concept_mapping=False) -> PitCutoffSnapshot`; dataclasses `PitObservationVerdict`, `PitCutoffDecision`, `PitCutoffSnapshot`; enums `CutoffStatus`, `PitCutoffReasonCode` |
| Input contract | A **genuine** M2 observation (on main: exact type `FilingFactObservation` + exact `SecProvenance`); optional genuine `EligibilityResult` / `MappingDecision`; a **canonical UTC** cutoff (`_is_canonical_utc`; naive/non-UTC/string/subclass refused via `_to_utc_for`); `FilingAvailabilityPolicy` |
| Output contract | `PitObservationVerdict` (`ELIGIBLE` / `INELIGIBLE` / `REFUSED`, reason codes, `value`, `availability_utc`, mapping identity/authorization evidence, `checks`, `as_dict`, fingerprint). `PitCutoffSnapshot` aggregates: empty→`NO_OBSERVATIONS`; invalid cutoff→`CUTOFF_INVALID` with keyed verdicts preserved; per-`(concept,unit,period_end)` deterministic conflict resolution; unkeyed verdicts surfaced as REFUSED decisions; aggregate precedence `CUTOFF_INVALID > REFUSED > ELIGIBLE > INELIGIBLE` |
| Existing adversarial coverage | `test_t18_a03_m4_cutoff_integrity.py` (265) + `test_t18_a03_m4_cutoff_mutations.py` (23). Post-merge remediation covered by `309a041` (groups S/T/U/V/W) and `f20e697` (UTC-only) |
| Known gaps for M5 | M4 resolves a **homogeneous** observation set grouped by concept/unit/period; it does **not** compose Revenue + EBIT + FCF + Shares into a *coherent financial snapshot*, does not enforce cross-concept period alignment, annual/quarterly mixing, or an explicit cross-accession composition policy. M4 judges each fact against the cutoff independently — by design. |

### 2.5 Adjacent contract layer (A02) — `data/pit_contracts.py`

`PitObservation`, `PitValidation`, `PitValuationSnapshot`, `PitVintageRef`,
`IdentityBinding`, `check_identity_binding`, `resolve_observations`, `canonical_hash`,
`PitReasonCode`, `RestatementStatus`, `PriceBasis`, `DataQualityStatus`. This is the
A02 PIT snapshot contract (a *snapshot of valuation vintage*, not the M5 multi-fact SEC
evidence snapshot). M5 must not conflate the two; they are distinct "snapshot" concepts.

---

## 3. Integration layer inventory (A04–A13)

| ID | Module | Public API (verified) | Role |
|---|---|---|---|
| A04 | `analysis/valuation_qualification.py` (560) | `QualificationStatus`, `InputQualification`, `QualifiedInputs`, `ValuationEvidenceContext`, `qualify_fact`, `qualify_derived_fcf`, `qualify_valuation_inputs` | The M1–M4 → valuation join. `qualify_fact` re-runs M2 (`observation.issues()`, `check_eligibility`), M3 (`mapping_decision.accepted`, `_mapping_binds_to_observation`), M4 (`resolve_cutoff_eligibility`). `qualify_valuation_inputs` requires `revenue`, `shares_outstanding`, derived `free_cash_flow`. `price` is out of evidence scope. |
| A04 | `models/reverse_dcf.py` | `ReverseDCFModel.calculate(..., qualification_context=…)`, `_qualification_gate` | Opt-in fail-closed gate; binds qualified values to `ttm.revenue`/`ttm.shares_outstanding`/FCF components; mismatch → `DATA_QUALITY_ERROR`; unqualified → `INSUFFICIENT_DATA`. |
| A05 | `analysis/price_basis_qualification.py` (555) | `PriceBasisStatus`, `PriceBasisReason`, `PriceBasisAssessment`, `assess_price_basis`, `OutputQualification`, `output_qualification`, `output_qualification_now`, `qualification_marker`, `canonical_utc_cutoff`, `live_valuation_cutoff`, `resolve_valuation_cutoff`, `CutoffError` | Market **price-basis** temporal gate (price timestamp / share-count date vs cutoff). Distinct from SEC evidence qualification. |
| A05/A06 | `models/base.py` | `price_basis_gate(data, *, valuation_cutoff=None)` | Single source of the price-basis temporal decision for `ValuationModel.run` and scenario/sensitivity. |
| A07 | `analysis/model_agreement.py`, `simulation/monte_carlo.py`, `reporting/*` | consume `OutputQualification` | Residual consumer enforcement: BLOCKED withholds price comparisons/implied numbers; UNVERIFIABLE flags but keeps the card. |
| A08 | `analysis/scenario.py`, `analysis/sensitivity.py`, `simulation/monte_carlo.py` | `valuation_cutoff` threading | One canonical cutoff captured once and threaded through every consumer; historical replay deterministic. |
| A09 | `data/providers.py` | `YahooFinanceProvider`, `resolve_snapshot_id()` | Pinned snapshot id (`UVE_SNAPSHOT_ID`, `YYYYMMDD`; malformed raises) and benchmark cutoff replay. |
| A11 | price-basis gate + consumers | hostile tz/datetime fail-closed | Hostile timezone/datetime objects cannot escape; untrusted evidence blocks. |
| A13 | dashboard/collector/report | full-field evidence-state preservation | Every price-relative field carries the evidence marker; hostile market fails closed. |

Related but distinct trust model: `analysis/verified_fact.py` (`VerifiedSegmentFact`,
`SecVerifiedFactSource`, `SecVerifiedFactVerifier`, `FailClosedVerifier`,
`build_production_verifier`) is the **SOTP segment** verified-fact contract ("the number
SOTP multiplies must be the number the filing states", re-derived at gate time). It is a
precedent for M5's "evidence travels as a claim to be re-checked", but it is segment/SOTP
specific, not the companyfacts M1–M4 chain.

---

## 4. Existing test inventory (T18)

Counts are `def test` / `def test_*` occurrences (parametrisation expands the executed
count; the **executed** audit total is 1415 — see §6).

| File | Tests | Target |
|---|---|---|
| `test_t18_a02_pit_contracts.py` | 43 | A02 PIT contracts |
| `test_t18_a02_pit_contract_mutations.py` | 13 | A02 mutations |
| `test_t18_a02_r1_remediation.py` | 40 | A02 remediation |
| `test_t18_a02_reason_code_coverage.py` | 4 | A02 codes |
| `test_t18_a03_m1_sec_fetcher.py` | 45 | M1 |
| `test_t18_a03_m1_sec_fetcher_mutations.py` | 11 | M1 mutations |
| `test_t18_a03_m2_filing_facts.py` | 71 | M2 |
| `test_t18_a03_m2_filing_facts_mutations.py` | 14 | M2 mutations |
| `test_t18_a03_m3_concept_resolver.py` | 44 | M3 |
| `test_t18_a03_m3_concept_resolver_mutations.py` | 9 | M3 mutations |
| `test_t18_a03_m3_fix1_integrity.py` / `_mutations.py` | 52 / 8 | M3 FIX1 |
| `test_t18_a03_m3_fix2_integrity.py` / `_mutations.py` | 40 / 11 | M3 FIX2 |
| `test_t18_a03_m3_fix3_integrity.py` / `_mutations.py` | 35 / 7 | M3 FIX3 |
| `test_t18_a03_m3_fix4_integrity.py` / `_mutations.py` | 32 / 4 | M3 FIX4 |
| `test_t18_a03_m3_fix5_integrity.py` / `_mutations.py` | 18 / 3 | M3 FIX5 |
| `test_t18_a03_m3_fix6_integrity.py` / `_mutations.py` | 23 / 5 | M3 FIX6 |
| `test_t18_a03_m3_fix7_integrity.py` / `_mutations.py` | 23 / 4 | M3 FIX7 |
| `test_t18_a03_m4_cutoff_integrity.py` | 265 | M4 |
| `test_t18_a03_m4_cutoff_mutations.py` | 23 | M4 mutations |
| `test_t18_a04_valuation_qualification.py` | 49 | A04 integration |
| `test_t18_a05_price_basis.py` | 20 | A05 |
| `test_t18_a06_market_data_integrity.py` | 33 | A06 |
| `test_t18_a07_residual_consumer_enforcement.py` | 24 | A07 |
| `test_t18_a08_cutoff_consistency.py` | 31 | A08 |
| `test_t18_a09_benchmark_cutoff.py` | 2 | A09 |
| `test_t18_a09_evidence_timestamp_integrity.py` | 7 | A09 |
| `test_t18_a11_hostile_timezone_fail_closed.py` | 32 | A11 |
| `test_t18_a13_boundary_hardening.py` | 7 | A13 |
| `test_t18_a13_full_field_qualification.py` | 9 | A13 |

Audit documents present: `T18_A01`, `T18_A02`, `T18_A03_M1/M2/M3/M4`, `T18_A07`.
**No** `T18_A04`, `T18_A05`, `T18_A06`, `T18_A08`, `T18_A09`, `T18_A13` audit documents
exist (only their tests). M5 Phase 0 does not create them.

---

## 5. Existing coverage matrix (M5 objectives A–F)

Classification: **AC** = ALREADY COVERED, **PC** = PARTIALLY COVERED, **NC** = NOT
COVERED. Citations are existing tests (verified to exist). No proposed test is listed as
covered.

| M5 area | Requirement | Class | Existing evidence |
|---|---|---|---|
| A | Every qualified fact traceable to M1 evidence | **PC** | A04 `test_valid_context_is_qualified`, `test_qualified_value_equals_observation_value` (lineage includes cik/accession/concept/filed); M1/M2 provenance tests. **No** test runs M1 bytes → M2 → M3 → M4 → snapshot. |
| A | Accession identity preserved | **PC** | M2 `test_extracts_full_provenance`; A04 lineage. No cross-layer reuse test. |
| A | Entity (CIK) identity preserved | **PC** | M2 `test_expected_cik_mismatch_refused`; A04 lineage `cik=`. |
| A | Concept mapping linked to correct observation | **AC** | A04 `test_mapping_for_wrong_concept_rejected`; M4 `test_i_contradictory_concept_refused`, `test_i_shared_accession_different_concepts_cannot_reuse_one_mapping`. |
| A | Period / period_type consistency | **PC** | M2 period_end/filed tests; M3 `PeriodType`; **no** cross-fact period coherence. |
| A | Units/values not silently transformed | **PC** | M3 unit mismatch; A04 `test_wrong_unit_mapping_rejected`; M4 value finiteness. |
| A | PIT eligibility via correct M4 contract | **AC** | A04 `TestGroupDTemporal`; M4 group A/D. |
| A | Evidence cannot be detached & reused | **NC → CONFIRMED DEFECT (HIGH)** | Different-concept reuse covered (M4 group I). **Role B reproduced (Rev1 §11):** a mapping whose `source_sha256`/`source_evidence_id` belongs to a different observation/entity is accepted as `ELIGIBLE`; same-concept/different-accession/entity reuse is a real behavioural defect, not merely an untested area. |
| B | CIK binding | **PC** | M2 `test_expected_cik_mismatch_refused`; M4 lineage. |
| B | Accession binding | **PC** | M2 accession tests; M4 keyed by accession. |
| B | Taxonomy / namespace binding | **AC** | M4 group K (`test_k_*`); M3 FIX2/FIX7. |
| B | Source/target concept binding | **AC** | M4 group I; A04 `test_mapping_for_wrong_concept_rejected`. |
| B | Unit binding | **AC** | M3 `test_wrong_unit_mapping_rejected` (A04). |
| B | Period start binding | **NC** | `period_start` exists on `SecProvenance` but is not bound in M4/A04. |
| B | Period end / period type binding | **PC** | M4 keys on period_end; period_type in M3 only. |
| B | Filing date binding | **AC** | M2 `test_filing_date_equals_period_end_refused`, `test_filing_date_before_period_end_refused`. |
| B | Acceptance timestamp binding | **NC** | No acceptance-timestamp field exists anywhere in M1–M4; availability is a conservative filing-day floor. |
| B | P0-1 mapping reuse across observations | **NC** | See A "same-concept reuse". |
| C | Evidence filed after cutoff ineligible | **AC** | M4 group A/D; A08 `test_historical_cutoff_rejects_future_observation`; M2 `test_future_filing_relative_to_cutoff_ineligible`. |
| C | Later filings cannot overwrite history | **AC** | M2 `test_later_amendment_does_not_leak_into_earlier_snapshot`; M4 group D. |
| C | System time cannot influence replay | **AC** | A08 `test_replay_same_result_under_two_different_todays`, `test_mc_uses_cutoff_not_execution_clock`. |
| C | Replay deterministic | **AC** | A04 `test_repeated_evaluation_identical`; M4 fingerprint stability. |
| C | Filing date vs acceptance timestamp not interchangeable | **NC** | No acceptance timestamp. |
| C | Post-cutoff facts cannot leak into earlier snapshots | **AC** | M4 group D; M2 amendment tests; A08. |
| D | Revenue / EBIT / FCF / Shares snapshot | **PC** | A04 requires revenue, shares, FCF; **EBIT is not in the A04 required set**. |
| D | Multiple accessions / periods | **PC** | M4 groups by (concept,unit,period_end); no cross-concept composition. |
| D | Annual + quarterly | **NC** | No annual/quarterly mixing model in the evidence chain. |
| D | Comparative facts | **NC** | Not modeled at snapshot level. |
| D | Restated facts | **PC** | M2 `resolve_observations` + M4 conflict codes handle same-key restatements; no period-level policy. |
| D | Duplicate / conflicting / missing observations | **AC** | M2 `test_duplicate_accession_same_value_collapses`, `test_duplicate_accession_conflicting_value_refused`, `test_conflicting_filings_refused`; M4 group E/F. |
| D | Partial qualification not "complete" | **PC** | A04 `test_missing_observation_is_missing_evidence`, `test_context_without_fcf_sources_is_missing`, `QualifiedInputs.ok`. **No** explicit "snapshot is partial/incoherent" representation. |
| D | P0-2 cross-accession contamination | **NC** | No composition policy. |
| D | P0-5 cross-period contamination | **NC** | No period-coherence check. |
| E | Missing M1 source evidence | **PC** | M2 `test_missing_source_evidence_refused`; M1 store tests. No M1→M2 digest-link test. |
| E | Damaged provenance | **AC** | M2 `test_sec_provenance_issues_directly`; M4 `_is_genuine_observation`. |
| E | Invalid M2 extraction | **AC** | M2 `test_payload_not_a_mapping_refused`, `test_payload_missing_facts_refused`, refusals recorded. |
| E | Wrong M3 mapping | **AC** | A04 `test_ambiguous_mapping_rejected`, `test_mapping_for_wrong_concept_rejected`; M4 group H/I. |
| E | Conflicting identity fields | **AC** | M4 group K; M3 FIX2. |
| E | Invalid M4 cutoff | **AC** | M4 group A; A08 `TestCanonicalCutoff`. |
| E | Missing acceptance timestamp | **NC** | Field absent. |
| E | Unsupported period types | **PC** | M3 `PeriodType`; no snapshot-level period-type gate. |
| E | Incompatible units | **AC** | M3 unit mismatch; M4 unit key. |
| E | Partial evidence → not fully qualified | **PC** | A04 `QualifiedInputs.ok`; no snapshot-level completeness verdict. |
| E | Forged/reconstructed evidence objects | **AC** | A04 `test_duck_typed_observation_rejected`, `test_duck_typed_mapping_rejected`; M4 exact-type; A11/A13. |
| F | Input ordering permutations | **AC** | A04 `test_order_independent_derived`; M4 `test_e_input_order_independent`. |
| F | Duplicate inputs | **AC** | M2 duplicate tests; M4 group E. |
| F | Repeated executions | **AC** | A04 `test_repeated_evaluation_identical`; M4 `test_g_repeat_run_stable_fingerprint`. |
| F | Multiple `PYTHONHASHSEED` values | **NC** | No subprocess/hash-seed test. |
| F | Equivalent input representations | **PC** | A04 order-independence; no representation-equivalence sweep. |
| F | Hostile object behaviour | **AC** | A11/A13; M4 group F; A04 `TestGroupCForged`. |
| F | Mutation against production paths | **AC** | A04 `TestMutationKills`; M1–M4 mutation suites. M5-specific mutations **NC**. |

---

## 6. Baseline test execution (recorded at `38cf7ab`)

Environment: Python 3.13.15; installed the pinned `requirements-ci.txt` (pytest 9.2.0).
This is environment setup only; no repository file changed.

| Command | Result |
|---|---|
| `python -m pytest tests/audit -q` | **1415 passed**, 1314 warnings, 30.03 s |
| `python -m pytest -q` (full) | **4090 passed, 25 skipped, 2 failed, 1 error**, 87.18 s |

**Pre-existing failures/errors (NOT caused by Phase 0; disclosed, not fixed):**

1. `tests/test_c_f2_env_isolation.py::test_no_test_module_writes_env_at_import_time`
   — genuine pre-existing violation: `tests/audit/test_t16_adversarial_solved.py:24-25`
   performs module-level `os.environ.setdefault(...)`. Reproduced by running
   `tests/test_c_f2_env_isolation.py` alone (`1 failed, 10 passed`).
2. `tests/test_c_f2_env_isolation.py::test_nested_pins_restore_to_the_outer_value`
   — order-dependent: **passes alone** (`1 passed`), fails in the full suite. Pre-existing
   test-isolation fragility, unrelated to M5.
3. `scripts/test_phase1_refactoring.py::test_share_count`
   — pre-existing collection/setup error (`fixture 'ticker' not found`) in a dev script
   collected by pytest; documented in `AGENT.md`. Not counted as a pass.

The full suite is therefore **not** "zero-error"; the audit-only subset is green
(1415 passed). Phase 0 did not modify any test or source, so these states are exactly
those of `origin/main` (`git diff --stat origin/main` empty before adding docs).

### 6.1 Independent Role B test results (Revision 1)

Role B reran the relevant suites on branch `agent/t18-a03-m5-phase0` @ `d6be0ce`
(no source/test changes):

| Command | Result |
|---|---|
| `python -m pytest tests/audit -q` | **1415 passed** |
| `python -m pytest tests/audit/test_t18_a03_m3_concept_resolver.py tests/audit/test_t18_a03_m4_cutoff_integrity.py tests/audit/test_t18_a04_valuation_qualification.py -q` | **426 passed** |
| `python -m pytest tests/test_c_f2_env_isolation.py -q` | 1 failed, 10 passed — pre-existing (`tests/audit/test_t16_adversarial_solved.py:24-25` module-level `os.environ`) |
| `python -m pytest scripts/test_phase1_refactoring.py -q` | 2 passed, 1 error — pre-existing (`fixture 'ticker' not found`) |

The audit subset is green; the full suite is **not** zero-error (the two pre-existing
items above plus the order-dependent `test_nested_pins_restore_to_the_outer_value`).

---

## 7. Known integration gaps (the reason M5 exists)

These are gaps in **cross-layer integration**, not in the isolated layers (which are
well tested):

1. **No multi-fact snapshot composer.** `qualify_valuation_inputs` qualifies a fixed
   input set (`revenue`, `shares_outstanding`, derived `free_cash_flow`) at one cutoff,
   but does not model a *coherent financial snapshot* of Revenue + EBIT + FCF + Shares.
2. **EBIT is not part of the A04 required set.** M5-D requires EBIT; the current
   `QualificationStatus`/`ValuationEvidenceContext` path has no EBIT input.
3. **No cross-fact period coherence.** Revenue FY2023 + EBIT FY2024 + Shares 2025 are each
   judged PIT-independently; no check that they describe the *same fiscal period*.
4. **No annual/quarterly mixing model.** The evidence chain has no notion of a period
   type per fact at the snapshot level; `PeriodType` exists only in M3.
5. **No explicit cross-accession composition policy.** Combining facts from unrelated
   accessions into one snapshot is neither permitted-by-rule nor refused-by-rule at the
   snapshot level (P0-2).
6. **Restated/comparative facts have no period-level policy.** M2/M4 resolve same-key
   conflicts, but there is no snapshot-level "latest admissible restatement wins within a
   period" contract.
7. **No snapshot-level completeness/partial representation (CONFIRMED DEFECT, HIGH).**
   `QualifiedInputs.ok` is a boolean; a partial snapshot is not explicitly represented as
   *partial* with named missing/incoherent fields. Worse, at the M4 layer
   `resolve_cutoff_snapshot` returns aggregate `ELIGIBLE` when only *one* fact is eligible,
   and `eligible_facts()` then returns that subset while other required facts are
   `INELIGIBLE` (Role B reproduced; Revision 1 §11.3).
8. **No snapshot fingerprint over facts + mappings + cutoff.** Per-verdict and M4 snapshot
   fingerprints exist; a multi-fact evidence-snapshot fingerprint does not.
9. **No M1→M2 digest-link test.** `provenance.source_sha256` is never asserted equal to
   the M1 stored artifact digest in an end-to-end test.
10. **No hash-seed determinism test.** Ordering is covered in-process; `PYTHONHASHSEED`
    variation is not.
11. **Mapping identity evidence is not bound to the observation (CONFIRMED DEFECT, HIGH).**
    M4 `_bind_mapping_identity` checks only source local name + taxonomy; a mapping whose
    `source_sha256`/`source_evidence_id` belongs to a different observation/entity is
    accepted as `ELIGIBLE` (Role B reproduced; Revision 1 §11.1).
12. **No entity (CIK) coherence across facts (CONFIRMED DEFECT, HIGH).** The snapshot group
    key is `(concept, unit, period_end)`; different-concept facts from different CIKs
    compose to aggregate `ELIGIBLE` (Role B reproduced; Revision 1 §11.2).

---

## 8. Limitations and unresolved questions (require a Role B decision)

These are **contract ambiguities / design decisions** (distinct from the confirmed defects in
§7 and §11). **Numbering note:** the **Role B architecture questions Q1–Q5** (Composition /
Entity / Period / M4 identity / A02) are **locked** in Revision 1 — see TEST_SPEC §12 and
`T18_A03_M5_PHASE0_REVISION1.md` §4. They are **different** from the open *concept/period
policy* sub-questions listed below (which reuse Q1–Q9 numbering for EBIT concept, shares
concept, FCF concepts, cross-accession policy, annual/quarterly, restatement, acceptance
timestamp, module shape, naming). The still-open sub-questions are enumerated in
`T18_A03_M5_PHASE0_REVISION1.md` §6; the list below is retained for traceability.

- **Q1 — EBIT concept identity.** Which SEC concept(s) represent EBIT for the snapshot?
  `us-gaap:OperatingIncomeLoss` (operating income) vs a derived EBIT? M3 mapping rules and
  M2 extraction must agree. (Note: the project has a documented bank caveat — banks do not
  report `OperatingIncomeLoss`; M5 must not force EBIT for banks.)
- **Q2 — Shares concept & period type.** Shares outstanding is an **instant** fact
  (`dei:EntityCommonStockSharesOutstanding`) with `PeriodType.INSTANT`, unlike duration
  concepts (Revenue/EBIT/FCF). How does the snapshot align an instant share count with a
  duration period? Is "shares as of period_end" required, or a tolerance window?
- **Q3 — FCF composition.** FCF is derived (`qualify_derived_fcf`). Which source concepts
  are material (OCF, CapEx, …) and what is the exact arithmetic contract the snapshot
  must bind? A04 currently takes caller-supplied components.
- **Q4 — Cross-accession composition policy.** May a single snapshot combine Revenue from
  accession A and EBIT from accession B? If yes, under what rule (same period? explicit
  policy flag?); if no, the snapshot must refuse (P0-2). This is the central M5 policy
  decision.
- **Q5 — Annual vs quarterly.** Does M5 model annual facts only, or both? If both, what
  is the coherence rule (no mixing without an explicit TTM construction)? TTM building
  exists elsewhere (`shadow_snapshot.build_ttm_from_quarters`) but is not wired into the
  evidence chain.
- **Q6 — Restatement policy.** When a later accession restates an earlier period, does the
  snapshot prefer the latest *admissible* value at the cutoff, or refuse on any
  same-period conflict? M2/M4 refuse same-key conflicts; a snapshot-level "latest wins"
  rule would be new and must be explicit.
- **Q7 — Acceptance timestamp.** The brief mentions "acceptance timestamp". No such field
  exists; M4 uses a conservative filing-day floor. Decision: introduce an acceptance
  timestamp into M1/M2, or formally scope it out and test that filing date is **not**
  treated as acceptance time?
- **Q8 — Snapshot module shape.** Is M5 a **new module** (e.g.
  `analysis/historical_evidence_snapshot.py`) composing M1–M4 + `valuation_qualification`,
  or an **extension** of `ValuationEvidenceContext`/`qualify_valuation_inputs`? The test
  spec proposes a new composer but keeps tests anchored to existing public APIs where
  possible.
- **Q9 — "Snapshot" name collision.** A02 already has `PitValuationSnapshot`
  (`data/pit_contracts.py`). M5's "Historical Evidence Snapshot" must be named distinctly
  to avoid conflating a *valuation vintage snapshot* with a *multi-fact SEC evidence
  snapshot*.

---

## 9. Explicit limitations of this baseline

- The clone is **shallow**; deep history/blame beyond fetched refs is not available. All
  ancestry claims above were verified against the fetched `origin/main`.
- No external SEC network access was used; all inspection and test execution is offline.
- This document does **not** re-certify M1–M4. It records their actual contracts and
  coverage as the M5 starting point. M4's post-merge remediation (`afc9636`, `f20e697`)
  is noted from commit messages and source; a full independent M4 re-audit is out of
  Phase 0 scope.
- The test counts in §4 are source-level `def test` counts; the executed audit count
  (1415) reflects parametrisation.

---

## 10. Phase 0 baseline conclusion

- Baseline recorded with full SHAs (`38cf7ab` start; branch `agent/t18-a03-m5-phase0`).
- M1–M4 contracts inspected from source (not from prior reports).
- Existing T18 tests inventoried (1415 executed audit tests passing).
- Existing coverage distinguished from missing coverage (§5).
- The M5 gap is **cross-layer integration**: multi-fact snapshot coherence, EBIT
  inclusion, period alignment, annual/quarterly mixing, cross-accession policy, and
  snapshot-level completeness/fingerprint.
- Nine contract ambiguities (§8) require a Role B decision before implementation.

See `T18_A03_M5_TEST_SPEC.md` for the six-objective test design, the proposed modules and
test names, the P0/P1 attack scenarios, mutation targets, fixtures, acceptance criteria and
implementation order.

---

## 11. Revision 1 — Independent Role B findings incorporated

Role B (`T18_A03_M5_ROLE_B_REVIEW.md`) reproduced all three mandatory gaps against the real
public APIs on `d6be0ce`. Evidence class: **REPRODUCED** (Role B executed the cases; this
document does not rely on Role A's text).

### 11.1 GAP-M5-1 — Mapping identity reuse — **REPRODUCED — HIGH**

- **Public path:** `concept_identity_from_observation(A)` → `resolve_concept` →
  `resolve_cutoff_eligibility(B, mapping_A)`.
- **Observed:** `status=eligible`, `identity_bound=True`, `mapping_authorized=True`, even
  though `mapping_A.source_sha256 = "a"*64` and `observation_B.provenance.source_sha256 =
  "b"*64`; also ELIGIBLE across different `source_evidence_id`/CIK and with observation
  `unit="EUR"` vs mapping target `USD`.
- **Checked by M4:** `_bind_mapping_identity` checks only exact `ConceptIdentity` type,
  `ident.issues()`, source **local name**, and **taxonomy**.
- **Not bound:** `source_sha256`, `source_evidence_id` (and embedded CIK), `cik`,
  `accession_number`, observation `unit`.
- **Defect owner:** M4 `_bind_mapping_identity` under-binds relative to its own docstring
  ("Prove the M3 source identity authorizes **THIS observation's** provenance"). M3 is
  correct — the bridge deliberately copies the observation's `source_*`.
- **False ELIGIBLE possible:** YES. **Remediation:** required (TEST_SPEC §12 Q4 / Rev1 §4).

### 11.2 GAP-M5-2 — Cross-entity snapshot contamination — **REPRODUCED — HIGH**

- Different-concept facts from different CIKs → `resolve_cutoff_snapshot` returns aggregate
  `eligible` with both selected; A04 `qualify_valuation_inputs` returns `ok=True` with
  revenue from CIK A and shares from CIK B.
- Same-concept cross-CIK is refused only incidentally (`MULTIPLE_OBSERVATIONS` /
  `CONFLICTING_FILINGS`), with **no entity-specific reason code**.
- **Entity coherence checked nowhere:** group key is `(concept, unit, period_end)`; `cik`
  is captured for lineage only.
- **False ELIGIBLE possible:** YES. **Remediation:** required (Q2).

### 11.3 GAP-M5-3 — Partial / cross-period contamination — **REPRODUCED — HIGH**

- Literal example (Revenue FY2023, EBIT FY2024, Shares 2025, cutoff mid-2024): aggregate
  `eligible` with **2 of 3 facts `ineligible`**, and `eligible_facts()` returns only the 1
  eligible fact (contradicting its own docstring).
- All-eligible but period-incoherent (period_end `2023-12-31` vs `2024-03-31`): aggregate
  `eligible`; no period coherence.
- A04 `ok=True` for revenue FY2023 + shares/FCF Q1-2024.
- **PIT eligibility and period coherence are conflated.** **Remediation:** required (Q3).

### 11.4 Corrections to earlier sections

- §5 row "Evidence cannot be detached & reused": was **NC (test gap)**; now a
  **CONFIRMED DEFECT (HIGH)**.
- §7 item 7: expanded — partial snapshots can produce aggregate `ELIGIBLE`, and
  `eligible_facts()` may return a subset while the aggregate stays `ELIGIBLE`.
- §7 new items 11–12 record the mapping-identity and entity-coherence defects.

### 11.5 Confirmed findings vs unresolved design decisions

**Confirmed (reproduced):** GAP-M5-1, GAP-M5-2, GAP-M5-3, unit binding, partial→ELIGIBLE,
PR #9 absent from main.

**Unresolved design decisions (now locked in Revision 1 / TEST_SPEC §12):** Q1 composition
entry point, Q2 entity rules, Q3 period-coherence rules, Q4 M4 identity-bind scope
(`source_sha256` vs `source_evidence_id`), Q5 A02 scope. The decisions are recorded in
`T18_A03_M5_PHASE0_REVISION1.md`; no production fix is implemented in this revision.
