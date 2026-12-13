# T20 PHASE 1 — SEVENTH INDEPENDENT ROLE B REVIEW COMPLETE

## Formal verdict

# ACCEPT WITH CONDITIONS — PHASE 2 REMAINS BLOCKED

Revision 6 resolves the sixth-review N38 contradiction: N38 now carries only
`HISTORICAL_POLICY_DISABLED` and is `REFUSED`; `HISTORICAL_REVOCATION_POLICY` is
a `REFUSED` legacy alias exercised by N79. The 280-row/173-code sets match
exactly, V1–V18 hashes match, and the matrix preserves all prior IDs.

Material P1 contract gaps remain. No production false-QUALIFIED path was found,
but the contract is not yet free of cross-section contradictions and
implementation-blocking ambiguity. Phase 2 remains blocked until the conditions
below are resolved and independently re-reviewed.

## 1. Target and integrity

| Item | Value |
|---|---|
| Repository | `felixwongyh/telegram-stock-valuation-engine` |
| Branch | `agent/t18-a03-m5-phase1a-fix2` |
| HEAD | `0ffbb734cab70e0a1365a4e651bc723244e5fbff` |
| Production/audited HEAD | `b326a5587887b75165acf4f3c4285e44d8178c03` |
| Revision 6 SHA256 | `70f8a2a456c1dc1de96a1224fb7508932d71016d79b1e8097ca5711c1501dbb5` |
| Rev6 readiness SHA256 | `36e924c1ef6473b99423366b595396cf75c3673f457bc2e689ee46673df0b44b` |
| Revision 5 SHA256 | `690fa5d6e23f679ceb861e2e336fbd6790c85bba8cd88d4626c3f9d9b7cac5c1` |
| Sixth review SHA256 | `d0a9a0772bef365cc8bae327d5fa9abfb49323c1d0224dec6b48060f0dbce2a9` |

No source, test, runtime gate, CI, contract, or prior artifact was modified during
this review.

## 2. Independent methodology

- Read the actual Revision 6 contract and matrix.
- Reconstructed prior P0/P1 requirements from the first through sixth reviews.
- Parsed all 280 matrix rows and 173 registry entries independently.
- Compared exact code sets and checked duplicate/missing/extra entries.
- Recomputed V1–V18 and checked domain separation.
- Inspected N38/N79/N80, root schemas, N86–N88 races, N35/N40, N56–N61,
  N89/N90, N91/N92, and the amendment log.
- Distinguished contract completeness from runtime enforcement.

## 3. Full matrix/registry audit

| Check | Result |
|---|---|
| Matrix rows | **280** |
| Unique IDs | **280** |
| Registry codes | **173** |
| Matrix codes | **173** |
| Missing/extra/duplicate codes | **0** |
| Original 188 + Rev3 24 + Rev4 23 + Rev5 31 + Rev6 14 | **280** |
| V1–V18 | **18** |
| N38 code set | `HISTORICAL_POLICY_DISABLED` only |
| N79 legacy code | `HISTORICAL_REVOCATION_POLICY` → `REFUSED` |
| N80 invariant test | Present, but see P1-01 |
| Every row one final status | PASS |
| Every row purpose/section/codes/nullability/FQE/consumer | PASS |

## 4. N80 global consistency results

- N38/N79 are now consistent: N38 has no QUALIFIED-effect code; N79 is a
  REFUSED legacy alias.
- Exact registry/matrix set equality passes.
- **P1-01:** N80 is `QUALIFIED` with `CODE_STATUS_INVARIANT`, and the registry
  entry for `CODE_STATUS_INVARIANT` is CONTROL/INFO/`QUALIFIED`. §7.4.1 says an
  invariant violation “fails closed with `CODE_STATUS_INVARIANT`.” A QUALIFIED
  code cannot represent a failed invariant. The failure path has no dedicated
  REFUSED code/test.
- **P2-01:** `CODE_STATUS_INVARIANT` is a control code whose pass/fail semantics
  are not distinguished in the registry.

## 5. Root schema findings

- §7.4.2 names manifest/transition/recovery/compromise/emergency fields and
  rejection codes N81–N85/N68.
- **P1-02:** The schemas are not fully closed at field level: `root_keys` has no
  `RootKeyRecord` schema, signature encodings/order are not specified, and
  required/nullability/canonical representations are not given for every field.
- **P1-03:** Validation order and duplicate/unknown-field behavior are described
  as rejections but not tied to a single deterministic schema validator.
- N81–N85 cover unknown/missing/wrong-type/invalid-signature/expired, but not
  duplicate JSON keys or non-canonical encodings explicitly.

## 6. N86–N88 third-conflict races

- N86/N87/N88 exist and are `REFUSED`.
- §7.4.3 states all three cases quarantine, invalidate pending resolution, keep
  no active snapshot, and require a new 2-of-3 resolution.
- **P1-04:** The contract does not define the exact serialization/linearization
  point, atomic authorization/commit boundary, restart idempotency, or replay-store
  interaction for these races. “All races quarantine” is a conclusion, not a
  complete state-transition proof.

## 7. Warning-set assertions

- §7.4.4 defines event identity, dedup, ordering, mapping, and equality.
- N89/N90 assert exact N35/N40 sets; N56–N61 cover incomplete/extra/reordered/
  duplicate/unknown/valid.
