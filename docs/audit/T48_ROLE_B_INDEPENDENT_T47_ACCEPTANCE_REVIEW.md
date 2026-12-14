# T48 — Role B Independent T47 Acceptance Review

**Reviewer:** Role B (independent financial-data / Reverse DCF / adversarial reviewer).
Not the implementation author.

**Governing rule:** 宁可少一只 SOLVED，也不能多一只错误的 SOLVED.

**T47 implementation verdict: ACCEPT WITH REQUIRED AMENDMENTS.**
The T47 *new* code — annual SEC evidence ingestion (period/duration/selection/concept
+ magnitude reconciliation), production-signer capability and production-mode
verifier isolation, and the IdentityError mapping — is structurally sound and
independently reproduced. The **T47 period-correctness defect (annual facts sent to
the TTM/balance-sheet reconcilers) is genuinely closed.** Two bounded, *pre-existing*
(T39) weaknesses in the shared annual value reconciler remain and are required
amendments: (RA-A) the annual reconciliation is **sign-blind**, and (RA-B) **non-finite
provider annual values are silently skipped** (vacuous `ok=True`). Neither produces a
*current* false SOLVED (the ingestion is not wired; `qualified` is always `False`; the
production path returns `UNAVAILABLE_NO_EVIDENCE → UNQUALIFIED`), but both must be closed
before the ingestion is wired into production.

**Production Readiness verdict: BLOCKED.** (M3 composer, TTM/BS SEC extraction,
production key provisioning, and production wiring are all absent.) **M5 must not start.**

No production source was modified; no existing test was modified; no commit / push /
merge / PR / deploy; no production key provisioned; frozen trial data unchanged.

---

## 1. Repository integrity

| Item | Value |
|---|---|
| Repository | `felixwongyh/telegram-stock-valuation-engine` |
| Branch | `agent/t18-a03-m5-phase1a-fix2` |
| HEAD | `4f617bc` — "fix: enforce signed SEC debt validation (T45 accepted)" (unchanged) |
| Shallow clone | yes |
| Working tree | dirty: T47 uncommitted (nothing committed/pushed/merged/deployed) |
| M5 started | **no** |

**T47 working-tree diff (inspected as source, not just the summary):**

| File | Kind | Change |
|---|---|---|
| `analysis/sec_evidence_ingestion.py` | new (untracked) | `ingest_sec_evidence`, `_select_annual`, `_is_annual`, `_reconciliation_context`, `SecIngestionResult/Status` |
| `analysis/production_signer.py` | new (untracked) | `production_signer_info/status/available`, `sign_context`, `verifier_trust_anchor`, `require_production_signer`, `SignerUnavailable` |
| `analysis/evidence_context_builder.py` | modified | `_trusted_public_key()` + `ProvenanceAttestation.verify` uses it |
| `tests/test_t47_{production_signer,sec_evidence_ingestion,identity_error}.py` | new | 10 + 14 + 3 tests |
| `docs/audit/T47_*` + `T47_PRODUCTION_READINESS_TRIAL/` | new | report + harness + `t47_trial.json` |

The only production-source change is `evidence_context_builder.py`; `git diff` shows
**only** the `_trusted_public_key` addition and the `verify()` trust-anchor rewrite.
T47 did **not** rewrite historical audit evidence (T40–T46 docs and committed T41–T45
modules are untouched — `git ls-files` shows them tracked at HEAD; T47 adds new files
only). No unrelated production change.

---

## 2. Exact T47 source inspected

- `analysis/sec_evidence_ingestion.py`: `MATERIAL_INPUTS` (5 metrics — **no
  `CHANGE_IN_NWC`**), `_is_annual` (form `10-K`/`20-F` + 300–400-day duration),
  `_select_annual` (per-metric latest, ambiguity exclusion), `_reconciliation_context`
  (`annual:<metric>:<period>` keys), `ingest_sec_evidence` (independence gate, CIK
  resolve/match, `fetch_companyfacts`, `extract_facts`, select, `INCOMPLETE_ANNUAL_FACTS`,
  `reconcile_annual_history_for_context`, status mapping).
