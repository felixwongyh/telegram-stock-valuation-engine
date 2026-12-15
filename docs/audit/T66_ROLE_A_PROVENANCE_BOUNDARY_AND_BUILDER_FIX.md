# T66 — Role A: Evidence Bridge Provenance Boundary & Builder Contract Verification

Governing rule: **宁可少一只 SOLVED，也不能多一只错误的 SOLVED.**
Scope: implement T65 A1 (ingestion→bridge provenance boundary) and A3 (real
`FinancialData` currency refusal test). **Not live wiring; no signer; no M5.**

## 1. Baseline repository integrity and hashes

| Item | Value |
|---|---|
| Branch | `agent/t18-a03-m5-phase1a-fix2` |
| HEAD | `b85f8dd97f2edc395eef647b8cf97b9501b20e50` |
| Shallow | `true` |
| Working tree (start) | `M CHANGELOG.md`, `M analysis/sec_evidence_ingestion.py`, `?? analysis/sec_evidence_bridge.py`, `?? tests/test_t64_sec_evidence_bridge.py` + T63/T64/T65 docs (all prior T64 work; no unrelated user changes) |
| T65 report present | `docs/audit/T65_ROLE_B_INDEPENDENT_T64_ACCEPTANCE_REVIEW.md` ✓ |
| T64 hashes (pre-T66) | ingestion `07cfe350…`, bridge `2561d834…`, test `3b74c756…` (match T64 report) |

T62-accepted source-independence and mandatory-cutoff behavior preserved (see §7).

## 2. Root cause of A1

`bridge_sec_evidence` trusted the caller-controlled `SecIngestionResult.independent`
boolean and the (caller-suppliable) `composition`. A caller could construct or
`dataclasses.replace` a result with `independent=True` and a composition and reach
`EVIDENCE_BRIDGED_UNQUALIFIED` (unqualified, builder-rejected downstream, but still a
forged-input acceptance). `independent` was assigned in `ingest_sec_evidence`
(`independent = client is None and isinstance(...)`), i.e. it is a plain field any
caller can set. The bridge did not validate the origin/integrity of the result.

## 3. Chosen provenance mechanism and exact trust boundary

**Private, in-process capability seal + tamper-evident composition digest.**

- `analysis/sec_evidence_ingestion.py` gains a module-private salt
  (`_PROVENANCE_SALT = secrets.token_bytes(16)`), a private marker sentinel, a
  frozen `_EvidenceProvenance` capability, and a public verifier
  `verify_production_provenance(result) -> bool`.
- The capability is minted **only** at the `EVIDENCE_READY_UNQUALIFIED` success site
  in `ingest_sec_evidence` (after reconciliation + M3 composition). It stores
  `composition_digest`, `cik`, `accession`, `payload_sha256`, `status`, `independent`.
