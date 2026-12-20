# T76 — Role A: QualifiedSnapshot Security Identity Binding (+ 7203.T Regression)

Governing rule: **Never produce a false SOLVED; fewer SOLVED is acceptable.** Scope: T75 R2
(snapshot binds security, not just CIK) + R1 (`7203.T` regression). No commit/push/merge/PR/deploy.
**Production Readiness BLOCKED; Live Wiring NOT AUTHORIZED; M5 PROHIBITED.**

## 1. T75 root cause

The `QualifiedSnapshot` capability payload bound `entity_cik` + `cutoff` + facts only. `_compute_mac`
and `require_qualified` likewise covered only `{fingerprint, cutoff, entity_cik, schema/canon canon}`.
`validate_snapshot_values` compared only CIK + cutoff. Consequently two securities sharing an issuer
CIK (GOOG / GOOGL) had interchangeable capabilities when CIK, cutoff and facts matched.

## 2. Previous snapshot authority behavior

- Capability = HMAC-SHA256 over `{fingerprint, cutoff, entity_cik, schema_version, canonicalization_version}`
  with a **process-local** `_CAPABILITY_KEY` (static HMAC, **not** a production signer — unchanged, not
  claimed equivalent).
- `compose_snapshot()` issued the capability; `require_qualified()` validated MAC/fingerprint/CIK/cutoff.
- Consumption (`validate_snapshot_values`) checked CIK + cutoff + fact periods/mapping-auth only.

## 3. New security identity binding

- `HistoricalEvidenceSnapshot` gains a `ticker` field, included in `_payload()` → `fingerprint()` →
  `_compute_mac()`. The capability therefore **cryptographically binds the security identity**: any
  ticker change changes the fingerprint and MAC.
- `compose_snapshot(ticker=...)` captures the exact normalized ticker (upper/strip; **no equivalence
  mapping, no int conversion, no suffix stripping**). `_result()`/`_build()` thread it through all
  issuance paths. Missing ticker → bound as empty (a CIK-only snapshot).

## 4. Creation and consumption validation

- **Creation:** `compose_snapshot` binds the normalized ticker into the payload/MAC. A CIK-only
  snapshot (`ticker` absent/whitespace) is bound as empty.
- **Consumption — `require_qualified(qs, *, cutoff, entity_cik, ticker=None)`:** when an independent
  `ticker` is supplied, the snapshot must bind a non-empty ticker equal to it; otherwise
  `QualificationError` ("no bound security identity" / "security identity mismatch"). MAC first, so a
  forged ticker with the original MAC is rejected.
- **Consumption — `validate_snapshot_values(..., target_ticker=...)`:** compares the snapshot's bound
  ticker to the **independently supplied current target ticker** (`target_ticker`, else `data.ticker`):
  - missing current target → `SNAPSHOT_TICKER_MISSING`;
  - CIK-only snapshot → `SNAPSHOT_SECURITY_MISSING`;
  - different ticker → `SNAPSHOT_SECURITY_MISMATCH`.
  It then passes `ticker` to `require_qualified` (defense-in-depth).
- **Consumers updated:** `build_qualification_context` `qualified_snapshot` branch passes
  `target_ticker=target_ticker` (derived from `data.ticker`, independent of the snapshot);
  `models/reverse_dcf` passes `target_ticker=getattr(data, "ticker", None)`. `final_qualification`
  already passes `target_ticker=data.ticker` into the builder, so a mismatched snapshot is rejected
  **before** `evidence_qualification_from_snapshot` runs.

## 5. Same-CIK / different-share-class adversarial tests (`tests/test_t76_snapshot_security_identity.py`)

- GOOG snapshot consumed for GOOGL (same CIK/cutoff/facts) → `SNAPSHOT_SECURITY_MISMATCH`;
  `require_qualified(..., ticker="GOOGL")` raises. Inverse GOOGL→GOOG likewise.
- Builder `build_qualification_context(GOOGL data, qualified_snapshot=GOOG)` → `REJECTED`
  (`SNAPSHOT_SECURITY_MISMATCH`), never `QUALIFIED`.
- Same security (GOOG/GOOG): identity passes (`require_qualified` returns facts); with a mismatched
  statement period the builder still refuses for a **non-identity** reason (identity does not bypass
  later gates).
