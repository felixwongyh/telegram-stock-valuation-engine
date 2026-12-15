# T67 — Role B Independent Review of T66 (Provenance Capability Seal & Builder Currency Test)

**Role:** Independent Reviewer (Role B). Read-only; audit docs only.
**Governing rule:** 宁可少一只 SOLVED，也不能多一只错误的 SOLVED. A false SOLVED is worse than a missing SOLVED.

---

## 1. Repository integrity and hashes

- Branch `agent/t18-a03-m5-phase1a-fix2`; **HEAD `b85f8dd`** unchanged before/after.
- Working tree: `M CHANGELOG.md`, `M analysis/sec_evidence_ingestion.py` (T66), `?? analysis/sec_evidence_bridge.py`
  (T64+T66), `?? tests/test_t64_sec_evidence_bridge.py` (T64+T66), plus T63/T64/T65/T66 docs.
- SHA256 (T66):
  - `analysis/sec_evidence_ingestion.py` `bdd8f375895d6e8c8a34dc276ea81daa7fe5769748a4c209a7790c2f4b5606d9` (T66 +141 lines)
  - `analysis/sec_evidence_bridge.py` `2ebb5a6995136e998fc04484efce33f0353fc5ad6f3396833bea16f5afb6706d`
  - `analysis/sec_concept_mapping_composer.py` `b7a82d9d…` (unchanged)
  - `tests/test_t64_sec_evidence_bridge.py` `cc52c6db94f0f5ca66f4f440b88ed3716620a20b1acee39be419e6853517440e`
  - `docs/audit/T65_ROLE_B_INDEPENDENT_T64_ACCEPTANCE_REVIEW.md` `4858e7cf…` (unchanged through T67)
- T61/T62 source-independence + mandatory cutoff preserved (T61 boundary still `client=None → independent=True`,
  caller client → `independent=False`; T66 diff is additive). No unreported source/test changes. No commit/push/
  merge/deploy (HEAD unchanged; all work uncommitted).

## 2. Formal verdict

**ACCEPT WITH REQUIRED AMENDMENTS.**

The A1 capability seal is sound and the A3 code reaches the exact currency refusal. One concrete, test-only
amendment is required (R1): the A3 test asserts a substring (`in`), not the exact tuple. No false-SOLVED path
was found; ordinary callers cannot forge or mutate production-acceptable provenance.

## 3. Capability minting-path analysis (B1)

- `_EvidenceProvenance(` is constructed at **exactly one** site: `analysis/sec_evidence_ingestion.py:638`,
  the `EVIDENCE_READY_UNQUALIFIED` success return, **after** the `refusal_reasons` check and M3 composition.
- A refused result returns `RECONCILIATION_REFUSED` **without** provenance (no mint).
- `independent` is `True` only for the production path (T61); a caller client yields `independent=False` and the
  bridge refuses `SOURCE_NOT_INDEPENDENT` before the provenance check.
- **No production module imports** `_EvidenceProvenance`/`_PROVENANCE_SALT`/`_PROVENANCE_MARKER`/`_composition_digest`
  (grep: none outside the ingestion module and tests).
- The bridge (`sec_evidence_bridge.py:185`) gates on `verify_production_provenance(result)` **after** the
  independent + reconciled checks and **before** reading the composition → `PROVENANCE_INVALID`.
- Failed/incomplete ingestion cannot retain a prior capability: every refusal path returns a fresh
  `SecIngestionResult` without provenance; `replace(r, provenance=None)` is refused.

## 4. Seal integrity (B2)

`_PROVENANCE_SALT = secrets.token_bytes(16)` (per-process, never serialised); `_PROVENANCE_MARKER = object()`
(private sentinel); frozen `_EvidenceProvenance` with `__reduce__` raising `TypeError`; `verify()` checks marker
identity, `status is EVIDENCE_READY_UNQUALIFIED`, `independent is True`, `composition_digest == _composition_digest(current)`,
and `(cik, accession, payload_sha256)` equality. Detects ordinary caller-level forgery and accidental mutation.
Not cryptographic (a caller importing private internals / monkeypatching is out of the documented single-user
scope) — acknowledged, not a REJECT.

## 5. Digest field-by-field completeness (B3)

`_composition_digest` covers: per accepted observation — metric, concept, unit, period_end, accession, cik,
**numeric value**, `provenance.as_dict()` (cik, accession_number, **form**, filed, period_end, concept, unit,
source_evidence_id, **source_sha256**, taxonomy, **fiscal_year**, **fiscal_period**, **period_start**, frame),
and **decision_fingerprint** (`MappingDecision.canonical_hash()`); annual facts (value + provenance); refusals
(`r.as_dict()`); `debt_selection_ok`.

Omitted fields and disposition:
- **Ticker / cutoff** — bridge parameters, **re-validated** (builder `context.ticker == target_ticker`; bridge
  `availability <= cutoff`). Not material to the composition.
- **`CompositionResult.decisions` tuple, `ComposedObservation.namespace/rule_id/rule_rationale/priority`** — not
  in the bridge output (bridge emits `fact` + `decision`); the accepted decisions are covered via
  `decision_fingerprint`. **Not material.**
- **Currency** — bridge parameter validated against the single unit; the builder re-derives currency.

Changing any **material** field (value, decision, provenance identity/period/form/filed/source_sha256/unit)
after minting changes the digest → `PROVENANCE_INVALID`. Verified by M2.

## 6. Mutation / copy / serialization reproduction (B4)

