# T64 — ROLE A: SEC EVIDENCE-TO-QUALIFICATION BRIDGE (IMPLEMENTATION)

**Role:** Role A implementation. **Not** live wiring. **No** commit / push / merge / PR / deploy.
**Governing rule:** 宁可少一只 SOLVED，也不能多一只错误的 SOLVED.

**Status:** T64 implementation complete — pending independent Role B review.
Production Readiness **BLOCKED** · Live wiring **NOT AUTHORIZED** · Production signer
**NOT PROVISIONED** · TTM/BS ingestion **INCOMPLETE** · M5 **PROHIBITED** · G-7 **untouched**.

---

## 1. Baseline repository and working-tree state

| Item | Value |
|---|---|
| Branch | `agent/t18-a03-m5-phase1a-fix2` |
| HEAD | `b85f8dd97f2edc395eef647b8cf97b9501b20e50` |
| Shallow | `true` |
| Working tree at start | clean |
| Baseline tests | 4,922 passed / 26 skipped / 0 failed (T62) |

> **External rebase note (not performed by T64):** the reflog shows the T47–T62 commit was
> rebased onto `af56b55` (`b24cca3` → `b85f8dd`) at 2026-12-14 16:42 UTC, ~11h **before**
> this T64 session. The rebase changed **6 test files only** (assertion edits, not by T64):
> `tests/stress/test_t05_market_regime.py`, `tests/stress/test_t11_regression.py`,
> `tests/test_false_solved_prevention.py`, `tests/test_non_finite_chain.py`,
> `tests/test_reporting_integrity_repair.py`, `tests/test_share_class_basis_gate.py`.
> All T64 verification below ran on `b85f8dd` + the T64 working tree; the 6 rebase-changed
> files were re-run and pass (252 passed together with the T64 suite).

Preserved T61/T62 controls: source-independence boundary, mandatory tz-aware cutoff,
M3 composer refusals, debt-family guard, annual reconciliation, `qualified` structurally
False. `analysis/sec_concept_mapping_composer.py`, `analysis/evidence_context_builder.py`,
`analysis/final_qualification.py` were **not modified**.

---

## 2. Bridge input / output contract

New module `analysis/sec_evidence_bridge.py`:

```python
bridge_sec_evidence(
    result: SecIngestionResult, *,
    cutoff: datetime,                 # tz-aware (mandatory)
    expected_cik: str | None = None,  # target issuer CIK from the valuation data
    ticker: str | None = None,        # carried as metadata; bound downstream
    currency: str | None = None,      # expected reporting currency
) -> BridgeResult
```

`BridgeResult` (frozen) fields:

| Field | Meaning |
|---|---|
| `status: BridgeStatus` | one of the controlled statuses (see §5) |
| `observations: Mapping[str, Any]` | `annual:<metric>:<period_iso>` → `FilingFactObservation` |
| `mappings: Mapping[str, Any]` | same keys → `MappingDecision` (the actual M3 decision) |
| `annual_metrics: Tuple[str, ...]` | metrics actually bridged |
| `currency` / `ticker` / `cik` / `accession` / `cutoff` | bound identity metadata |
| `independent: bool` | mirrors `result.independent` (only `True` on success) |
| `reasons` / `refusals` | diagnostic + preserved composer refusal codes |
| `qualified` (property) | **always `False`** |
| `evidence_ready` (property) | `status is EVIDENCE_BRIDGED_UNQUALIFIED` |

The `observations`/`mappings` key shape is exactly what the canonical annual-history
control consumes (`analysis/evidence_context_builder.py::_reconciliation_context` builds
the identical `annual:<metric>:<period>` shape; `_annual_sec_observations` parses it).

---

## 3. How mappings are derived

`SecIngestionResult` now exposes the M3 `CompositionResult` additively
(`composition` field, populated by `ingest_sec_evidence`). The bridge iterates
`composition.accepted` (each a `ComposedObservation` carrying `.metric`, `.fact`
(`FilingFactObservation`), and `.decision` (`MappingDecision`)) and, for the six forecast
drivers (the five `MATERIAL_INPUTS` + `change_in_nwc`), emits:

