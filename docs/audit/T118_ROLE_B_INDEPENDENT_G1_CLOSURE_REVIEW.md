# T118 — Role B Independent Review: T117 G1 Closure

Independent, read-only audit of T117's test-only amendment and whether it genuinely closes
T116 G1 (read-side Phase C provenance substitution). No production source, tests, T115/T116/
T117 reports, CHANGELOG or integration code modified. Rule:
**宁可少一只 SOLVED，也不能多一只错误的 SOLVED.**

## 1. Repository integrity & hashes

- Branch `agent/t18-a03-m5-phase1a-fix2`; HEAD `fd99f4f` (unchanged).
- Verified: `analysis/share_evidence_bridge.py` `06bf8b71`, `analysis/share_count_evidence.py`
  `b69e123e`, `tests/test_t115_share_evidence_bridge.py` `3b4047ad`; protected upstream
  `analysis/share_fact_producer.py` `cc834614`, `analysis/share_observation_composer.py`
  `4d6d5919`, `data/filing_share_extractor.py` `eb474a27`, `data/share_count_engine.py`
  `ed19a68a`, `analysis/sec_evidence_ingestion.py` `c20f994c`,
  `analysis/evidence_context_builder.py` `b1cdfa67`, `telegram_bot/telegram_bot.py`
  `e4403721`. All matched; no discrepancy.

## 2. Files inspected

- `tests/test_t115_share_evidence_bridge.py` — `TestG1ReadSideSubstitution`, helpers
  `_ident_from_prov`, `_bridged`, `_evidence`.
- `analysis/share_evidence_bridge.py` — `BridgedShareFactProvenance.verify` (line 73,
  `pc.verify` at 96), `bridge_share_fact`, `_mint_bridged_provenance`.
- `analysis/share_count_evidence.py` — `_trusted_provenance` (456; `ShareFactProvenance`
  branch 482, `BridgedShareFactProvenance` branch 491), `_fact_digest` /
  `_fact_binding_payload`.
- `analysis/share_fact_producer.py` — `trusted_share_provenance`, `ComposedShareProvenance`,
  `_share_fact_digest` / `_observation_digest`.
- `tests/test_t108_share_fact_producer.py` — `_genuine`, `_setup_transport`, `_FakeTransport`.

## 3. Independent G1 test analysis

Verified against the actual source (not the test name):

1. Fact A via the genuine Phase C path — `_bridged` → `_genuine` → real
   `ingest_share_facts("X", cutoff, client=_FakeTransport(_XML))` (only SEC **network**
   responses mocked via `_setup_transport`: `IdentityResolver`, `_get_latest_filings`,
   `_fetch_json`; the real authenticated fetch, SHA256 check, host/path + identity
   validation, parser, composer and provenance mint all execute).
2. Fact A bridged via the real `bridge_share_fact(...)`.
3. Original `_trusted_provenance(b, ...) is True`.
4. Fact B via the genuine Phase C path (`_genuine_b`: re-patch `_get_latest_filings` to
   filing B, clear `_MEM`, real `ingest_share_facts`).
5. `pc_b.accession != pc_a.accession` (`…000456` vs `…000123`).
6. `pc_b.cik == pc_a.cik` (`320193`) and `pc_b.availability == pc_a.availability`.
7. Non-mutating substitution: `replace(b, provenance=replace(b.provenance, phase_c=pc_b))`.
8. `tampered.accession_number == b.accession_number` (fact A + declarations unchanged).
9. Original remains trusted (step-4 second assert `is True`).
10. Substituted object rejected (step-4 first assert `is False`).
11. `_trusted_provenance(tampered, ...) is False`.
12. `build_share_count_evidence(tampered, ...)` → `qualified is False` and
    `"UNTRUSTED_PROVENANCE" in reasons` (reason asserted, not a bare exception).

Why the read-side `pc.verify` is the deciding guard: fact B shares cik + availability, so the
bridge's `cik` check, `availability` check and `_fact_digest` (uses `pc.availability` and
fact A's own accession) all pass for the substituted object; only `pc.verify` (Phase C fact
digest: accession A1 vs `PC_B.fact_digest` B1) rejects it.

## 4. M1 mutation reproduction (independent, non-destructive)

Procedure: backed up `analysis/share_evidence_bridge.py` to `/tmp`; replaced the read-side
`if not pc.verify(...): return False` block with `if False: return False`; ran the G1 test;
restored from backup; re-verified the hash. No destructive git operation used.

| State | Bridge hash | G1 result |
|---|---|---|
| Original | `06bf8b71` | **1 passed** |
| M1 (skip `pc.verify`) | `3ff7b991` | **1 failed** — `AssertionError: assert True is False` at `_trusted_provenance(ShareFact(...), ...) is False` (step 4) |
| Restored | `06bf8b71` | **1 passed** |

The failure is the **intended** security assertion: with `pc.verify` skipped, the
substituted different-accession provenance is wrongly trusted (`True`). Not caused by a
dependency/fixture/other-assertion error. Post-run: `grep "if False"` = 0; `if not
pc.verify(` present = 1; bridge hash `06bf8b71` restored.

## 5. Regression results (independently executed)

- G1 alone: **1 passed**.
- Full `tests/test_t115_share_evidence_bridge.py`: **28 passed**.
- Phase C + T93 (T108/T110/T112/T106/T93/T95/T97/T82/T86/T88): **236 passed**.
- Top-level (`tests/`, excl stress+audit): **3519 passed / 21 skipped**.
- Stress: excl t10 **165 / 1**; t10 **18** → **183 / 1**.
- Audit: **1673 passed / 3 skipped**.
- **Aggregate: 5375 passed / 25 skipped / 0 failed** (3519 + 183 + 1673).

All match T117's reported results. Partitions are disjoint (top-level excludes stress/audit;
stress and audit run separately) — no double counting.

## 6. Ruff

`ruff check --select E4,E7,E9,F` on bridge/evidence/T115 → **All checks passed.**

## 7. Coverage gaps / defects

- None material. The G1 test deliberately uses a same-cik/same-availability different-
  accession fact B — the precise residual gap only `pc.verify` catches; different-cik and
  different-availability substitutions are already covered by `test_wrong_cik` /
  `test_wrong_availability`.
- G2 (optional defense-in-depth duplication) not implemented — not required.
- Historical mutation accuracy preserved: M1 survived the T116 suite (now targeted by G1);
  M2/M3 caught by T116; M4 survived but non-exploitable (second dimensions gate); deeper
  mutations not independently reproduced in this task.

## 8. Formal verdict

**ACCEPT**

Rationale: G1 tests real Phase C provenance substitution; different-accession provenance is
rejected; original remains trusted; the M1 mutation causes the intended trust assertion to
fail; the restored implementation passes; no production source or protected file changed.

## 9. Next-step restrictions

- G1: **INDEPENDENTLY ACCEPTED**.
- D1: **eligible for final acceptance** (final acceptance is a separate step; not granted
  by this audit).
- D2–D6, Qualification Builder, Router, Telegram integration, Production SOLVED wiring:
  **NOT AUTHORIZED**.
- M5: **PROHIBITED**.
- Production readiness: **BLOCKED**.

Role B added audit documentation only; no production source, tests, prior reports,
CHANGELOG or integration code modified.
