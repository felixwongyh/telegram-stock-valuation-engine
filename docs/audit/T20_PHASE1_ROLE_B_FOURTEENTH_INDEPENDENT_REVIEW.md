# T20 PHASE 1 REVISION 13 — FOURTEENTH INDEPENDENT ROLE B REVIEW

## Formal verdict

# ACCEPT WITH CONDITIONS — PHASE 2 REMAINS BLOCKED

Revision 13 fixes the concurrent-retry false abort, separates matching committed
retries from identity mismatches, defines the durability boundary, and adds
version/ABA/tx_id rules. The 344/232 sets are exact and R13-01–R13-11 exist.

Two material P1 gaps remain:

1. `identity_digest` and `commit_hash` are used as the immutable retry binding but
   their canonical construction/hash algorithm is not defined.
2. `CAS_STALE_CONCURRENT` is reused for materially different states: CAS
   `UNCOMMITTED`, CAS `COMMITTED` by another transaction, old-tx replay, and
   version exhaustion.

No production false-QUALIFIED path was found.

## 1. Target and integrity

| Item | Value |
|---|---|
| Repository | `felixwongyh/telegram-stock-valuation-engine` |
| Branch | `agent/t18-a03-m5-phase1a-fix2` |
| HEAD | `0ffbb734cab70e0a1365a4e651bc723244e5fbff` |
| Production/audited HEAD | `b326a5587887b75165acf4f3c4285e44d8178c03` |
| Revision 13 SHA256 | `db2eaeeb0b44583b29d77e786bdd72be3b7fbf2e8d086a9f9a9dc36eaa4f1605` |
| Rev13 readiness SHA256 | `21eba0fb92f033e66f2dae73683d28501420ac97d864296cacfec7c54e43fee3` |
| Thirteenth review SHA256 | `e3248378e89d1bbbbed1886ecd97469bd1b3b707881f883cdc3c1fae290396ad` |

No source, test, runtime gate, CI, contract, or prior artifact was modified.

## 2. Matrix/registry reconciliation

| Check | Result |
|---|---|
| Matrix rows | **344** |
| Unique IDs | **344** |
| Registry codes | **232** |
| Matrix codes | **232** |
| Missing/extra/duplicate | **0** |
| V1–V18 | **18** |
| R13 vectors | **11** |
| Stage 9 exact codes | PASS |
| No `per later` | PASS |

## 3. P1-01 — Concurrent retry loser

- §7.8.3 defines immutable identity as `(tx_id, operation_domain,
  expected_version, payload_digest, authorization_digest, intended_transition)`.
- Matching CAS `COMMITTED` + same `tx_id` + same identity returns the original
  committed result; no second CAS, no increment, no `ABORTED`.
- Same `tx_id`/different identity → `CAS_REPLAY` + quarantine.
- Different `tx_id` → `CAS_STALE_CONCURRENT`, original preserved.
- **PASS** for the retry decision itself; R13-01/R13-04/R13-05 cover it.

## 4. P1-02 — Committed vs uncommitted classification

- §7.10.1 separates CAS `UNCOMMITTED`, matching `COMMITTED`, same-ID/different
  identity, different-`tx_id`, unexpected-version, and unavailable/corrupt.
- **PARTIAL/P1:** `CAS_STALE_CONCURRENT` is used for:
  - CAS `UNCOMMITTED`;
  - CAS `COMMITTED` by a different transaction;
  - old-tx replay after later commits;
  - version exhaustion.
  These are materially different states with different recovery/retry semantics.
  The table distinguishes them, but the exact blocking code does not. This
  violates the requirement not to use a generic stale code when it conceals
  materially different transaction states.
- Required remediation: define distinct codes or a normative subcode field
  (e.g., `CAS_STALE_CONCURRENT:UNCOMMITTED`,
  `CAS_STALE_CONCURRENT:OTHER_TX`, `CAS_STALE_CONCURRENT:OLD_TX`,
  `CAS_STALE_CONCURRENT:VERSION_EXHAUSTED`) and map each to the table outcome.

## 5. P1-03 — Durability boundary

