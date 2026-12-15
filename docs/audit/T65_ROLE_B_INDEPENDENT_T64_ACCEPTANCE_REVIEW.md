# T65 — Role B Independent Acceptance Review of T64 (SEC Evidence → Context Bridge)

**Role:** Independent Reviewer (Role B). No production/test changes; audit docs only.
**Governing rule:** 宁可少一只 SOLVED，也不能多一只错误的 SOLVED.

---

## 1. Formal verdict

**ACCEPT WITH REQUIRED AMENDMENTS.**

The bridge is fundamentally sound: it fails closed, mints no qualification authority, and
has no live wiring. The builder correctly refuses the annual-only bridge. However three
concrete amendments are required before this bridge may be used in any live integration
(§9): (A1) the bridge trusts a caller-controlled `independent` boolean; (A2) period/accession
consistency is presence-only; (A3) the T64 test asserts only `REJECTED` and does not verify
the specific builder refusal reasons, and the `SimpleNamespace` fixture masks the currency
check behind an `IdentityError`.

No false-SOLVED path was found. Live wiring remains NOT AUTHORIZED.

## 2. Repository integrity and rebase state

- Branch `agent/t18-a03-m5-phase1a-fix2`; **HEAD `b85f8dd`** (the T62 commit) unchanged
  before/after review.
- Rebase history: `b24cca3` → rebased onto `af56b55` (RA-5 test fix) → `b85f8dd`
  ("feat(sec): SEC evidence qualification pipeline (T47–T62)"). `af56b55` is a direct child
  of `4f617bc`; the T62-accepted behavior in `sec_evidence_ingestion.py` is unchanged by the
  T64 diff (additive `composition` field only — see §3).
- SHA256 (working tree):
  - `analysis/sec_evidence_bridge.py` (new) `2561d83439104c955b208401dbc2b9afd551a1116750098b4d20c2b66597fa10`
  - `analysis/sec_evidence_ingestion.py` (T64 additive) `07cfe350354b2c4560ff12f7e489736c455f32b3e343939e206ab5d631848cd8`
  - `analysis/sec_concept_mapping_composer.py` (unchanged) `b7a82d9d8053c86a881a15f21c631569894c34b39f062a70d38d8f02d85e6f9f`
  - `tests/test_t64_sec_evidence_bridge.py` (new) `3b74c756911e454ad73769787dfb895ee66919e4828eeb1d2496734913317e7c`
- T64 footprint: `analysis/sec_evidence_bridge.py` (new), `analysis/sec_evidence_ingestion.py`
  (additive), `tests/test_t64_sec_evidence_bridge.py`, `docs/audit/T64_*`, `CHANGELOG.md`.
  No T47–T62 control was removed or weakened.

## 3. T64 diff against parent (b85f8dd)

The only production change is additive: `SecIngestionResult.composition: Optional[Any] = None`
and `"composition_present": self.composition is not None` in `as_dict`; `composition=composition`
is passed at the four result sites that run **after** the M3 composer. Early refusals
(`CUTOFF_INVALID`, `SOURCE_NOT_INDEPENDENT`, `CIK_*`, `SEC_FETCH_FAILED`, `NO_ANNUAL_FACTS`
before composition) carry `composition=None` (correct — no composition exists yet). The T62
source-independence boundary and mandatory cutoff are untouched.

## 4. Bridge architecture (analysis/sec_evidence_bridge.py) — traced

`bridge_sec_evidence(result, *, cutoff, expected_cik=None, ticker=None, currency=None)`:

| Gate | Behaviour |
|---|---|
| cutoff tz-aware | `_normalise_cutoff` → `None` → `CUTOFF_INVALID` |
| `independent is True` | else `SOURCE_NOT_INDEPENDENT` |
| `status is EVIDENCE_READY_UNQUALIFIED` | else `NOT_RECONCILED` |
| `composition is not None` | else `NO_COMPOSITION` |
| `debt_selection_ok is not False` | else `DEBT_REFUSED` |
| material mapping refusal in `composition.refusals` | `MAPPING_REFUSED` |
| all five `MATERIAL_INPUTS` accepted | else `INCOMPLETE_ANNUAL_EVIDENCE` |
| each observation provenance present (`cik/accession/period_end/filed/source_sha256/unit`) | else `MISSING_PROVENANCE` |
| `prov.cik == result.cik` (and `expected_cik` if given) | else `IDENTITY_MISMATCH` |
| duplicate key `annual:<metric>:<period>` | `DUPLICATE_OBSERVATION` |
| single unit (and matches `currency` if given) | else `CURRENCY_MISMATCH` |
| each fact `availability` present and `<= cutoff` | else `MISSING_AVAILABILITY` / `CUTOFF_INVALID` |