- `_composition_digest` is `sha256(_PROVENANCE_SALT + canonical(payload))`, where
  `payload` covers each accepted observation's metric/concept/unit/period/accession/
  cik/**value**/provenance/**decision fingerprint**, the annual facts (value +
  provenance), refusals and `debt_selection_ok`. It deliberately includes numeric
  values and the M3 decision, because `CompositionResult.as_dict()` omits both.
- `verify_production_provenance` returns `True` only when: the object is an
  `_EvidenceProvenance`, its marker is the private sentinel, status is
  `EVIDENCE_READY_UNQUALIFIED`, `independent is True`, the recomputed digest of the
  **current** `result.composition` equals the sealed digest, and
  `(cik, accession, payload_sha256)` match the result. It is **not** derived from the
  public `independent` boolean.
- The bridge (`sec_evidence_bridge.py`) calls `verify_production_provenance` **after**
  the independent and reconciled checks and **before** reading the composition; a
  failure returns `BridgeStatus.PROVENANCE_INVALID`. `qualified` stays `False`.

**Trust boundary / limitations (honest):** this prevents *ordinary API-level forgery*
(constructing/copying/mutating a `SecIngestionResult` through public fields) and
*accidental mutation*. It is **not** cryptographic security: a caller who imports the
private module internals (`_EvidenceProvenance`, `_PROVENANCE_SALT`) or monkeypatches
the module can forge it — explicitly out of scope for a single-user application. A
Python private variable is not a security boundary against arbitrary runtime
tampering; it only removes the *public* forgery path.

## 4. Mutation, copying and serialization

- **Value/decision mutation:** the digest covers numeric values and the decision
  fingerprint, so a mutated composition no longer matches the sealed digest →
  `PROVENANCE_INVALID` (`test_value_mutated_composition_refused`,
  `test_decision_replacement_refused`).
- **Composition replacement:** `dataclasses.replace(result, composition=…)` keeps the
  old capability but the new composition's digest differs → `PROVENANCE_INVALID`
  (`test_post_ingestion_composition_replacement_refused`).
- **Caller-constructed result:** `SecIngestionResult(..., independent=True,
  composition=genuine)` carries `provenance=None` → `PROVENANCE_INVALID`
  (`test_caller_created_result_with_independent_true_refused`).
- **Serialization:** `SecIngestionResult.as_dict()` never includes the capability
  (only `provenance_present: bool`); `_EvidenceProvenance.__reduce__` raises, so
  `pickle.dumps(result)` raises `TypeError`; a reconstructed result has no capability →
  `PROVENANCE_INVALID` (`test_serialization_cannot_recreate_provenance`).
- **Test-only mint:** `tests/test_t64_sec_evidence_bridge.py::_mint/_mutate` construct a
  capability (importing private internals) **only** to reach the bridge's
  post-provenance downstream gates; production code exposes no minting API.

## 5. A3 real `FinancialData` currency refusal

The T64 `_data()` `SimpleNamespace` fixture could not be enumerated by
`valuation_data_fingerprint` (`_object_fields` requires a dataclass/mapping), so it hit
`CONTEXT_CONSTRUCTION_ERROR:IdentityError` before the currency check. New test
`TestRealFinancialDataCurrencyRefusal::test_real_financial_data_reaches_currency_refusal`
builds a **genuine `FinancialData`** (`data.models.FinancialData` with real
`MarketData`/`FinancialStatement`, all USD) and calls the real
`build_qualification_context(data, observations=bridge.observations,
mappings=bridge.mappings)`. Observed refusal: `REJECTED`,
`reasons == ('CURRENCY:EVIDENCE_CURRENCY_MISSING',)`. Assertions: the exact reason is
present; no `IdentityError`/`CONTEXT_CONSTRUCTION_ERROR` in reasons; `status !=
"QUALIFIED"`; `context is None`. No `SimpleNamespace`, mock or monkeypatch is used for
the data object.

## 6. Files changed and concise diff summary

| File | Change | sha256 |
|---|---|---|
| `analysis/sec_evidence_ingestion.py` | + provenance seal: imports (hashlib/json/secrets), `_PROVENANCE_SALT`/`_PROVENANCE_MARKER`, `_composition_digest` (values+decision), `_EvidenceProvenance`, `verify_production_provenance`; `SecIngestionResult.provenance` field + `provenance_present`; mint at EVIDENCE_READY; `__all__` export | `bdd8f375…` |
| `analysis/sec_evidence_bridge.py` | import verifier; `BridgeStatus.PROVENANCE_INVALID`; gate after reconciled check | `2ebb5a69…` |
| `tests/test_t64_sec_evidence_bridge.py` | test-only `_mint/_mutate`; crafted-composition tests routed through `_mutate`; new `TestProvenanceBoundary` (8) + `test_decision_replacement_refused` + `TestRealFinancialDataCurrencyRefusal` (A3) | `cc52c6db…` |

Cumulative diff vs HEAD for the ingestion module is +141 lines (T64's uncommitted +8
plus T66's provenance block); the bridge and test files are untracked (created in T64).
No solver / WACC / qualification-rule / pipeline / Telegram change.

## 7. Focused test results

- T64/T66 bridge suite: **38 passed** (28 T64 + 10 T66).
- SEC/ingestion/composer/provenance batch (T47,T49,T51,T55,T57,T59,T61,T64): **267 passed**.
- Qualification/evidence/debt/report batch (T27,T29,T31,T33,T37×5,T39,T41,T43,
  reporting, share-basis, precision, golden) + T64/T66: **487 passed**.

## 8. Full test-suite results

| Chunk | Result |
|---|---|
| top-level (`tests/` excl stress/audit) | 3104 passed / 22 skipped |
| audit controls (`tests/audit/`) | 1673 passed / 3 skipped |
| stress (excl t10) | 165 passed / 1 skipped |
| stress t10 (mutation) | 18 passed |
| **Total** | **4960 passed / 0 failed / 26 skipped** (T64 baseline 4950 + 10 T66) |

## 9. Lint results

`ruff check --select E4,E7,E9,F` on the three changed files → **All checks passed!**

## 10. Mutation-test results

| Mutation | Expected | Observed |
|---|---|---|
| M1 — disable bridge provenance gate (`if False and …`) | A1 refusal tests fail | **5 failed** (caller-created, missing, value-mutated, replacement, serialization) |
| M2 — digest ignores numeric values | value-mutation test fails | **1 failed** (`test_value_mutated_composition_refused`) |
| M3 — `verify_production_provenance` always True | A1 refusal tests fail | **6 failed** |

All mutations restored; shas re-verified (`1261666a…` ingestion intermediate, bridge
`2ebb5a69…`). No mutation markers remain.

## 11. Remaining limitations and risks

- Provenance is **in-process capability**, not cryptographic: importing private
  internals / monkeypatching is out of scope (documented). Real cryptographic
  provenance still requires the unprovisioned production signer.
- The bridge remains **unqualified**; the builder still rejects annual-only evidence
  (currency/security/derived + TTM missing) — T65 §6/§7 gap unchanged.
- `ingest_sec_evidence` still has **no production caller** (not live-wired).
- TTM/balance-sheet ingestion remains INCOMPLETE; production signer `UNAVAILABLE_NO_KEY`.

## 12. Explicit confirmation

No live wiring; no `/val`/`ValuationPipeline`/`ModelRouter`/model-routing change; no
signer provisioning; no TTM/BS ingestion; no M5; no threshold/evidence relaxation; no
synthetic evidence; no commit/push/merge/PR/deploy. **Production Readiness remains
BLOCKED. Live wiring remains NOT AUTHORIZED. M5 remains PROHIBITED.**

**T66 Role A implementation complete — pending independent Role B review.**
