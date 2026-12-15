# T53 Progress

## Classification (all 34 = Category C, stale tests after T37 R-3 split)
- Production never emits DATA_QUALITY_ERROR / DATA_INCONSISTENT (grep confirmed).
- T37 R-3 split: DATA_QUALITY_ERROR -> NON_FINITE_PROJECTION(numerical)/EVIDENCE_MISMATCH; DATA_INCONSISTENT -> FCF_RECONCILIATION_UNCERTAINTY / NEGATIVE_BASE_FCF_CAPEX_CYCLE / HISTORICAL_INPUT_UNVERIFIED.
- Newer T37/T39/T41 tests assert split statuses and PASS (300 controls).
- 22 non-stress + 11 stress(t02:7,t06:1,t05:2,t11:1) + t10(baseline copy runs t02/t05/t06)=34.
- Behaviour unchanged (all refusals, no SOLVED); only labels changed.
- Remediation: update stale tests to assert the exact new statuses (no weakening).

## Remediation done
- 9 test files updated (45/21): DATA_QUALITY_ERROR->NON_FINITE_PROJECTION; DATA_INCONSISTENT->NEGATIVE_BASE_FCF/FCF_RECONCILIATION_UNCERTAINTY/HISTORICAL_INPUT_UNVERIFIED; t11 accepts named refusal contracts.
- No production source changed (ecb md5 6b49d8b8..., mr c1cd3ed4... unchanged). No skips/xfails.
- RA-5: non-stress 222 passed; stress t02/t06/t05/t11 53 passed; t10 18 passed => 34 -> 0.
- Full suite (chunked): 2934+1673+165+18=4790 passed, 26 skipped, 0 failed.
- Accepted controls 384 passed. Production unchanged => trial expected 19/9/3/9/1/9.
