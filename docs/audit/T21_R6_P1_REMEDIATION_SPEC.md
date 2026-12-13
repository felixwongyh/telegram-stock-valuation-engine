# T21 R6 — P1 REMEDIATION SPECIFICATION

Status: **DESIGN COMPLETE — NOT IMPLEMENTED**
Findings: N-03, N-04, N-05, N-06
Implementation authorization: **NONE**

## N-03 — Define `snapshot_refs`

### Root cause

R5 GC admission checks `snapshot_refs`, but the schema defines no such table.
The deletion predicate is unimplementable as written.

### Resolution

```sql
CREATE TABLE snapshot_refs (
  snapshot_id TEXT NOT NULL
    REFERENCES snapshot_manifest(snapshot_id),
  run_id TEXT NOT NULL
    REFERENCES valuation_runs(run_id),
  ref_kind TEXT NOT NULL
    CHECK (ref_kind IN ('run_input','input_manifest','report','audit','manual_hold')),
  created_at TEXT NOT NULL,
  PRIMARY KEY (snapshot_id, run_id, ref_kind)
);
CREATE INDEX snapshot_refs_by_snapshot ON snapshot_refs(snapshot_id);
```

Rules:

- A row is inserted in the same `BEGIN IMMEDIATE` transaction that creates the
  run/input binding.
- Reference insertion checks `snapshot_deletions.state = 'LIVE'` (or inserts a
  `LIVE` row first).
- A reference cannot be inserted for `DELETE_INTENT`, `QUARANTINED`, `UNLINKED`,
  `DELETED`, or `RECOVERY_REQUIRED`.
- `manual_hold` is owner-created and blocks deletion until removed explicitly.
- `snapshot_refs` is never deleted while the referenced run exists.

### Tests

- T-FK-02: insert reference to missing snapshot → FK violation.
- T-GC-15: reference to DELETE_INTENT → rejected.
- T-GC-16: reference to QUARANTINED → rejected.
- T-GC-17: reference to LIVE → accepted; GC denies.
- T-GC-18: manual_hold blocks GC.

### Acceptance

The GC query can be executed against a real table. No snapshot with any
`snapshot_refs` row can enter `DELETE_INTENT`.

## N-04 — Single protected write path

### Root cause

R5 says every protected write uses `BEGIN IMMEDIATE`, but no mechanism prevents a
future code path from using a deferred transaction or writing before reading
`write_mode`.

### Resolution

Create one module, `data/db_write.py`, with:

```python
def protected_write(conn, fn, *, allow_modes=("OPEN",)):
    conn.execute("BEGIN IMMEDIATE")
    try:
        mode = conn.execute(
            "SELECT write_mode FROM system_state WHERE id=1"
        ).fetchone()[0]
        if mode not in allow_modes:
            raise WriteBlocked(mode)
        result = fn(conn)
        conn.commit()
        return result
    except Exception:
        conn.rollback()
        raise
```

Rules:

- All T1/T2/T5/T6 writes call `protected_write()`.
- `BEGIN`, `COMMIT`, `ROLLBACK`, and direct `executescript()` are forbidden outside
  `data/db_write.py` by an AST/grep test.
- Backup transitions use `protected_write(..., allow_modes=("OPEN",))` for T-B0
  and a dedicated `admin_transition()` that also uses `BEGIN IMMEDIATE`.
- No raw SQLite connection is exposed to job/outbox/result/report code.
- A deferred transaction cannot be used because it has no API surface.

### Tests

- T-SQL-03: deferred transaction bypass is rejected by static check.
- T-SQL-04: write before `write_mode` read is rejected.
- T-SQL-05: `protected_write` rolls back on exception.
- T-SQL-06: all protected write call sites import only the helper.

### Acceptance

Static check finds zero raw write transactions outside `data/db_write.py`; all
protected writes fail with `WRITE_BLOCKED` when mode is not allowed.

## N-05 — Yahoo cache storage-policy compliance

### Root cause

`YahooFinanceProvider` writes `.cache` via temp+`os.replace`; no storage-policy
check exists. R5 says existing cache is quarantined but does not specify the
enforcement path.

### Resolution

- Add `StoragePolicyGate` with `can_persist(provider, data_class, purpose)`.
- `purpose` ∈ `cache`, `snapshot`, `backup`, `export`, `log`, `temp`.
- If D3/D9 is undecided or the provider is not approved:
  - do not write `.cache`;
  - do not read/trust existing raw cache;
  - process transiently in memory only if policy allows fetch.
- If policy blocks fetch, return `POLICY_BLOCKED` before provider call.
- Existing `.cache` files at startup: scan, classify, move to
  `.cache/quarantine/<timestamp>/`, write a report; never auto-delete.
- Cache writes use temp+`os.replace`, mode `0600`, and a policy decision ID in the
  sidecar metadata.

### Tests

- T-POL-05: D3 undecided → no `.cache` write.
- T-POL-06: D9 undecided and sensitive mode → `POLICY_BLOCKED`.
- T-POL-07: existing cache quarantined/reported, not trusted.
- T-POL-08: approved provider/cache writes atomically.
- T-POL-09: backup/export independently checked.

### Acceptance

No raw cache write or read occurs without an approved policy decision. Existing
raw files are quarantined/reported, not silently retained.

## N-06 — Filesystem allowlist

### Root cause

R5 says `statfs` allowlist but does not define the list or rejection behavior.

### Resolution

Supported native local filesystems only:

| Platform | Supported | Reject |
|---|---|---|
| Linux | ext4 (`0xEF53`), XFS (`0x58465342`), Btrfs (`0x9123683E`) | NFS (`0x6969`), SMB/CIFS (`0x517B`/`0xFF534D42`), FUSE (`0x65735546`), overlay (`0x794C7630`), tmpfs (`0x01021994`) |
| macOS | APFS (`0x1A` via `statfs`) | network/FUSE |
| Windows | NTFS only with D10 approved | non-NTFS; D10 undecided blocks |

At startup, before SQLite opens:

1. `statfs(db_parent)`.
2. If type not in allowlist → exit `UNSUPPORTED_FILESYSTEM`.
3. If allowlist call fails → fail closed.
4. Containers/network namespaces/multi-host are unsupported and must be
   documented; if detected, exit.

### Tests

- T-LOCK-26: ext4 accepted.
- T-LOCK-27: NFS/SMB/FUSE/overlay rejected before SQLite open.
- T-LOCK-28: `statfs` failure fails closed.
- T-LOCK-29: Windows without D10 rejected.

### Acceptance

No SQLite connection is opened on an unsupported filesystem. Unsupported
environments fail closed with a named error.

## P1 closure statement

N-03–N-06 are closed at the design level. No implementation or test execution is
claimed. D3/D9 and D10 remain owner-dependent.
