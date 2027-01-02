# T370 — Remediation of the T369 public provider-issuance bypass (F-4.1)

Verdict: **FIXED (F-4 / H2 remain OPEN pending an independent Role-B audit, T371).**
M5 is **not started**. Production readiness remains **BLOCKED**.

## 1. What T369 found

| # | Finding | Root cause |
|---|---|---|
| F-4.1 | `from data.acquisition import open_pending_claim` minted a *provider* claim for any object, and `finalize()` sealed it | the claim-opening function was a public, ordinary module function; T368 had moved only the capability token |
| F-4.1b | the qualification-facts projection bound four fields (`revenue`, `operating_cash_flow`, `capex`, `free_cash_flow`) | the projection inherited `verify_ttm_against_quarters`'s arithmetic field list |

## 2. Claim lifecycle after T370

| Step | Where | Who can call it |
|---|---|---|
| open a pending claim | `data.acquisition._issue_pending` | only the private issuer: requires the capability object held by `data._provider_authority`; raises `PermissionError` otherwise |
| issue from the seam | `data._provider_authority.open_claim` / `open_claim_with_facts` | `data.providers` (and the test seam) |
| seal | `data.acquisition.finalize` | public, but a pending *production* claim is sealed only if this process issued it **for that data**: the record carries a one-shot ticket, the registry maps ticket → identity-at-claim, and the seal requires the current identity to equal it. One claim, one seal. |
| read | `acquisition_of` | public; re-derives the data fingerprint every call |
| cache adoption | `adopt_roundtrip` / `adopt_declared_snapshot` | public; only for fingerprints this process sealed (roundtrip) or when the operator decision holds (declared) |
| demo origin | `record_synthetic` | public; grants no production authority |

Removing the public function is only one of the three mechanisms. The others are
the capability check **at the issuance point** and the ticket/identity check in
`finalize`, so a caller who reaches a private helper still cannot produce a
production MAC for fabricated data.

## 3. Facts projection (T370 widening)

`data.acquisition.project_facts()` is now the single definition, used by
`qualification_facts(data)` (seal side) and by the final gate (validation side).

Bound per projection:

* every field `FinancialNormalizer.compute_ttm_from_quarters` sums: revenue,
  gross profit, operating income, EBIT, EBITDA, net income, D&A, capex,
  operating cash flow, free cash flow, change in NWC, interest expense, income
  tax, stock-based compensation (`data.ttm_integrity.TTM_SUMMED_FIELDS`, imported
  by both sides so they cannot drift);
* the derived `eps`;
* each window row's `period_end` and `period_type` (period context), and the
  audited `window_end`;
* the consumed share count.

Types and missing states are bound: numbers are normalised to float (so an
`int` share count and the `float` the evidence consumes hash alike), `None`
stays `None`, and a missing value is therefore distinguishable from a zero.

Provenance: deliberately bound by the **record's data identity**, not by the
facts digest. The identity covers every statement field *and* its
`FieldProvenance` (T367-3), and it is the MAC'd binding. The facts digest is
re-derived by the gate from the raw values in the evidence; the evidence does
not carry per-field provenance, so including provenance there would mean trusting
caller-supplied provenance - no gain, and it would make the digest unverifiable.

Not included, and why: annual statements, balance sheet, market block. They are
consumed by the model but are *not* TTM facts, and they are already inside the
MAC'd data identity; the gate has no independent copy of them to compare against.

## 4. Gate-side verification

`analysis/final_qualification._derive_facts_problem()` rebuilds the projection
from the evidence (`ttm_recompute.rows`, `ttm_recompute.reported`,
`share_count.consumed`, `ttm_recompute.window_end`) and requires its digest to
equal the record's MAC'd `facts_fingerprint`. A serialized
`qualification_facts` block, when present, must equal that derivation - it is a
cross-check, never the source of truth.

## 5. Evidence

* `tests/test_t370_public_issuance_bypass.py` — 30 cases across A-F (public
  import, no public issuance, synthetic-derived fabrication, direct finalize,
  positive control, cache controls), G (facts completeness) and the
  normalizer/projection field-list guard.
* Mutation checks (guard disabled, then restored): capability check → 2
  failures; ticket/identity check → 4 failures; "trust the supplied projection"
  → 3 failures; "skip the identity check on a moved claim" → 2 failures.
  All four mutations were applied to the live sources, measured, and reverted;
  the restored tree re-runs green.
* Full suite: **7640 passed / 30 skipped / 0 failed** in a single
  `pytest tests/ -q` (baseline at `38565c1`: 7610 / 30; +30 T370 tests, skip
  count unchanged); ruff `E4,E7,E9,F` clean on every changed file;
  `git diff --check` clean.
* Full suite: see the commit message / final report (single `pytest tests/ -q`).

## 6. Honest limitations

* Code with unrestricted import rights in this interpreter can import
  `data._provider_authority` and claim invented data. That is the documented
  trust boundary; the public application surface has no issuance primitive.
* A pending claim is bound to the *object* it was issued for, not to an
  instantaneous snapshot: the provider legitimately mutates that object between
  claim and seal (T366), so a caller who already holds a genuine pending record
  could mutate it too. A claim that travels to a *different* object only seals if
  that object is a byte-identical copy (so a genuine copy keeps its authority,
  as T364 requires).
* `data.acquisition` still exports `finalize`, `record_synthetic`,
  `adopt_roundtrip`, `adopt_declared_snapshot`. Each is constrained (ticket +
  identity, demo-only, this-process fingerprints, operator decision) and the
  T370 tests exercise all four from the "ordinary caller" side.