- `analysis/evidence_context_builder.py`: `reconcile_annual_history_for_context`,
  `ANNUAL_MATERIAL_METRICS` (all six), `_ANNUAL_FIELD` (all six), `_derive_annual_nwc`,
  `_values_close`, `reconcile_material_metrics_for_context`, `reconcile_balance_sheet_for_context`,
  `build_qualification_context` (final `UNAVAILABLE_NO_EVIDENCE` branch), `_trusted_public_key`.
- `analysis/metric_reconciliation.py`: `reconcile_metric` (value comparison),
  `select_annual_observation`, `concept_metric`, `MappingDecision` producers in
  `data/sec_concept_resolver.py`.
- `analysis/production_signer.py` (full).
- `tests/test_t47_*`.

---

## 3. Independent test methodology

Probes rebuilt the real `SecEdgarClient` with an injected offline HTTP transport and ran
the real `ingest_sec_evidence` + the real `reconcile_annual_history_for_context` (no
monkeypatch of the reconciler for A/B/D/E/F/G/H/I). Provider statements were
`SimpleNamespace` annual histories; SEC payloads were the real `companyfacts` JSON shape.
`/tmp/t48_ingest.py`, `/tmp/t48_unit.py`, `/tmp/t48_mut.py`, `/tmp/t48_nf.py`,
`/tmp/t48_trial.py`. The signer isolation and positive control were run directly
(`/tmp` probes + `tests/support/t33_provenance._D/_N`).

---

## 4. RA-2 independent SEC ingestion (entry → return)

| Requirement | Result |
|---|---|
| Endpoint fetched | `client.fetch_companyfacts(cik)` → `data.sec.gov` `companyfacts` (real `SecEdgarClient`) |
| Independent of provider snapshot | **Yes** — evidence = SEC payload; provider is only the thing *checked* (probe: mutating provider does not change `payload_sha256`/observations) |
| Real `SecEdgarClient` enforced | **Yes** — `require_real_client=True` → `isinstance(client, SecEdgarClient)` else `SOURCE_NOT_INDEPENDENT` |
| Test doubles / monkeypatch bypass | A duck-typed client is refused; tests inject an **offline transport into a real client**, so the client type is genuine (transport is the HTTP layer, not the evidence source) |
| CIK identity verified | **Yes** — `data.cik` / injected resolver; caller-vs-data conflict → `CIK_MISMATCH`; missing → `CIK_UNRESOLVED`; payload CIK enforced in `extract_facts(expected_cik=)` |
| Accession / filing identity retained | **Yes** — `provenance.accession_number`, `payload_sha256`, `source_id` carried |
| Filing period / fiscal-year correct | **Yes** — `_is_annual` (10-K/20-F, 300–400 d) + `select_annual_observation` by `period_end`/`fiscal_year` |
| Units/scale/currency/dimensional | **Yes** — non-USD/`shares` facts are dropped by extraction → refusal; scale mismatch → divergence refusal (probe G) |
| Extracted facts are the facts reconciled | **Yes** — `_reconciliation_context` is built from the extracted SEC observations |
| Provider never substituted as evidence | **Yes** — provider enters only as `data` in `reconcile_annual_history_for_context(data, ctx)` |

`EVIDENCE_READY_UNQUALIFIED` requires: real client, CIK resolved/matched, fetch OK,
non-empty extraction, ≥1 annual, the 5 `MATERIAL_INPUTS` present, and annual
reconciliation `ok`. It is returned with `qualified=False` and reasons
`AWAITING_M3_MAPPING_COMPOSER` / `AWAITING_PRODUCTION_SIGNER`. It is **not** proof of
qualification. `CHANGE_IN_NWC` is *not* in `MATERIAL_INPUTS` (presence gate requires 5),
but it **is** in `ANNUAL_MATERIAL_METRICS` and is reconciled via SEC fact **or** the
`infer_change_in_nwc` derivation — so all six drivers are value-reconciled, while the
"present" gate requires five SEC facts. (Documented, not a false-SOLVED path.)

---

## 5. Annual period-correctness (highest priority) — mandatory reproductions

Real reconciler, realistic magnitudes ($1M floor not masking):

