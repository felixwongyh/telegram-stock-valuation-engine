# BRK-B Share-Count Audit — Independent Review

**Scope:** audit only. No production code was modified. No conversion ratio is
hardcoded in any source file; the 1,500 figure appears here and in the test
sketches only as the audit's own arithmetic.

**Snapshot:** `20261123`. **Subject:** `tests/fixtures/frozen_20261123/yahoo_finance/BRK-B_20261123.json`.

---

## Executive summary

Berkshire Hathaway's share count arrives from Yahoo as a **Class-A-equivalent
count** (1,459,733) while the quoted price is a **Class-B share** ($570). One
Class A share converts to 1,500 Class B shares, so the share count is 1,500×
too small for the price it is multiplied against.

Every derived per-share figure inherits that factor of 1,500:

| Field | Recorded | Correct | Error |
| --- | --- | --- | --- |
| `market_cap` | $832.0 M | $1.248 T | 1,500× low |
| `enterprise_value` | $78.0 B | $1.325 T | 17× low |
| `book_value_per_share` | $491,472.76 | $327.65 | 1,500× high |
| `price_to_book` | 0.00116 | 1.740 | 1,500× low |
| `trailing_pe` | 0.0124 | 18.64 | 1,500× low |
| `ev_to_ebitda` | 0.773 | 13.12 | 17.0× low |

The defect is **not** visible from inside the data. `price × shares` reproduces
`market_cap` exactly, so every internal consistency check passes on a wrong
basis. It is only visible against an outside anchor — what a going concern can
plausibly trade at.

**On the committed baseline (`989cc35`) there is no guard at all.** Measured
against a clean checkout of `HEAD`, BRK-B reports a *solved* valuation on a
wrong basis:

```
P/E    Solved       vps=633,683.01
P/B    Solved       vps=589,767.31
SOTP   Approximate  vps= 87,702.61
market price = 570.00
```

An uncommitted work-in-progress in the working tree (`models/router.py`,
`_share_unit_defect` at line 104, **not present in `HEAD`**) does catch it,
demoting every per-share result to `INFEASIBLE` with `value_per_share=None`.
But that WIP is a **detector, not a fix**, and it is not yet in the repository:
on the committed tree the defect is live and reports `Solved`. Details and
blind spots in §6.

---

## 1. Root cause — vendor data, not normalizer, not downstream maths

**Answer: the vendor field is mislabelled for dual-class issuers; the pipeline
consumes it without a class check.** The normalizer is innocent; the downstream
arithmetic is *correct given its input*.

The chain, in order:

1. **Yahoo returns the wrong-basis count.** `annualOrdinarySharesNumber`
   (= 1,459,733) is Berkshire's **Class-A-equivalent** count. Berkshire's own
   filings report roughly 1.44 M A-equivalents, which is where this number
   comes from. Yahoo quotes `BRK-B`, whose price is 1/1500 of an A share.

2. **The provider reads that field first and never questions it**
   (`data/providers.py:2524-2529` on HEAD):

   ```python
   shares_series_annual = [v for v in ts_data.get("annualOrdinarySharesNumber", [])]
   shares_latest = float(shares_series_annual[0]["value"])   # 1,459,733
   ```

   The only fallback is `meta["sharesOutstanding"]`, which for this ticker
   carries the same basis. There is **no** ticker-suffix parsing, no
   `StatementClassOfStockAxis` handling, and no ADR/ADS ratio anywhere in
   `providers.py` — `grep -n "BRK" data/providers.py` returns nothing.

3. **All derived fields are computed from it** (`data/providers.py:2609-2625` on HEAD):

   ```python
   market_cap = price * shares_latest          # 570 * 1,459,733 = 832,047,810
   eps        = net_income / shares_latest
   bvps       = book_value / shares_latest
   ev         = market_cap + total_debt - cash_eq
   ```

   Each line is arithmetically right. Their common input is wrong, so they are
   all wrong by a coherent factor — which is exactly why nothing internal
   trips.

