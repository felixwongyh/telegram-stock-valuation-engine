# T20 PHASE 1 — EIGHTH INDEPENDENT ROLE B REVIEW COMPLETE

## Formal verdict

# ACCEPT WITH CONDITIONS — PHASE 2 REMAINS BLOCKED

Revision 7 resolves the seventh-review N80 pass/failure separation and preserves
the 301-row/193-code exact sets, V1–V18 vectors, N38/N79 behavior, and the
duplicate-signer/EV-015 controls. It is not yet fully implementation-ready:
material P1 gaps remain in the cryptographic byte contract, root schema closure,
CAS/concurrency completeness, N35/N40 exactness, and ComponentResult
cross-section consistency.

No production false-QUALIFIED path was found. The remaining issues are contract
incompleteness and one stale contradictory definition, not a demonstrated
qualification bypass.

## 1. Target and integrity

| Item | Value |
|---|---|
| Repository | `felixwongyh/telegram-stock-valuation-engine` |
| Branch | `agent/t18-a03-m5-phase1a-fix2` |
| HEAD | `0ffbb734cab70e0a1365a4e651bc723244e5fbff` |
| Production/audited HEAD | `b326a5587887b75165acf4f3c4285e44d8178c03` |
| Revision 7 SHA256 | `51252553fa25f8b049976badc8bfeb85021eaaa895123b58eefef63600c3473e` |
| Rev7 readiness SHA256 | `0834722e3662c55632d2919b83b03ea9947f7c8a721e9640026f2ac1a98c45b9` |
| Revision 6 SHA256 | `70f8a2a456c1dc1de96a1224fb7508932d71016d79b1e8097ca5711c1501dbb5` |
| Seventh review SHA256 | `4becc735c94e2c1e4c57225734bbc1c4fe8eced724a88d1c2fc9518f084ca84f` |

No source, test, runtime gate, CI, contract, or prior artifact was modified.

## 2. Independent methodology

- Read the actual Revision 7 contract and matrix.
- Reconstructed first-through-seventh review requirements.
- Parsed all 301 matrix rows and 193 registry entries.
- Recomputed V1–V18 and checked domain separation.
- Inspected N80/N93–N98, root schemas, Ed25519/base64url, CAS/races, warnings,
  ComponentResult, and N38/N79.
- Distinguished contract completeness from runtime enforcement.

## 3. Full matrix/registry audit

| Check | Result |
|---|---|
| Matrix rows | **301** |
| Unique IDs | **301** |
| Registry codes | **193** |
| Matrix codes | **193** |
| Missing/extra/duplicate codes | **0** |
| Preservation | 188 + 24 + 23 + 31 + 14 + 21 = **301** |
| V1–V18 | **18** |
| Every row one final status/purpose/codes/nullability/FQE/consumer | PASS |
| N38 code set | `HISTORICAL_POLICY_DISABLED` only |
| N79 legacy code | `HISTORICAL_REVOCATION_POLICY` → `REFUSED` |
| N48 explicit policy | `QUALIFIED` |

## 4. N80 invariant findings

- `CODE_STATUS_INVARIANT` is pass/control only.
- `INVARIANT_FAILURE`, `INVARIANT_UNKNOWN`, `INVARIANT_MISSING`, and
  `INVARIANT_CONTRADICTION` are REFUSED.
- `INVARIANT_PASS` is the explicit pass code; N93–N98 cover pass/single/multiple/
  unknown/missing/contradictory.
- **P2-01:** `CODE_STATUS_INVARIANT` and `INVARIANT_PASS` are two pass indicators
  with overlapping semantics; the registry does not state which is canonical for
  N80 versus N93.
- No failed/incomplete invariant can carry a QUALIFIED code. **No P0.**

## 5. Ed25519 and signature contract audit

- §7.5.2 names Ed25519, base64url keys/signatures, domain `uve:registry:v4`, and
  canonical JSON V1.
- **P1-01:** The contract does not fully specify the signed message bytes,
  public-key/signature lengths, base64url alphabet/padding/trailing-bit rules,
  `Signature` object schema, signature ordering, or signer-identity binding.
  Independent implementations can still disagree on verification input.
- **P1-02:** Cross-context replay cases for root transition/recovery/compromise/
  emergency are named only generically; the exact signed context for each
  operation is not defined.

## 6. Base64url and canonical JSON audit

- Canonical JSON V1 rules exist (UTF-8, key order, duplicate keys, numbers,
  timestamps, nulls, unknown/missing fields).
- **P1-03:** Base64url canonicality is underspecified: alphabet, padding,
  invalid characters, length, trailing bits, and decode/re-encode equality are
  not normatively fixed.
- V1–V18 recompute correctly, but the signature framing for V17/V18 is only
  domain + version + bytes; it does not close the key/signature byte contract.

## 7. Root schema findings

- §7.5.2 lists TrustAnchorManifest, RootKeyRecord, RootTransition, recovery,
  compromise, and emergency fields with types/required/nullable/enums.
- **P1-04:** The `Signature` object is referenced but not defined; signature
  ordering and duplicate-signature handling are not field-complete.
