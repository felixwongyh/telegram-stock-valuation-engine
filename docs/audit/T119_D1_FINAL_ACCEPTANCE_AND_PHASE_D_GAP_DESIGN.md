# T119 — D1 Final Acceptance & Phase D (D2–D6) Integration Gap Design

Read-only assessment. No production source, tests, prior reports, CHANGELOG or integration
code modified; only this report + T119_PROGRESS added. Rule:
**宁可少一只 SOLVED，也不能多一只错误的 SOLVED.**

## Preflight

- Branch `agent/t18-a03-m5-phase1a-fix2`; HEAD `fd99f4f` (unchanged).
- Hashes verified: `analysis/share_evidence_bridge.py` `06bf8b71`,
  `analysis/share_count_evidence.py` `b69e123e`, `tests/test_t115_share_evidence_bridge.py`
  `3b4047ad`; protected upstream `analysis/share_fact_producer.py` `cc834614`,
  `analysis/share_observation_composer.py` `4d6d5919`, `data/filing_share_extractor.py`
  `eb474a27`, `data/share_count_engine.py` `ed19a68a`,
  `analysis/sec_evidence_ingestion.py` `c20f994c`,
  `analysis/evidence_context_builder.py` `b1cdfa67`, `telegram_bot.py` `e4403721`.
- T118 deliverables present: `docs/audit/T118_ROLE_B_INDEPENDENT_G1_CLOSURE_REVIEW.md`
  (`e904d5cb`, 6580 B), `docs/audit/T118_PROGRESS.md` (`3c4d9c3d`, 1283 B).

---

# PART A — D1 Final Acceptance

## Reconciliation of T115 / T116 / T117 / T118

| Criterion | Evidence (verified against source/tests, not just reports) | Status |
|---|---|---|
| Phase C origin verification intact | `share_fact_producer.py` `cc834614` (unchanged); `trusted_share_provenance` recomputes observation + fact digests | PASS |
| Bridged read-side verification intact | `share_evidence_bridge.py` `06bf8b71`; `BridgedShareFactProvenance.verify` calls `pc.verify` (`grep "if not pc.verify("` = 1) | PASS |
| T93 provenance semantics unchanged | `share_count_evidence.py` `b69e123e`: `_trusted_provenance` `ShareFactProvenance` branch preserved (482); D1 branch additive (491) | PASS |
| T66 financial path isolated | `ShareFactProvenance` requires genuine T66 upstream; D1 branch is a distinct type | PASS |
| Qualification a separate trust state | `build_share_count_evidence` (Evidence) ≠ `build_qualification_context`/`qualify_valuation_inputs` (valuation) | PASS |
| G1 independently accepted | T118 verdict **ACCEPT** | PASS |
| M1 now detected by G1 | T118 reproduced: mutated `3ff7b991` → G1 fails `assert True is False` at `_trusted_provenance(tampered, ...) is False`; restored `06bf8b71` → passes | PASS |
| M4 survived but non-exploitable (second dimensions gate) | documented in T116/T117/T118 | PASS (accurate) |
| No material false-trust / false-SOLVED | T116/T118 found none | PASS |
| Production integration absent | no caller of `bridge_share_fact`/`build_share_count_evidence`/`BridgedShareFactProvenance` in telegram/main/data/models/reporting/simulation/forecasts/valuation/context-builder/final-qualification (`grep` → none) | PASS |

Deeper mutation coverage beyond M1–M4 is **not** claimed as independently reproduced.

## Verdict

**D1 FINAL ACCEPTED — IMPLEMENTATION AND REQUIRED G1 AMENDMENT INDEPENDENTLY VERIFIED.**

D1 acceptance does **not** authorize D2. D2–D6 remain NOT AUTHORIZED.

---

# PART B — D2–D6 Read-Only Integration Gap Design

## Architecture map (verified)

- Evidence (share count): `build_share_count_evidence(fact, basis, scope, …)` →
  `ShareCountEvidence(qualified, value, unit, caliber, scope, dimensions, cik, accession,
  availability, reasons)`. **No production caller.**
- Evidence (financial): `bridge_sec_evidence(SecIngestionResult, cutoff, expected_cik, …)` →
  `BridgeResult` (canonical financial observations/mappings; `qualified=False` always).
  **No production caller** (tests only, `test_t64_sec_evidence_bridge.py`).
