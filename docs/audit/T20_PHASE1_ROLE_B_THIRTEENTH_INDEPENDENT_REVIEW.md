# T20 PHASE 1 REVISION 12 — THIRTEENTH INDEPENDENT ROLE B REVIEW COMPLETE

## Formal verdict

# ACCEPT WITH CONDITIONS — PHASE 2 REMAINS BLOCKED

Revision 12 establishes a coherent CAS-authoritative model and resolves the
stage-9 and Signature-continuation issues. The 344-row/232-code sets are exact,
V1–V18 match, and cryptographic vectors reproduce.

P1-03 is not fully closed. The CAS crash table and vector F classify a concurrent
retry loser as `ABORTED` even when the winner’s CAS is `COMMITTED` for the same
`tx_id`. A retrying caller must read CAS and return the committed result; the
current text permits a false abort of a committed transaction. The stale-version
and crash-during-CAS rows also conflate CAS states.

Phase 2 remains blocked.

## 1. Target and integrity

| Item | Value |
|---|---|
| Repository | `felixwongyh/telegram-stock-valuation-engine` |
| Branch | `agent/t18-a03-m5-phase1a-fix2` |
| HEAD | `0ffbb734cab70e0a1365a4e651bc723244e5fbff` |
| Production/audited HEAD | `b326a5587887b75165acf4f3c4285e44d8178c03` |
| Revision 12 SHA256 | `e59173d0f7834e59141b3e726e8b6eef7a4169af294522d8a8a2f28bd6218289` |
| Rev12 readiness SHA256 | `35d5f5c1af4741de61d941c42e74f4ae797723853dc2b6ce56963c86f22e7e02` |
| Twelfth review SHA256 | `9bf2c3b636ddd1e1f450b4468bd21d95bd3ac1120746457a4e348c28bf62c9e3` |
| Revision 11 SHA256 | `4e3f52c2a4a4d092b76b896f2268be8aa783b83cace2a0178894fb0cf8b27ca4` |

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
| Stage 9 exact codes | PASS |
| No `ROOT_SCHEMA_WRONG_TYPE/ROOT_INVALID_TIMESTAMP` | PASS |
| No `per later` | PASS |

## 3. CAS authority and write order

Revision 12 correctly selects CAS as the authoritative commit proof:

1. journal `PREPARED` fsync/read-back;
2. atomic durable CAS with `version`, `state=COMMITTED`, `tx_id`,
   `commit_hash`, `replay_id`, `quarantine_id`;
3. journal `COMMITTED_PROJECTION`;
4. success after durable CAS.

The CAS cell binds transaction identity, version, and commitment state. The
journal cannot independently prove commitment. This resolves the earlier
journal-vs-CAS authority circularity.

## 4. P1-03 — Concurrent retry defect

### Finding P1-01 — Retry loser is falsely aborted

Exact locations: §7.8.3 crash table row `concurrent retry loser`; §7.9 vector F.

Current text:

- `concurrent retry loser | PREPARED | UNCOMMITTED | no commit | abort | ABORTED`
- Vector F: `winner P/C; loser P/U ... loser ABORTED`.

Concrete scenario:

1. Transaction T has journal `PREPARED`.
2. Caller A’s CAS succeeds: CAS becomes `COMMITTED` with `tx_id=T`.
3. Caller B retries the same T with the same expected version.
4. B’s CAS compare fails; B reads CAS and sees `COMMITTED` with `tx_id=T`.

Expected: B returns the committed result idempotently; no second version
increment; no `ABORTED` result.

Actual specified: B is recorded as CAS `UNCOMMITTED` and `ABORTED`, contradicting
the authoritative CAS state. This is a false abort of a committed transaction.

Required remediation: add a distinct row/vector for “concurrent retry loser sees
CAS COMMITTED same tx” -> read CAS, repair journal, return committed result; only
a loser seeing CAS `UNCOMMITTED` or a different `tx_id` may be aborted.

### Finding P1-02 — Stale-version row conflates different CAS states

Exact location: §7.8.3 row `CAS conflict/stale version`.

