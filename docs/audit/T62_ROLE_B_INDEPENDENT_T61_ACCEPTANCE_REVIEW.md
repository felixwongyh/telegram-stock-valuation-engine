# T62 — Role B Independent Acceptance Review of T61 (SEC Provenance Boundary Fix)

**Role:** Independent Reviewer (Role B). No production/test changes; audit docs only.
**Governing rule:** 宁可少一只 SOLVED，也不能多一只错误的 SOLVED.

---

## 1. Formal verdict

**ACCEPT.**

Ordinary production client/transport substitution paths are closed; the production
construction path is independently verified; the cutoff is mandatory and timezone-aware;
the T59 test changes preserve coverage; qualification/composer/debt controls are intact;
the full regression passes. No material unresolved defect. Two **LOW** observations are
recorded (§11) that do not affect qualification.

- **Production Readiness: BLOCKED.**
- **Live valuation wiring: NOT authorized.**
- **M5: PROHIBITED.**

## 2. Repository integrity and hashes

- Branch `agent/t18-a03-m5-phase1a-fix2`; **HEAD `4f617bc`** (unchanged before/after).
- `analysis/sec_evidence_ingestion.py` sha256
  `6905e0079b82cf83749aaee887da44d91fa1936682046a4227f71410a1caef90` (matches T61).
- `analysis/sec_concept_mapping_composer.py` (T55/T57) sha256
  `b7a82d9d8053c86a881a15f21c631569894c34b39f062a70d38d8f02d85e6f9f` (unchanged).
- `tests/test_t61_sec_provenance_boundary.py` sha256
  `7790fbd3fc08d1975119d97a8c87c5426e0b7821e7e97e695dda12f2a7cf3fc1`.
- `tests/test_t59_m3_sec_ingestion_integration.py` sha256
  `f24aed67597cc51ebd32fcb6f781582e39b6bcdc9673060d3485979a0c5e131d`.
- Both test files are **untracked** (no committed baseline → no `git diff` for the T59
  change; assessed by reading the current assertions + the T60-recorded originals).
- T61 footprint is limited to the ingestion module + T61 test + T59 test (2 assertions) +
  T61 docs + CHANGELOG. No other production file changed. Role B added only T62 docs.

## 3. F1 closure decision — **CLOSED (ordinary production paths)**

The source-independence decision is now:
- `client is None` → the ingestion **constructs its own** `SecEdgarClient()` and only then
  sets `independent=True`; a construction failure → `SOURCE_NOT_INDEPENDENT`.
- `client is not None` → `isinstance(SecEdgarClient)` (else `SOURCE_NOT_INDEPENDENT`), then
  **always `independent=False`** — a reconciliation input, never production-independent.
- There is **one** `EVIDENCE_READY_UNQUALIFIED` result site (L508) and it uses the computed
  `independent`; no alternate success path bypasses the boundary.
- The five `independent=` sites (L379/413/436/451/497) all carry the computed value.

## 4. Production construction-path findings (independently verified)

Traced `client=None` → `SecEdgarClient()`:
- `__init__` → `_resolve_user_agent(...)` requires a real contact (`SEC_CONTACT_EMAIL`);
  `TEST_USER_AGENT` + default transport raises (it cannot reach the real transport).
- `_client` is `None` → `_fetch` → `_build_http_client()` → `httpx.Client(...)` (real transport).
- `fetch_companyfacts(cik)` → `_COMPANYFACTS_URL.format(cik=c)` → `_fetch` (official SEC
  Company Facts endpoint).
- A constructor failure is contained → `SOURCE_NOT_INDEPENDENT`.
No caller-controlled transport, endpoint, fetch callback, or test configuration enters the
production path (`client=None`).

## 5. Client/transport substitution results (independent probe)

| Case | Result |
|---|---|
| FakeHTTP injected into real client | `EVIDENCE_READY_UNQUALIFIED`, `independent=False` |
| Custom transport | `independent=False` |
| `TEST_USER_AGENT` client | `independent=False` |
| Subclass overriding `fetch_companyfacts` | `independent=False` |
| Instance-level monkeypatched fetch | `independent=False` |
| Correct CIK + fabricated payload | `independent=False` |
| Non-`SecEdgarClient` object | `SOURCE_NOT_INDEPENDENT` |
| `client=None` with no real UA | `SOURCE_NOT_INDEPENDENT` |
| Wrong CIK | `NO_ANNUAL_FACTS` (`CIK_INVALID`) |
| Cross-company replay | `NO_ANNUAL_FACTS` |
| Provider snapshot replay | reconciliation input only → `independent=False` |
| **Class-level monkeypatch on production path** | `independent=True` (documented limit, §6) |

So a caller-supplied client **never** obtains `independent=True`, even as an exact
`SecEdgarClient` instance.

## 6. Class-level monkeypatch limitation — assessment

T61 documents class-level monkeypatching of the production client's internals
(`_build_http_client` / `fetch_companyfacts`) and `_COMPANYFACTS_URL` as runtime tampering.
I reproduced it: with `SEC_CONTACT_EMAIL` set and `SecEdgarClient._build_http_client`
monkeypatched, `client=None` yields `EVIDENCE_READY_UNQUALIFIED, independent=True`.

