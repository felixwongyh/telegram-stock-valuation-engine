# T18-A02 — Point-in-Time Data Contracts & Fail-Closed Reason Codes

**Task:** T18-A02
**Branch:** `agent/reverse-dcf-stress-test`
**Scope:** contract layer only. No fetcher, no reconstruction, no backtest, no
change to any existing SOLVED decision.
**Status:** implemented contracts only — **not** point-in-time safe data.

> This document describes *what the code now enforces* and, just as important,
> *what it does not*. The existence of a `PitObservation` does not mean its
> contents are historically verified. Nothing here makes the engine able to
> backtest yet; it makes the shape and the refusals that a later fetcher must
> satisfy.

---

## 1. What was implemented

New module `data/pit_contracts.py` (no production module imports it):

| Type | Purpose |
|---|---|
| `PitReasonCode` | 19 stable, machine-readable refusal codes (16 from the brief + `METRIC_MISSING`, `VALUE_MISSING`, `RESTATEMENT_STATUS_INVALID` structural extensions). |
| `RestatementStatus` | `ORIGINAL` / `AMENDED` / `UNKNOWN`. |
| `PriceBasis` | `RAW` / `ADJUSTED` / `UNVERIFIED`; only `RAW` is admissible. |
| `DataQualityStatus` | Trust ladder; this module never assigns `VERIFIED`. |
| `PitIssue` / `PitValidation` | One refusal reason / an `ok` + tuple of issues with `.codes` and `.has(code)`. |
| `PitObservation` | Immutable metric observation with full temporal + provenance shape. |
| `PitValuationSnapshot` | Immutable frozen information set for one valuation at a cutoff. |
| `PitVintageRef` | Versioned, provenance-bearing WACC/FX reference with its own availability instant. |
| `IdentityBinding` + `check_identity_binding` | Ticker→issuer binding over time; reused tickers fail closed. |
| `resolve_observations` | Deterministic, order-independent de-duplication; conflicts dropped. |
| `canonical_hash` | SHA-256 of a canonical JSON rendering (reproducible input/output identity). |

## 2. The four concerns are kept separate (brief §6)

A structure being valid is **not** the same as its data being historically
verified. `PitObservation` exposes three independent checks, and nothing merges
them into "verified":

1. **`check_structure()`** — fields present, types sane, units/currency stated,
   provenance present, timestamps timezone-aware, `filing_date` not a
   `period_end` substitution.
2. **`check_provenance()`** — a re-checkable version id (`accession_number` /
   `source_version` / `revision_id`) and a stated source are present. *Presence
   only* — this module does not fetch EDGAR and cannot confirm the filing exists.
3. **`check_temporal(cutoff)`** — the invariant `public_availability <= cutoff`
   plus restatement availability.

`validate(cutoff)` runs all three. It answers (1) and (3); it can only weakly
gesture at (2); it never answers **(4) historical valuation eligibility**, which
is a later layer's job. `data_quality_status` is passed through untouched — a
value marked `UNVERIFIED` stays `UNVERIFIED` even when the contract admits it
(see `test_data_quality_status_is_never_promoted`).

## 3. Temporal distinctions (brief §3)

| Field | Meaning | Never substituted for |
|---|---|---|
| `period_end` | fiscal period end (accounting date) | a filing date |
| `filing_date` | SEC `filed` date (a DATE, not an instant) | an intraday time |
| `public_availability_timestamp` | earliest instant the value is public | `filing_date` |
| `retrieved_at` | when *we* downloaded it | knowability at the cutoff |
| `restatement_timestamp` | when a revision became public | the original filing |

The **only** invariant compared against the cutoff is
`public_availability_timestamp <= information_cutoff_timestamp`. `retrieved_at`
is deliberately *not* compared: retrieval happens today for any past cutoff, so
comparing it would wrongly refuse every real historical observation. There is a
mutation test (`test_m8_retrieved_at_guard_is_not_over_strict`) that fails if an
over-strict `retrieved_at <= cutoff` rule is ever added.

A `filing_date` is a date. The module never invents an intraday publication time;
`filing_timestamp` is optional and, when present, must be timezone-aware, and
`public_availability` must not precede it.

## 4. Reason codes

