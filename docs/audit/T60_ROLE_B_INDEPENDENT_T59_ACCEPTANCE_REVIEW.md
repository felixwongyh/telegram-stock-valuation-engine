# T60 — Role B Independent Acceptance Review of T59 (M3 SEC Annual Ingestion Integration)

**Role:** Independent Reviewer (Role B). No production/test changes made by this audit.
**Governing rule:** No false SOLVED. Real SEC evidence must be independently sourced, correctly mapped, reconciled, and still unable to bypass qualification.

---

## 1. Formal verdict

**ACCEPT WITH REQUIRED AMENDMENTS.**

The M3 integration is correct: `ingest_sec_evidence` now composes the six annual drivers
through `compose_metric_observations` (the legacy `_select_annual` is off the production
path), the cutoff/availability gate and the T57 debt gate both fail closed, and the
qualification boundary is intact. **However, the F1 provenance boundary is insufficient:**
`isinstance(client, SecEdgarClient)` refuses only non-instances; a real client with an
injected fake HTTP client, a subclass overriding `fetch_companyfacts`, and a monkeypatched
method all pass and yield `independent=True` on fabricated payloads. F1 is therefore
**partially** closed.

- **Production Readiness: BLOCKED.**
- **M5: PROHIBITED.**

## 2. Repository integrity

- Branch `agent/t18-a03-m5-phase1a-fix2`; **HEAD `4f617bc`** (unchanged by T59).
- Composer sha256 `b7a82d9d…` (unchanged from T58). Pre-existing prod md5 unchanged:
  `evidence_context_builder.py` `6b49d8b8…`, `metric_reconciliation.py` `c1cd3ed4…`.
- T59 footprint: **only** `analysis/sec_evidence_ingestion.py` (production; sha256
  `47979cfb…`), `tests/test_t59_m3_sec_ingestion_integration.py`, T59 docs, and a
  `CHANGELOG.md` T59 entry. Other `M`/`??` `.py` files are pre-existing T47/T49/T51/T55.
- No reset/checkout/clean/stash/commit/push/merge/PR/deploy. Role A's report not overwritten.

## 3. Files reviewed

`analysis/sec_evidence_ingestion.py` (`ingest_sec_evidence`, `_select_annual`, `SecIngestionResult`),
`data/sec_edgar_client.py` (`SecEdgarClient.__init__`, `fetch_companyfacts`, `_fetch`,
`_finish`, `SecOutcome`), `analysis/sec_concept_mapping_composer.py` (consumed),
`analysis/evidence_context_builder.py` (`build_qualification_context`), T59 test file.

## 4. Provenance-boundary analysis

- `ingest_sec_evidence` flow: `isinstance(client, SecEdgarClient)` (L249) → `client.fetch_companyfacts(target_cik)` (L292) → `extract_facts(payload, source_evidence_id=outcome.source_id, source_sha256=outcome.sha256, expected_cik=target_cik)` (L310) → cutoff gate (L333) → `compose_metric_observations` (L366) → reconcile → debt gate (L423) → `EVIDENCE_READY_UNQUALIFIED`.
- The facts **are** bound to the `SecOutcome` returned by the client (source_id/sha256), not to caller-supplied metadata. **But the client itself is trusted only by `isinstance`.**
- `SecEdgarClient` is a **regular (non-frozen) class** with an **injectable HTTP client** (`self._client`, constructor `client=`). `_fetch` uses `self._client`; `_finish` sets `sha256 = hashlib.sha256(body)` — **integrity of the (possibly fake) body, not SEC origin**.
- Conclusion: a Python type check does **not** prove SEC origin. A subclass (passes `isinstance`), a real instance with an injected fake HTTP client (the documented offline-test path), and a monkeypatched method all fabricate a `SecOutcome` that the ingestion accepts as `independent=True`.

## 5. Client substitution / replay results

| Client | Result |
|---|---|
| `object()` (not a `SecEdgarClient`) | **`SOURCE_NOT_INDEPENDENT`** (refused) |
| Real `SecEdgarClient` + injected `FakeHTTP(payload)` | **`EVIDENCE_READY_UNQUALIFIED`, `independent=True`** (fabricated) |
| Subclass overriding `fetch_companyfacts` → fabricated `SecOutcome` | **`EVIDENCE_READY_UNQUALIFIED`, `independent=True`** (fabricated) |
| Real client, `fetch_companyfacts` monkeypatched | **`EVIDENCE_READY_UNQUALIFIED`, `independent=True`** (fabricated) |
| Payload CIK ≠ target CIK (replay from another issuer) | **`NO_ANNUAL_FACTS`** (`CIK_INVALID`) — refused |
| Payload CIK = target CIK | `EVIDENCE_READY_UNQUALIFIED` |