Observations are `obs.fact`; mappings are `obs.decision` — the composer's own decisions, not
reconstructed from provider data. No value is inferred or zero-filled. `BridgeResult.qualified`
returns `False` structurally; no `BridgeStatus` is `QUALIFIED`/`SOLVED`.

**Findings:** gates (1–12,15,16) hold. (13) cross-accession is **presence-only** (not
consistency); (14) period is **keyed** but a single period is not enforced; (10) `decision`
is copied but `None` is not rejected; `ticker` is a passthrough (not validated — CIK is the
validated identity). All are caught downstream by the builder (see §6).

## 5. CompositionResult exposure (Part C)

- `composition` is set only at the four post-composer sites; early refusals omit it. ✓
- `composition_present` == `self.composition is not None` (cannot disagree). ✓
- The composition is **not** derived from provider snapshots. ✓
- **Caller-controlled boolean:** the bridge trusts `result.independent` (and the composition
  object). A caller who constructs a `SecIngestionResult` (or `dataclasses.replace`s one) with
  `independent=True` and a composition reaches `EVIDENCE_BRIDGED_UNQUALIFIED`. Verified by
  probe: `replace(genuine_result, independent=True)` → `EVIDENCE_BRIDGED_UNQUALIFIED,
  qualified=False`; a value-mutated observation likewise bridges (unqualified). This is
  arbitrary in-process construction (out of the documented API) and mints **no** qualification
  authority; the builder rejects downstream. Severity **MEDIUM** (unqualified bridge inputs;
  cannot reach qualification) — see A1.
- **Caller-supplied client:** `independent=False` (T61) → bridge `SOURCE_NOT_INDEPENDENT`. ✓
- Real ingestion provenance is **not** structurally distinguishable from a same-typed forged
  object — inherent to a pure-Python in-process design; acknowledged, not a REJECT.

## 6. Builder-layer gap (Part E) — root cause

`build_qualification_context(observations=, mappings=)` builds a `ValuationEvidenceContext`
then calls `_validate_context`, which refuses in this order: `currency_consistency` →
`security_identifier` → `shares_outstanding` concept → `qualify_valuation_inputs` (TTM
`revenue`/`shares_outstanding`/`free_cash_flow`) → annual/material/balance-sheet reconciliation.

Verified by probe:
- `SimpleNamespace` fixture (the T64 test `_data()`): `REJECTED`,
  `CONTEXT_CONSTRUCTION_ERROR:IdentityError` — `valuation_data_fingerprint` **cannot enumerate
  a `SimpleNamespace`** (`cannot enumerate valuation input object SimpleNamespace`). So the
  T64 test hits the identity error **before** the currency check.
- Real `FinancialData` (empty bridge obs): `REJECTED`, `CURRENCY:EVIDENCE_CURRENCY_MISSING` +
  `CURRENCY:SOURCE_RECORDS_MISSING` — currency is the first real refusal.

So the T64 report's claim ("currency, security_identifier, derived") is **directionally
correct** (currency is the first real refusal for a real `FinancialData`) but **not verified**
by the test, which asserts only `REJECTED` (A3). The fields are genuinely missing:
- `currency`: the builder **discards** the bridge's `currency` (it constructs the context
  without `currency`).
- `security_identifier`: absent from the bridge output; the builder does not set it.
- `derived` (`free_cash_flow` sources): absent (annual-only).
- TTM `revenue`/`shares_outstanding`/`free_cash_flow`: absent (annual-only).

The refusal is **correct** under the current qualification contract; annual-only evidence
**cannot** qualify. No alternative builder path accepts the annual-only bridge (the
`qualified_snapshot` and explicit-context branches require signed/complete snapshots).

## 7. Minimum safe future builder contract (not implemented)

1. **Identity + currency binding:** builder must set `context.currency` (from the ingestion
   currency) and `context.security_identifier` (from `market.security_identifier`); both must
   be present and consistent with `data`.
