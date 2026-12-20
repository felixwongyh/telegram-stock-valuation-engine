# T150D — Role B Independent Re-Audit: T150C Lineage Repair

**Role:** Independent adversarial auditor (Role B). Read-only. No source/test changes.
**Governing rule:** 宁可少一只 SOLVED，也不能多一只错误的 SOLVED. Arithmetic equality ≠ provenance correctness.

---

## 1. Repository integrity
- Branch `agent/t18-a03-m5-phase1a-fix2`; **HEAD `fd99f4f`**.
- T149 files (untracked `??`): `analysis/fcf_evidence_bundle.py` **`cf50fa75…`** (changed from T150B `40d8d084`); `tests/test_t149_fcf_evidence_bundle.py` **`1d1e559c…`** (changed from `0f818003`).
- Protected (unchanged vs prior reports): `data/filing_facts.py` `b847cdd2`, `analysis/quarterly_fact_normalizer.py` `375cf515`, `analysis/ttm_composer.py` `70865b50`, `analysis/fcf_composer.py` `82a2c51a`, `analysis/valuation_qualification.py` `598730d4`; `analysis/nwc_derivation.py` `2a36c253`.
- Worktree carries the accumulated T-series `M` files (expected baseline). No destructive git; no commit/push.

## 2. Implementation reference
`analysis/fcf_evidence_bundle.py::_validate_component` (L93-171). T150C replaces "closest earlier `period_end`" with an explicit fiscal-period pairing:
- `required_ends = {q.period_end} ∪ {q.period_start − 1 day : q.fiscal_quarter != 1}`; any raw `period_end` not in it → `UNRELATED_SOURCE`.
- Q1: `cur.period_start == q.period_start` (`Q1_PERIOD_START_MISMATCH`) + `0 < dur < 350` (`Q1_DURATION_MISMATCH`) + value == cur.
- Q2/Q3/Q4: `prior = by_end[q.period_start − 1 day]` (exact prior-quarter end); `cur.period_start == prior.period_start` (`Q*_PERIOD_START_MISMATCH`); Q4 `dur >= 350` (`Q4_DURATION_MISMATCH`), Q2/Q3 `0 < dur < 350`; value == cur − prior.
- Duplicate `period_end` → `DUPLICATE_SOURCE_PERIOD`.
- The test helper now sets each quarter's `period_start` to `ends[fq-1]+1day` (real start), and raw YTD observations all carry `period_start = FY start`.

## 3. Q1/Q2/Q3/Q4 findings
- Q1 (standalone), Q2 (6M−3M), Q3 (9M−6M), Q4 (annual−9M) arithmetic recomputed and enforced.
- Q1 `period_start`/duration now validated; Q2/Q3/Q4 prior is the **exact prior-quarter end** (not closest-earlier), and the cur/prior must share the same YTD `period_start`. **Correct.**

## 4. Fiscal-period identity & duration
- Raw `FilingFactObservation`/`SecProvenance` has **no separate fiscal_year/quarter field**; fiscal-period identity is its (period_start, period_end, accession). Preserving dates therefore preserves identity — a "correct dates, wrong fiscal identity" malformed observation is not representable at the raw layer. No gap.
- `_ANNUAL_DAYS = 350`: a 52/53-week year (364/371 days) passes Q4; a short transition (<350) is refused fail-closed; a ~351-day period is annual-length (no false-accept). Supported by fiscal-period semantics as a fail-closed annual detector.

## 5. Required-source-set
Per-component `required_ends` = the TTM's quarter ends + prior boundaries; any extra raw → `UNRELATED_SOURCE`; duplicates → `DUPLICATE_SOURCE_PERIOD`. Every retained source is used; no unrelated source can enter; cross-FY TTM (FY Q2/Q3/Q4 + next-FY Q1) is handled (5 raw ends all in the required set). **Sufficient for the four-quarter lineage.**

## 6. Mandatory adversarial probes (independently reproduced)
| Probe | Expected | Actual | Refusal code |
|---|---|---|---|
| P0 valid baseline | accept | accept | — |
| **P1 wrong Q1 period_start** | reject | reject | `EBIT_Q1_PERIOD_START_MISMATCH` |
| **P1b wrong Q2 period_start** | reject | reject | `EBIT_Q2_PERIOD_START_MISMATCH` |
| **P2c intervening stub** | reject | reject | `EBIT_UNRELATED_SOURCE` |
| Q4 malformed annual duration (late start) | reject | reject | `EBIT_Q4_PERIOD_START_MISMATCH` |
| Duplicate required source | reject | reject | `EBIT_DUPLICATE_SOURCE_PERIOD` |
| Q1 duration too long | reject | reject | `EBIT_Q1_PERIOD_START_MISMATCH` |
| Wrong prior FY / wrong Q3 prior / wrong Q4 pairing | reject | reject | tested in `TestT150C…` |
| Cross-FY wrong prior / cross-FY intervening | reject | reject | tested |
| Valid cross-FY TTM / valid baseline | accept | accept | positive controls |

All three T150B false-accept paths (P1, P1b, P2c) are **eliminated**; positive controls still accepted.

## 7. Trust boundary
No `FilingFactObservation` is manufactured; no source authenticity is claimed; no attestation minted; no qualification API modified. Lineage correctness (dates/accession/duration) remains separate from source authenticity (D1/Phase C). Caller-supplied matching dates are checked for consistency but are not treated as authenticity proof.

## 8. Regression (independently verified)
- Focused T149: **38 passed** (up from 29; new P1/P1b/P2c/duration/prior/cross-FY/positive tests).
- Targeted T149+D3+D2+D1+D4: **153 passed**.
- Full suite: `[a-m]` 772/19, `[n-z]` 3008/2 → **3780 passed / 21 skipped / 0 failed**. Ruff `E4,E7,E9,F` clean on both T149 files.

## 9. Verdict: **ACCEPT**
All known T150B false-accept paths are eliminated and independently re-reproduced as refused (P1 → `Q1_PERIOD_START_MISMATCH`, P1b → `Q2_PERIOD_START_MISMATCH`, P2c → `UNRELATED_SOURCE`). Fiscal-period/source identity is now validated via exact prior-quarter pairing, shared YTD `period_start`, duration bounds, duplicate detection and the required-source-set; positive controls and cross-FY/non-calendar cases still pass. No concrete wrong-period or wrong-source lineage remains.

## 10. Status
- No source/test changes by Role B; no qualification API modified; no production ingestion; no trust/attestation minted; **T151 not started**.
- No remaining false-accept path identified. No amendment required.

**Report SHA256:** `c3f09dffa58c26cdd49be8f2fef8766b40ac9343892c632b8e3d502c990fe74b`
