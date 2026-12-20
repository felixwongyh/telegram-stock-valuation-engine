# T79 — Role B Independent Review: T78 R1/R2 Closure + T76 Final Acceptance

**Role:** Independent Reviewer (Role B). Read-only; audit docs only.
**Governing rule:** 宁可少一只 SOLVED，也不能多一只错误的 SOLVED.

---

## 1. Integrity and scope

- Branch `agent/t18-a03-m5-phase1a-fix2`; pushed baseline **HEAD `fd99f4f`** (matches expected). T76 + T78 uncommitted.
- **T76 files unchanged** (verified): `historical_evidence_snapshot.py` `40fd7df0…`, `evidence_context_builder.py` `b1cdfa67…`, `models/reverse_dcf.py` `12da38e4…`, `test_t76_snapshot_security_identity.py` `748ff944…`.
- **T78 files match Role A report**: `analysis/final_qualification.py` `62991e6d…`, `tests/test_t78_final_qualification_snapshot.py` `68fefd14…`.
- No unrelated source modifications (`CHANGELOG.md` doc only + audit docs). SEC bridge/ingestion untouched (not in diff). No commit/push/merge/PR/deploy. Role B made no changes; all mutations restored to original hashes; no markers.

## 2. Formal verdict

**ACCEPT.**

T77 R1 is closed: `evidence_qualification_from_snapshot` now **requires** an explicit keyword-only `ticker`, fails closed on empty/whitespace, and forwards the validated target to `require_qualified`. T77 R2 is closed: the 8 new tests exercise production code and detect the primary mutations (M1/M4/M5). T76 snapshot identity is sound (ticker in fingerprint+MAC; GOOG≠GOOGL; no forge/reuse). No false-QUALIFIED path found. The failing `test_ki03` and the other status/provenance failures are **pre-existing environment/cache-dependent**, not T78-caused.

## 3. R1 — Direct-call enforcement (CLOSED)

`evidence_qualification_from_snapshot(snapshot, *, ticker, required=...)` (`final_qualification.py:1316`):

1. `ticker` is a **required** keyword-only parameter (no default) — a caller cannot silently omit it.
2. No default that silently skips identity.
3. Target ticker is supplied by the caller, not derived from the snapshot.
4. Does not copy ticker from `snapshot.payload`.
5. `_target_ticker = str(ticker or "").strip().upper()`; `if not _target_ticker: raise ValueError("target ticker required")` → caught by the surrounding `except` → `status="REJECTED"`.
6. The guard is effective because `require_qualified(ticker=None)` would otherwise skip the ticker comparison; here the empty case is refused **before** reaching `require_qualified`, and the non-empty case forwards `ticker=_target_ticker`.
7. Forwarded: `require_qualified(snapshot, cutoff=…, entity_cik=…, ticker=_target_ticker)`.
8. Identity mismatch / any exception → `REJECTED` (verified: `test_goog_snapshot_rejected_for_googl_direct` asserts `status=="REJECTED"`).
9. Only production call site: `_attach_result_final_qualification` L1475.
10. `_attach_result_final_qualification` passes `getattr(data,"ticker",None) or getattr(data.market,"ticker",None)` — from the valuation data, not the snapshot.
11. The function is exported (`__all__`), so a direct caller must now pass `ticker`; no bypass.

Direct-call behaviour (T78 tests, real `compose_snapshot` capabilities): GOOG→GOOGL `REJECTED`; GOOGL→GOOG `REJECTED`; GOOG→GOOG `MISSING_EVIDENCE` (identity passes, evidence gate still blocks — not QUALIFIED); missing/whitespace `REJECTED`; CIK-only `REJECTED`.

## 4. R2 — Test quality (CLOSED)

`tests/test_t78_final_qualification_snapshot.py` (8 tests):

