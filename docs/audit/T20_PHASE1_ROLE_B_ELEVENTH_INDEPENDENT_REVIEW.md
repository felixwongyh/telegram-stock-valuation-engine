# T20 PHASE 1 REVISION 10 — ELEVENTH INDEPENDENT ROLE B REVIEW COMPLETE

## Formal verdict

# ACCEPT WITH CONDITIONS — PHASE 2 REMAINS BLOCKED

Revision 10 resolves most tenth-review gaps: the Signature conflict table, CAS
single-valued crash table, application-envelope vectors, and precedence pair rule
are present; 344 rows/232 codes are exact; V1–V18 match; and both RFC 8032 vectors
and both application-envelope vectors reproduce independently.

One material cross-section contradiction remains: §7.7.3 still maps stage 9 to
`ROOT_SCHEMA_WRONG_TYPE/ROOT_INVALID_TIMESTAMP`, while §7.8.1 assigns distinct
`ROOT_TS_*` codes. Two implementers can therefore choose different stage-9 codes
from the same contract. A second CAS storage-assumption gap remains material.

Phase 2 remains blocked.

## 1. Target and integrity

| Item | Value |
|---|---|
| Repository | `felixwongyh/telegram-stock-valuation-engine` |
| Branch | `agent/t18-a03-m5-phase1a-fix2` |
| HEAD | `0ffbb734cab70e0a1365a4e651bc723244e5fbff` |
| Production/audited HEAD | `b326a5587887b75165acf4f3c4285e44d8178c03` |
| Revision 10 SHA256 | `de9ee19c61f4d2a7476aedf38f654ca55725559eace344856358813774603947` |
| Rev10 readiness SHA256 | `650306e5093eee47a9b9db75275947736c2aba54fc388bfa4c3eaaaabbc9edd6` |
| Tenth review SHA256 | `2978ecb682bf4bf01b64bafa76a6b5fc6e4ab90e68845404cb9bc68d1c87a7a6` |

No source, test, runtime gate, CI, contract, or prior artifact was modified.

## 2. Independent methodology

- Read Revision 10 and the tenth review.
- Parsed all 344 rows and 232 registry entries.
- Recomputed V1–V18.
- Reproduced both RFC 8032 vectors with PyNaCl.
- Reproduced both application-envelope vectors and signatures with PyNaCl.
- Inspected stage 9, Signature conflicts, CAS crash table, precedence, and prior
  regression.

## 3. Matrix/registry reconciliation

| Check | Result |
|---|---|
| Matrix rows | **344** |
| Unique IDs | **344** |
| Registry codes | **232** |
| Matrix codes | **232** |
| Missing/extra/duplicate | **0** |
| Preservation | 188 + 24 + 23 + 31 + 14 + 21 + 17 + 3 + 23 = **344** |
| V1–V18 | **18** |
| Every row one status/purpose/codes/nullability/FQE/consumer | PASS |

## 4. P1-01 — Stage 9 exact mapping

- §7.8.1 assigns distinct codes: `ROOT_TS_MISSING`, `ROOT_TS_NULL`,
  `ROOT_TS_TYPE`, `ROOT_TS_LEXICAL`, `ROOT_TS_CALENDAR`, `ROOT_TS_TIMEZONE`,
  `ROOT_TS_NONCANONICAL`, with valid timestamps continuing.
- **FAIL/PARTIAL:** §7.7.3’s 16-stage table still maps stage 9 to
  `ROOT_SCHEMA_WRONG_TYPE/ROOT_INVALID_TIMESTAMP`. That is a direct
  cross-section contradiction. A reader following §7.7.3 can emit a different
  code than a reader following §7.8.1.
- Severity: P1. Required remediation: replace the §7.7.3 stage-9 code with the
  §7.8.1 `ROOT_TS_*` mapping or explicitly mark §7.7.3 as superseded.

## 5. P1-02 — Signature conflict table

- §7.8.2 covers same signer/key same/different signatures, same signer/different
  keys, different signers/same key, malformed+valid, unauthorized/expired,
  valid+invalid, reversed order, version/context/state/expiry conflicts, and
  semantic duplicates.
- All conflict classes are REFUSED with no FQE; valid distinct signers proceed;
  duplicates cannot inflate the 2-signer threshold.
- **PASS** for the documented table. Residual P2: “different signers/keys valid”
  and “reversed valid order” say “per later” rather than a final status, but they
  are explicitly non-conflict continuation cases.

## 6. P1-03 — CAS crash/recovery

