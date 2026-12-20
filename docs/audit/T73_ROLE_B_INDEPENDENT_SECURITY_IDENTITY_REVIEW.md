# T73 — Role B Independent Review: T72 Security Identity Cross-Validation

**Role:** Independent Reviewer (Role B). Read-only; audit docs only.
**Governing rule:** 宁可少一只 SOLVED，也不能多一只错误的 SOLVED.

---

## 1. Repository integrity

- Branch `agent/t18-a03-m5-phase1a-fix2`; **HEAD `fd99f4f`** ("feat(sec): SEC evidence bridge, builder contract & security identity (T63–T72)"). Working tree **clean** before review.
- T72 production/test files: `analysis/evidence_context_builder.py` (`9d2acba4…`), `tests/test_t72_security_identity.py` (new), plus the T70/T64 tests.
- `analysis/sec_evidence_ingestion.py` `bdd8f375…`, `analysis/sec_evidence_bridge.py` `2ebb5a69…` (unchanged from T66).
- Role B made no changes; all probes run from `/tmp`; mutations restored and re-verified.

## 2. Formal verdict

**ACCEPT WITH REQUIRED AMENDMENTS.**

T70 R1 is closed: the vacuous self-validation is replaced by cross-validation against the **ticker** (an independent identity), the validator checks **both** the context- and data-declared identifiers, and the ingestion branch **requires** a declared identifier. No false-SOLVED path found. Remaining bounded issues (R1–R3) are fail-closed / coverage / documentation and must be corrected before live integration.

## 3. T70 R1 closure assessment

- `_security_identity_issue(declared, ticker)` (`evidence_context_builder.py:132`): absent/empty → `None`; non-ticker-shaped → `SECURITY_IDENTITY_UNVERIFIABLE`; ticker-shaped but ≠ ticker → `SECURITY_IDENTIFIER_MISMATCH`; consistent → `None`.
- `_validate_context` (L1355-1368) iterates **both** `context.security_identifier` and `data.market.security_identifier` and validates each against `target_ticker`. Copying an inconsistent value into the context cannot bypass (the data-side check fires).
- Evidence-ingestion branch (L1727-1737) **requires** `data.market.security_identifier` (absent → `SECURITY_IDENTITY_UNVERIFIABLE`), then binds it.
- **R1 root cause fixed**: identity is no longer compared against a field populated from the same value.
- Verified matrix via the ingestion branch (T72 test) and the function level: AAPL/AAPL→pass; AAPL+MSFT / MSFT+AAPL→`SECURITY_IDENTIFIER_MISMATCH`; missing ticker→`TARGET_TICKER_MISSING`; missing/empty→`SECURITY_IDENTITY_UNVERIFIABLE`; FIGI/exchange→`SECURITY_IDENTITY_UNVERIFIABLE`; share classes→mismatch. Consistent cases reach the next real gate (`CONTEXT_SHARE_CONCEPT_MISSING`), never QUALIFIED.

## 4. Identity semantics and ticker-format compatibility

`security_identifier` is a **ticker-based** assertion (not FIGI/exchange QName), not a declared `MarketData` field, not provider-populated today. `_looks_like_ticker` = 1–10 chars, first char **alpha**, rest alnum/`.`/`-`.

Probed:

| Value | looks_like | issue (consistent) |
|---|---|---|
| AAPL / BRK.B / BRK-B / BABA / SHOP.TO | True | None (accepted) |
| BRK.A vs ticker BRK.B | True | `SECURITY_IDENTIFIER_MISMATCH` |
| 9988.HK / 0700.HK / 600519.SS | **False** | `SECURITY_IDENTITY_UNVERIFIABLE` |
| AAPL:NASDAQ / BBG000B9XRY4 | False | `SECURITY_IDENTITY_UNVERIFIABLE` |

**Finding (R1, LOW-MEDIUM):** numeric-start tickers (valid HK/SSE formats: `9988.HK`, `0700.HK`, `600519.SS`) are rejected as `SECURITY_IDENTITY_UNVERIFIABLE` **even when consistent with the ticker**, because `_looks_like_ticker` requires a leading alpha. This is fail-closed (refusal, never QUALIFIED) but arbitrarily rejects valid supported non-US formats. The T72 report mentions `9988.HK` as "not ticker-shaped" but does not state the **limitation** (US-alpha-start only). Required: document the exact limitation, or extend the ticker-shape check to accept numeric-start tickers (without inventing equivalence mappings).

## 5. Missing-identity path coverage

- **Evidence-ingestion branch** (`observations`/`mappings`): requires the identifier; absent → `SECURITY_IDENTITY_UNVERIFIABLE`. ✅
- **`qualification_context` branch** (caller-supplied `ValuationEvidenceContext`): `_validate_context` checks the identifier **if present** (mismatch → `SECURITY_IDENTIFIER_MISMATCH`); **absent → `None`** (not rejected for identity). The `_validate_context` still **never** returns QUALIFIED (refuses at share-concept / attestation / TTM gates), so a missing identity yields REJECTED — but not for the identity reason.
- **`qualified_snapshot` branch**: `validate_snapshot_values` binds the **entity (CIK)** + cutoff + facts; it does **not** read `security_identifier`. A genuine `QualifiedSnapshot` (opaque capability, non-serializable, immutable) for the same CIK with a different ticker would pass — but the entity is the same CIK, so this is entity-consistent, not a wrong-security.

