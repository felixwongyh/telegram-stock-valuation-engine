# T132 Progress — Role B independent adversarial re-audit of T131 D4 authenticated-chain correction

## Status: complete — verdict ACCEPT; D4 final acceptance GRANTED. T130 false-trust paths CLOSED. Verifier now requires D2 ShareCountEvidence + D1 ShareFact (mandatory kw-only), re-runs D2 adapter (D1+Phase C re-verify), compares supplied vs authenticated observation on all fields (_observation_mismatch), re-derives mapping from AUTHENTICATED observation. Production BLOCKED (no wiring).

## Verified
- Integrity: HEAD fd99f4f; verifier 57638118, test 5c87c45f; protected prior intact (composer 0ffa3ab3, D3 test 44b26416, adapter d95c0d8f, bridge 06bf8b71, producer cc834614, obs-composer 4d6d5919). No destructive git; no commit/push.
- API: evidence/fact mandatory kw-only; EVIDENCE_REQUIRED/FACT_REQUIRED/EVIDENCE_TYPE_INVALID/BASIS_REQUIRED/SCOPE_REQUIRED. __all__ only authenticated verify_share_mapping. No production caller.
- T130 regressions CLOSED: change accession/cik/period_end/source_evidence_id/source_sha256/naive-availability -> OBSERVATION_NOT_AUTHENTICATED:<field>. Fabricated obs+matching mapping+genuine ev/fact -> OBSERVATION_NOT_AUTHENTICATED:cik. Cross-source (fact alt accession)+evA -> PROVENANCE_UNTRUSTED. Mutated fact_digest -> EVIDENCE_NOT_AUTHENTICATED:PROVENANCE_UNTRUSTED.
- Mapping: manual mismatch/wrong target -> MAPPING_MISMATCH; issued -> ISSUED_SHARES_REJECTED (also D3 composer); success returns re-derived exp.
- Mutations: skip accession/cik/period_end in _observation_mismatch -> corresponding relabel VERIFIED (A1/A2/A3 tests fail) => checks load-bearing.
- PIT helpers retained (max, preserved, 03:59 False/04:00 True, naive/None refused); production PIT NOT IMPLEMENTED.
- Tests: focused 232; full 772+2834+183+1673 = 5462 passed / 25 skipped / 0 failed; ruff clean.

## Final status
Repository integrity PASS; API authenticated-input PASS; no structural-only bypass PASS; D2 re-verification PASS; D1 bridge PASS; Phase C PASS; evidence/fact anti-fabrication PASS; CIK PASS; accession PASS; period/period-type PASS; source SHA256 PASS; complete observation comparison PASS; authenticated obs for D3 PASS; mapping fingerprint/re-derivation PASS; issued-share PASS; cross-source PASS; standalone PIT PASS; production PIT NOT IMPLEMENTED; D1/D2/Phase C unchanged YES; Revenue/FCF production Evidence ABSENT; Qualification/Router/Telegram/Dashboard NOT AUTHORIZED; Production SOLVED NOT AUTHORIZED; M5 PROHIBITED; D4 final acceptance GRANTED (standalone; not production-wired). No source/test/config/CHANGELOG changes by Role B. Recommended next: owner decision on D5/D6 and the separate Financial Evidence production-wiring blocker.
