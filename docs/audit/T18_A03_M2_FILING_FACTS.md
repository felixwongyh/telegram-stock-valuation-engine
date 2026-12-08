# T18-A03-M2 — Filing-Dated Fact Extraction

Status: **M2 complete, awaiting independent review.** Scope: extract
filing-dated facts from an as-filed SEC `companyfacts` payload, preserve full
provenance, keep period end / filing date / availability strictly apart, treat
amendments as separate events, and refuse (never silently resolve) duplicates,
conflicts and malformed data. This micro-task does **not** resolve concepts (M3),
assemble a PIT cutoff snapshot or decide valuation eligibility (M4), or touch
SOLVED / valuation logic.

Operating principle: 宁可少一只 SOLVED，也不能多一只错误的 SOLVED.

Module: `data/filing_facts.py` (imported by no production valuation module).
Tests: `tests/audit/test_t18_a03_m2_filing_facts.py` (adversarial),
`tests/audit/test_t18_a03_m2_filing_facts_mutations.py` (mutation).

## 1. What M2 guarantees

1. **A fact is dated by its filing date, never its period end.** Availability is
   derived only from `filed`. A period-end substitution (`filed == end`) is
   refused with `PERIOD_END_SUBSTITUTED`; `filed < end` is refused with
   `FILING_DATE_BEFORE_PERIOD_END`.
2. **A fact cannot be used before its filing became public.**
   `check_eligibility` refuses a fact whose availability is after the information
   cutoff (`FUTURE_INFORMATION`), and refuses a missing/naive cutoff. Availability
   is **validated against the filing evidence**, not merely its timezone: a
   caller-supplied instant earlier than the conservative filing-derived floor is
   refused (`AVAILABILITY_BEFORE_FILING`), missing availability is refused
   (`AVAILABILITY_MISSING`), and when the floor cannot be established (e.g. the
   timezone database is unavailable) the fact is refused
   (`AVAILABILITY_UNRESOLVABLE`) rather than guessed (FIX1).
3. **Amendments are separate filing events.** An amending form (`*/A`) is a new
   observation with its own accession and availability. The original is
   preserved. An amendment is not propagated to a concept it does not restate.
4. **Conflicts are surfaced, not resolved.** Duplicate-accession conflicts,
   conflicting filings, and same-value-multiple-filing ambiguity are refused with
   explicit codes; every candidate is preserved.
5. **Provenance is complete or the fact is refused.** CIK, accession, form,
   filing date, period end, fiscal year/period, concept, unit, source evidence
   id and SHA-256 are required.
6. **Fail-closed on malformed input.** Missing/invalid filing date, malformed
   accession, unclassifiable form, non-finite value, malformed payload shape and
   malformed runtime types never become valid observations.

## 2. Data model

### `SecProvenance` (frozen)
`cik`, `accession_number`, `form`, `filed` (date), `period_end` (date),
`concept`, `unit`, `source_evidence_id`, `source_sha256` (64-hex), and optional
`taxonomy`, `fiscal_year`, `fiscal_period`, `period_start`, `frame`.
`.issues()` returns every provenance defect. `.amendment_role` classifies the
form.

### `FilingFactObservation` (frozen)
`provenance: SecProvenance`, `value: float`, `availability: datetime|None`,
`availability_policy`. `.issues()` = provenance issues + value guard +
naive-availability guard + amendment-role guard. `.ok` is `not issues()`.
`.canonical_hash()` is a deterministic SHA-256 of the canonical JSON rendering.

### `FilingAvailabilityPolicy`
`CONSERVATIVE_NEXT_UTC_DAY` — the only policy. A date-only `filed` value maps to
the **end of the filing day in US Eastern**, expressed in UTC. This is the last
instant the fact could have become public on that date, so availability is never
earlier than the true publication. DST-correct: filed 2023-07-03 (EDT) →
2023-07-04T04:00Z; filed 2023-01-03 (EST) → 2023-01-04T05:00Z. An explicit,
timezone-aware `filing_timestamp` (when a submissions feed supplies one) is used
verbatim; a naive one yields no availability (refused).

