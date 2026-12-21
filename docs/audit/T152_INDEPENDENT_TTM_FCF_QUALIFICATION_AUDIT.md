# T152 — Role B Independent Security Audit: T151 TTM FCF Qualification API

**Role:** Independent adversarial reviewer (Role B). Read-only. No source/test/doc changes.
**Governing rule:** It is better to refuse a valid valuation than to emit an incorrect SOLVED valuation.

---

## 1. Repository integrity
- Branch `agent/t18-a03-m5-phase1a-fix2`; **HEAD `fd99f4f`** (unchanged before/after).
- Hashes: `analysis/valuation_qualification.py` **`5613faa6…`** (T151 added `qualify_ttm_fcf_evidence`); `tests/test_valuation_qualification.py` **`ba932b07…`**; `analysis/fcf_evidence_bundle.py` `cf50fa75…` (unchanged); `tests/test_t149_fcf_evidence_bundle.py` `1d1e559c…` (unchanged).
- Worktree carries the accumulated T-series `M` baseline (incl. `valuation_qualification.py` = the T151 change). No source/test/doc modified by this audit; no commit/push.

## 2. Overall verdict: **REJECT**
A **CRITICAL** false-accept exists: the NWC is reconstructed from the caller-supplied `NWCResult.included_concepts` role declarations, not from a fixed allowlist + deterministic role classification. A caller can flip a component's role or omit a component (keeping `delta_nwc` and `free_cash_flow` internally consistent) and still receive `QUALIFIED`. This directly violates the task's key requirement ("A descriptor inside NWCResult must not independently establish the semantic role of a raw fact").

## 3. Findings (severity-ranked)

### CRITICAL — A. NWC role substitution / omission
- **File/fn:** `analysis/valuation_qualification.py::_ttm_reconstruct_nwc` (L613-627), called from `qualify_ttm_fcf_evidence` (L720-729).
- **Code path:** `total += v if role == "asset" else -v` for each `(concept, role)` in `bundle.nwc.result.included_concepts`. The concept set, the asset/liability role, and inclusion/omission all come from the caller-supplied `NWCResult`. There is **no fixed concept allowlist** and **no deterministic role classification**; the role only chooses the sign.
- **Demonstrated false-accept** (independently reproduced via the test helpers):
  - Baseline → `qualified`, value 74.0.
  - **A1 AP role flipped `liability`→`asset`** (delta 20 / fcf 64 supplied consistently) → **`qualified`, value 64.0**.
  - **A3 AP omitted from `included_concepts`** (delta 15 / fcf 69) → **`qualified`, value 69.0**.
  - (Adding an unsupported concept such as cash as an "asset" is the same shape.)
- **Root cause:** `build_fcf_evidence_bundle` (`_validate_snapshot`) validates NWC observation period/cik/unit/availability but **not** the `included_concepts` roles; `qualify_ttm_fcf_evidence` then trusts them. The `delta_nwc` reconciliation (L728) and `FCF_MISMATCH` (L737) are satisfied because the caller adjusts both derived objects to match the manipulated NWC.
- **Minimal required amendment:** `_ttm_reconstruct_nwc` must use a **module-level fixed concept→role map** (e.g., AR/Inventory/… = asset; AP/DeferredRevenue/… = liability) and reject any concept outside it and any role that disagrees with the map (`NWC_CONCEPT_UNSUPPORTED` / `NWC_ROLE_MISMATCH`). The delta must be recomputed from that fixed map, not from `NWCResult.included_concepts`.

### HIGH — B. NWC meaning not independently validated; weaker component lineage re-check
- **File/fn:** `_ttm_reconstruct_nwc` (NWC) and `_ttm_component_total` (L589-607).
- `_ttm_component_total` recomputes Q1=cur, Q2/Q3/Q4=cur−prior from raws, but — unlike T150C `_validate_component` — it does **not** check raw `period_start`, duration, `required_ends`/`UNRELATED_SOURCE`, or FY identity. A caller that constructs `FCFEvidenceBundle` directly (bypassing `build_fcf_evidence_bundle`) gets only this weaker check. The NWC branch has no concept/role check at all (Area A).
- **Not a demonstrated wrong-value accept** when the genuine builder is used (T150C runs at bundle construction), but a **coverage/defence-in-depth gap** for caller-constructed bundles.
- **Minimal amendment:** require `bundle` provenance from `build_fcf_evidence_bundle` (e.g., a builder-issued marker) or re-run the T150C lineage checks inside `qualify_ttm_fcf_evidence`.