2. **Annual six-driver evidence:** the bridge already supplies revenue / operating_income /
   D&A / income_tax / capex / change_in_nwc (six drivers, 12 observations across two periods).
3. **TTM evidence:** `revenue`, `shares_outstanding`, `free_cash_flow` from a TTM/BS ingestion
   (INCOMPLETE today). **Do not** fill absent TTM values from annual values or provider
   snapshots.
4. **Share-count evidence:** `shares_outstanding` TTM fact + share concept.
5. **Derived metric provenance:** `derived["free_cash_flow"]` source facts + `derived_mappings`.
6. **Production signer authority:** a real `ProvenanceAttestation` (signed) — the signer
   remains unprovisioned.

## 8. Qualification / false-SOLVED boundary (Part F)

- `BridgeResult.qualified` → `False` structurally. No `BridgeStatus` maps to `QUALIFIED`/`SOLVED`.
- No bridge output mints signing authority; no new qualification status introduced.
- Annual-only evidence **cannot** become `QUALIFIED` (builder `REJECTED`, verified).
- Missing TTM/BS remains incomplete; missing signer remains `UNAVAILABLE_NO_KEY`.
- Provider-only evidence cannot become independent; caller-supplied client stays non-independent.
- **No live wiring:** grep found no production consumers of `bridge_sec_evidence`/
  `BridgeResult`/`BridgeStatus` outside the module and tests. Confirmed.

## 9. Severity-ranked findings

- **CRITICAL:** none.
- **HIGH:** none.
- **MEDIUM A1:** the bridge trusts the caller-controlled `independent` boolean and the composer's
  accepted observations (no SEC re-verification). A caller-created result / value-mutated
  composition yields `EVIDENCE_BRIDGED_UNQUALIFIED, independent=True` (unqualified; no
  qualification authority; builder rejects). Inherent to in-process construction; before live
  integration the "genuine `ingest_sec_evidence` result" contract must be documented/enforced
  (or provenance verified more strictly). Not a false-SOLVED.
- **LOW A2:** period and accession are presence-only (no single-period enforcement; accession
  not cross-checked against `result.accession`). Caught downstream by the builder today;
  strengthen before live integration.
- **LOW A3:** the T64 test asserts only `REJECTED`; it does not verify the specific builder
  refusal reasons, and the `SimpleNamespace` fixture hits `IdentityError` before the currency
  check. Add a real-`FinancialData` test asserting `CURRENCY:*` (and security/TTM) to verify
  the report's claim.

## 10. Independent regression and test counts (Role B runs)

| Group | Result |
|---|---|
| T64 + T61 + T59 + T55 + T57 + T47 + T49 + T51 | **258 passed** |
| T3x/T4x + qualification + report (14 T3x/T4x + t23/t25/t27/t29/t33/t37/t39/t41 + report) | **442 passed** |
| `tests/test_[a-m]*.py` | 771 passed / 20 skipped |
| `tests/test_[n-z]*.py` | 2323 passed / 2 skipped |
| `tests/stress/` | 183 passed / 1 skipped |
| `tests/audit/` | 1673 passed / 3 skipped |
| **Total** | **4950 passed / 0 failed / 26 skipped** |

Ruff `E4,E7,E9,F` on bridge + ingestion + T64 test: **All checks passed**.

Mutation (record sha256 → mutate → confirm → restore → verify):

| Mutation | Result | Restored sha256 |
|---|---|---|
| Drop independence gate (`if False:`) | **4 failed** / 24 passed | `2561d834…` (verified) |
| Drop missing-annual-driver gate (`missing = []`) | **2 failed** / 26 passed | `2561d834…` (verified) |
| Drop material mapping refusal (`if False:`) | **1 failed** / 27 passed | `2561d834…` (verified) |

## 11. Live wiring

**Live valuation wiring was not authorized and was not performed.** No production consumer of
the bridge exists. Production Readiness remains BLOCKED; TTM/BS remains INCOMPLETE; the
production signer remains NOT PROVISIONED; G-7 remains a separate required milestone; M5
remains PROHIBITED. This review does not self-certify production readiness.

---

**T65 Role B independent review complete — verdict ACCEPT WITH REQUIRED AMENDMENTS.**
Live wiring NOT authorized. Production Readiness BLOCKED. M5 PROHIBITED.

**Report SHA256:** `cb24148d2e146f28983e856d224be9f886615f6aa861080e1114ef41f6ecaa84`
