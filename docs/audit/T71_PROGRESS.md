# T71 Progress — Role B independent review of T70

## Status: complete — verdict ACCEPT WITH REQUIRED AMENDMENTS (R1, L2)

## Done
- Integrity: HEAD b85f8dd unchanged. T70: builder 6c103c98, new test 1cda50bc, T64 test 4c021d47; T66 ingestion bdd8f375 / bridge 2ebb5a69 unchanged. No commit/push.
- G1 currency: correct/fail-closed; all 10 matrix cases refuse (probed); matching -> CONTEXT_SHARE_CONCEPT_MISSING.
- G2 security identity: WEAK — identifier bound + fingerprinted, but validator check vacuous through builder (context value = data value); not cross-checked vs ticker; data=MSFT/ticker=AAPL proceeds. Masked by incomplete TTM (share-concept gate). R1.
- G3 share concept: correct (from shares_outstanding; absent -> CONTEXT_SHARE_CONCEPT_MISSING).
- G4 mapping: defended (key-set builder check + qualify_fact concept-binding catches swapped when reachable).
- G5 ticker: correct (TARGET_TICKER_CONFLICT / TARGET_TICKER_MISSING; case/whitespace normalized).
- Tests: targeted 284; qual/evidence/report 442; batch1 771/20 skip; batch2 2349/2 skip; stress 183/1 skip; audit 1673/3 skip => 4976 passed / 26 skipped / 0 failed.
- Ruff: builder 6 pre-existing errors (3 F401 + F811 + F402 + F822), 0 new from T70 (0 import lines changed); tests clean. Report understated (said 3 F401). L2.
- Mutations: M1 currency off 3 failed; M2 mapping off 2 failed; M3 ticker off 1 failed; M4 share-guard off 1 failed; restored 6c103c98 (verified), no markers.
- Boundary: ingestion/bridge no production caller; builder called via qualification_context/qualified_snapshot branches only (T70 observations branch not live-wired); /val, ValuationPipeline, ModelRouter unchanged; no signer; TTM/BS incomplete; G-7 outstanding.

## Findings
- R1 (MEDIUM, required): G2 security identity not cross-checked vs ticker; vacuous validator check; document limitation or cross-check before live integration. Not a false-SOLVED today (masked by incomplete TTM).
- L2 (LOW, required doc): Ruff pre-existing count is 6, not 3 F401; T70 added 0.
- L3 (LOW, info): mapping binding key-based; swapped mapping caught only by qualify_fact when reachable.

## Boundary
Production Readiness BLOCKED. Live wiring NOT AUTHORIZED. M5 PROHIBITED.
