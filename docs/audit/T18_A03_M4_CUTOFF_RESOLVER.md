# T18-A03-M4 — Point-in-Time Cutoff Resolver

Status: **IMPLEMENTATION COMPLETE — AWAITING INDEPENDENT REVIEW**
Module: `data/pit_cutoff_resolver.py`
Tests: `tests/audit/test_t18_a03_m4_cutoff_integrity.py`,
`tests/audit/test_t18_a03_m4_cutoff_mutations.py`

M4 is an independent, fail-closed PIT *eligibility* layer. It answers one
question — "was this already-extracted filing fact publicly usable at this
historical cutoff?" — and changes no production valuation, no SOLVED logic, no
M2/M3 behaviour. It is imported by no production module.

---

## 1. Data flow and what each prior layer already guarantees

```
SEC raw evidence (M1, content-addressed, write-once)
  → filing facts (M2: SecProvenance + FilingFactObservation, availability floor)
  → concept resolution (M3: ConceptIdentity + MappingDecision EXACT/ACCEPTED)
  → PIT cutoff eligibility (M4: this module)
```

Guaranteed upstream (M4 does **not** re-invent, but re-verifies independently):

| Concern | Owner | M4 stance |
|---|---|---|
| provenance field validity (cik/accession/form/concept/unit/source/sha) | M2 `SecProvenance.issues()` | re-calls it; any issue → REFUSED |
| value finite, bool excluded | M2 `_value_issue` | re-implements locally (no private import) |
| period_end ≠ filed; filed ≥ period_end | M2 `SecProvenance.issues()` | re-calls it |
| conservative availability floor from `filed` | M2 `availability_for()` policy fn | **re-verifies the floor itself** |
| availability present + aware | M2 | re-verifies |
| amendment role classifiable | M2 `classify_form` | re-calls it |
| concept authorization (EXACT/ACCEPTED) | M3 `MappingDecision` | consumes optionally; non-accepted → REFUSED |

M4 adds the one thing none of the above does: a **cutoff-relative** verdict with
an explicit, inclusive absolute-time boundary, deterministic conflict handling,
and audit evidence.

## 2. Input contract

`resolve_cutoff_eligibility(observation, cutoff, *, m2_eligibility=None,
mapping_decision=None, policy=CONSERVATIVE_NEXT_UTC_DAY,
require_concept_mapping=False) -> PitObservationVerdict`

`resolve_cutoff_snapshot(observations, cutoff, *, m2_eligibility=None,
mapping_decisions=None, policy=..., require_concept_mapping=False)
-> PitCutoffSnapshot`

- `observation` must be a genuine `data.filing_facts.FilingFactObservation`
  whose `.provenance` is a genuine `SecProvenance`. No duck typing.
- `cutoff` must be a `datetime`, timezone-aware, convertible to UTC.
- `m2_eligibility` (optional) must be a genuine M2 `EligibilityResult`.
- `mapping_decision` (optional) must be a genuine M3 `MappingDecision`.
- `policy` must be a genuine `FilingAvailabilityPolicy` or an exact `str` equal
  to a member value.
- `m2_eligibility` / `mapping_decisions` (snapshot) are mappings keyed by
  `accession_number`.

## 3. Cutoff time semantics (the core)

- Cutoff is **rejected** if it is missing, not a `datetime`, naive (no
  `utcoffset`), a hostile subclass whose `utcoffset()` raises, or not
  convertible to UTC. No default to UTC, no local time, no "now".
- All instants are normalised to a **plain base `datetime` in `timezone.utc`**
  before any comparison, so a hostile subclass cannot alter ordering. Comparison
  is absolute-time with microsecond precision.
- Boundary is **inclusive**: `availability <= cutoff` ⇒ time-qualified.
  `availability > cutoff` ⇒ `INELIGIBLE` (`FUTURE_INFORMATION`).
- **Period end is never a filing date or an availability instant.** `filed ==
  period_end` is refused by provenance validation (`PERIOD_END_SUBSTITUTED`);
  M4 never substitutes `period_end` for `filed` or `availability`.
- Availability must be present, aware, and **≥ the conservative floor**
  recomputed from `filed` under the same policy (`availability_for`). A caller's
  aware-but-forged early instant is refused (`AVAILABILITY_BEFORE_FILING`). If
  the floor cannot be established (tz database unavailable) the fact is refused
  (`AVAILABILITY_UNRESOLVABLE`) — never guessed.
- DST is handled by the IANA rules inside `availability_for`; M4 only ever
  compares the resulting UTC instants.

## 4. Filing / accession / amendment handling

