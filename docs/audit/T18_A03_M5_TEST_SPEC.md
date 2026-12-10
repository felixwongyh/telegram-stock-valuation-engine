# T18-A03-M5 — TEST SPECIFICATION (Phase 0)

Status: **PROPOSED — NOT IMPLEMENTED, NOT EXECUTED.**
Role A (M5 Test Architect). Phase 0 deliverable. No production code and no existing test
was modified. Every test named here is a **proposal**; none exists yet and none is claimed
to pass. Implementation begins only after independent Role B review and a decision on the
open contract questions in §9 (mirrored from the baseline §8).

Governing principle: **宁可少一个 SOLVED，也不能多一个错误的 SOLVED.**

---

## 1. M5 objectives

M5 verifies that historical financial facts flow safely through the whole evidence chain:

```
M1 Raw SEC Evidence
  → M2 Filing Fact Extraction
  → M3 SEC Concept Identity Resolution
  → M4 Point-In-Time (PIT) Eligibility
  → M5 Historical Evidence Snapshot Integration
```

Central requirement: **a fact must not become qualified merely because its components
look valid.** Source identity, filing provenance, concept mapping, period, unit,
accession, entity and PIT eligibility must remain mutually consistent through the entire
pipeline, and a multi-fact snapshot must not be reported as complete when it is partial,
incoherent, or built across incompatible accessions/periods.

Six objectives (from the directive):

| ID | Objective |
|---|---|
| M5-A | End-to-end evidence provenance (traceable, non-detachable) |
| M5-B | Cross-layer identity binding (no valid component authorizes an invalid combination) |
| M5-C | Historical cutoff replay (no look-ahead, clock-independent, deterministic) |
| M5-D | Multi-fact snapshot integrity (Revenue/EBIT/FCF/Shares; period coherence ≠ PIT eligibility) |
| M5-E | Fail-closed integration (a failure in one required layer never yields a complete snapshot) |
| M5-F | Determinism and mutation resistance |

---

## 2. Test architecture

### 2.1 Shape

- **Offline, deterministic.** No SEC network access. M1 uses `SecEdgarClient` with an
  injected fake HTTP client and `TEST_USER_AGENT` + `allow_test_user_agent=True`;
  `SecRawEvidenceStore` is rooted in `tmp_path`. M2 consumes a synthetic `companyfacts`
  JSON mapping. M3/M4 run the **real** public APIs.
- **Public APIs only.** Tests call `extract_facts`, `resolve_concept` /
  `concept_identity_from_observation`, `resolve_cutoff_eligibility`,
  `resolve_cutoff_snapshot`, and `qualify_fact` / `qualify_derived_fcf` /
  `qualify_valuation_inputs`, plus the proposed M5 composer. Tests assert on **observable
  statuses, reason codes, lineage, and fingerprints**, never on private helpers.
- **No re-implementation of logic.** A test may not recompute the expected value with a
  copy of the production algorithm; it must assert the public verdict against an
  independently stated expected outcome.
- **Evidence is real M2/M3 objects.** Synthetic values, real dataclasses, real M3
  resolution (as A04 does today).

### 2.2 Proposed M5 surface (provisional — subject to baseline Q4/Q8)

Because no multi-fact composer exists today, the spec proposes one. The exact module/name
is a Role B decision (Q8); the **invariants** below are what the tests bind to. Provisional
contract:

