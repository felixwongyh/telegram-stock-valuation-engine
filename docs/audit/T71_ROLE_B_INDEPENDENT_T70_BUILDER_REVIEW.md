# T71 — Role B Independent Review of T70 (Builder Contract & Evidence Binding)

**Role:** Independent Reviewer (Role B). Read-only; audit docs only.
**Governing rule:** 宁可少一只 SOLVED，也不能多一只错误的 SOLVED.

---

## 1. Repository integrity and hashes

- Branch `agent/t18-a03-m5-phase1a-fix2`; **HEAD `b85f8dd`** unchanged before/after.
- T70 files: `analysis/evidence_context_builder.py` (M, +67/-7), `tests/test_t70_builder_contract.py` (new),
  `tests/test_t64_sec_evidence_bridge.py` (A3 test adapted). Cumulative uncommitted T64/T66 work distinct.
- SHA256:
  - `analysis/evidence_context_builder.py` `6c103c98…`
  - `tests/test_t70_builder_contract.py` `1cda50bc…`
  - `tests/test_t64_sec_evidence_bridge.py` `4c021d47…`
  - `analysis/sec_evidence_ingestion.py` `bdd8f375…` (**unchanged** vs T66)
  - `analysis/sec_evidence_bridge.py` `2ebb5a69…` (**unchanged** vs T66)
- T64–T69 accepted ingestion/bridge production code is unchanged (hashes identical). No unreported commits/pushes/
  merges/PRs/deploys.

## 2. Formal verdict

**ACCEPT WITH REQUIRED AMENDMENTS.**

G1 (currency), G3 (share concept), G5 (ticker) are correct and fail-closed; G4 (mapping) is defended (key-based
builder check + `qualify_fact` concept binding). **G2 (security identity) is weak:** the identifier is bound into the
context/fingerprint, but the validator's `CONTEXT_SECURITY_IDENTITY_MISMATCH` check is **vacuous through the
builder** (the context's value is set from the data's, so they are always equal), and it is **not cross-checked
against the ticker** — a `data` with `security_identifier="MSFT"` and `ticker="AAPL"` proceeds. This is masked
today by incomplete TTM (the builder refuses at `CONTEXT_SHARE_CONCEPT_MISSING`), so it is not a false-SOLVED
today, but it must be resolved before live integration.

## 3. G1–G5 field-by-field findings

| Gap | Finding |
|---|---|
| **G1 currency** | Correct/fail-closed. `_valuation_currency` = market→TTM→single-statement; `currency_consistency` requires market+TTM, includes TTM via `_statement_currencies`, detects conflicts, rejects unknown, checks source/observation units. All 10 matrix cases refuse (probed). |
| **G2 security identity** | Bound into context + fingerprint (payload L129), but the `_validate_context` check compares `data.market.security_identifier` to `context.security_identifier`, which the builder sets **from** the data → always equal → vacuous. Not cross-checked against the ticker. **Weak.** |
| **G3 share concept** | Correct. `share_concept` taken from the `shares_outstanding` observation; absent → `CONTEXT_SHARE_CONCEPT_MISSING` (L1344-1346). |
| **G4 mapping binding** | Defended. `_mapping_binding_issues` (key-set) → `ORPHAN_MAPPING`/`UNMAPPED_OBSERVATION`; `qualify_fact` step 4 binds the mapping's concept to the observation's concept (catches swapped mappings when `qualify_valuation_inputs` is reachable). |
| **G5 ticker** | Correct. `ticker=` validated vs `data.ticker` (case-insensitive, stripped) → `TARGET_TICKER_CONFLICT`; missing → `TARGET_TICKER_MISSING`. |

## 4. Currency source precedence and mismatch matrix (probed)

| Case | Result |
|---|---|
| USD data + USD evidence | REJECTED `('CONTEXT_SHARE_CONCEPT_MISSING',)` (reaches real gate) |
| EUR data + USD evidence | REJECTED `CURRENCY:*` |
| market missing, TTM USD | REJECTED `MARKET_CURRENCY_MISSING` |
| market+TTM missing, statement USD | REJECTED `MARKET_CURRENCY_MISSING`+`TTM_CURRENCY_MISSING` |
| market USD, TTM EUR | REJECTED `CURRENCY_MISMATCH:EUR,USD` |
| TTM EUR, statement USD | REJECTED `CURRENCY_MISMATCH:EUR,USD` |
| all missing | REJECTED `MARKET/TTM/STATEMENT/EVIDENCE_CURRENCY_MISSING` |
| malformed ("XYZ", "usd $") | REJECTED `UNKNOWN_CURRENCY`+`CURRENCY_MISMATCH` |
| one observation unit EUR | REJECTED `CURRENCY_OBSERVATION_UNIT_MISMATCH` (bridge-level `CURRENCY_MISMATCH`) |
| source-record unit mismatch | REJECTED `CURRENCY_SOURCE_UNIT_MISMATCH` |

