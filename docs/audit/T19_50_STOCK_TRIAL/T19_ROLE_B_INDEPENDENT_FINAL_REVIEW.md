# T19 — ROLE B INDEPENDENT FINAL REVIEW

## Final independent verdict

# PARTIAL ACCEPT

The core T19 conclusion — **C. NOT READY** — is independently supported by the
four stock-level P0 false Solved cases, the evidence/price-basis P1 findings, and
the verified adversarial cases. However, two of the five reported adversarial P0s
are **not supported as production-pipeline findings**:

- `currency_mismatch` is a harness-order artifact: in the production order
  (mutate → `FinancialNormalizer.normalize_all` → `DataValidator.validate`), the
  normalizer sets `mixed_currencies=True` and the model demotes to **Approximate**.
- `heavy_capex` mutates `ttm.capital_expenditure`, but the model reads
  `ttm.capex`; the adversarial case is a wrong-field harness artifact. The
  stock-level **META** heavy-capex P0 is genuine and independently reproduced.

The T19 report’s “5 adversarial P0” count is therefore overstated by two; its
NOT READY verdict remains justified by the verified findings. This is acceptance
of the audit findings/NOT READY conclusion, **not** production acceptance.

---

## 1. Baseline verification

| Item | Value |
|---|---|
| Current working branch | `agent/t18-a03-m5-phase1a-fix2` |
| Current working HEAD | `0ffbb734cab70e0a1365a4e651bc723244e5fbff` |
| Audited production HEAD | `b326a5587887b75165acf4f3c4285e44d8178c03` |
| `origin/main` | `b326a5587887b75165acf4f3c4285e44d8178c03` |
| T19 execution manifest `repo_head` | `b326a5587887b75165acf4f3c4285e44d8178c03` |
| T19 execution worktree | detached `/tmp/t19_merged` at `b326a55` (reported); Role B recreated a detached `/tmp/t19_roleb` at `b326a55` |
| Frozen snapshot | `20261123` |
| Cutoff | `2026-11-24T00:00:00Z` |

The current branch is the pre-merge FIX2 branch; the production main is the merged
`b326a55`. No production source or existing test was modified during T19:
`git status` shows only documentation/audit artifacts, no changes under
`analysis/`, `tests/`, `data/`, `models/`, `classification/`, `valuation/`,
`forecasts/`, `simulation/`, `reporting/`, `telegram_bot/`, or `benchmark/`.

## 2. Artifact integrity

| Check | Result |
|---|---|
| `raw_facts.json` tickers | 50 |
| Manifest tickers == raw tickers | YES |
| Raw tickers == `benchmark.registry.tickers()` | YES |
| Stock replacement after execution | none detected |
| `T19_EXECUTION_RESULTS.csv` | 50 data rows |
| `T19_ADVERSARIAL_RESULTS.csv` | 17 cases |
| Adversarial `no_state_contamination` | True |
| Hostile serialization | `(None, True)` for both helpers |
| Attempt0 env-failure evidence | present (`*_attempt0_env_failure.*`) |
| Execution scripts | `run_t19.py`, `run_adversarial.py` present |

The failed first attempt was caused by missing `numpy`; it is preserved and is not
the valid trial result. The final execution used the core and ML requirements.

## 3. Four stock-level P0 reproduction

Role B loaded the frozen `20261123` data through the production provider →
normalizer → validator → classifier → `ModelRouter.run_all`, with cutoff
`2026-11-24T00:00:00Z`, and inspected the `ReverseDCF` result. All four reproduce:

| Ticker | Status | PPS | Base FCF | FCF quality | Growth band | Projection gap | WACC clamp | `solved_eligibility` |
|---|---|---:|---:|---|---|---:|---|---|
| DUK | Solved | 129.78 | -$5.16B | `negative_base_fcf` | `DATA_QUALITY_WARNING` | 216% | True (6.00% vs raw 5.75%) | passed=true |
| GOOGL | Solved | 265.29 | -$10.66B | `negative_base_fcf` | `DATA_QUALITY_WARNING` | 1037% | False | passed=true |
| ORCL | Solved | 101.19 | -$33.53B | `negative_base_fcf` | `DATA_QUALITY_WARNING` | 131% | False | passed=true |
| META | Solved | 560.84 | $1.71B | `heavy_capex` (78% OCF) | `DATA_QUALITY_WARNING` | 3139% | False | passed=true |