- Context: `build_qualification_context(data, *, ticker, cutoff, qualification_context,
  qualified_snapshot, observations, mappings, target_cik, target_ticker, target_share_basis)`
  → `EvidenceBuildResult(status, context, snapshot, reasons)`. No evidence → `UNAVAILABLE_NO_EVIDENCE`.
  Currency hard gate `SUPPORTED_CURRENCIES = frozenset(CURRENCY_RISK_FREE_RATES)`.
- `ValuationEvidenceContext` (`valuation_qualification.py:486`): `facts` (name→observation),
  `mappings`, `derived`, `share_basis`, `share_concept`, `currency`, `source_records`,
  `valuation_input_digest`.
- `qualify_valuation_inputs` requires **`revenue`, `shares_outstanding`, `free_cash_flow`**
  (`shares_outstanding` from `context.facts`, FCF from `context.derived["free_cash_flow"]`).
- `CanonicalMetric` (`metric_reconciliation.py:40`) has **no share metric** (revenue…debt/cash only).
- `ComposedObservation` (`sec_concept_mapping_composer.py:252`) already carries share
  extensions (`period_start`, `availability`, `dimensions`, `caliber`, `scope`,
  `target_ticker`, `target_share_class`) — "additive; default empty for financial metrics".
- Telegram: `build_qualification_context(data, ticker, cutoff)` (no observations) →
  `UNAVAILABLE_NO_EVIDENCE`; models run with `qualification_context=None`.
- Report-time: `final_qualification` revalidates via `build_qualification_context(...)` →
  `breakdown["evidence_qualification"]` (`UNAVAILABLE_NO_EVIDENCE` today).

## Binding gaps

1. **No share metric in `CanonicalMetric`** → a `ShareCountEvidence` cannot become a context
   `facts["shares_outstanding"]` observation. (The `ComposedObservation` schema is ready;
   the metric enum is not.)
2. **`ShareCountEvidence` has no consumer** → the D1-bridged fact never reaches the context.
3. **Financial ingestion not wired** (`bridge_sec_evidence` no production caller) →
   `revenue`/`free_cash_flow` facts cannot be produced in production.
4. **No PIT/conflict integration** of share facts with the context cutoff / cross-source.
5. **No report-time revalidation** of share evidence (none wired).
6. **No positive end-to-end qualification** path.

## D2–D6 task design

### D2 — Evidence assembly (ShareFact → Evidence adapter)  ← recommended next
- **Objective:** map a `ShareCountEvidence` (D1-bridged, genuine) into a context share fact
  (`facts["shares_outstanding"]`) preserving metric/caliber/scope/dimensions/availability/
  value/provenance, without production wiring.
- **Reuse:** `ComposedObservation` share extensions; `_trusted_provenance` (already gates the
  fact); `_fact_digest`; `ShareBasis`/`ShareScope`.
- **Missing:** a share metric in `CanonicalMetric` (or a share-specific fact type); an
  adapter function `share_count_evidence_to_observation(...)`.
- **Files likely:** `analysis/metric_reconciliation.py` (add share metric — additive),
  new adapter in `analysis/` (or `share_count_evidence.py`), `tests/`.
- **Trust boundaries:** adapter is pure (no minting); it must only accept a
  `ShareCountEvidence(qualified=True)` whose provenance verifies; never fabricate a metric.
- **Deps:** D1 (done). **Tests:** positive (genuine → observation with exact
  caliber/scope/dimensions/availability); negative (refused evidence, wrong metric, mutated
  value/caliber/dimensions, non-qualified evidence → rejected).
- **Acceptance:** a genuine bridged fact yields a share observation that a context can hold;
  no production wiring. **Required before M5:** yes (prerequisite for D4).

### D3 — PIT / conflict integration
- **Objective:** validate the share observation against the context cutoff/availability and
  cross-source conflict rules (T106/T107), deterministic ordering (T108).
- **Reuse:** `qualify_fact`/`qualify_valuation_inputs`, `FilingAvailabilityPolicy`,
  T106 conflict + T107 cross-accession logic.
- **Missing:** share-specific PIT/conflict wiring into `qualify_fact`.
- **Files likely:** `analysis/valuation_qualification.py`, `analysis/share_count_evidence.py`,
  `tests/`.
- **Trust boundaries:** availability ≤ cutoff; conflicting calibers/accessions refused; no
  silent "latest wins".
- **Deps:** D2. **Tests:** stale availability, cutoff mismatch, conflict, ordering.
- **Acceptance:** a share fact that violates PIT/conflict is `MISSING_EVIDENCE`/refused.
  **Required before M5:** yes.