- **P1-05:** Validation order is described, but duplicate JSON keys and
  non-canonical base64url are not tied to exact error precedence.
- N81–N85/N99–N102/N68 cover many adversarial cases; not all are field-complete.

## 8. CAS and concurrency findings

- §7.5.3 defines `state_version`, authorization binding, CAS commit, pending
  invalidation, quarantine persistence, replay store, and cases A–H
  (N86–N88/N103–N107).
- **P1-06:** Cases I–O (stale CAS version, concurrent authorization attempts,
  replay of committed/refused transitions, replay-store unavailable,
  quarantine-store unavailable, partial persistence) lack exact expected state,
  linearization point, persisted state, restart result, and code.
- “Atomic”/“CAS” are described but not proven against crash/partial-write
  interleavings.

## 9. Warning-set findings

- §7.5.4 defines identity, deduplication, code mapping, ordering normalization,
  and exact set equality.
- N56–N61/N89/N90/N108–N111 cover missing/extra/reordered/duplicate/unknown/
  multi-code/multi-event/conflicting payload.
- **P1-07:** N35/N40 themselves remain control rows without concrete expected and
  observed code sets; N89/N90 assert exactness but do not state the concrete
  sets.
- **P2-02:** N58 “reordered” is REFUSED while §7.5.4 says reordered same-set
  events normalize and pass (N108); the distinction is not fully explicit.

## 10. ComponentResult findings

- §7.5.5 authoritatively defines `PASS | CONDITIONAL | BLOCK` and unknown/null/
  missing/cross-field rejection; N91/N92/N112/N113.
- **P1-08:** §5.4.3 still declares `ComponentResult.status` as type `string`
  (line 661), contradicting the closed enum. “Supersedes” is stated in §7.5.5,
  but the stale field definition remains in the document.
- No legacy unknown-to-PASS path was found in the closed-enum section.

## 11. Historical/prior-review regression

| Prior finding | Rev7 status |
|---|---|
| N38/N79 historical revocation | PASS |
| N48 explicit policy | PASS |
| N80 invariant semantics | PASS (P2-01 duplicate pass indicators) |
| Duplicate signer | PASS |
| Root schemas | PARTIAL (P1-04/P1-05) |
| N86–N88 races | PARTIAL (P1-06) |
| Warning exactness | PARTIAL (P1-07/P2-02) |
| ComponentResult enum | PARTIAL (P1-08 stale string) |
| EV-015/N45 | PASS |
| V17/V18 | PASS |
| 173/193 exact sets | PASS |
| All prior 301 IDs preserved | PASS |

## 12. V1–V18

All 18 vectors recompute to their stated canonical bytes/digests, including V17
`e3ae17b0…` and V18 `bef72efe…`. Cross-domain rejection N64 is present. **PASS**
for the vector layer; signature byte closure remains P1-01.

## 13. Findings table

| ID | Severity | Finding | Evidence | Phase 2 blocker |
|---|---|---|---|---|
| P1-01 | P1 | Ed25519 signed-message/key/signature byte contract incomplete | §7.5.2 | Yes |
| P1-02 | P1 | Cross-context signature replay context not exact | §7.5.2 | Yes |
| P1-03 | P1 | Base64url canonicality underspecified | §7.5.2 | Yes |
| P1-04 | P1 | `Signature` object/order/duplicate handling incomplete | §7.5.2 | Yes |
| P1-05 | P1 | Root schema error precedence not fully exact | §7.5.2 | Yes |
| P1-06 | P1 | CAS cases I–O lack exact state/linearization/restart outcomes | §7.5.3 | Yes |
| P1-07 | P1 | N35/N40 lack concrete expected/observed sets | §7.5.4 | Conditional |
| P1-08 | P1 | §5.4.3 still types ComponentResult.status as `string` | §5.4.3 line 661 vs §7.5.5 | Yes |
| P2-01 | P2 | Two overlapping invariant pass indicators | registry/N80/N93 | No |
| P2-02 | P2 | N58 reordered refusal vs normalized reorder pass ambiguity | §7.5.4 | No |

## 14. False-QUALIFIED assessment

No production false-QUALIFIED path was found: N38/N79 refuse, N48 is the only
explicit policy qualification, N80 failures are REFUSED, and EV-015/N45 are
separated. The P1 findings are contract-completeness/consistency defects that
prevent reliable independent implementation; they are not a demonstrated
production qualification bypass.

## 15. Contract-readiness assessment

- **Contract completeness:** PARTIAL.
- **Independent specification reproducibility:** PARTIAL (cryptographic bytes,
  root schema, CAS cases I–O, warning examples, ComponentResult stale string).
- **Runtime implementation assurance:** NOT CLAIMED.
- **Production deployment assurance:** NOT CLAIMED.

Residual operational risks: KMS/HSM, registry integrity, replay store, quarantine
persistence, runtime source wiring, calibration/approval artifacts.

## 16. Phase 2 status

**Phase 2 remains blocked** until the P1 conditions are resolved and independently
re-reviewed. No Phase 2 work was started; no files were modified; no commit or
push occurred.

**T20 PHASE 1 — EIGHTH INDEPENDENT ROLE B REVIEW COMPLETE**
