# T18-A03-M5 — TEST SPECIFICATION (PHASE 0, REVISION 4)

Status: **PROPOSED — NOT IMPLEMENTED, NOT EXECUTED.**
Role A (M5 Test Architect). Phase 0 deliverable, revised per independent Role B audits
(`T18_A03_M5_ROLE_B_REVIEW.md` → ACCEPT WITH REQUIRED CHANGES;
`T18_A03_M5_ROLE_B_FINAL_DESIGN_REVIEW.md` → ACCEPT WITH REQUIRED DESIGN CHANGES;
`T18_A03_M5_ROLE_B_FINAL_CONTRACT_ACCEPTANCE.md` → ACCEPT WITH CONDITIONS;
`T18_A03_M5_ROLE_B_FINAL_CONTRACT_RE_REVIEW.md` → ACCEPT WITH CONDITIONS, blockers
C-1-B1/C-1-B2/C-2-B3/C-2-B4/C-2-B5/Test-B6). No production code and no existing test was
modified. Every test named here is a **proposal**; none exists yet and none is claimed to pass.

> **Revision 4 note.** Revision 4 resolves the six re-review blockers: **C-1-B1** (complete
> authenticated payload schema), **C-1-B2** (deterministic canonicalization), **C-2-B3**
> (§16.5 `PERIOD_TYPE_UNPROVEN` → PARTIAL), **C-2-B4** (§2.2 `SnapshotStatus` no longer
> contains `MISSING_EVIDENCE`), **C-2-B5** (`optional_failed` contract), **Test-B6**
> (expanded adversarial/derivation test obligations). See §17. The change set is summarised
> in `T18_A03_M5_PHASE0_REVISION4.md`.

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
# NOTE (Revision 4 / C-2-B4): MISSING_EVIDENCE is a per-fact QualificationStatus and is
# NEVER a top-level SnapshotStatus. It was removed from this enum; see §16.3 / §17.2.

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

> **Revision 1 / numbering note.** The **Role B architecture questions Q1–Q5**
> (Composition / Entity / Period / M4 identity / A02) are **locked** in §12. The Q1–Q9 below
> are the *baseline concept/period policy sub-questions* (EBIT concept, shares concept, FCF
> concepts, cross-accession policy, annual/quarterly, restatement, acceptance timestamp,
> module shape, naming). They are a different numbering; the still-open ones are enumerated
> in `T18_A03_M5_PHASE0_REVISION1.md` §6. This section is retained for traceability.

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

---

## 12. Locked architecture decisions (Q1–Q5) — Revision 1

These decisions are **final for the M5 design** and supersede the open questions in §9.

> **Revision 2:** §16 resolves the Role B final-design required changes (RDC-1…RDC-7).
> Where §16 is more specific than §12–§15, **§16 governs**.

### Q1 — Composition (LOCKED)

- M5 introduces a **single guarded `compose_snapshot()` entry point in `analysis/`**.
- **M4 remains responsible for individual PIT eligibility**; it is not changed to model
  cross-fact composition.
- The composition layer owns **cross-fact coherence and aggregate snapshot qualification**.
- A caller **must not bypass** the guarded composition path when requesting a qualified
  snapshot: `compose_snapshot()` is the only API that can return `QUALIFIED`.
  `resolve_cutoff_snapshot` (M4) returns per-fact eligibility only and must be documented as
  **not** a qualification verdict.
- Architecture constraint: the composer lives in `analysis/`, must not import `models/`,
  `reporting/`, or `telegram_bot/`, and must not create a `data → analysis` cycle.

### Q2 — Entity identity (LOCKED)

- **CIK is the authoritative company identity for consolidated snapshots.**
- Cross-CIK composition **fails closed** with an explicit entity-mismatch reason
  (`ENTITY_MISMATCH`).
- **Accession→CIK consistency** is verified (accessions are `CIK-YY-SEQ`; the leading 10
  digits must equal the entity CIK).
- The snapshot declares `entity_cik` explicitly (never inferred from the first fact).
- Legitimate exceptions (co-registrant/guarantor sets, successor/predecessor entities,
  multiple share classes under one CIK) are documented separately and are **out of Phase 1**;
  no silent cross-entity mixing.

### Q3 — Period coherence (LOCKED)

Separate, non-conflated dimensions:

1. **Reporting period boundaries** — duration facts share `period_end` (and
   `period_start`/`fiscal_period` when present).
2. **Fiscal period and period type** — derive duration vs instant from the M3
   `ConceptDefinition` (`PeriodType`).
3. **Duration vs instant semantics** — instant facts (shares outstanding) are aligned by an
   explicit `as_of`, not required to share the duration boundary.
4. **Disclosure/availability time** — PIT eligibility uses `availability` (filing floor),
   never `period_end`.
5. **Historical cutoff** — one canonical UTC cutoff per snapshot.

- Annual and quarterly facts **must not be silently mixed**; require an explicit
  `period_policy` (`ANNUAL_ONLY` / `TTM`), with TTM construction out of M5 scope.
- **Shares outstanding** is an **instant** fact with an explicit as-of alignment policy
  (≤ cutoff, within a documented tolerance of the period).
- **Restatements** are handled conservatively: conflicting versions for the same period are
  **not silently selected** (refuse; "latest admissible wins" is a Phase 2 policy).

### Q4 — M4 mapping identity (LOCKED; implementation deferred)

- A **minimal M4 correction is authorized in the future implementation phase**.
- **At minimum, `source_sha256` must be checked against the actual observation**
  (`ident.source_sha256 == prov.source_sha256`); mismatch → fail closed
  (`CONCEPT_MAPPING_IDENTITY_MISMATCH`).
- **Do not blindly bind `source_evidence_id`** until its semantics (observation- vs
  definition-scoped) and compatibility with existing fixtures are documented. (Existing
  fixtures use `"e"` vs `"sec:cf:…"`, so binding it requires a deliberate fixture update.)
- Add explicit **CIK, accession, and unit** identity checks at the appropriate integration
  boundary (M5 composer for CIK/accession; M4 for `source_sha256`).
- All mismatches fail closed with **machine-readable reasons**.
- **Not implemented in this revision.**

### Q5 — A02 (LOCKED)

- `data/pit_contracts.py` remains **outside M5 core scope** unless a concrete dependency is
  demonstrated.
- A02 `PitValuationSnapshot` is a valuation-vintage contract; M5's evidence snapshot is
  distinct. If M5 later feeds a valuation vintage, reference its
  `entity_cik`/`cutoff`/fingerprint; do not reuse the A02 snapshot type.

---

## 13. Aggregate qualification contract (Revision 1)

### 13.1 Individual fact eligibility (M4, unchanged)

A fact is **eligible** iff all of:

