# T77 — Role B Independent Review: T76 Snapshot Security Identity Binding

**Role:** Independent Reviewer (Role B). Read-only; audit docs only.
**Governing rule:** 宁可少一只 SOLVED，也不能多一只错误的 SOLVED.

---

## 1. Repository integrity

- Branch `agent/t18-a03-m5-phase1a-fix2`; pushed baseline **HEAD `fd99f4f`** (unchanged). T76 uncommitted.
- T76 files: `analysis/historical_evidence_snapshot.py` (`40fd7df0…`), `analysis/evidence_context_builder.py` (`b1cdfa67…`), `models/reverse_dcf.py` (`12da38e4…`), `tests/test_t72_security_identity.py`, `tests/test_t76_snapshot_security_identity.py` (new). `CHANGELOG.md` doc only.
- No resets; Role B made no changes; all mutations restored, no markers.

## 2. Formal verdict

**ACCEPT WITH REQUIRED AMENDMENTS.**

The MAC/fingerprint binds the target ticker; the builder and `reverse_dcf` independently supply the current target ticker; GOOG/GOOGL are rejected cross-security; serialization/copy/forge cannot preserve authority. **One bounded gap:** `final_qualification.evidence_qualification_from_snapshot` calls `require_qualified` **without** `ticker`, so its own gate does not re-check identity — it is protected only because `final_qualification` calls the builder first (which rejects the mismatch). No false QUALIFIED path found today.

## 3. MAC / fingerprint binding (ACCEPTED)

- `HistoricalEvidenceSnapshot` gained `ticker: str`; `_payload()` includes `"ticker"` (L446); `fingerprint()` = sha256(canonicalize(_payload())) → binds ticker; `_compute_mac()` includes `"ticker"` (L552) **and** `"fingerprint"`.
- `_normalize_security_identity` = `str(value).strip().upper()` (no int conversion, no suffix stripping, no equivalence).
- `compose_snapshot(ticker=…)` threads ticker through every `_result(...)` call (9 sites) → `_build(ticker=_normalize_security_identity(ticker))`.
- Independent probe: GOOG vs GOOGL produce different fingerprint+MAC; a GOOGL payload carrying GOOG's MAC is rejected.

## 4. Independent target identity propagation

| Consumer | Passes current target ticker? |
|---|---|
| `build_qualification_context` `qualified_snapshot` branch → `validate_snapshot_values(..., target_ticker=target_ticker)` | **yes** (target_ticker from `data.ticker`, independent of snapshot) |
| same branch → `require_qualified(..., ticker=_current_ticker)` | **yes** (defense-in-depth) |
| `models/reverse_dcf` → `validate_snapshot_values(..., target_ticker=getattr(data,"ticker",None))` | **yes** (falls back to `data.ticker`) |
| `final_qualification` → `build_qualification_context(..., target_ticker=data.ticker)` | **yes** (builder rejects mismatch first) |
| `final_qualification.evidence_qualification_from_snapshot` → `require_qualified(snapshot, cutoff, entity_cik)` | **NO `ticker`** — see §11 R1 |

`validate_snapshot_values` order: CIK → cutoff → **ticker** (`SNAPSHOT_TICKER_MISSING` if current target empty, `SNAPSHOT_SECURITY_MISSING` if snapshot CIK-only, `SNAPSHOT_SECURITY_MISMATCH` if different) → then `require_qualified(..., ticker=)`.

## 5. Complete consumer call-site audit (production)

`require_qualified`: `evidence_context_builder.py:1592` (ticker ✓), `final_qualification.py:1328` (ticker ✗). `validate_snapshot_values`: `evidence_context_builder.py:1706` (target_ticker ✓), `models/reverse_dcf.py:593` (target_ticker ✓). `compose_snapshot`: definition only (no production caller). `evidence_qualification_from_snapshot`: `final_qualification.py:1460` (called only when `built.snapshot is not None`, i.e., after the builder accepted it).

## 6. GOOG / GOOGL adversarial results (probed)

| Snapshot | Target | require_qualified | validate_snapshot_values | Builder |
|---|---|---|---|---|
| GOOG | GOOGL | REJ "capability security identity mismatch" | `SNAPSHOT_SECURITY_MISMATCH` | `REJECTED (SNAPSHOT_SECURITY_MISMATCH)` |
| GOOGL | GOOG | REJ | `SNAPSHOT_SECURITY_MISMATCH` | — |
| GOOG | GOOG | PASS (identity) | other gates (`EVIDENCE_VALUE_MISMATCH…`) | `REJECTED` (non-identity gate) |
| GOOG | goog / "GOOG " | normalize → equal | — | — |
| GOOG | Missing (data.ticker empty) | — | `SNAPSHOT_TICKER_MISSING` | — |
| CIK-only | GOOG | REJ "snapshot has no bound security identity" | `SNAPSHOT_SECURITY_MISSING` | — |

