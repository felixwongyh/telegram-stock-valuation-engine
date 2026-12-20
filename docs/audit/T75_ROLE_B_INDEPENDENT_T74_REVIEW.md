# T75 — Role B Independent Review: T74 International Tickers & Identity Boundaries

**Role:** Independent Reviewer (Role B). Read-only; audit docs only.
**Governing rule:** 宁可少一只 SOLVED，也不能多一只错误的 SOLVED.

---

## 1. Repository integrity

- Branch `agent/t18-a03-m5-phase1a-fix2`; pushed baseline **HEAD `fd99f4f`** (unchanged). T74 uncommitted.
- T74 changed files: `analysis/evidence_context_builder.py` (`a6bfeb4c…`), `tests/test_t72_security_identity.py` (`6b22ba20…`, +117/−2). Unrelated docs: `T73_*`, `T74_*`. `CHANGELOG.md` modified (doc only).
- Pre-existing pushed baseline distinct from T74 (only the two files above carry logic changes). No resets; Role B made no changes; mutations restored to `a6bfeb4c…`, no markers.

## 2. Formal verdict

**ACCEPT WITH REQUIRED AMENDMENTS.**

R1 and R3 are accepted; R2 is accepted as documentation, but the `qualified_snapshot` dual-class limitation is a **REQUIRED BEFORE LIVE WIRING** item (not demonstrably blocked — the snapshot capability uses a **static** `_CAPABILITY_KEY`, not the production signer). No false QUALIFIED path found today (the `qualified_snapshot` branch binds the same entity CIK, so it is a share-class/per-share ambiguity, not a wrong-entity false qualification). No T74-introduced regression.

## 3. R1 — Ticker-format audit (ACCEPTED)

`_looks_like_ticker` (`evidence_context_builder.py:117`) widened: 1–10 chars, `[A-Z0-9.-]`; alpha-leading → ticker-shaped; numeric-leading → requires `.` + numeric root + 1–3 alpha suffix (string-only, `root.isdigit()`, no int conversion, no zero-stripping).

Independent matrix (function level):

| Ticker | Identifier | Result |
|---|---|---|
| AAPL / BRK.B / BRK-B | same | pass (`None`) |
| 9988.HK / 0700.HK / 600519.SS | same | pass |
| 7203.T | same | **pass** (verified; not in T74 test) |
| 0700.HK | 700.HK | `SECURITY_IDENTIFIER_MISMATCH` |
| 9988.HK | 0700.HK | `SECURITY_IDENTIFIER_MISMATCH` |
| AAPL | MSFT | `SECURITY_IDENTIFIER_MISMATCH` |
| AAPL | AAPL:NASDAQ | `SECURITY_IDENTITY_UNVERIFIABLE` |
| AAPL | BBG000B9XRY4 | `SECURITY_IDENTITY_UNVERIFIABLE` |
| BABA | 9988.HK | `SECURITY_IDENTIFIER_MISMATCH` |

Malformed rejected: `9988` (bare numeric), `1234567890.HK` (11 chars), `9988.HK2` (suffix not alpha), `.HK`, `9988.` → `SECURITY_IDENTITY_UNVERIFIABLE`. `12.A` is accepted (numeric root + 1-char suffix) but only as a refusal-code classifier; identity is still the exact ticker string.

**LOW (L1):** the T74 test parametrizes `AAPL, BRK.B, 9988.HK, 0700.HK, 600519.SS` but **not `7203.T`**, although the T74 report lists it. Syntax support is verified here, but not regression-locked. Add `7203.T` to the parametrize list.

## 4. Yahoo provider compatibility

- Provider uses `ticker.upper()` (string; no int conversion, no suffix stripping) — `data/providers.py:975/1599/2500`.
- Yahoo URLs use the full suffixed ticker: `/v8/finance/chart/{ticker}` (L1730/1999), `/ws/fundamentals-timeseries/.../{ticker}` (L1756), `/v10/finance/quoteSummary/{ticker}` (L2122). So `9988.HK` → `.../chart/9988.HK`. Exchange suffix preserved through fetch; cache path keys on the uppercased full ticker.

Layers reported separately: syntax acceptance ✓; provider URL support ✓ (full suffixed ticker); successful network retrieval — **not exercised** here (network/rate-limits out of scope); independent identity matching ✓ (exact string); qualification eligibility — branch-dependent (§6).

## 5. R2 — Qualification-branch audit

| Branch | Identity authority | Ticker validation | CIK | Cutoff | Missing identity | Reach QUALIFIED |
|---|---|---|---|---|---|---|
| observations/mappings | ticker (cross-checked) + CIK | yes (`_security_identity_issue`) | yes | yes | `SECURITY_IDENTITY_UNVERIFIABLE` | No (signer/TTM/BS) |
| qualification_context | ticker (cross-checked, both context+data) + CIK | yes | yes | yes | not rejected for identity (`None`), refused at later gates | only with signer + full TTM/BS |
| qualified_snapshot | **entity CIK** + cutoff + facts | **no** (ticker not read) | yes | yes | n/a | **yes**, with a genuine capability |

## 6. QualifiedSnapshot share-class limitation