1. genuine M2 `FilingFactObservation` (exact type) with empty `issues()`;
2. M2 `check_eligibility` passes (restatement + availability floor);
3. M3 mapping is EXACT/ACCEPTED and identity-bound (local name + taxonomy; plus
   `source_sha256` after Q4);
4. `availability <= cutoff` (inclusive), cutoff canonical UTC;
5. no amendment/conflict refusal.

### 13.2 Snapshot completeness

A snapshot is **complete** iff **every required fact** (`revenue`, `ebit`,
`free_cash_flow`, `shares_outstanding`) is individually eligible. Missing or ineligible
required facts ⇒ **not complete**.

### 13.3 Entity coherence

A snapshot is **entity-coherent** iff every fact's normalized CIK equals the declared
`entity_cik`, and each accession's leading 10 digits equal `entity_cik`. Any mismatch ⇒
**entity-incoherent** (`ENTITY_MISMATCH`).

### 13.4 Period coherence

A snapshot is **period-coherent** iff:

- all duration facts share `period_end` (plus `period_start`/`fiscal_period` when present);
- period types are consistent with the concept definitions;
- instant facts (shares) satisfy the explicit as-of alignment policy;
- no annual/quarterly mixing absent an explicit `period_policy`.

Any violation ⇒ **period-incoherent** (`PERIOD_MISMATCH` / `MIXED_ANNUAL_QUARTERLY` /
`INSTANT_MISALIGNED`).

### 13.5 Aggregate status (fail-closed precedence)

`compose_snapshot()` returns, in precedence order:

1. `REFUSED` — a layer refused, or a policy violation (entity/period/unit), or an error;
2. `PARTIAL` — at least one required fact is missing/ineligible, but no refusal;
3. `INCOHERENT` — all facts eligible but entity/period incoherent;
4. `QUALIFIED` — complete **and** entity-coherent **and** period-coherent.

**A snapshot containing ineligible required facts must never report `QUALIFIED`.** M4's
per-fact fail-closed behaviour is not weakened; the composer adds the aggregate gate.

### 13.6 Partial snapshots

Partial snapshots **may** be returned (status `PARTIAL`) with a named `missing`/`failed`
list. They are distinguished from `QUALIFIED` by status and by a non-empty
`missing`/`failed` set. A partial snapshot must never be consumed as if qualified;
consumers must check `status is QUALIFIED`.

---

## 14. Revision 1 mandatory P0/P1 test additions

All tests call real production APIs (`concept_identity_from_observation`,
`resolve_concept`, `resolve_cutoff_eligibility`, `resolve_cutoff_snapshot`, `qualify_fact`,
`qualify_valuation_inputs`, and the guarded `compose_snapshot`). No test asserts against a
hand-rolled reimplementation.

### 14.1 Mandatory P0

| ID | Proposed test | Assertion (fail-closed) | Contract / risk |
|---|---|---|---|
| P0-1a | `test_mapping_source_sha256_reuse_refused` | mapping sha A applied to observation sha B ⇒ `REFUSED` (`CONCEPT_MAPPING_IDENTITY_MISMATCH`) | GAP-M5-1 / M4 `_bind_mapping_identity` |
| P0-1b | `test_mapping_source_evidence_id_reuse_refused` | mapping evidence_id from entity A applied to entity B ⇒ `REFUSED` (subject to Q4 scope decision) | GAP-M5-1 |
| P0-2a | `test_cross_cik_snapshot_refused` | different-CIK facts (different concepts) ⇒ `REFUSED`/`INCOHERENT` (`ENTITY_MISMATCH`) | GAP-M5-2 / Q2 |
| P0-2b | `test_accession_cik_inconsistent_refused` | accession prefix ≠ CIK ⇒ `REFUSED` | Q2 |
| P0-3 | `test_same_concept_incompatible_units_refused` | observation `unit=EUR`, mapping `USD` ⇒ `REFUSED` | unit binding / GAP-M5-1 |
| P0-4a | `test_partial_snapshot_is_partial_not_qualified` | 1 of 4 required facts eligible ⇒ `PARTIAL`, never `QUALIFIED`/`ELIGIBLE` | GAP-M5-3 / §13 |
| P0-4b | `test_snapshot_with_ineligible_required_fact_not_qualified` | a required fact `INELIGIBLE` ⇒ `PARTIAL` (or `REFUSED`), never `QUALIFIED` | GAP-M5-3 |
| P0-5 | `test_annual_quarterly_mixing_refused` | FY + Q facts without `period_policy` ⇒ `INCOHERENT`/`REFUSED` | Q3 |
| P0-6 | `test_duration_instant_substitution_refused` | duration concept substituted for instant shares ⇒ `REFUSED` | Q3 / `PeriodType` |
| P0-7 | `test_conflicting_restatement_not_silently_selected` | same period, two accessions, different values ⇒ `REFUSED` (no silent pick) | Q3 / M2/M4 conflict |

### 14.2 Mandatory P1

| ID | Proposed test | Assertion | Contract / risk |
|---|---|---|---|
| P1-1 | `test_same_accession_different_document_refused` | same accession, different `form`/document ⇒ `REFUSED`/`INCOHERENT` | accession identity |
| P1-2 | `test_evidence_mutation_after_mapping_no_effect` | mutate observation/mapping after construction ⇒ decision unchanged or `REFUSED` | M3 deep-freeze / M4 exact-type |
| P1-3 | `test_same_period_different_disclosure_timestamps` | same period, different `availability` ⇒ no silent pick; deterministic result | Q3 axis 4 |
| P1-4 | `test_snapshot_fingerprint_stable_across_ordering_and_hashseed` | permuted inputs / `PYTHONHASHSEED` ⇒ identical fingerprint | determinism |
| P1-5 | `test_input_order_cannot_hide_conflict` | reorder conflicting facts ⇒ same `REFUSED` verdict | conflict determinism |

---

## 15. Role B reference and Revision 1 change summary

- Independent audit: `T18_A03_M5_ROLE_B_REVIEW.md` (verdict **ACCEPT WITH REQUIRED
  CHANGES**).
- Three gaps independently **REPRODUCED** by Role B: GAP-M5-1 (mapping identity reuse),
  GAP-M5-2 (cross-entity contamination), GAP-M5-3 (partial/cross-period).
- This revision adds the mandatory P0/P1 cases above, locks Q1–Q5 (§12), and defines the
  aggregate contract (§13).
- No production fix is implemented in this revision; the M4 `source_sha256` bind (Q4) and the
  `compose_snapshot()` composer are Phase 1 work, to be test-first and mutation-backed.

---

## 16. Revision 2 — Final contract lock (RDC-1…RDC-7)

§12–§15 are retained. This section resolves the Role B final-design required changes; where
§16 is more specific, **§16 governs**.

### 16.1 RDC-1 — Consumer authorization (the only route to `QUALIFIED`)

