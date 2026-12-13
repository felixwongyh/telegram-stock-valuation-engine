# T20 PHASE 1 REVISION 8 — NINTH INDEPENDENT ROLE B REVIEW COMPLETE

## Formal verdict

# ACCEPT WITH CONDITIONS — PHASE 2 REMAINS BLOCKED

Revision 8 resolves the eighth-review structural gaps at a high level: the
Ed25519 envelope, operation contexts, Base64url profile, Signature schema,
root-stage precedence, CAS cases I–O, warning examples, ComponentResult enum,
invariant pass indicator, and N58 ordering are all present. The 318-row/210-code
sets are exact and V1–V18 hashes match.

Material P1 gaps remain. The contract is not yet independently implementable
without author clarification, and Phase 2 remains blocked.

## 1. Target and integrity

| Item | Value |
|---|---|
| Repository | `felixwongyh/telegram-stock-valuation-engine` |
| Branch | `agent/t18-a03-m5-phase1a-fix2` |
| HEAD | `0ffbb734cab70e0a1365a4e651bc723244e5fbff` |
| Production/audited HEAD | `b326a5587887b75165acf4f3c4285e44d8178c03` |
| Revision 8 SHA256 | `fa895f8025d6c5aa57b662d1ca6537c5358708f38e481f07642d1a381f6b62d8` |
| Rev8 readiness SHA256 | `32e3c2132e5267a8cc5de6fdfb169d84d08faeedba0e8737fd43c4dc05b5f8aa` |
| Revision 7 SHA256 | `51252553fa25f8b049976badc8bfeb85021eaaa895123b58eefef63600c3473e` |
| Eighth review SHA256 | `629f5652f9376db3f9017a05f203ad239d35ceecd0c5155162ea4050e0a97f70` |

No source, test, runtime gate, CI, contract, or prior artifact was modified.

## 2. Independent methodology

- Read the actual Revision 8 contract and matrix.
- Reconstructed eighth-review P1/P2 findings.
- Parsed all 318 rows and 210 registry entries.
- Recomputed V1–V18.
- Inspected Ed25519, Base64url, Signature, root precedence, CAS, warning,
  ComponentResult, invariant pass, and N58.
- Distinguished contract completeness from runtime enforcement.

## 3. Matrix/registry reconciliation

| Check | Result |
|---|---|
| Matrix rows | **318** |
| Unique IDs | **318** |
| Registry codes | **210** |
| Matrix codes | **210** |
| Missing/extra/duplicate | **0** |
| Preservation | 188 + 24 + 23 + 31 + 14 + 21 + 17 = **318** |
| V1–V18 | **18** |
| Every row one status/purpose/codes/nullability/FQE/consumer | PASS |

## 4. Ed25519 audit

- RFC 8032 PureEdDSA; Ed25519ph/ctx prohibited; 32-byte key, 64-byte signature.
- Envelope bytes and operation_id/key_id/domain/state_version/payload digest are
  specified.
- **P1-01:** No concrete RFC 8032 §7.1 test vectors are transcribed or
  independently verified in the contract. The RFC reference alone does not prove
  the exact envelope construction or implementation agreement.
- **P1-02:** Signature object unknown-field handling is not defined; §7.6.4 lists
  fields but does not state unknown-field rejection or precedence.
- **P2-01:** `CODE_STATUS_INVARIANT` vs `INVARIANT_PASS` remains an overlapping
  pass/control distinction, though N128 narrows it.

## 5. Cross-context replay audit

- Operation IDs, domain, state_version, key_id, and payload digest are bound.
- Unknown context -> CONTEXT_UNKNOWN; cross-operation replay refused.
- **PASS** for the context table; concrete cross-context signature vectors are
  still absent (P1-01).

## 6. Base64url audit

- Alphabet, unpadded, 43/86 lengths, trailing-bit zero, re-encode equality,
  empty/whitespace/padding rejection are specified.
- **PASS** for the profile; no independent positive/negative examples are
  transcribed (P1-01).

## 7. Root schema and precedence audit

- Sixteen validation stages and complete ordered error set are described.
- **P1-03:** The contract does not map every stage to an exact error code,
  status, FQE permission, consumer result, and whether later stages execute.
  N121 is a single row, not a multi-error vector set.
- **P1-04:** `Signature` unknown fields and duplicate/conflicting signature
  ordering are not fully closed at field level.

## 8. CAS and crash-recovery audit