| Code | Meaning |
|---|---|
| `FUTURE_INFORMATION` | Availability (or a snapshot input) is after the cutoff. |
| `UNKNOWN_PUBLICATION_TIME` | No availability/cutoff could be established (fail closed). |
| `RESTATEMENT_NOT_AVAILABLE` | Status is `UNKNOWN` (cannot rule out a later revision); or an `AMENDED` value has no timestamp or became public after the cutoff. |
| `TEMPORAL_CONFLICT` | Temporal fields disagree (filing before period end; availability before filing; valuation after cutoff). |
| `NAIVE_TIMESTAMP` | A timestamp has no timezone. UTC is not assumed. |
| `SOURCE_PROVENANCE_MISSING` | `source_id` / `source_document_id` absent. |
| `DATA_VERSION_MISSING` | No accession / source_version / revision_id / input_hash. |
| `HISTORICAL_SHARE_COUNT_MISSING` | Share count (or its timestamp) absent for the valuation date. |
| `HISTORICAL_PRICE_MISSING` | Price (or its timestamp) absent. |
| `PRICE_BASIS_UNVERIFIED` | Price basis is not `RAW`. |
| `FX_UNAVAILABLE` | Non-USD price with no FX vintage, or an FX vintage that is unavailable/naive/future relative to the cutoff; parity never assumed. |
| `WACC_VINTAGE_MISSING` | No WACC vintage reference, or its `version_id` is empty. |
| `IDENTITY_UNVERIFIED` | Identity missing, unbound, overlapping, a reused ticker resolves elsewhere, or a binding has no ticker/entity. |
| `DUPLICATE_CONFLICT` | Two admissible observations for one key disagree on value. |
| `UNIT_MISMATCH` | Unit missing. |
| `CURRENCY_MISMATCH` | Currency missing. |
| `METRIC_MISSING` *(extension)* | Metric name empty. |
| `VALUE_MISSING` *(extension)* | Value missing / non-finite / non-numeric. |
| `RESTATEMENT_STATUS_INVALID` *(extension)* | `restatement_status` is not a `RestatementStatus` member (`None`, a string such as `"unknown"`/`"original"`, or an arbitrary object). Dataclass annotations do not enforce runtime types, so this is rejected explicitly and never coerced or defaulted to `ORIGINAL`. |

Every code is a **refusal**. No code is a warning that lets data through, and no
broad `except` converts a failure into a success.

## 5. Tests

**Base contract suite** `tests/audit/test_t18_a02_pit_contracts.py` — 43 tests,
each asserting the *specific* reason code so a test cannot pass for the wrong
reason. Covers every case in brief §5 (future filing, missing filing date, missing
public availability, missing cutoff, period-end substitution, filing before
period end, restatement handling, naive timestamps, missing provenance/unit/
currency, non-finite value, alternate-field leakage via a snapshot price
timestamp, conflicting/identical duplicates, order independence, reused ticker,
no/overlapping bindings, snapshot price/share/WACC/FX/hash/naive/cutoff cases,
structural-valid-but-temporal-invalid, data-quality not promoted, hash
determinism).

**Mutation suite** `tests/audit/test_t18_a02_pit_contract_mutations.py` — 13
mutation tests. Each neuters one guard (via `unittest.mock.patch` on the real
module) and asserts the defect then slips through — i.e. the guard is
load-bearing. Includes mutation 8 (inverse: an over-strict `retrieved_at` rule
was *not* added), mutations 9–12 for the R1/R2/R3 remediations, and mutation
13 for the R1-FIX1 runtime-type guard.

**Remediation suite** `tests/audit/test_t18_a02_r1_remediation.py` — 40 tests
covering R1 (restatement status), R2 (WACC/FX vintage eligibility) and R3
(identity-binding malformed input), each with positive baselines and negative
assertions on the specific reason code.

**Coverage guard** `tests/audit/test_t18_a02_reason_code_coverage.py` — 4 tests
pinning the documented reason-code count to the enum, and requiring every code
to appear in the documentation and in at least one test.

Baseline `valid_obs` / `_valid_snapshot` prove the contract is not refusing
everything, so the negative tests are not vacuous.

## 5a. Remediation (T18-A02-R1)

The independent review of T18-A02 raised three issues; each is fixed and tested.

**R1 — restatement status fails closed.** `RestatementStatus.UNKNOWN` is no
longer treated as `ORIGINAL`: `check_temporal` refuses it with
`RESTATEMENT_NOT_AVAILABLE` because we cannot rule out that the value reflects a
later revision. `ORIGINAL` passes under the normal structural/provenance rules;
`AMENDED` requires a timezone-aware `restatement_timestamp` no later than the
cutoff (missing → `RESTATEMENT_NOT_AVAILABLE`, naive → `NAIVE_TIMESTAMP`, future
→ `RESTATEMENT_NOT_AVAILABLE`). Mutation 9 proves the `UNKNOWN` branch is what
refuses it.