### Result / resolution objects (frozen)
- `FilingFactExtraction` — `cik`, admissible `observations`, `refusals`.
- `FilingFactRefusal` — `code`, `detail`, and locating context (concept, unit,
  accession, period_end, sub-issues).
- `ResolvedFact` — per (concept, unit, period_end): either one admissible
  `observation` or a non-empty `issues` tuple; `candidates` always preserved.
- `EligibilityResult` / `EligibleFact` — per-observation cutoff verdict.

## 3. Reason-code inventory (`FilingFactReasonCode`)

| Code | Meaning |
|---|---|
| `CIK_MISSING` / `CIK_INVALID` | CIK absent / not 1..10 digits (or payload mismatch) |
| `ACCESSION_MISSING` / `ACCESSION_MALFORMED` | accession absent / not `NNNNNNNNNN-NN-NNNNNN` |
| `FORM_MISSING` | form absent |
| `CONCEPT_MISSING` / `UNIT_MISSING` | concept / unit absent (or payload shape broken) |
| `SOURCE_EVIDENCE_MISSING` | source evidence id absent |
| `SOURCE_SHA256_MISSING` / `SOURCE_SHA256_MALFORMED` | digest absent / not 64 lowercase hex |
| `VALUE_MISSING` / `VALUE_NON_FINITE` | value non-numeric / NaN or ±inf |
| `PERIOD_END_MISSING` / `PERIOD_END_INVALID` | period end absent / not a date |
| `FILING_DATE_MISSING` / `FILING_DATE_INVALID` | filing date absent / not a valid ISO date |
| `FILING_DATE_BEFORE_PERIOD_END` | filed precedes period end |
| `PERIOD_END_SUBSTITUTED` | filed equals period end (period end substituted) |
| `NAIVE_TIMESTAMP` | availability / cutoff not timezone-aware |
| `UNKNOWN_PUBLICATION_TIME` | availability or cutoff unknown |
| `FUTURE_INFORMATION` | availability after the information cutoff |
| `AVAILABILITY_MISSING` | availability absent — fact cannot be proven public (FIX1) |
| `AVAILABILITY_BEFORE_FILING` | availability earlier than the filing-derived floor — forged/inconsistent (FIX1) |
| `AVAILABILITY_POLICY_INVALID` | `availability_policy` is not a recognised policy at runtime (FIX1) |
| `AVAILABILITY_UNRESOLVABLE` | conservative availability could not be established, e.g. tz db missing (FIX1) |
| `AMENDMENT_SCOPE_UNKNOWN` | form cannot be classified original/amendment |
| `DUPLICATE_ACCESSION_CONFLICT` | same accession reports differing values |
| `CONFLICTING_FILINGS` | different filings report differing values |
| `MULTIPLE_OBSERVATIONS` | distinct filings report the same value (ambiguous ownership) |

## 4. Amendment semantics

- `classify_form`: `*/A` → `AMENDMENT`; a known primary form → `ORIGINAL`;
  anything else → `UNKNOWN` (refused, never assumed original).
- Original and amendment are separate `FilingFactObservation`s with distinct
  accessions and availabilities.
- An amendment restating one concept does **not** alter another concept's
  availability. Test `test_amendment_one_concept_does_not_propagate_to_another`
  pins this.
- A later amendment is not leaked into an earlier snapshot: at a cutoff between
  the two filings, the original is eligible and the amendment is explicitly
  `FUTURE_INFORMATION` (test `test_later_amendment_does_not_leak_into_earlier_snapshot`).

## 5. Conflict semantics (`resolve_observations`)

Grouped by `(concept, unit, period_end)`:

| Situation | Outcome |
|---|---|
| Any inadmissible sibling in the group | refused with that sibling's issues |
| Same accession, differing values | `DUPLICATE_ACCESSION_CONFLICT` (refused) |
| Same accession, same value (dup row) | collapses to one admissible fact |
| Different filings, differing values | `CONFLICTING_FILINGS` (refused) |
| Different filings, same value | `MULTIPLE_OBSERVATIONS` (refused) |
| One distinct (accession, value) | admissible |

No path prefers a later filing over an earlier one; that would be look-ahead.

## 6. Test results

