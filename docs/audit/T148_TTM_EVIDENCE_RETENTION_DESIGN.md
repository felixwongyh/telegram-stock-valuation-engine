# T148 — TTM Raw Evidence Retention & Qualification Compatibility Audit (read-only)

Role A. Read-only design audit. **No source/test changes.** Verdict: **READY WITH REQUIRED
QUALIFICATION API AMENDMENT.**

## 1. Integrity
- Branch `agent/t18-a03-m5-phase1a-fix2`; HEAD `fd99f4f` (unchanged).
- Unchanged: T139 `375cf515`, T140 `70865b50`, T142/T143 `2a36c253`, T144/T146 `82a2c51a` / test
  `cc873c58`, `valuation_qualification` `598730d4`, `filing_facts` `b847cdd2`,
  `sec_evidence_ingestion` `c20f994c`. Only two docs added; no worktree change disturbed.

## 2. Qualification cardinality (actual `qualify_derived_fcf`)
- Signature: `qualify_derived_fcf(*, input_name="free_cash_flow", components: Dict[str, Any],
  cutoffs, mappings, policy)`; it iterates `for name, obs in sorted(components.items())` and calls
  `qualify_fact(input_name=name, observation=obs, …)`.
- **One observation per component name.** Distinct names may be used, but the API has **no** concept of
  a TTM being derived from four quarters, **no** YTD-subtraction awareness, and **no** arithmetic
  validation. It validates the **supplied** observation's provenance fields only (it does not re-fetch
  or re-hash the SEC document).
- **Incompatibility:** a four-quarter TTM (Q1..Q4, possibly crossing a fiscal-year boundary via
  YTD differences) cannot be represented as a single qualified component; the derivation chain is
  invisible to the qualification layer. A derived TTM cannot be qualified without either (a) qualifying
  the raw YTD/annual observations individually (which the caller can name) **or** (b) an API amendment
  that understands derived TTM evidence.

## 3. T139 / T140 evidence retention
- `NormalizedQuarter` retains: cik, fiscal_year, fiscal_quarter, period_start/end, value, concept,
  unit, `calculation_method` (`reported_standalone` / `ytd_difference` / `annual_minus_ytd`),
  `source_accessions` (strings), availability, `derived`. It does **not** retain the original
  `FilingFactObservation` objects (only accession strings + values) — the raw YTD facts cannot be
  recovered, only referenced.
- `TTMAggregate` retains: cik, concept, unit, period_start/end, value, `fiscal_quarters`,
  `source_accessions` (union), availability, aggregation_method, `derived`, `derived_quarters`. It does
  **not** retain the four constituent `NormalizedQuarter`s or their raw facts — only the union of
  accessions + the summed value.
- The **derivation lineage** (which YTD minus which YTD, the four quarter identities) is partially
  encoded (`calculation_method`, `fiscal_quarters`, `derived_quarters`) but the **raw observations** are
  dropped. Exposing them is an **additive** change that does not alter numerical results.

## 4. T142/T143 NWC evidence retention
- `NWCResult` retains: current/previous NWC values, current/previous period ends, currency/unit,
  `included_concepts` (taxonomy+concept), `excluded_concepts`, `source_accessions` (union), availability,
  `derived`. It does **not** retain the per-snapshot raw instant `FilingFactObservation`s, per-component
  values, per-component accessions/hashes, or the duplicate/amendment resolution record — only the
  union of accessions. Smallest additive change: carry the two snapshots' raw facts + per-component
  accessions/values.

## 5. T144/T146 FCF evidence retention
`FCFResult` retains aggregate values + a **union** of `source_accessions` + latest `availability` +
cik/period/unit + `derived_inputs`. It loses **component-level** provenance for EBIT, D&A, CapEx,
income tax, pretax, and both NWC snapshots. A union of accessions is **not** component provenance; a
calculated FCF value is **not** a source observation.

## 6. Design comparison
| | A: retain raw obs in T139/T140/T142 outputs | B: separate immutable evidence bundle | C: extend qualification API (conceptual) |
|---|---|---|---|
| Smallest safe | medium (mutates result dataclasses) | **small** (additive, outputs unchanged) | large |
| Files affected | T139/T140/T142/T144 + tests | new bundle module + additive hooks | valuation_qualification + callers |
| Caller compatibility | changes result types | **none** (side bundle) | new API |
| YTD derivation lineage | partial | **yes** (explicit relationships) | yes |
| Prove all four quarters | yes | **yes** | yes |
| NWC snapshot provenance | partial | **yes** | yes |
| Reject source substitution | weak | **strong** (bundle ties facts to accessions/CIKs) | strong |
| Testability | medium | **high** (pure bundle) | high |

**Recommended:** **Option B** — a separate immutable **evidence bundle** carrying the genuine raw
`FilingFactObservation`s and their derivation relationships (which YTD facts formed which quarter, the
four quarter identities, the two NWC snapshots), leaving all numerical outputs unchanged. **Plus**
**Option C** conceptually — the qualification layer must eventually accept derived-TTM evidence (a
group of raw observations + a derivation descriptor) rather than one observation per component; that is
an API amendment, **not** implemented here and **not** weakened.

## 7. Trust boundary
- Raw observations must originate from genuine SEC ingestion (`extract_facts`); no adapter may mint
  `FilingFactObservation` objects, synthetic hashes, or accessions.
- Caller-supplied observation + matching source-record pairs must not become trusted merely because
  supplied together; retention of provenance is **not** proof of authenticity — the qualification layer
  remains responsible for its existing checks (and, longer term, must validate the derivation).

## 8. Exact future implementation scope
1. **Evidence bundle** (Option B): an additive, pure module that, from the genuine T139/T140/T142
   inputs, emits an immutable structure of raw `FilingFactObservation`s + derivation descriptors
   (quarter←YTD relationships, four-quarter set, NWC snapshots). No numerical change; no trust minting.
2. **Qualification API amendment** (Option C, separate task): extend the qualification contract to
   accept a derived-TTM component (a group of raw observations + derivation descriptor) and validate
   the derivation, without weakening existing per-fact checks.
3. Production blocker: wire quarterly SEC ingestion so the raw observations actually exist; production
   signer (`UNAVAILABLE_NO_KEY`).

## 9. Final verification
- Only `docs/audit/T148_TTM_EVIDENCE_RETENTION_DESIGN.md` and `docs/audit/T148_PROGRESS.md` added; no
  source/test modified; protected hashes, branch and HEAD unchanged; no worktree change disturbed; no
  commit/push/merge/PR/deploy. No tests run (read-only).

No commit/push/merge/PR/deploy.