- Identical duplicates (same accession **and** same value) collapse to one.
- Same accession, differing value → `DUPLICATE_ACCESSION_CONFLICT` → REFUSED.
- Different accessions, differing value → `CONFLICTING_FILINGS` → REFUSED.
- Different accessions, same value → `MULTIPLE_OBSERVATIONS` → REFUSED
  (owning filing is ambiguous; never silently pick one).
- An amendment is treated as a **separate event**. M4 never assumes a `/A`
  amends a particular fact and never infers original↔amendment inheritance.
- A **future** amendment (availability > cutoff) is `INELIGIBLE` and is excluded
  from the candidate set used to select a fact, so it cannot leak into an
  earlier snapshot. An available original remains `ELIGIBLE` on its own evidence.
- An amendment available at the cutoff with a differing value is a genuine
  conflict → REFUSED (no "prefer the latest" look-ahead).

## 5. Conflict policy

Conflict is decided only among observations that are **time-qualified at the
cutoff**. Only exact (accession, value) duplicates are equivalent. Equal value
across distinct filings is **not** evidence of equivalence. Conflicts retain the
full candidate evidence and a stable reason code. Input order never affects the
status, reason codes, candidate ordering, or fingerprint.

## 6. Output evidence

`PitObservationVerdict` (one observation): status, sorted reason codes,
identity (concept/unit/period_end/accession/form/filed/availability UTC), the
normalised cutoff, M2 eligibility result + codes, M3 mapping status, per-check
results, policy version; `as_dict()` is JSON-safe; `fingerprint()` hashes the
full payload.

`PitCutoffDecision` (one concept/unit/period key): status, sorted codes,
selected verdict (or None), all candidate verdicts (with their own statuses),
cutoff, policy version.

`PitCutoffSnapshot`: aggregate status, sorted codes, cutoff, per-key decisions,
policy version. `eligible_facts()` returns the selected eligible verdicts.

`fingerprint()` covers cutoff, policy version, every decision, every candidate,
every reason code and the selected identity — so it cannot be narrowed without
changing the observable fingerprint.

## 7. Status semantics

- `ELIGIBLE` — every provenance/time/identity/conflict check passed and the
  evidence proves the fact was public at the cutoff.
- `INELIGIBLE` — the evidence proves the fact was **not** yet public at the
  cutoff (availability after the cutoff).
- `REFUSED` — input missing/typed wrong, ambiguous time semantics, source
  conflict, or eligibility cannot be proven.

`REFUSED` is never downgraded to `INELIGIBLE`, and neither is ever downgraded to
`ELIGIBLE`.

## 8. Reason codes

Reused (stable strings from M2/PIT): `FUTURE_INFORMATION`, `AVAILABILITY_MISSING`,
`AVAILABILITY_BEFORE_FILING`, `AVAILABILITY_UNRESOLVABLE`,
`AVAILABILITY_POLICY_INVALID`, `NAIVE_TIMESTAMP`, `UNKNOWN_PUBLICATION_TIME`,
`AMENDMENT_SCOPE_UNKNOWN`, `DUPLICATE_ACCESSION_CONFLICT`,
`CONFLICTING_FILINGS`, `MULTIPLE_OBSERVATIONS`, `PERIOD_END_SUBSTITUTED`,
`FILING_DATE_MISSING`, `FILING_DATE_INVALID`, `SOURCE_PROVENANCE_MISSING`,
`DATA_VERSION_MISSING`, `VALUE_MISSING`, `VALUE_NON_FINITE`.

New M4 codes (documented, each with positive+negative tests):

| code | trigger |
|---|---|
| `CUTOFF_INVALID` | cutoff missing / not a datetime / naive / hostile / not UTC-convertible |
| `OBSERVATION_INVALID` | input is not a genuine M2 observation/provenance |
| `POLICY_INVALID` | `policy` argument is not a recognised policy |
| `M2_REFUSED` | supplied M2 `EligibilityResult` is not eligible |
| `CONCEPT_MAPPING_INVALID` | supplied `MappingDecision` is not a genuine M3 object |
| `CONCEPT_MAPPING_NOT_ACCEPTED` | M3 status is AMBIGUOUS/REFUSED |
| `CONCEPT_MAPPING_MISSING` | mapping required (`require_concept_mapping`) but absent |
| `AMENDMENT_UNCERTAIN` | amendment evidence present but its relationship cannot be proven |

## 9. Determinism and immutability

All output dataclasses are frozen and store only primitives/strings/tuples.
`as_dict()` returns fresh copies. Mutating the caller's observation, the input
list, the policy, or a returned dict cannot change an already-built decision or
its fingerprint. Decisions are sorted by `(concept, unit, period_end, accession)`;
reason codes are sorted by value.

## 10. Explicit non-goals

