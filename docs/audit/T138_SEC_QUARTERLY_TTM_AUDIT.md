# T138 — SEC Quarterly-to-TTM Architecture Audit (read-only)

Role A. Read-only. **No source/test changes.** Rule: **宁可少一只 SOLVED，也不能多一只错误的
SOLVED.** Verdict: **ARCHITECTURAL BLOCKERS REMAIN.**

## 1. Integrity
- Branch `agent/t18-a03-m5-phase1a-fix2`; HEAD `fd99f4f` (unchanged). No source/test modified.
- T137 adapter `279614f0`, test `50e0702e` present; D1–D4 / PIT gate unchanged.

## 2. Existing SEC ingestion capabilities
- `ingest_sec_evidence` selects **annual only**: `_ANNUAL_FORM_PREFIXES = ("10-K","20-F")`;
  `_is_annual` = form prefix + `_annual_duration_ok` (300–400 days). `_select_annual` is **legacy**
  (production annual metrics go through the T55/T57 M3 composer `compose_metric_observations`).
- `data.filing_facts.extract_facts` (XBRL parser) is **form-agnostic**: allowed forms include
  `10-K, 10-Q, 10-KT, 10-QT, 20-F, 40-F, 8-K, 6-K`; it preserves `period_start/period_end/
  period_type`, dimensions, unit, accession, CIK, availability. **So the parser can already emit
  quarterly (10-Q) facts** — the gap is **selection + composition**, not extraction.
- Provenance/availability gates (`FilingAvailabilityPolicy.CONSERVATIVE_NEXT_UTC_DAY`), accession &
  CIK validation, amendment detection (`10-K/A`, `10-Q/A` → new observation) exist.
- **Can it support 10-Q / 20-F / fiscal transitions?** Extraction: **yes** (10-Q + 20-F in allowed
  forms; fiscal `10-KT`/`10-QT` too). Selection: **no** (annual-only). Composition: **no**.

## 3. Quarterly fact requirements
- Needed per quarter: revenue, operating income, D&A, income tax, **change in NWC**, CapEx. (FCF is
  derived from op-income/tax/D&A/capex/ΔNWC — not OCF; see §6.)
- Fact kinds: **instant** (balance-sheet), **duration** (income/cash-flow). Duration facts may be
  **annual** (~365d), **YTD** (3/6/9-month cumulative), or **standalone quarter** (~90d).
- Derivation without double counting: a **6-month YTD − Q1 3-month YTD = Q2 standalone**; a
  9-month YTD − 6-month YTD = Q3; annual − 9-month YTD = Q4. **Only** from actual reported YTD/period
  facts; **never invent** missing values; reject when the subtraction period/units/currency mismatch.

## 4. TTM composition readiness — **ABSENT**
No SEC quarterly→TTM composer exists. Missing: 4-consecutive-quarter selection, fiscal-year boundary
(10-KT/transition periods), annual-to-quarter handoff, duplicate-accession dedupe, amendment/
restatement preference (original vs `/A`), availability cutoff (no future leakage), unit/currency
consistency, single consistent period, and missing-quarter refusal (no annual/provider substitution).

## 5. TTM period alignment
- `data.ttm.period_end` is provider-supplied today. The builder checks `ttm.period_end ∈ context
  periods` (`CONTEXT_TTM_PERIOD_MISMATCH`). For a genuine SEC TTM, **every** financial observation
  must share the **same TTM endpoint** (the latest quarter end), and the TTM period must equal the
  model's `data.ttm.period_end` (or the model must consume the SEC TTM endpoint). Market cutoff must
  be ≥ the latest filing availability (the T134 unified PIT gate — `combined_effective_availability`
  / `is_combined_available` — can enforce the combined max; it is currently **standalone/unwired**).
  Restatements: a later `/A` supersedes an earlier fact for the same period; historical snapshots
  must pin the as-of/accession, not silently swap values.

## 6. Derived FCF compatibility
- `qualify_derived_fcf(components=…)`: a derived metric is qualified **only if every material source
  fact is itself qualified**; one rejected source poisons the whole metric; lineage = union of source
  lineage. Formula (existing contract): `FCF = operating_income×(1−tax) + D&A − CapEx − ΔNWC`.
- The quarterly pipeline **can** supply all components **if** it produces quarterly/TTM values for
  operating_income, income_tax, D&A, CapEx, ΔNWC with unit/currency/period consistency and accession
  traceability. **No new FCF formula is required.**

## 7. PIT and restatement risks
- Future leakage: a quarter's facts are only available from its filing's availability instant; TTM
  must not use a quarter filed after the valuation cutoff.
- Amendments/restatements: prefer the latest `/A` for the same period; never sum original+amended.
- Fiscal-year transitions (10-KT/10-QT) and 20-F foreign issuers (annual only, often no 10-Q) must
  fail closed for TTM rather than substitute annual.

## 8. Blockers
- **P0:** quarterly selection (10-Q), YTD→standalone-quarter normalization, TTM composer, TTM period
  alignment, wiring the T134 PIT gate across combined inputs.
- **P1:** amendment/restatement preference; fiscal-transition (10-KT/10-QT) handling; 20-F (no 10-Q)
  TTM refusal; OCF-based cross-check (optional).
- **P2:** multi-currency; golden TTM regression set.

## 9. Recommended single next task (T139)
**Quarterly/YTD fact normalization** — a **pure, fail-closed** function over `FilingFactObservation`s
that selects 10-Q quarterly facts and derives **standalone quarters** from YTD facts (6m−3m, 9m−6m,
annual−9m) with double-count/duplicate/amendment/period/unit guards, refusing on missing/ambiguous
quarters. Narrow; independently testable with synthetic `FilingFactObservation`s; reuses
`extract_facts`/`FilingFactObservation`; no TTM yet, no wiring, no signing, no SOLVED.
It is the first dependency of the TTM composer.

## 10. Verdict
**ARCHITECTURAL BLOCKERS REMAIN.** The parser supports 10-Q, but quarterly selection, YTD
normalization, TTM composition and period alignment are absent. Passing tests ≠ SEC-derived TTM
readiness. No commit/push/merge/PR/deploy.
