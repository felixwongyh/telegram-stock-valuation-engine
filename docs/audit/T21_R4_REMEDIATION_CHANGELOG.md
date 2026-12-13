# T21 REVISION 4 — REMEDIATION CHANGELOG

Revision: **R4**
Supersedes: R3 remediation changelog
Role B findings addressed: all fourth-review P0/P1/P2 findings
Authoritative subsystem: remediation status
Implementation authorization: **NONE**

## 1. Fourth-review remediation

| Finding | Status | Resolution |
|---|---|---|
| P0-1 POSIX semaphore bypass | RESOLVED IN DESIGN | Linux abstract Unix socket; Windows named mutex with ACL |
| P1-1 durable backup state | RESOLVED IN DESIGN | `backup_generations` REQUESTED before quiesce; `system_state.write_mode` |
| P1-1/P1-2 backup/GC race | RESOLVED IN DESIGN | membership committed before snapshot copy |
| P1-2 deletion recovery | RESOLVED IN DESIGN | DELETE_INTENT/QUARANTINED/UNLINKED/DELETED |
| P1-3 audit trust | RESOLVED IN DESIGN | Mode A local tamper evidence; no Mode B claim |
| P1-4 D3/D9 gate | OWNER DECISION REQUIRED | policy gate before raw capture; D3/D9 undecided |
| P2-1 adversarial tests | RESOLVED IN DESIGN | T-LOCK-06–10/T-BAK-03–06/T-GC-02/03/T-AUD-03/T-POL-01 |
| P2-2 Windows lock | RESOLVED IN DESIGN | Global mutex + explicit DACL/session rules |
| P2-3 completion marker | RESOLVED IN DESIGN | temp/fsync/rename/DB completion/recovery |

## 2. Cross-document consistency

| Check | Result |
|---|---|
| Lock identity consistent | Yes: Linux abstract socket / Windows mutex |
| No semaphore unlink path | Yes: abstract namespace; no pathname lock |
| Backup state durable before quiesce | Yes: T-B0 |
| Membership before copy | Yes: MEMBERSHIP_FROZEN before SNAPSHOTS_COPIED |
| GC deletion recoverable | Yes: intent/quarantine/unlink |
| Completion marker cannot validate incomplete backup | Yes: marker+DB hash match |
| Audit guarantee matches Mode A | Yes: no independent non-repudiation |
| D3/D9 before raw capture | Yes: R4-P2 precedes R4-P3 |
| Test IDs exist | Yes: canonical registry |
| Traceability complete | Yes: all findings mapped |
| FKs defined | Yes: schema |
| D1–D9 status | All UNDECIDED |
| D6 not hard-coded | Yes |
| Qualification persistence | T5; no false durable qualified result |
| No unsupported guarantee | Yes: limits stated |

## 3. Unresolved/limitations

- D1–D9 UNDECIDED; D1–D6 block implementation; D3/D9 block raw/sensitive modes.
- D3 vendor licensing unverified.
- No implementation/runtime evidence.
- Mode A cannot protect against privileged local rewrite.
- Multi-instance/network-mounted DB unsupported.
- Bit-for-bit determinism not claimed.

## 4. Forbidden actions

No source, tests, CI, dependencies, configuration, runtime, executable migrations,
README, original T21/R1/R2/R3, or Role B reports were modified. No commit, push,
merge, reset, rebase, cherry-pick, or force-update. T20 Revision 23 not started;
Phase 2 blocked; 50-stock test not started; implementation not authorized.

**T21 R4 REMEDIATION CHANGELOG COMPLETE.**
