# T117 — Role A: Close T116 G1 Read-Side Phase C Provenance Substitution Test Gap

Test-only amendment: a regression test proving a `BridgedShareFactProvenance` cannot
retain trust when its embedded Phase C provenance is substituted with provenance from a
**different SEC filing accession**. No production source changed. Rule:
**宁可少一只 SOLVED，也不能多一只错误的 SOLVED.**

## 1. Preflight

- Branch `agent/t18-a03-m5-phase1a-fix2`; HEAD `fd99f4f` (unchanged).
- Hashes verified before editing: `analysis/share_evidence_bridge.py` `06bf8b71`,
  `analysis/share_count_evidence.py` `b69e123e`, `tests/test_t115_share_evidence_bridge.py`
  `d06bc51a`; protected upstream `analysis/share_fact_producer.py` `cc834614`,
  `analysis/share_observation_composer.py` `4d6d5919`, `data/filing_share_extractor.py`
  `eb474a27`, `data/share_count_engine.py` `ed19a68a`,
  `analysis/sec_evidence_ingestion.py` `c20f994c`,
  `analysis/evidence_context_builder.py` `b1cdfa67`, `telegram_bot/telegram_bot.py`
  `e4403721`. All matched; no discrepancy.

## 2. Exact file changed

- `tests/test_t115_share_evidence_bridge.py` — `d06bc51a` → `3b4047ad` (added one test +
  fixture imports). **Only this file changed.**
- Production source **byte-identical** (bridge `06bf8b71`, evidence `b69e123e`, all
  protected upstream hashes unchanged).

## 3. Test added and adversarial scenario

`TestG1ReadSideSubstitution::test_substituted_different_accession_rejected`:

1. Genuine fact A (accession `…000123`) from the authenticated fixture → `bridge_share_fact`
   → assert it is **trusted** (`_trusted_provenance(...) is True`).
2. Genuine fact B from a **different accession** (`…000456`) with the **same cik and
   availability** (re-patch `_get_latest_filings` + clear `_MEM` + re-run the real producer).
3. Non-mutating substitution: `replace(b.provenance, phase_c=PC_B)` → `replace(b,
   provenance=...)`; fact A content and bridge declarations unchanged.
4. Assert `_trusted_provenance(tampered, ...) is False`; assert the original `b` is still
   `True`.
5. Assert `build_share_count_evidence(tampered, ...)` refuses with
   `qualified is False` and `"UNTRUSTED_PROVENANCE" in reasons` (no bare-exception assertion).

## 4. Why this exercises the read-side Phase C verification

Fact B deliberately shares the **cik** and **availability** with fact A, so the bridge's
`cik` check, `availability` check, and `_fact_digest` (which uses `pc.availability` and
fact A's own accession) all **pass** for the substituted object. The only remaining guard
is the read-side `pc.verify(...)` call — which recomputes the Phase C fact digest from the
live fact (accession `…000123`) and compares it to `PC_B.fact_digest` (accession
`…000456`) → mismatch. Thus the test isolates exactly the T116 M1 guard.

## 5. M1 mutation result

Temporary M1 (skip `pc.verify` in `BridgedShareFactProvenance.verify`) applied to a
backup/restore copy of `analysis/share_evidence_bridge.py` (never left altered):

- **M1 applied** → G1 test **FAILED** for the intended assertion:
  `AssertionError: assert True is False` at
  `_trusted_provenance(tampered, ...) is False` — i.e. the substituted different-accession
  provenance was wrongly trusted.
- **Restored** (`06bf8b71` re-verified) → G1 test **passed**.

G1 therefore detects M1.

## 6. Focused / regression results

- G1 test alone: **1 passed** (unmutated).
- Full `tests/test_t115_share_evidence_bridge.py`: **28 passed** (27 prior + G1).
- Phase C + T93 suites (T108/T110/T112/T106/T93/T95/T97/T82/T86/T88): **236 passed**.
- Top-level: **3519 passed / 21 skipped**.
- Stress (excl t10): **165 / 1**; t10: **18** → stress **183 / 1**.
- Audit: **1673 passed / 3 skipped**.
- **Total: 5375 passed / 25 skipped / 0 failed** (3519 + 183 + 1673).

## 7. Ruff

`ruff check --select E4,E7,E9,F tests/test_t115_share_evidence_bridge.py` → **All checks
passed.**

## 8. Final status of G1

**G1 CLOSED — PENDING INDEPENDENT ROLE B REVIEW**

## 9. Limitations

- G2 (optional defense-in-depth duplication) not implemented — not authorized.
- T116 findings reported accurately: M1 **survived the previous suite** (this test now
  catches it); M2 caught; M3 caught; M4 survived but non-exploitable (second dimensions
  gate); deeper mutations **not independently reproduced** here.
- D1 remains **ACCEPT WITH REQUIRED AMENDMENTS** until Role B reviews this G1 closure; this
  task does not claim D1 finally accepted. No D2–D6 / Telegram / qualification / SOLVED /
  M5 work. Production readiness remains **BLOCKED**.
