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
| `PitReasonCode` | 16 stable, machine-readable refusal codes (brief §4 + 2 documented extensions). |
| `RestatementStatus` | `ORIGINAL` / `AMENDED` / `UNKNOWN`. |
| `PriceBasis` | `RAW` / `ADJUSTED` / `UNVERIFIED`; only `RAW` is admissible. |
| `DataQualityStatus` | Trust ladder; this module never assigns `VERIFIED`. |
| `PitIssue` / `PitValidation` | One refusal reason / an `ok` + tuple of issues with `.codes` and `.has(code)`. |
| `PitObservation` | Immutable metric observation with full temporal + provenance shape. |
| `PitValuationSnapshot` | Immutable frozen information set for one valuation at a cutoff. |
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
| `RESTATEMENT_NOT_AVAILABLE` | Amended value has no timestamp, or became public after the cutoff. |
| `TEMPORAL_CONFLICT` | Temporal fields disagree (filing before period end; availability before filing; valuation after cutoff). |
| `NAIVE_TIMESTAMP` | A timestamp has no timezone. UTC is not assumed. |
| `SOURCE_PROVENANCE_MISSING` | `source_id` / `source_document_id` absent. |
| `DATA_VERSION_MISSING` | No accession / source_version / revision_id / input_hash. |
| `HISTORICAL_SHARE_COUNT_MISSING` | Share count (or its timestamp) absent for the valuation date. |
| `HISTORICAL_PRICE_MISSING` | Price (or its timestamp) absent. |
| `PRICE_BASIS_UNVERIFIED` | Price basis is not `RAW`. |
| `FX_UNAVAILABLE` | Non-USD price with no FX vintage; parity never assumed. |
| `WACC_VINTAGE_MISSING` | No versioned WACC assumption set. |
| `IDENTITY_UNVERIFIED` | Identity missing, unbound, overlapping, or a reused ticker resolves elsewhere. |
| `DUPLICATE_CONFLICT` | Two admissible observations for one key disagree on value. |
| `UNIT_MISMATCH` | Unit missing. |
| `CURRENCY_MISMATCH` | Currency missing. |
| `METRIC_MISSING` *(extension)* | Metric name empty. |
| `VALUE_MISSING` *(extension)* | Value missing / non-finite / non-numeric. |

Every code is a **refusal**. No code is a warning that lets data through, and no
broad `except` converts a failure into a success.

## 5. Tests

`tests/audit/test_t18_a02_pit_contracts.py` — **42 tests**, each asserting the
*specific* reason code so a test cannot pass for the wrong reason. Covers every
case in brief §5:

future filing · missing filing date · missing public availability · missing
cutoff · period-end substituted for filing date · filing before period end ·
restatement after cutoff · amended without timestamp · availability before
filing timestamp · naive availability / retrieved_at / cutoff · missing
accession · missing source provenance · missing source_document_id · missing
unit · missing currency · non-finite value · future data via a snapshot price
timestamp (alternate-field leakage) · conflicting duplicates · identical
duplicates · order independence · ticker reused by a different company · no
binding · overlapping bindings · snapshot: missing share count, missing price,
adjusted/unverified basis, missing FX, missing WACC vintage, missing data
versions, missing input hash, naive timestamp, share count after cutoff ·
structural-valid-but-temporal-invalid · data-quality not promoted · hash
determinism.

`tests/audit/test_t18_a02_pit_contract_mutations.py` — **8 mutation tests**. Each
neuters one guard (via `unittest.mock.patch` on the real module) and asserts the
defect then slips through — i.e. the guard is load-bearing, not dead code.
Mutation 8 is the inverse: it asserts an over-strict rule was *not* added.

Baseline `valid_obs` / `_valid_snapshot` prove the contract is not refusing
everything, so the negative tests are not vacuous.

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
- **WACC/FX vintages are named, not sourced.** The contract refuses a missing
  version string; producing versioned WACC/FX series is later work.

## 7. Unresolved risks carried forward

| # | Risk | Where it must be resolved |
|---|---|---|
| R1 | Raw vs adjusted price basis is unconfirmed at source | T18-A05 |
| R2 | Concept/tag continuity across filings | T18-A03 |
| R3 | Ticker→CIK historical mapping (reuse) | T18-A03 (contract ready here) |
| R4 | No beta/ERP/FX vintages | later WACC/FX tasks |
| R5 | Survivorship in any universe built on top | T18-A07 / Phase F |

## 8. Verification

- Targeted: `tests/audit/test_t18_a02_pit_contracts.py` → 42 passed.
- Mutation: `tests/audit/test_t18_a02_pit_contract_mutations.py` → 8 passed (8/8 killed).
- Audit dir: `tests/audit/` → 196 passed.
- Full suite: **2862 passed, 25 skipped**, plus one **pre-existing, unrelated**
  collection error in `scripts/test_phase1_refactoring.py` (a script with a
  `ticker`-argument helper function that pytest tries to collect; present at
  commit `5ff419a`, untouched by this task — the suite shows the identical error
  with these new files removed).
- No production module imports `data/pit_contracts.py`; existing SOLVED behaviour
  is unchanged.
