# T147 — FCF-to-Qualification Adapter Contract Audit (read-only)

Role A. Read-only. **No source/test changes.** Verdict: **READY WITH REQUIRED UPSTREAM AMENDMENTS.**

## 1. Integrity
- Branch `agent/t18-a03-m5-phase1a-fix2`; HEAD `fd99f4f` (unchanged).
- Unchanged: `fcf_composer` `82a2c51a` / test `cc873c58`, `valuation_qualification` `598730d4`,
  `data/filing_facts` `b847cdd2`, `sec_evidence_ingestion` `c20f994c`, T139 `375cf515`,
  T140 `70865b50`, T142/T143 `2a36c253`. Only two docs added; no worktree change disturbed.

## 2. Real qualification API (actual source)
- `analysis/valuation_qualification.py`:
  - `class QualificationStatus(str, Enum)` (L56), `class InputQualification` (L86).
  - `qualify_fact(*, input_name, observation, cutoff, mapping_decision, policy) -> InputQualification` (L202).
  - `qualify_derived_fcf(*, input_name="free_cash_flow", components: Dict[str, Any], cutoffs: Dict[str,
    Any], mappings: Dict[str, Any], policy=...) -> InputQualification` (L399) — requires a dict of
    **raw `FilingFactObservation`s** (one per source field), each qualified via `qualify_fact`; one
    rejected source poisons the metric; lineage is the union of qualified sources.
- `analysis/evidence_context_builder.py`: `class ProvenanceAttestation` (L205),
  `build_qualification_context(...)` (L1644).
- `analysis/production_signer.py`: `sign_context(context)` (L175).
- `data/filing_facts.py`: `FilingFactObservation` (provenance, value, availability) — created by
  `extract_facts` (the real SEC parser); it is the trust-bearing unit.

## 3. T144 FCFResult vs qualification requirements
`FCFResult` **retains**: `ebit, tax_expense, pretax_income, tax_rate, nopat, depreciation_amortization,
capital_expenditure, current_operating_nwc, previous_operating_nwc, delta_nwc, free_cash_flow, cik,
period_start, period_end, currency, unit, source_accessions` (a **union**), `availability` (the
**latest**), `formula, derived, derived_inputs, reasons`.
**Missing for qualification:** the **per-component `FilingFactObservation`s** (the raw source facts),
the **per-component concept**, the **per-component source hash/accession** (only the union survives),
and the **NWC component provenance**. A **union of accessions is not proof** of each component's
provenance; the aggregate values cannot be re-expanded into their source facts.
→ A narrow adapter **cannot** call `qualify_derived_fcf` from the `FCFResult` alone.

## 4. Trust boundary
- `FilingFactObservation` is created only by the real SEC parser (`extract_facts`); `qualify_fact`
  validates its **provenance fields** but does **not** re-fetch/re-hash the SEC document, so it trusts
  the observation as delivered.
- The adapter **must not** mint observations/attestations/source hashes/accessions, and must not let a
  caller supply a fake observation + matching fake source record. Therefore the adapter may only
  consume facts produced by the genuine ingestion path; it is **not** a new trust authority.

## 5. Minimum safe adapter design
- Inputs: the `FCFResult` (value + period + union lineage for cross-check), the **raw
  `FilingFactObservation`s** per material component (EBIT, D&A, income tax, pretax, CapEx) and the
  **NWC snapshot facts**, plus the per-field `cutoffs` and `mappings`.
- Output: the existing `InputQualification` from `qualify_derived_fcf` (no new type).
- Calls: `qualify_derived_fcf(components=<raw facts>, cutoffs=…, mappings=…)`; cross-checks that the
  raw facts' CIK/period/accession are consistent with the `FCFResult`/TTM aggregates; refuses if the
  `FCFResult.ok` is False or lineage does not reconcile.
- Preserves lineage; enforces TTM period + availability ≤ as_of; carries NWC snapshot lineage; failures
  are represented as `InputQualification` rejections (machine-readable reason codes).
- Qualification-layer checks (per-fact qualification, mixed-cutoff rejection, attestation) remain owned
  by the existing layer — not re-implemented.

## 6. Production integration status
- **Implemented & tested (isolated):** T139, T140, T142/T143, T144/T146, T137, D1–D4, PIT gate.
- **Implemented but unwired:** SEC ingestion → T139/T140; T142 ΔNWC; T144 FCF → `qualify_derived_fcf`;
  combined context builder.
- **Missing:** production quarterly SEC ingestion path (T138: ingestion selection annual-only); the
  T139/T140 pipeline does **not** expose the raw `FilingFactObservation`s the adapter needs.
- **Blocked:** production signing key (`UNAVAILABLE_NO_KEY`, ops); genuine production SEC evidence.

## 7. Required upstream amendments (minimum)
1. Expose the **raw `FilingFactObservation`s** (quarterly facts + NWC snapshots) from the T139/T140
   path to the adapter (small additive change), **or** have the adapter receive them directly from the
   genuine ingestion path — the adapter must not fabricate them.
2. Optionally retain **per-component concept + accessions** on `FCFResult` for cross-check (small
   additive amendment); not strictly required if (1) supplies the raw facts.
3. Production blocker (separate): wire quarterly SEC ingestion and the production signer.

## 8. Final verification
- Only `docs/audit/T147_FCF_QUALIFICATION_ADAPTER_AUDIT.md` and `docs/audit/T147_PROGRESS.md` added;
  no source/test modified; protected hashes, branch and HEAD unchanged; no worktree change disturbed;
  no commit/push/merge/PR/deploy. No tests run (read-only).

No commit/push/merge/PR/deploy.