For all four, `price_basis.gate_status=unverifiable` (missing genuine quote
timestamp, `blocks_per_share=false`) and
`evidence_qualification=UNAVAILABLE_NO_EVIDENCE`. The model’s own notes warn that
the base FCF cannot explain the price and the implied growth should not be read as
a growth expectation, yet the status is `Solved`.

**Source lines:**

- `models/reverse_dcf.py:1196` — `data_quality_blocking=mixed` (only mixed currency).
- `models/solved_eligibility.py:62-67` — `_SOLVING_VERDICTS` includes `DATA_QUALITY_WARNING`.
- `models/solved_eligibility.py:115` — `checks["no_blocking_data_quality"] = not bool(data_quality_blocking)`.
- `models/reverse_dcf.py:1235-1238` — `evidence_qualification=UNAVAILABLE_NO_EVIDENCE`.

**Severity:** P0 — confirmed false Solved; the model’s own data-quality fields
contradict the status. The T19 report’s four stock-level P0s are supported.

## 4. Five adversarial P0 reproduction

Role B independently re-ran `run_adversarial.py` to a temporary output; all 17
cases matched the T19 CSV/JSON exactly. Role B then re-tested the five P0 cases in
the **production order** (mutate → normalize → validate → model):

| Case | Harness (mutate after normalize) | Production order | Independent classification |
|---|---|---|---|
| `zero_shares` | Solved | **Solved** | **P0 verified** |
| `negative_fcf` | Solved | **Solved** (`negative_base_fcf`, -$72.5B) | **P0 verified** |
| `heavy_capex` | Solved | **not flagged** (`fcfq=null`) | **P0 not supported** as an adversarial case; stock-level META P0 remains |
| `currency_mismatch` | Solved | **Approximate** (`mixed_currencies=True`, condition 5 failed) | **P0 not supported**; model-API-only P1 |
| `abnormal_margin` | Solved | **Solved** | **P0/P1 verified** |

Additional cases:

| Case | Result | Classification |
|---|---|---|
| `missing_history` | Solved in harness and production order | P1 verified |
| `provenance_mutation` | Solved; no evidence gate | P1 verified |
| `missing_market` | `AttributeError: 'NoneType' object has no attribute 'current_price'` at `models/reverse_dcf.py:290` | P1/P2 verified; router catches, direct model API raises |
| stale/future/hostile price | `Price Basis Unverified`, PPS withheld | PASS |
| invalid cutoff | `CutoffError` | PASS |
| missing TTM/price, zero revenue, missing OI | `Insufficient Data` | PASS |

### `currency_mismatch` — harness-order artifact

The T19 harness sets `market.currency="EUR"` / `ttm.currency="USD"` **after**
normalization and then calls only `DataValidator.validate`. The normalizer is the
component that sets `mixed_currencies`:

- `data/normalizer.py:591-592` — `data.quality.mixed_currencies = True; currency_mismatch = sorted(currencies)`.
- `data/validator.py:193` — the validator only reads `data.quality.mixed_currencies`.

Role B re-ran the production order:

```
after normalize+validate: mixed=True, currency_mismatch=['EUR','USD']
status=Approximate, solved_eligibility.passed=False,
failed=['5 存在阻断求解的数据质量告警']
```

The T19 report’s statement that “the validator did not set mixed_currencies” is
incorrect; the normalizer sets it. The adversarial case is valid only as a
**model-API-only** input (a caller constructing an inconsistent `FinancialData`
with `mixed_currencies=False`); it is **not** a production-pipeline false Solved.
Severity corrected from P0 to **P1 model-API-only / P2 harness artifact**.

### `heavy_capex` — wrong-field harness artifact

The T19 harness sets `ttm.capital_expenditure` (`run_adversarial.py:123-125`), but
the model reads `ttm.capex`:

- `models/reverse_dcf.py:1945-1949` — `ocf = ttm.operating_cash_flow; capex = ttm.capex; capex_ratio = abs(capex)/ocf`.
- `data/models.py:30,304` — the statement field is `capex`, not `capital_expenditure`.