| Test | Failure mode protected | Production code? | Fails if protection removed? |
|---|---|---|---|
| `test_goog_snapshot_rejected_for_googl_direct` | cross-security direct call | yes (`evidence_qualification_from_snapshot`) | yes (M1 → 3 failed) |
| `test_googl_snapshot_rejected_for_goog_direct` | reverse cross-security | yes | yes |
| `test_same_security_passes_identity_but_not_evidence_gate` | identity ≠ evidence | yes | (non-vacuous: asserts `MISSING_EVIDENCE`, not QUALIFIED) |
| `test_missing_ticker_fails_closed` | missing target | yes | (redundant with `require_qualified` empty check) |
| `test_whitespace_ticker_fails_closed` | whitespace target | yes | (redundant) |
| `test_cik_only_snapshot_rejected_for_ticker` | CIK-only snapshot | yes | yes |
| `test_mac_changes_with_ticker_holding_fingerprint` | MAC binds ticker | yes (`_compute_mac` on constant-fingerprint fake) | yes (M4 → 1 failed) |
| `test_reverse_dcf_passes_independent_target_ticker` | reverse-DCF propagation | yes (spy wraps and **calls real** `validate_snapshot_values`) | yes (M5 → 1 failed) |

Fixtures use real `_compose(ticker=…)` capabilities (not fabricated). The reverse-DCF test's spy delegates to the real `validate_snapshot_values`, so the production check actually executes before the solver (not a spy-only assertion). No fixture manufactures qualified authority.

## 5. T76 snapshot identity and authority (ACCEPTED)

- `ticker` in `_payload()` → `fingerprint()` (sha256 of canonical payload) → `_compute_mac()` (also carries `"ticker"`). GOOG vs GOOGL differ in both fingerprint and MAC.
- Normalization `str(value).strip().upper()` only — no int conversion, no suffix stripping, no equivalence.
- Independent target ticker passed by builder (`validate_snapshot_values(target_ticker=…)`), `reverse_dcf` (`target_ticker=getattr(data,"ticker",None)`), and final qualification (`ticker=data.ticker`).
- GOOG/GOOGL same-CIK snapshots cannot cross-qualify (`SNAPSHOT_SECURITY_MISMATCH` / `QualificationError`).
- Missing target → `SNAPSHOT_TICKER_MISSING`; CIK-only → `SNAPSHOT_SECURITY_MISSING`.
- Serialization/copy: `pickle` raises; `copy.copy`/`copy.deepcopy` return the **same** object; `QualifiedSnapshot()` raises — no forge/reuse.
- No test-only signer; production signer remains unavailable (`verifier_trust_anchor()` None without `ENV_VERIFIER_MODULUS`).

Call-site audit: `require_qualified` (builder L1592 with ticker; final_qualification L1339 with ticker via T78), `validate_snapshot_values` (builder L1706, reverse_dcf L593), `evidence_qualification_from_snapshot` (L1475 only).

## 6. `test_ki03` — classification

- Location: `tests/audit/test_t16_ki_audit.py::test_ki03_clamped_wacc_is_distinguishable_from_raw` (L142). Depends on `collect()` (frozen snapshot) and `KNOWN_CLAMPED={"NEE","DUK","SO"}`.
- **Default env** (`UVE_SNAPSHOT_ID` unset, date `20261216`): fails `assert {'DUK','NEE','SO'} <= {'DUK','SO'}` (NEE not clamped).
- **`UVE_SNAPSHOT_ID=20261212`**: **passes**.
- **With `final_qualification.py` reverted to HEAD**: **fails identically** — proves it is **not** T78-caused (it imports none of the T78 modules).
- **Classification: environment/cache-dependent test instability** (frozen-snapshot pin). Not a T78 regression, not a product-code deterministic defect.

