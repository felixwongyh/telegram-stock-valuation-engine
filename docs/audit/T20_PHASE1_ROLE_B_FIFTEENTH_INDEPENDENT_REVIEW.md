# T20 PHASE 1 REVISION 14 — FIFTEENTH INDEPENDENT ROLE B REVIEW

## Formal verdict

# ACCEPT WITH CONDITIONS — PHASE 2 REMAINS BLOCKED

Revision 14 closes the identity/commit hash construction at the field and vector
level, adds nine distinct CAS codes, and defines permanent tx_id non-reuse.
ID-1–ID-4 reproduce exactly; 353 rows/241 codes are exact; V1–V18 and historical
requirements remain preserved.

Material P1 gaps remain in Canonical JSON V1 edge rules, committed-result digest
construction, and durable enforcement of permanent tx_id non-reuse after restore/
rollback. Legacy aggregate CAS codes also remain visible in legacy tables.

Phase 2 remains blocked.

## 1. Target and integrity

| Item | Value |
|---|---|
| Repository | `felixwongyh/telegram-stock-valuation-engine` |
| Branch | `agent/t18-a03-m5-phase1a-fix2` |
| HEAD | `0ffbb734cab70e0a1365a4e651bc723244e5fbff` |
| Production/audited HEAD | `b326a5587887b75165acf4f3c4285e44d8178c03` |
| Revision 14 SHA256 | `3ec3c6a363fa2ddda61f54c507a6fa6e2fc3ef83198910d0b9b46f525d257041` |
| Rev14 readiness SHA256 | `0f490a57ffb6bf9abb32632491cb1664641b5bd50c715ba06c250ffc761b7ef3` |
| Fourteenth review SHA256 | `c870b0477e688f6179210ddda2697b0f8d4c1a9c01421dba4d4ceeff2453e173` |

No source, test, runtime gate, CI, contract, or prior artifact was modified.

## 2. Matrix/registry reconciliation

| Check | Result |
|---|---|
| Matrix rows | **353** |
| Unique IDs | **353** |
| Registry codes | **241** |
| Matrix codes | **241** |
| Missing/extra/duplicate | **0** |
| New rows N157–N165 | **9** |
| New CAS codes | **9** |
| V1–V18 | **18** |
| Historical 344 rows preserved | PASS |

## 3. P1-01 — Canonical identity and commit hashes

### 3.1 Canonical JSON V1

§7.11 specifies UTF-8/no BOM, NFC, UTF-8 byte-order key sorting, no whitespace,
duplicate/unknown rejection, integer-only numbers, lowercase booleans, explicit
null policy, array-order preservation, and no trailing bytes.

**PARTIAL/P1:** It does not fully specify:

- string escaping, slash escaping, control-character encoding, surrogate
  handling, or invalid-surrogate rejection;
- whether duplicate-key rejection occurs before or after NFC;
- maximum lengths/resource limits;
- canonicalization behavior for escaped versus literal Unicode.

Two JSON libraries can produce different canonical bytes for control characters
or surrogate inputs while both claim to follow §7.11. Required remediation:
define these rules explicitly or select a fully specified canonical JSON profile.

### 3.2 Identity digest

Fields are exact: `schema_version`, `tx_id`, `operation_domain`,
`expected_version`, `payload_digest`, `authorization_digest`,
`intended_transition`, `tenant_id`. `identity_digest = SHA-256("UVE:identity:1\0"
|| canonical_bytes)`. **PASS** for the field set and domain separation.

### 3.3 Commit hash

Commit fields: `commit_schema_version`, `identity_digest`, `previous_version`,
`new_version`, `tx_id`, `committed_result_digest`, `previous_commit_hash`.
`commit_hash = SHA-256("UVE:commit:1\0" || canonical_bytes)`. **PASS** for the
field set and ordering.

**P1:** `committed_result_digest` is defined as SHA-256 of “canonical committed
result”, but the committed-result schema/canonicalization is not defined. Two
implementations can bind different result bytes to the same commitment.

### 3.4 ID-1–ID-4 reproduction

Independently recomputed with Canonical JSON sorted-key/no-whitespace bytes and
SHA-256:

