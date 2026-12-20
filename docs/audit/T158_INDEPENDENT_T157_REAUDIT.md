# T158 — Role B Independent Audit of T157 Exact 371-Day Positive Control

**Role:** Independent reviewer (Role B). Read-only. No source/test/doc changes.
**Governing rule:** It is better to refuse a valid valuation than to emit an incorrect SOLVED valuation.

---

## 1. Repository integrity
- Branch `agent/t18-a03-m5-phase1a-fix2`; **HEAD `fd99f4f`** (unchanged before/after, incl. across a mid-audit environment restart).
- T157 test-file SHA-256: **`1adc6f94…`** — **matches expected**.
- Production sources **unchanged from T155**: `valuation_qualification.py` `c3ed1aa0…`, `fcf_evidence_bundle.py` `cf50fa75…`, `nwc_derivation.py` `2a36c253…`, `quarterly_fact_normalizer.py` `375cf515…`, `ttm_composer.py` `70865b50…`.
- **T157 modified only the authorized test file** (T155 `0ac1aadb…` → T157 `1adc6f94…`); no production source touched. Worktree preserved; no reset/checkout/clean/stash/commit/push.

## 2. Overall verdict: **ACCEPT**
The 371-day positive control is correct, genuine, and exercises production qualification logic; all existing T153/T155 protections remain intact; no threshold was weakened. The first-run failure is demonstrably unrelated to T157.

## 3. The exact 371-day test (`TestT155::test_valid_exact_371_day_fiscal_year`)
- `fy_start, fy_end = 2023-01-01, 2024-01-07`; asserts `(fy_end − fy_start).days == 371` (verified = 371).
- Q1 2023-01-01→2023-04-09 (98d); Q2 2023-04-10→2023-07-16 (97d); Q3 2023-07-17→2023-10-22 (97d); Q4 2023-10-23→2024-01-07 (76d). **No gaps/overlaps**; each `next.period_start = prev.period_end + 1 day`.
- Prior-period boundaries exact: `_mk_component` places a prior raw at each `period_start − 1 day` (Q2 prior = Q1 end, Q3 prior = Q2 end, Q4 prior = Q3 end). Annual raw (Q4) `period_start=2023-01-01`, `period_end=2024-01-07` → duration **exactly 371 days** ≥ `_TTM_ANNUAL_DAYS=350` (Q4 check passes); Q1/Q2/Q3 durations (98/97/97) all `< 350`. Required period-end coverage and FY-start relationships valid; NWC and FCF arithmetic reconcile (each quarter value = base `b`; TTM = 4·b; FCF = NOPAT+DA−CapEx−ΔNWC).
- It is **not** a helper manipulation: it calls `_qualify_calendar` which uses the **real** `build_fcf_evidence_bundle` + `qualify_ttm_fcf_evidence` (see §4). Independent run → **QUALIFIED**.

## 4. Public execution path (verified)
`_qualify_calendar` (L~378): builds components via `_mk_component` (genuine `FilingFactObservation` raws + `NormalizedQuarter`/`TTMAggregate`), calls `build_fcf_evidence_bundle(fcf, components, nwc, as_of)` and asserts `r.ok is True`, then returns `qualify_ttm_fcf_evidence(bundle=r.bundle, fcf=fcf, cutoff=CUTOFF, mappings=_mappings())`. The 371 test asserts `r.status is QualificationStatus.QUALIFIED`. **No mock/monkeypatch/bypass/test-only shortcut** in this path; it does not directly construct a trusted result.

## 5. First-run failure investigation
- The original failure log is **unavailable** (only `docs/audit/T157_EXACT_371_DAY_POSITIVE_CONTROL.md` exists; no captured log). The exact first-run failing test name/traceback is therefore not available — **not invented**.
- Structural evidence it is unrelated to T157: the T157 edit is **additive to the top-level file** `tests/test_valuation_qualification.py`, which the audit partition **does not collect** (`grep -rl test_valuation_qualification tests/audit/` → empty). The first-run failure was in the audit partition (`1 failed, 1672 passed` = 1673 total, matching the audit partition size).
- Independent reproduction: `tests/audit/` run **twice** → **1673 passed / 3 skipped** both times; `tests/stress/` → **183 passed / 1 skipped**; top-level `[a-m]`+`[n-z]` → 3816 passed / 21 skipped. **Not reproducible.**
- **Classification: explained and demonstrably unrelated to T157** (the edit cannot affect a partition that does not collect its file), with the caveat that the exact first-run failing test name is unavailable.

## 6. Regression — protections intact
- T153: baseline `_q()` → **QUALIFIED**; A1 AP role flip → **REJECTED** (`NWC_ROLE_MISMATCH`). Allowlist/duplicate/overlap/core/`NWC_CURRENT|PREVIOUS_MISMATCH` and `_ttm_component_total` lineage re-checks unchanged; `TestT153` tests pass.
- T155/T157 positive controls all **QUALIFIED**: cross-FY, non-calendar, 52-week (363d), 53-week (370d), exact 371-day.
- q.value: `_ttm_component_total` still recomputes Q1=cur / Q2-Q4=cur−prior and compares to `q.value`; 4 mutation tests (`test_q1..q4_normalized_value_mismatch`) → **REJECTED** with exact codes.
- No validation thresholds/tolerances/production code weakened (production hashes identical to T155).

## 7. Test evidence (independently run)
| Scope | Result |
|---|---|
| `test_valuation_qualification.py` focused | **36 passed** (T155 35 + 371-day = 36) |
| exact 371-day test | **QUALIFIED (passed)** |
| full `[a-m]` | 772 passed / 19 skipped |
| full `[n-z]` | 3044 passed / 2 skipped |
| `tests/audit/` (×2) | 1673 passed / 3 skipped (both) |
| `tests/stress/` | 183 passed / 1 skipped |
| **Total** | **5672 passed / 25 skipped / 0 failed** (matches T157 report) |
| Ruff `E4,E7,E9,F` | clean |

## 8. Production boundary (unchanged)
Not production-ready. Unresolved: production SEC ingestion; independently verified SEC authenticity/provenance chain; upstream `MappingDecision` provenance trust; production signing key; production Share-Count/PIT/final-qualification integration; valuation/Telegram/dashboard consumption; demonstrated production SOLVED path. A qualified FCF input ≠ SOLVED.

## 9. Minimal next step
- None required for T157 (additive, correct, unrelated-flake). Continue toward production SEC ingestion + authenticity chain before any production claim; do not treat this bounded repair as production authorization.

No source/test/doc changes; T152–T157 documents untouched; no commit/push/branch change.

**Report SHA256:** `4e38c4cb67e0e33f313d683d54bfd4e3fdfd3f82725d7f2db6266464c2525468`