> **Revision 3 / C-1:** the capability design in this subsection is **superseded by §17.1**
> (HMAC-bound, non-replaceable, non-copyable, non-picklable, type-exact gate). The route and
> non-qualifying rules below remain in force.

**Authorized route.** `analysis.compose_snapshot(...)` is the **only** producer of
`SnapshotStatus.QUALIFIED`. Direct M4 results are never a snapshot qualification.

**Runtime enforcement (not documentation-only).**

- `compose_snapshot()` calls M4 with **`require_concept_mapping=True`** for every required
  fact; a missing/unusable mapping fails closed. It never inherits M4's `False` default.
- On success it returns an immutable `HistoricalEvidenceSnapshot`. Only when
  `status is SnapshotStatus.QUALIFIED` does it additionally produce a **sealed capability**:

  ```python
  _QUALIFIED_SEAL = object()          # module-private; never exported

  @dataclass(frozen=True)
  class QualifiedSnapshot:
      snapshot: HistoricalEvidenceSnapshot
      _seal: object = field(repr=False, compare=False)
      def __post_init__(self) -> None:
          if self._seal is not _QUALIFIED_SEAL:
              raise ValueError("QualifiedSnapshot is only constructible by compose_snapshot()")
          if self.snapshot.status is not SnapshotStatus.QUALIFIED:
              raise ValueError("only a QUALIFIED snapshot may be sealed")
  ```

  `compose_snapshot()` constructs `QualifiedSnapshot(..., _seal=_QUALIFIED_SEAL)` **only**
  on `QUALIFIED`. There is no public constructor path; a caller cannot forge one by setting
  `status=QUALIFIED` on a frozen dataclass, because the downstream gate requires the sealed
  `QualifiedSnapshot` type, not `HistoricalEvidenceSnapshot`.

- **Downstream gate.** Valuation consumers accept `QualifiedSnapshot` only. The legacy
  `ValuationEvidenceContext` is **not** accepted as qualification proof.
  `ReverseDCFModel.calculate(..., qualified_snapshot: QualifiedSnapshot | None)` must:
  - accept only `isinstance(x, QualifiedSnapshot)` with `x.snapshot.status is QUALIFIED`;
  - otherwise fail closed (no SOLVED/APPROXIMATE produced from unqualified evidence).
  The legacy path with no context must remain explicitly `UNAVAILABLE_NO_EVIDENCE` and must
  **never** be presented as M5-qualified (policy on whether to refuse it outright is
  deferred; it must not claim qualification).

- `qualify_valuation_inputs` / `QualifiedInputs.ok` are **not** a snapshot qualification.
  If retained publicly, `qualify_valuation_inputs` must delegate to `compose_snapshot()` and
  return the same sealed capability; otherwise it is internal and non-qualifying.

- `resolve_cutoff_snapshot()` and `PitCutoffSnapshot.eligible_facts()` are **individual PIT
  utilities**, not qualified-snapshot APIs. They must never be accepted by the downstream
  gate, and M5 consumers must not treat their `ELIGIBLE` as `QUALIFIED`.

**Forgery resistance.** The seal is module-private; `__post_init__` rejects any other seal;
`QualifiedSnapshot` is not exported for construction. This is a structural API boundary
(prevents accidental/naive construction), not a cryptographic guarantee.

**Bypass tests:** §16.8 (B1–B11) are mandatory.

### 16.2 RDC-2 — Aggregate precedence (locked)

> **Revision 3 / C-2:** the **normative reason-code → status mapping** is in **§17.2**. The
> precedence below is unchanged; §17.2 resolves per-code status assignment and the
> RDC-4-vs-§16.2 entity-status contradiction.

```
status =
  REFUSED     if any layer refused, policy violation, invalid state, error, or empty input
  PARTIAL     elif any required fact is missing or ineligible
  INCOHERENT  elif all required facts individually eligible but entity/period coherence fails
  QUALIFIED   else (complete + entity-coherent + period-coherent)
```

- **PARTIAL + incoherence** ⇒ `PARTIAL` (precedence), with the `coherence` finding retained
  as a **diagnostic**; never `QUALIFIED`.
- **Empty input** ⇒ `REFUSED` with `NO_OBSERVATIONS`.
- **`MISSING_EVIDENCE`** is a **per-fact** state, not a top-level snapshot status. It maps to
  `PARTIAL` and the fact is listed in `missing`. It is removed from the top-level
  `SnapshotStatus` enum (RDC-2 resolution).

### 16.3 RDC-3 — Missing, failed, optional, diagnostics

`HistoricalEvidenceSnapshot` exposes distinct, explicit collections:

| Field | Meaning |
|---|---|
| `required: frozenset[str]` | declared required fact names |
| `optional: frozenset[str]` | declared optional fact names |
| `missing: tuple[str, ...]` | required fact not supplied / unavailable (`MISSING_EVIDENCE`) |
| `failed: tuple[str, ...]` | required fact supplied but refused/ineligible (`REJECTED`/`UNRESOLVED`) |
| `optional_missing: tuple[str, ...]` | optional fact unavailable (`MISSING_EVIDENCE`) |
| `optional_failed: tuple[str, ...]` | optional fact present but refused/ineligible (`REJECTED`/`UNRESOLVED`) |
| `diagnostics: tuple[Diagnostic, ...]` | non-terminal observations, including coherence findings |

- Required defaults: `revenue`, `ebit`, `free_cash_flow`, `shares_outstanding`.
- `missing` vs `failed`: `missing` = `QualificationStatus.MISSING_EVIDENCE`;
  `failed` = `QualificationStatus.REJECTED`/`UNRESOLVED`.
- **Optional-missing facts never satisfy required completeness**; they do not block
  `QUALIFIED` and are reported only in `optional_missing`.
- **Optional-failed facts** (Revision 4 / C-2-B5) are a **separate immutable collection**:
  - an optional fact that is absent → `optional_missing`;
  - an optional fact that is present but ineligible/refused → `optional_failed`;
  - the fact identity, original per-fact status, and reason codes are preserved (in `facts`
    and `diagnostics`); it is never merged with required `failed`;
  - it is never promoted to satisfy a required fact and never silently dropped;
  - it does **not** automatically block `QUALIFIED` **iff** the contract permits the
    optional fact to be omitted from the qualified valuation payload (the default for
    declared-optional facts); it remains visible in `diagnostics` and the fingerprint;
  - if an optional fact is actually consumed downstream, it must independently satisfy
    eligibility and provenance; an optional fact cannot silently become required (or vice
    versa).
- `diagnostics` never substitutes for a terminal status; it carries coherence and other
  non-terminal notes.

### 16.4 RDC-4 — Entity identity (locked)

- **Canonical CIK:** 10 ASCII digits, zero-padded (`0000320193`).
- **Accepted input:** `int` or `str` of 1..10 digits (mirrors M2 `_is_cik`). Normalize with
  `_normalise_cik` semantics (strip, zero-pad to 10); reject blank/non-digit/len>10.