| Vector | identity_digest | commit_hash | Result |
|---|---|---|---|
| ID-1 base | `30644064…` | `8055380f…` | MATCH |
| ID-2 auth change | `e05fe96a…` | `153d1c03…` | MATCH |
| ID-3 payload change | `35d2e92d…` | `d2c1e115…` | MATCH |
| ID-4 tenant change | `e2870b2b…` | `d22a4d1a…` | MATCH |

The vectors reproduce; the edge-rule gaps above are separate from the vector
values.

## 4. P1-02 — Exact CAS classification

§7.12.1 defines nine distinct codes:

`CAS_UNCOMMITTED`, `CAS_COMMITTED_SAME`, `CAS_COMMITTED_DIFFERENT_TX`,
`CAS_REPLAY_OLD`, `CAS_VERSION_MISMATCH`, `CAS_VERSION_EXHAUSTED`,
`CAS_UNAVAILABLE`, `CAS_CORRUPT`, `CAS_READ_AFTER_WRITE_MISMATCH`.

Each has an exact final status, commitment state, retry permission, and quarantine
behavior. N157–N165 map one-to-one.

**PARTIAL/P2:** §7.8.3 and §7.10.1 retain legacy aggregate labels
(`CAS_STALE_CONCURRENT`, `CAS_REPLAY`, `CAS_STORE_PARTIAL`) in historical tables.
The text says §7.12.1 is normative, but the legacy rows still show terminal
statuses. They should be explicitly marked `NOT_APPLICABLE`/descriptor-only or
removed from normative tables.

## 5. P2-01 — Permanent tx_id lifecycle

§7.12.2 states UUIDv4, 122-bit entropy, global qualification namespace, permanent
non-reuse, permanent committed-history/replay retention, journal/quarantine
retention, compaction restrictions, backup/restore preservation, and fail-closed
missing history.

**PARTIAL/P1:** The durable enforcement mechanism after restore/rollback is not
defined. If a backup predates a committed tx, or a rollback restores an older CAS
ledger, the old tx_id may not be present; UUIDv4 entropy alone does not enforce
permanent non-reuse. Required remediation: define a permanent non-reuse tombstone/
commitment-history record that survives restore/rollback, or fail closed when the
ledger’s completeness cannot be proven.

## 6. Regression and preservation

V1–V18, R13-01–R13-11, RFC 8032 TEST 1/TEST 2, application-envelope vectors,
N35/N40, N38/N79, N48, N80, N93–N98, N114–N156, ComponentResult,
`INVARIANT_PASS`, N58, EV-015/N45, stage-9 exact codes, and Signature
continuation outcomes remain preserved. **PASS**.

## 7. Findings table

| ID | Severity | Finding | Evidence | Phase 2 blocker |
|---|---|---|---|---|
| P1-01 | P1 | Canonical JSON V1 omits string escaping/control/surrogate/duplicate-after-NFC/length rules | §7.11.1 | Yes |
| P1-02 | P1 | `committed_result_digest` canonical result schema is undefined | §7.11.3 | Yes |
| P1-03 | P1 | Permanent tx_id non-reuse lacks durable enforcement across restore/rollback | §7.12.2 | Yes |
| P2-01 | P2 | Legacy aggregate CAS codes remain visible in historical tables | §7.8.3/§7.10.1 | No |
| P2-02 | P2 | Resource limits/max lengths for canonical inputs unspecified | §7.11.1 | No |

## 8. Contract readiness

- Contract completeness: **PARTIAL**.
- Independent implementation reproducibility: **PARTIAL**.
- Runtime implementation assurance: **NOT CLAIMED**.
- Production storage/KMS/HSM compliance: **NOT CLAIMED**.

Residual risks: KMS/HSM, registry integrity, replay store, quarantine persistence,
runtime source wiring, calibration/approval artifacts.

## 9. Phase 2 status

**Phase 2 remains blocked** until P1-01, P1-02, and P1-03 are resolved and
independently re-reviewed. No Phase 2 work was started; no files were modified; no
commit or push occurred.

**REVISION 14 FIFTEENTH INDEPENDENT REVIEW — ACCEPT WITH CONDITIONS — PHASE 2 REMAINS BLOCKED.**