- Adversarial: `tests/audit/test_t18_a03_m2_filing_facts.py` — **90 passed**
  (67 original + 23 FIX1).
- Mutation: `tests/audit/test_t18_a03_m2_filing_facts_mutations.py` — **14 passed**
  (10 original + 4 FIX1).
- Combined M2: **104 passed**.

### Guard load-bearing verification (source mutation)

Each guard was disabled at the source and the adversarial suite re-run; every
removal produced a failure (so no guard is dead):

| Guard disabled | Result |
|---|---|
| `filed == period_end` refusal | 1 failed |
| `filed is None` refusal | 1 failed |
| malformed accession refusal | 1 failed |
| unclassifiable form refusal | 1 failed |
| naive availability refusal | 1 failed |
| `availability > cutoff` refusal | 1 failed |
| duplicate-accession conflict refusal | 1 failed |
| conflicting-filings refusal | 1 failed |
| non-finite value guard (consolidated `_value_issue`) | 1 failed |
| `filed < period_end` refusal | 1 failed |
| availability derived from `filed` (not `period_end`) | 1 failed |
| invalid filing-date parse refusal | 1 failed |
| multiple-observations guard | 1 failed |

FIX1 availability-integrity guards (each disabled at the source; relevant tests
fail):

| Guard disabled | Result |
|---|---|
| availability `>=` filing-derived floor (forged early) | tests fail |
| availability present (missing refused) | tests fail |
| `availability_policy` runtime type valid | tests fail |
| tz-unavailable → refuse (no UTC-midnight fallback) | tests fail |

The non-finite value check was originally duplicated in the extractor and the
observation; that produced an *equivalent mutant* (removing one left the other
masking it). It was consolidated into a single `_value_issue` helper so the guard
is a single, load-bearing point.

## 7. Adversarial test inventory

Filing date later than period end (normal, accepted); filing date equals period
end (refused); filing date before period end (refused); missing filing date
(refused); invalid/impossible/datetime filing date (refused); duplicate accession
same value (collapses); duplicate accession differing value (refused); original
followed by amendment (both preserved, distinct availability); amendment affecting
one concept not another (no propagation); conflicting filings (refused); multiple
observations same concept/period (refused); future filing relative to cutoff
(`FUTURE_INFORMATION`); same period end different filing dates (both tracked);
later amendment must not leak into an earlier snapshot (amendment ineligible);
malformed provenance (CIK/accession/form/sha/evidence); malformed runtime types
(payload not mapping, entry not mapping, units not list, NaN/inf/bool/str value);
naive cutoff and naive availability refused; availability DST correctness.

## 8. Full suite

`python -m pytest -q` (all deps installed: numpy 2.5.5, pandas 3.1.1,
scipy 1.18.1, yfinance 1.8.0, pytest 9.2.0, httpx 0.28.1):

**3096 passed, 25 skipped, 1 error** in ~81s (post-FIX1).

- The single **error** is pre-existing and unrelated to M2:
  `scripts/test_phase1_refactoring.py::test_share_count` — pytest reports
  `fixture 'ticker' not found` (a standalone script test using an undefined
  fixture). It errors identically without the M2 files, so it is not caused by M2
  or FIX1.
- M2 contributes 104 passing tests (90 adversarial + 14 mutation) to the total.
- No M2 test errors or fails.
- (`requests` must be installed for `tests/test_freeze_miss_refusal.py`; that is an
  environment dependency, not a code change.)

## 9. Known limitations

- **Availability is conservative, not exact.** SEC exposes a filing *date*; M2
  maps it to end-of-day US/Eastern. This may treat a fact as public up to ~24h
  later than it truly was — safe (never early), but it can make a backtest
  slightly less complete near the boundary. When a real intraday
  `filing_timestamp` is available it should be supplied.
- **No concept resolution.** Facts are keyed by raw XBRL concept; mapping to
  metrics is M3.
- **No snapshot assembly / valuation eligibility.** M2 classifies eligibility per
  observation; choosing among multiple eligible facts at a cutoff is M4.
- **`MULTIPLE_OBSERVATIONS` is conservative.** Two filings reporting the same
  value are refused rather than merged; a caller that can prove identity may
  relax this in M4, but not here.
