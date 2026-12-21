# T150B — Role B Independent Audit: T150A FCF Derivation Lineage

**Role:** Independent adversarial auditor (Role B). Read-only. No source/test changes.
**Governing rule:** 宁可少一只 SOLVED，也不能多一只错误的 SOLVED. Arithmetic equality ≠ provenance correctness.

---

## 1. Repository integrity
- Branch `agent/t18-a03-m5-phase1a-fix2`; **HEAD `fd99f4f`**.
- T149 files (untracked `??`): `analysis/fcf_evidence_bundle.py` `40d8d084…`; `tests/test_t149_fcf_evidence_bundle.py` `0f818003…`.
- Core deps (worktree `M`, accumulated T-series baseline): `data/filing_facts.py` `b847cdd2…`, `analysis/valuation_qualification.py` `598730d4…`; pipeline `analysis/quarterly_fact_normalizer.py` `375cf515…`, `analysis/ttm_composer.py` `70865b50…`, `analysis/fcf_composer.py` `82a2c51a…`.
- Worktree is dirty with the accumulated uncommitted T-series `M` files (expected baseline). No destructive git; no commit/push.

## 2. Implementation reference
Lineage check lives in `analysis/fcf_evidence_bundle.py::_validate_component` (L91-150). For each quarter it selects `cur = by_end[q.period_end]` and `prior = by_end[max(period_end < q.period_end)]` (the **closest earlier raw period_end**), then checks `q.value == cur.value − prior.value` (Q2/Q3/Q4) or `q.value == cur.value` (Q1). It validates raw concept/cik/unit/availability/accession (linked to TTM) + duplicate `period_end` + `calculation_method` label.

## 3. Q1/Q2/Q3/Q4 findings
- Q1 (standalone), Q2 (6M−3M), Q3 (9M−6M), Q4 (annual−9M) arithmetic is recomputed and enforced; wrong-value mutations are refused (`*_ARITHMETIC_MISMATCH`).
- **GAP (Q1-Q4):** the raw source's `period_start` (duration / fiscal-year start) is **never validated**. Only `period_end` is used to bind `cur`.
- **GAP (Q2-Q4):** `prior` is the *closest earlier `period_end`*, not explicitly the **same-fiscal-year prior YTD**; the prior's fiscal-year identity and duration are not checked.

## 4. Cross-FY TTM
`test_cross_fiscal_year_ttm` (fixture `_crossfy`) covers (FY Q2, FY Q3, FY Q4, next-FY Q1) and passes. The next-FY Q1 is treated as a standalone (`reported_standalone`), and the FY Q2/Q3/Q4 use their same-FY prior YTD because the raw chain is a clean single-FY YTD ladder + one next-FY Q1. **The test passes for the intended reason, but it does not exercise an intervening unrelated period**, so it does not prove the "closest earlier" rule is safe.

## 5. Adversarial findings (independently reproduced via the test helpers)
| Probe | Result |
|---|---|
| P0 baseline valid bundle | `ok=True, ()` |
| **P1** raw Q1 `period_start` changed (period_end+value unchanged) | **`ok=True` — ACCEPTED** |
| **P1b** raw Q2 `period_start` changed | **`ok=True` — ACCEPTED** |
| P2b stub at intervening period_end, legit accession, value≠Q1 | refused only by `EBIT_Q2_ARITHMETIC_MISMATCH` |
| **P2c** stub at intervening period_end, legit accession, value==Q1 (value-preserving) | **`ok=True` — ACCEPTED** |

**P1/P1b (wrong-period):** a source observation with an incorrect duration but the same `period_end` and value passes — the task's explicit question "a matching value from an observation with an incorrect period could pass" is answered **YES** (the `period_start` is unchecked).
**P2c (wrong-source):** a value-preserving stub (a 5M-ish YTD) inserted between the true Q1 and Q2 becomes the "closest earlier" prior; Q2 = 6M − stub = the same numeric value, so the check passes — a **wrong source** is accepted.

Both are **value-preserving** (arithmetic correct) but **provenance/period-wrong** — exactly the "arithmetic equality ≠ provenance correctness" trap.

## 6. Existing test coverage & gaps
- Covered: wrong value (Q1-Q4 arithmetic), wrong method label, missing source, duplicate `period_end`, wrong cik/concept/unit, future availability, wrong accession, missing raw, FCF value mismatch, NWC snapshot checks, cross-FY clean ladder.
- **Not covered / not enforced:** raw `period_start`/duration; same-FY identity of `prior`; an intervening unrelated period_end (stub) that is value-preserving.

## 7. Concrete false-accept paths
1. `_validate_component` does not compare `o.provenance.period_start` to the quarter's/fiscal-year's start → a value-preserving wrong-duration source is accepted (P1/P1b).
2. `prior = by_end[max(e for e in ends if e < q.period_end)]` selects by closest `period_end` only, with no same-FY guard and no duration check → a value-preserving stub at an intervening `period_end` is accepted as the prior (P2c).

## 8. Minimum required amendment
In `_validate_component` (and `_validate_snapshot` where relevant):
1. Validate each raw source's **`period_start`** — must equal the fiscal-year (YTD) start (Q1/Q2/Q3) or the annual start (Q4), i.e. the correct duration; reject `*_PERIOD_START_MISMATCH` / `*_DURATION_MISMATCH`.
2. For Q2/Q3/Q4, require `prior` to be the **same-fiscal-year prior YTD** explicitly (bind prior by `(fiscal_year, prior_quarter)` and check its `period_end`/`period_start`/duration), not merely the closest earlier `period_end`; reject `*_PRIOR_FY_MISMATCH` when a non-same-FY observation is the closest earlier.
3. (Defense-in-depth) reject any raw observation whose `period_end` does not align to a fiscal-quarter/annual boundary of the TTM's `fiscal_quarters`.

## 9. Verdict: **REJECT**
A concrete value-preserving **wrong-period** lineage (P1/P1b) and a concrete value-preserving **wrong-source** lineage (P2c) are both accepted. Per the T150B criterion ("REJECT: a concrete wrong-source or wrong-period lineage can be accepted"), D4-style lineage validation is **not** yet sufficient. Arithmetic correctness is enforced; provenance/period correctness is not.

## 10. Status
- Existing T149 focused tests: **29 passed** (they do not exercise P1/P1b/P2c).
- Ruff `E4,E7,E9,F` clean on both T149 files.
- No source/test changes by Role B. No production wiring touched. No trust/attestation minted. T151 not started.
- **Next:** Role A minimal amendment per §8, then re-audit.

**Report SHA256:** `5c4f408a11472a156aead89fc5a783771e980169c536c4edd0b8434ff2fec64e`