So the **identity** (CIK) is bound, but the **source** (SEC origin) is not: a fake client with the correct CIK and fabricated contents is accepted as independent.

## 6. M3 integration call graph

- `compose_metric_observations(observations_for_composition)` is called at L366; `annual`, `composition.refusal_codes()`, and `composition.debt_selection_ok` are consumed.
- `_select_annual` is **not called** by `ingest_sec_evidence`; only `tests/test_t49_*` and `tests/test_t51_*` import it (documented LEGACY).
- Six drivers present in `annual_observations` on success: `revenue`, `operating_income`, `depreciation_amortization`, `income_tax`, `capex`, `change_in_nwc`.
- The composer consumes only `extraction.observations` (from the fetched payload); provider values are used only for reconciliation, never promoted to SEC evidence.

## 7. Cutoff / availability results

- Cutoff **before** availability → not-available facts dropped → `RECONCILIATION_REFUSED` (`ANNUAL_NOT_RECONCILED`; the dropped period has no SEC fact).
- Cutoff **after** both periods → `EVIDENCE_READY_UNQUALIFIED`.
- Cutoff **between** periods → `RECONCILIATION_REFUSED` (only the available period remains).
- **Cutoff `None`** → gate skipped (all facts kept). The gate applies only when `cutoff` is a tz-aware `datetime`; a caller passing `None`/naive datetime disables it. Caller-controlled; the production caller must supply a tz-aware cutoff (see LOW-1). Missing availability is already refused by `extract_facts` (not silently passed).

## 8. Annual metric reconciliation results

