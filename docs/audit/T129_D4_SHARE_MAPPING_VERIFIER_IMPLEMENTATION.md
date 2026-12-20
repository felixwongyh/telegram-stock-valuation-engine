# T129 — D4 Share Mapping Read-Side Verification (Implementation)

Role A. Owner-authorized D4. Isolated, fail-closed verifier; no production wiring.
Rule: **宁可少一只 SOLVED，也不能多一只错误的 SOLVED.**

## Integrity

- Branch `agent/t18-a03-m5-phase1a-fix2`; HEAD `fd99f4f` (unchanged).
- D3 (final): composer `0ffa3ab3`, test `44b26416` — **unchanged** (no D3 defect found).
- Protected (unchanged): bridge `06bf8b71`, `share_count_evidence` `b69e123e`, D2 adapter
  `d95c0d8f`, producer `cc834614`, `share_observation_composer` `4d6d5919`,
  `evidence_context_builder` `b1cdfa67`, telegram `e4403721`.

## Changed files (only two new)

- `analysis/share_mapping_verifier.py` — **new** (`4603f1de`).
- `tests/test_t129_d4_share_mapping_verifier.py` — **new** (`90f2e5fe`).
- No other source/test/config/CHANGELOG changed; no production caller of
  `verify_share_mapping`.

## Verification API

`verify_share_mapping(mapping_decision, observation, target_share_basis, target_share_scope)
-> ShareMappingVerification(ok, mapping, share_metric, basis, scope, reasons)`

- Explicit `target_share_basis`/`target_share_scope` required (no `"ttm"` default).
- On success, `mapping` = the **re-derived** expected mapping (a `MappingDecision`); on
  refusal, `mapping` is `None`.
- Refusal reasons (machine-readable): `OBSERVATION_INVALID[:CODE]`, `PROVENANCE_INVALID`,
  `BASIS_REQUIRED`, `SCOPE_REQUIRED`, `ISSUED_SHARES_REJECTED`, `MAPPING_NOT_REAL_TYPE`,
  `MAPPING_NOT_ACCEPTED`, `SOURCE_IDENTITY_INVALID[:CODES]`,
  `OBSERVATION_NOT_MAPPABLE:<reasons>`, `MAPPING_MISMATCH`, `SOURCE_CONCEPT_MISMATCH`,
  `SOURCE_TAXONOMY_MISMATCH`, `SOURCE_EVIDENCE_ID_MISMATCH`, `SOURCE_SHA256_MISMATCH`,
  `TARGET_MISMATCH`, `AVAILABILITY_INVALID`.

## Original-observation re-binding (independently checked)

The verifier does **not** trust the supplied mapping's type, `accepted`, labels, or stated
origin. It **re-derives** the expected mapping from the original observation via the accepted
D3 composer, then requires:

- Full structural equality — `mapping.fingerprint() == expected.fingerprint()` (source
  identity + target + rule + field_status + status).
- Per-field source re-bind to the observation's `SecProvenance`: concept local name,
  taxonomy, `source_evidence_id`, `source_sha256`; and `target_qname` local == concept.
- Observation identity: `cik` (digits), `accession_number`, `concept`, `period_end` (date),
  `unit`, `source_evidence_id`, `source_sha256` (64-hex).
- Observation availability: tz-aware if present (never rewritten).
- Issued-share concept rejected before any re-derivation.
- Basis/scope/concept/metric/period/caliber/scope consistency enforced via the D3
  re-derivation (no fallback between bases).

**Boundary:** `ConceptIdentity` carries concept/namespace/taxonomy/version +
`source_evidence_id`/`source_sha256` only. Accession/CIK/period/unit/dimensions live on the
observation's `SecProvenance` (the trust anchor). A mapping from another accession/CIK/period
carries different source ids → refused. No SEC provenance is minted; a structural mapping is
never promoted to a trusted capability.

## Combined PIT policy (standalone)

- `combined_effective_availability(*availabilities)` → latest (max) of tz-aware timestamps;
  preserves each input exactly; refuses missing (non-datetime) or naive inputs.
- `is_combined_available(cutoff, *availabilities)` → cutoff ≥ effective (all tz-aware).
- Never rewrites a share 00:00 timestamp to 04:00; never backdates. Production integration
  into the combined valuation path is **not authorized** (not wired) — helpers only.

## Results

- D4: **28 passed** (positive + 19 adversarial + PIT).
- D3+D1+D2+Phase C+T93+T66: **291 passed**.
- Qualification: **214 passed**.
- Full suite (partitioned): top-level **3598 / 21**, stress **183 / 1** (165 + 18),
  audit **1673 / 3** → **5454 passed / 25 skipped / 0 failed** (baseline 5426 + 28).
- Ruff `E4,E7,E9,F` on both files: **All checks passed.**

## Adversarial / mutation coverage (all rejected)

Genuine D3 mapping accepted; manual `accepted=True` (non-EXACT) rejected; mapping from another
observation / different accession / different CIK / different `source_evidence_id` / different
`source_sha256` / different target metric / different concept / period-end-for-weighted /
basic-for-diluted / diluted-for-basic / issued-shares-for-outstanding / different unit /
different scope / naive availability / missing basis / missing scope / `accepted=False` /
invalid observation identity / non-`MappingDecision` — all refused at the intended boundary.
PIT: 00:00 + 04:00 → effective 04:00; cutoff < 04:00 refused; cutoff ≥ 04:00 available;
inputs preserved; missing/naive refused.

## Remaining limitations

- D4 is **not wired** into Qualification / Router / Telegram / Dashboard / production SOLVED
  (by design; not authorized).
- Combined PIT is standalone helpers only; integration into the live combined valuation path
  is not authorized.
- Financial Revenue/FCF production Evidence remains **ABSENT** — `bridge_sec_evidence`
  (`analysis/sec_evidence_bridge.py:150`) has **no production caller** (verified); a positive
  qualification remains impossible. D4 does not change this.

## Recommended next Role B audit

Independently verify: re-derivation equality, per-field source re-bind, issued-share
rejection, explicit basis/scope, the PIT helpers, no provenance minting, no wiring, and that
D3/D1/D2/Phase C are unchanged. Then decide on D5+ and any separately-authorized integration.

## Final status

- **D4 implementation: COMPLETE.**
- **Original-observation re-binding: PASS.**
- **Manual MappingDecision rejection: PASS.**
- **Issued-share rejection: PASS.**
- **Explicit target_share_basis: PASS.**
- **Combined PIT policy: COMPLETE** (standalone helpers + tests; production integration NOT
  AUTHORIZED).
- D1/D2/Phase C: **unchanged.**
- Revenue/FCF production Evidence: **ABSENT** (`bridge_sec_evidence` has no production caller).
- Qualification / Router / Telegram / Dashboard wiring: **NOT AUTHORIZED.**
- Production SOLVED: **NOT AUTHORIZED.**
- M5: **PROHIBITED.**