**Finding (R2, LOW):** missing-identity coverage is branch-dependent; only the ingestion branch requires it. The boundary should be documented (ticker-based contract on the ingestion branch; check-if-present on the `qualification_context` branch; entity-CIK on the snapshot branch).

## 6. Signature / revalidation

- `evidence_context_payload` (L162) includes `security_identifier` (and ticker/currency/cutoff/share_*). Attestation signs this payload, so a changed identity changes the signature. **M4 (remove identity from payload) → 2 failed** — confirms the payload binding is load-bearing.
- `context_provenance_digest` remains observation-provenance-only by design; the separate signed payload binds identity. Verified from code, not the report.
- `QualifiedSnapshot` is immutable + non-serializable (`__setattr__`/`__reduce__` raise); a forged/deserialized snapshot cannot inherit qualification.

## 7. Adversarial and mutation test results

Adversarial matrix (function + ingestion-branch level): all mismatch / missing / non-ticker cases → REJECTED (`SECURITY_IDENTIFIER_MISMATCH` / `SECURITY_IDENTITY_UNVERIFIABLE` / `TARGET_TICKER_MISSING`); consistent → reaches `CONTEXT_SHARE_CONCEPT_MISSING`; none QUALIFIED.

Mutations (record sha → mutate → confirm → restore → verify `9d2acba4…`):

| Mutation | Result |
|---|---|
| M1 disable mismatch detection | **4 failed** (caught) |
| M2 bypass missing-identifier refusal | **2 failed** (caught) |
| M3 drop the data-side identity check | **15 passed — NOT caught** |
| M4 remove identity from signed payload | **2 failed** (caught) |

**Finding (R3, LOW):** the T72 test does not cover a **data-only** mismatch (context consistent, `data.market.security_identifier` inconsistent) — reachable only via the `qualification_context` branch, which the T72 test does not exercise. Dropping the data-side check (M3) is not detected. The code does check both, but the test does not lock it. Required: add a data-only mismatch test through the `qualification_context` branch.

## 8. Regression results

| Group | Result |
|---|---|
| T72 + T70 + T64/T66 + T61 + T59 + T55 + T57 + T47 | **215 passed** |
| `tests/test_[a-m]*.py` | 771 passed / 20 skipped |
| `tests/test_[n-z]*.py` | 2364 passed / 2 skipped |
| `tests/stress/` | 183 passed / 1 skipped |
| `tests/audit/` | 1673 passed / 3 skipped |
| **Total** | **4991 passed / 0 failed / 26 skipped** |

Matches T72 (4976 + 15). No T72-introduced failures.

## 9. Ruff

`ruff check --select E4,E7,E9,F`: T72/T70/T64 test files **clean**. The builder retains **6 pre-existing errors** at HEAD (3 F401 + F811 + F402 + F822; line numbers shifted by T72's insertions). T72 changed **no import lines** and introduced **0** new errors. The T72 report **corrects** the L2 count to 6 (`T70_ROLE_A_...md` / `T70_PROGRESS.md` updated) — L2 resolved.

## 10. Production boundary

- No `/val`, `ValuationPipeline`, `ModelRouter`, routing change; no SEC ingestion/bridge live wiring; no signer; no TTM/BS; no M5; no threshold/evidence relaxation; no guessed identity mapping; no synthetic evidence.
- `security_identifier` remains an **optional attribute**, **not** a declared/populated `MarketData` field (providers do not set it). Practical consequence: the evidence-ingestion branch **refuses every snapshot** (`SECURITY_IDENTITY_UNVERIFIABLE`) until a data-layer task declares/populates it. The ingestion branch is not live-wired, so production is unaffected today.

## 11. Remaining limitations and required amendments

- **R1 (LOW-MEDIUM):** document the ticker-format limitation (US-alpha-start tickers only; numeric-start HK/SSE tickers → `SECURITY_IDENTITY_UNVERIFIABLE`), or extend `_looks_like_ticker` to accept numeric-start tickers (no equivalence guesses).
- **R2 (LOW):** document the missing-identity branch boundary (ingestion branch requires; `qualification_context` checks-if-present; `qualified_snapshot` binds entity CIK).
- **R3 (LOW):** add a data-only mismatch test via the `qualification_context` branch (M3 currently uncaught).
- Pre-existing: TTM/BS incomplete; signer unprovisioned; G-7 untouched; `security_identifier` not provider-populated.

## 12. Final status

- **T72 implementation acceptance:** ACCEPT WITH REQUIRED AMENDMENTS (R1–R3).
- **Security identity contract acceptance:** accepted as a **ticker-based** contract; the numeric-start/non-US limitation (R1) must be documented or widened.
- **Production readiness:** **BLOCKED.**
- **Live wiring authorization:** **NOT AUTHORIZED.**
- **M5 authorization:** **PROHIBITED.**

No commit/push/merge/PR/deploy; Role B made no production or test changes.

**Report SHA256:** `d3cf13b27260ba2b73a1223684ebdef2abfc8fb515e0116066cc86791dd95a2b`