Current text says CAS is `UNCOMMITTED` and the transaction is `ABORTED`. A CAS
conflict can occur because another transaction committed; in that case CAS is
`COMMITTED` with a different `tx_id`. The row must distinguish:

- stale version, CAS `UNCOMMITTED` -> no commit, ABORTED;
- stale version, CAS `COMMITTED` different tx -> no commit for this tx, ABORTED;
- stale version, CAS `COMMITTED` same tx -> committed result, not ABORTED.

Without this split, recovery cannot deterministically classify the conflict.

### Finding P1-03 — Crash during CAS is not single-valued

Exact location: §7.8.3 row `during CAS`.

The row says `PREPARED | UNCOMMITTED`. If the CAS operation commits durably and
the process crashes before observing/returning success, the durable state is
`PREPARED | COMMITTED same tx`, which is the next row’s state. The table does not
state which durable point “during CAS” represents. Recovery may classify a
durable commit as uncommitted. Required remediation: define “during CAS” as
before durable CAS completion, and add an explicit “CAS durable but response not
observed” row.

## 5. Lost acknowledgement and projections

- Lost CAS acknowledgement: CAS `COMMITTED` is read on retry; this path is
  correctly specified.
- Lost journal acknowledgement: CAS remains authoritative; repair is correct.
- Replay/quarantine are CAS-backed projections; their availability is required
  before CAS. Failure after CAS must not invalidate the commit; recovery repairs
  projections from CAS. This is coherent, but the retry-loser defect above
  overrides it for same-tx retries.

## 6. A–J vector audit

| Vector | Result | Finding |
|---|---|---|
| A crash before CAS | no commit, ABORTED | PASS |
| B CAS success before projection | commit, repair | PASS |
| C stale CAS | ABORTED | PARTIAL (P1-02: no CAS-state split) |
| D lost CAS ack | commit, repair | PASS |
| E lost journal ack | commit, repair | PASS |
| F concurrent retry | winner commit; loser ABORTED | **FAIL (P1-01)** |
| G recovery twice | same commit | PASS |
| H two recovery workers | same commit | PASS |
| I CAS different tx | no commit, ABORTED | PASS |
| J journal committed/CAS old | CAS wins, no commit | PASS |

## 7. Findings table

| ID | Severity | Finding | Evidence | Phase 2 blocker |
|---|---|---|---|---|
| P1-01 | P1 | Concurrent retry loser falsely `ABORTED` despite CAS `COMMITTED` same tx | §7.8.3/§7.9 F | Yes |
| P1-02 | P1 | Stale-version row conflates CAS `UNCOMMITTED` and `COMMITTED` different tx | §7.8.3 | Yes |
| P1-03 | P1 | `during CAS` row does not distinguish pre-durable vs post-durable commit | §7.8.3 | Yes |
| P2-01 | P2 | CAS version wrap/ABA and `tx_id` collision behavior not specified | §7.8.3 | No |

## 8. Regression

RFC 8032 TEST 1/TEST 2, application-envelope vectors, N35/N40, N38/N79, N48,
N80, N93–N98, N114–N156, ComponentResult, `INVARIANT_PASS`, N58, EV-015/N45,
V1–V18, stage-9 exact codes, and Signature continuation outcomes remain preserved.
**PASS** for regression; P1-03 remains partial.

## 9. Contract readiness

- Contract completeness: **PARTIAL**.
- Independent implementation reproducibility: **PARTIAL** (CAS retry/conflict
  classification).
- Runtime implementation assurance: **NOT CLAIMED**.
- Production deployment assurance: **NOT CLAIMED**.

Residual risks: KMS/HSM, registry integrity, replay store, quarantine persistence,
runtime source wiring, calibration/approval artifacts.

## 10. Phase 2 status

**Phase 2 remains blocked** until P1-01, P1-02, and P1-03 are resolved and
independently re-reviewed. No Phase 2 work was started; no files were modified; no
commit or push occurred.

**T20 PHASE 1 REVISION 12 — THIRTEENTH INDEPENDENT ROLE B REVIEW COMPLETE**