4. **The SEC reconciliation path would have caught it, but does not run for
   this snapshot.** `ShareCountEngine` + `reconcile_vs_market`
   (`data/share_count_engine.py:304`) compares market-implied shares against
   filed period-end shares and flags any gap above 5 % with the reason
   *"different share class, or data provider error"*. That is the right
   detector. In this snapshot every `sec_*` field on `MarketData` is `None`
   (§3), so the comparison never happens. Even when it does run,
   `providers.py:2922` states the reconciliation **does not overwrite** the
   Yahoo value — it only annotates. A caught defect would still flow to the
   models.

**So:** vendor mislabelling → provider takes it at face value → correct
arithmetic on a wrong denominator → internal consistency masks it. The one
component that could have flagged it (SEC reconciliation) is either absent from
the snapshot or non-overriding.

---

## 2. Which tickers and which valuation modules are affected

### Tickers

**BRK-B only**, within the 50-ticker benchmark. A full sweep of the 48 other
equity tickers (^TNX is an index with no share count) for
`price × shares ≠ market_cap` and for implausible implied P/E or P/B found
**zero** additional hits:

```
tkr      px*sh==mcap   impliedPE      P/B  flags
...       all "yes"      8-288      0.8-48  (none)
BRK-B            yes        0.01     0.001  PE-OUT, PB-OUT
```

Note that `px*sh==mcap` is `yes` for every ticker including BRK-B — this is the
consistency that hides the defect, not a clean bill of health.

BRK-B is also the only dashed (multi-class) symbol in the universe and the only
name with an A/B structure, so the blast radius inside the benchmark is one
ticker.

### Modules — every per-share path divides by the bad count

| Module | Line | Uses | Impact |
| --- | --- | --- | --- |
| `models/multiples.py` P/E | 332 | `mkt.shares_outstanding` | EPS 1,500× too high → price 1,500× too high |
| `models/multiples.py` P/B | 332 | `mkt.shares_outstanding` | BVPS 1,500× too high → price 1,500× too high |
| `models/multiples.py` EV/EBITDA, EV/Sales, FCF Yield | 221 | `market_cap` | EV 17× too small; EV/EBITDA 17× too small (same factor) |
| `models/sotp.py` | 200 | `market.shares_outstanding` | equity 1,500× high per share |
| `models/dcf.py` | 238-275 | `ttm/forecast shares` | per-share output 1,500× high |
| `models/nav.py` | 30, 38 | `market.shares_outstanding` | NAV/share 1,500× high |
| `models/unit_economics.py` | 99 | `market.shares_outstanding` | per-share 1,500× high |
| `models/bank.py` | 160-302 | shares | bank models, but BRK-B is not routed here |
| `models/reverse_dcf.py` | 226-253 | `ttm.shares_outstanding` | **not reached** — refuses financials |
| `data/share_count_selector.py` | all | passes the count through | **no class awareness** (§5) |

**Reverse DCF is not affected for BRK-B**, because it correctly refuses
financial institutions before it divides:

```
status: INSUFFICIENT_DATA
  - ReverseDCF unreliable for financial institutions
  - DCF unreliable for financial institutions (use DDM/RIM)
```

That is a genuine protection, not luck — but it means the Reverse DCF golden
snapshot is untouched by this defect, and any fix must not disturb it.

### SOLVED status

On the **committed** tree (`989cc35`) three models report a confident verdict on
the wrong basis:

```
P/E    Solved       vps=633,683.01
P/B    Solved       vps=589,767.31
SOTP   Approximate  vps= 87,702.61
market price = 570.00
```

With the uncommitted WIP guard in the router, all three become `INFEASIBLE`,
`value_per_share=None` — honest status, but the valuation is then *missing*:
BRK-B becomes unvaluable rather than misvalued.

The benchmark *registry* already forbids a solved verdict for this name
(`benchmark/registry.py:313`):

