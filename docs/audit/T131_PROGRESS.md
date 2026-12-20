# T131 Progress — D4 identity authentication correction

## Status
**T131 correction: COMPLETE.** Authenticated upstream evidence required; T130 failures fixed.

## Changed files (2 authorized)
- `analysis/share_mapping_verifier.py`: `4603f1de` → `57638118`.
- `tests/test_t129_d4_share_mapping_verifier.py`: `90f2e5fe` → `5c87c45f` (rewritten to the
  authenticated-chain API; existing protections retained/strengthened).

## Fix
- API now requires `evidence` (D2 `ShareCountEvidence`) + `fact` (D1-bridged `ShareFact`).
- Verifier re-runs the accepted D2 adapter (`share_evidence_to_observation`) → authenticated
  observation (re-runs D1 `BridgedShareFactProvenance.verify` + Phase C chain).
- The supplied observation must equal the authenticated one on **all** identity fields
  (`cik`/`accession_number`/`period_end`/`period_start`/`concept`/`unit`/`source_evidence_id`/
  `source_sha256`/`taxonomy`/`dimensions`/`form`/`value`/`availability`); any diff →
  `OBSERVATION_NOT_AUTHENTICATED:<field>`.
- Mapping must equal the mapping re-derived from the authenticated observation (fingerprint +
  per-field source re-bind).
- T130 relabeling (accession/cik/period/period-type/concept/taxonomy/source-id/source-sha),
  fabricated observation, cross-source substitution, and tampered fact are all refused.
- PIT helpers unchanged.

## Verification
- T131 D4: 36 passed. D4+D3+D1+D2+Phase C+T93+T66: 299 passed. Qualification: 214 passed.
- Full suite: top-level 3606/21, stress 183/1, audit 1673/3 → **5462 passed / 25 skipped / 0 failed**.
- Ruff E4,E7,E9,F: All checks passed.
- D3 (`0ffa3ab3`/`44b26416`) + protected unchanged; no production caller of `verify_share_mapping`;
  `bridge_sec_evidence` has no production caller (Revenue/FCF Evidence ABSENT).

## Status line
T131: COMPLETE · authenticated upstream evidence: PASS · Phase C/D1/D2 re-verification: PASS ·
CIK/accession/period/period-type binding: PASS · fabricated + cross-source rejection: PASS ·
existing D4 protections retained: PASS · standalone PIT retained: PASS · production PIT
integration: NOT IMPLEMENTED · Revenue/FCF Evidence: ABSENT · Qualification/Router/Telegram/
Dashboard: NOT AUTHORIZED · Production SOLVED: NOT AUTHORIZED · M5: PROHIBITED · HEAD fd99f4f.

Next: Role B independent re-audit. D4 not declared finally accepted.