| Case | Input | Observed |
|---|---|---|
| **A** aligned provider vs SEC | 2 years, all six equal | `EVIDENCE_READY_UNQUALIFIED`, `qualified=False` |
| **B** pretax-as-OI | provider OI 50B vs SEC OI 30B | `RECONCILIATION_REFUSED` |
| **D** YTD as annual | 10-Q 270-day facts only | `NO_ANNUAL_FACTS` |
| **E** competing restated same period | two distinct OI for 2023-09-30 | `RECONCILIATION_REFUSED` (period excluded → provider period unmatched) |
| **F** wrong fiscal-year end | provider 2021 vs SEC 2022/2023 | `RECONCILIATION_REFUSED` |
| **G** wrong currency/unit/scale | EUR / shares / ÷1000 | `RECONCILIATION_REFUSED` |
| **H** missing a material driver | no SEC capex | `INCOMPLETE_ANNUAL_FACTS` |
| **I** mutate magnitude ×1.5 / ÷1000 | provider revenue 150B / SEC 100B | `RECONCILIATION_REFUSED` |
| **C** annual facts → TTM/BS reconcilers | annual-fact context fed directly | TTM `ok=False`, BS `ok=False` (refused) |

**Period-correctness defect is closed:** `ingest_sec_evidence` calls **only**
`reconcile_annual_history_for_context`; the TTM material and balance-sheet reconcilers
read `material:`/`balance_sheet:` keys and refuse an annual-only context (probe C). No
annual fact reaches a TTM/BS reconciler. `_is_annual` enforces 10-K/20-F + 300–400-day
duration (YTD 10-Q excluded; non-calendar FY handled by duration + `period_end` match).

### 5.1 Case I / Case J failures — required amendments

**RA-A — annual reconciliation is sign-blind.** `reconcile_metric` (metric_reconciliation.py:522)
compares `abs(p_abs − s_abs)` (comment: "magnitude — capex sign convention differs").
This is intentional for **capex**, but it is over-applied to **revenue / operating
income / change-in-NWC**. Independent reproduction (provider value mutated, SEC fact
unchanged):

| Mutation | Result |
|---|---|
| revenue ×1.5 | `RECONCILIATION_REFUSED` |
| revenue ×1.005 (0.5%) | `EVIDENCE_READY_UNQUALIFIED` (within tolerance — correct) |
| **revenue ×−1 (sign flip)** | **`EVIDENCE_READY_UNQUALIFIED`** (accepted — defect) |
| **operating_income ×−1** | **`EVIDENCE_READY_UNQUALIFIED`** (accepted — defect) |
| **capex ×−1** | **`EVIDENCE_READY_UNQUALIFIED`** (accepted — sign convention, ambiguous) |
| **change_in_nwc ×−1 (SEC fact present)** | **`EVIDENCE_READY_UNQUALIFIED`** (accepted — defect) |

A sign-flipped **operating income** (profit ↔ loss) passes the annual gate. This is the
same class of sign-blindness T45 fixed for **debt**; it remains in the annual reconciler.

**RA-B — non-finite provider annual values are silently skipped.** In
`reconcile_annual_history_for_context`, a non-finite provider value is `continue`d
(treated as "provider omits"), so it is **not** reconciled. If every provider field is
non-finite, `rows` is empty and `ok = all([]) = True`:

| Input | Result |
|---|---|
| provider revenue = nan (others finite) | `EVIDENCE_READY_UNQUALIFIED` |
| provider revenue = inf | `EVIDENCE_READY_UNQUALIFIED` |
| **provider ALL fields nan** | **`EVIDENCE_READY_UNQUALIFIED`** (vacuous "reconciled") |

A **non-finite SEC fact** is correctly refused (`reconcile_metric` `_finite(sec.value)`
→ `UNAVAILABLE`); a non-finite **provider** value is skipped, not refused.

**Impact:** neither produces a *current* SOLVED (ingestion not wired; `qualified=False`;
production `UNAVAILABLE_NO_EVIDENCE`). But the annual gate accepts a sign-flipped OI and a
non-finite provider value, so once wired a sign-flipped OI could produce a SOLVED with the
wrong sign. These are **required amendments** (bounded; only tighten).

---

## 6. Six-driver reconciliation

