# T21 — REQUIREMENTS AND NECESSITY MATRIX

## 1. Purpose

This document challenges the T20 protocol assumptions. It separates:

- **A. Valuation correctness** — financial data, PIT, accounting, model math,
  qualification, uncertainty.
- **B. Application orchestration integrity** — durable runs, retries, duplicates,
  provider tracking, history, reproducibility, delivery.
- **C. Distributed transaction safety** — external CAS, fencing, anchors,
  identity ledgers, replication, KMS/HSM.

Solving C does not automatically improve A. The current product is a
single-instance valuation service whose external calls are provider reads and
Telegram delivery; it does not currently perform externally committed financial
transactions.

## 2. Capability necessity matrix

| Capability | Threat addressed | Actual workflow | Business consequence | Simpler alternative | Classification | Evidence | Unresolved question |
|---|---|---|---|---|---|---|---|
| Durable valuation-run record | Lost history; cannot reconstruct | `/val` → report | Cannot audit or reproduce a past valuation | SQLite table + immutable run row | **REQUIRED NOW** | No run table; `ValuationPipeline.run` returns string (`telegram_bot.py:105-270`) | Retention period? |
| Content hashes for input/output | Silent data/model drift | Provider/normalizer/model | Cannot distinguish data change from model change | SHA-256 canonical input/output payloads | **REQUIRED NOW** | Provenance exists but no run-level hash (`data/provenance.py`) | Canonical schema ownership |
| Raw input snapshot retention | Cache expiry/schema change | Provider/cache | Historical valuation not reproducible | Persist raw provider responses per run | **REQUIRED NOW** | Shadow writer exists but not production path (`data/shadow_snapshot.py`) | Vendor licensing/storage |
| Transactional local database | Crash during write; partial state | Run persistence | Corrupt/incomplete history | SQLite WAL + transactions | **REQUIRED NOW** | No DB dependency; JSON cache only (`requirements.txt`, `providers.py`) | SQLite vs Postgres if multi-instance |
| Durable job/run state | Crash/restart loses work | Telegram handler | Duplicate/unknown run state | DB job table with states | **REQUIRED NOW** | Handler calls pipeline directly (`telegram_bot.py:375-402`) | Job retention/GC |
| Provider-request tracking | Unknown provider outcome; rate limits | Yahoo/SEC/FMP/Treasury GETs | Blind retries; no diagnostics | DB request rows with request key/status | **REQUIRED NOW** | Cache only, no request table (`providers.py`) | Provider-specific retry policy |
| Idempotency key for user request | Duplicate Telegram retry | `/val` message | Duplicate reports | `(chat_id,message_id,command)` unique key | **REQUIRED NOW** | No key currently | Whether duplicate should return cached report |
| Telegram delivery outbox | Lost/partial delivery | `reply_markdown` chunks | User misses part of report | DB outbox + at-least-once send | **REQUIRED NOW** | No delivery record (`telegram_bot.py:353-402`) | Duplicate message tolerance |
| Immutable audit log | Qualification/warning loss | All gates | Cannot explain rejection | Append-only event table | **REQUIRED NOW** | Flags in memory only (`validator.py`, `reverse_dcf.py`) | Event schema/version |
| Backup/restore verification | Disk/DB corruption | Run/audit store | Lost history | SQLite backup + checksum verify | **REQUIRED NOW** | No DB yet | RPO/RTO targets |
| External CAS | Cross-instance conflicting writes | None in single instance | Duplicate/conflicting runs | Local DB transaction | **NOT REQUIRED NOW**; required before multi-instance external writes | No external CAS dependency (`requirements.txt`) | Will deployment ever be multi-instance? |
| Request fencing/terminal rejection | Delayed external write after timeout | None: provider calls are GETs; Telegram sends are tolerable duplicates | Premature reuse of a transaction identity | No external side-effect transaction; do not invent one | **NOT REQUIRED NOW** | No external write transaction exists | Future paid/order APIs? |
| External idempotency authority | Duplicate external operation | Provider GETs / Telegram | Duplicate reads/messages only | Local request key + provider retry | **NOT REQUIRED NOW** | No external mutation API | Future provider write API? |
| External anchor service | Stale/conflicting authoritative history | Local run DB | Cannot prove external authority | Local DB + immutable snapshots | **NOT REQUIRED NOW**; future only if external multi-party authority needed | No anchor service | Regulatory/audit requirement? |
| Append-only identity ledger | Permanent tx_id non-reuse | No transaction identity consumption | Over-engineering; no current identity reuse risk | `run_id` + unique DB key | **NOT REQUIRED NOW** | No tx_id lifecycle; run IDs can be UUIDs | Is a global transaction identity ever needed? |
| Multi-instance replication/fork handling | Split brain/duplicate workers | Single polling bot | Conflicting histories | Single writer; DB lock | **REQUIRED BEFORE MULTI-INSTANCE DEPLOYMENT** | Single-process assumption | Deployment scaling plan |
| KMS/HSM key custody | Signing key compromise | No signed records | No current signing requirement | Environment secrets + file permissions | **NOT REQUIRED NOW**; optional future | No signing/KMS dependency | Will records need non-repudiation? |
| Distributed job queue | Multi-worker scheduling | Single process | Duplicate/uneven work | DB job table | **NOT REQUIRED NOW**; required before multi-instance | No queue dependency | Worker count target |
| Provider circuit breaker/backoff | Rate limits/outage | Yahoo/SEC/FMP | Repeated failures | Local retry/backoff policy | **REQUIRED NOW** (basic) | Existing failure classification but no persistent policy (`data/providers.py`) | Provider-specific limits |