- **Leading zeros:** compare **normalized** values only; never compare raw strings.
- **Accession prefix:** accessions are `NNNNNNNNNN-NN-NNNNNN` (M2 `_is_accession`); require
  `accession[:10] == normalize_cik(entity_cik)`.
- **CIK mismatch:** `REFUSED` + `ENTITY_MISMATCH` (machine-readable); the snapshot declares
  `entity_cik` explicitly (never inferred from the first fact).
- **Consolidated vs subsidiary:** different CIK ⇒ refused. Co-registrant/guarantor,
  successor/predecessor, and multi-class share structures are **explicitly unsupported in
  Phase 1** (refused), never silently permitted.

### 16.5 RDC-5 — Period type (locked)

- `period_type` is sourced **only** from
  `mapping_decision.source_definition["period_type"]` (the M3 `ConceptDefinition` snapshot).
- **Never** infer period type from labels, concept names, value shape, or unit.
- Absent / ambiguous / unsupported ⇒ per-fact `failed`; a required fact carrying it yields
  `PARTIAL` (`PERIOD_TYPE_UNPROVEN`). (Revision 4 / C-2-B3: consistent with §17.2; the
  period-type *source* rule is unchanged.)
- `DURATION` facts require `period_end` (and `period_start` when present); `INSTANT` facts
  require an as-of date; mixing types across required facts is `INCOHERENT` with
  `PERIOD_MISMATCH` (or `INSTANT_MISALIGNED` for shares).

### 16.6 RDC-6 — Period policy (locked)

- **Annual/quarterly mixing:** refused by default (`MIXED_ANNUAL_QUARTERLY`). Phase 1
  supports only `period_policy = ANNUAL_ONLY`.
- **TTM:** unsupported in Phase 1 (`TTM_UNSUPPORTED`); no heuristic.
- **Restatement conflict:** refused by default (`RESTATEMENT_CONFLICT`); "latest admissible
  wins" is Phase 2.
- **Shares:** instant fact; alignment is **exact** `period_end`/as-of equality by default;
  **no undocumented tolerance windows** (`share_asof_tolerance_days = 0`).

### 16.7 RDC-7 — `SnapshotReasonCode` (closed enum)

> **Revision 3 / C-2:** the enum is unchanged, but its **normative status assignment** is in
> **§17.2** (all 17 codes; terminal/diagnostic, status, coexistence, missing/failed/optional,
> QUALIFIED-blocking, precedence).

Every terminal refusal / partial / incoherence result carries codes from this closed enum
(free-form strings are **not** permitted as terminal codes; `detail` is free text only):

```python
class SnapshotReasonCode(str, Enum):
    NO_OBSERVATIONS          # empty input
    INVALID_CUTOFF           # cutoff not canonical UTC
    SNAPSHOT_ERROR           # internal error (fail closed)
    MISSING_REQUIRED         # a required fact was not supplied
    INELIGIBLE_REQUIRED      # a required fact is refused/ineligible
    ENTITY_MISMATCH          # CIK disagreement
    ACCESSION_CIK_MISMATCH   # accession prefix != CIK
    CIK_INVALID              # unnormalizable CIK
    PERIOD_TYPE_UNPROVEN     # period_type absent/ambiguous/unsupported
    PERIOD_MISMATCH          # duration boundaries disagree
    MIXED_ANNUAL_QUARTERLY   # annual + quarterly without policy
    INSTANT_MISALIGNED       # instant fact not aligned to period
    TTM_UNSUPPORTED          # TTM requested in Phase 1
    RESTATEMENT_CONFLICT     # conflicting restatement versions
    UNIT_MISMATCH            # incompatible units
    CROSS_ACCESSION          # cross-accession composition refused by policy
    MAPPING_NOT_AUTHORIZED   # M3 mapping missing/not accepted/not bound
```

Underlying M2/M3/M4 codes remain visible in `diagnostics` and per-fact `reason_codes`; they
are preserved, not replaced.

### 16.8 Consumer bypass inventory (mandatory)

| ID | Public path | Individual eligibility? | Snapshot qualification? | Authorizes downstream valuation? | Planned test |
|---|---|---|---|---|---|
| B1 | `resolve_cutoff_eligibility(..., require_concept_mapping=False)` | **Yes** (no mapping) | No | No | `test_bypass_b1_eligibility_without_mapping_not_qualified` |
| B2 | `resolve_cutoff_snapshot(..., require_concept_mapping=False)` | Yes (per-fact) | **No** (aggregate `ELIGIBLE` ≠ `QUALIFIED`) | No | `test_bypass_b2_m4_snapshot_not_accepted_by_gate` |
| B3 | `PitCutoffSnapshot.eligible_facts()` | Yes (subset) | No | No | `test_bypass_b3_eligible_facts_subset_rejected` |
| B4 | `qualify_fact(..., require_concept_mapping=False)` | Yes | No | No | `test_bypass_b4_qualify_fact_not_qualified` |
| B5 | `qualify_valuation_inputs(ctx)` with `require_concept_mapping=False` | Yes | No (no EBIT/entity/period) | No | `test_bypass_b5_a04_ok_not_snapshot_qualification` |
| B6 | `QualifiedInputs.ok` | — | No | **Yes today** (`ReverseDCFModel._qualification_gate`) | `test_bypass_b6_qualified_inputs_ok_rejected` |
| B7 | `ReverseDCFModel.calculate(qualification_context=None)` | — | No | **Yes today** (opt-in; status unchanged) | `test_bypass_b7_missing_context_not_qualified` |
| B8 | `analysis.verified_fact.build_production_verifier` → `models/sotp.py` | separate verifier | No (SOTP-specific) | **Yes for SOTP** | `test_bypass_b8_sotp_verifier_not_m5_qualification` |
| B9 | `price_basis_gate` / `share_basis_gate` | No | No (price basis only) | Gate only, not evidence | `test_bypass_b9_price_basis_not_evidence_qualification` |
| B10 | `SolvedEligibility.ok` | No | No (SOLVED gate) | Gate only | `test_bypass_b10_solved_eligibility_distinct` |
| B11 | caller-constructed `ValuationEvidenceContext(...)` | — | No | **Yes if passed** | `test_bypass_b11_forged_context_rejected` |

**Production consumers found (STATIC):** `analysis/valuation_qualification.py` (A04) calls
`resolve_cutoff_eligibility`; `models/reverse_dcf.py` calls `qualify_valuation_inputs` and
gates on `qualified.ok`; `models/sotp.py` uses `build_production_verifier`;
`analysis/sensitivity.py` / `analysis/scenario.py` / `models/base.py` use
`price_basis_gate`/`share_basis_gate`; `models/reverse_dcf.py` also uses
`SolvedEligibility.ok`. `resolve_cutoff_snapshot` / `eligible_facts()` have **no production
consumer** today (tests only). B8/B9/B10 are adjacent gates, not M5 qualification; Phase 1
must state they are not substitutable for `QualifiedSnapshot` (and decide whether SOTP's
verifier integrates with M5 or stays explicitly separate).