`ANNUAL_MATERIAL_METRICS` = revenue, operating income, D&A, income tax, capex,
change-in-NWC; `_ANNUAL_FIELD` maps all six provider fields. Each is reconciled per
provider period against the matching SEC annual fact (`select_annual_observation` by
`period_end`/`fiscal_year`); `change_in_nwc` falls back to `infer_change_in_nwc` when no
SEC NWC fact exists. Verified per-driver in §5 (A/B/H/I); magnitude is correct; **sign is
not** (RA-A).

---

## 7. Real-reconciler verification (T47 tests)

`TestRealAnnualReconciliation` (no monkeypatch) runs the **real**
`reconcile_annual_history_for_context`: aligned → `EVIDENCE_READY_UNQUALIFIED`; provider
OI 50B vs SEC 30B → `RECONCILIATION_REFUSED`. Realistic magnitudes ($30B/50B) exceed the
$1M floor. These tests are genuine.

`TestReconciliationStatus::test_positive_path_is_ready_but_never_qualified` and
`test_reconciliation_refusal`/`test_reconciler_exception_is_refusal` **monkeypatch**
`reconcile_annual_history_for_context` to a stub — they prove only the *status mapping*
(`EVIDENCE_READY_UNQUALIFIED` / `RECONCILIATION_REFUSED`, `qualified=False`), not the
reconciliation semantics. This distinction is correctly drawn in the T47 report §9. The
real semantics are covered by `TestRealAnnualReconciliation` (magnitude only — not sign).

---

## 8. M3 production MappingDecision composer — NOT wired

- `ingest_sec_evidence` uses `concept_metric` (the concept→metric table) to select
  metrics; it does **not** call `data.sec_concept_resolver.resolve_concept` and does not
  produce `MappingDecision`s.
- `MappingDecision(` is produced in `data/sec_concept_resolver.py` (M3) but is **not**
  consumed by the ingestion or by a production composer that builds a
  `ValuationEvidenceContext`.
- The production composer is absent; the tests build mappings by hand. Therefore **RA-2
  remains incomplete** (fetch/select/reconcile done; concept authorization → context
  binding not wired). The composer cannot yet be shown to select the correct concept,
  reject ambiguity, or preserve concept/accession provenance into a context — because it
  does not exist as a wired component.

---

## 9. TTM and balance-sheet evidence boundary

- T47 defers TTM material and balance-sheet SEC extraction to `build_qualification_context`.
- `build_qualification_context` does **not** independently fetch SEC facts; it uses
  whatever observations/snapshot/context it is given. In production it is called with
  **no** evidence (`build_qualification_context(data, ticker=..., cutoff=...)`) → the final
  `UNAVAILABLE_NO_EVIDENCE` branch.
- Annual facts cannot be substituted for TTM/BS evidence (probe C: annual-fact context →
  TTM `ok=False`, BS `ok=False`).
- The T45 debt/cash controls remain active (T41–T46 regression green, §11).
- **Status: TTM and balance-sheet reconciliation paths are documented follow-ups, not
  operational.** No annual-only ingestion result is treated as complete evidence; the
  model's TTM/BS inputs remain unqualified.

---

## 10. Production signer and verifier

| Check | Result |
|---|---|
| No key provisioned | `production_signer_status() == UNAVAILABLE_NO_KEY`; `sign_context` raises `SignerUnavailable` (verified) |
| Invalid key material | malformed / too-small / modulus≠verifier / missing verifier anchor → `UNAVAILABLE_INVALID_KEY` |
| Valid test-only key | `AVAILABLE`; `sign_context` → `build_qualification_context` → `QUALIFIED` (verified) |
| Production-only mode (`UVE_REQUIRE_PRODUCTION_SIGNER=1`), no production key | test-signed context → `REJECTED` (`CONTEXT_PROVENANCE_UNATTESTED`) (verified) |
| Test key qualifies production evidence | **No** (production mode trusts nothing without a production anchor) |
| Verifier trusts only intended anchor | `_trusted_public_key`: provisioned production modulus → else (production mode) `None` → else test key |
| Caller-supplied keys/source records mint authority | Signer refuses unless modulus == verifier anchor; a valid signature still must pass `_validate_context` (semantic reconciliation) |
| Signature binds full canonical context | `evidence_context_digest(context)` (whole context) |
| Valid signature legitimizes invalid facts | **No** — semantic reconciliation runs and refuses (e.g., pretax-as-OI) regardless of a valid signature |
| Serialization/revalidation preserve trust boundary | Trust anchor resolved at verify time from env; a serialized result is revalidated |

