# T21 — SIXTH INDEPENDENT ROLE B R5 SCOPE-RESET REVIEW

## A. Repository integrity

| Item | Value |
|---|---|
| Repository | `felixwongyh/telegram-stock-valuation-engine` |
| Branch | `agent/t18-a03-m5-phase1a-fix2` |
| HEAD | `0ffbb734cab70e0a1365a4e651bc723244e5fbff` |
| Production/audited HEAD | `b326a5587887b75165acf4f3c4285e44d8178c03` |
| Worktree | Pre-existing audit changes preserved; sixth review report added |

Independently recalculated hashes:

| Document | SHA256 | Match |
|---|---|---|
| PERSONAL_DEPLOYMENT_SCOPE_RESET | `5a0689e8f4ef8e8a7a1c9cada6ef2ce75e378dcc2644e5dca8afe4c1530397a4` | Yes |
| PERSONAL_DEPLOYMENT_OWNER_DECISION_REGISTER | `29773e8c5ffe6b0543ca1ccb50e66348c7419d95c20d28f186c96ada753d0e0b` | Yes |
| PERSONAL_DEPLOYMENT_RISK_REGISTER | `6b8d35abd6868da72f75bc45d539836a200bf346f1fe414c26467f21abffbccf` | Yes |
| REQUIREMENT_TRACEABILITY_MATRIX | `93e82e9d2fe40a4a8e780f0f2345872a72890b1d156cd28530d9de96dbd56e5a` | Yes |
| ARCHITECTURE_CHANGELOG | `803b7d161df94a763721af959291dc716531cf0698b0e211ac7fdfa9234169cd` | Yes |
| Prior R5 owner register | `83ed678349fa7bf93bc120175733dc9d9f963c08d22ab21c7576c6cd32a1c11a` | Unchanged |
| Fifth review | `5dde105b4e1832a798de2cfc469adc6ea0bbf807c02290f868b21b3e7d7bb5c1` | Unchanged |

No baseline discrepancy.

## B. Overall verdict

# ACCEPT WITH REQUIRED AMENDMENTS

The personal-use direction is proportionate and substantially better scoped than
the enterprise R4 package. However, the scope reset reuses legacy decision IDs with
new meanings, and several essential controls are named but not specified precisely
enough for implementation. Implementation remains blocked.

## C. Deployment model assessment

The personal single-user model is explicit and defensible:

- One owner, one machine, one local SQLite DB, one active instance.
- Multi-host, multi-tenant, public SaaS, network FS, multi-container shared DB,
  hostile-admin protection, HSM/KMS, external anchors, multi-region DR are out of
  scope.

**Gap:** R5 says unsupported configurations “must be explicitly excluded,” but does
not specify detection/rejection. Declaring a configuration unsupported is not the
same as proving the application rejects it. This is acceptable for a personal
single-host contract only if the limitation is explicit and the application does
not claim support; the acceptance text should state that unsupported configurations
are not detected automatically.

## D. Fifth-review P0/P1 disposition

| Finding | Technical defect | R5 disposition | Status | Blocking? |
|---|---|---|---|---|
| P0-1 | Linux abstract socket netns bypass | Remove netns/container support; host-local lock | **OUT OF SUPPORTED SCOPE — JUSTIFIED WITH RESIDUAL RISK** | No, if contract explicit |
| P1-5 | TOCTOU/fork lock | Retain R-02; no exact mechanism | **PARTIALLY ADDRESSED** | Yes |
| P1-6 | Writer drain/quiesce | Retain R-11; `BEGIN IMMEDIATE` named only | **PARTIALLY ADDRESSED** | Yes |
| P1-7 | GC/backup race | Retain R-04; no exact ordering | **PARTIALLY ADDRESSED** | Yes |
| P1-8 | Deletion recovery | Retain R-12; matrix referenced, not included | **PARTIALLY ADDRESSED** | Yes |
| P1-9 | D3/D9 policy gate | Owner decisions; no complete storage inventory | **PARTIALLY ADDRESSED** | Yes |
| P2-4 | Windows ACL | Simplify; D10 absent from PD1–PD9 | **SIMPLIFIED WITH RESIDUAL RISK** | No if Windows excluded |
| P2-5 | Marker | Retain R-03; no marker protocol | **PARTIALLY ADDRESSED** | Yes |
| P2-6 | Tests | Defer implementation; specs not carried | **DEFERRED** | No for architecture, yes for implementation |

## E. Data integrity assessment

- **SQLite:** R-01 names WAL/FULL/FK/recovery but does not specify exact settings,
  transaction boundaries, integrity-check cadence, or backup interaction. P1.
- **Writer admission:** R-11 names `BEGIN IMMEDIATE + write_mode` but does not
  define admission SQL, quiescence transition, zero-writer predicate, or failure
  recovery. P1.
- **Backup/snapshot:** R-03/R-04 require consistency and ordering but do not define
  generation lifecycle, membership timing, interrupted-backup recovery, or
  DB/filesystem reconciliation. P1.
- **GC:** R-12 references a matrix but the scope reset does not include it. P1.
- **Reproducibility:** R-05 requires R-1/R-2/R-3 but does not enumerate persisted
  inputs, versions, assumptions, warnings, or qualification outcomes. P1.