### 16.9 Phase 1 dependency plan (updated)

1. **Contract types + immutable result objects** — `SnapshotStatus` (REFUSED/PARTIAL/
   INCOHERENT/QUALIFIED only), `CoherenceKind`, `SnapshotReasonCode`, `CompositionPolicy`,
   `PeriodPolicy`, `EntityPolicy`, `HistoricalEvidenceSnapshot`, `QualifiedSnapshot`.
2. **M4 `source_sha256` identity binding** — equality with `prov.source_sha256`; mismatch →
   `CONCEPT_MAPPING_IDENTITY_MISMATCH`.
3. **Composer skeleton + required-fact completeness** — delegate to M4 with
   `require_concept_mapping=True`; empty/invalid cutoff fail closed.
4. **Entity coherence** — normalized CIK + accession-prefix check.
5. **Period coherence** — `period_type` from M3 mapping; annual/quarterly; instant shares.
6. **Aggregate status + reason codes** — exact precedence (§16.2) + closed enum (§16.7).
7. **Snapshot fingerprint** — commits to facts + mappings + cutoff + policy + entity +
   period + codes; stable across ordering/`PYTHONHASHSEED`.
8. **Consumer authorization enforcement** — sealed `QualifiedSnapshot`; `ReverseDCFModel`
   accepts only it; A04 non-qualifying or delegating.
9. **Adversarial P0/P1 tests** — §14 P0-1a…P0-7, P1-1…P1-5, plus bypass B1–B11.
10. **Mutation tests MT-1…MT-12** — each killed; byte-identical restore.
11. **Full regression** — `pytest tests/audit` (≥1415) + full suite; disclose pre-existing
    failures; golden zero-drift.

### 16.10 Revision 2 acceptance criteria

- RDC-1…RDC-7 explicitly specified (this section). ✅
- No unresolved aggregate precedence ambiguity (§16.2). ✅
- Consumer authorization has a concrete runtime enforcement design (§16.1 sealed capability
  + downstream gate). ✅
- Every identified bypass (B1–B11) has a planned test (§16.8). ✅
- CIK normalization deterministic (§16.4). ✅
- Period type has an authoritative source (§16.5). ✅
- Missing/failed/optional semantics unambiguous (§16.3). ✅
- Reason codes closed and stable (§16.7). ✅
- Phase 1 dependencies ordered (§16.9). ✅
- No production source or existing test modified (Phase 0). ✅

### 16.11 Explicitly deferred (not assumed)

1. `source_evidence_id` binding scope (observation- vs definition-scoped) — Q4a.
2. Cross-entity exceptions (co-registrant/guarantor, successor/predecessor, multi-class).
3. Shares as-of tolerance beyond exact equality.
4. TTM policy.
5. "Latest admissible restatement wins".
6. EBIT / shares / FCF concept identities and FCF arithmetic.
7. SOTP `verified_fact` integration with M5 (B8) — integrate vs explicitly separate.
8. Whether the legacy no-context `ReverseDCFModel` path should be refused outright (policy);
   Phase 1 requires only that it never claim M5 qualification.

---

## 17. Revision 3 — C-1/C-2 resolution (normative)

This section resolves the two blocking conditions from
`T18_A03_M5_ROLE_B_FINAL_CONTRACT_ACCEPTANCE.md`. It supersedes §16.1 (capability design) and
the per-code status assignment in §16.2/§16.5/§16.7 where more specific. All other RDC-1…
RDC-7 rules are retained unchanged.

### 17.1 C-1 — Forge-resistant `QualifiedSnapshot` capability (normative design)

**Design principle.** Do **not** rely on a module-private `object()` sentinel copied into a
dataclass field. Use two independent mechanisms:

1. a **private issuance token** that gates construction (only the composer can create the
   capability), and
2. an **HMAC over a deterministic content fingerprint** that binds the capability to the
   exact snapshot payload (so a copied/replaced/serialized capability cannot authorize
   different contents).

The consumer gate **re-derives and validates** both; it never trusts `isinstance` alone.

**Types (normative, proposed names).**

```python
_CAPABILITY_KEY: bytes = secrets.token_bytes(32)   # per-process, module-private, never exported
_ISSUANCE_TOKEN = object()                          # module-private construction guard

class HistoricalEvidenceSnapshot:                   # frozen, slots, init=False
    # Public classmethods create ONLY non-qualified statuses:
    #   refused(...), partial(...), incoherent(...)
    # Module-private _qualified(...) is the ONLY path that sets status=QUALIFIED;
    # it is called only by compose_snapshot().
    # No public constructor accepts a status argument.
    # __post_init__ deep-freezes facts/diagnostics (MappingProxyType + tuples).
    # fingerprint() -> deterministic SHA-256 over the canonical payload (below).

class QualifiedSnapshot:                            # final; NOT a dataclass; __slots__
    __slots__ = ("_payload", "_mac")
    # _issue(payload, *, _token) is the only constructor:
    #   token must be _ISSUANCE_TOKEN; payload.status must be QUALIFIED
    #   _mac = HMAC-SHA256(_CAPABILITY_KEY,
    #                      payload.fingerprint() + canonical(payload.cutoff, payload.entity_cik))
    # property payload -> HistoricalEvidenceSnapshot
    # __copy__ / __deepcopy__ -> self
    # __reduce__ / __reduce_ex__ -> raise TypeError
    # __setattr__ / __delattr__ -> raise
    # __init_subclass__ -> raise (no subclassing)
```

`compose_snapshot()` is the **only** caller of `_issue(...)`; it returns a
`QualifiedSnapshot` only when `status is QUALIFIED` (otherwise it returns the
`HistoricalEvidenceSnapshot` without a capability).

**Consumer gate `require_qualified(qs, *, cutoff, entity_cik)` (normative steps).**

1. `type(qs) is QualifiedSnapshot` — **exact type**, not `isinstance` (blocks subclasses).
2. `qs.payload.status is SnapshotStatus.QUALIFIED`.
3. Recompute
   `expected = HMAC(_CAPABILITY_KEY, qs.payload.fingerprint() + canonical(qs.payload.cutoff, qs.payload.entity_cik))`
   and compare with `qs._mac` using `hmac.compare_digest`.
4. Recompute `qs.payload.fingerprint()` (deterministic) and compare it to the fingerprint
   bound into the MAC (step 3 already binds it; step 4 makes the check explicit).
5. `qs.payload.cutoff == cutoff` and `qs.payload.entity_cik == entity_cik` (blocks stale
   reuse across cutoffs/entities).
