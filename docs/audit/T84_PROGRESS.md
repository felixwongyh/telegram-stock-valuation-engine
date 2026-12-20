# T84 Progress — Minimal T82 Amendments (R1–R3)

## Completed
- Baseline `fd99f4f`; T76/T78/T80/T82 preserved (T76/T78/T80 hashes unchanged).
- **R1 — `verified_identifier` hardening (PASS):** independently re-validates status
  + normalized/consistent ticker + present-and-valid CIK + present share class;
  direct `SecurityIdentity(VERIFIED, …cik=None/class=None)` → `None`; frozen mutation
  rejected. 9 tests.
- **R2 — MarketData identity mutability (PASS):** read-only-property route
  **rejected** (broke 314 tests via the T72 contract assigning
  `market.security_identifier`). Retained the mutable attribute and **proved** the
  boundary: assignment never creates a VERIFIED identity; a mismatched identifier is
  rejected by `_security_identity_issue`; a non-ticker identifier is unverifiable;
  fields excluded from the valuation-input fingerprint. 5 tests.
- **R3 — SEC provenance binding (PASS, fail closed):** `ShareFact.provenance`
  (opaque, excluded from `as_dict`/eq); `_trusted_provenance` reuses the T66
  `_EvidenceProvenance`/`verify_production_provenance` boundary; the builder runs all
  semantic checks then refuses `UNTRUSTED_PROVENANCE` for every caller-supplied fact.
  8 tests.
- Mutation 4/4 caught (CIK, share class, provenance gate, VERIFIED status gate);
  restored, hashes verified.

## Regression (vs T82 5056)
- Top-level **3222 / 21** (+22); stress **165/1 + 18**; audit **1673/3**.
- **Total 5078 passed / 25 skipped / 0 failed.**
- Ruff on touched files: **All checks passed.**

## Integrity
- HEAD `fd99f4f`; T76/T78/T80 hashes **OK**; no commit/push.
- No production wiring (`security_identity`/`share_count_evidence` not imported by
  models/telegram_bot/reporting); no `/val`, pipeline, router, ingestion, signer,
  report, dashboard, or M5 change. Developer `.cache` untouched.

## Final status
- R1 identity validation: **PASS** · R2 MarketData identity mutability: **PASS** ·
  R3 SEC provenance binding: **PASS** · Production SEC integration:
  **NOT AUTHORIZED** · Live qualification wiring: **NOT AUTHORIZED** · Production
  readiness: **BLOCKED** · M5: **PROHIBITED**.

## Remaining limitation
Trusted **live** SEC provenance cannot be established without production
integration; the share-count builder therefore fails closed for all caller-supplied
facts (the `qualified=True` branch is reachable only once the ingestion path mints a
genuine capability bound to the fact).
