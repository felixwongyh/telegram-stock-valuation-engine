# T87 Progress — Role B independent review of T86 (ShareFact fact-level binding)

## Status: complete — verdict ACCEPT WITH REQUIRED AMENDMENTS (R-1 dimensions not bound; R-2 partial obs matching; genuine SEC ShareFact producer absent). No material bypass / false-qualified / false-SOLVED.

## Verified
- Integrity: HEAD fd99f4f before/after; T76/T78/T80/T82/T84 hashes unchanged (40fd7df0/b1cdfa67/12da38e4/62991e6d/68fefd14/c7e0e5b6/b6ccc3c9/19730368/f205029a/0e27979e). T86 = share_count_evidence.py f4dd8038 (was T84 ead57f12) + test_t86_sharefact_binding.py 11ca604c + docs only. No unexpected source/test changes.
- T66 provenance: intact; T86 reuses verify_production_provenance unchanged (marker/status/independent/composition_digest/cik/accession/payload_sha256). M3 composition has no share-count obs; no real ingestion creates ShareFact.
- Canonical payload: value/unit/basis/scope/concept/cik/accession/period_start/period_end/availability/target_ticker/target_share_class/composition_digest. _canonical_number rejects bool/str/NaN/inf/-inf, collapses -0.0; JSON sort_keys+separators deterministic. GAP R-1: dimensions NOT in payload (digest unchanged by dimensions).
- Obs matching: concept+cik+accession+value only (R-2 partial), but ALWAYS False today (no share CanonicalMetric in M3) -> fail-closed anchor.
- Creation boundary: _mint_share_fact_provenance requires verify_production_provenance(upstream); fake upstream -> ValueError (verified). Security from upstream+content, not name.
- Transplantation: positive path NOT TESTABLE (no genuine capability mintable, no ShareFact producer wired to T66); negative paths fail closed (frozen ShareFact, replace/as_dict drop provenance, forged upstream ValueError).
- Fail-closed: fixture / source="SEC" / string-enum / fabricated / modified / serialized / no-obs-composition -> qualified=False (UNTRUSTED_PROVENANCE). Verified.
- Semantics unchanged (basis/caliber, weighted vs PIT, issuer vs class, cik, accession, cutoff, unit, value, target).
- Production: no SEC wiring; no /val/pipeline/router/report/dashboard qualification wiring; no signer; no M5. share_count_evidence imported only by tests.
- Regression: T86 focused 34; T82+T84+T86 81; full suite 772+2484+183+1673 = 5112 passed / 25 skipped / 0 failed (matches baseline; 0 regressions). Ruff clean on T86 files.

## Verdict
ACCEPT WITH REQUIRED AMENDMENTS. R-1 (bind `dimensions` in canonical payload), R-2 (full-dimension accepted-observation matching), and the genuine SEC ShareFact producer (missing link) must be closed before enabling the positive path. All reachable paths remain fail-closed; no material provenance bypass / false-qualified / false-SOLVED.
Production SEC integration NOT AUTHORIZED. Production readiness BLOCKED. M5 PROHIBITED. No source/test changes by Role B.