6. Return the qualified facts; otherwise **fail closed** (raise/refuse).

**Authenticated canonical payload (normative schema; `PAYLOAD_SCHEMA_VERSION = "m5-snapshot-v1"`).**

The fingerprint is `SHA-256(canonicalize(payload, version=PAYLOAD_SCHEMA_VERSION))`. The MAC is
`HMAC-SHA256(_CAPABILITY_KEY, canonicalize({fingerprint, cutoff, entity_cik, schema_version}))`.
The payload is a **closed schema**: every field below is always present (`null` for absent
values); a missing/unknown field is a schema error.

Snapshot-level fields:

- `schema_version`; `entity_cik`; `cutoff`; `status`
- `required`, `optional` (sorted)
- `missing`, `failed`, `optional_missing`, `optional_failed` (sorted)
- `diagnostics` (canonically ordered)
- `reason_codes` (sorted)
- `composition_policy`, `period_policy`
- `coherence`, `coherence_detail`

Per-fact fields (for every fact in `required`/`optional`, including missing/failed):

- `name`, `concept`, `taxonomy`, `taxonomy_version`, `namespace`, `unit`, `value`
- `period_start`, `period_end`, `period_type`, `fiscal_year`, `fiscal_period`, `frame`
- `cik`, `accession_number`, `filed`, `availability_utc`, `form`, `amendment_role`
- `source_evidence_id`, `source_sha256`
- `mapping_source_qname`, `mapping_source_local_name`, `mapping_source_taxonomy`,
  `mapping_source_namespace`, `mapping_source_taxonomy_version`,
  `mapping_source_evidence_id`, `mapping_source_sha256`, `mapping_authorized`,
  `mapping_identity_bound`
- `qualification_status`, `reason_codes`, `detail`, `lineage`
- `components` (derived facts only; recursively canonicalized, ordered by name)

**Completeness rule (normative).** Any field that can affect qualification, eligibility,
provenance, identity, cutoff decisions, or downstream valuation authorization **MUST** be in
the authenticated payload. Unknown/unsupported qualification-relevant fields cause a
**fail-closed refusal** (`CANONICALIZATION_UNSUPPORTED` / `PAYLOAD_FIELD_UNKNOWN`), never
silent exclusion.

**Versioning.** `schema_version` is part of both the fingerprint and the MAC. A schema change
increments the version; the gate dispatches on it and refuses unknown versions
(`PAYLOAD_VERSION_UNSUPPORTED`). Capabilities issued under an older version are invalid
(fail-closed); there is no silent migration.

### 17.1.1 Deterministic canonicalization (normative; `CANONICALIZATION_VERSION = "m5-canon-v1"`)

The canonicalizer is **pure, deterministic, and versioned**; it never depends on `repr`,
`id`, memory addresses, iteration order, hash seeds, locale, or process state.

| Type | Normative rule |
|---|---|
| datetime | must be timezone-aware (`tzinfo`/`utcoffset()` non-None); naive → refuse; normalize to UTC; format `YYYY-MM-DDTHH:MM:SS.ffffff+00:00` (fixed microseconds) |
| date | `YYYY-MM-DD`; a datetime passed as a date is refused |
| Enum | serialize `.value` (must be `str, Enum`); unknown enum → refuse |
| float | `float.hex()`; reject NaN/inf (`math.isfinite` false) |
| int | JSON integer (no float coercion) |
| bool | JSON `true`/`false`; check `type(x) is bool` before int |
| None vs absent | schema is closed; every field present; `None` → JSON `null`; an absent field is a schema error (refuse) |
| Mapping | keys must be `str`; sort by UTF-8 byte order; reject duplicate keys; `MappingProxyType` canonicalized as a mapping |
| list / tuple | order is **significant**; canonicalize in order |
| set / frozenset | canonicalize each element, sort by canonical encoded bytes, emit as JSON array |
| str | UTF-8; Unicode **NFC**; JSON escaping per settings |
| JSON | `sort_keys=True`, `separators=(",", ":")`, `ensure_ascii=False`, `allow_nan=False`; encode UTF-8 |
| unknown type | refuse (`CANONICALIZATION_UNSUPPORTED`) |
| malformed input | refuse; never emit a partial canonical form |

**Canonicalization test obligations:** equivalent timezone-aware datetimes normalize
identically; naive datetimes rejected; enum `.value` stable; mapping order does not change the
fingerprint; set/frozenset order does not change it; list order remains significant; `None`
and absent remain distinct; NaN/inf rejected; unsupported types/malformed mappings rejected;
Unicode NFC deterministic; canonicalization-version mismatch rejected.

**Operation behavior matrix (each with an explicit test).**

| Operation | Expected behavior | Test |
|---|---|---|
| `QualifiedSnapshot(payload)` | `TypeError` — no public constructor | `test_cap_direct_construction_refused` |
| `HistoricalEvidenceSnapshot(status=QUALIFIED)` | `TypeError`/`ValueError` — `init=False`, status only via classmethods | `test_cap_public_snapshot_qualified_refused` |
| `dataclasses.replace(qs, ...)` | `TypeError` — not a dataclass | `test_cap_replace_refused` |
| `dataclasses.replace(snapshot, status=...)` | `TypeError` — `init=False` | `test_cap_snapshot_replace_refused` |
| `copy.copy(qs)` | returns `qs` (same identity) | `test_cap_copy_returns_self` |
| `copy.deepcopy(qs)` | returns `qs` (same identity) | `test_cap_deepcopy_returns_self` |
| `pickle.dumps(qs)` | `TypeError` — serialization refused | `test_cap_pickle_refused` |
| `pickle.loads(crafted)` | cannot reconstruct; gate rejects | `test_cap_unpickle_rejected` |
| `class Evil(QualifiedSnapshot)` | `TypeError` — `__init_subclass__` | `test_cap_subclass_refused` |
| `QualifiedSnapshot.__new__` + `object.__setattr__` | gate rejects (MAC mismatch / type exact) | `test_cap_new_bypass_rejected` |
| mutate `qs.payload.facts` | `TypeError` — deep-frozen | `test_cap_nested_mutation_refused` |
| swap payload | MAC mismatch | `test_cap_payload_swap_mac_mismatch` |
| stale cutoff / entity | gate rejects | `test_cap_stale_cutoff_rejected` |
| fingerprint substitution | gate recomputes → mismatch | `test_cap_fingerprint_substitution_rejected` |
| forged MAC | `compare_digest` fails | `test_cap_forged_mac_rejected` |

**Protection scope (explicit).** The capability protects against: accidental misuse, public
API construction, `dataclasses.replace`, `copy`/`deepcopy`, pickle/deserialization,
subclassing and `__new__`, mutable nested state, stale reuse, fingerprint substitution, and
ordinary consumer bypasses. It does **not** protect against arbitrary malicious Python code
running in the same process (such code can import `_CAPABILITY_KEY`, monkeypatch, or call
internals). That is explicitly out of scope; the goal is safe, non-forgeable *ordinary* use.