**LOW observation:** `_trusted_public_key()` imports `analysis.production_signer`; on an
import failure it returns the **test key even in production-only mode** (fail-open in an
edge case). The module is present and imported elsewhere, so this is a robustness nit,
not a live path. Recommend making the import-failure branch return `None` when
`UVE_REQUIRE_PRODUCTION_SIGNER` is set.

**Operational status: `UNAVAILABLE_NO_KEY`.** No production key pair is provisioned and
no KMS/HSM exists; a mechanism proven with an ephemeral test key is **not** operational
provisioning. Production signer readiness remains **BLOCKED** until real secure
provisioning, verifier trust-anchor configuration, and rotation are demonstrated.

---

## 11. Telegram bot / collector integration — not wired

| Stage | Wired? |
|---|---|
| SEC fetch (`ingest_sec_evidence`) | **No** — zero production callers (grep) |
| Fact extraction | No (only inside the unwired ingestion) |
| Production M3 composer | **No** |
| Annual reconciliation | Only reachable via an evidence context; production passes none |
| TTM material / balance-sheet reconciliation | No TTM/BS SEC facts fetched |
| Production signer (`sign_context`) | **No** — zero production callers |
| Evidence-context construction | `build_qualification_context(data, ticker, cutoff)` → **`UNAVAILABLE_NO_EVIDENCE`** |
| Model execution | Yes (provider-only data) |
| Final qualification | Yes → `UNQUALIFIED` (no evidence) |
| Report / dashboard | Yes → non-SOLVED |

`telegram_bot/telegram_bot.py:166` and `benchmark/collector.py:342` call
`build_qualification_context` with **no** `qualification_context`/`qualified_snapshot`/
`observations`, so the production path is `provider snapshot → model → UNAVAILABLE_NO_EVIDENCE
→ UNQUALIFIED`. The complete production path is **not wired**; the missing stages are
exactly SEC fetch, M3 composer, TTM/BS extraction, signer, and their integration.

---

## 12. IdentityError handling

- `tests/test_t47_identity_error.py` forces `IdentityError` via monkeypatch in the model
  path and during revalidation; asserts no exception escapes and the result is non-SOLVED.
- **Real** non-finite input (T46 reproduction): post-context `market.total_debt = nan`
  → the digest/fingerprint refuses → `DATA_ERROR` (no escape, no SOLVED).
- The production entry point (`build_qualification_context(data, ticker, cutoff)`) reaches
  the `UNAVAILABLE_NO_EVIDENCE` branch and never computes a non-finite identity, so it
  cannot emit an uncontrolled `IdentityError` there; the model path (with a context) is
  guarded. No warning-only downgrade; no SOLVED.

The T47 test is a monkeypatch (test-only), but the real non-finite behaviour is the same
controlled `DATA_ERROR` (verified independently), so the claim holds.

---

## 13. T41–T46 accepted controls (regression)

| Batch | Result |
|---|---|
| T47×3 + T43 + T41 + T39 + T18-a04 + T33 + T29 + status_matrix + T37×2 | **280 passed** |
| (from §5) currency/unit/CIK/filing/period identity | enforced (probes A–I) |
| debt/cash source qualification (T41/T43), signed debt (T45), post-context mutation (T45/T46), final fail-closed | green (in the 280) |

No accepted control was weakened: currency hard gate, CIK identity, filing identity,
annual period correctness, evidence digest binding, debt/cash qualification, signed debt
validation, post-context mutation detection, and final fail-closed qualification all
remain active.

---

## 14. RA-5 full-suite failures

| Batch | Result |
|---|---|
| non-stress (non_finite_chain, false_solved_prevention, share_class_basis_gate, reporting_integrity_repair, mutation_guards) | **22 failed / 200 passed** |
| stress t02 + t06 + t05 | **10 failed / 37 passed** |
| stress t11 | **1 failed / 5 passed** |
| stress t10 (`test_unmutated_copy_passes_baseline`) | **1 failed / 17 passed** |

