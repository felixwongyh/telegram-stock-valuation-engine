# T74 — Role A: Identity Review Amendments (R1, R2, R3)

Governing rule: **Never produce a false SOLVED; fewer SOLVED is acceptable.** Scope: T73 R1/R2/R3
only. No commit/push/merge/PR/deploy. **Production Readiness BLOCKED; Live Wiring NOT AUTHORIZED;
M5 PROHIBITED.**

## 1. Baseline

| Item | Value |
|---|---|
| Branch | `agent/t18-a03-m5-phase1a-fix2` |
| HEAD | `fd99f4f` (matches expected) |
| T73 report | `docs/audit/T73_ROLE_B_INDEPENDENT_SECURITY_IDENTITY_REVIEW.md` ✓ |
| Production bridge/ingestion | unchanged (not touched) |

## 2. R1 — International ticker formats (CLOSED)

**Defect:** `_looks_like_ticker` required a leading alphabetic char, rejecting valid
exchange-suffixed numeric-leading symbols (`9988.HK`, `0700.HK`, `600519.SS`) even when
identical to the ticker.

**Exact ticker-format contract** (matches the Yahoo provider the repo uses):

- US-style: alpha-leading, 1–10 chars, `[A-Z0-9.-]` — e.g. `AAPL`, `BRK.B`, `BRK-B`.
- International: numeric-leading root + `.` + 1–3 letter exchange suffix — e.g. `9988.HK`,
  `0700.HK`, `600519.SS`, `7203.T`.
- Compared as **strings** (no int conversion, no zero-stripping, no suffix loss): `0700.HK`
  ≠ `700.HK`.
- Rejected (unverifiable): colon-qualified (`AAPL:NASDAQ`), FIGI-length values
  (`BBG000B9XRY4`, 12 chars > 10), bare numerics without a suffix (`9988`).

**No equivalence mappings introduced.** Distinct identifiers never collapse to one identity;
mismatches are `SECURITY_IDENTIFIER_MISMATCH`, non-ticker shapes are `SECURITY_IDENTITY_UNVERIFIABLE`.
The former ADR-vs-ordinary case (`BABA` ticker vs `9988.HK` identifier) is now correctly a
**mismatch** (both ticker-shaped, different securities) rather than "unverifiable" — still a refusal.

**Limitation (documented):** the contract is the Yahoo symbol format only. Any provider whose
symbol format differs must be validated against that provider's contract before live integration.

## 3. R2 — Branch identity boundaries (CLOSED — documentation)

See `docs/audit/T74_ROLE_A_IDENTITY_BRANCH_BOUNDARIES.md`. Summary:

| Branch | Identity authority | Missing identifier | Reach QUALIFIED |
|---|---|---|---|
| observations/mappings | ticker (cross-checked) + CIK | rejected | No (signer/TTM/BS) |
| qualification_context | ticker (cross-checked) + CIK | not rejected for identity (refused later) | only with signer + full TTM/BS |
| qualified_snapshot | **entity CIK** + cutoff + facts | n/a | yes, only with a genuine (signer-issued) snapshot |

**Flagged limitation (reported, not redesigned):** the `qualified_snapshot` branch binds the
issuer **entity (CIK) + cutoff + qualified facts**, not the ticker/share class. For a dual-class
issuer a genuine snapshot of one class would be entity-consistent with another class. This is
**pre-existing (T33/T35)**, **signer-gated** (no production signer → not reachable today), and
**out of T74 scope**. Reported as a **live-integration blocker item for T75** (snapshot must bind
ticker/share class before live wiring). No branch reaches QUALIFIED with a contradictory **ticker**.

## 4. R3 — Data-side mismatch regression (CLOSED)

Added `tests/test_t72_security_identity.py::TestDataSideIdentityMismatch`, exercising the
**`qualification_context` branch**:

- `ticker="AAPL"`, `context.security_identifier="AAPL"`, `data.market.security_identifier="MSFT"`
  → `SECURITY_IDENTIFIER_MISMATCH` (data-side check is load-bearing).
- Inverse: context `"MSFT"`, data `"AAPL"` → `SECURITY_IDENTIFIER_MISMATCH` (context-side check).
- Both assert `status == "REJECTED"`, `status != "QUALIFIED"`, `context is None`, and the exact
  reason tuple. The test reaches the identity gate (currency/cutoff/CIK/ticker pass) — not an
  unrelated missing-data gate.

## 5. Mutation results (all detected, restored, sha verified)

| Mutation | Targeted tests | Result |
|---|---|---|
| Disable mismatch detection | T72 identity suite | **9 failed** |
| Disable missing-identifier refusal | T72 identity suite | **2 failed** |
| Disable **data-side** identity check | `TestDataSideIdentityMismatch` | **1 failed, 1 passed** (data-side test fails) |
| Remove identity from signed payload | `TestIdentityFingerprint` | **2 failed** |

All mutations restored; builder sha re-verified (`a6bfeb4c…`). No markers left.

## 6. Tests and Ruff

| Chunk | Result |
|---|---|
| T72 + T70 + T64/T66 + qualification/SEC/audit batch | **809 passed** |
| top-level (`tests/` excl stress/audit) | 3146 passed / 22 skipped |
| audit controls | 1673 passed / 3 skipped |
| stress (excl t10) | 165 passed / 1 skipped |
| stress t10 | 18 passed |
| **Total** | **5002 passed / 0 failed / 26 skipped** (T72 4991 + 11 T74) |

Ruff `E4,E7,E9,F`: `tests/test_t72_security_identity.py` **clean**. Builder retains its **six
pre-existing** errors (3 F401, 1 F811, 1 F402, 1 F822); T74 changed no import lines there and
introduced no new Ruff errors. No unrelated lint cleanup.

## 7. Changed files and hashes

| File | sha256 |
|---|---|
| `analysis/evidence_context_builder.py` | `a6bfeb4c96c9d1e06353dde297ecb11a177daab7aa08d6115e8e2c040091e8d5` |
| `tests/test_t72_security_identity.py` | `6b22ba202fdd9e34237da7771c32df50c46d8cb45b880a191c7f6956d55c1790` |

Production bridge/ingestion: unchanged (T64/T66 hashes).

## 8. Preserved controls

Currency hard gate, ticker conflict, share-concept, mapping↔observation binding, provenance
digest/capability seal, availability/cutoff, signed-payload identity binding, revalidation, and
`QualifiedSnapshot` authority boundaries are all unchanged. No T64–T69 accepted code was altered.

## 9. Remaining limitations

- Provider data model still lacks a declared/populated `MarketData.security_identifier`; the
  evidence-ingestion branch therefore refuses until it is populated (not solved by this task).
- `qualified_snapshot` entity-only binding (dual-class) — flagged for T75 (signer-gated, pre-existing).
- TTM/balance-sheet ingestion incomplete; no production signer; no live wiring.

## 10. Final status

- **R1: CLOSED.**
- **R2: CLOSED** (documentation; entity-vs-share-class snapshot limitation flagged for T75).
- **R3: CLOSED.**
- **T72: pending T75 independent review.**
- Production Readiness: **BLOCKED.** Live Wiring: **NOT AUTHORIZED.** M5: **PROHIBITED.**

No commit/push/merge/PR/deploy. **T74 Role A complete — pending independent Role B review.**