**Why this does not rely on the sentinel-in-dataclass pattern.** The HMAC binds the exact
payload; copying the capability does not authorize a different payload; `replace` is
unavailable (not a dataclass); pickle is refused; subclassing is refused; the gate re-derives
the MAC and fingerprint. The sentinel alone would be copied by `replace`/pickle; the HMAC
prevents content substitution.

### 17.2 C-2 — Normative reason-code → status mapping

**Status derivation (normative, evaluated in order; precedence unchanged: `REFUSED > PARTIAL >
INCOHERENT > QUALIFIED`):**

```
1. empty observations                     -> REFUSED   (NO_OBSERVATIONS)
2. invalid cutoff                         -> REFUSED   (INVALID_CUTOFF)
3. internal error                         -> REFUSED   (SNAPSHOT_ERROR)
4. declared entity CIK invalid            -> REFUSED   (CIK_INVALID)
5. cross-accession policy violation       -> REFUSED   (CROSS_ACCESSION)
6. TTM requested                          -> REFUSED   (TTM_UNSUPPORTED)
7. any required fact missing or failed    -> PARTIAL   (MISSING_REQUIRED / INELIGIBLE_REQUIRED + per-fact)
8. all required eligible, entity/period incoherent -> INCOHERENT (ENTITY_MISMATCH / PERIOD_MISMATCH /
                                                     MIXED_ANNUAL_QUARTERLY / INSTANT_MISALIGNED)
9. otherwise                              -> QUALIFIED
```

**All 17 codes (normative; none is undefined or ambiguous):**

| Code | Kind | Terminal / diagnostic | Permitted status | Coexists with | Contributes to | Blocks QUALIFIED | Precedence |
|---|---|---|---|---|---|---|---|
| `NO_OBSERVATIONS` | snapshot-policy | terminal | REFUSED | none (empty input) | — | yes | REFUSED (highest) |
| `INVALID_CUTOFF` | snapshot-policy | terminal | REFUSED | per-fact `CUTOFF_INVALID` | `failed` (all supplied facts) | yes | REFUSED |
| `SNAPSHOT_ERROR` | snapshot-policy | terminal | REFUSED | any diagnostic | — | yes | REFUSED |
| `MISSING_REQUIRED` | aggregate | terminal | PARTIAL | `INELIGIBLE_REQUIRED`, coherence diagnostics | `missing` | yes | PARTIAL |
| `INELIGIBLE_REQUIRED` | aggregate | terminal | PARTIAL | `MISSING_REQUIRED`, coherence diagnostics | `failed` | yes | PARTIAL |
| `ENTITY_MISMATCH` | coherence | terminal | INCOHERENT (all required eligible) / PARTIAL (incomplete) | `PERIOD_*` | `diagnostics`; `failed` only if a fact is rejected for it | yes | INCOHERENT (after PARTIAL) |
| `ACCESSION_CIK_MISMATCH` | per-fact | terminal | PARTIAL (required) | other per-fact codes | `failed` | yes | PARTIAL |
| `CIK_INVALID` | snapshot-policy | terminal | REFUSED | any diagnostic | — | yes | REFUSED |
| `PERIOD_TYPE_UNPROVEN` | per-fact | terminal | PARTIAL (required) | other per-fact codes | `failed` | yes | PARTIAL |
| `PERIOD_MISMATCH` | coherence | terminal | INCOHERENT | `MIXED_ANNUAL_QUARTERLY`, `INSTANT_MISALIGNED` | `diagnostics` | yes | INCOHERENT |
| `MIXED_ANNUAL_QUARTERLY` | coherence | terminal | INCOHERENT | `PERIOD_MISMATCH` | `diagnostics` | yes | INCOHERENT |
| `INSTANT_MISALIGNED` | coherence | terminal | INCOHERENT | `PERIOD_MISMATCH` | `diagnostics` | yes | INCOHERENT |
| `TTM_UNSUPPORTED` | snapshot-policy | terminal | REFUSED | any diagnostic | — | yes | REFUSED |
| `RESTATEMENT_CONFLICT` | per-fact | terminal | PARTIAL (required) | other per-fact codes | `failed` | yes | PARTIAL |
| `UNIT_MISMATCH` | per-fact | terminal | PARTIAL (required) | other per-fact codes | `failed` | yes | PARTIAL |
| `CROSS_ACCESSION` | snapshot-policy | terminal | REFUSED | any diagnostic | — | yes | REFUSED |
| `MAPPING_NOT_AUTHORIZED` | per-fact | terminal | PARTIAL (required) | other per-fact codes | `failed` | yes | PARTIAL |

**Explicit resolutions (required by Role B):**

- **`PERIOD_TYPE_UNPROVEN`** — a **per-fact** `failed` reason (period type cannot be
  established), so a required fact carrying it yields **PARTIAL**. This is consistent with
  §16.5 (Revision 4 / C-2-B3); the period-type *source* rule (§16.5) is unchanged.
- **`UNIT_MISMATCH`** — a **per-fact** `failed` reason (the fact's unit is incompatible with
  the authorized mapping) → **PARTIAL** when required.
- **`MISSING_EVIDENCE`** — a per-fact `QualificationStatus`, **not** a `SnapshotReasonCode`;
  it contributes to `missing` (required) or `optional_missing` (optional) and never appears
  as a terminal snapshot code.
- **`optional_failed`** — an optional fact that is present but refused/ineligible is recorded
  in `optional_failed` (never merged into required `failed`), with its identity, status and
  reason codes preserved and visible in `diagnostics` and the fingerprint. It does **not**
  block `QUALIFIED` when the optional fact may be omitted from the qualified payload; if it
  is actually consumed downstream it must independently satisfy eligibility/provenance.
  Required/optional classification is immutable and is part of the authenticated payload.
- **Per-fact codes and optional facts** — every per-fact code in the table below contributes
  to `failed` when the fact is **required**, and to `optional_failed` when the fact is
  **optional**; it never contributes to `missing`/`optional_missing` (those are
  `MISSING_EVIDENCE` only).
- **Empty observation set** — **REFUSED** with `NO_OBSERVATIONS`.
- **PARTIAL combined with coherence diagnostics** — status is **PARTIAL** (precedence);
  coherence codes are retained in `diagnostics` and never promote the snapshot.
- **Entity status contradiction (RDC-4 vs §16.2)** — `ENTITY_MISMATCH` is a **coherence**
  code: **INCOHERENT** when all required facts are individually eligible, **PARTIAL** when
  any required fact is missing/failed. `CIK_INVALID` (declared entity unusable) remains
  **REFUSED**. RDC-4's normalization/accession-binding rules are unchanged; only its
  status sentence is superseded by this normative mapping.