No currency case reaches QUALIFIED/SOLVED.

## 5. Security identity validation matrix (probed)

| Case | Result |
|---|---|
| missing identifier (both empty) | check skipped → proceeds to share-concept gate |
| matching ("AAPL") | proceeds to share-concept gate |
| `data` `security_identifier="MSFT"`, `ticker="AAPL"` | **proceeds** (vacuous check; not detected) |
| ticker match but security mismatch | **not detected** (context value = data value) |
| security match but ticker mismatch | REJECTED `TARGET_TICKER_CONFLICT` / `CONTEXT_TICKER_MISMATCH` |
| different share classes / ADR vs ordinary | not distinguished (identifier is an opaque string; no share-class logic) |

**Weak (G2):** the identifier is bound and fingerprinted, but the validator cannot detect a data-internal
identifier/ticker inconsistency. **Limitation not documented** in the T70 report (which states "mismatch refused").

## 6. Share concept selection matrix (G3)

Probed: `shares_outstanding` present (matching) → `CONTEXT_SHARE_CONCEPT_MISSING` (annual-only has no TTM shares);
absent → `CONTEXT_SHARE_CONCEPT_MISSING`; wrong concept / first-observation fallback removed (share concept taken
only from `shares_outstanding`). No inference from another metric. Fail-closed.

## 7. Mapping-to-observation binding matrix (G4)

| Case | Result |
|---|---|
| correct 1:1 | accepted (proceeds) |
| orphan mapping (extra key) | REJECTED `MAPPING_OBSERVATION_MISMATCH:ORPHAN_MAPPING` |
| unmapped observation (missing key) | REJECTED `MAPPING_OBSERVATION_MISMATCH:UNMAPPED_OBSERVATION` |
| swapped decisions (same keys) | **not** caught by builder (key-set equal); masked for annual-only at `CONTEXT_SHARE_CONCEPT_MISSING`; caught by `qualify_fact` step 4 (concept binding) when TTM evidence is reachable |

No mapping authorizes a different observation merely by metric name: the builder enforces key-set 1:1 and the
downstream `qualify_fact` enforces concept-identity binding.

## 8. Ticker conflict validation (G5)

`ticker=" aapl "` vs `data.ticker=" aapl "` → normalized, matches. `ticker=None` → derived from `data.ticker`,
matches. `ticker="MSFT"` vs `data.ticker="AAPL"` → `TARGET_TICKER_CONFLICT`. Missing ticker → `TARGET_TICKER_MISSING`.
Cross-security substitution via case/whitespace is not permitted.

## 9. T68 A3 test transition and independent currency coverage

The T68 test now expects `('CONTEXT_SHARE_CONCEPT_MISSING',)` (exact tuple) for a genuine `FinancialData` with
matching currency — verified by probe: `status=REJECTED`, `reasons=('CONTEXT_SHARE_CONCEPT_MISSING',)`,
`context=None`, no `IdentityError`/`CONTEXT_CONSTRUCTION_ERROR`. The change is justified (currency is now bound, so
the prior `CURRENCY:EVIDENCE_CURRENCY_MISSING` artifact is gone). **Independent currency coverage exists**: the T70
matrix (market missing, TTM missing, data-vs-evidence mismatch, mixed units) plus my §4 probe (all 10 cases refuse).
So the prior T68 test is no longer the sole currency coverage; currency refusals remain independently tested.

## 10. Fingerprint / signature / revalidation

`evidence_context_payload` includes `ticker`, `security_identifier`, `fx_conversions`, `cutoff`, `share_basis`,
`share_concept`, `currency`, `policy`, `source_records`, `valuation_input_digest`, etc. The G1/G2/G3/G5 bindings are
present in the fingerprint, so a tampered context yields a different digest/signature. **Caveat (G2):** the builder
constructs the context internally, so the vacuous `security_identifier` validator check never fires on the builder
path; the fingerprint protects against post-construction tampering only.

## 11. Qualification and false-SOLVED boundary

