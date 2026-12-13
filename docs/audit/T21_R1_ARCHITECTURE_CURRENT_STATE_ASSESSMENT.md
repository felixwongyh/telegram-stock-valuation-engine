# T21 REVISION 1 — CURRENT STATE ASSESSMENT

Revision: **R1**
Supersedes: `T21_ARCHITECTURE_CURRENT_STATE_ASSESSMENT.md` (original baseline)
Role B findings addressed: P1-1 (single-instance enforcement), P1-2 (SQLite
operational contract), P1-8 (retention/licensing visibility)
Implementation authorization: **NONE**

The original T21 current-state assessment remains the historical baseline. This
R1 document records the verified current state and the deployment assumptions that
R1 makes explicit.

## 1. Baseline

| Item | Value |
|---|---|
| Repository | `felixwongyh/telegram-stock-valuation-engine` |
| Branch | `agent/t18-a03-m5-phase1a-fix2` |
| HEAD | `0ffbb734cab70e0a1365a4e651bc723244e5fbff` |
| Production/audited HEAD | `b326a5587887b75165acf4f3c4285e44d8178c03` |
| Working tree | Pre-existing audit changes; T21 R1 documents added |

## 2. Verified current architecture

- `ValuationPipeline.run` is an in-process pipeline: provider → normalize →
  validate → classify → models → analysis → report string
  (`telegram_bot/telegram_bot.py:105-270`).
- Telegram handlers call the pipeline directly; no durable job state
  (`telegram_bot.py:375-402`).
- `main.py` exposes both `bot` and `demo`/`demo_fast` commands. There is no
  process-level lock preventing a CLI valuation from running concurrently with
  the bot (`main.py:64-150`).
- Yahoo/Treasury cache uses local JSON, temp file + `os.replace`, 4h TTL/freeze
  (`data/providers.py:260-306`, `1535-1585`).
- Shadow snapshots are local raw JSON + manifest, built by benchmark tooling, not
  the production pipeline (`data/shadow_snapshot.py:27-45`).
- No SQL database, job queue, delivery outbox, external CAS, anchor, identity
  ledger, or KMS/HSM dependency exists (`requirements.txt`, `requirements-ci.txt`).

## 3. Deployment boundary (R1 amendment)

Supported deployment combinations:

| Combination | Supported? |
|---|---|
| One application process; one or more DB connections | Yes |
| One application process; multiple concurrent valuation jobs | Yes, serialized by job worker |
| Bot process + CLI process on same DB | **No** |
| Two bot processes | **No** |
| Two workers/processes | **No** |
| SQLite DB on network-mounted filesystem | **No** |
| Multiple processes only reading a completed DB | No, unless read-only snapshot |

R1 requires a process-level exclusive lock before opening the DB. SQLite WAL
serializes database writers but does **not** make two application instances safe.
If the deployment environment cannot enforce one process per DB, implementation is
blocked (P1-1).

## 4. Current-state conclusion

The current system is a single-process, read-mostly valuation service with strong
in-process evidence gates but no durable run history. The R1 target adds a local
transactional store and explicit deployment enforcement; it does not add
distributed transaction infrastructure.

**T21 R1 CURRENT STATE ASSESSMENT COMPLETE.**