- **P1-05:** N35/N40 themselves remain control rows (`REGISTRY_COMPLETE`,
  `WARN_ALL_COVERAGE`) without explicit expected/observed example sets; N89/N90
  are the exact assertions, but the contract does not state their concrete
  expected/observed sets. Count-only/subset comparison is prohibited in prose but
  not shown by a vector.

## 8. ComponentResult enum

- §7.4.5 closes `PASS | CONDITIONAL | BLOCK`; N91/N92 cover allowed/unknown.
- **P1-06:** §5.4.3 still declares `ComponentResult.status` as type `string`,
  contradicting §7.4.5’s closed enum. The old field table must be updated or
  explicitly superseded.

## 9. N38 amendment history

- §7.4.6 accurately records Rev4 `QUALIFIED`/`HISTORICAL_REVOCATION_POLICY`,
  Rev5 `REFUSED` but still including the QUALIFIED code, sixth-review
  contradiction, and Rev6 correction.
- N38 now has only `HISTORICAL_POLICY_DISABLED`; N79 uses the legacy REFUSED
  alias. No stale N38 QUALIFIED reference was found in the matrix.
- **PASS**.

## 10. Prior P0/P1 regression

| Prior finding | Rev6 status |
|---|---|
| Fourth-review P0-01 registry | PASS (173/173 exact) |
| Fourth-review P0-02 canonicalization | PASS (V1–V18) |
| Fourth-review P0-03 root/registry | PARTIAL (P1-02/P1-03) |
| Fourth-review P0-04 EV | PASS (EV-015/N45) |
| Fifth-review P0-01 historical | PASS (N38/N48/N72–N77/N79) |
| Fifth-review P1-01 conflicts | PARTIAL (P1-04) |
| Fifth-review P1-02 root schemas | PARTIAL (P1-02/P1-03) |
| Fifth-review P1-03 duplicate signer | PASS (N55/N78) |
| Fifth-review P1-04 per-code semantics | PARTIAL (P1-01/P2-01) |
| Fifth-review P1-05 warning coverage | PARTIAL (P1-05) |
| Fifth-review P1-06 V17/V18 | PASS |
| Fifth-review P1-07 EV-015 | PASS |
| Sixth-review P0-01 N38 | PASS |
| Sixth-review P1 root/race/warning/enum | PARTIAL (P1-02..P1-06) |

## 11. V1–V18

All 18 vectors recompute to their stated canonical bytes/hashes, including V17
`uve:context:v4` (`e3ae17b0…`) and V18 `uve:registry:v4` (`bef72efe…`).
Cross-domain rejection N64 is present. **PASS**.

## 12. Findings table

| ID | Severity | Finding | Evidence | Phase 2 blocker |
|---|---|---|---|---|
| P1-01 | P1 | N80 failure path uses QUALIFIED `CODE_STATUS_INVARIANT` | N80; registry row; §7.4.1 | Yes |
| P1-02 | P1 | Root schemas lack complete field-level types/nullability/canonical validation | §7.4.2; N81–N85 | Yes |
| P1-03 | P1 | Root schema validation order/duplicate/noncanonical behavior not exact | §7.4.2 | Yes |
| P1-04 | P1 | N86–N88 lack exact linearization/atomicity/restart proof | §7.4.3 | Yes |
| P1-05 | P1 | N35/N40 lack concrete expected/observed set examples | §7.4.4; N89/N90 | Conditional |
| P1-06 | P1 | `ComponentResult.status` still typed `string` in §5.4.3 | §5.4.3 vs §7.4.5 | Yes |
| P2-01 | P2 | `CODE_STATUS_INVARIANT` pass/fail semantics not distinguished | registry | No |
| P2-02 | P2 | N80 control code category/consumer semantics need cleanup | registry/N80 | No |

## 13. False-QUALIFIED assessment

No production false-QUALIFIED path was found in the 280-row matrix: N38/N79 are
refused, N48 is the only explicit policy-enabled qualification, and EV-015/N45
are separated. The P1-01 control-code contradiction is a test/control semantics
defect, not a demonstrated production qualification path, but it must be fixed
before implementation assurance.

## 14. Limitations

- Documentation-only review; no runtime enforcement executed.
- KMS/HSM/registry/replay-store implementation and calibration artifacts are not
  executed.
- This review does not authorize Phase 2.

## 15. Required conditions

1. Add a dedicated REFUSED `CODE_STATUS_INVARIANT_FAILURE` code and test; keep
   `CODE_STATUS_INVARIANT` as the pass/control code.
2. Complete closed root schemas with field types, nullability, canonical
   representation, duplicate/unknown-field behavior, and validation order.
3. Define exact N86–N88 serialization/linearization/atomicity/restart behavior.
4. Provide concrete expected/observed warning sets for N35/N40 and N89/N90.
5. Change §5.4.3 `ComponentResult.status` to the closed enum or explicitly
   supersede it.
6. Independently re-review the amended contract.

## 16. Final status

**ACCEPT WITH CONDITIONS.** Phase 2 remains blocked until the P1 conditions are
resolved and independently re-reviewed.

**T20 PHASE 1 — SEVENTH INDEPENDENT ROLE B REVIEW COMPLETE**
