# T20 PHASE 1 REVISION 17 — EIGHTEENTH INDEPENDENT ROLE B REVIEW

## Formal verdict

# REJECT — PHASE 2 REMAINS BLOCKED

Revision 17 improves the C-12/O vector inventory and anchor section, but a blocking
canonicalization defect remains: C-12a’s published digest is computed from
insertion order, not the normative UTF-8 key order. The anchor epoch/fork/timeout
protocol also remains underspecified.

No production false-QUALIFIED path was demonstrated.

## 1. Baseline and integrity

| Item | Value |
|---|---|
| Repository | `felixwongyh/telegram-stock-valuation-engine` |
| Branch | `agent/t18-a03-m5-phase1a-fix2` |
| HEAD | `0ffbb734cab70e0a1365a4e651bc723244e5fbff` |
| Production/audited HEAD | `b326a5587887b75165acf4f3c4285e44d8178c03` |
| Revision 17 SHA256 | `dfc17843664ef9706c22d8e45b5aad0b6dd829b4edf4d9d4d7bc67bc253f53f3` |
| Rev17 readiness SHA256 | `c0237cc92c9750f8805f97d85c09967079300e1b477cc75ba2bc0114fb8b3394` |
| Seventeenth review SHA256 | `e0011cf2ed1664a47a8dd1c6ab3d2c6abe77e52c951c348cb673c097e91b85c9` |

No source, test, runtime gate, CI, contract, or prior artifact was modified.

## 2. Registry/matrix verification

| Check | Result |
|---|---|
| Matrix rows | **361** |
| Unique IDs | **361** |
| Registry codes | **249** |
| Matrix codes | **249** |
| Missing/extra/duplicate | **0** |
| V1–V18 | **18** |
| Historical 361 rows preserved | PASS |

## 3. P1-01 — C-12 reconstruction

### C-12a — blocking failure

§7.20.1 defines C-12a as 256 members `k0..k255`, values `0..255`, serialized in
that numeric order. §7.13.3 requires object keys sorted by UTF-8 bytes. Numeric
order is not UTF-8 order: `k0,k1,k2,...` differs from
`k0,k1,k10,k100,...`.

Independent calculation:

| Form | Length | Digest |
|---|---:|---|
| Numeric/insertion order (published) | 2597 | `b88c05ad25fe75610550d105cbbf996486af13e997727dcc6052fe6edf805498` |
| Canonical UTF-8 key order (required) | 2597 | `4091dcd86e5c7166cf838065b8fa0d055e891a937365f53780f689433a971a5b` |

The published digest is therefore not the canonical digest. §7.17 also still
shows C-12a with `"k0":0,...` ellipsis. This is a blocking P1.

### Other C-12 vectors

- C-12e `{}` / C-12f `[]`: exact and reproducible.
- C-12b 257 members: rejection at member limit; no digest; exact generator needed
  but the count is clear.
- C-12c 1024 zeros: exact and digest matches.
- C-12d 1025 zeros: rejection; no digest.

## 4. P2-01 — O-01–O-14

§7.20.2 publishes exact hex, byte lengths, values, and accept/reject outcomes.
O-01–O-06 enumerate all six valid values; O-07–O-14 cover case, whitespace, empty,
null, future, missing, non-string, and trailing whitespace. Rejections use
`COMMITTED_RESULT_INVALID`, no FQE, no CAS mutation. **PASS** for the enum vector
inventory; no downstream contradiction found.

## 5. P1-02 — Historical versus normative CAS

§7.21 provides the historical/non-emittable/replacement mapping and prohibits
current emission. However, §7.8.3/§7.10.1 still display
`CAS_STALE_CONCURRENT/REFUSED` in normative-looking tables. §7.21 labels them
historical, but a reader can still copy a terminal deprecated code. **P2**:
move those rows to an explicitly historical appendix or replace their status
column with `HISTORICAL_ONLY`.

## 6. P1-03 — Anchor protocol

§7.22 defines tuple/CAS fields, sequence/epoch monotonicity, concurrent-writer
winner/loser behavior, timeout readback, fork quarantine, crash matrix, and
restore prose.

**P1:** The following remain underspecified:

- `EpochTransition` has no schema, signature/authentication construction, or
  exact old/new epoch binding.
- Fork evidence has no record schema or authenticated reconciliation format.
- Timeout idempotency has no exact retry key or “already authoritative” digest
  comparison algorithm beyond prose.
- The crash matrix has 16 rows but does not enumerate every boundary (e.g.,
  ledger fsync failure, anchor auth failure, readback mismatch, concurrent
  epoch transition, key rotation during append).
- Restore outcomes are prose, not an exact state/status table for every
  combination.

This is blocking because the anchor is the rollback-resistance authority.

## 7. Permanent tx_id non-reuse

The ledger/anchor model is directionally correct, but permanence remains an
assumption until the anchor epoch/fork/restore protocol is deterministic. The
contract does not prove non-reuse after every documented recovery path; it states
the requirement and prerequisites. **P1** tied to §7.22 gaps.

## 8. Regression and repository

V1–V18, ID-1–ID-4, R13-01–R13-11, N157–N173, RFC 8032 TEST 1/TEST 2,
application-envelope vectors, N35/N40, N38/N79, N48, N80, N93–N98, N114–N173,
ComponentResult, `INVARIANT_PASS`, N58, EV-015/N45, stage-9 codes, and Signature
continuation outcomes remain preserved. Repository integrity passes.

## 9. Findings table

| ID | Severity | Finding | Evidence | Phase 2 blocker |
|---|---|---|---|---|
| P1-01 | P1 | C-12a published digest uses insertion order, not canonical UTF-8 key order | §7.17/§7.20.1 | Yes |
| P1-02 | P1 | Anchor epoch transition/fork/timeout/crash/restore semantics remain underspecified | §7.22 | Yes |
| P2-01 | P2 | Deprecated CAS codes still appear as terminal outcomes in historical tables | §7.8.3/§7.10.1 | No |

## 10. Contract readiness

- Contract completeness: **FAIL** for P1-01/P1-02.
- Independent implementation reproducibility: **FAIL** for C-12a and anchor recovery.
- Runtime implementation assurance: **NOT CLAIMED**.
- Production storage/KMS/HSM compliance: **NOT CLAIMED**.

## 11. Phase 2 status

**Phase 2 remains blocked.** No Phase 2 work was started; no files were modified;
no commit or push occurred.

**REVISION 17 EIGHTEENTH INDEPENDENT REVIEW — REJECT — PHASE 2 REMAINS BLOCKED.**