```python
BenchmarkEntry("BRK-B", ..., expected_route="SOTP_NAV",
               forbidden_statuses=_ANY_SOLVED,
               note="SOTP / NAV applicability must be recognised.")
```

**But nothing enforces it for P/E or P/B.** `benchmark/collector.py:260` calls
`ModelRouter().run_all(...)` and then keeps only `results.get("ReverseDCF")`
(line 264). Every other model's status and value are discarded. The only BRK-B
assertion in the committed suite (`tests/test_status_matrix.py:157`) checks
`rd_routed_out` — i.e. that *Reverse DCF* was declined — which is true
regardless of what P/E and P/B printed. So the benchmark contract for BRK-B is
declared but unaudited: a `Solved` P/B of $589,767 passes CI today.

**Verified, not inferred.** A clean checkout of `989cc35`, fixtures seeded, the
full suite run offline:

```
$ UVE_SNAPSHOT_ID=20261123 pytest tests/ -q
1586 passed, 7 skipped
```

while the same tree, same fixture, prints:

```
$ python -c "... ModelRouter().run_all(BRK-B) ..."
P/E    Solved       vps=633,683.01
P/B    Solved       vps=589,767.31
SOTP   Approximate  vps= 87,702.61
```

Green CI, wrong valuation, simultaneously. The suite does not see the defect
because it never looks at P/E, P/B, or SOTP for this ticker.

This is why the defect survived: the one model the benchmark inspects
(Reverse DCF) is the one model that already refuses financials, and the models
that do divide by the bad count are never recorded.

---

## 2b. A second, independent defect: BRK-B is classified as a pure insurer

The share-count bug is not the only reason BRK-B is mis-valuated. The
classifier labels Berkshire **`Insurance`**, which routes it to the insurance
model set instead of the conglomerate set:

```
business_type: Insurance
confidence: 1.0
reasons:
  - Sector/Industry hard rule: 'Financial Services/Insurance—Diversified' -> Insurance (weight x3.0)
  - Keyword match 'insurance' -> Insurance (weight x2.5)
  - Keyword match 'berkshire' -> Conglomerate (weight x2.5)
```

`BusinessType.CONGLOMERATE` maps to `["SOTP", "DCF", "P/E", "EV/EBITDA"]`
(`classification/classifier.py:378` on HEAD), while `Insurance` maps to a financials
set. Both the benchmark registry (`benchmark/registry.py:313`,
`"BRK-B", "Berkshire Hathaway", "Conglomerate"`, committed) and the
REIT/insurance registry (`benchmark/reit_insurance_registry.py:151`,
`expected_models=["SOTP"]`, `expected_class="Conglomerate"` — currently an
untracked WIP file) expect SOTP. The sector/industry hard rule (3.0×) plus the `insurance` keyword (2.5×)
outweigh the `berkshire` → Conglomerate keyword (2.5×), so a diversified holding
company is valued as if it were a pure underwriter.

This is **separate from the share-count defect** and must be fixed separately:
a correct share count on an insurance-only model set would still miss
Berkshire's railroad, energy, and manufacturing earnings.

On the committed tree the applicable set is `['P/E', 'P/B', 'SOTP']` — SOTP is
included via the hybrid/diversified backfill (`classifier.py:1381` on HEAD), which is
why the benchmark's SOTP expectation is half-satisfied. It is still classified
`Insurance`, not `Conglomerate`.

---

## 3. Why the SEC reconciliation did not save it

For BRK-B in this snapshot every SEC-sourced field is empty:

```
sec_share_count            = None
sec_reconciliation         = None
sec_period_end_shares      = None
sec_weighted_avg_diluted   = None
sec_shares_source          = None
```

`providers.py:2931` only populates them when `_sec_data.all_facts` — i.e. when
EdgarTools/SEC returned filing facts at fetch time. This snapshot was recorded
without that path succeeding, so the comparison that would have printed
*"difference exceeds 5 % … possible different share class"* never ran.

