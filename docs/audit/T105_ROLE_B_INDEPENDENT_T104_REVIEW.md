# T105 — Role B Independent Review: T104 (PIT Pipeline Audit)

**Role:** Independent Reviewer (Role B). Read-only. No production/test changes.
**Governing rule:** 宁可少一只 SOLVED，也不能多一只错误的 SOLVED.

---

## 1. Repository integrity

- Branch `agent/t18-a03-m5-phase1a-fix2`; **HEAD `fd99f4f`** before and after (matches expected).
- Hashes match: T104 test `tests/test_t104_pit_pipeline_production_path.py` `4f948a0e…`; extractor `06fe77bf…`; `analysis/sec_evidence_ingestion.py` `c20f994c…`; `analysis/evidence_context_builder.py` `b1cdfa67…`; `analysis/share_count_evidence.py` `994cd1e6…`; `telegram_bot/telegram_bot.py` `e4403721…`.
- T104 report/progress present (`docs/audit/T104_ROLE_A_PIT_PIPELINE_AND_R_C4_REPAIR.md`, `T104_PROGRESS.md`). No unexpected prod/test changes; no cache contamination; mutation restored (`06fe77bf…`). No commit/push/merge/PR/deploy.

## 2. Production call-chain trace (independently verified)

`telegram_bot/telegram_bot.py`:
- L159: `valuation_cutoff = live_valuation_cutoff()`.
- L164-167: `from analysis.evidence_context_builder import build_qualification_context`; `_evidence = build_qualification_context(data, ticker=ticker, cutoff=valuation_cutoff)` — **no** `observations`, `mappings`, `qualification_context`, or `qualified_snapshot`.
- L170-175: `model_results = router.run_all(data, profile, valuation_cutoff=..., qualification_context=_evidence.context, qualified_snapshot=_evidence.snapshot)`.

`analysis/evidence_context_builder.py`:
- `build_qualification_context(...)` signature has `observations`/`mappings`/`qualification_context`/`qualified_snapshot` all default `None`.
- With no observations/context/snapshot → `EvidenceBuildResult(status="UNAVAILABLE_NO_EVIDENCE", ...)` (L1806). Probe: `status=UNAVAILABLE_NO_EVIDENCE, context=None, snapshot=None`.
- `.is_qualified` (L379) = `status == "QUALIFIED" and (context or snapshot)` → `None` here.

`models/router.py::run_all` (L54-78): only forwards `qualification_context`/`qualified_snapshot` when not `None`; both are `None` here → models run without a qualification context.

`analysis/final_qualification.py` (L1447-1466): rebuilds `build_qualification_context(...)`; if `built.context is None` and `built.snapshot is None` → no context/snapshot qualification branch → not qualified.

**Conclusion:** the Telegram production entrypoint runs the Reverse DCF **without qualified PIT evidence** — `UNAVAILABLE_NO_EVIDENCE`, `context=None`, `snapshot=None`.

## 3. All production callers of `ingest_sec_evidence`

- **NONE.** `grep -rn ingest_sec_evidence` (non-test) returns only `analysis/sec_evidence_ingestion.py` (definition L383, `__all__` L673, and docstring/comment refs). No production module calls it. Only tests exercise it. **No indirect/scheduled/callback invocation.**

`build_qualification_context` production callers: `telegram_bot.py:166`, `analysis/final_qualification.py:1449`, `benchmark/collector.py:342` — **none** passes observations/mappings; all yield the no-evidence path.

## 4. PIT observation generation / handoff

`ingest_sec_evidence` (L383-): mandatory tz-aware `cutoff` via `_normalise_cutoff`; `None`/naive/malformed → `SecIngestionResult` with `CUTOFF_INVALID` (refused). It can compose observations offline (T104 `test_ingest_offline_produces_observations`) but is **not wired** into production, so composed observations never reach the Telegram valuation. `EVIDENCE_READY_UNQUALIFIED` is distinct from a QUALIFIED PIT snapshot; no production path upgrades it to qualified.