**R1-FIX1 — runtime type is enforced.** Dataclass annotations do not enforce
types at runtime, so `restatement_status` could hold `None`, a string like
`"unknown"`/`"original"`, or an arbitrary object; the identity comparisons
(`is UNKNOWN` / `is AMENDED`) would then skip both branches and admit the value
as if it were `ORIGINAL`. `check_structure` now rejects any non-`RestatementStatus`
value with `RESTATEMENT_STATUS_INVALID`, so the refusal flows through
`validate()` and `resolve_observations()` (which drops any observation failing
`validate`). No string is coerced and nothing defaults to `ORIGINAL`. Mutation 13
proves the guard is load-bearing: with it disabled, `"original"` passes every
remaining check and is admitted by `resolve_observations`.

**R2 — WACC/FX temporal eligibility.** A version *string* proves nothing about
historical availability. WACC and FX are now `PitVintageRef` objects carrying
`version_id`, `public_availability_timestamp` and `source_id`, validated against
the cutoff exactly like an observation: missing version → `WACC_VINTAGE_MISSING`
/ `FX_UNAVAILABLE`; missing availability → `UNKNOWN_PUBLICATION_TIME`; naive →
`NAIVE_TIMESTAMP`; future → `FUTURE_INFORMATION`; missing provenance →
`SOURCE_PROVENANCE_MISSING`. Mutations 10–11 prove the availability guards are
load-bearing. This is approach **A** from the brief (explicit timestamped,
provenance-bearing references) — no FX/WACC fetching and nothing is marked
`VERIFIED`.

**R3 — identity binding fails closed on malformed input.** `check_identity_binding`
now validates *every* binding before using any, turning malformed input (naive
`valid_from`/`valid_to`, `valid_to <= valid_from`, empty ticker/entity) into a
clean refusal. It never silently discards a malformed binding (which could hide
an incomplete identity history) and never leaks a `TypeError` from the naive-vs-
aware comparison in `covers()`. Mutation 12 proves the pre-validation loop is
load-bearing (bypassing it makes `covers()` raise `TypeError`).

## 6. What this does NOT do (explicit limitations)

- **No fetching.** It does not call EDGAR, Yahoo, treasury.gov or anything else.
- **No reconstruction.** It does not build historical prices, shares, WACC, FX,
  industry classification or index membership.
- **No backtest.** It does not compare implied expectations to realised outcomes.
- **No SOLVED classification.** It changes no existing SOLVED decision and is
  imported by no production module.
- **Provenance is presence-checked only.** A present accession does not prove the
  filing exists or says what the observation claims — that requires the fetcher
  (T18-A03) and a real source-verification step.
- **Price basis is declared, not proven.** The contract refuses a non-`RAW`
  basis; it cannot itself prove a given price *is* raw. That is T18-A05.
- **WACC/FX vintages are referenced, not sourced.** The contract requires a
  versioned, timestamped, provenance-bearing `PitVintageRef` that is public at
  the cutoff; producing and sourcing real historical WACC/FX series is later work.

## 7. Unresolved data risks carried forward

These are *data* risks (distinct from the review's R1/R2/R3, which are fixed
above):

| # | Risk | Where it must be resolved |
|---|---|---|
| D1 | Raw vs adjusted price basis is unconfirmed at source | T18-A05 |
| D2 | Concept/tag continuity across filings | T18-A03 |
| D3 | Ticker→CIK historical mapping (reuse) | T18-A03 (contract ready here) |
| D4 | No real beta/ERP/FX series yet (contract requires refs, not values) | later WACC/FX tasks |
| D5 | Survivorship in any universe built on top | T18-A07 / Phase F |

## 8. Verification (T18-A02-R1)

- Base contract suite: `tests/audit/test_t18_a02_pit_contracts.py` → **43 passed**.
- Mutation suite: `tests/audit/test_t18_a02_pit_contract_mutations.py` → **12 passed (12/12 killed)**.
- Remediation suite: `tests/audit/test_t18_a02_r1_remediation.py` → **29 passed**.
- Coverage guard: `tests/audit/test_t18_a02_reason_code_coverage.py` → **4 passed**.
- Audit dir: `tests/audit/` → **234 passed**.
- Full suite: **2900 passed, 25 skipped**, plus one **pre-existing, unrelated
  collection error** in `scripts/test_phase1_refactoring.py` (a script with a
  `ticker`-argument helper function that pytest tries to collect; present at
  commit `5ff419a`, untouched by this task — the suite shows the identical error
  with this task's new files removed). **The full suite is therefore not
  completely clean**; the only error is that pre-existing collection artifact.
- No production module imports `data/pit_contracts.py`; existing SOLVED behaviour
  is unchanged.