- Cases I–O table covers stale CAS, concurrent auth, committed/refused replay,
  store unavailable, and partial persistence.
- **P1-05:** Crash before journal persistence, during state transition, after
  journal persistence but before commit, after commit before acknowledgement,
  restart/replay, repeated recovery, and idempotency are not given exact durable
  before/after states, retry permission, or final outcomes.
- The journal protocol is described but not proven against partial-write
  interleavings.

## 9. Warning-set audit

- §7.6.7 gives W1/W2 abstract examples and N125/N126.
- **P1-06:** N35/N40 still lack concrete raw event inputs and exact
  expected/observed code sets; the examples are abstract identifiers, not
  reproducible vectors.
- N58/N129/N130 ordering distinction is present; **P2-02** N58’s “reordered”
  wording remains ambiguous against presentation-order normalization.

## 10. ComponentResult audit

- §7.6.8 is the authoritative enum; unknown/null/missing/cross-field refused.
- **P1-07:** §5.4.3 still declares `status` as type `string` (line 678).
  “Removed/superseded” is asserted in §7.6.8, but the stale field definition
  remains and can be implemented as an open string.

## 11. Invariant and N58 audit

- N128 makes `INVARIANT_PASS` the sole pass outcome; failure codes remain REFUSED.
- N129 presentation reorder passes; N130 authenticated reorder refuses.
- **P2-01/P2-02** remain documentation ambiguities, not demonstrated false
  qualification paths.

## 12. Prior-review regression

| Prior finding | Rev8 status |
|---|---|
| N38/N79 historical revocation | PASS |
| N48 explicit policy | PASS |
| N80 invariant semantics | PASS (P2-01 overlap) |
| Duplicate signer | PASS |
| Root schemas | PARTIAL (P1-03/P1-04) |
| CAS/races | PARTIAL (P1-05) |
| Warning exactness | PARTIAL (P1-06/P2-02) |
| ComponentResult | PARTIAL (P1-07 stale string) |
| EV-015/N45 | PASS |
| V1–V18 | PASS |
| 318/210 exact sets | PASS |

## 13. V1–V18

All 18 vectors recompute to the stated canonical bytes/digests, including V17
`e3ae17b0…` and V18 `bef72efe…`. **PASS**.

## 14. Findings table

| ID | Severity | Finding | Evidence | Phase 2 blocker |
|---|---|---|---|---|
| P1-01 | P1 | No transcribed/independently verified RFC 8032 vectors | §7.6.1 | Yes |
| P1-02 | P1 | Signature unknown-field closure incomplete | §7.6.4 | Yes |
| P1-03 | P1 | Root stage-to-code/status/FQE/consumer mapping incomplete | §7.6.5/N121 | Yes |
| P1-04 | P1 | Signature duplicate/conflicting ordering not fully closed | §7.6.4 | Yes |
| P1-05 | P1 | CAS crash/restart/idempotency cases not exact | §7.6.6 | Yes |
| P1-06 | P1 | N35/N40 concrete warning sets absent | §7.6.7 | Conditional |
| P1-07 | P1 | §5.4.3 still types ComponentResult.status as `string` | §5.4.3 line 678 vs §7.6.8 | Yes |
| P2-01 | P2 | Two invariant pass indicators | N80/N93/N128 | No |
| P2-02 | P2 | N58 reordered wording ambiguity | N58/N129 | No |

## 15. False-QUALIFIED assessment

No production false-QUALIFIED path was found. N38/N79 refuse, N48 is the only
explicit policy qualification, N80 failures are REFUSED, and EV-015/N45 are
separated. The P1 findings are implementation/contract-completeness defects, not
a demonstrated qualification bypass.

## 16. Implementation-readiness conclusion

- Contract completeness: **PARTIAL**.
- Independent implementation reproducibility: **PARTIAL**.
- Runtime implementation assurance: **NOT CLAIMED**.
- Production deployment assurance: **NOT CLAIMED**.

Residual risks: KMS/HSM, registry integrity, replay store, quarantine
persistence, runtime source wiring, calibration/approval artifacts.

## 17. Phase 2 status

**Phase 2 remains blocked** until the P1 conditions are resolved and independently
re-reviewed. No Phase 2 work was started; no files were modified; no commit or
push occurred.

**T20 PHASE 1 REVISION 8 — NINTH INDEPENDENT ROLE B REVIEW COMPLETE**