Additional cache-state failures (also pre-existing, unrelated to T78): `test_ki05_amd_missing_from_cache_but_present_in_registry`, `test_t16_mutation_audit::test_unmutated_baseline_is_green`, `test_t17_universe_vintage::test_golden_universe_is_a_subset_of_the_pinned_universe`, `tests/stress/test_t03_data_integrity::test_status_matches_golden`, `tests/test_provenance_four_tickers.py` (×3), `tests/test_status_matrix.py` (×2). All concern the presence of `.cache/yahoo_finance/AMD_*.json` (gitignored, untracked, mtime today) or the snapshot pin. Moving the AMD cache aside and pinning `UVE_SNAPSHOT_ID=20261212` makes them **pass** (verified). Not T76/T78 changes.

## 7. Mutation results

| Mutation | Result | Notes |
|---|---|---|
| M1 remove ticker forwarding to `require_qualified` | **3 failed** | caught |
| M2 disable empty-ticker guard | 8 passed | redundant — `require_qualified` also raises on empty ticker; no bypass (REJECTED) |
| M3 restore unsafe default `ticker=None` | 8 passed | no bypass — `None`→empty→`ValueError`→REJECTED |
| M4 remove `"ticker"` from snapshot MAC payload | **1 failed** | caught by `TestComputeMacBindsTicker` |
| M5 remove reverse-DCF `target_ticker` propagation | **1 failed** | caught by reverse-DCF spy test |

M2/M3 are redundant defense-in-depth (double guard with `require_qualified`'s empty-ticker check); removing either does not enable a bypass. All restored; hashes `62991e6d…`/`40fd7df0…`/`12da38e4…` verified; no markers.

## 8. Regression and Ruff

| Group | Observed (this env) |
|---|---|
| T78 + T76 + T72 + T70 + T64 + T61 targeted | **129 passed** |
| `tests/test_[a-m]*.py` | 772 passed / 19 skipped |
| `tests/test_[n-z]*.py` | 5 failed, 2390 passed / 2 skipped |
| `tests/stress/` | 1 failed, 182 passed / 1 skipped |
| `tests/audit/` | 4 failed, 1668 passed / 4 skipped |

**All failures are environment/cache-dependent** (AMD cache file present + snapshot pin unset) and reproduce with T78 absent (verified: `test_ki03` fails identically with HEAD `final_qualification.py`; the rest pass with AMD moved + `UVE_SNAPSHOT_ID=20261212`). **No T78-caused failure.** T78-focused tests: 129/129 pass.

Role A reported counts (top-level 3166 / stress 165 / audit 1672) differ from this environment because the AMD cache and snapshot pin differ; suite boundaries (top-level `test_*.py`, `tests/stress/`, `tests/audit/`) are non-overlapping. The exact divergence is environment, not T78.

Ruff: `final_qualification.py` has 2 findings (L749 F402, L1262 F841) — **identical at HEAD** (pre-existing; T78 hunks are at 1319-1481). T78 test file clean. **0 new findings.**

## 9. Production boundary

No changes to `/val` routing, `ValuationPipeline`, `ModelRouter`, SEC live ingestion wiring, production signer, TTM/BS ingestion, G-7, or M5. No qualification-threshold relaxation; no synthetic-evidence qualification; no guessed ticker/share-class equivalence; no new false-SOLVED path. `MarketData.security_identifier` remains optional/unpopulated.

## 10. Final status

- **T77 R1:** CLOSED.
- **T77 R2:** CLOSED.
- **T76 snapshot identity:** ACCEPTED.
- **T78 implementation:** ACCEPTED.
- **`test_ki03`:** environment/cache-dependent test instability (NOT T78-caused; verified fails identically with HEAD `final_qualification.py`; passes with `UVE_SNAPSHOT_ID=20261212`).
- **Regression:** PASS WITH PRE-EXISTING FAILURE (failures are pre-existing environment/cache-dependent; T78 introduces none).
- **Production readiness:** **BLOCKED.**
- **Live wiring authorization:** **NOT AUTHORIZED.**
- **M5 authorization:** **PROHIBITED.**

No commit/push/merge/PR/deploy; Role B made no production or test changes.

**Report SHA256:** `924081251b1b492201ea7827f113b74c7fd28986dd654d75f08c0fad8d94a90a`