Identity passing does not bypass later gates (same-security case still fails on value/period gates). Exact reasons verified.

## 7. Serialization / reconstruction

- `pickle.dumps` → `TypeError` (not serializable); `copy.copy`/`copy.deepcopy` → **same object** (`is` True); `QualifiedSnapshot()` → `TypeError`.
- Identity is inside the exact MAC'd payload; a changed ticker changes the MAC and is rejected. No caller-accessible constructor/factory mints authority without validation.

## 8. Static HMAC authority boundary (unchanged, explicitly not a production signer)

- `_CAPABILITY_KEY` is a module-level static key (process-local); not exposed via public API.
- `require_qualified` verifies keyed HMAC + fingerprint + cutoff + entity (+ ticker when supplied).
- `verifier_trust_anchor()` is None when `ENV_VERIFIER_MODULUS` unset → production attestation unavailable; the static HMAC is **not** claimed as production signer approval. This limitation is separate from the T76 identity-binding result (which is sound).

## 9. Mutation results

| Mutation | Result |
|---|---|
| M1 remove `"ticker"` from `_compute_mac` | **10 passed — not caught** (redundant: `fingerprint` still binds ticker → not a bypass) |
| M2 disable builder current-target comparison | **3 failed** (caught) |
| M3 allow missing snapshot ticker (builder) | **2 failed** (caught) |
| M4 `require_qualified` ticker-compare off | **2 failed** (caught) |
| M5 drop `reverse_dcf` `target_ticker` | **70 passed — not caught** (redundant: `validate_snapshot_values` falls back to `data.ticker`) |

Primary protections (M2/M3/M4) caught. M1/M5 are redundant defense-in-depth layers; removing them does not create a bypass. Restored; hashes verified (`40fd7df0…`, `b1cdfa67…`, `12da38e4…`); no markers.

## 10. Regression and Ruff

| Group | Result |
|---|---|
| T76 + T72 + T70 + T64 + T61 targeted | **121 passed** |
| `tests/test_[a-m]*.py` | 771 passed / 20 skipped |
| `tests/test_[n-z]*.py` | 2387 passed / 2 skipped |
| `tests/stress/` | 183 passed / 1 skipped |
| `tests/audit/` | 1673 passed / 3 skipped |
| **Total** | **5014 passed / 0 failed / 26 skipped** |

Matches T76 (5002 + 12). No T76 regression. Ruff: builder retains **6 pre-existing** errors (3 F401 + F811 + F402 + F822, line-shifted); `historical_evidence_snapshot.py`/`reverse_dcf.py`/T76 test clean; 0 new.

## 11. Remaining limitations and required amendments

- **R1 (MEDIUM, required before live integration):** `final_qualification.evidence_qualification_from_snapshot` (`final_qualification.py:1328`) calls `require_qualified` **without** `ticker`, so a **direct** caller of that public function could accept a GOOG snapshot without an independent target ticker. The current production path is safe (the builder runs first and rejects `SNAPSHOT_SECURITY_MISMATCH`), but the function itself should accept and pass the target ticker (or be documented/locked as builder-only). Smallest correction: add a `ticker` parameter to `evidence_qualification_from_snapshot`, pass `data.ticker`, and forward to `require_qualified`.
- **R2 (LOW):** the T76 tests do not exercise the `final_qualification` path (R1) and do not lock the redundant layers (M1/M5). Add a `final_qualification`-level GOOG/GOOGL test.
- Static HMAC is explicitly not a production signer (unchanged; separate limitation).

## 12. Final status

- **Snapshot identity binding:** ACCEPTED (ticker in fingerprint+MAC; GOOG≠GOOGL).
- **Consumer propagation:** ACCEPTED WITH AMENDMENTS (builder + reverse_dcf pass ticker; `evidence_qualification_from_snapshot` omits it — R1, builder-protected).
- **Serialization/authority:** ACCEPTED (opaque, immutable, non-serializable; copy returns same object; no forge path).
- **T76 implementation acceptance:** ACCEPT WITH REQUIRED AMENDMENTS (R1, R2).
- **Production readiness:** **BLOCKED.**
- **Live wiring authorization:** **NOT AUTHORIZED.**
- **M5 authorization:** **PROHIBITED.**

No commit/push/merge/PR/deploy; Role B made no production or test changes.

**Report SHA256:** `b8b17831b5a49c9653f124fee230a63e6271d617d8185ec07c1f5e35fa8614b9`