Total **34 failed** — identical to the T42/T44/T46 RA-5 set (same names: e.g.
`test_non_finite_chain::test_solver_never_runs_on_non_finite_*`,
`test_false_solved_prevention::test_solver_refuses_non_finite_*`,
`stress/test_t02::test_non_finite_target_is_data_quality_error`,
`stress/test_t05::test_clamp_does_not_change_solved_status`,
`stress/test_t06::test_overflowing_market_cap_is_data_quality_error`,
`stress/test_t11::test_data_errors_are_explained_by_the_economic_gate`,
`stress/test_t10::test_unmutated_copy_passes_baseline`). None are T47 files. No new
failure appeared. (T47's report cites 4672 passed / 34 failed / 26 skipped for the whole
suite; my targeted batches reproduce the 34 exactly. A full single-process run was not
re-attempted after a host restart during `t10`; the per-file reproduction is equivalent.)

---

## 15. Frozen 50-stock trial

Snapshot `20261212`, cutoff `2026-12-12T23:59:59Z`, same universe/price basis/model config:

| Status | Count |
|---|---:|
| Solved | **19** |
| FCF Reconciliation Uncertainty | 9 |
| No Solution In Range | 9 |
| Routed out (None) | 9 |
| Negative Base FCF | 3 |
| Historical Input Unverified | 1 |
| Errors | 0 |

Matches T45/T46 exactly (status diffs vs T45 = 0). **Evidence-context availability: 0/50;
production SEC ingestion exercised: 0/50; final qualified SOLVED: 0.** A trial without an
Evidence Context **cannot** prove production ingestion or signer readiness — it only
confirms regression consistency. Solver-Solved (19) ≠ final qualification (0).

---

## 16. T47 implementation verdict

**ACCEPT WITH REQUIRED AMENDMENTS.**

- The T47 **new code** (annual SEC fetch/extract/select, duration/period correctness,
  concept→metric selection, magnitude reconciliation, signer capability + production-mode
  verifier isolation, IdentityError mapping) is **sound** and independently reproduced.
- The **T47 period-correctness defect** (annual facts sent to TTM/balance-sheet
  reconcilers) is **closed** (Case C refused; ingestion calls only the annual reconciler).
- The **documentation** accurately lists every incomplete component (M3 composer, TTM/BS
  extraction, signer provisioning, wiring).
- **No current false-SOLVED path**: the ingestion is not wired; `qualified` is always
  `False`; production returns `UNAVAILABLE_NO_EVIDENCE → UNQUALIFIED`.

**Required amendments (bounded; only tighten; must be closed before wiring/M5):**

- **RA-A — sign-consistent annual reconciliation.** Use a signed comparison for
  revenue / operating income / change-in-NWC (retain the `abs` tolerance for capex, whose
  sign convention legitimately differs). Today a sign-flipped operating income
  (profit↔loss) is accepted.
- **RA-B — refuse non-finite provider annual values.** Do not silently skip a non-finite
  provider metric; treat it as a refusal (or require it to reconcile), so `ok` is never
  vacuously `True`.

Neither amendment loosens a gate; both close a Case I / Case J gap. Because the annual
reconciliation is sign-blind and non-finite-skipping, this is **not** a full ACCEPT; it is
ACCEPT WITH REQUIRED AMENDMENTS.

---

## 17. Production Readiness verdict — BLOCKED (separate, mandatory)

| Component | Status |
|---|---|
| M1 fetch/auth | operational (live-proven) |
| M2 eligibility/restatement | operational |
| M3 production `MappingDecision` composer | **ABSENT** (not wired) |
| M4 cutoff | operational |
| Annual SEC evidence | implemented (magnitude), sign-blind + non-finite-skip (RA-A/RA-B) |
| TTM SEC evidence | **NOT BUILT** |
| Balance-sheet SEC evidence | **NOT BUILT** |
| Production signer provisioning | **ABSENT** (`UNAVAILABLE_NO_KEY`) |
| Verifier trust anchor + rotation | mechanism present; not operationally provisioned |
| Telegram bot / collector wiring | **NOT WIRED** (`UNAVAILABLE_NO_EVIDENCE`) |
| RA-5 | 34 pre-existing stale failures |

**Production Readiness: BLOCKED.** The production path cannot mint a qualified SOLVED
(no M3 composer, no TTM/BS SEC extraction, no provisioned signer, no wiring). **M5 must
not start.**

---