```
analysis/historical_evidence_snapshot.py   (PROPOSED, not implemented)

SnapshotStatus(str, Enum):
    QUALIFIED       # every required fact qualified AND snapshot coherent
    PARTIAL         # some required facts unqualified (others qualified)
    INCOHERENT      # all facts individually qualified but not mutually coherent
    REFUSED         # a layer or the composition policy actively refused
    MISSING_EVIDENCE

CoherenceKind(str, Enum):
    PERIOD_ALIGNED
    PERIOD_MISMATCH
    MIXED_ANNUAL_QUARTERLY
    CROSS_ACCESSION
    INSTANT_VS_DURATION

CompositionPolicy(str, Enum):
    SAME_PERIOD_SAME_ACCESSION_ONLY
    SAME_PERIOD_ANY_ACCESSION
    EXPLICIT_ALLOW_ANY

@dataclass(frozen=True)
class HistoricalEvidenceSnapshot:
    cutoff: datetime                 # canonical UTC
    status: SnapshotStatus
    facts: Mapping[str, InputQualification]     # revenue/ebit/free_cash_flow/shares_outstanding
    coherence: CoherenceKind
    coherence_detail: str
    composition_policy: CompositionPolicy
    missing: Tuple[str, ...]
    reason_codes: Tuple[str, ...]
    fingerprint() -> str
    as_dict() -> dict

def build_historical_snapshot(
    *,
    cutoff,
    facts: Mapping[str, FilingFactObservation],
    mappings: Mapping[str, MappingDecision],
    derived: Mapping[str, Mapping[str, FilingFactObservation]] | None = None,
    composition_policy: CompositionPolicy,
    required: Sequence[str] = ("revenue", "ebit", "free_cash_flow", "shares_outstanding"),
    policy=FilingAvailabilityPolicy.CONSERVATIVE_NEXT_UTC_DAY,
) -> HistoricalEvidenceSnapshot
```

If Role B decides M5 should instead **extend** `ValuationEvidenceContext`/
`qualify_valuation_inputs` (Q8), the same invariants are tested against that API; the test
names and assertions are written to be API-agnostic where practical (they assert
status/coherence/missing/fingerprint, not the module path).

### 2.3 Test modules

| Module (proposed) | Objective | Approx. tests |
|---|---|---|
| `tests/audit/_m5_fixtures.py` | shared offline fixtures | n/a |
| `tests/audit/test_t18_a03_m5_provenance_chain.py` | M5-A | 8 |
| `tests/audit/test_t18_a03_m5_identity_binding.py` | M5-B | 14 (parametrised) |
| `tests/audit/test_t18_a03_m5_cutoff_replay.py` | M5-C | 8 |
| `tests/audit/test_t18_a03_m5_snapshot_integrity.py` | M5-D | 14 |
| `tests/audit/test_t18_a03_m5_fail_closed.py` | M5-E | 14 |
| `tests/audit/test_t18_a03_m5_determinism.py` | M5-F | 7 |
| `tests/audit/test_t18_a03_m5_mutations.py` | mutations | 12 |

---

## 3. Proposed tests (with coverage classification and contract mapping)

Classification: **AC** already covered (do **not** duplicate unless a documented
integration reason is given), **PC** partially covered, **NC** not covered.
"Contract/risk" names the existing contract or the identifiable risk the test binds to.

### 3.1 M5-A — End-to-end evidence provenance

| # | Proposed test | Class | Existing citation (do not duplicate blindly) | Contract / risk |
|---|---|---|---|---|
| A1 | `test_m1_bytes_to_m2_observation_to_m3_identity_to_m4_eligible` | **NC** | — (M1/M2/M3/M4 each tested in isolation) | Risk: no single test proves the chain composes. Uses M1 store bytes → `extract_facts` → `concept_identity_from_observation` + `resolve_concept` → `resolve_cutoff_eligibility`. |
| A2 | `test_provenance_source_sha256_equals_m1_artifact_digest` | **NC** | M2 `test_missing_source_evidence_refused` (existence only) | Risk: carried `source_sha256` never bound to M1 `raw/<sha256>.bin`. |
| A3 | `test_accession_and_cik_preserved_end_to_end` | **PC** | M2 `test_extracts_full_provenance`; A04 lineage | Contract: `SecProvenance.cik`/`accession_number`. |
| A4 | `test_snapshot_lineage_reaches_m1_evidence_id` | **NC** | A04 `test_qualified_value_equals_observation_value` (value only) | Risk: lineage must name the M1 `source_evidence_id`. |
| A5 | `test_period_end_and_unit_unchanged_through_chain` | **PC** | M2 period tests; M3 unit tests | Contract: `period_end`, `unit` immutable across layers. |
| A6 | `test_evidence_detached_from_observation_cannot_reuse_mapping` (P0-1) | **NC** | M4 `test_i_shared_accession_different_concepts_cannot_reuse_one_mapping` (different concepts only) | Risk: same concept, different accession/entity. |
| A7 | `test_m1_acquisition_failure_never_yields_a_fact` | **PC** | M1 `test_t18_a03_m1_sec_fetcher` failure outcomes | Contract: `SecOutcome.is_acquisition_failure` → no observation. |
| A8 | `test_m1_divergent_bytes_for_same_url_are_flagged` | **PC** | M1 `divergences()` tests | Contract: `SecRawEvidenceStore.divergences`. |

