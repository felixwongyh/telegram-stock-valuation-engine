# T70 — Role A: Qualification Builder Contract Closure

Governing rule: **Never produce a false SOLVED. Fewer SOLVED results are acceptable.**
Scope: close the qualification builder's evidence contract in the `observations`/`mappings`
branch. **Not live wiring; no signer; no TTM/BS; no M5. Production Readiness remains BLOCKED.**

## 1. Repository baseline and hashes

| Item | Value |
|---|---|
| Branch | `agent/t18-a03-m5-phase1a-fix2` |
| HEAD | `b85f8dd97f2edc395eef647b8cf97b9501b20e50` |
| Shallow | `true` |
| T69 report | `docs/audit/T69_ROLE_B_INDEPENDENT_T68_ACCEPTANCE_REVIEW.md` ✓ |
| Bridge/ingestion (unchanged) | ingestion `bdd8f375…`, bridge `2ebb5a69…` |

## 2. Exact builder gaps found (observations/mappings branch)

The M2/M3 branch (`build_qualification_context(..., observations=, mappings=)`) built a
`ValuationEvidenceContext` **without** `currency`, `security_identifier`, and used the
**first** observation's concept as the share concept. Consequences:

- **G1 (currency):** `context.currency` was never set → `currency_consistency` always
  raised `EVIDENCE_CURRENCY_MISSING`. The currency gate was a *permanent artifact*, so the
  builder could never reach the real evidence gates (share concept / attestation / TTM / BS).
- **G2 (security identity):** `context.security_identifier` was never set → the security
  check was skipped (both empty), so a mislabelled security could not be detected.
- **G3 (share concept):** `share_concept` was taken from the *first* observation (usually
  revenue), not the `shares_outstanding` observation → wrong concept bound.
- **G4 (mapping binding):** `mappings` were copied but never bound to their observations;
  orphaned/unmapped mappings were silently accepted.
- **G5 (ticker):** the `ticker=` argument was silently ignored; the context was bound to
  `data.ticker` with no conflict check.

## 3. Field-level contract — before vs after

| Dimension | Before | After |
|---|---|---|
| Currency | never set → always `EVIDENCE_CURRENCY_MISSING` | bound from data (market→TTM→single statement); validated against evidence units/source records |
| Security identity | never set → check skipped | bound from `data.market.security_identifier`; mismatch refused (`CONTEXT_SECURITY_IDENTITY_MISMATCH`) |
| Ticker | `ticker=` ignored | `ticker=` validated vs `data.ticker` → `TARGET_TICKER_CONFLICT` |
| CIK | caller/data `target_cik`, validated vs observations | unchanged (validated; sits behind the attestation gate) |
| Share concept | first observation's concept (wrong) | `shares_outstanding` observation's concept; absent → `CONTEXT_SHARE_CONCEPT_MISSING` |
| Mappings | copied, unbound | 1:1 binding enforced → `MAPPING_OBSERVATION_MISMATCH:{ORPHAN_MAPPING,UNMAPPED_OBSERVATION}` |
| Derived metrics | not accepted via this branch | unchanged (no `derived` → FCF lineage absent → fail-closed) |
| Annual-only evidence | always currency-refused (masked real gates) | refused at the real gate (`CONTEXT_SHARE_CONCEPT_MISSING`) → never QUALIFIED |
| Attestation / TTM / BS | unreachable | reached and refused (no signer / no TTM/BS) |
| Period / accession / unit / cutoff | preserved | preserved |

## 4. Files changed

| File | Change | sha256 |
|---|---|---|
| `analysis/evidence_context_builder.py` | `_valuation_currency()` + `_mapping_binding_issues()` helpers; observations branch binds `currency`/`security_identifier`, fixes `share_concept`, enforces mapping binding; top-level `ticker=` vs `data.ticker` conflict check | `6c103c98…` |
| `tests/test_t70_builder_contract.py` (new) | 16 real-`FinancialData` tests (binding + refusals + annual-only + serialization) | `1cda50bc…` |
| `tests/test_t64_sec_evidence_bridge.py` | T68 A3 test adapted: `TestRealFinancialDataBuilderRefusal` asserts the real post-binding gate `("CONTEXT_SHARE_CONCEPT_MISSING",)` (the single-currency-error case no longer exists once currency is bound) | `4c021d47…` |

