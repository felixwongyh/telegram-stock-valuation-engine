# T137 — Share Count Evidence Adapter (pure, fail-closed)

Role A. Pure, isolated, independently testable. **No production integration.**

## Integrity
- Branch `agent/t18-a03-m5-phase1a-fix2`; HEAD `fd99f4f` before **and** after (unchanged).
- Protected baseline unchanged: D1 `06bf8b71`, D2 `d95c0d8f`, D3 `0ffa3ab3`, D4 `57638118`,
  `share_count_evidence` `b69e123e`, `share_observation_composer` `4d6d5919`, PIT gate `003eb0d4`.
- Files added (only two): `analysis/qualification_share_input.py` (`279614f0`),
  `tests/test_t137_qualification_share_input.py` (`50e0702e`). No existing file modified.

## Adapter contract
`assemble_shares_outstanding(evidence, fact, *, target_share_basis, target_share_scope, target_cik)
-> SharesOutstandingInputResult(ok, observations, mappings, basis, scope, reasons)`
- Input: D2 `ShareCountEvidence` + D1-bridged `ShareFact` + **explicit** `target_share_basis`
  (`ShareBasis`), `target_share_scope` (`ShareScope`), `target_cik` (no defaults).
- Output (success): `observations["shares_outstanding"]` = the D2 `FilingFactObservation`;
  `mappings["shares_outstanding"]` = the D4-verified `MappingDecision`.
- Reuses D2 (`share_evidence_to_observation`), D3 (`compose_share_mapping`), D4
  (`verify_share_mapping`) — **no** duplicated business logic, **no** new provenance.
- On refusal: `ok=False`, `observations={}`, `mappings={}` (never fabricates shares).

## Share basis enforcement
- Evidence basis must **exactly** equal `target_share_basis` (else `BASIS_MISMATCH`) — no silent
  annual/quarterly/TTM conversion, no "ttm" assumption.
- Concept must match the basis (`_BASIS_CONCEPTS`): diluted →
  `WeightedAverageNumberOfDilutedSharesOutstanding`; basic → `...Basic`; period-end →
  `Entity/CommonStockSharesOutstanding` (issued shares excluded) — else `UNSUPPORTED_CONCEPT`.
- Unit must be a share unit (`shares`/`share`) — else `UNIT_INCOMPATIBLE`.

## Provenance enforcement
- Observation comes only from the D2 adapter (which re-verifies the D1 bridged provenance + Phase C
  chain); the mapping is re-derived by D3 and independently re-verified by D4 (fingerprint + source
  re-bind against the authenticated evidence+fact). CIK must equal `target_cik` (`CIK_MISMATCH`);
  accession/provenance mismatches fail at D2/D4 (`OBSERVATION_UNAVAILABLE`/`VERIFICATION_FAILED`).
- **No trust created:** the returned observation carries exactly the D2 producer provenance; the
  returned mapping equals the D3 genuine mapping (D4-verified).

## Scope compliance
The adapter does **not** call `ingest_sec_evidence`, `build_qualification_context`, `sign_context`,
mint a `ProvenanceAttestation`, create keys, or produce SOLVED; it is not wired into
Telegram/dashboard; it does not modify D1–D4, SEC evidence modules, or the PIT gate. (The only
occurrences of those names are in the module docstring stating it does not call them.)

## Tests
`tests/test_t137_qualification_share_input.py` — **13 passed**: valid period-end assembly; no-false-
trust (producer provenance + mapping fingerprint); missing observation; CIK mismatch; unit
incompatible; basis mismatch (period-end vs diluted); accession mismatch; invalid provenance;
conflicting evidence; missing basis/scope/cik; no shares fabricated on failure.
Fixtures are the isolated D1→D2 genuine chain (`_bridged`/`_evidence`); test-only evidence does not
become production-trusted (the adapter returns only what D2/D4 produce).

## Regression / quality
- T137 + D1–D4 + provenance/mapping: **280 passed**.
- Full suite (partitioned): top-level **3644 / 21**, stress **183 / 1**, audit **1673 / 3** →
  **5500 passed / 25 skipped / 0 failed**.
- Ruff `E4,E7,E9,F`: **All checks passed**.

## Distinction
- **Test-only adapter success:** demonstrated (13 tests, genuine D1–D4 fixtures).
- **Production qualification readiness:** **NOT** claimed. Remaining blockers (unchanged): combined
  financial+share context assembly, `sign_context` caller, production signing key (ops), TTM
  alignment/quarterly composition. Production SOLVED remains NOT AUTHORIZED.

## Remaining blockers (from T136)
M1 combined-context assembly; M2 `sign_context` caller; M3 production key (ops); M5 TTM alignment.
(M4 share wiring — this adapter supplies the `shares_outstanding` observation+mapping piece.)

## Recommended next task (T138)
**TTM period-alignment check** — a narrow, pure, fail-closed function that verifies
`data.ttm.period_end` binds to the SEC evidence periods (and refuses otherwise), independently
testable, no wiring/signing/SOLVED. It is the remaining financial-evidence prerequisite the
combined-context + signing caller will consume.

No commit/push/merge/PR/deploy.