### 3.2 M5-B — Cross-layer identity binding

Parametrised single-field mismatch matrix (`test_mismatched_field_refused[field]`) for:
`cik, accession_number, taxonomy, source_concept, target_concept, unit, period_start,
period_end, period_type, filed, acceptance_timestamp`.

| # | Proposed test | Class | Existing citation | Contract / risk |
|---|---|---|---|---|
| B1 | `test_mismatched_field_refused[cik]` | **PC** | M2 `test_expected_cik_mismatch_refused` | CIK binding |
| B2 | `test_mismatched_field_refused[accession]` | **PC** | M2 accession tests | Accession binding |
| B3 | `test_mismatched_field_refused[taxonomy]` | **AC** | M4 group K; M3 FIX2 | taxonomy/namespace |
| B4 | `test_mismatched_field_refused[source_concept]` | **AC** | A04 `test_mapping_for_wrong_concept_rejected`; M4 `test_i_contradictory_concept_refused` | source concept |
| B5 | `test_mismatched_field_refused[target_concept]` | **PC** | M3 rule target tests | target concept |
| B6 | `test_mismatched_field_refused[unit]` | **AC** | A04 `test_wrong_unit_mapping_rejected` | unit |
| B7 | `test_mismatched_field_refused[period_start]` | **NC** | — (`period_start` not bound) | Risk: period_start ignored |
| B8 | `test_mismatched_field_refused[period_end]` | **PC** | M4 group key | period_end |
| B9 | `test_mismatched_field_refused[period_type]` | **NC** | M3 `PeriodType` exists; not bound at snapshot | Risk: duration vs instant |
| B10 | `test_mismatched_field_refused[filed]` | **AC** | M2 filed tests | filing date |
| B11 | `test_mismatched_field_refused[acceptance_timestamp]` | **NC** | — (field absent; Q7) | Risk: filing date ≠ acceptance |
| B12 | `test_mapping_reused_with_different_accession_refused` (P0-1) | **NC** | — | Risk: cross-observation reuse |
| B13 | `test_mapping_reused_with_different_entity_refused` (P0-1) | **NC** | — | Risk: cross-entity reuse |
| B14 | `test_valid_component_cannot_authorize_invalid_combination` | **NC** | — | Aggregate risk |

### 3.3 M5-C — Historical cutoff replay

| # | Proposed test | Class | Existing citation | Contract / risk |
|---|---|---|---|---|
| C1 | `test_fact_filed_after_cutoff_never_eligible_at_earlier_cutoff` | **AC** | M4 group A/D; A08 `test_historical_cutoff_rejects_future_observation` | PIT |
| C2 | `test_later_filing_does_not_rewrite_earlier_snapshot` | **AC** | M2 `test_later_amendment_does_not_leak_into_earlier_snapshot` | no rewrite |
| C3 | `test_replay_independent_of_system_clock` | **AC** | A08 `test_replay_same_result_under_two_different_todays` | clock independence |
| C4 | `test_multi_cutoff_replay_is_knowledge_monotone` | **PC** | A08 single replay | Risk: multi-cutoff monotonicity of a fact set |
| C5 | `test_no_lookahead_across_cutoffs` (P0-3) | **PC** | M4 group D | Risk: later value leaks into earlier cutoff |
| C6 | `test_replay_deterministic_across_runs` | **AC** | A04 `test_repeated_evaluation_identical` | determinism |
| C7 | `test_filing_date_and_acceptance_timestamp_are_distinct` | **NC** | — (Q7) | Risk: conflating filed with acceptance |
| C8 | `test_cutoff_must_be_canonical_utc` | **AC** | A08 `TestCanonicalCutoff`; M4 group A | cutoff contract |

