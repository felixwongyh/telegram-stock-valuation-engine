# T150B Progress — Role B independent audit of T150A FCF derivation lineage

## Status: complete — verdict REJECT. T150A enforces arithmetic (Q1 standalone; Q2/Q3/Q4 = cur-prior), period_end, concept/cik/unit/availability/accession, duplicate period_end, method label. BUT it does not validate raw period_start (duration) and selects prior by closest earlier period_end (no same-FY guard). Two concrete value-preserving wrong lineages accepted: P1/P1b (wrong raw period_start, correct period_end+value -> VERIFIED) and P2c (value-preserving stub at intervening period_end with legit accession becomes Q2 prior -> VERIFIED).

## Verified
- Integrity: HEAD fd99f4f; T149 bundle 40d8d084, test 0f818003 (untracked); deps filing_facts b847cdd2, valuation_qualification 598730d4; pipeline quarterly_fact_normalizer 375cf515, ttm_composer 70865b50, fcf_composer 82a2c51a. Worktree dirty (accumulated T-series M baseline). No destructive git; no commit/push.
- _validate_component (analysis/fcf_evidence_bundle.py L91-150): cur=by_end[q.period_end]; prior=by_end[max(e<q.period_end)]; Q1 value==cur; Q2/Q3/Q4 value==cur-prior.
- Probes: P0 valid ok; P1 raw Q1 period_start changed -> ok=True (ACCEPTED); P1b raw Q2 period_start changed -> ok=True; P2b stub value!=Q1 -> refused only by arithmetic; P2c stub value==Q1 -> ok=True (ACCEPTED, wrong source).
- Focused T149: 29 passed (no P1/P1b/P2c coverage). Ruff clean.

## Minimum amendment
Validate raw period_start/duration; require prior to be same-FY prior YTD (explicit fiscal_year/quarter bind + period_start/duration check), not merely closest earlier period_end; reject non-same-FY prior + unaligned period_end.

## Status preserved
No source/test changes; no production wiring; no trust minted; T151 not started. Recommended next: Role A minimal amendment then re-audit.