- §7.8.3 defines closed journal states and a single-valued crash table; the
  earlier “prior or committed” alternatives were removed.
- **PARTIAL/P1:** The table assumes atomic journal-record writes and atomic CAS
  durability, but the storage model does not explicitly guarantee those
  properties. “During journal write = ABSENT” and “during CAS = PREPARED” depend
  on an unstated atomic-write/atomic-CAS assumption. Corrupt/partial records are
  handled by `CAS_JOURNAL_CORRUPT/INCOMPLETE`, but the minimum storage guarantee
  is not normative.
- Required remediation: state the required atomic-record-write and CAS-durability
  guarantee, or define the recovery protocol when only a non-atomic append store
  is available.

## 7. P1-04 — Application-envelope vectors

- §7.8.4 provides nonempty `{"amount":"1.00"}` and empty-object `{}` vectors.
- Independently reproduced with PyNaCl:
  - nonempty payload digest `ecd4beb0…`, signature `4f7a7a09…`;
  - empty object digest `44136fa3…`, signature `8ecb54d8…`.
- Both signatures and public key match the contract. Negative vectors modify
  context/state/payload/operation/domain/noncanonical serialization; each is
  REFUSED with the intended APP_ENVELOPE_* code.
- **PASS** for application-envelope coverage. Primitive RFC and application
  vectors are correctly distinguished.

## 8. P2-01 — Precedence pairs

- §7.8.5 defines total order 1..16, stop stages 1–4, accumulate 5–16, and the
  compact pair rule `primary=min(i,j)`, `retained={i,j}` when min>4, later
  execution only when min>4.
- **PASS** for the compact pair rule, but it inherits the §7.7.3 stage-9 code
  contradiction (P1-01).

## 9. RFC and application crypto reproduction

- RFC TEST 1 empty: PyNaCl public/signature match.
- RFC TEST 2 `72`: PyNaCl public/signature match.
- Application nonempty and empty-object: payload digests, envelope bytes, and
  signatures match §7.8.4.
- No fabricated cryptographic values found.

## 10. Prior regression

| Prior finding | Rev10 status |
|---|---|
| N38/N79 historical revocation | PASS |
| N48 explicit policy | PASS |
| N80 invariant semantics | PASS |
| N93–N98 | PASS |
| N114–N133 | PASS |
| Stage 9 exact mapping | PARTIAL (P1-01) |
| Signature conflicts | PASS |
| CAS crash/recovery | PARTIAL (P1-03) |
| Application envelope | PASS |
| Warning N35/N40 | PASS |
| ComponentResult | PASS |
| Invariant pass | PASS |
| N58 ordering | PASS |
| EV-015/N45 | PASS |
| V1–V18 | PASS |
| 344/232 exact sets | PASS |

## 11. Findings table

| ID | Severity | Finding | Evidence | Phase 2 blocker |
|---|---|---|---|---|
| P1-01 | P1 | §7.7.3 stage 9 still maps to `ROOT_SCHEMA_WRONG_TYPE/ROOT_INVALID_TIMESTAMP` while §7.8.1 uses `ROOT_TS_*` | §7.7.3 vs §7.8.1 | Yes |
| P1-03 | P1 | CAS table depends on unstated atomic journal-write/CAS durability guarantees | §7.8.3 | Yes |
| P2-01 | P2 | Signature continuation rows say “per later” rather than a final status | §7.8.2 | No |

## 12. False-QUALIFIED assessment

No production false-QUALIFIED path was found. N38/N79 refuse, N48 is the only
explicit policy qualification, N80 failures are REFUSED, and EV-015/N45 are
separated. P1-01/P1-03 are deterministic-implementation/contract-consistency
gaps, not a demonstrated qualification bypass.

## 13. Contract readiness

- Contract completeness: **PARTIAL**.
- Independent implementation reproducibility: **PARTIAL** (stage-9 contradiction,
  CAS storage assumption).
- Runtime implementation assurance: **NOT CLAIMED**.
- Production deployment assurance: **NOT CLAIMED**.

Residual risks: KMS/HSM, registry integrity, replay store, quarantine persistence,
runtime source wiring, calibration/approval artifacts.

## 14. Phase 2 status

**Phase 2 remains blocked** until P1-01 and P1-03 are resolved and independently
re-reviewed. No Phase 2 work was started; no files were modified; no commit or
push occurred.

**T20 PHASE 1 REVISION 10 — ELEVENTH INDEPENDENT ROLE B REVIEW COMPLETE**