### 3.4 M5-D — Multi-fact snapshot integrity

| # | Proposed test | Class | Existing citation | Contract / risk |
|---|---|---|---|---|
| D1 | `test_four_fact_snapshot_complete_and_coherent` | **NC** | A04 Group A (3 inputs, no EBIT) | Risk: EBIT absent from required set |
| D2 | `test_ebit_required_and_qualified` | **NC** | — | Risk: EBIT not in `qualify_valuation_inputs` |
| D3 | `test_period_mismatch_marks_incoherent_not_complete` (P0-5) | **NC** | — | Risk: PIT eligibility ≠ period coherence |
| D4 | `test_annual_quarterly_mix_refused_without_ttm_policy` | **NC** | — | Risk: mixing period types |
| D5 | `test_cross_accession_without_policy_refused` (P0-2) | **NC** | M2/M4 per-key only | Risk: cross-accession contamination |
| D6 | `test_cross_accession_with_explicit_same_period_policy_allowed` | **NC** | — | Policy: explicit allow |
| D7 | `test_restated_fact_latest_admissible_selected` | **PC** | M2 `resolve_observations`; M4 conflict codes | Risk: restatement policy |
| D8 | `test_comparative_fact_not_mistaken_for_current_period` | **NC** | — | Risk: comparative (prior-year) column |
| D9 | `test_duplicate_and_conflicting_observations` | **AC** | M2 duplicate/conflict tests; M4 group E | duplicates/conflicts |
| D10 | `test_missing_fact_marks_partial_not_complete` (P0-4) | **PC** | A04 `test_missing_observation_is_missing_evidence` | partial ≠ complete |
| D11 | `test_partial_snapshot_names_missing_fields` | **NC** | — | Risk: silent omission |
| D12 | `test_snapshot_fingerprint_commits_facts_mappings_cutoff_policy` | **NC** | M4 verdict fingerprint; A04 breakdown | Risk: fingerprint omission |
| D13 | `test_individually_eligible_but_incoherent_snapshot_not_qualified` (P0-5) | **NC** | — | Aggregate risk |
| D14 | `test_shares_instant_aligned_to_period_end` | **NC** | — (Q2) | Risk: instant vs duration |

### 3.5 M5-E — Fail-closed integration

| # | Proposed test | Class | Existing citation | Contract / risk |
|---|---|---|---|---|
| E1 | `test_missing_m1_evidence_refused` | **PC** | M2 `test_missing_source_evidence_refused` | M1→M2 |
| E2 | `test_damaged_provenance_refused` | **AC** | M2 `test_sec_provenance_issues_directly` | provenance |
| E3 | `test_invalid_m2_extraction_refused` | **AC** | M2 `test_payload_not_a_mapping_refused` | M2 |
| E4 | `test_wrong_m3_mapping_refused` | **AC** | A04 `test_ambiguous_mapping_rejected` | M3 |
| E5 | `test_conflicting_identity_refused` | **AC** | M4 group K | identity |
| E6 | `test_invalid_m4_cutoff_refused` | **AC** | A08 `TestCanonicalCutoff`; M4 group A | cutoff |
| E7 | `test_missing_acceptance_timestamp_semantics` | **NC** | — (Q7) | acceptance |
| E8 | `test_unsupported_period_type_refused` | **PC** | M3 `PeriodType` | period type |
| E9 | `test_incompatible_units_refused` | **AC** | A04 `test_wrong_unit_mapping_rejected` | units |
| E10 | `test_partial_evidence_not_fully_qualified` | **PC** | A04 `QualifiedInputs.ok` | partial |
| E11 | `test_forged_evidence_object_refused` | **AC** | A04 `test_duck_typed_observation_rejected`; M4 exact-type | forgery |
| E12 | `test_one_layer_failure_poisons_snapshot` | **NC** | A04 derived poisoning (FCF only) | aggregate |
| E13 | `test_snapshot_error_fails_closed_not_raises` | **NC** | A04 `test_evaluation_error_fails_closed` | exception net |
| E14 | `test_snapshot_never_complete_with_any_unqualified_required` | **PC** | A04 `QualifiedInputs.ok` | completeness |