Two independent weaknesses follow:

* **Coverage:** when SEC data is absent, the only defence is the internal
  plausibility guard, which is heuristic.
* **Authority:** even with SEC data present, `providers.py:2922` explicitly does
  not overwrite the Yahoo count. A 1,500× conflict would be *recorded*, not
  *corrected*.

There is also a latent trap in `data/filing_share_extractor.py:384`
(`aggregate_share_classes`): it sums class-level share facts as

```python
total = sum(classes.values())
```

For a dual-class issuer that is only valid if the classes are *economically
equivalent*. Berkshire's A and B shares are not — one A is 1,500 B. Summing a
raw A count and a raw B count would produce a third wrong number. The function
correctly *reconciles* against an undimensioned total when one exists
(`sum_of_classes_reconciled`), which would expose the mismatch, but its
`sum_of_classes` branch has no notion of conversion ratios.

---

## 4. The correct conversion mathematics

Let:

* `N_A` = number of Class A shares
* `N_B` = number of Class B shares
* `r`   = B shares per A share (Berkshire: **1,500**)
* `P_B` = quoted Class-B price

**Economic equity value** is invariant to which class you count in:

```
Equity = N_A × P_A  =  N_A × (r × P_B)  =  (N_A × r) × P_B
```

So the two correct, equivalent approaches are:

**(a) Convert the count to the quoted class.** With an A-equivalent count
`N_Aeq` and a B price:

```
N_B_equivalent = N_Aeq × r
market_cap     = P_B × N_B_equivalent
EPS_per_B      = net_income / N_B_equivalent
BVPS_per_B     = book_value / N_B_equivalent
```

**(b) Convert the price to the counted class.** With an A-equivalent count and
an A price `P_A = r × P_B`:

```
market_cap = P_A × N_Aeq
```

Either yields the same equity value; the per-share figure differs by exactly
`r`, so the class used for the *reported* per-share number must match the class
the price is quoted in (here, B).