In production order, the mutated `capital_expenditure` does not produce
`heavy_capex` (`fcfq=null`); the status remains the baseline Solved/outside-band,
not a heavy-capex false Solved. The stock-level **META** P0 is genuine
(`fcfq=heavy_capex`, `capex/OCF=0.7847`). The adversarial `heavy_capex` P0 is
**not supported**; the T19 report’s “5 adversarial P0” count is overstated.

### `zero_shares` — verified production-order P0

`market.shares_outstanding=0` remains Solved in production order. The model’s
denominator is the TTM statement share count:

- `models/reverse_dcf.py:465-466` — `price = data.market.current_price; shares = ttm.shares_outstanding`.
- `analysis/price_basis_qualification.py:309-333` — invalid price/shares returns
  `UNVERIFIABLE`, `blocks_per_share=False`.
- `models/base.py:2301-2311` — `apply_price_basis_gate` returns without changing
  status when `blocks_per_share` is false.

The model’s `solved_eligibility` condition 1 checks the TTM shares, so it passes.
A zero/invalid market denominator does not withhold the per-share Solved.

### `negative_fcf` — verified production-order P0

Setting `ttm.free_cash_flow` negative remains Solved with
`fcf_base_quality.reason=negative_base_fcf` and `DATA_QUALITY_WARNING`;
`solved_eligibility.passed=true` because condition 5 receives only
`mixed_currencies`. This is the same root cause as DUK/GOOGL/ORCL.

### `abnormal_margin` — verified P0/P1

`operating_income=5×revenue` remains Solved in production order. The projection
uses the abnormal margin (`forecasts/fcf_projection.py:191,298`) and no margin
sanity gate rejects it. This is a model/data-integrity defect; severity P0/P1.

## 5. Evidence qualification integration

Role B traced the real production call chain:

- `benchmark/collector.py:372-374` — `ModelRouter().run_all(data, profile, valuation_cutoff=valuation_cutoff)`.
- `telegram_bot/telegram_bot.py:162-164` — same, no `qualification_context`.
- `models/router.py:54-60` — `run_all` accepts only `valuation_cutoff`; it does
  not accept or forward `qualification_context`.
- `models/reverse_dcf.py:446` — `qualification_context = kwargs.pop("qualification_context", None)`;
  no production caller supplies it.
- `models/reverse_dcf.py:1235-1238` — records
  `evidence_qualification=UNAVAILABLE_NO_EVIDENCE`; the status is not changed.
- `analysis/historical_evidence_snapshot.py` / `analysis/valuation_qualification.py`
  exist, but the composer is not called by the production entry points; the
  `analysis/__init__.py` lazy export is the only integration point.

**Finding:** all 31 Solved results are evidence-unqualified. The M1–M4
qualification contracts exist but are **not integrated** into the production
workflow. Severity **P1** — material valuation-integrity defect. The T19 report’s
finding is independently supported.

## 6. Price-basis findings

- Frozen payloads expose `market.as_of` (fetch time), not a genuine
  `market.price_timestamp` (`data/models.py:98`); 0/50 have a genuine quote
  timestamp; 49/49 processed names report `unverifiable`.
- `analysis/price_basis_qualification.py:309-333` — invalid price/shares returns
  `UNVERIFIABLE`, `blocks_per_share=False`; `:429` missing timestamp;
  `:461` `blocks_per_share=blocks` (false for missing timestamp).
- `models/base.py:2301-2311` — the gate attaches `price_basis` but leaves the
  `Solved` status and PPS intact when not blocked.

**Finding:** a `Solved` status can coexist with an unverified price basis; the
per-share result is not fully qualified. This is a P1 data/valuation-integrity
finding. The T19 report’s 49/49 unverified claim is independently supported.

## 7. Industry methodology findings

Role B independently ran the production router for the routed-out and No-Solution
samples:

- JPM, BAC, GS → `business_type=Bank`, `ReverseDCF` reason
  “Not applicable for business type Bank”.
- CB, BRK-B → Insurance; PLD, O, AMT, VICI → REIT.
- The router correctly declines FCF Reverse DCF for banks, insurers, and REITs;
  V (payments) remains FCF-applicable and Solved.
- AMZN, BA, MRNA, SO, TSLA → `NEGATIVE_BASE_FCF_NO_VALID_ROOT`; CEG, FCX, LLY,
  NEE → `NO_ROOT_IN_EXPANDED_RANGE` with EV-peak/NWC-sensitivity notes.