### 3.6 M5-F — Determinism and mutation resistance

| # | Proposed test | Class | Existing citation | Contract / risk |
|---|---|---|---|---|
| F1 | `test_input_order_permutation_same_snapshot` | **PC** | A04 `test_order_independent_derived`; M4 `test_e_input_order_independent` | ordering |
| F2 | `test_duplicate_inputs_idempotent` | **AC** | M2 duplicate tests; M4 group E | duplicates |
| F3 | `test_repeated_builds_identical_fingerprint` | **PC** | A04 `test_repeated_evaluation_identical` | determinism |
| F4 | `test_hashseed_independence_subprocess` | **NC** | — | `PYTHONHASHSEED` |
| F5 | `test_equivalent_representations_same_fingerprint` | **PC** | A04 order-independence | representation |
| F6 | `test_hostile_objects_refused_not_escape` | **AC** | A11/A13; M4 group F | hostile |
| F7 | `test_mutation_targets_are_killed` | **NC** | M1–M4 mutation suites (seams) | M5 mutations |

**Non-duplication rationale.** AC tests are listed only to show the behaviour already has a
home; M5 will **not** re-add them unless the integration context differs materially (e.g.
A1/E12 compose multiple layers, which the isolated suites do not). The genuinely new M5
value is the **NC/PC** rows: cross-layer composition (A1, A2, A6), period/acceptance
binding (B7, B9, B11, B12, B13), multi-cutoff replay over a fact set (C4, C5), four-fact
coherence incl. EBIT (D1–D8, D11–D14), aggregate fail-closed (E7, E12, E13), and hash-seed
determinism + M5 mutations (F4, F7).

---

## 4. Positive test cases

Each positive case states the exact expected verdict (not "not equal"):

- **P-A1** A synthetic `companyfacts` payload stored via M1, extracted by M2, mapped by M3
  (EXACT), judged by M4 at a cutoff after the conservative floor → `CutoffStatus.ELIGIBLE`,
  and the snapshot for Revenue+EBIT+FCF+Shares → `SnapshotStatus.QUALIFIED` with
  `CoherenceKind.PERIOD_ALIGNED`.
- **P-A2** `provenance.source_sha256 == store` digest for the artifact the fact came from.
- **P-C4** For cutoffs `t1 < t2 < t3`, a fact eligible at `t1` is eligible at `t2` and
  `t3` (same evidence set); a fact filed after `t2` is ineligible at `t1`/`t2` and eligible
  at `t3`.
- **P-D6** Cross-accession facts for the **same period** under
  `CompositionPolicy.SAME_PERIOD_ANY_ACCESSION` → `QUALIFIED`, with the accession set
  recorded.
- **P-D12** Changing any one of {a fact value, a mapping, the cutoff, the policy} changes
  the snapshot fingerprint; changing an irrelevant label does not.
- **P-E13** An injected exception in a sub-qualification → snapshot `REFUSED`
  (`SNAPSHOT_ERROR`), never a raised exception and never `QUALIFIED`.
- **P-F4** The same evidence under `PYTHONHASHSEED ∈ {0, 1, 42, random}` produces the same
  fingerprint and `as_dict()`.

---

## 5. Adversarial test cases (mandatory P0/P1)

### P0-1 — Mapping reuse attack
- Build a genuine EXACT mapping for observation A (`Revenues`, accession `A`, entity `X`).
- Attempt to authorize observation B with a **different accession** (and separately a
  **different entity**) but the **same concept**.