- `require_qualified` (`historical_evidence_snapshot.py:551`) verifies: exact type, keyed HMAC (`_compute_mac` = `hmac.new(_CAPABILITY_KEY, …)`), fingerprint, cutoff, entity_cik. `_CAPABILITY_KEY` is a **static** module constant — **not** the production signer (`verifier_trust_anchor()` is None when `ENV_VERIFIER_MODULUS` unset).
- Consequence: `compose_snapshot()` can issue a genuine `QualifiedSnapshot` **without** the production signer; the `qualified_snapshot` branch returns **QUALIFIED** binding only the **entity CIK** (not ticker/share class).
- A dual-class issuer (e.g., GOOG/GOOGL, same CIK) → a snapshot of one class passes for the other. **Classification: REQUIRED BEFORE LIVE WIRING** (snapshot must bind ticker/share class before live wiring). It is **not** a wrong-entity false qualification (same CIK → same financials), and **not** a CRITICAL BYPASS today for entity-level qualification — but it is a real per-share/share-class gap that must be closed before live wiring. Not demonstrably "blocked".

## 7. R3 — Data-side mismatch regression (ACCEPTED)

`tests/test_t72_security_identity.py::TestDataSideIdentityMismatch` exercises the `qualification_context` branch with a full minimal context (currency + source_records + share_basis) so the currency gate passes and the **identity gate** is reached:

- context AAPL / data MSFT → `SECURITY_IDENTIFIER_MISMATCH`, REJECTED, `context is None`.
- context MSFT / data AAPL → `SECURITY_IDENTIFIER_MISMATCH`, REJECTED, `context is None`.

Both directions verified; the identity validator is reached (no currency/cutoff/CIK/TTM masking). **Mutation M3 (drop data-side check) → `TestDataSideIdentityMismatch` 1 failed / 1 passed** — the new test is load-bearing.

## 8. Signature / revalidation

- `evidence_context_payload` (L162) includes `security_identifier` (+ ticker/currency/cutoff/share_*). **M4 (remove identity from payload) → 2 failed** — binding is load-bearing.
- `context_provenance_digest` remains observation-provenance-only; the separate signed payload binds identity (verified from code).
- `QualifiedSnapshot` is immutable and non-serializable; `require_qualified` recomputes the keyed MAC + fingerprint + cutoff/entity.

## 9. Mutation results

| Mutation | Result |
|---|---|
| M1 disable mismatch detection | **9 failed** (caught) |
| M2 bypass missing-identifier refusal | **2 failed** (caught) |
| M3 drop data-side identity check | **1 failed** (`TestDataSideIdentityMismatch::test_data_side_mismatch_refused`) — caught |
| M4 remove identity from signed payload | **2 failed** (caught) |

All restored to `a6bfeb4c…` (verified); no markers.

## 10. Regression and Ruff

| Group | Result |
|---|---|
| T72/T70/T64/T61/T59/T55/T57/T47 | **226 passed** |
| `tests/test_[a-m]*.py` | 771 passed / 20 skipped |
| `tests/test_[n-z]*.py` | 2375 passed / 2 skipped |
| `tests/stress/` | 183 passed / 1 skipped |
| `tests/audit/` | 1673 passed / 3 skipped |
| **Total** | **5002 passed / 0 failed / 26 skipped** |

Matches T74 (4991 + 11). No T74-introduced failures. Ruff: builder retains **6 pre-existing** errors (3 F401 + F811 + F402 + F822; line numbers shifted by T74's insertions); T74 test clean; T74 changed no import lines, added 0 errors.

## 11. Production boundary

No `/val`, `ValuationPipeline`, `ModelRouter`, routing change; no SEC ingestion/bridge live wiring; no signer; no TTM/BS; no M5; no threshold/evidence relaxation; no guessed equivalence mappings; no synthetic evidence. `MarketData.security_identifier` remains an **optional attribute, not a declared/populated field** — the observations/ingestion branch refuses every snapshot (`SECURITY_IDENTITY_UNVERIFIABLE`) until a data-layer task populates it; the branch is not live-wired, so production is unaffected today.

## 12. Final status

- **R1 (ticker formats):** ACCEPTED (L1 low: add `7203.T` to the test parametrization).
- **R2 (branch boundaries):** ACCEPTED as documentation; `qualified_snapshot` dual-class limitation = **REQUIRED BEFORE LIVE WIRING** (bind ticker/share class).
- **R3 (data-side mismatch):** ACCEPTED (load-bearing, mutation-caught).
- **T72/T74 implementation acceptance:** ACCEPTED (R1/R2/R3 addressed; 5002 passed; no regression).
- **Security identity contract:** ACCEPTED as ticker-based (Yahoo symbol format); non-Yahoo provider formats must be validated before live integration.
- **Production readiness:** **BLOCKED.**
- **Live wiring authorization:** **NOT AUTHORIZED.**
- **M5 authorization:** **PROHIBITED.**

No commit/push/merge/PR/deploy; Role B made no production or test changes.

**Report SHA256:** `45c554e742c9c546dc04aa3c2e2b1391012ece7c7091ef80d764bfa5d4d20261`