Reproduced via the T66 suite and independent probes (all refused → `PROVENANCE_INVALID` / `SOURCE_NOT_INDEPENDENT`):
value-mutated composition, decision replacement, composition replacement, caller-created result with
`independent=True` (no capability), `provenance=None`, `as_dict()` excludes provenance, `pickle.dumps` raises
`TypeError`, `replace(result, composition=…)` keeps a stale digest → refused. No case was accidentally accepted.

## 7. Test-only helpers (C)

`_mint`/`_mutate` live **only** in `tests/test_t64_sec_evidence_bridge.py`; production exposes **no** minting API
(`__all__` exports only `verify_production_provenance`, not `_EvidenceProvenance`). They import private internals
(the documented limit) **only** to reach the bridge's **post-provenance downstream gates** in tests. They cannot
become a production trust path. Tests clearly separate genuine provenance, forgery/refusal, and downstream-gate
fixtures.

## 8. A3 — real `FinancialData` currency refusal (D)

`TestRealFinancialDataCurrencyRefusal::test_real_financial_data_reaches_currency_refusal` builds a genuine
`data.models.FinancialData` (real `MarketData`/`FinancialStatement`, all USD — no `SimpleNamespace`/mock) and
calls the real `build_qualification_context(...)`. Independent probe with the same inputs:

```
status   = REJECTED
reasons  = ('CURRENCY:EVIDENCE_CURRENCY_MISSING',)
context  = None
EXACT_MATCH = True
```

So the code **reaches the exact** refusal (not `IdentityError`/`CONTEXT_CONSTRUCTION_ERROR`). **Amendment R1:**
the test asserts `"CURRENCY:EVIDENCE_CURRENCY_MISSING" in built.reasons` (substring) rather than the exact
`tuple(built.reasons) == ('CURRENCY:EVIDENCE_CURRENCY_MISSING',)`, so it would pass even if extra reasons
appeared. The result is exact today; the assertion should be tightened.

## 9. Regression review (E)

T55 composer, T57 negative-debt guard, T59 ingestion wiring, T61 production client + mandatory cutoff, T62
independence, T64 bridge, T39 annual six-driver reconciliation, T41 debt/cash reconciliation, T42/T43 debt
families, T45 signed debt, T49 metric policy, T51 NWC sign — all covered by the passing batches below. `qualified`
remains structurally `False` for ingestion and bridge; `EVIDENCE_BRIDGED_UNQUALIFIED` is not qualification; the
builder still rejects annual-only evidence; `independent=True`/`reconciled=True` alone cannot authorize.

## 10. Independent test counts (Role B runs)

| Group | Result |
|---|---|
| T64/T66 + T61 + T59 + T55 + T57 + T47 + T49 + T51 | **268 passed** |
| T3x/T4x + qualification + report batch | **442 passed** |
| `tests/test_[a-m]*.py` | 771 passed / 20 skipped |
| `tests/test_[n-z]*.py` | 2333 passed / 2 skipped |
| `tests/stress/` | 183 passed / 1 skipped |
| `tests/audit/` | 1673 passed / 3 skipped |
| **Total** | **4960 passed / 0 failed / 26 skipped** |

Matches the T66 baseline (4950 + 10 T66). Ruff `E4,E7,E9,F` on the three changed files: **All checks passed**.

## 11. Mutation results (F)

| Mutation | Result | Restored sha256 |
|---|---|---|
| M1 — disable bridge provenance gate (`if False:`) | **6 failed** / 32 passed | bridge `2ebb5a69…` (verified) |
| M2 — digest ignores numeric values (`value: None`) | **1 failed** / 37 passed | ingestion `bdd8f375…` (verified) |
| M3 — `verify_production_provenance` returns True | **7 failed** / 31 passed | ingestion `bdd8f375…` (verified) |

All restored exactly; no mutation markers remain; post-restore T64/T66 = 38 passed.

## 12. Production-readiness boundary (G)

- No production consumer of `bridge_sec_evidence`/`BridgeResult`/`BridgeStatus` (grep: none outside module/tests).
- No T66 change to `telegram_bot/`, `models/`, `models/router.py`, `main.py` (clean).
- `/val`, `ValuationPipeline`, `ModelRouter` unchanged; no live routing change; no signer provisioned.
- TTM ingestion INCOMPLETE; balance-sheet ingestion INCOMPLETE; currency/security/derived builder contract
  unresolved; G-7 outstanding; **M5 PROHIBITED**.

## 13. Severity-ranked findings

- **CRITICAL / HIGH / MEDIUM:** none.
- **R1 (LOW, test-only, required amendment):** A3 test asserts a substring, not the exact `reasons` tuple; the
  code is exact today, but the assertion should be `== ('CURRENCY:EVIDENCE_CURRENCY_MISSING',)`.
- **L2 (LOW, informational):** digest omits the `decisions` tuple and rule metadata; not material (not in bridge
  output; accepted decisions covered via `decision_fingerprint`).
- **L3 (LOW, inherent/documented):** provenance is an in-process capability, not cryptographic; private-internals
  import / monkeypatching is out of scope (a real cryptographic provenance requires the unprovisioned signer).

## 14. Production-readiness decision

**Production Readiness remains BLOCKED.** This ACCEPT-WITH-AMENDMENTS does not authorize live wiring. TTM/BS
ingestion, the builder currency/security/derived contract, the production signer, and G-7 remain outstanding.
**M5 remains PROHIBITED.** No commit/push/merge/PR/deploy; Role B made no production or test changes.

---

**T67 Role B independent review complete — verdict ACCEPT WITH REQUIRED AMENDMENTS (R1).**
Live wiring NOT authorized. Production Readiness BLOCKED. M5 PROHIBITED.

**Report SHA256:** `71e619dc18811fa561d156475dca3beb1b7c9b5022f3cedc5d8c1ad657df0b6e`