- Expected: `REJECTED` with `CONCEPT_IDENTITY_UNBOUND` / M4 `CONCEPT_MAPPING_IDENTITY_MISMATCH`;
  **never** `QUALIFIED`. (B12, B13, A6)

### P0-2 — Cross-accession snapshot contamination
- Facts from unrelated accessions for different concepts, **no** explicit composition
  policy (or `SAME_PERIOD_SAME_ACCESSION_ONLY`).
- Expected: `SnapshotStatus.INCOHERENT`/`REFUSED` with `CROSS_ACCESSION`; **never**
  `QUALIFIED`. (D5)

### P0-3 — Look-ahead contamination
- Older filing with value V1; later filing (after cutoff) with restated value V2.
- Evaluate at a cutoff **before** the later filing.
- Expected: snapshot uses V1; V2 never appears in the snapshot, lineage, or fingerprint
  for that cutoff. (C5)

### P0-4 — Partial qualification
- Revenue + Shares qualify; EBIT + FCF fail.
- Expected: `SnapshotStatus.PARTIAL`, `missing`/`failed` names EBIT and FCF, `ok` false;
  **never** `QUALIFIED`/complete. (D10, E10, E14)

### P0-5 — Cross-period contamination
- Revenue FY2023, EBIT FY2024, Shares disclosed 2025, cutoff mid-2024.
- Expected: each fact's PIT eligibility is judged independently **and** the snapshot is
  `INCOHERENT` (`PERIOD_MISMATCH`), explicitly representing the inconsistency; **never**
  `QUALIFIED`. (D3, D13)

### P1-6 — Ordering and determinism
- Permute equivalent inputs; run under multiple `PYTHONHASHSEED` values.
- Expected: identical `status`, `coherence`, `missing`, `fingerprint`, `as_dict()`. (F1, F3,
  F4, F5)

---

## 6. Mutation targets (M5)

Each mutant edits the **real** M5 composer (once implemented), the M5 suites are run, the
mutant is killed, and the source is restored byte-identically (sha256 before/after). M1–M4
seams are already covered by their own mutation suites and are **not** re-mutated here
except where M5 composes them.

| ID | Mutation | Must be killed by |
|---|---|---|
| MT-1 | coherence check forced to `PERIOD_ALIGNED` | P0-5 (D3/D13) |
| MT-2 | cross-accession policy ignored (always allow) | P0-2 (D5) |
| MT-3 | `ok` true when **any** required fact qualified | P0-4 (D10/E14) |
| MT-4 | EBIT dropped from `required` | D2 |
| MT-5 | fingerprint omits one fact verdict | D12 |
| MT-6 | instant shares treated as duration silently | D14 |
| MT-7 | M5 bypasses M4 (uses `check_eligibility` only) | C8/E6 |
| MT-8 | duck-typed evidence accepted (`isinstance` removed) | E11 |
| MT-9 | composition order-dependent | P1-6 (F1) |
| MT-10 | acceptance timestamp defaults to filing date silently | C7/E7 |
| MT-11 | partial snapshot reports complete | P0-4 (D10) |
| MT-12 | look-ahead: later accession allowed at earlier cutoff | P0-3 (C5) |

---

## 7. Required fixtures and synthetic evidence

Proposed shared module `tests/audit/_m5_fixtures.py` (offline; no network):

- `make_provenance(*, concept, unit, accession, cik, filed, period_end, taxonomy, …)`
  → real `SecProvenance`.
- `make_observation(provenance, value, *, filed, policy)` → real `FilingFactObservation`
  with a conservative `availability` from `availability_for(filed)`.
- `make_m3_decision(qname, *, unit, taxonomy, taxonomy_version, namespace, status)` →
  a **genuine** `MappingDecision` produced by `resolve_concept` (never status-only), for
  EXACT / ACCEPTED / AMBIGUOUS / REFUSED.