### MEDIUM — C. Caller-supplied `mappings`
- **File/fn:** `qualify_ttm_fcf_evidence` L651-665 (`mapping_decision=mappings.get(_ttm_local(o.provenance.concept))`).
- The per-concept `MappingDecision` is a **caller input**; `qualify_fact` validates its status but cannot know whether the mapping was independently produced. Documented upstream trust assumption: production use requires an independently verified mapping source (the M3 composer), not caller-supplied mappings.
- **No demonstrated false-accept** (the mapping must still be `EXACT`/valid), but the trust boundary is caller-controlled.

### MEDIUM — E. Provenance is structural only
- `qualify_fact` (docstring L33) **does not fetch SEC data** and does **not** rehash the filing; it validates the supplied `FilingFactObservation` structurally (concept/cik/unit/period/accession/sha256 format, availability vs cutoff). It mints **no** `ProvenanceAttestation` and cannot produce a SOLVED valuation. Caller-supplied observations + source records can be co-manipulated; authenticity requires the (unwired) D1/Phase C ingestion chain.

### LOW — F. Tax / CapEx / numeric guards: sound
- Pretax>0 (`PRETAX_NON_POSITIVE`), tax≥0 (`TAX_BENEFIT_UNSUPPORTED`), rate∈[0,1] (`TAX_RATE_OUT_OF_RANGE`), no default/statutory rate, no clamp/abs. CapEx allowlist (`_TTM_CAPEX_CONCEPTS`), negative CapEx refused, unsourced zero refused. Per-raw `issues()` rejects `bool`, `NaN`, `±inf` (`data/filing_facts.py` L1049-1068). No gap found.

## 4. Test evidence & coverage gaps
- T151 focused tests: **14 passed** — `test_valid_ttm_qualified`, `test_pretax_non_positive_refused`, `test_negative_tax_refused`, `test_tax_rate_out_of_range_refused`, `test_capex_concept_unsupported_refused`, `test_negative_capex_refused`, `test_nwc_delta_mismatch_refused`, `test_nwc_missing_component_refused`, …
- **Not covered (critical):** NWC role substitution (flip asset↔liability), component omission with consistent delta, unsupported concept injected via `included_concepts`. `test_nwc_delta_mismatch_refused` only exercises a mismatched delta, not a role-consistent manipulation.
- Also not explicitly covered: caller-modified `included_concepts`, wrong raw period_start (vs T150C), duplicate/unrelated raw (only at bundle layer), caller-constructed bundle bypassing the builder, co-supplied fake observation/source-record.

## 5. Regression
Full suite: `[a-m]` 772/19 + `[n-z]` 3022/2 → **3794 passed / 21 skipped / 0 failed**. Ruff `E4,E7,E9,F` clean on both T151 files.

## 6. Production-readiness
**Not production-ready.** A `QUALIFIED` FCF input is not a SOLVED valuation. Absent: production SEC ingestion wiring, an independently demonstrated SEC authenticity chain, a production signing key, and valuation/Telegram/dashboard consumption. The fail-closed principle is currently violated at Area A (a manipulated NWC can be QUALIFIED).

## 7. Minimal next-step recommendation
1. (CRITICAL) Replace `_ttm_reconstruct_nwc` role logic with a fixed concept→role allowlist + reject unsupported/mismatched concepts/roles; recompute delta from the fixed map. Add the role-substitution/omission tests.
2. (HIGH) Require builder-issued bundle provenance (or re-run T150C lineage) inside `qualify_ttm_fcf_evidence`.
3. (MEDIUM) Document the `mappings` upstream trust requirement; do not treat caller-supplied mappings as independently verified.

No source/test/doc changes; no qualification API modified; no trust/attestation minted; no production ingestion; T151 documents untouched.

**Report SHA256:** `485c3de2e606ef0293305ab368f8d2cfa9e05a495ea22e622f3e5a6caee988d6`