M4 does not fetch, reconstruct, backfill, or infer. It does not touch WACC/ERP/
beta/growth/multiple, the Reverse DCF, SOLVED status, Telegram output, or any
production valuation path. It emits only a PIT eligibility decision and its
evidence.

---

## 11. Results

- **M4 adversarial tests:** 85 passed (`test_t18_a03_m4_cutoff_integrity.py`,
  groups A–H).
- **M4 mutation tests (patch-based):** 8 passed
  (`test_t18_a03_m4_cutoff_mutations.py`).
- **M4 total:** 93 passed.
- **M2 + M3 regression:** 508 passed (`tests/audit/test_t18_a03_m2_*.py` +
  `tests/audit/test_t18_a03_m3_*.py`).
- **Full suite (`tests/`):** **3609 passed, 7 skipped** (was 3516 before M4;
  +93 = the new M4 tests). See §13 for the separately-disclosed pre-existing
  `scripts/test_phase1_refactoring.py::test_share_count` collection/setup error,
  which is **not** counted as a pass and is unrelated to M4.
- **Lint:** `ruff check --select E4,E7,E9,F` (the project's documented default
  scope) — all checks passed on the module and both test files.

## 12. Real source-level mutation verification

Each mutant was applied to the **real** `data/pit_cutoff_resolver.py`, the M4
suites were run, the mutant was killed, and the module was restored
**byte-identically** (sha256
`4e0a2e41289b627d86490e35b9c80d2bdd0358d8a72bdd1ae7e147db25f153ac`). All eight
mutants were killed:

| # | mutant | effect | killed by |
|---|---|---|---|
| M1 | boundary `<=` → `<` | equal-to-cutoff fact becomes INELIGIBLE | 3 tests fail |
| M2 | remove M2 availability floor | forged-early availability accepted | 2 tests fail |
| M3 | future amendment participates in conflict | future amendment leaks/refuses | 3 tests fail |
| M4 | remove conflict rejection | conflicting value silently chosen | 6 tests fail |
| M5 | accept a naive cutoff (assume UTC) | naive cutoff no longer refused | 3 tests fail |
| M6 | remove observation runtime-type guard | malformed input not refused | 8 tests fail |
| M7 | candidate key ignores identity (constant) | input order changes fingerprint | 2 tests fail |
| M8 | narrow fingerprint (drop cutoff recursively) | two cutoffs share a fingerprint | 2 tests fail |

This is recorded separately from the patch/mock mutation suite (§11); the two are
not conflated.

## 13. Known limitations and unresolved risks

- **Pre-existing, unrelated test error (disclosed, not counted as a pass):**
  `scripts/test_phase1_refactoring.py::test_share_count` raises a pytest
  collection/setup error (`fixture 'ticker' not found`) present before M4 at
  `a588330`. M4 does not touch it. The full suite is therefore **not** "0 errors";
  it is 3609 passed, 7 skipped, **plus** that one pre-existing error outside
  `tests/`.
- **Availability precision is bounded by EDGAR's date-only `filed`.** The
  conservative floor is end-of-filing-day in US/Eastern; a fact is never treated
  as public before that. This can make a fact INELIGIBLE at a cutoff that falls
  inside the filing day even if it was filed that morning — conservative by
  design, never early.
- **No intraday publication feed.** M4 does not fetch or infer an intraday
  filing time; if one is not present in the input, the conservative floor is
  used.
- **Timezone database dependency.** If the IANA US/Eastern rules are unavailable
  at runtime, `availability_for` returns ``None`` and M4 refuses the fact
  (`AVAILABILITY_UNRESOLVABLE`); it never substitutes a fixed offset.
- **Amendment linkage is not inferred.** M4 treats each accession independently.
  It will not claim a `/A` amends a specific earlier fact; a same-period,
  same-value multi-filing set is refused as ambiguous rather than resolved.

## 14. What M4 cannot prove

- That a filing actually exists or says what the observation claims (M4 does not
  fetch EDGAR; M1/M2 own acquisition and extraction).
- That a concept mapping is economically correct (M3 owns that; M4 only consumes
  its EXACT/ACCEPTED verdict when supplied).
- That a fact was public at an instant finer than the conservative floor.
- That the historical dataset is complete, or that any ticker can be SOLVED.
  **M4 passing does not imply the historical dataset is complete or that any
  stock can be SOLVED.**

## 15. Scope confirmation

Touches only `data/pit_cutoff_resolver.py`, the two M4 test files, and M4/agent-
state documentation. No M5, no production valuation integration, no WACC/ERP/
beta/growth/multiple change, no Reverse DCF change, no SOLVED change, no Telegram
change, no new external data source, no historical backtest, no PR, no force, no
reset. `main` remains unchanged at `730702d772c56c3ec1150dce4a79f58e9afcb76d`.