- Aligned provider + aligned SEC payload → `EVIDENCE_READY_UNQUALIFIED`, all six drivers, 2 periods.
- Provider operating-income divergence → `RECONCILIATION_REFUSED` (T49/T37 reconciler).
- Missing material driver → `INCOMPLETE_ANNUAL_FACTS`.
- Pretax is not substituted for operating income (the reconciler compares the provider's operating income to the SEC `OperatingIncomeLoss`; a mismatch refuses).

## 9. Debt gate regression results

- Negative SEC debt component → `debt_selection_ok=False` → `DEBT_SELECTION_REFUSED` → `RECONCILIATION_REFUSED`.
- Valid positive debt → `EVIDENCE_READY_UNQUALIFIED`.
- T42/T43/T45/T57 controls preserved (overlap, LT-total+current, duplicate, zero, signed comparison — unchanged; T58 verified at the composer level).
- Finance lease / cash remain **not** wired into any EV→equity bridge in T59; both still require their own non-negative/finite validation before future bridge consumption (documented requirement; not a T59 regression).

## 10. Qualification-boundary results

- `SecIngestionStatus` members: `EVIDENCE_READY_UNQUALIFIED`, `CIK_UNRESOLVED`, `CIK_MISMATCH`, `SEC_FETCH_FAILED`, `NO_ANNUAL_FACTS`, `INCOMPLETE_ANNUAL_FACTS`, `RECONCILIATION_REFUSED`, `SOURCE_NOT_INDEPENDENT` — **no `QUALIFIED`/`SOLVED`**.
- `SecIngestionResult.qualified` is a property that always returns `False`.
- `build_qualification_context(data)` with no evidence → `UNAVAILABLE_NO_EVIDENCE`.
- Success → `EVIDENCE_READY_UNQUALIFIED`, `as_dict()["qualified"] is False`.
- No qualification/signer contract modified; no key provisioned.

## 11. Exact independent test counts

| Group | Result |
|---|---|
| T59 + T55 + T57 | **103 passed** (31 + 42 + 30); T59 0 skips/xfail |
| Batch 1 `tests/test_[a-m]*.py` | 771 passed / 20 skipped |
| Batch 2 `tests/test_[n-z]*.py` | 2266 passed / 2 skipped |
| `tests/stress/` (incl t10) | 183 passed / 1 skipped |
| `tests/audit/` | 1673 passed / 3 skipped |
| **Total** | **4893 passed / 0 failed / 26 skipped** |

Matches T59's claimed baseline (4862 + 31 = 4893). Skips unchanged (26), not reclassified.
(The full-suite single-process run restarted once; the suite was completed in bounded batches
with identical totals.) ruff `E4,E7,E9,F` on the ingestion module + T59 test: **All checks passed**.

## 12. Claim verification table

| Claim | Status |
|---|---|
| 1. M3 used by the real SEC annual ingestion function | **Verified** (L366 composer) |
| 2. `_select_annual` no longer on the production path | **Verified** (not called) |
| 3. Real SEC client provenance is enforced | **Partially verified** (non-instances refused; subclass/injected-HTTP/monkeypatch accepted) |
| 4. Subclass/fake/monkeypatched client cannot establish independence | **Failed** (all three yield `independent=True`) |
| 5. Caller-created observations cannot establish independent provenance | **Verified** (composer has no independence concept; only the ingestion boundary sets `independent=True`) |
| 6. CIK and accession bound to the actual SEC response | **Verified** (CIK mismatch → `CIK_INVALID`; source_id/sha256 from outcome) |
| 7. Cutoff/availability fail-closed | **Partially verified** (drops not-available facts; `cutoff=None` skips) |
| 8. All six annual drivers reach reconciliation | **Verified** |
| 9. Provider values never become SEC evidence | **Verified** (reconciliation only) |
| 10. T57 debt refusal → reconciliation refusal | **Verified** (`DEBT_SELECTION_REFUSED` → `RECONCILIATION_REFUSED`) |
| 11. Qualification remains structurally unavailable | **Verified** (`qualified` returns `False`) |
| 12. No live valuation execution wiring introduced | **Verified** (only tests import the ingestion) |
| 13. No signer provisioning / M5 introduced | **Verified** |

## 13. Findings

### HIGH (latent) — F1 provenance boundary insufficient (claims 3/4)
- **Location:** `analysis/sec_evidence_ingestion.py:249-260` (`isinstance(client, SecEdgarClient)`).
- **Reproduction:** (a) `SecEdgarClient(client=FakeHTTP(fabricated_payload))`; (b) subclass overriding `fetch_companyfacts`; (c) monkeypatched `fetch_companyfacts`. All → `ingest_sec_evidence` returns `EVIDENCE_READY_UNQUALIFIED`, `independent=True`.
- **Actual vs expected:** fabricated SEC-looking data is accepted as independently sourced; expected only a real, non-injected SEC client.
- **Impact:** if wired to the live valuation, a caller-controlled/substituted client could feed fabricated "SEC" evidence that reconciles against an aligned provider and is marked independent. `sha256`/`source_id` prove body integrity, not origin.
- **Containment:** `qualified` structurally `False`; ingestion not wired to the live valuation; `build_qualification_context` fails closed without an accepted context. So no SOLVED today.
- **Required correction:** strengthen the boundary — `type(client) is SecEdgarClient` (exact type, no subclass), `getattr(client, "_client", None) is None` (no injected HTTP client), and reject `TEST_USER_AGENT`; ideally freeze `SecEdgarClient`/`__slots__` (or have `ingest_sec_evidence` construct the client internally). A robust fix touches `data/sec_edgar_client.py` (freeze/immutability), i.e. slightly beyond T59's one-module scope.

### LOW-1 — cutoff gate is optional (`cutoff=None` skips it)
- **Location:** `analysis/sec_evidence_ingestion.py:333-357` (`cutoff_dt is not None` guard).
- **Impact:** a caller passing `None`/naive datetime disables the availability gate. Caller-controlled (the cutoff is the caller's valuation date), not a security bypass; the production caller must supply a tz-aware cutoff. Missing availability is refused upstream by `extract_facts`.

### INFO — defense-in-depth branches
- `_debt_component_defect` non-finite/non-numeric branches are unreachable via the composer path (refused earlier at `compose_observation`); the live negative-debt hole is closed (T57).

## 14. F1 closure decision

**F1 is NOT fully closed.** Non-`SecEdgarClient` objects are refused, and caller-created observations cannot self-declare independence (the composer has no independence concept). But a **substituted real client** (injected fake HTTP, subclass, or monkeypatched method) is accepted as `independent=True` on fabricated payloads. The identity (CIK) is bound; the source (SEC origin) is not proven. F1 remains a **required amendment** before production wiring.

## 15. Production blockers (unchanged)

1. `ingest_sec_evidence` not wired into the live valuation execution.
2. F1 provenance boundary insufficient (HIGH above) — required before wiring.
3. TTM and balance-sheet SEC extraction not built.
4. Production signer not provisioned (`UNAVAILABLE_NO_KEY`); `qualified` structurally `False`.

## 16. Role A repair decision

**Required.** The M3 integration, cutoff gate, debt gate, and qualification boundary are accepted as correct. **A required amendment** strengthens the F1 provenance boundary (HIGH) before any production ingestion wiring: refuse subclasses/injected-HTTP/monkeypatched clients (exact type + no injected `_client` + reject test UA; ideally freeze the client). LOW-1 (optional cutoff) is a documentation/robustness note. No change to qualification contracts or financial gates is required or permitted.

---

*Verbose command logs retained in the audit session; not reproduced here.*

**Report SHA256:** `b9748ff9d449d6f7f8c896971505cd618ab4a59863aaf198a8131b95a707a53b`
