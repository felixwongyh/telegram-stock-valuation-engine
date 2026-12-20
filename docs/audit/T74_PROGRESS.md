# T74 Progress — identity review amendments (R1, R2, R3)

## Completed
- Baseline `fd99f4f` (matches). Only untracked T73 docs.
- **R1 CLOSED**: `_looks_like_ticker` widened to accept exchange-suffixed numeric-leading tickers
  (`9988.HK`, `0700.HK`, `600519.SS`, `7203.T`) while still rejecting colon-qualified/FIGI-like
  values and preserving leading zeroes (string compare). No equivalence mappings. `BABA` vs
  `9988.HK` now correctly a `SECURITY_IDENTIFIER_MISMATCH`.
- **R2 CLOSED** (documentation): `docs/audit/T74_ROLE_A_IDENTITY_BRANCH_BOUNDARIES.md` documents
  the three branches. Flagged pre-existing, signer-gated `qualified_snapshot` entity-vs-share-class
  limitation for T75 (not redesigned).
- **R3 CLOSED**: `TestDataSideIdentityMismatch` (context-consistent/data-bad and inverse) via the
  `qualification_context` branch; exact `SECURITY_IDENTIFIER_MISMATCH`.

## Tests
- T72+T70+T64/T66+qual/SEC/audit batch: **809 passed**.
- Full: top-level 3146/22, audit 1673/3, stress 165/1, t10 18 →
  **5002 passed / 0 failed / 26 skipped** (T72 4991 + 11).
- Mutations: mismatch-off → 9 failed; missing-id-off → 2 failed; data-side-off → 1 failed/1 passed;
  payload-identity-off → 2 failed. All restored, sha OK.
- Ruff: T72 test clean; builder 6 pre-existing unchanged.

## Final shas
- builder `a6bfeb4c96c9d1e06353dde297ecb11a177daab7aa08d6115e8e2c040091e8d5`
- T72 test `6b22ba202fdd9e34237da7771c32df50c46d8cb45b880a191c7f6956d55c1790`

## Final
- R1/R2/R3 CLOSED. T72 pending T75 review. Production Readiness BLOCKED; Live Wiring NOT
  AUTHORIZED; M5 PROHIBITED. No commit/push/merge/PR/deploy.