## 18. Remaining blockers & recommended next actions

1. **RA-A / RA-B** (bounded): signed annual comparison for revenue/OI/NWC; refuse
   non-finite provider annual values. Add regression tests (sign-flip rejected;
   all-nan provider refused).
2. **M3 production composer** (RA-2 remainder): build `MappingDecision`s from
   independently fetched facts via `resolve_concept` and bind them into a signed context.
3. **TTM + balance-sheet SEC extraction/reconciliation** (follow-up): extract TTM/instant
   facts so the TTM material and debt/cash gates run on production ingestion.
4. **Production signer provisioning** (RA-4 remainder): real RSA key pair, verifier
   trust-anchor config, rotation (KMS/HSM).
5. **Production wiring**: `telegram_bot`/`collector` must call ingest + M3 + signer +
   `build_qualification_context`; only then can the production path qualify.
6. **RA-5** (separate maintenance): 34 stale T37/T39 status-string assertions.
7. **LOW:** make `_trusted_public_key` fail-closed (return `None`) on import failure when
   `UVE_REQUIRE_PRODUCTION_SIGNER` is set.

---

## 19. Final statement

- **What was actually fixed (T47):** independent SEC annual evidence ingestion (fetch →
  extract → annual select → magnitude reconcile); production-signer capability +
  production-mode verifier isolation; IdentityError → controlled `DATA_ERROR`; and the
  annual→TTM/BS period-mixing defect (closed).
- **What was independently tested:** Cases A–J (annual), real-reconciler positives/
  negatives, signer provisioning/isolation/positive control, IdentityError, T41–T46
  regressions (280 passed), RA-5 (34 unchanged), frozen trial (19/9/9/9/3/1, 0 errors).
- **False-SOLVED reproducer remaining:** none *current* (ingestion not wired;
  `qualified=False`; production `UNAVAILABLE_NO_EVIDENCE`). **Latent** gaps remain in the
  annual value reconciler (sign-blindness RA-A; non-finite-skip RA-B).
- **Valid positive controls:** 1 (provisioned signer → `QUALIFIED`), plus the annual
  aligned case (`EVIDENCE_READY_UNQUALIFIED`).
- **SOLVED stocks in the 50-stock trial:** 19 solver-Solved; **0** final-qualified.
- **Every SOLVED manually reviewed?** Not applicable — the trial produces no qualified
  SOLVED; solver-Solved is not final qualification.
- **Remaining blockers:** RA-A/RA-B, M3 composer, TTM/BS extraction, signer provisioning,
  production wiring, RA-5.
- **Role B review required?** This *is* the Role B review; the required amendments (RA-A/
  RA-B) should be independently re-audited after Role A addresses them.
- **Production readiness:** **BLOCKED.** M5 must not start.

---

### Test commands and results

```
pytest tests/test_t47_{production_signer,sec_evidence_ingestion,identity_error}.py          -> 27 passed
pytest <T47×3 + T43 + T41 + T39 + t18-a04 + T33 + T29 + status_matrix + T37×2>              -> 280 passed
pytest <5 non-stress failing files>                                                        -> 22 failed / 200 passed
pytest tests/stress/test_t02 tests/stress/test_t06 tests/stress/test_t05                    -> 10 failed / 37 passed
pytest tests/stress/test_t11                                                                -> 1 failed / 5 passed
pytest tests/stress/test_t10                                                                -> 1 failed / 17 passed
/tmp/t48_ingest.py (A/B/D/E/F/H/I)  -> A ready-unqualified; B/D/E/F/H/I refused as specified
/tmp/t48_unit.py (G)                -> EUR/shares/scale refused
/tmp/t48_mut.py (sign/magnitude)    -> magnitude refused; SIGN FLIPS accepted (RA-A)
/tmp/t48_nf.py (non-finite)         -> non-finite provider values skipped, vacuous ok=True (RA-B)
/tmp/t48_trial.py (frozen 50)       -> 19 Solved / 9 FCF / 9 NoSolution / 3 NegBase / 1 Hist / 9 None; 0 errors
```

**Report SHA256:** recorded below (of the body above).

**Report SHA256 (of the body above):** `0a076e962189d17e7efe35fdc9d771451327aa992a0b087f769acd4affb05a0d`