- **Fixtures are synthetic.** No live-SEC probe (carried to M5, read-only).
- **Companyfacts only.** Dimensioned facts live in the filing's XBRL instance
  (see `sec_segment_xbrl`), not the consolidated companyfacts API; M2 parses the
  consolidated shape only.

## 10. Recovery instructions

- Module: `data/filing_facts.py`. Tests:
  `tests/audit/test_t18_a03_m2_filing_facts*.py`.
- Run M2 tests: `python -m pytest tests/audit/test_t18_a03_m2_filing_facts.py
  tests/audit/test_t18_a03_m2_filing_facts_mutations.py -q`.
- The module imports only the standard library (plus `zoneinfo`), so it runs
  without the valuation dependency stack.
- If a guard must change, re-run the source-mutation check (disable the guard,
  confirm a test fails) before accepting the change.

## 11. FIX1 — availability integrity remediation

Independent review of M2 raised two blocking findings, both about availability
being trusted without cross-checking the filing evidence.

### Finding A — forged / inconsistent availability (fixed)

Defect: `FilingFactObservation.issues()` only checked that `availability` was
timezone-aware; it did not check that it was consistent with `provenance.filed`.
`check_eligibility()` trusted the supplied availability. A manually constructed
observation could therefore claim a 2024 filing date with a 2023 availability and
pass an earlier cutoff.

Fix: a single authoritative guard `_availability_issue(observation)` now runs
inside `issues()` (so `.ok`, `.validate()`, `check_eligibility()` and extraction
all inherit it). It enforces, in order:

1. `availability_policy` is a recognised policy at runtime — unknown strings,
   `None` and arbitrary objects are refused with `AVAILABILITY_POLICY_INVALID`
   (never an uncaught exception). A plain string equal to a member value is
   coerced; dataclasses do not enforce types.
2. `availability` is present — else `AVAILABILITY_MISSING` (never a valid
   observation with `availability=None`).
3. `availability` is timezone-aware — else `NAIVE_TIMESTAMP`.
4. `availability >= availability_for(filed, policy=policy)` — else
   `AVAILABILITY_BEFORE_FILING`. The conservative floor is a *minimum*: a later,
   more precise availability is accepted; an earlier one is refused.

When the floor itself cannot be computed the observation is refused with
`AVAILABILITY_UNRESOLVABLE`, never accepted. `check_eligibility()` no longer
re-derives availability checks; it relies on this single validator and adds only
the cutoff comparison, so the two cannot drift.

### Finding B — unsafe timezone fallback (fixed)

Defect: `availability_for()` fell back to next-day 00:00 UTC when
`America/New_York` could not be loaded. That instant can be 4–5 hours earlier than
end-of-filing-day in US Eastern, violating the conservative guarantee.

Fix: the fallback is removed. When the tz rules cannot be established,
`availability_for()` returns `None` (unresolvable); `extract_facts()` refuses the
fact with `AVAILABILITY_UNRESOLVABLE`. No UTC, fixed-offset, EST or EDT
substitution is made. Normal DST-aware behaviour is unchanged (verified: EDT vs
EST end-of-day mapping).

### FIX1 tests

- Adversarial (23): forged early rejected; equal-to-floor accepted; later
  accepted; one-second-before-floor rejected; missing rejected by observation and
  eligibility; naive rejected; malformed policy runtime types
  (`None`/`str`/`int`/`float`/`object`/`list`) rejected cleanly and serialisation
  never raises; forged early cannot pass an earlier cutoff; tz-unavailable →
  `None` (never UTC midnight), extraction refuses, observation not ok, eligibility
  refuses; DST behaviour preserved.
- Mutation (4): each disables the actual guard (A1 floor, A2 present, A3 policy
  type, B1 tz fallback) and shows the defect becomes observable.
- Source-level verification: each of the 4 guards was disabled by editing
  `data/filing_facts.py` directly and the relevant tests fail; the file was then
  restored byte-identically.

### FIX1 scope

Touches only `data/filing_facts.py`, the M2 tests, and M2 documentation. No M3–M5,
no production valuation integration, no SOLVED changes, `main` unchanged.