- `companyfacts_payload(*, cik, facts)` → synthetic SEC `companyfacts` JSON containing
  `us-gaap:Revenues`, `us-gaap:OperatingIncomeLoss`, `us-gaap:NetCashProvidedByUsedInOperatingActivities`,
  `us-gaap:PaymentsToAcquirePropertyPlantAndEquipment`, and
  `dei:EntityCommonStockSharesOutstanding`.
- `fake_sec_client(payloads)` → injected client returning deterministic `SecOutcome`s with
  correct `sha256`; paired with `SecRawEvidenceStore(tmp_path)` and
  `TEST_USER_AGENT`/`allow_test_user_agent=True`.
- `canonical_cutoff(...)` → a canonical UTC `datetime`.
- `fact_bundle(...)` → a coherent or deliberately incoherent set for D/C tests.

Constraints: no `requests`/`yfinance`/network; no wall-clock dependence (cutoffs are
explicit); `availability_for` must resolve offline (it does in the current environment).

---

## 8. Acceptance criteria (for M5 implementation, not Phase 0)

M5 is acceptable only if:

1. All six objectives (A–F) have executable tests against real public APIs.
2. All five P0 scenarios and P1-6 have explicit, asserted expected outcomes.
3. No test depends on external SEC network access; all are deterministic offline.
4. Every snapshot with any unqualified/incoherent required fact is **never** `QUALIFIED`.
5. The snapshot fingerprint commits to facts + mappings + cutoff + policy.
6. Equivalent evidence is order-independent and hash-seed-independent (stable identity).
7. All M5 mutation targets (MT-1…MT-12) are killed with byte-identical restore.
8. The existing 1415 audit tests still pass (no regression).
9. No production change outside the M5 composer and its tests (unless Role B authorizes
   integration into A04/ReverseDCF).
10. Test names/assertions do not merely reproduce implementation arithmetic.

---

## 9. Open contract questions blocking implementation (from baseline §8)

These must be decided by Role B before M5 tests are written, because several proposed
tests (B7/B9/B11/B12/B13, C4/C5/C7, D1–D8/D14, E7/E12/E13) depend on the answers:

- **Q1** EBIT concept identity (`OperatingIncomeLoss` vs derived EBIT; banks excluded).
- **Q2** Shares instant vs duration alignment to `period_end`.
- **Q3** FCF material source concepts and arithmetic contract.
- **Q4** Cross-accession composition policy (the central P0-2 decision).
- **Q5** Annual vs quarterly scope and TTM policy.
- **Q6** Restatement policy (latest-admissible vs refuse-on-conflict).
- **Q7** Acceptance timestamp: introduce it, or formally scope it out.
- **Q8** M5 shape: new `analysis/historical_evidence_snapshot.py` vs extend A04.
- **Q9** Distinct naming from A02 `PitValuationSnapshot`.

---

## 10. Dependencies and implementation order

1. **Role B decisions** on Q1–Q9 (and approval of this spec).
2. Implement the chosen M5 composer (new module or A04 extension) **fail-closed**, with no
   change to M1–M4.
3. Add `tests/audit/_m5_fixtures.py`.
4. Implement in order: **M5-A → M5-B → M5-C → M5-D → M5-E → M5-F**, then
   `test_t18_a03_m5_mutations.py`.
5. Run the full audit suite; confirm 1415 existing tests still pass plus the new M5 tests.
6. Real-source mutation run for MT-1…MT-12 (record sha256 before/after, restore
   byte-identically).
7. Hand off to independent Role B review; do **not** self-certify.

Integration into `ReverseDCFModel`/A04 is **out of scope** for the test-only harness unless
Role B explicitly authorizes a production wiring change.

---

## 11. Explicit non-goals (Phase 0 and M5 test harness)

- No production source change in Phase 0.
- No existing test modification.
- No external SEC network dependency.
- No valuation formula / WACC / ERP / DCF / SOLVED / Telegram / backtesting change.
- No claim that M5 is implemented or accepted. Phase 0 delivers a **baseline** and a
  **specification** only.
