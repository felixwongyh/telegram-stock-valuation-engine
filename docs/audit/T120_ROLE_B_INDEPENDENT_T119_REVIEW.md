# T120 — Role B Independent Audit: T119 D1 Final Acceptance & D2–D6 Gap Design

**Role:** Independent Reviewer (Role B). Read-only. No production/test files changed.
**Governing rule:** 宁可少一只 SOLVED，也不能多一只错误的 SOLVED.

---

## 1. Repository integrity

- Branch `agent/t18-a03-m5-phase1a-fix2`; **HEAD `fd99f4f`**.
- T119 protected hashes **match**: bridge `06bf8b71…`, `share_count_evidence` `b69e123e…`, T115 test `3b4047ad…` (changed from `d06bc51a…` — the G1 amendment).
- Upstream baseline **intact**: `share_fact_producer` `cc834614…`, `share_observation_composer` `4d6d5919…`, `filing_share_extractor` `eb474a27…`, `share_count_engine` `ed19a68a…`, `sec_evidence_ingestion` `c20f994c…`, `evidence_context_builder` `b1cdfa67…`, `telegram_bot` `e4403721…`. T119 docs present. `git status` shows accumulated uncommitted work vs the old HEAD (expected; hashes match the T119 baseline). No destructive git; no commit/push.

---

## 2. Part A — D1 independent verdict: **ACCEPT**

- **D1 code unchanged** from T116 (`bridge_share_fact`/`BridgedShareFactProvenance` `06bf8b71…`; `_trusted_provenance` D1 branch `b69e123e…`). So all T116 findings stand: Phase C origin genuine (`bridge_share_fact` requires `trusted_share_provenance` with all 7 identity args; fabricated fact → ValueError); `BridgedShareFactProvenance.verify` re-runs the full Phase C `pc.verify` (both digests) + re-derives the T93 `_fact_digest`; `marker` defaults None; T93 `ShareFactProvenance` branch unchanged; unknown types → False.
- **G1 amendment independently verified.** `TestG1ReadSideSubstitution` (T115 test L251) exists — a bridged provenance whose embedded `phase_c` is substituted with a *different accession* must lose trust. **M1 mutation re-run (skip read-side `pc.verify`): now 1 failed** (previously survived in T116) — G1 genuinely detects the M1 read-side substitution defect. Restored `06bf8b71`.
- **M4 non-exploitable**: `_trusted_provenance` independently calls `_dimensions_trust_ok(fact)` before the D1 branch, so the bridge's own dimensions check is defense-in-depth.
- **Qualification isolation**: `build_share_count_evidence` sets `qualified=True` only after all semantic checks + `_trusted_provenance`; D1 establishes evidence trust (A/B), not valuation Qualification (C). No false-trust / false-SOLVED path found.

## 3. Part B — D2–D6 design, verified against source

| Claim | Source evidence | Verdict |
|---|---|---|
| `build_share_count_evidence` not wired to production | only `__all__` (L649) + docstrings; no production caller | **CONFIRMED** |
| `bridge_sec_evidence` not wired to production | only `__all__` (sec_evidence_bridge.py:311); `build_qualification_context` does not import `bridge_sec_evidence`/`ingest_sec_evidence` | **CONFIRMED** |
| `CanonicalMetric` has no share metric | members: revenue/operating_income/…/debt/cash only (metric_reconciliation.py:40-79) | **CONFIRMED** |
| `build_qualification_context` signature | `(…, qualified_snapshot, observations, mappings, target_cik, target_ticker, target_share_basis)`; default `target_share_basis="ttm"` | **CONFIRMED** |
| `qualify_valuation_inputs` requires revenue + shares + FCF | required = `("revenue","shares_outstanding","free_cash_flow")`; missing → `MISSING_EVIDENCE` (valuation_qualification.py:523-560) | **CONFIRMED** |
| D2 alone cannot yield positive qualification | revenue + FCF would remain `MISSING_EVIDENCE` | **CONFIRMED** |

The five distinct states (genuine SEC ShareFact → bridged Share Evidence → canonical valuation facts → qualified valuation inputs → production SOLVED) are not conflated in the design; the D1 gate, the `build_share_count_evidence` gate, and `qualify_valuation_inputs` remain separate.

## 4. Part C — D2 authorization boundary

T119's proposed D2 = pure `ShareFact → Evidence` adapter (`facts["shares_outstanding"]`), no minting, no wiring, preserving metric/caliber/scope/dimensions/availability/value/provenance, accepting only a `ShareCountEvidence(qualified=True)` whose provenance verifies. Against the Part C criteria: clear I/O contract ✔; reuses D1 ✔; no caller-fabricated trusted provenance ✔ (D1 rejects); no label defaults ✔ (adapter preserves the caliber/basis from the evidence — no "ttm" default in D2 itself); no PIT/identity/dimensions/unit/semantic bypass ✔ (D1 + `build_share_count_evidence`); cannot independently qualify ✔ (`qualify_valuation_inputs` needs revenue+FCF); no Telegram/Router/Dashboard/SOLVED wiring ✔; focused tests feasible ✔.

**D2 is safe to authorize as a separate next task**, with one forward constraint: when D2/D4 supply `build_qualification_context`, the caller must pass the evidence-derived `target_share_basis` explicitly rather than rely on the `"ttm"` default (that default is a D4 concern, not a D2 defect).

## 5. Part D — Financial Evidence blocker: **CONFIRMED**

- `bridge_sec_evidence` has **no production caller** (only `__all__`); `build_qualification_context` does not consume it. There is no production `SecIngestionResult` (revenue/FCF financial facts) reaching the qualification context.
- `qualify_valuation_inputs` requires `revenue` and `free_cash_flow`; a share-count-only path (D2–D6) cannot produce a positive Qualification.
- The financial-ingestion wiring is a **separate** production-readiness blocker (outside the share-count Phase D) and must be resolved before any positive SOLVED path.

## 6. Tests / Ruff (reconciled)

- Focused T115+T112+T110+T108+T93+T95+T97: **145 passed** (T115 now 28 with the G1 test).
- Full suite: `[a-m]` 772/19; `[n-z]` 2747/2 (=3519 top-level, +1 for G1); stress 183/1; audit 1673/3 → **5375 passed / 25 skipped / 0 failed**.
- Ruff `E4,E7,E9,F` clean on the three T115 files.

## 7. Remaining gaps / disagreements with T119

- **No material disagreement.** T119's D1-final-acceptance, the D2–D6 gap analysis, the D2 recommendation, and the Financial Evidence blocker are independently reproduced against source.
- Minor forward-looking note (not a defect): `build_qualification_context`'s `target_share_basis="ttm"` default must be overridden explicitly in D4 so a period-end share count is never silently labeled `ttm`.

## 8. Final status

- **D1: independently verified** (final accepted; G1 catches M1; M4 non-exploitable).
- **D2 design: safe to authorize separately** (with the explicit `target_share_basis` forward constraint for D4).
- **D3–D6: not authorized.**
- **Financial Evidence production wiring: verified ABSENT** (separate blocker).
- **Qualification Builder / Router / Telegram / Dashboard: not authorized.**
- **Production SOLVED: not authorized.**
- **M5: PROHIBITED.**
- **Production readiness: BLOCKED.**

No production source or tests were modified; nothing committed. D2 is not implemented. Await separate owner authorization.

**Report SHA256:** `e90068738827dc7fbe21f5b4c25d68b87a25f0395fb177eaf43d62ac848c35c1`
