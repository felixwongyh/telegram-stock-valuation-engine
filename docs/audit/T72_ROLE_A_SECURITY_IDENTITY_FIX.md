# T72 — Role A: Security Identity Cross-Validation & Audit Accuracy Fix

Governing rule: **Never produce a false SOLVED. Fewer SOLVED results are acceptable.**
Scope: T71 **R1** (security identity validation was vacuous) and **L2** (Ruff audit doc).
**No live wiring; no signer; no TTM/BS; no M5. Production Readiness remains BLOCKED.**

## 1. Baseline repository integrity and hashes

| Item | Value |
|---|---|
| Branch | `agent/t18-a03-m5-phase1a-fix2` |
| HEAD | `b85f8dd97f2edc395eef647b8cf97b9501b20e50` |
| T71 report | `docs/audit/T71_ROLE_B_INDEPENDENT_T70_BUILDER_REVIEW.md` ✓ |
| Bridge/ingestion (unchanged) | ingestion `bdd8f375…`, bridge `2ebb5a69…` |

## 2. Actual security identifier type and semantics

- `security_identifier` is **not a declared `MarketData` field**; it is an optional attribute
  (set via `setattr`) plus a declared `ValuationEvidenceContext` field. In the only consumer
  (`tests/audit/test_t18_a04_…:378`) it is set to `"AAPL"` for ticker `"AAPL"` — i.e. it is a
  **ticker-based identity assertion**, not a FIGI/exchange QName.
- Providers do not populate it today (`grep data/` → none). So in production it is absent.

## 3. Root cause of R1

The observations branch set `context.security_identifier = data.market.security_identifier`,
and the validator compared `data.market.security_identifier` to `context.security_identifier`.
Both values came from the **same field**, so the comparison was self-validation: a
`ticker="AAPL"` / `market.security_identifier="MSFT"` pair passed (masked today by missing
TTM, but a latent defect for future live integration). When both were absent the check was
silently skipped entirely.

## 4. New cross-validation contract

The identity contract is **ticker-based**. The validator now cross-validates every declared
identifier against the **ticker** (an independent identity), never against a context field
populated from the same value:

- `_looks_like_ticker(raw)`: 1–10 chars, first alpha, rest alnum/`.`/`-` — classifies the
  **refusal code only** (not an equivalence rule).
- `_security_identity_issue(declared, ticker)`:
  - absent/empty → `None`;
  - not ticker-shaped (FIGI `BBG…`, `AAPL:NASDAQ`, `9988.HK`, …) → `SECURITY_IDENTITY_UNVERIFIABLE`;
  - ticker-shaped but ≠ ticker (case/whitespace normalised) → `SECURITY_IDENTIFIER_MISMATCH`.
- The validator checks **both** `context.security_identifier` and
  `data.market.security_identifier`, so copying an inconsistent value into the context cannot
  bypass it.
- The evidence-ingestion branch now **requires** a declared identifier and refuses
  `SECURITY_IDENTITY_UNVERIFIABLE` when absent (fail closed), then binds the validated value.

## 5. Missing / ambiguous identity behaviour

| Situation | Outcome |
|---|---|
| Missing ticker | `TARGET_TICKER_MISSING` (refusal) |
| Ticker present, identifier absent/empty | `SECURITY_IDENTITY_UNVERIFIABLE` (refusal) |
| Non-ticker identifier (FIGI / exchange QName / ADR code) | `SECURITY_IDENTITY_UNVERIFIABLE` (refusal) |
| Ticker-shaped identifier ≠ ticker (incl. share classes) | `SECURITY_IDENTIFIER_MISMATCH` (refusal) |
| Consistent identifier | passes identity, reaches the next real evidence gate (never QUALIFIED) |

No guessed identity mappings were introduced. The minimum additional identity data required
for live integration is documented: `MarketData.security_identifier` must be populated
(ticker-based) by the provider, or the ingestion branch refuses.

## 6. Test matrix and results

`tests/test_t72_security_identity.py` (15 tests): AAPL+AAPL (reaches real gate); AAPL+MSFT and
MSFT+AAPL → mismatch; context-copied inconsistent identifier → mismatch (no bypass); missing
ticker → `TARGET_TICKER_MISSING`; missing/empty identifier → unverifiable; whitespace/case
normalisation passes; exchange-qualified → unverifiable; FIGI → unverifiable; ADR vs ordinary
→ unverifiable; distinct share classes → mismatch; signed payload preserves/changes with
identity; provenance digest stable for same identity.

- T72 15 + T70 16 + T64/T66 38 = **69 passed**.
- Qualification/SEC/T18-A04 batch: **798 passed**.

## 7. Fingerprint / signature / revalidation

The attestation signs `evidence_context_payload`, which **includes** `security_identifier`
(and ticker/currency/cutoff). A changed identity therefore changes the signed payload, so a
signature cannot be reused across identities. `context_provenance_digest` remains
observation-provenance only (unchanged by design; not modified).

## 8. Mutation results

- M1 (disable mismatch detection → `if False and …`): **4 failed**.
- M2 (bypass missing-identifier refusal → `if False and not _sec_id`): **2 failed**.
- Both restored; builder sha re-verified (`9d2acba4…`); no markers.

## 9. Full regression and Ruff results

| Chunk | Result |
|---|---|
| top-level (`tests/` excl stress/audit) | 3135 passed / 22 skipped |
| audit controls (`tests/audit/`) | 1673 passed / 3 skipped |
| stress (excl t10) | 165 passed / 1 skipped |
| stress t10 | 18 passed |
| **Total** | **4991 passed / 0 failed / 26 skipped** (T70 baseline 4976 + 15 T72) |

Ruff `E4,E7,E9,F`: T72/T70/T64 test files **clean**. The builder file retains its
**six pre-existing** errors at baseline HEAD (3 F401, 1 F811, 1 F402, 1 F822); T72 changed
no import lines there and introduced no new Ruff errors.

## 10. Updated Ruff baseline documentation (L2)

Corrected `docs/audit/T70_ROLE_A_BUILDER_CONTRACT_IMPLEMENTATION.md` and
`docs/audit/T70_PROGRESS.md`: **six** pre-existing Ruff errors (3 F401, 1 F811, 1 F402,
1 F822), present at baseline; T70 changed zero import lines and introduced zero new Ruff
errors; no unrelated lint cleanup performed. Production imports were **not** modified.

## 11. Remaining limitations

- TTM ingestion INCOMPLETE; balance-sheet ingestion INCOMPLETE; production signer NOT
  PROVISIONED; G-7 untouched; `ingest_sec_evidence`/bridge still have no production caller.
- `security_identifier` is not yet a declared `MarketData` field nor provider-populated; the
  evidence-ingestion branch therefore refuses until it is. (Declaring/populating it is a
  data-layer change left for a future task; no guessed mapping was introduced.)

## 12. Confirmation

No `/val`, `ValuationPipeline`, `ModelRouter` or routing change; no SEC ingestion/bridge live
wiring; no signer; no TTM/BS ingestion; no M5; no threshold/evidence relaxation; no guessed
identity mapping; no commit/push/merge/PR/deploy.

**Production Readiness remains BLOCKED. Live wiring remains NOT AUTHORIZED. M5 remains PROHIBITED.**

**T72 Role A implementation complete — pending independent Role B review.**