- `observations[f"annual:{metric}:{period_end}"] = obs.fact`
- `mappings[f"annual:{metric}:{period_end}"] = obs.decision`

No mapping is invented: the `MappingDecision` is the composer's own decision object.
Unknown/ambiguous concepts never appear in `composition.accepted`, so they are never mapped.

---

## 4. How source independence is preserved

The bridge refuses unless `result.independent is True`. `independent` is set only by the
production construction path (`client=None` → internal `SecEdgarClient`). A caller-supplied
client (test seam / provider replay) yields `independent=False` → `SOURCE_NOT_INDEPENDENT`.
`reconciled=True, independent=False` is also refused (independence is checked **before**
reconciled status). The bridge does not add any way to mint signing authority and does not
touch `SecIngestionResult.qualified` (still structurally `False`).

**Documented limitation (unchanged from T62 §6):** the bridge trusts the `independent` flag
on the `SecIngestionResult`; a caller who hand-constructs a result (or class-level
monkeypatches the production transport) can forge it in-process. The bridge is **not** a new
authority boundary — it preserves the existing one.

---

## 5. How incomplete / invalid evidence is refused

`BridgeStatus` (all fail-closed, `qualified=False`):

| Status | Trigger |
|---|---|
| `CUTOFF_INVALID` | cutoff missing / naive / non-datetime; or a fact's availability is after the cutoff |
| `SOURCE_NOT_INDEPENDENT` | `result.independent is not True` |
| `NOT_RECONCILED` | `result.status is not EVIDENCE_READY_UNQUALIFIED` |
| `NO_COMPOSITION` | the M3 composition is absent |
| `DEBT_REFUSED` | `debt_selection_ok is False` |
| `MAPPING_REFUSED` | a **material** metric was refused by the composer |
| `INCOMPLETE_ANNUAL_EVIDENCE` | a required material metric is missing (never zero-filled) |
| `MISSING_PROVENANCE` | an observation lacks cik/accession/period/filed/sha256/unit |
| `MISSING_AVAILABILITY` | an observation has no availability instant |
| `IDENTITY_MISMATCH` | an observation's CIK ≠ result CIK, or `expected_cik` ≠ result CIK |
| `CURRENCY_MISMATCH` | mixed/missing units, or unit ≠ expected currency |
| `DUPLICATE_OBSERVATION` | the same metric+period appears twice (cross-accession conflict) |

No zero-fill, no provenance fabrication, no silent metric substitution.

---

## 6. Can the existing context builder validate the bridge output?

Two distinct layers, both using existing canonical controls:

1. **Annual six-driver reconciliation (ACCEPTS).** `reconcile_annual_history_for_context(
   data, SimpleNamespace(facts=bridge.observations))` reconciles all six drivers against the
   provider annual history → `ok is True` (verified by test). This is the canonical
   T39/T49 annual control consuming the bridge's digest.

2. **Full qualification context (REFUSES — documented gap).**
   `build_qualification_context(data, observations=bridge.observations, mappings=bridge.mappings)`
   returns `REJECTED` and **never** `QUALIFIED`. Root cause (a **builder-layer gap**, not a
   bridge defect):
   - the `observations`/`mappings` branch does **not** bind `context.currency`
     (`currency_consistency` → `EVIDENCE_CURRENCY_MISSING`), `security_identifier`,
     `derived`/`derived_mappings`;
   - a full QUALIFIED context additionally needs TTM `revenue` / `shares_outstanding` /
     `free_cash_flow` (derived), which **annual-only** SEC evidence cannot supply.

**Minimum additive data required before live wiring can qualify:**
- ingestion: expose `composition` (done, additive);
- builder: bind `currency` + `security_identifier` in the observations/mappings branch;
- **TTM/BS ingestion** (out of T64 scope) to supply `revenue`/`shares_outstanding`/FCF;
- a **provisioned production signer** (out of T64 scope).

The bridge prepares the **annual observations/mappings only** and remains unqualified.

**Caller-created observation/mapping risk:** the builder cannot distinguish trusted
ingestion output from caller-created objects by type alone — this is exactly why the bridge
preserves the ingestion `independent` flag and does not claim the bridge alone establishes
independent provenance.

