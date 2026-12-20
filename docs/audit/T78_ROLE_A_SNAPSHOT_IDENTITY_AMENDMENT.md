# T78 — Role A: Close T77 R1 + R2 (Snapshot Identity Amendment)

Governing rule: **Never produce a false SOLVED.** Baseline `agent/t18-a03-m5-phase1a-fix2` @ `fd99f4f`;
T76 changes preserved (uncommitted). No commit/push/merge/PR/deploy. Static HMAC unchanged (not a
production signer). Production Readiness BLOCKED; Live Wiring NOT AUTHORIZED; M5 PROHIBITED.

## 1. T77 findings (source)

- **R1 (MEDIUM):** `final_qualification.evidence_qualification_from_snapshot` called
  `require_qualified` **without** `ticker`. Safe only because the builder runs first; a **direct**
  caller could accept a GOOG snapshot without an independent target ticker.
- **R2 (LOW):** T76 tests did not exercise the `final_qualification` path and did not lock the
  redundant layers (M1/M5). Add a `final_qualification`-level GOOG/GOOGL test.

## 2. R1 — exact code change

`analysis/final_qualification.py::evidence_qualification_from_snapshot`:

- Signature now requires an independent keyword `ticker: Any` (no default that would silently skip
  identity):
  `def evidence_qualification_from_snapshot(snapshot, *, ticker, required=...)`.
- Explicit fail-closed guard: `_target_ticker = str(ticker or "").strip().upper(); if not
  _target_ticker: raise ValueError("target ticker required")` — because `require_qualified(ticker=None)`
  intentionally skips the check (legacy), a missing/invalid target must not silently pass.
- Forwards `ticker=_target_ticker` to `require_qualified(...)`.

**Call sites traced:** the only caller is `_attach_result_final_qualification` (L1467), which now passes
`ticker=(getattr(data,"ticker",None) or getattr(data.market,"ticker",None))` — the current valuation
target, **never** the snapshot's own payload ticker. All other paths (`build_qualification_context`,
`models/reverse_dcf`) already pass `target_ticker=data.ticker` (T76).

Because the function wraps everything in `try/except` returning `{"status":"REJECTED",...}`, a
cross-security or missing ticker yields an explicit **REJECTED**, never `QUALIFIED`.

## 3. R2 — test coverage closed

New `tests/test_t78_final_qualification_snapshot.py` (8 tests):

- **Direct `evidence_qualification_from_snapshot`** (bypassing the builder):
  - GOOG snapshot + GOOGL target → `REJECTED`; GOOGL snapshot + GOOG target → `REJECTED`.
  - Same security (GOOG/GOOG) → `MISSING_EVIDENCE` (identity passes, evidence-completeness gate
    refuses — no silent QUALIFIED, no identity REJECTED).
  - Missing ticker (`None`) → `REJECTED`; whitespace ticker → `REJECTED`; CIK-only snapshot → `REJECTED`.
- **M1 lock** (`TestComputeMacBindsTicker`): two payloads with identical `fingerprint()` but different
  `ticker` produce different `_compute_mac` — fails if `"ticker"` is removed from `_compute_mac`.
- **M5 lock** (`TestReverseDcfPropagatesTargetTicker`): with a **mismatched** snapshot ticker,
  reverse-DCF's own pre-solve `validate_snapshot_values` runs first; the spy asserts **every** call on
  the path carries the independent `target_ticker == data.ticker` — fails if reverse-DCF drops it.

## 4. Mutation results (all detected, restored, sha verified)

| Mutation | Result |
|---|---|
| M-A — drop `ticker=_target_ticker` from `require_qualified` call | **3 failed** |
| M-B — force `ticker=None` (disable comparison) | **3 failed** |
| M-C1 — remove `"ticker"` from `_compute_mac` (M1) | **1 failed** |
| M-C2 — drop reverse-DCF `target_ticker` (M5) | **1 failed** |

Restored; hashes re-verified (`62991e6d…`, `40fd7df0…`, `12da38e4…`). No markers left.

## 5. Tests