- **All 17 codes are terminal-contributing.** None is diagnostic-only; free-text `detail`
  and the underlying M2/M3/M4 codes are diagnostic, not terminal.

### 17.3 Test obligations added (Revision 4 / C-1-B1, C-1-B2, C-2-B5, Test-B6)

Every test asserts the **actual resulting snapshot** (`status`, `missing`/`failed`/
`optional_missing`/`optional_failed`, `diagnostics`, fingerprint/MAC change, gate
authorization), not helper constants.

**A. Capability construction/operation (15, §17.1):** `test_cap_direct_construction_refused`,
`test_cap_public_snapshot_qualified_refused`, `test_cap_replace_refused`,
`test_cap_snapshot_replace_refused`, `test_cap_copy_returns_self`,
`test_cap_deepcopy_returns_self`, `test_cap_pickle_refused`, `test_cap_unpickle_rejected`,
`test_cap_subclass_refused`, `test_cap_new_bypass_rejected`, `test_cap_nested_mutation_refused`,
`test_cap_payload_swap_mac_mismatch`, `test_cap_stale_cutoff_rejected`,
`test_cap_fingerprint_substitution_rejected`, `test_cap_forged_mac_rejected`.

**B. Fingerprint completeness (C-1-B1).** Each qualification-relevant mutation must change the
fingerprint and invalidate the MAC; a metadata-only change that does **not** affect
qualification must not (control):
`test_fp_changed_concept_identity`, `test_fp_changed_taxonomy`,
`test_fp_changed_taxonomy_version`, `test_fp_changed_namespace`, `test_fp_changed_unit`,
`test_fp_changed_value`, `test_fp_changed_period_start_end`, `test_fp_changed_period_type`,
`test_fp_changed_fiscal_year_period_frame`, `test_fp_changed_cik`,
`test_fp_changed_accession_number`, `test_fp_changed_filed_date`,
`test_fp_changed_availability_utc`, `test_fp_changed_form`,
`test_fp_changed_amendment_role`, `test_fp_changed_source_evidence_id`,
`test_fp_changed_source_sha256`, `test_fp_changed_mapping_identity`,
`test_fp_changed_required_optional_classification`, `test_fp_changed_reason_codes`,
`test_fp_changed_diagnostics`, `test_fp_changed_optional_failed`,
`test_fp_changed_missing_failed_optional_missing`, `test_fp_changed_cutoff`,
`test_fp_changed_entity_cik`, `test_fp_changed_composition_period_policy`,
`test_fp_changed_coherence`, `test_fp_metadata_only_change_does_not_change_fingerprint`,
`test_fp_every_qualification_relevant_mutation_invalidates_mac` (parametrized).

**C. Canonicalization (C-1-B2):** `test_canon_equivalent_tz_datetimes_identical`,
`test_canon_naive_datetime_rejected`, `test_canon_date_format`,
`test_canon_enum_value_stable`, `test_canon_mapping_order_independent`,
`test_canon_set_order_independent`, `test_canon_list_order_significant`,
`test_canon_none_vs_absent_distinct`, `test_canon_nan_inf_rejected`,
`test_canon_unsupported_type_rejected`, `test_canon_malformed_mapping_rejected`,
`test_canon_unicode_nfc_deterministic`, `test_canon_version_mismatch_rejected`,
`test_canon_pure_no_repr_id_dependence` (subprocess / different `PYTHONHASHSEED`),
`test_canon_float_hex`, `test_canon_bool_vs_int_distinct`.

**D. MAC and issuance:** `test_mac_reuse_against_different_payload_rejected`,
`test_token_reuse_outside_composer_rejected`, `test_key_lifecycle_capability_lifetime`,
`test_forged_mac_rejected`, `test_altered_payload_rejected`,
`test_schema_version_unknown_rejected`, `test_capability_invalid_after_schema_version_change`.

**E. Optional semantics (C-2-B5):** `test_optional_missing_plus_required_missing`,
`test_optional_failed_plus_all_required_eligible`,
`test_optional_failed_plus_required_failed`, `test_optional_failed_not_consumed_downstream`,
`test_optional_failed_consumed_downstream_must_qualify`,
`test_required_optional_classification_mutation_invalidates_capability`,
`test_optional_failed_preserved_in_diagnostics_and_fingerprint`,
`test_optional_failed_not_merged_with_required_failed`.

**F. Reason-code derivation (C-2):** `test_status_mapping_covers_all_17_codes`,
`test_status_mapping_every_code_has_exactly_one_status`,
`test_status_mapping_every_code_exercised_through_derivation`,
`test_status_mapping_refused_precedence`,
`test_status_mapping_partial_keeps_coherence_diagnostics`,
`test_status_mapping_entity_mismatch_incoherent_when_all_eligible`,
`test_status_mapping_entity_mismatch_partial_when_incomplete`,
`test_status_mapping_period_type_unproven_partial`,
`test_status_mapping_unit_mismatch_partial`,
`test_status_mapping_accession_cik_mismatch_partial`,
`test_status_mapping_empty_refused_no_observations`,
`test_status_mapping_missing_evidence_not_a_snapshot_code`,
`test_status_mapping_mixed_multiple_reason_codes`,
`test_status_mapping_no_undefined_status_for_any_combination`,
`test_status_mapping_required_vs_optional_contribution`,
`test_status_mapping_missing_and_failed_distinct`.

### 17.4 Preservation confirmation

RDC-1…RDC-7 and all previously accepted rules are retained. Revision 4 changes only:

- **C-1-B1:** the authenticated payload schema is now complete (§17.1), with a closed-schema
  completeness rule, `PAYLOAD_SCHEMA_VERSION`, and fail-closed handling of unknown fields.
- **C-1-B2:** a normative deterministic canonicalization algorithm (§17.1.1) with
  `CANONICALIZATION_VERSION`.
- **C-2-B3:** §16.5 now yields PARTIAL for `PERIOD_TYPE_UNPROVEN` (consistent with §17.2);
  the period-type source rule is unchanged.
- **C-2-B4:** `MISSING_EVIDENCE` is removed from the §2.2 `SnapshotStatus` enum (per-fact only).
- **C-2-B5:** `optional_failed` is defined as a separate immutable collection (§16.3/§17.2).
- **Test-B6:** the expanded test obligations in §17.3.

Unchanged: CIK normalization and accession-prefix binding; period-type source;
annual/quarterly refusal; shares exact-date alignment; restatement conflict refusal; TTM
unsupported; required-vs-optional semantics; B1–B11 bypass inventory; deferred-risk
boundaries; EBIT/shares/FCF concept identities remain explicitly deferred; SOTP/legacy
ReverseDCF remain explicitly non-M5-qualified.