- **Qualification:** R-06 is mandatory but blocking/warning conditions and
  persistence state are not defined. P2.

## F. D3/D9 assessment

D3 (vendor licensing/raw retention) and D9 (encryption-at-rest) preserve their
legacy meanings in the companion register. However:

- No complete storage-path inventory is present in the five R5 documents.
- Raw versus derived data, cache, temp, shadow, logs, migration, snapshots,
  backups, and exports are not fully mapped to policy decisions.
- D3/D9 remain unresolved and evidence-based; personal use is not treated as
  automatic permission.
- D9 encryption evidence is blocking for sensitive storage.

P1: the policy gate cannot be implemented from this package without a path
inventory and exact fail-closed behavior.

## G. Owner decision assessment

**Material conflict:** the scope-reset classification table uses D1–D9 with new
meanings:

- D1 deployment topology, D2 single-instance mechanism, D3 provider storage,
  D4 backup, D5 recovery, **D6 snapshot/historical retention**, D7 local
  encryption, **D8 local audit integrity**, D9 raw/sensitive storage.

The prior authoritative register defines:

- **D6 duplicate `/val`**, **D8 future external write API**, D7
  signing/non-repudiation, D9 encryption-at-rest.

The companion register correctly uses PD1–PD9 and maps legacy IDs, but the scope
reset table does not. This creates an ambiguous implementation contract. P1.

Unresolved/blocking decisions: PD1–PD6, PD9; PD7 for sensitive storage; PD8
conditional; legacy D6 remains undecided; legacy D8 is out of scope.

## H. Classification and traceability

Independently recalculated from the table:

| Category | Reported | Actual | Match |
|---|---:|---:|---|
| MUST RETAIN | 12 | 12 | Yes |
| SIMPLIFY | 5 | 5 | Yes |
| DEFER | 2 | 2 | Yes |
| REMOVE FROM CURRENT SCOPE | 4 | 4 | Yes |
| OWNER DECISION | 9 | 9 | Yes |
| BLOCKING — REQUIRES EVIDENCE | 3 | 3 | Yes |

Arithmetic is correct. However, **legacy D6 and D8 are not classified in the
scope-reset table**; D6 appears only in the companion mapping/traceability, and D8
is marked out of scope only in the companion. This is a traceability gap. P2.

## I. Findings by severity

### P0

None.

### P1

| ID | Finding | Required amendment |
|---|---|---|
| R6-P1-1 | D1–D9 redefinition conflicts with authoritative legacy register | Use PD1–PD9 consistently in all R5 documents; never reuse legacy D1–D9 for new meanings |
| R6-P1-2 | Unsupported netns/container configs declared but not detected | State explicitly that they are not auto-detected; exclude them from supported contract; do not claim rejection |
| R6-P1-3 | R-02 host-local lock lacks exact mechanism/lifecycle | Specify lock primitive, acquisition, crash/stale/reboot/fork behavior, second-instance failure |
| R6-P1-4 | R-11 writer admission lacks exact SQL/transactions | Define `BEGIN IMMEDIATE`, write_mode read, QUIESCING/QUIESCED, zero-writer predicate, recovery |
| R6-P1-5 | R-03/R-04 backup/GC lack exact ordering | Define generation lifecycle, membership before copy, GC barrier, interrupted-backup recovery |
| R6-P1-6 | R-12 deletion matrix not in scope package | Include or reference exact DB/file/quarantine matrix and idempotent recovery |
| R6-P1-7 | R-05 reproducibility lacks field inventory | Enumerate inputs, observations, timestamps, assumptions, versions, config, warnings, qualification, outputs |
| R6-P1-8 | D3/D9 storage-path inventory incomplete | Add complete path inventory and POLICY_BLOCKED behavior; keep D3/D9 unresolved |

### P2

| ID | Finding | Required amendment |
|---|---|---|
| R6-P2-1 | Legacy D6/D8 missing from scope classification | Add explicit rows/mapping |
| R6-P2-2 | Risk register has UNKNOWN likelihood/impact but no acceptance gate | Add owner acceptance criteria for each risk |
| R6-P2-3 | Exact requested owner-register filename occupied | Keep companion; document filename conflict |
| R6-P2-4 | R-06 qualification conditions underspecified | Define blocking/warning conditions and persistence |
| R6-P2-5 | R-08 job reliability simplification lacks replacement guarantee | Define single-process idempotency/retry/recovery |

### INFORMATIONAL

- Personal-use scope reset is directionally correct and proportionate.
- No runtime/test evidence exists; no implementation claim.
- All five hashes match the reported values.

## J. Authorization status

- **R5 architecture acceptance:** ACCEPT WITH REQUIRED AMENDMENTS; not accepted as-is.
- **Implementation authorization:** NONE.
- **T21 Phase 2 authorization:** NONE.
- **50-stock validation authorization:** NONE.

## K. Final conclusion

R5 correctly removes enterprise complexity that is not justified by a personal
single-user deployment and retains the essential correctness categories. It is not
yet implementation-ready because legacy decision IDs are redefined, unsupported
configurations are declared rather than detected, and the retained controls are
named without the exact SQL, lock, backup/GC, deletion, and reproducibility
contracts needed to implement them. The architecture direction is acceptable; the
specification needs bounded amendments before implementation.
