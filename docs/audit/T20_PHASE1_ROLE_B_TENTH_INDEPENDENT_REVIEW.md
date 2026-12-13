# T20 PHASE 1 REVISION 9 — TENTH INDEPENDENT ROLE B REVIEW COMPLETE

## Formal verdict

# ACCEPT WITH CONDITIONS — PHASE 2 REMAINS BLOCKED

Revision 9 materially improves the cryptographic contract: both RFC 8032 vectors
now verify independently, the Signature schema is closed, root stages are mapped,
CAS crash points are tabulated, N35/N40 examples are concrete, ComponentResult is
single-typed, invariant pass is consolidated, and N58 ordering is clarified.
The 321-row/210-code sets are exact and V1–V18 match.

Material P1 ambiguities remain in the root-stage code mapping, signature-conflict
outcomes, CAS crash-state determinism, and application-envelope vector coverage.
Phase 2 remains blocked.

## 1. Target and integrity

| Item | Value |
|---|---|
| Repository | `felixwongyh/telegram-stock-valuation-engine` |
| Branch | `agent/t18-a03-m5-phase1a-fix2` |
| HEAD | `0ffbb734cab70e0a1365a4e651bc723244e5fbff` |
| Production/audited HEAD | `b326a5587887b75165acf4f3c4285e44d8178c03` |
| Revision 9 SHA256 | `2c6ec80a7303f86dfd154019f26420ec48de9eaa2d4e7331f17b8fc89b3fb6f1` |
| Rev9 readiness SHA256 | `ef5bbf7c7e1ff14ae1c278bb17692bf04450084abc740c0efcd9a3e2f6a4c46e` |
| Ninth review SHA256 | `8298cccfc93d23c5029c15fb6c2d1c1526d4c77cb68b58d0399f8b0ddfd44f24` |
| Revision 8 SHA256 | `fa895f8025d6c5aa57b662d1ca6537c5358708f38e481f07642d1a381f6b62d8` |

No source, test, runtime gate, CI, contract, or prior artifact was modified.

## 2. Independent methodology

- Read Revision 9 and the ninth review.
- Parsed all 321 rows and 210 registry entries.
- Recomputed V1–V18.
- Independently verified RFC 8032 TEST 1 and TEST 2 with PyNaCl (SigningKey).
- Inspected Signature, root stages, CAS crash table, N35/N40, ComponentResult,
  invariant pass, and N58.
- Distinguished primitive vectors from application-envelope coverage.

## 3. Matrix/registry reconciliation

| Check | Result |
|---|---|
| Matrix rows | **321** |
| Unique IDs | **321** |
| Registry codes | **210** |
| Matrix codes | **210** |
| Missing/extra/duplicate | **0** |
| Preservation | 188 + 24 + 23 + 31 + 14 + 21 + 17 + 3 = **321** |
| V1–V18 | **18** |
| Every row one status/purpose/codes/nullability/FQE/consumer | PASS |

## 4. RFC 8032 vector verification

- TEST 1 (empty message): seed `9d61b19d…`, public `d75a9801…`, signature
  `e5564300…5fb88215…`; independently verified with PyNaCl `SigningKey`
  (`pub_ok=True`, `sig_ok=True`, message length 0).
- TEST 2 (message `72`): seed `4ccd089b…`, public `3d4017c3…`, signature
  `92a009a9…085ac1e4…`; independently verified with PyNaCl (`pub_ok=True`,
  `sig_ok=True`, message length 1).
- The previous OpenSSL zero-length limitation is no longer a blocker for TEST 1.
- **P1-04:** Both vectors are primitive RFC vectors. No application-envelope
  vector exercises §7.6.1’s `UVE || version || operation_id || key_id || domain ||
  state_version || payload_sha256` construction end-to-end.

## 5. Signature schema and conflicts

- §7.7.2 closes the field set; unknown/missing/null/duplicate/nested/wrong-type
  rejected; extensions require a version change.
- **P1-02:** The conflict classes are described in prose but not given a complete
  deterministic outcome table for identical duplicates, same signer/different
  key, same key/different signer, same signer/key/different signatures,
  conflicting authorization states, and malformed-plus-valid mixtures.
- Threshold remains 2 distinct authorized signers; duplicates cannot inflate it.

## 6. Root stage mapping