## 3. What is genuinely required now

1. A local transactional database (SQLite is sufficient for one process) with
   immutable `valuation_runs`, `run_inputs`, `run_results`, `provider_requests`,
   `delivery_outbox`, `audit_events`.
2. Raw input snapshot capture per run, with SHA-256 of raw and normalized data.
3. A canonical run record binding ticker, cutoff, data-as-of, provider/source,
   model/formula/config versions, assumptions, qualification, warnings, outputs,
   sensitivity, hashes, errors/retries.
4. DB-backed job state and idempotency for user requests.
5. Telegram delivery outbox and acknowledgement state.
6. Backup/restore verification.
7. Basic provider retry/backoff and unknown-outcome recording.

## 4. What is not currently justified

- External CAS / anchor service.
- Terminal request fencing.
- Global append-only identity ledger.
- KMS/HSM.
- Multi-instance replication/fork protocol.
- Distributed job queue.

These are **not required for a single-instance read-only valuation service**.
They become relevant only if the product adds externally committed mutations,
multiple writers, regulated non-repudiation, or multi-instance deployment. A
future design must state the trigger explicitly rather than adopting T20 by
default.

## 5. Valuation correctness requirements (separate from orchestration)

| Requirement | Current evidence | Gap |
|---|---|---|
| PIT cutoff enforced | `data/pit_contracts.py`, `pit_cutoff_resolver.py` | Optional in production ReverseDCF unless context supplied |
| Evidence qualification | `analysis/valuation_qualification.py`, ReverseDCF gate | Production path may omit context; must be recorded as unqualified |
| Data provenance | `data/provenance.py`, `algorithm_versions.py` | Not bound into a run record |
| No false SOLVED | solver statuses + eligibility gate (`models/reverse_dcf.py`) | Needs run-level output hash and replay |
| Qualification transparency | report reason codes/warnings | No immutable warning history |
| Historical reproducibility | partial raw cache/shadow snapshots | No run binding |

## 6. Unresolved questions

1. Is the production deployment single-instance permanently, or will multiple
   bot workers share a database?
2. What retention period is required for raw vendor responses and valuation runs?
3. Are vendor redistribution/licensing constraints compatible with storing raw
   provider payloads?
4. Must historical valuations be externally non-repudiable (signing/KMS)?
5. Will the product ever call an external write API (orders, paid data mutation)?
6. What RPO/RTO is acceptable for run history and audit records?
7. Should duplicate `/val` return the prior run or create a fresh run?

**T21 REQUIREMENTS AND NECESSITY MATRIX COMPLETE.**