Assessment: this is **runtime tampering inside the Python process**, not an ordinary
production input. The implementation **documents** the limitation and does **not** overstate
protection (no SHA256-as-origin claim). Ordinary production inputs (a caller passing
`client=...`) cannot exploit it (they get `independent=False`). Per the review criteria, this
is **not** classified as a blocker. It remains the acknowledged boundary of a pure-Python
in-process design.

## 7. T59 test-change assessment

Two T59 assertions changed `independent is True` → `independent is False` for a fake-transport
client:
- `test_filing_identity_and_provenance_intact`: the old `independent is True` **encoded the
  T60 defect** (a fake transport treated as independent). The new expectation matches the
  fixed boundary; the **provenance checks are preserved** (`cik`, `accession`,
  `payload_sha256`, `provenance.cik`, `provenance.accession_number`).
- The mismatched-CIK test: `ing.independent is False`; the `NO_ANNUAL_FACTS` (CIK refusal) and
  `ing.qualified is False` checks are preserved.

The changes **do not** remove behavioral coverage; they correct the independence expectation.
The new positive control (`test_production_construction_proceeds`) exercises the intended
production construction path (`client=None` + real UA + injected transport); the test-seam
success control remains explicitly non-independent.

## 8. Qualification and debt regression — intact

- `SecIngestionStatus` has no `QUALIFIED`/`SOLVED`; `qualified` is a property returning
  `False`. `CUTOFF_INVALID` is a refusal, not a qualification.
- Composer still controls concept mapping (`compose_metric_observations` at L423);
  `_select_annual` is off the production path.
- T57 negative-debt guard active (`debt_selection_ok` → `DEBT_SELECTION_REFUSED` →
  `RECONCILIATION_REFUSED`); T42/T43 debt-family and T45 signed/non-negative/magnitude
  policies unchanged (T3x/T4x suite green).
- No evidence → `build_qualification_context` → `UNAVAILABLE_NO_EVIDENCE`.
- Provider values remain reconciliation inputs; they are never promoted to SEC evidence.

## 9. Cutoff correctness — verified

`_normalise_cutoff` returns a UTC-normalised tz-aware datetime or `None`; the ingestion
refuses `CUTOFF_INVALID` for `None`/naive/non-datetime. The gate is **mandatory** (no skip);
`avail.astimezone(timezone.utc) <= cutoff_utc` compares in UTC (mixed offsets correct); a
non-tz-aware `avail` is excluded; no available facts → `NO_ANNUAL_FACTS`
(`NO_AVAILABLE_FACTS_AT_CUTOFF`). The inclusive boundary (`availability <= cutoff`) is
preserved and tested. All ingestion call sites are tests (no production caller); the
production caller must supply a tz-aware cutoff.

## 10. Independent test counts (Role B runs)

| Group | Result |
|---|---|
| T61 + T59 + T55 + T57 + T47 + T49 + T51 | **230 passed** |
| T3x/T4x qualification/evidence/regression (14 files) | **284 passed** |
| `tests/test_[a-m]*.py` | 771 passed / 20 skipped |
| `tests/test_[n-z]*.py` | 2295 passed / 2 skipped |
| `tests/stress/` | 183 passed / 1 skipped |
| `tests/audit/` | 1673 passed / 3 skipped |
| **Total** | **4922 passed / 0 failed / 26 skipped** |

Ruff `E4,E7,E9,F` on the ingestion module + T61 test: **All checks passed**.

Mutation (record sha256 → mutate → confirm failures → restore → verify sha256):

| Mutation | Result | Restored sha256 |
|---|---|---|
| Disable source boundary (test seam `independent=False` → `True`) | **9 failed** / 20 passed | `6905e007…` (verified) |
| Disable mandatory cutoff (`if cutoff_utc is None:` → `if False:`) | **3 failed** / 26 passed | `6905e007…` (verified) |

## 11. Remaining defects (classified)

- **CRITICAL:** none.
- **HIGH:** none.
- **MEDIUM:** none.
- **LOW-1 (pre-existing, test-only escape):** `require_real_client=False` (not the production
  default) with a non-`fetch_companyfacts` object raises `AttributeError` (and a raising
  duck-typed client propagates its exception) instead of a controlled refusal. Not a
  false-SOLVED (a caller-supplied client still yields `independent=False`; `qualified` is
  `False`); not the production default; pre-existing (not T61-introduced). Recommend, before
  live wiring, refusing `require_real_client=False` outside tests or wrapping the fetch in a
  controlled refusal.
- **LOW-2 (future-wiring note):** `reconciled` is `True` for a caller/test-supplied client
  (`independent=False`). Downstream consumers must gate on `independent` (and `qualified`),
  not `reconciled` alone. Not a current defect (ingestion not wired).

## 12. Live wiring authorization

**Live valuation wiring is NOT authorized.** Production Readiness remains BLOCKED: ingestion
not wired to the live valuation; TTM and balance-sheet extraction not built; production
signer unprovisioned (`qualified` structurally `False`); class-level monkeypatch is an
acknowledged runtime-tampering limit. M5 remains PROHIBITED.

---

**T62 Role B independent review complete — verdict ACCEPT.**
Production Readiness BLOCKED. Live wiring NOT authorized. M5 PROHIBITED.

**Report SHA256:** `e2a5080c11387c36f5b8ca3c19b69acf0e7a940ce2f7d8262bd6a71afbc17408`
