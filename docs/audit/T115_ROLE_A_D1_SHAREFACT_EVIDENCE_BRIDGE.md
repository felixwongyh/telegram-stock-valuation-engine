# T115 — Role A: D1 ShareFact→Evidence Provenance Bridge

Implements Phase **D1 only**: an additive, share-specific provenance bridge from the
accepted Phase C producer to the T93 `build_share_count_evidence` trust boundary.
Baseline `agent/t18-a03-m5-phase1a-fix2` @ `fd99f4f`. Rule:
**宁可少一只 SOLVED，也不能多一只错误的 SOLVED.**

> Note: the evidence module is `analysis/share_count_evidence.py` (not `data/`).

## 1. Repository integrity & hashes

- HEAD `fd99f4f` (unchanged). Preflight hashes matched T112 exactly.
- Changed/added:
  - `analysis/share_evidence_bridge.py` `06bf8b71…` (new)
  - `analysis/share_count_evidence.py` `b69e123e…` (D1 minimum additive; see §5)
  - `tests/test_t115_share_evidence_bridge.py` `d06bc51a…` (new, 27)
- Trust-boundary **byte-identical**: `analysis/share_fact_producer.py` `cc834614…`,
  `analysis/share_observation_composer.py` `4d6d5919…`, `data/filing_share_extractor.py`
  `eb474a27…`, `data/share_count_engine.py` `ed19a68a…`,
  `analysis/sec_evidence_ingestion.py` `c20f994c…`,
  `analysis/evidence_context_builder.py` `b1cdfa67…`, `telegram_bot.py` `e4403721…`.

## 2. Existing contracts (reconfirmed)

- Phase C: `ComposedShareProvenance.marker=None` default; minted only by
  `_mint_composed_share_provenance`; `verify` requires all 7 identity args and recomputes
  the observation + fact digests. `produce_share_facts` constructs only (no mint).
- T93: `ShareFactProvenance` (marker `_SHARE_FACT_PROVENANCE_MARKER` default) + `verify`
  requiring a genuine T66 upstream with a matching **financial** composition obs.
  `_trusted_provenance` previously branched only on `ShareFactProvenance`.
- `build_share_count_evidence` requires a trusted fact (semantic checks → `_trusted_provenance`).

## 3. New bridge contract & trust lifecycle

```python
bridge_share_fact(phase_c_fact, *, cik, accession, payload_sha256, form, period,
                  instance_url, availability, basis, scope,
                  target_ticker=None, target_share_class=None) -> ShareFact   # raises ValueError on failure
```

Three distinct trust states:
- **A. Phase C source-origin** — `bridge_share_fact` verifies it via
  `trusted_share_provenance(phase_c_fact, **complete_identity)`.
- **B. Evidence-layer** — `BridgedShareFactProvenance` (marker `None` default; minted only
  by `_mint_bridged_provenance` inside `bridge_share_fact`, after A passes).
- **C. Evidence qualification** — the existing `build_share_count_evidence` gate (D1 does
  not touch the valuation/qualification builder).

`BridgedShareFactProvenance.verify(fact, *, basis, scope, cik, availability,
target_ticker, target_share_class)`:
1. marker check;
2. `_dimensions_trust_ok(fact)`;
3. `phase_c.verify(fact, <pc identity>)` — re-runs the **full Phase C chain** against the
   live fact (recomputes both Phase C digests);
4. caller `cik`/`availability` bound to the Phase C identity;
5. re-derives the T93 `_fact_digest(fact, basis, scope, cik, pc.availability, target_*)`
   from the live fact + caller declaration and compares (`hmac.compare_digest`).

`bridge_share_fact` mints the fact digest with the **same** basis/scope/target the caller
declares at `build_share_count_evidence` time, so the declaration is bound to the fact.

## 4. Files changed

- `analysis/share_evidence_bridge.py` (new): `BridgedShareFactProvenance`,
  `bridge_share_fact`, `_mint_bridged_provenance`, `_same_instant`.
- `analysis/share_count_evidence.py` (minimal additive): `_trusted_provenance` gains an
  explicit `BridgedShareFactProvenance` branch (the `ShareFactProvenance` branch is
  unchanged); `_BASIS_TO_CALIBER` extended with the Phase C caliber strings.
- `tests/test_t115_share_evidence_bridge.py` (new, 27).

## 5. Evidence builder integration