### D4 — Qualification-context integration
- **Objective:** assemble share (D2/D3) + financial (`bridge_sec_evidence`) evidence into a
  `ValuationEvidenceContext` → `QUALIFIED`; extend `build_qualification_context` to accept
  share evidence.
- **Reuse:** `build_qualification_context`, `qualify_valuation_inputs`, `bridge_sec_evidence`.
- **Missing:** share-evidence parameter + assembly; **and** a production financial ingestion
  (`SecIngestionResult`) — a **separate blocker** (see below).
- **Files likely:** `analysis/evidence_context_builder.py`, `analysis/valuation_qualification.py`,
  `analysis/sec_evidence_bridge.py`, `tests/`.
- **Trust boundaries:** currency gate; target cik/ticker/basis binding; no implicit
  qualification from trusted provenance; context fingerprint.
- **Deps:** D2, D3, financial ingestion. **Tests:** positive (both evidence present → QUALIFIED),
  negative (missing share/financial, currency mismatch, cik/ticker conflict, stale).
- **Acceptance:** a fully-evidenced stock → `QUALIFIED`. **Required before M5:** yes.

### D5 — Report-time revalidation
- **Objective:** `final_qualification` revalidation consumes the same evidence context; no
  stale qualification reuse (digest/fingerprint).
- **Reuse:** `final_qualification` revalidation path (already calls `build_qualification_context`).
- **Missing:** share-evidence propagation into the revalidation inputs.
- **Files likely:** `analysis/final_qualification.py`, `tests/`.
- **Trust boundaries:** report-time digest must match execution-time; mismatch → unqualified.
- **Deps:** D4. **Tests:** mutated evidence between run and report → revalidation fails; stale
  snapshot → refused.
- **Acceptance:** dashboard/report qualification revalidated against the actual executed
  evidence. **Required before M5:** yes.

### D6 — Positive end-to-end qualification
- **Objective:** a genuine SEC-sourced stock → QUALIFIED → SOLVED, with the full chain.
- **Reuse:** all of D1–D5 + financial ingestion.
- **Missing:** end-to-end wiring (Telegram/router/dashboard/SOLVED) — **NOT AUTHORIZED**.
- **Files likely:** `telegram_bot.py`, `models/router.py`, `reporting/dashboard.py`.
- **Trust boundaries:** no false SOLVED; fail-closed at every stage.
- **Deps:** D1–D5 + financial ingestion. **Tests:** positive e2e + adversarial (each stage
  failing → no SOLVED).
- **Acceptance:** zero reproducible false-SOLVED; positive path only with full evidence.
  **Required before M5:** yes (but M5 PROHIBITED).

## D2 recommendation

**Recommended D2 = Evidence assembly (ShareFact → Evidence adapter).** Rationale:
- It is the **smallest** self-contained prerequisite (no production wiring, testable in
  isolation) and the **necessary** precondition for D3/D4.
- It is **not** "next label by default": the adapter is the actual missing data
  representation (no share metric in `CanonicalMetric`), without which the D1-bridged fact
  can never enter the context.
- It is **not** "ingestion consumption" (that is a production-wiring step) nor "context
  integration" (D4) nor "cross-source identity consistency" (D3).

**Explicitly outside D2:** D3 (PIT/conflict), D4 (context integration), D5 (revalidation),
D6 (e2e), all production wiring, and the financial ingestion blocker.

## Separate blocker (outside D2–D6)

`bridge_sec_evidence` has **no production caller** — no production `SecIngestionResult`
(revenue/FCF financial facts). `qualify_valuation_inputs` requires `revenue` and
`free_cash_flow`, so a **positive** qualification (D6) is **not achievable** by D2–D6 (share
count) alone. This financial-ingestion wiring is a **separate** production-readiness blocker
(not part of the share-count Phase D) and must be resolved before any positive SOLVED path.

## Safety principles preserved by the design

No fabricated Evidence provenance; no caller-controlled trust minting; PIT availability/cutoff
consistency; correct share metric/caliber distinctions; currency hard gate; dimensions and
share-class consistency; no implicit qualification from trusted provenance; no stale
qualification reuse; report-time revalidation; no false SOLVED. A trusted source ≠
valuation-qualified data.

---

# Status

- **D1: FINAL ACCEPTED** (implementation + required G1 amendment independently verified).
- **D2–D6: NOT AUTHORIZED** (D2 recommended next; not implemented).
- Qualification Builder / Router / Telegram / Dashboard / Production SOLVED wiring: **NOT AUTHORIZED**.
- **M5: PROHIBITED.**
- **Production readiness: BLOCKED.**

No production source or tests modified. Stop and await separate authorization.
