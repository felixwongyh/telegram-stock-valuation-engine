# T20 PHASE 1 REVISION 15 — SIXTEENTH INDEPENDENT ROLE B REVIEW

## Formal verdict

# ACCEPT WITH CONDITIONS — PHASE 2 REMAINS BLOCKED

Revision 15 closes the canonical string rules, committed-result hash construction,
resource limits, and permanent identity-ledger policy at a high level. The
360-row/248-code sets are exact; ID-1–ID-4 and the result digest reproduce.

Material P1 gaps remain:

1. C-01–C-12 are descriptive vectors, not exact input/canonical-byte vectors.
2. `qualification_outcome` is called a closed enum but its values are not listed.
3. The external anchor is named but its record, authentication, independence,
   atomic update, and rollback-verification protocol are not defined.

Legacy aggregate CAS codes also remain visible in historical tables (P2).

Phase 2 remains blocked.

## 1. Target and integrity

| Item | Value |
|---|---|
| Repository | `felixwongyh/telegram-stock-valuation-engine` |
| Branch | `agent/t18-a03-m5-phase1a-fix2` |
| HEAD | `0ffbb734cab70e0a1365a4e651bc723244e5fbff` |
| Production/audited HEAD | `b326a5587887b75165acf4f3c4285e44d8178c03` |
| Revision 15 SHA256 | `567f33a75f6513c4539892de70447ce6a1fe528a84a34216829696eb32ae4d70` |
| Rev15 readiness SHA256 | `691ef872e6191f9d49c446d6c5fa7d42483829d178addb6caf64216661a4cf30` |
| Fifteenth review SHA256 | `28d8b9f9f30b7753cf52f099df5ace6250947db38c7a611b71e0a1925df288e4` |

No source, test, runtime gate, CI, contract, or prior artifact was modified.

## 2. Matrix/registry reconciliation

| Check | Result |
|---|---|
| Matrix rows | **360** |
| Unique IDs | **360** |
| Registry codes | **248** |
| Matrix codes | **248** |
| Missing/extra/duplicate | **0** |
| New rows N166–N172 | **7** |
| V1–V18 | **18** |
| Historical 353 rows preserved | PASS |

## 3. P1-01 — Canonical JSON V1

§7.13 now specifies UTF-8/no BOM, NFC before validation/duplicate detection,
`\"`/`\\`, control U+0000–U+001F as lowercase `\u00xx`, NUL `\u0000`, no slash
escaping, literal non-ASCII, surrogate/UTF-8 rejection, duplicate/normalization
collision order, UTF-8 byte-order keys, integer grammar/range, negative-zero/
leading-zero rejection, float prohibition, and limits.

**PARTIAL/P1:** C-01–C-12 do not publish exact input bytes, exact canonical output
bytes, or exact digest for each case. C-01 says “exact §7.13.1 escapes; valid”;
C-12 combines 256/257 and 1024/1025 in one row. These are descriptions, not
reproducible vectors. Required remediation: publish exact input bytes/hex and
expected canonical bytes/digests for each case.

## 4. P1-02 — Committed-result schema and hash chain

- Result fields are exact; canonical bytes and digest
  `d1423486b02c064792d158d14e96905f62564f78dc1f8d2f03e6f9aa9b83ea19` reproduce.
- Identity → result → commit dependency is acyclic; commit hash
  `3f29294a…` reproduces.
- **P1:** `qualification_outcome` is described as a “closed enum” but its allowed
  values are not enumerated. A verifier cannot determine whether an unknown value
  is invalid or a new enum member. Required remediation: list the exact enum and
  rejection behavior.

## 5. P1-03 — Permanent identity ledger and external anchor

§7.15 defines ledger record fields, reservation/commit/tombstone states, hash
chain, permanent retention, compaction preservation, and fail-closed codes.

**PARTIAL/P1:** The “externally anchored monotonic checkpoint” has no normative
record schema, signature/authentication method, independent trust boundary,
monotonicity proof, atomic append/anchor ordering, crash rules, conflicting-region
reconciliation, or restore verification procedure. Without those, permanent
non-reuse after rollback/backup restore cannot be independently implemented.
Required remediation: define the anchor record, authentication/trust boundary,
append/anchor ordering, crash recovery, and restore/reconciliation algorithm.

## 6. P2-01 — Legacy CAS codes

§7.12.1 marks legacy aggregate codes deprecated/non-emittable and gives replacement
mappings. However, §7.8.3/§7.10.1 historical tables still display them with
terminal statuses. **P2:** mark those rows explicitly descriptor-only or move them
to a clearly non-normative appendix.

## 7. P2-02 — Resource limits

§7.13.3 gives exact limits for input/canonical/string/member/array/depth/result/
ledger/hash input. Boundary behavior is stated. **PASS** for the limits; C-12’s
combined boundary vector remains part of P1-01.

## 8. Cryptographic and regression results

- ID-1–ID-4 identity and commit hashes reproduce.
- Result digest `d1423486…` and commit `3f29294a…` reproduce.
- RFC 8032 TEST 1/TEST 2, application-envelope vectors, V1–V18, R13-01–R13-11,
  N35/N40, N38/N79, N48, N80, N93–N98, N114–N165, ComponentResult,
  `INVARIANT_PASS`, N58, EV-015/N45, stage-9 codes, and Signature continuation
  outcomes remain preserved. **PASS**.

## 9. Findings table

| ID | Severity | Finding | Evidence | Phase 2 blocker |
|---|---|---|---|---|
| P1-01 | P1 | C-01–C-12 lack exact input/canonical bytes/digests | §7.16 | Yes |
| P1-02 | P1 | `qualification_outcome` closed-enum values not enumerated | §7.14 | Yes |
| P1-03 | P1 | External anchor protocol/trust boundary/restore verification unspecified | §7.15 | Yes |
| P2-01 | P2 | Legacy aggregate CAS codes remain visible in historical tables | §7.8.3/§7.10.1 | No |

## 10. Contract readiness

- Contract completeness: **PARTIAL**.
- Independent implementation reproducibility: **PARTIAL**.
- Runtime implementation assurance: **NOT CLAIMED**.
- Production storage/KMS/HSM compliance: **NOT CLAIMED**.

Residual risks: KMS/HSM, registry integrity, replay store, quarantine persistence,
runtime source wiring, calibration/approval artifacts.

## 11. Phase 2 status

**Phase 2 remains blocked** until P1-01, P1-02, and P1-03 are resolved and
independently re-reviewed. No Phase 2 work was started; no files were modified; no
commit or push occurred.

**REVISION 15 SIXTEENTH INDEPENDENT REVIEW — ACCEPT WITH CONDITIONS — PHASE 2 REMAINS BLOCKED.**