`_trusted_provenance` now has two **explicit, type-specific** branches:
`ShareFactProvenance` (unchanged) and `BridgedShareFactProvenance` (D1); any other type
fails closed. No caller-controlled flag; callers cannot select a permissive branch.

**Caliber reconciliation (necessary, additive):** the Phase C composer emits calibers
`period_end_dei`/`period_end_common`/`period_end_issued`/`weighted_avg_basic`/
`weighted_avg_diluted`, while T93 `_BASIS_TO_CALIBER` expected `period_end`/`weighted_basic`/
`weighted_diluted`. `_BASIS_TO_CALIBER` now accepts both sets (the period-end vs
weighted-average distinction is preserved per basis; the old strings still pass). This is
the minimum additive change for a genuine Phase C fact to pass; it does not weaken the
provenance gate (still `_trusted_provenance`-gated) and does not alter the financial path.

## 6. Positive tests (7)

Genuine Phase C producer output passes the bridge; the bridged provenance verifies against
the exact fact; filing identity + payload digest unchanged (`sha256(bytes)`); availability
+ dimensions unchanged; `build_share_count_evidence` accepts the genuine bridged fact
(`qualified=True`, `reasons=()`); fabricated fact refused (no Phase C provenance); wrong
scope refused (`CLASS_SCOPE_UNSUPPORTED`). Genuine path uses the real authenticated Phase C
ingestion with a controlled raw-byte transport (no fetch-wrapper mock).

## 7. Negative adversarial tests (20)

Fabricated ShareFact (no Phase C provenance); direct `ComposedShareProvenance` (marker
None); direct `BridgedShareFactProvenance` (marker None); transplanted Phase C provenance;
wrong CIK; wrong accession; wrong payload digest; wrong URL/form; wrong availability; wrong
metric; wrong caliber; wrong dimensions; wrong class identity; modified value; modified
unit; cross-filing bridged transplant; legacy untrusted ShareFact; fake T66 upstream;
wrong declared target_share_class; financial `ShareFactProvenance` branch unchanged. Each
asserts `ValueError` or `_trusted_provenance(...) is False` (no bare `except`).

## 8. Mutation results (12/12 caught; restored)

M1 skip Phase C verification · M2 valid marker default · M3 skip marker check · M4 skip
fact-digest recompute · M5 skip observation digest · M6 skip accession · M7 skip payload
digest · M8 skip availability · M9 skip caliber · M10 skip dimensions · M11 skip metric ·
M12 weaken T93 financial branch. Each failed its intended test; restored hashes verified
(`06bf8b71…` / `b69e123e…` / `cc834614…`).

## 9. Regression & Ruff

- Focused: **303 passed**.
- Top-level: **3518 passed / 21 skipped**.
- Stress (excl t10): **165 / 1**; t10: **18** → stress **183 / 1**.
- Audit: **1673 passed / 3 skipped**.
- **Total: 5374 passed / 25 skipped / 0 failed** (3518 + 183 + 1673).
- Ruff (`E4,E7,E9,F`) on all changed files → **All checks passed.**

## 10. T93 financial compatibility

The `ShareFactProvenance` branch of `_trusted_provenance` is byte-identical in behavior
(T93/T95/T97/T82/T86/T88 tests pass). A fabricated `ShareFactProvenance` (upstream None)
still fails closed. `_BASIS_TO_CALIBER` keeps the old caliber strings.

## 11. Limitations / blockers

- D1 is the evidence-layer bridge only; valuation qualification (`build_qualification_context`)
  is unchanged (D4). No production caller; no Telegram/router/SOLVED wiring.
- `bridge_share_fact` and `build_share_count_evidence` must be called with the **same**
  basis/scope/target/availability declaration (the fact digest binds them); a mismatch fails
  closed.
- Not addressed in D1 (separate blockers): amended-filing supersession, ADR/depositary
  shares, split adjustment (per §9 of the task — no accounting assumptions added).

## 12. Authorization status

This is D1 implementation only. **Independent Role B review is required.** Until accepted:

- Phase B: **INDEPENDENTLY ACCEPTED**
- Phase C producer: **INDEPENDENTLY ACCEPTED**
- Phase D D1 bridge: **IMPLEMENTED, PENDING INDEPENDENT REVIEW**
- D2–D6: **NOT AUTHORIZED**
- Genuine positive qualification path: **NOT AVAILABLE**
- Production qualification wiring: **NOT AUTHORIZED**
- Production readiness: **BLOCKED**
- M5: **PROHIBITED**
