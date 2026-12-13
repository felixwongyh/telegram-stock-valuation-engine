# T20 PHASE 1 REVISION 11 — TWELFTH INDEPENDENT ROLE B REVIEW COMPLETE

## Formal verdict

# ACCEPT WITH CONDITIONS — PHASE 2 REMAINS BLOCKED

Revision 11 closes the stage-9 mapping contradiction and the Signature
continuation ambiguity. The 344-row/232-code sets are exact, V1–V18 match, and
RFC/application vectors reproduce. The remaining material issue is CAS
commit-proof ordering: the contract calls the journal record the sole commit proof,
but CAS is a separate durable version cell and no exact durable write establishes
the `CAS_APPLIED`/`COMMITTED` journal states. The protocol is therefore not yet
implementation-deterministic.

Phase 2 remains blocked.

## 1. Target and integrity

| Item | Value |
|---|---|
| Repository | `felixwongyh/telegram-stock-valuation-engine` |
| Branch | `agent/t18-a03-m5-phase1a-fix2` |
| HEAD | `0ffbb734cab70e0a1365a4e651bc723244e5fbff` |
| Production/audited HEAD | `b326a5587887b75165acf4f3c4285e44d8178c03` |
| Revision 11 SHA256 | `4e3f52c2a4a4d092b76b896f2268be8aa783b83cace2a0178894fb0cf8b27ca4` |
| Rev11 readiness SHA256 | `8abcda21aa78172f57729a049da746cf5bab4872d99f51b062f3cb9b8f4e812e` |
| Eleventh review SHA256 | `f91b2b126478a783af203d1896bcc40bfb380e7db45cf1e35be9f6a998823562` |
| Revision 10 SHA256 | `de9ee19c61f4d2a7476aedf38f654ca55725559eace344856358813774603947` |

No source, test, runtime gate, CI, contract, or prior artifact was modified.

## 2. Matrix/registry reconciliation

| Check | Result |
|---|---|
| Matrix rows | **344** |
| Unique IDs | **344** |
| Registry codes | **232** |
| Matrix codes | **232** |
| Missing/extra/duplicate | **0** |
| Preservation | 188 + 24 + 23 + 31 + 14 + 21 + 17 + 3 + 23 = **344** |
| V1–V18 | **18** |

## 3. P1-01 — Stage 9 mapping

- §7.8.1 is the sole authoritative mapping: absent/null/type/lexical/calendar/
  timezone/out-of-range/noncanonical/valid each map to one `ROOT_TS_*` code or
  explicit continuation.
- §7.7.3 no longer contains `ROOT_SCHEMA_WRONG_TYPE/ROOT_INVALID_TIMESTAMP`; its
  stage-9 row points to the exact §7.8.1 subcodes.
- N101 is `NOT_APPLICABLE` descriptor evidence for deprecated
  `ROOT_INVALID_TIMESTAMP`; it is not an executable stage-9 outcome.
- §7.5 timestamp references now point to `ROOT_TS_*`.
- **PASS**. Residual P3: the literal `ROOT_TS_*` in §7.7.3 is a wildcard
  reference, but it unambiguously points to the complete §7.8.1 table.

## 4. P1-03 — CAS storage model and commit proof

### 4.1 What is specified

§7.8.3 now states:

- journal: atomic record append with length/CRC/version, fsync durability,
  read-back validation, partial/corrupt record detection;
- CAS: atomic compare-and-swap on a durable version cell; linearization at the
  successful durable compare;
- replay/quarantine materialized from the same journal record;
- no cross-store atomic transaction;
- journal record is the sole commit proof;
- lost acknowledgement resolved by reading the durable CAS record.

### 4.2 Material gap

The contract still does not define the exact durable write that transitions the
journal record from `PREPARED` to `CAS_APPLIED`/`REPLAY_APPLIED`/
`QUARANTINE_APPLIED`/`COMMITTED`. The journal record is written before CAS, while
CAS mutates a separate durable version cell. The crash table asserts
`CAS_APPLIED` and `COMMITTED` states, but no rule says whether those states are
persisted by the journal, by CAS, or by a reconciliation write, nor in what order.

Consequences:

- If the journal is updated to `COMMITTED` before CAS succeeds, a failed CAS can
  leave a false commit proof.
- If CAS succeeds but the journal remains `PREPARED`, recovery can treat a
  committed transaction as incomplete and retry or abort it.
- Two implementations can choose different write orders and produce different
  restart outcomes from the same durable CAS/journal state.

This is a **P1** contract-completeness/architecture gap, not a demonstrated
production false-QUALIFIED path. The storage model must designate one exact
durable commit record and the order of CAS versus journal state transitions.

### 4.3 CAS verdict

**PARTIAL** — internally coherent in prose, but the commit-proof ordering is not
single-sourced. Required remediation: define the exact durable record and write
order that constitutes commitment, or explicitly require atomic CAS+journal
commit in one durable primitive.

## 5. P2-01 — Signature continuation outcomes

- §7.8.2 replaces “per later” with:
  - ≥2 distinct authorized signers → `QUALIFIED`;
  - fewer → `REFUSED` / `ROOT_THRESHOLD_INVALID`;
  - normal and reversed valid order use the same rule.
- Duplicate signer/key/signature, malformed, unauthorized, expired, and conflicting
  classes are REFUSED before threshold evaluation.
- Threshold counts distinct authorized signer identities; duplicates cannot
  inflate it.
- **PASS**.

## 6. Cryptographic and regression results

- RFC 8032 TEST 1 (empty) and TEST 2 (`72`) reproduce with PyNaCl.
- Application-envelope nonempty and empty-object vectors reproduce exactly:
  payload digests, envelope bytes, signatures, and public key match.
- N38/N79, N48, N80, N93–N98, N114–N156, N35/N40, ComponentResult,
  `INVARIANT_PASS`, N58, EV-015/N45, and V1–V18 remain preserved.
- **PASS** for regression; CAS remains partial.

## 7. Findings table

| ID | Severity | Finding | Evidence | Phase 2 blocker |
|---|---|---|---|---|
| P1-03 | P1 | CAS commit-proof ordering is not single-sourced: journal is called sole proof, but CAS is a separate durable cell with no exact transition/write order | §7.8.3 | Yes |
| P3-01 | P3 | §7.7.3 uses wildcard `ROOT_TS_*` rather than listing exact codes, though §7.8.1 is authoritative | §7.7.3/§7.8.1 | No |

## 8. False-QUALIFIED assessment

No production false-QUALIFIED path was found. N38/N79 refuse, N48 is the only
explicit policy qualification, N80 failures are REFUSED, and EV-015/N45 are
separated. P1-03 is a commit-proof/restart determinism gap, not a demonstrated
qualification bypass.

## 9. Contract readiness

- Contract completeness: **PARTIAL**.
- Independent implementation reproducibility: **PARTIAL** (CAS commit ordering).
- Runtime implementation assurance: **NOT CLAIMED**.
- Production deployment assurance: **NOT CLAIMED**.

Residual risks: KMS/HSM, registry integrity, replay store, quarantine persistence,
runtime source wiring, calibration/approval artifacts.

## 10. Phase 2 status

**Phase 2 remains blocked** until P1-03 is resolved and independently re-reviewed.
No Phase 2 work was started; no files were modified; no commit or push occurred.

**T20 PHASE 1 REVISION 11 — TWELFTH INDEPENDENT ROLE B REVIEW COMPLETE**