- Missing identity: CIK-only snapshot → `SNAPSHOT_SECURITY_MISSING`; whitespace ticker → empty →
  `SNAPSHOT_SECURITY_MISSING`; missing current target → `SNAPSHOT_TICKER_MISSING`.
- Changed identity: GOOG vs GOOGL differ in fingerprint and MAC; a GOOGL payload carrying GOOG's MAC
  is rejected (MAC binds ticker).

## 6. Serialization / revalidation

`QualifiedSnapshot` remains opaque, immutable, and non-serializable (`__reduce__`/`__reduce_ex__`
raise). Identity is inside the exact MAC'd payload, so reconstruction/copy cannot drop it and keep
authority; a changed ticker changes the MAC and is rejected. `require_qualified` and
`validate_snapshot_values` use the same independently supplied target ticker that qualification
consumes.

## 7. Mutation results (all detected, restored, sha verified)

| Mutation | Result |
|---|---|
| M1 — ignore ticker in payload (`_build` forces `""`) | **6 failed** |
| M2 — disable `require_qualified` identity compare | **4 failed** |
| M3 — disable missing-identity refusal | **2 failed** |
| M4 — allow cross-security reuse (disable mismatch in both) | **3 failed** |

Restored; hashes re-verified (`40fd7df0…`, `b1cdfa67…`). No markers left.

## 8. R1 — `7203.T` regression

Added `7203.T` to the T72 `TestInternationalTickers` parameterization (matches itself → identity
passes to the next gate). Added `test_7203T_suffix_intact_and_distinct`: `7203.T` vs `7203.SZ` →
`SECURITY_IDENTIFIER_MISMATCH` (suffix kept); bare `7203` → `SECURITY_IDENTITY_UNVERIFIABLE` (never
int-coerced into a match). Existing ticker semantics unchanged.

## 9. Tests and Ruff

| Chunk | Result |
|---|---|
| Focused (T76 + T72 + composer + T25/T27/T35) | 335 passed |
| top-level (`tests/` excl stress/audit) | 3158 passed / 22 skipped |
| audit controls | 1673 passed / 3 skipped |
| stress (excl t10) | 165 passed / 1 skipped |
| stress t10 | 18 passed |
| **Total** | **5014 passed / 0 failed / 26 skipped** (T74 5002 + 12) |

Ruff `E4,E7,E9,F`: touched files clean; builder keeps its six pre-existing findings; no unrelated
lint cleanup.

## 10. Changed files and hashes

| File | sha256 |
|---|---|
| `analysis/historical_evidence_snapshot.py` | `40fd7df0d5e25e8cbc27d16c546ff23481872d379ac92a70548674f0b8a4c1d2` |
| `analysis/evidence_context_builder.py` | `b1cdfa67f0dc126fb29c4ecd4f05de836690a526d13bf120f39dfb910010ba11` |
| `models/reverse_dcf.py` | `12da38e4f518e0cd0925c3a9ff90e814f1c865e104b92884a4e1f624ef396dd7` |
| `tests/test_t72_security_identity.py` | `bfe66bad3e242a17e214fd72982751cc97cb26d8aa30e2768f5d26eb2957ba77` |
| `tests/test_t76_snapshot_security_identity.py` (new) | `748ff94441c7c0b096f188000c22a6e6df0e0f44f3d4aeb288228186847348cc` |

## 11. Remaining limitations

- The capability uses a **process-local static HMAC**, not a production signer (unchanged; **not**
  claimed equivalent). A process restart invalidates outstanding capabilities (correct: they are
  in-process authority).
- `compose_snapshot` still permits a CIK-only snapshot (empty ticker) at creation; it fails closed at
  **ticker-specific consumption**. Callers producing snapshots for ticker-specific qualification must
  pass `ticker`.
- Provider data model still lacks a declared/populated `MarketData.security_identifier` (unchanged);
  snapshot identity uses the target **ticker** (the repo's established normalization contract).
- TTM/balance-sheet ingestion incomplete; no production signer; no live wiring.

## 12. Final status

- **R1: CLOSED.** **R2: CLOSED.**
- Production Readiness: **BLOCKED.** Live Wiring: **NOT AUTHORIZED.** M5: **PROHIBITED.**

No commit/push/merge/PR/deploy. **T76 Role A complete — pending T77 independent Role B review.**