- Currency/identity/mapping/share/ticker gates all refuse wrong inputs; `qualified` stays `False`; annual-only
  evidence is refused (`CONTEXT_SHARE_CONCEPT_MISSING`); attestation (`CONTEXT_PROVENANCE_UNATTESTED`) and
  `qualify_valuation_inputs` sit behind it and are unreachable for annual-only evidence.
- No `EVIDENCE_BRIDGED_UNQUALIFIED` state is treated as QUALIFIED; reports/dashboards cannot promote rejected
  evidence.
- **No false-SOLVED path found today.** The G2 weakness is masked by incomplete TTM (no `shares_outstanding`), so a
  wrong-security evidence cannot reach QUALIFIED now; it must be fixed before TTM completion.

## 12. Regression and mutation results (Role B runs)

| Group | Result |
|---|---|
| T70 + T64/T66 + T61 + T59 + T55 + T57 + T47 + T49 + T51 | **284 passed** |
| T3x/T4x + qualification + report batch | **442 passed** |
| `tests/test_[a-m]*.py` | 771 passed / 20 skipped |
| `tests/test_[n-z]*.py` | 2349 passed / 2 skipped |
| `tests/stress/` | 183 passed / 1 skipped |
| `tests/audit/` | 1673 passed / 3 skipped |
| **Total** | **4976 passed / 0 failed / 26 skipped** |

Matches T70. Mutations (record sha → mutate → confirm → restore → verify): **M1** currency binding off → 3 failed;
**M2** mapping binding off → 2 failed; **M3** ticker conflict off → 1 failed; **M4** share-concept guard off → 1
failed. All restored to `6c103c98…` (verified); no markers. Post-restore T70+T64/T66 = 54 passed.

## 13. Ruff results

`ruff check --select E4,E7,E9,F` on the builder + the two tests: the **tests are clean (0)**. The **builder has 6
errors, all pre-existing at HEAD**: F401 ×3 (`dataclasses.field`, `typing.Sequence`,
`QualificationStatus`) + F811 (`field` redefined) + F402 (`field` shadowed by loop var) + F822
(`PRODUCTION_EVIDENCE_INGESTION_NOT_IMPLEMENTED` in `__all__`). T70 changed **0** import lines and added **0** new
errors (the 3 HEAD lines shift to 394/1378/1742 only). The T70 report mentioned only the 3 F401 — accurate but
incomplete (it omits F811/F402/F822). Pre-existing imports not modified.

## 14. Severity-ranked findings

- **CRITICAL / HIGH:** none.
- **R1 (MEDIUM, required):** **G2 security identity** — the `security_identifier` is bound and fingerprinted, but the
  validator's check is vacuous through the builder (context value set from the data's) and it is **not cross-checked
  against the ticker**; a data-internal `security_identifier`/`ticker` inconsistency (e.g. `security_identifier=MSFT`,
  `ticker=AAPL`) proceeds. Masked today by incomplete TTM (refused at the share-concept gate), so no false-SOLVED
  today, but must be resolved (cross-check against an independent identity, or **document the limitation**) before
  live integration.
- **L2 (LOW, required doc fix):** the T70 Ruff note understates pre-existing builder lint (6 errors, not 3 F401);
  T70 added none.
- **L3 (LOW, info):** `_mapping_binding_issues` is key-based; a swapped mapping is caught only by `qualify_fact`
  (concept binding) when reachable, and is masked for annual-only evidence.

## 15. Production-readiness decision

- `ingest_sec_evidence` has **no** production caller; Evidence Bridge has **no** live valuation caller.
- `build_qualification_context` **is** called by `final_qualification.py`, `benchmark/collector.py`,
  `telegram_bot/telegram_bot.py` — but only via the `qualification_context`/`qualified_snapshot` branches, **not** the
  T70 `observations`/`mappings` branch, so the T70 branch is **not live-wired**. The top-level `ticker=` check is
  reached by those callers but is conservative (matches in tests).
- `/val`, `ValuationPipeline`, `ModelRouter` unchanged; no routing change; no signer; TTM/BS incomplete; G-7
  outstanding.

**Production Readiness remains BLOCKED. Live wiring is NOT AUTHORIZED. M5 remains PROHIBITED.**
No commit/push/merge/PR/deploy; Role B made no production or test changes.

**Report SHA256:** `a4ae2aefda0c3ad15f502d3d12003d2574f3769200a0085277c9b12cfccfd66f`