- §7.7.3 maps all 16 stages to code/status/FQE/consumer/aggregation/mutation.
- **P1-01:** Stage 9 combines `ROOT_SCHEMA_WRONG_TYPE/ROOT_INVALID_TIMESTAMP`
  without defining which code applies to identifier failure versus timestamp
  failure. Multi-error precedence is not fully exact for that stage.
- Multi-error examples are present but do not cover every competing precedence
  pair.

## 7. CAS crash/recovery

- §7.7.4 defines a durable journal, CAS, replay/quarantine transaction, and a
  crash-point table.
- **P1-03:** Several rows are not single-valued: “prior state or complete record,”
  “prior or committed state,” and “deterministic” do not state the exact durable
  before/after state, commit decision, retry permission, and replay/quarantine
  outcome. Corrupt/incomplete journal, repeated recovery, and recovery
  interruption are not fully enumerated.
- No demonstrated unauthorized advancement was found, but the table is not yet
  implementation-deterministic.

## 8. N35/N40 warning sets

- §7.7.5 gives concrete expected/observed `{REGISTRY_COMPLETE}` and
  `{WARN_ALL_COVERAGE}` sets, with missing/extra/duplicate/multi-code/
  multi-event/conflicting-payload/malformed cases.
- **PASS** for the concrete examples; set equality is explicit.

## 9. ComponentResult

- §5.4.3 now declares `status | ComponentStatus enum | PASS/CONDITIONAL/BLOCK
  (closed)`; §7.6.8 remains the sole normative definition.
- Unknown/null/missing/cross-field inconsistent refused; no legacy string path.
- **PASS**.

## 10. Invariant and N58

- `INVARIANT_PASS` is the sole success (N80/N93/N128); `CODE_STATUS_INVARIANT` is
  CONTROL/INFO/NOT_APPLICABLE descriptor (N131).
- N58 is non-canonical raw serialization; N129 presentation order; N130
  authenticated sequence order.
- **PASS**.

## 11. Prior-review regression

| Prior finding | Rev9 status |
|---|---|
| N38/N79 historical revocation | PASS |
| N48 explicit policy | PASS |
| N80 invariant semantics | PASS |
| N93–N98 | PASS |
| RFC 8032 vectors | PASS (both independently verified) |
| Signature schema | PARTIAL (P1-02) |
| Root stage mapping | PARTIAL (P1-01) |
| CAS/crash recovery | PARTIAL (P1-03) |
| Warning exactness | PASS |
| ComponentResult | PASS |
| EV-015/N45 | PASS |
| V1–V18 | PASS |
| 321/210 exact sets | PASS |

## 12. Findings table

| ID | Severity | Finding | Evidence | Phase 2 blocker |
|---|---|---|---|---|
| P1-01 | P1 | Root stage 9 combines two codes without exact per-condition mapping | §7.7.3 | Yes |
| P1-02 | P1 | Signature conflict classes lack complete deterministic outcome table | §7.7.2 | Yes |
| P1-03 | P1 | CAS crash rows use multi-valued states/“deterministic” without exact outcomes | §7.7.4 | Yes |
| P1-04 | P1 | No application-envelope vectors validate §7.6.1 end-to-end | §7.7.1/§7.6.1 | Yes |
| P2-01 | P2 | Multi-error root examples do not cover every precedence pair | §7.7.3 | No |

## 13. False-QUALIFIED assessment

No production false-QUALIFIED path was found. N38/N79 refuse, N48 is the only
explicit policy qualification, N80 failures are REFUSED, and EV-015/N45 are
separated. The P1 findings are implementation-determinism and coverage gaps, not
a demonstrated qualification bypass.

## 14. Implementation-readiness conclusion

- Contract completeness: **PARTIAL**.
- Independent implementation reproducibility: **PARTIAL**.
- Runtime implementation assurance: **NOT CLAIMED**.
- Production deployment assurance: **NOT CLAIMED**.

Residual risks: KMS/HSM, registry integrity, replay store, quarantine persistence,
runtime source wiring, calibration/approval artifacts.

## 15. Phase 2 status

**Phase 2 remains blocked** until the P1 conditions are resolved and independently
re-reviewed. No Phase 2 work was started; no files were modified; no commit or
push occurred.

**T20 PHASE 1 REVISION 9 — TENTH INDEPENDENT ROLE B REVIEW COMPLETE**