- §7.8.3 defines CAS linearization, durable completion (fsync + read-back),
  success only after durable completion, pre/post-durable crash outcomes, and
  indeterminate fail-closed behavior for unavailable/corrupt CAS.
- `after durable completion before ack` and lost CAS ack return the original
  commitment; no second CAS.
- `before linearization` and `after linearization before durable completion`
  are explicitly no-commit; recovery does not infer commitment.
- **PASS** for the durability boundary. The contract still requires runtime
  verification of fsync/read-after-write, which is not claimed.

## 6. P2-01 — Version, ABA, tx_id

- uint64 monotonic; wraparound prohibited; max version fails closed.
- ABA prevention binds `version`, `tx_id`, `identity_digest`, `commit_hash`.
- tx_id is UUIDv4 with collision/quarantine behavior; old replay → stale conflict.
- **PARTIAL/P1:** `identity_digest` and `commit_hash` are used as immutable
  bindings but their canonical serialization and hash algorithm are not defined.
  Two implementations can compute different digests for the same transaction and
  misclassify a valid retry as `CAS_REPLAY` or fail to recognize the original
  commitment.
- Required remediation: define the exact canonical byte encoding and hash
  algorithm (e.g., SHA-256 over Canonical JSON V1) for `identity_digest` and
  `commit_hash`.
- **P2:** tx_id uniqueness lifetime/replay-retention window is stated only
  qualitatively; define the exact retention boundary.

## 7. R13 vector audit

| Vector | Outcome | Finding |
|---|---|---|
| R13-01 same-tx retry loser | committed result | PASS |
| R13-02 payload mismatch | CAS_REPLAY/quarantine | PASS |
| R13-03 authorization mismatch | CAS_REPLAY/quarantine | PASS |
| R13-04 lost CAS ack | committed result | PASS |
| R13-05 two retries | both committed result | PASS |
| R13-06 old T after U | CAS_STALE_CONCURRENT; U preserved | PASS outcome, P1-02 code |
| R13-07 CAS UNCOMMITTED | no commit; retry | PASS |
| R13-08 other-tx commit | CAS_STALE_CONCURRENT; U preserved | PASS outcome, P1-02 code |
| R13-09 CAS unavailable | CAS_STORE_PARTIAL; fail closed | PASS |
| R13-10 version max | CAS_STALE_CONCURRENT; no wrap | PASS outcome, P1-02 code |
| R13-11 tx_id collision | CAS_REPLAY/quarantine | PASS |

No vector returns `ABORTED` for a matching committed transaction.

## 8. Regression

RFC 8032 TEST 1/TEST 2, application-envelope vectors, N35/N40, N38/N79, N48,
N80, N93–N98, N114–N156, ComponentResult, `INVARIANT_PASS`, N58, EV-015/N45,
V1–V18, stage-9 exact codes, and Signature continuation outcomes remain preserved.
**PASS** for regression.

## 9. Findings table

| ID | Severity | Finding | Evidence | Phase 2 blocker |
|---|---|---|---|---|
| P1-01 | P1 | `identity_digest`/`commit_hash` canonical construction and hash algorithm undefined | §7.8.3/§7.10.3 | Yes |
| P1-02 | P1 | `CAS_STALE_CONCURRENT` conflates uncommitted, other-tx, old-tx, and version-exhausted states | §7.8.3/§7.10.1 | Yes |
| P2-01 | P2 | tx_id uniqueness lifetime/replay-retention boundary qualitative | §7.10.3 | No |

## 10. Contract readiness

- Contract completeness: **PARTIAL**.
- Independent implementation reproducibility: **PARTIAL** (identity digest,
  conflict code distinction).
- Runtime implementation assurance: **NOT CLAIMED**.
- Production deployment assurance: **NOT CLAIMED**.

Residual risks: KMS/HSM, registry integrity, replay store, quarantine persistence,
runtime source wiring, calibration/approval artifacts.

## 11. Phase 2 status

**Phase 2 remains blocked** until P1-01 and P1-02 are resolved and independently
re-reviewed. No Phase 2 work was started; no files were modified; no commit or
push occurred.

**T20 PHASE 1 REVISION 13 — FOURTEENTH INDEPENDENT ROLE B REVIEW**