The bridge/ingestion/provenance production code is **unchanged** (hashes identical to T66).

> **T68 test adaptation:** T68 pinned `("CURRENCY:EVIDENCE_CURRENCY_MISSING",)`, which was an
> artifact of the builder *not* binding currency. With currency bound, a real `FinancialData`
> with matching currency no longer raises that; the exact-assertion intent (no unexpected
> extra reasons) is preserved against the real gate. Currency refusals are now covered by the
> T70 matrix (`MARKET/TTM/…_CURRENCY_MISSING`, data-vs-evidence mismatch).

## 5. Test and mutation results

- T70 suite: **16 passed**. T64/T66 suite: **38 passed**. Combined: **54 passed**.
- Qualification/SEC batch (T27,T29,T31,T33,T37×5,T39,T41,T43,T47,T49,T51,T55,T57,T59,T61,
  T64,T70,reporting,share-basis,precision,golden): **734 passed**.
- Mutation M1 (disable currency binding → `currency=None`): **4 failed** (matching-gate +
  missing-ticker/cik + A3). M2 (disable mapping-binding check): **2 failed** (orphan/unmapped).
  Both restored; sha re-verified (`6c103c98…`); no markers.

## 6. Full regression results

| Chunk | Result |
|---|---|
| top-level (`tests/` excl stress/audit) | 3120 passed / 22 skipped |
| audit controls (`tests/audit/`) | 1673 passed / 3 skipped |
| stress (excl t10) | 165 passed / 1 skipped |
| stress t10 | 18 passed |
| **Total** | **4976 passed / 0 failed / 26 skipped** (T68 baseline 4960 + 16 T70) |

**Ruff `E4,E7,E9,F`:** the T70 logic and the new/changed tests are clean. The builder
file carries **six pre-existing Ruff errors** present at baseline HEAD and **not touched**
by this diff (T70 changed **zero import lines** and introduced **zero new Ruff errors**;
no unrelated lint cleanup was performed):
- **3 × F401** — `dataclasses.field`, `typing.Sequence`, `valuation_qualification.QualificationStatus` unused imports.
- **1 × F811** — redefinition of unused `field` (from line 16).
- **1 × F402** — import `field` from line 16 shadowed by loop variable.
- **1 × F822** — undefined name `PRODUCTION_EVIDENCE_INGESTION_NOT_IMPLEMENTED` in `__all__`.

## 7. Remaining blockers (unchanged)

- **TTM ingestion:** INCOMPLETE — annual-only evidence cannot supply the TTM
  `revenue`/`shares_outstanding`/`free_cash_flow` the qualification gate requires.
- **Balance-sheet ingestion:** INCOMPLETE — no independently reconciled debt/cash evidence.
- **Production signer:** NOT PROVISIONED (`UNAVAILABLE_NO_KEY`) — `CONTEXT_PROVENANCE_UNATTESTED`
  still refuses every evidence context.
- **G-7:** untouched (required milestone before any live wiring).
- `ingest_sec_evidence` / bridge still have **no production caller** (not live-wired).

## 8. Confirmation

No `/val`, `ValuationPipeline`, `ModelRouter` or routing change; no TTM/BS ingestion; no
signer; no M5; no threshold/evidence relaxation; no synthetic evidence that can qualify; no
commit/push/merge/PR/deploy. The builder still refuses annual-only evidence and can never
mint QUALIFIED without a signer + TTM/BS. **Production Readiness remains BLOCKED. Live
wiring remains NOT AUTHORIZED. M5 remains PROHIBITED.**

**T70 Role A implementation complete — pending independent Role B review.**