**Assessment:** the bank/insurer/REIT exclusions are economically correct and
enforced. Negative-FCF/no-root refusals are legitimate for the current single-FCF
model. Heavy-capex META is the genuine P0. The T19 industry analysis is supported.

## 8. False Rejected investigation

Role B inspected the 9 No-Solution outcomes:

| Ticker | Outcome | Assessment |
|---|---|---|
| AMZN, BA, MRNA, SO, TSLA | `NEGATIVE_BASE_FCF_NO_VALID_ROOT` | Correct refusal for the current model; AMZN/TSLA may warrant a normalized-FCF method (P2 methodology limitation, not a confirmed false rejected). |
| CEG, NEE | `NO_ROOT_IN_EXPANDED_RANGE`; EV peak below target; NWC-sensitive | Correct refusal; P2 search/cycle limitation. |
| FCX, LLY | `NO_ROOT_IN_EXPANDED_RANGE`; positive base FCF | Correct refusal under the current search/assumption path; P2 limitation. |

No confirmed False Rejected P0/P1 was found. The T19 report’s statement that these
are legitimate refusals is supported; the potential normalized-FCF/search-domain
limitations should be recorded as P2, not treated as confirmed false rejected.

## 9. Severity matrix

| ID | Finding | Severity | Status |
|---|---|---|---|
| P0-1 | DUK Solved with negative base FCF, DATA_QUALITY_WARNING, WACC clamp | P0 | Verified |
| P0-2 | GOOGL Solved with negative base FCF, DATA_QUALITY_WARNING, 1037% gap | P0 | Verified |
| P0-3 | ORCL Solved with negative base FCF, DATA_QUALITY_WARNING, 131% gap | P0 | Verified |
| P0-4 | META Solved with heavy capex, DATA_QUALITY_WARNING, 3139% gap | P0 | Verified |
| P0-5 | `zero_shares` Solved in production order | P0 | Verified |
| P0-6 | `negative_fcf` Solved in production order | P0 | Verified |
| P0-7 | `abnormal_margin` Solved in production order | P0/P1 | Verified |
| — | `currency_mismatch` Solved | P1 model-API-only / P2 harness | **Not supported as production P0**; normalizer demotes to Approximate |
| — | `heavy_capex` adversarial case | P2 harness artifact | **Not supported**; wrong field (`capital_expenditure` vs `capex`); stock-level META P0 remains |
| P1-1 | 31/31 Solved lack M1–M4 evidence qualification | P1 | Verified |
| P1-2 | 49/49 price basis unverified; Solved survives | P1 | Verified |
| P1-3 | Projection-vs-reported FCF gaps >50% not blocking | P1 | Verified |
| P1-4 | `missing_history` remains Solved | P1 | Verified |
| P1-5 | `provenance_mutation` remains Solved; no evidence gate | P1 | Verified |
| P1/P2 | `missing_market` raises AttributeError in direct model API | P1/P2 | Verified; router catches |
| P2 | No-root/negative-FCF/cyclical limitations; normalized-FCF method absent | P2 | Verified as limitation |
| P3 | AMD frozen miss; ML artifact version mismatch; TV share not exposed; allocation deviation; US-only large-cap | P3 | Verified as limitations |

## 10. Final independent verdict

**PARTIAL ACCEPT.**

- The **C. NOT READY** conclusion is independently supported by the four verified
  stock-level P0 false Solved cases, the verified production-order `zero_shares` /
  `negative_fcf` / `abnormal_margin` cases, the systemic evidence/price-basis P1s,
  and the correct industry routing.
- The T19 report contains material overstatements/misattributions:
  - `currency_mismatch` is a harness-order artifact; the production normalizer sets
    `mixed_currencies` and the model demotes to `Approximate`.
  - `heavy_capex` is a wrong-field harness artifact; the model reads `capex`, not
    `capital_expenditure`. The stock-level META P0 remains genuine.
  - The “5 adversarial P0” count is therefore overstated by two.
  - The statement that the validator did not set `mixed_currencies` is incorrect;
    the normalizer sets it.
- These corrections do **not** restore production readiness: the stock-level P0s
  and the evidence/price P1s remain unresolved. This verdict is acceptance of the
  audit findings/NOT READY conclusion, **not** production acceptance.

No production source, test, or qualification gate was modified; no commits or
pushes were made; the T19 artifacts were preserved.