---

## 7. Files modified / created (with SHA256)

| File | Change | SHA256 |
|---|---|---|
| `analysis/sec_evidence_ingestion.py` | +8 lines, **additive**: `composition` field + `composition_present` in `as_dict` + 3 construction sites | `07cfe350354b2c4560ff12f7e489736c455f32b3e343939e206ab5d631848cd8` |
| `analysis/sec_evidence_bridge.py` | **new** bridge adapter | `2561d83439104c955b208401dbc2b9afd551a1116750098b4d20c2b66597fa10` |
| `tests/test_t64_sec_evidence_bridge.py` | **new** 28 focused tests | `3b74c756911e454ad73769787dfb895ee66919e4828eeb1d2496734913317e7c` |

Unchanged (verified): composer `b7a82d9d…`, evidence-context builder `29f68880…`,
final-qualification `bab0b1fb…`. `git diff --stat` shows **1 file changed, 8 insertions**
(only the ingestion module). No solver/WACC/growth/tolerance/qualification-rule change.

---

## 8. Tests executed and results

| Batch | Result |
|---|---|
| T64 bridge tests | **28 passed** |
| SEC/ingestion batch (T47,T49,T51,T55,T57,T59,T61,T64) | **258 passed** |
| Qualification/evidence/debt/report batch (T27,T29,T31,T33,T37×5,T39,T41,T43,reporting,share-basis,precision,golden) | **450 passed** |
| Top-level full (`tests/` excl stress/audit) | **3094 passed / 22 skipped** |
| Audit controls (`tests/audit/`) | **1673 passed / 3 skipped** |
| Stress excl T10 | **165 passed / 1 skipped** |
| Stress T10 mutation | **18 passed** |
| **Total** | **4950 passed / 0 failed / 26 skipped** |

Baseline 4,922 + 28 (T64) = 4,950. No regression. Ruff `E4,E7,E9,F` on the three changed
files: **All checks passed**.

### Mutation results (source mutated → run → restored → sha verified)

| Mutation | Effect | Caught by |
|---|---|---|
| M1 disable independence check | 4 failed | `test_caller_supplied_client_not_independent`, `test_fake_source_not_independent`, `test_provider_only_snapshot_not_independent`, `test_reconciled_true_independent_false_refused` |
| M2 disable missing-driver check | 2 failed | `test_missing_mapping_not_inferred`, `test_missing_annual_driver_not_zero` |
| M3 disable material-refusal check | 1 failed | `test_refused_mapping_remains_refused` |
| M4 disable provenance-CIK check | 1 failed | `test_issuer_identity_consistency_refused` |

All mutations restored; bridge sha256 re-verified (`2561d834…`); no `if False` markers remain.

---

## 9. G-7 remains a separate issue

G-7 (the pipeline does not gate its output on `final_status`) was **not** addressed. No
output formatting, Telegram status, or solver-result propagation was changed. Recorded as a
required milestone **before** live wiring: the eventual integration must gate on final
qualification status and verified evidence authority, **never** merely on `result.status`.

---

## 10. Remaining limitations and blockers

- **Live valuation wiring was NOT performed.** `ValuationPipeline.run`, `/val`, and all
  Telegram behavior are unchanged; `ingest_sec_evidence` still has **no production caller**.
- **TTM/BS ingestion remains INCOMPLETE** → a full QUALIFIED context is impossible; the
  bridge output is annual-only and unqualified by construction.
- **Production signer remains NOT PROVISIONED** (`UNAVAILABLE_NO_KEY`).
- **Builder gap**: the `observations`/`mappings` branch does not bind currency/security/
  derived — a future (reviewed) milestone must extend it.
- In-process `independent` forgery / class-level transport monkeypatch is an acknowledged
  limit (T62 §6), unchanged.

---

## 11. Production readiness verdict

- **Production Readiness: BLOCKED.**
- **Live valuation wiring: NOT AUTHORIZED.**
- **Production signer: NOT PROVISIONED.**
- **TTM/BS ingestion: INCOMPLETE.**
- **M5: PROHIBITED.**

No self-certification of Production Readiness is made.

---

**T64 Role A implementation complete — pending independent Role B review.**
