# T104 — Role A: PIT Evidence Pipeline Production-Path Audit + R-C4

Audit-first task. Baseline `agent/t18-a03-m5-phase1a-fix2` @ `fd99f4f`
(unchanged before/after). Governing rule: **宁可少一只 SOLVED，也不能多一只错误的 SOLVED。**

## 1. Baseline & integrity

HEAD `fd99f4f`. Unchanged trust-boundary / production files:
`data/filing_share_extractor.py` `06fe77bf…`, `analysis/sec_evidence_ingestion.py`
`c20f994c…`, `analysis/evidence_context_builder.py` `b1cdfa67…`,
`analysis/share_count_evidence.py` `994cd1e6…`, `data/share_count_engine.py`
`ed19a68a…`, `telegram_bot/telegram_bot.py` `e4403721…`. Only one new file added
(below). No commit/push/merge/PR/deploy; no cache.

## 2. Actual production PIT data-flow trace

- `telegram_bot/telegram_bot.py:164` →
  `build_qualification_context(data, ticker=ticker, cutoff=valuation_cutoff)` —
  **no** `observations`, `mappings`, `qualification_context`, or
  `qualified_snapshot` are supplied (comment at :161: "no SEC evidence source yet").
- `analysis/evidence_context_builder.py:1644` `build_qualification_context`: with
  all inputs absent, control reaches the final fall-through (`~:1809`) →
  `EvidenceBuildResult(status="UNAVAILABLE_NO_EVIDENCE", reasons=("NO_EVIDENCE_CONTEXT",))`
  — **no context, no snapshot**.
- `telegram_bot.py:169` → `router.run_all(..., qualification_context=_evidence.context,
  qualified_snapshot=_evidence.snapshot)` with `context is None` → the valuation
  runs **without** qualified PIT evidence.
- PIT ingestion `ingest_sec_evidence` (`analysis/sec_evidence_ingestion.py:383`)
  **does** compose via `compose_metric_observations` (`:563`), applies the cutoff
  gate (`:522–544`), and returns `SecIngestionResult.observations` /
  `annual_observations` with status `EVIDENCE_READY_UNQUALIFIED` (never SOLVED).
- **Caller scan**: `ingest_sec_evidence` and `build_share_count_evidence` are
  referenced **only from `tests/`** (plus `__all__`/docstrings). No production
  caller exists. `sec_evidence`/`compose_metric_observations`/`_EvidenceProvenance`
  appear in no production module outside their own files.

## 3. Are valid observations produced on the real production path?

**No.** Production does not invoke the PIT ingestion; `build_qualification_context`
is called with no SEC observations and therefore returns `UNAVAILABLE_NO_EVIDENCE`.
Reverse DCF receives `qualification_context=None`. This is **fail-closed** — no
SOLVED and no invented evidence.

## 4. Evidence

- Production call site passes only `(data, ticker, cutoff)` (`telegram_bot.py:164`).
- Builder final branch returns `UNAVAILABLE_NO_EVIDENCE` when all inputs are None
  (`evidence_context_builder.py:~1809`), verified by
  `test_entrypoint_without_observations_is_unavailable`.
- `ingest_sec_evidence` composes + returns observations when invoked
  (`:563`, `:640`), verified by `test_ingest_offline_produces_observations`.

## 5. Defect found?

**No production bug confirmed.** The pipeline is implemented, sound, and tested
when invoked (T59/T61/T64; `ingest → composer → build_qualification_context` never
mints QUALIFIED from annual alone — T64 `:163`). The only gap is that production is
**not wired** to SEC evidence ingestion. This is **intentional** (code comment) and
is **Live qualification wiring**, which is **NOT AUTHORIZED** (Phase B/C).

## 6. Production changes made

**None.** No speculative production change was made. Wiring
`ingest_sec_evidence` → `build_qualification_context(observations=…)` is out of
scope (Phase B/C). The builder already fails closed with no observations, so no
correctness defect requires a change.

## 7. Tests proving the orchestration path

`tests/test_t104_pit_pipeline_production_path.py` (6):
- `test_entrypoint_without_observations_is_unavailable` — production-style call →
  `UNAVAILABLE_NO_EVIDENCE`, `context is None`, `snapshot is None`.
- `test_empty_observations_do_not_qualify` — `{}` observations → not `QUALIFIED`.
- `test_naive_cutoff_rejected` — `CUTOFF_INVALID`.
- `test_ingest_offline_produces_observations` — real `ingest_sec_evidence` with a
  controlled SEC response returns non-empty `observations` (not discarded).
- R-C4: `test_rehash_rejects_wrong_digest_no_fact_no_text_fallback`,
  `test_rehash_accepts_correct_digest`.

These exercise the actual production call shape and the actual ingestion function;
they do **not** claim a live SEC production path.

## 8. R-C4 + M7 mutation

R-C4 test: `fetch_raw` returns body + reported digest; `fetch_filing_instance_authenticated`
independently re-hashes `sha256(body)`; when `sha256(body) != reported_digest` it
returns `None` (no `FilingShareFact`/`ShareFact`, no `_fetch_text` fallback); the
correct digest is accepted.

M7 (bypass the re-hash `if hashlib.sha256(body).hexdigest() != digest:` → `if False:`):
- Command: `pytest tests/test_t104_pit_pipeline_production_path.py::TestRC4Rehash::test_rehash_rejects_wrong_digest_no_fact_no_text_fallback -q`
- Result: **1 failed** (evidence: `assert res is None` — the mismatch was accepted).
- Restored; `data/filing_share_extractor.py` hash verified equal to `06fe77bf…`.

## 9. R-D2 / R-D3 constraints (preserved)

- **R-D2**: `FilingShareFact.as_dict()` excludes `identity` (unchanged). Future
  Phase C must consume `FilingShareFact.identity` **directly**; serialized
  `as_dict()` output must not be treated as carrying filing identity; do not alter
  serialization compatibility to mask this.
- **R-D3**: `_raw_bytes` / `_identities` are **per-ticker audit state**, not
  authoritative fact→filing bindings. The structural `FilingShareFact.identity`
  remains the relevant per-fact association. Mutable audit state must not be used
  to mint provenance.

## 10. Regression & Ruff

Focused (T104 + T100/T102 + T59/T61/T64 + T93/T95/T97 + T88–T90): **321 passed**.
Full partitioned run:
- Top-level: **3410 passed / 21 skipped**
- Stress (excl t10): **165 passed / 1 skipped**
- Stress t10: **18 passed**
- Audit: **1673 passed / 3 skipped**
- **Total: 5266 passed / 25 skipped / 0 failed** (5260 + 6).

Ruff (`E4,E7,E9,F`) on the changed file → **All checks passed.**

## 11. Remaining limitations / unresolved risks

- Production is **not** wired to SEC PIT evidence (intentional; out of scope).
  Reverse DCF therefore runs without qualified PIT evidence in production.
- Wiring `ingest_sec_evidence` → `build_qualification_context(observations=…)` is
  Phase B/C and **NOT AUTHORIZED**.
- No live SEC validation was performed (offline controlled fixtures only).

## Final status (unchanged)

- Genuine SEC ShareFact producer: **NOT AVAILABLE**
- Genuine positive SEC ShareFact qualification path: **NOT AVAILABLE**
- ShareFact provenance: **NOT MINTED**
- Live qualification wiring: **NOT AUTHORIZED**
- Production readiness: **BLOCKED**
- M5: **PROHIBITED**

A repaired/verified PIT orchestration path is not a qualified ShareFact producer.
