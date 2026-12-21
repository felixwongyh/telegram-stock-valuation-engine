# T73 Progress — Role B independent review of T72

## Status: complete — verdict ACCEPT WITH REQUIRED AMENDMENTS (R1, R2, R3)

## Done
- Integrity: HEAD fd99f4f (T63–T72 commit), clean tree. T72 builder 9d2acba4, T72 test new; T66 ingestion bdd8f375 / bridge 2ebb5a69 unchanged. No Role B changes; mutations restored 9d2acba4, no markers.
- R1 (T70): CLOSED — _security_identity_issue cross-validates declared id vs ticker; _validate_context checks BOTH context + data ids; ingestion branch requires id. Self-validation gone.
- Mismatch/non-ticker/missing -> REJECTED (SECURITY_IDENTIFIER_MISMATCH / SECURITY_IDENTITY_UNVERIFIABLE / TARGET_TICKER_MISSING). Consistent -> reaches CONTEXT_SHARE_CONCEPT_MISSING, never QUALIFIED.
- Ticker matrix: ordinary/dotted/hyphenated/ADR/alpha-start-non-US pass; numeric-start (9988.HK,0700.HK,600519.SS) + exchange/FIGI -> UNVERIFIABLE.
- Mutations: M1 4 failed; M2 2 failed; M3 (drop data-side check) 15 passed = NOT caught; M4 (payload) 2 failed.
- Tests: targeted 215; [a-m] 771/20 skip; [n-z] 2364/2 skip; stress 183/1 skip; audit 1673/3 skip => 4991 passed / 26 skipped / 0 failed.
- Ruff: builder 6 pre-existing (3 F401+F811+F402+F822), T72 test clean, 0 new; T72 corrected L2 count to 6.

## Findings (no false-SOLVED)
- R1 (LOW-MEDIUM): _looks_like_ticker rejects numeric-start valid non-US tickers even when consistent -> document limitation or widen check (no equivalence guesses).
- R2 (LOW): missing-identity coverage branch-dependent (ingestion requires; qualification_context checks-if-present; snapshot binds entity CIK) -> document boundary.
- R3 (LOW): T72 test lacks a data-only mismatch case (M3 uncaught) -> add test via qualification_context branch.

## Boundary
T72 impl: ACCEPT WITH REQUIRED AMENDMENTS. Identity contract: accepted (ticker-based; R1 limitation). Production Readiness BLOCKED. Live wiring NOT AUTHORIZED. M5 PROHIBITED.