## 5. Empty-evidence and SOLVED gate

For `qualification_context=None`, `UNAVAILABLE_NO_EVIDENCE`, empty observations, no-provenance observations, out-of-cutoff, and annual-only-unqualified: none reaches the SOLVED gate with a valid context/snapshot (probe + source: `built.context`/`built.snapshot` None → no qualification). The final qualification cannot silently interpret missing evidence as success. No SOLVED from empty evidence.

## 6. T104 test quality

`tests/test_t104_pit_pipeline_production_path.py` (6 tests):
- `test_entrypoint_without_observations_is_unavailable` — entrypoint path → `UNAVAILABLE_NO_EVIDENCE`.
- `test_empty_observations_do_not_qualify` — empty observations not qualified.
- `test_naive_cutoff_rejected` — naive cutoff rejected.
- `test_ingest_offline_produces_observations` — `ingest_sec_evidence` offline produces observations.
- `test_rehash_rejects_wrong_digest_no_fact_no_text_fallback` — R-C4: wrong digest → no fact, no text fallback.
- `test_rehash_accepts_correct_digest` — correct digest accepted.
Focused (T104+T102+T100): **46 passed**. The entrypoint test asserts the production `build_qualification_context`/router handoff yields unqualified; the ingestion test exercises the real orchestration (offline), not a bare mocked composer.

## 7. R-C4 verification

Independently replayed **M7 (skip the independent re-hash** in `fetch_filing_instance_authenticated`): **1 failed (caught)** by the T104 test. Restored `06fe77bf…`. The re-hash regression is genuinely covered (the T103 R-C4 gap is closed by T104's `test_rehash_rejects_wrong_digest_no_fact_no_text_fallback`).

## 8. Tests / regression

Full suite: `[a-m]` 772/19 skip; `[n-z]` 2638/2 skip; stress 183/1 skip; audit 1673/3 skip → **5266 passed / 25 skipped / 0 failed**. Ruff `E4,E7,E9,F` clean on the T104 test.

## 9. Architectural decision

The absence of a production `ingest_sec_evidence` caller is **A. an intentional and correctly enforced authorization boundary** — not an accidental omission (B) nor an undefined architecture (C) nor a defect (D):
- The Telegram entrypoint comment explicitly states "This entry point has no SEC evidence source yet, so the builder returns an explicit unqualified result rather than inventing context."
- No prior authorization exists for live qualification wiring; the final-qualification builder is fail-closed to missing evidence.
- The ingestion function is production-capable but deliberately unwired. **Recommend leaving the pipeline unwired until the owner authorizes the next implementation phase.** Do not wire merely because the helper exists.

## 10. Verdict

**ACCEPT.**

- **Production-path findings: independently supported** — Telegram runs Reverse DCF with no qualified PIT evidence (`UNAVAILABLE_NO_EVIDENCE`); `ingest_sec_evidence` has no production caller; router receives `None` context.
- **R-C4 closure: independently supported** (M7 caught).
- **SOLVED gate: fail-closed** on empty/unavailable/naive-cutoff evidence.
- **Implementation defects:** none.
- **Production wiring findings:** intentionally unwired (authorization boundary).
- **Test coverage gaps:** none material for this task.
- **Qualification-boundary findings:** correct (no false-SOLVED).
- **Architectural limitations:** the production PIT pipeline is not wired (by design, not authorized).

Status preserved:
- **Genuine SEC ShareFact producer: NOT AVAILABLE.**
- **Genuine positive SEC ShareFact qualification path: NOT AVAILABLE.**
- **ShareFact provenance: NOT MINTED.**
- **Live qualification wiring: NOT AUTHORIZED.**
- **Production readiness: BLOCKED.**
- **M5: PROHIBITED.**

This ACCEPT does not authorize production wiring, Phase B/C, provenance minting, or M5. No code changes, commit, push, merge, PR or deploy.

**Report SHA256:** `fb3e536dab201a73ef955cff71902b72f6fc95db5934788fc97dbf3d1c457a9b`
