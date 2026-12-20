# T131 — D4 Filing-Identity Authentication Correction

Role A. Correction task (not acceptance). Rule: **宁可少一只 SOLVED，也不能多一只错误的 SOLVED.**

## Integrity

- Branch `agent/t18-a03-m5-phase1a-fix2`; HEAD `fd99f4f` (unchanged).
- Before: verifier `4603f1de`, test `90f2e5fe`. D3 composer `0ffa3ab3`, D3 test `44b26416`,
  D2 adapter `d95c0d8f`, D1 bridge `06bf8b71`, Phase C producer `cc834614`, observation
  composer `4d6d5919`, context `b1cdfa67`, telegram `e4403721` — all **unchanged**.

## Changed files (only the two authorized)

- `analysis/share_mapping_verifier.py`: `4603f1de` → **`57638118`**.
- `tests/test_t129_d4_share_mapping_verifier.py`: `90f2e5fe` → **`5c87c45f`** (rewritten to
  the authenticated-chain API; existing protections retained and strengthened).
- No other source/test/config/CHANGELOG; no production caller of `verify_share_mapping`.

## API change (authenticated inputs required, no defaults)

`verify_share_mapping(mapping_decision, observation, target_share_basis, target_share_scope,
*, evidence, fact) -> ShareMappingVerification`

- `evidence` (D2 `ShareCountEvidence`) and `fact` (D1-bridged `ShareFact`) are **required**;
  `evidence=None → EVIDENCE_REQUIRED`, `fact=None → FACT_REQUIRED`, wrong type →
  `EVIDENCE_TYPE_INVALID`.
- `target_share_basis`/`target_share_scope` remain explicit (no `"ttm"` default).
- On success, `mapping` = the mapping re-derived from the **authenticated** observation; on
  refusal, `mapping=None`.

## Upstream trust checks reused (not duplicated, not weakened)

The verifier calls the accepted **D2 adapter** `share_evidence_to_observation(evidence, fact)`,
which itself:
- re-runs the **D1** `BridgedShareFactProvenance.verify` (read-side, full Phase C chain), and
- re-verifies the **Phase C** provenance digests against the live fact.
The resulting observation is the authenticated anchor. Failure → `EVIDENCE_NOT_AUTHENTICATED:<reasons>`.

## Identity binding (how each field is authenticated)

The supplied observation must equal the D2-authenticated observation on **every** identity
field (`_observation_mismatch`): `cik`, `accession_number`, `period_end`, `period_start`
(period type), `concept`, `unit`, `source_evidence_id`, `source_sha256`, `taxonomy`,
`dimensions`, `form`, `value`, `availability`. Any difference → `OBSERVATION_NOT_AUTHENTICATED:<field>`.
The authenticated observation's identity is also validated (`AUTHENTICATED_IDENTITY_INVALID:*`).
The supplied mapping must then equal the mapping re-derived (D3) from the authenticated
observation (full fingerprint + per-field source re-bind: concept/taxonomy/
`source_evidence_id`/`source_sha256`/target) → else `MAPPING_MISMATCH` / `SOURCE_*_MISMATCH`.

## T130 failures reproduced and fixed

| T130 case | Result |
|---|---|
| Change `accession_number` (keep source ids + mapping) | `OBSERVATION_NOT_AUTHENTICATED:accession_number` |
| Change `cik` | `OBSERVATION_NOT_AUTHENTICATED:cik` |
| Change `period_end` | `OBSERVATION_NOT_AUTHENTICATED:period_end` |
| Change period type (`period_start`) | `OBSERVATION_NOT_AUTHENTICATED:period_start` |
| Change concept / namespace (`taxonomy`) | `OBSERVATION_NOT_AUTHENTICATED:concept` / `:taxonomy` |
| Change `source_evidence_id` / `source_sha256` on observation | `OBSERVATION_NOT_AUTHENTICATED:source_evidence_id` / `:source_sha256` |
| Fabricated observation + matching fabricated mapping | refused (`OBSERVATION_NOT_AUTHENTICATED:*`) |
| Cross-source substitution (different filing observation) | refused (`OBSERVATION_NOT_AUTHENTICATED:*`) |
| Substituted/tampered fact | `EVIDENCE_NOT_AUTHENTICATED:*` |

All refusals return `ok=False`, `mapping=None`, and the relabel test asserts the refusal is
caused by the **identity** field (`OBSERVATION_NOT_AUTHENTICATED:<exact field>`), not an
unrelated invalid field.

## Existing D4 protections retained

Manual `accepted=True` (non-EXACT) → `MAPPING_MISMATCH`; wrong target → `MAPPING_MISMATCH`;
period-end-for-weighted → `OBSERVATION_NOT_MAPPABLE:BASIS_MISMATCH` (basic↔diluted likewise
enforced by the unchanged D3 `_BASIS_TO_CALIBER` and inherited via re-derivation); issued
concept cannot be smuggled (`OBSERVATION_NOT_AUTHENTICATED:concept`; D3 rejects issued);
unit/dimensions/availability mismatches → `OBSERVATION_NOT_AUTHENTICATED:<field>`;
`accepted=False` → `MAPPING_NOT_ACCEPTED`.

## Mutation

- Neuter `_observation_mismatch` → a relabeled observation is accepted (baseline refuses) —
  proves the identity-authentication comparison is load-bearing.

## Results

- T131 D4: **36 passed**. D4+D3+D1+D2+Phase C+T93+T66: **299 passed**. Qualification: **214 passed**.
- Full suite (partitioned): top-level **3606 / 21**, stress **183 / 1** (165 + 18),
  audit **1673 / 3** → **5462 passed / 25 skipped / 0 failed** (baseline 5454 + 8).
- Ruff `E4,E7,E9,F`: **All checks passed.**

## Remaining limitations

- Not wired into Qualification / Router / Telegram / Dashboard / production SOLVED (by design).
- Combined PIT is standalone helpers only (production integration not authorized).
- Revenue/FCF production Evidence **ABSENT** — `bridge_sec_evidence` has **no production
  caller** (verified). D4 does not change this.

## Final status

- **T131 correction: COMPLETE**
- Authenticated upstream evidence required: **PASS**
- Phase C provenance re-verification: **PASS**
- D1 bridge verification: **PASS**
- D2 adapter re-verification: **PASS**
- CIK binding: **PASS**
- Accession binding: **PASS**
- Reporting period and period type binding: **PASS**
- Fabricated observation rejection: **PASS**
- Cross-source substitution rejection: **PASS**
- Existing D4 protections retained: **PASS**
- Standalone PIT helpers retained: **PASS**
- Production PIT integration: **NOT IMPLEMENTED**
- Revenue/FCF production Evidence: **ABSENT**
- Qualification/Router/Telegram/Dashboard wiring: **NOT AUTHORIZED**
- Production SOLVED: **NOT AUTHORIZED**
- M5: **PROHIBITED**

Next step: **Role B independent re-audit** of D4. This is a correction task; D4 is not
declared finally accepted here.
