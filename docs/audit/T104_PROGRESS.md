# T104 Progress — PIT Pipeline Production-Path Audit + R-C4

## Status
Audit complete. **No PIT production bug confirmed** → **no production change made**.
Production `build_qualification_context` is called without SEC observations and
fails closed (`UNAVAILABLE_NO_EVIDENCE`). The PIT pipeline works when invoked but
is not wired (Live qualification wiring NOT AUTHORIZED). R-C4 test added + M7 caught.

## Changed
- `tests/test_t104_pit_pipeline_production_path.py` (`4f948a0e…`): new (6 tests).
- No production source change.

## Findings
- Production path: `telegram_bot.py:164` → `build_qualification_context(data,
  ticker, cutoff)` (no observations) → `UNAVAILABLE_NO_EVIDENCE` → Reverse DCF
  without qualified PIT evidence (fail closed, no SOLVED).
- `ingest_sec_evidence` / `build_share_count_evidence` are test-only (no production
  caller). `ingest_sec_evidence` composes + returns observations when invoked.
- No bug in builder or pipeline; the gap is the intentional, out-of-scope wiring.

## R-C4 / M7
- R-C4 test proves the independent re-hash rejects `sha256(body) != reported` (None,
  no fact, no text fallback) and accepts the correct digest.
- M7 (bypass re-hash → `if False`): `test_rehash_rejects_wrong_digest_no_fact_no_text_fallback`
  → **1 failed** (`assert res is None`); restored, hash `06fe77bf…` verified.

## R-D2 / R-D3 (documented, preserved)
- R-D2: `FilingShareFact.as_dict()` excludes `identity`; Phase C must consume
  `FilingShareFact.identity` directly.
- R-D3: `_raw_bytes`/`_identities` are audit state, not fact→filing bindings.

## Regression
- Focused 321 passed; top-level 3410/21; stress 165/1 + 18; audit 1673/3 →
  **5266 passed / 25 skipped / 0 failed**. Ruff clean.
- T66/T93/T95/T97 + production files byte-identical; no cache; HEAD `fd99f4f`.

## Final status
- Genuine SEC ShareFact producer: NOT AVAILABLE
- Genuine positive SEC ShareFact qualification path: NOT AVAILABLE
- ShareFact provenance: NOT MINTED
- Live qualification wiring: NOT AUTHORIZED
- Production readiness: BLOCKED
- M5: PROHIBITED