| Group | Result |
|---|---|
| Focused (T78+T76+T72+T25+T27+T35+composer) | **343 passed** |
| top-level (`tests/` excl stress/audit) | **3166 passed / 22 skipped** (T76 3158 + 8 T78) |
| stress (excl t10) | 165 passed / 1 skipped |
| stress t10 | 18 passed |
| audit controls (no pin) | **1672 passed / 3 skipped / 1 failed** (`test_ki03`) |

**The single audit failure is pre-existing and cache/clock-dependent — not T78.** Proof:
- It fails **identically** with the HEAD `final_qualification.py` (T78 change reverted).
- It imports none of the T78 modules; `benchmark.collector.collect(t)` is called with no snapshot, so
  `evidence_qualification_from_snapshot` is never invoked.
- It **passes** with a cache-matching snapshot pinned (`UVE_SNAPSHOT_ID=20261212`/`20261123`). The cache
  is `TICKER_YYYYMMDD.json`; the current date has no files (documented AGENT.md §55 clock-dependence).
- Under a partial pin (`20261212`) a different cache-state test (`test_ki05_...missing_from_cache...`)
  fails instead — confirming data-sensitivity, not code.

Net: **T76 5014 + 8 T78 = 5022; minus the 1 pre-existing cache flake = 5021 passed / 26 skipped.**
No T78-caused failure.

## 6. Ruff

`analysis/final_qualification.py` carries **2 pre-existing** findings (F402 `field` shadow at L749,
F841 unused `exc` at L1262) — **identical on `git show HEAD`**; my edits are at L1316+. `tests/test_t78_*`
clean. Builder retains its six pre-existing findings. **0 new.**

## 7. Changed files and hashes (T78-specific)

| File | sha256 |
|---|---|
| `analysis/final_qualification.py` | `62991e6d188187178aa78ca01a0920c481ef65f0063b5752a3106e28ce8071bb` |
| `tests/test_t78_final_qualification_snapshot.py` (new) | `68fefd14d5c191f6a46c6923db0f555caa5a342808d6e41a22658ba710f7a641` |

T76 files unchanged (`historical_evidence_snapshot.py` `40fd7df0…`, `evidence_context_builder.py`
`b1cdfa67…`, `reverse_dcf.py` `12da38e4…`, T72 test `bfe66bad…`, T76 test `748ff944…`).

## 8. Repository integrity

- Branch `agent/t18-a03-m5-phase1a-fix2`; HEAD `fd99f4f` (unchanged; **no commit**).
- `git status --short`: T76 + T78 code/test changes + docs/CHANGELOG only; no unrelated files.
- Production bridge/ingestion untouched (`sec_evidence_ingestion.py`, `sec_evidence_bridge.py`).

## 9. Identity/authority boundaries preserved

`ticker` remains inside `_payload()`/fingerprint/MAC; normalization is upper/strip only (no int
coercion, no leading-zero removal, no suffix stripping, no equivalence); `require_qualified` still
checks the independently supplied ticker; `validate_snapshot_values` still compares against the current
target; CIK-only snapshots remain unusable for ticker-specific qualification; serialization/copy does
not create new authority; no test fixture is treated as production evidence.

## 10. Remaining limitations

- Static HMAC is a process-local, non-production capability mechanism (unchanged; not a signer).
- `compose_snapshot` still permits CIK-only snapshots at creation; they fail closed at ticker-specific
  consumption.
- Audit benchmark/collector tests remain cache/clock-sensitive (pre-existing, AGENT.md §55); run with a
  matching `UVE_SNAPSHOT_ID` for reproducibility.
- TTM/BS ingestion, production signer, live wiring: all still absent/blocked.

## 11. Final status

- **R1: CLOSED.**
- **R2: CLOSED.**
- **T76: ACCEPT WITH REQUIRED AMENDMENTS — amendments now implemented (pending T79 review).**
- Production Readiness: **BLOCKED.** Live Wiring: **NOT AUTHORIZED.** M5: **PROHIBITED.**

**T78 Role A complete — pending T79 independent Role B review.**