**Applied to this snapshot** (no ratio hardcoded in code — these are the
audit's own arithmetic to show the target):

```
N_Aeq  = 1,459,733
r      = 1,500
N_B    = 2,189,599,500
Equity = 570 × 2,189,599,500 = $1,248,071,715,000
BVPS   = 717,419,000,000 / 2,189,599,500 = $327.65
P/B    = 570 / 327.65 = 1.740
EPS    = 66,968,000,000 / 2,189,599,500 = $30.58
P/E    = 570 / 30.58 = 18.64
```

P/B 1.74 and P/E 18.6 are in line with Berkshire's real multiples; the recorded
0.00116 and 0.0124 are not.

**General form for any multi-class or ADR case.** Define, per class `c`, an
economic-equivalence factor `e_c` (units of "common economic share" per share of
class `c`):

```
Equity_value = Σ_c  N_c × P_c
N_common_equiv = Σ_c  N_c × e_c
per_share_on_class_k = Equity_value / (N_common_equiv / e_k)
```

For Berkshire: `e_A = 1500`, `e_B = 1`. For a 1-ADS-equals-`m`-ordinary ADR,
`e_ADS = 1/m`. The ratio belongs in **data**, keyed by issuer and class, never
as a literal in a model.

---

## 5. How to identify class/unit mismatches without hardcoding BRK-B

The requirement is a *general* detector. Five signals, in increasing strength:

**S1 — Ticker suffix vs. class dimension (structural).**
A symbol like `BRK-B`, `BRK.B`, `GOOG`, `FOX` signals a class-bearing issuer.
Cross-check against the SEC `StatementClassOfStockAxis` members for that CIK.
Mismatch between the class the price is quoted in and the class the count
describes is the direct test. This is the only *authoritative* signal and it
needs the filing, not a heuristic.

**S2 — Implied-multiple plausibility (already implemented, keep it).**
`market_cap / net_income` outside 1×–1000× (`models/router.py:104`). Cheap,
no external data, catches order-of-magnitude unit errors. Verified to fire on
BRK-B and on **none** of the other 48 equity tickers.

**S3 — Cross-source share-count reconciliation (already built, needs to
override).** `ShareCountEngine.reconcile_vs_market` already names "different
share class" as a cause when the market-implied and filed counts diverge by
more than 5 %. Its weakness is not detection but that the result is advisory.
Detection should be allowed to *block* valuation even while correction remains
manual.

**S4 — Share-count time series discontinuity.** A count that jumps by a
round factor (×1500, ×1000, ×10) between periods, or that differs from the
prior year by a factor matching a known class ratio, is a unit change, not
issuance. Flag any period-over-period ratio that is an exact power of ten or a
known split factor.

**S5 — Internal-consistency *plus* external anchor.** `price × shares ==
market_cap` is necessary but never sufficient. Pair it with a second,
independent identity — e.g. `market_cap` should be within an order of magnitude
of `book_value × plausible_P/B` — so that two internally-consistent-but-wrong
fields cannot agree their way past the check.

**How to avoid harming single-class issuers (verified).** The WIP guard at
`models/router.py:104` was run against all 48 non-BRK equity fixtures (^TNX is
an index with no share count): it fired **0** times. Its 1×–1000× band is wide
enough that hyper-growth (TSLA implied P/E 288), loss-makers (MRNA
`net_income = -2.82e9`) and missing-earnings names (ISRG `net_income = None`),
for which the guard returns `None` and stays silent, and REITs (P/B 0.84–23)
all pass. A class/unit detector should keep that property: fire only on
*order-of-magnitude* evidence, never on a tight band, and stay silent when
earnings are negative or absent (no signal, no claim).

**Why the existing selector does not catch it (measured on HEAD).**
`data/share_count_selector.py` already has a `Confidence.MEDIUM` level documented
as *"SEC filing fact but period mismatch or class ambiguity"*
(`share_count_selector.py:50`). But nothing computes class ambiguity — the value
is only assigned when the SEC fact is missing or off-period. Asked directly
about the recorded BRK-B data, `select_share_count` returns the wrong
1,459,733 for every model, with `MEDIUM` confidence and no complaint:

```
MARKET_CAP  status=VERIFIED      conf=MEDIUM  value=1,459,733
DCF         status=VERIFIED      conf=MEDIUM  value=1,459,733
PE          status=NEEDS_REVIEW  conf=MEDIUM  value=1,459,733
PB          status=NEEDS_REVIEW  conf=MEDIUM  value=1,459,733
```

Note `VERIFIED` on MARKET_CAP and DCF — the selector actively certifies the
wrong basis, because its "market-implied" check only asks whether the count
*agrees with* `market_cap`, and both were built from the same bad number. The
`NEEDS_REVIEW` on P/E and P/B is for an unrelated reason (weighted-average vs
period-end), not for the class mismatch. So the MEDIUM/class-ambiguity concept
exists as a label but has no producer.

---

## 6. Known blind spots in the guard

This section describes the **uncommitted WIP** `_share_unit_defect`
(`models/router.py:104` in the working tree). It is documented because any fix
must start from it — and because its gaps are the reason it cannot be the whole
answer.

`_share_unit_defect` requires **all** of: a truthy `market_cap`, and a first
non-empty `annual_income[].net_income` that is positive. If any is missing or
the earnings are negative it returns `None` — silently "clean":

| Condition | Guard fires? | Consequence |
| --- | --- | --- |
| BRK-B as recorded | **yes** | demoted, unvaluable |
| `net_income < 0` | no | a loss-making dual-class issuer gets no protection |
| `market_cap is None` | no | EV-based multiples proceed on a null cap |
| `annual_income` empty | no | P/B (which needs no earnings) gets no protection |

P/B in particular does **not** need net income, yet its protection is gated on
net income. That is the sharpest gap: the model most exposed to a share-count
error is guarded by a test that a loss year disables.

---

## 7. Recommended regression tests (not written — audit only)

Real data, then synthetic, per the brief's "no BRK-only hardcoding":

**Real-data (frozen snapshot, already available):**
1. `test_brk_b_market_cap_is_not_off_by_a_share_class` — assert the recorded
   `market_cap` is *not* ~1e9 while `book_value` is ~7e11; i.e. assert
   `market_cap / book_value` is within a plausible P/B range. Fails today,
   passes after a correct conversion.
2. `test_brk_b_never_reports_solved` — pin the existing benchmark contract
   (`forbidden_statuses=_ANY_SOLVED`) as a direct unit test.
3. `test_brk_b_share_unit_guard_is_the_only_barrier` — assert that with the
   guard bypassed the raw P/B is ~1e5 (documents *why* the guard exists, so a
   future refactor cannot drop it silently).

**Synthetic (no vendor dependency, generalises beyond BRK):**
4. `test_dual_class_count_is_converted_to_quoted_class` — construct a
   `FinancialData` with `N_A=1e6`, `r=1500`, `P_B=570` and assert
   `market_cap == P_B × N_A × r`, driven by a **data-supplied** ratio.
5. `test_share_unit_guard_silent_for_loss_maker` — exists only as an
   *untracked* WIP (`tests/test_reit_insurance_reference.py:394`,
   `test_loss_maker_is_not_flagged`); must be committed with the guard.
6. `test_share_unit_guard_silent_for_adr_ratio_one` — a foreign issuer whose
   ADS ratio is 1 must not trip any class heuristic.
7. `test_guard_silent_when_net_income_absent` — pins the current blind spot so
   that closing it is a deliberate, visible change rather than an accident.

**Property test:**
8. For every ticker in the frozen snapshot, assert
   `abs(price × shares − market_cap) / market_cap < 1e-9` **and**
   `1 ≤ market_cap / net_income ≤ 1000` whenever `net_income > 0` — the first
   catches internal inconsistency, the second catches coherent-but-wrong.
   BRK-B fails the second today (`market_cap / net_income = 0.012`).

---

## 8. What this audit did not do

* This audit changed no production file. The tree does contain an uncommitted
  share-unit guard (`models/router.py`) and its untracked test
  (`tests/test_reit_insurance_reference.py`) from other work; they are noted in
  §2 and §6, not authored here.
* No ratio is hardcoded in any source file.
* No fixture was changed; `BRK-B_20261123.json` is reported exactly as recorded.
* No test was deleted, skipped, or weakened.
* The Reverse DCF golden snapshot was not touched.

---

## 9. Open questions for the human reviewer

1. Should the fix *convert* (make BRK-B valuable) or *block* (keep it
   `INFEASIBLE` but explain why)? The WIP guard blocks, but it is uncommitted
   and the committed tree reports `Solved`. Converting needs a data-supplied
   class ratio table and SEC class facts this snapshot lacks.
2. Should `reconcile_vs_market` be allowed to override the Yahoo count, or stay
   advisory? Today it is advisory, which is why a caught defect still reaches
   the models.
3. Should P/B's protection stop depending on net income (§6)? That is a
   one-condition change but it alters which tickers are valuated, so it needs a
   ruling before implementation.

---

## Appendix — the `P/B = None` names are not a second defect

The sweep surfaced `BKNG` and `MCD` with no `price_to_book`. On inspection this
is correct behaviour, not a share-count problem:

| Ticker | `book_value` | `book_value_per_share` | `price_to_book` |
| --- | --- | --- | --- |
| BKNG | −$5.578 B | −$5.89 | `None` |
| MCD | −$1.790 B | −$2.45 | `None` |

Both carry **negative shareholders' equity** from sustained buybacks, so
price-to-book is undefined. Suppressing it is the right call; computing a
meaningless negative P/B would be worse. Their share counts are internally
consistent (`price × shares == market_cap`) and their implied P/E is a normal
25.4 and 23.3. No action required.
