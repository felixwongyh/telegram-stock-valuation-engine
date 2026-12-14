# T61 — Role A: SEC Provenance / Client-Substitution Boundary Fix

**Scope:** repair T60 finding F1 (client/transport substitution treated as SEC-source
independence) and T60 LOW-1 (cutoff gate was optional). Personal single-user valuation
system. No valuation formulas, WACC, growth assumptions, solver tolerances, qualification
thresholds, or composer behaviour changed. No commit/push/merge/PR/deploy.

**Governing principle:** 宁可少一只 SOLVED，也不能多一只错误的 SOLVED。

---

## 1. Root cause of F1

`ingest_sec_evidence` used `isinstance(client, SecEdgarClient)` as its only proof of SEC
source independence. `SecEdgarClient` is a regular (non-frozen) class with an injectable
HTTP client (`client=` constructor arg; `self._client`), and `_finish` computes
`sha256 = hashlib.sha256(body)` — body integrity, **not** SEC origin. A Python type check
therefore did not prove provenance: a real `SecEdgarClient` with an injected fake HTTP
transport, a subclass overriding `fetch_companyfacts`, or a monkeypatched fetch method all
passed `isinstance` and produced `independent=True` on fabricated payloads. CIK identity
(bound via `extract_facts(expected_cik=...)`) is necessary but not sufficient.

## 2. Exact production boundary change

`analysis/sec_evidence_ingestion.py`:

- `client` is now **optional** (`client: Any = None`).
- **Production path** (`client is None`): the ingestion constructs its **own**
  `SecEdgarClient()` (production User-Agent from `SEC_CONTACT_EMAIL`, real transport,
  official `_COMPANYFACTS_URL`). Only this path sets `independent = True`. If the
  construction fails (no real UA), it returns `SOURCE_NOT_INDEPENDENT`.
- **Caller/test-supplied client** (`client is not None`): still must be a
  `SecEdgarClient` (else `SOURCE_NOT_INDEPENDENT`), but the result is **always
  `independent = False`** — a reconciliation input, never proof of independent SEC
  provenance.
- The five `independent=True` result sites now carry the computed `independent` value.

The trust boundary is documented in the function docstring, including its limitation.

## 3. Substitution paths now rejected

| Path | Behaviour |
|---|---|
| `object()` / non-`SecEdgarClient` | `SOURCE_NOT_INDEPENDENT` |
| Real `SecEdgarClient` + injected FakeHTTP | `EVIDENCE_READY_UNQUALIFIED`, `independent=False` |
| Subclass overriding `fetch_companyfacts` | `independent=False` |
| Instance-level monkeypatched fetch | `independent=False` |
| Custom / alternate-endpoint transport | `independent=False` |
| `TEST_USER_AGENT` client | `independent=False` |
| Missing/invalid production UA (`client=None`) | `SOURCE_NOT_INDEPENDENT` |
| Normal production construction (`client=None`, real UA) | `independent=True` → M2/M3 checks |

## 4. Runtime-tampering limitations (honest)

This closes **ordinary** client/transport substitution through the production API. It does
**not** defend against runtime tampering **inside** the Python process: a class-level
monkeypatch of `SecEdgarClient._build_http_client` / `fetch_companyfacts`, or of the module
`_COMPANYFACTS_URL` constant, can still substitute the production client's transport. This
limit is demonstrated by `test_class_level_monkeypatch_is_documented_limit` and is **not**
claimed closed. No cryptographic attestation is added; SHA256 is not treated as proof of
SEC origin.

## 5. Mandatory cutoff behaviour

`_normalise_cutoff(cutoff)` returns a UTC-normalised tz-aware datetime or `None`. The
ingestion now refuses `CUTOFF_INVALID` when `cutoff` is `None`, naive, or non-`datetime`
(previously the gate was silently skipped). Availability comparisons are normalised to UTC
(`avail.astimezone(timezone.utc) <= cutoff_utc`), so mixed offsets compare correctly. The
inclusive boundary (`availability <= cutoff` → kept) is preserved and tested. Existing
callers passing `t18.CUTOFF` (tz-aware UTC) are unaffected.

## 6. Test and mutation results

New suite: `tests/test_t61_sec_provenance_boundary.py` — **29 tests** (client substitution
10, identity/replay 4, cutoff 7, qualification boundary 4, regression preservation 4).
Updated `tests/test_t59_m3_sec_ingestion_integration.py`: two `independent is True`
assertions (which encoded the defect for a fake transport) now assert `independent is
False`; the CIK/accession/sha256 provenance checks and `qualified is False` are unchanged.

- Targeted: T61+T59+T55+T57+T47+T49+T51 → **230 passed**.
- Full suite (bounded batches): `test_[a-m]*` 771/20 skipped; `test_[n-z]*` 2295/2 skipped;
  `tests/stress/` 183/1 skipped; `tests/audit/` 1673/3 skipped →
  **total 4922 passed / 0 failed / 26 skipped** (T59 baseline 4893 + 29 T61).
- Ruff `E4,E7,E9,F` on the ingestion module + T61 test: **All checks passed**.

Mutation tests (record sha256 → mutate → confirm failures → restore → verify sha256):

| Mutation | Result | Restored sha256 |
|---|---|---|
| Disable source boundary (test seam `independent=False` → `True`) | **9 failed** / 20 passed | `6905e007…` (verified) |
| Disable mandatory cutoff (`if cutoff_utc is None:` → `if False:`) | **3 failed** / 26 passed | `6905e007…` (verified) |

## 7. Production files changed and hashes

- `analysis/sec_evidence_ingestion.py` — **changed**; sha256
  `6905e0079b82cf83749aaee887da44d91fa1936682046a4227f71410a1caef90`.
- `tests/test_t61_sec_provenance_boundary.py` — **new**; sha256
  `7790fbd3fc08d1975119d97a8c87c5426e0b7821e7e97e695dda12f2a7cf3fc1`.
- `tests/test_t59_m3_sec_ingestion_integration.py` — **modified** (2 assertions); sha256
  `f24aed67597cc51ebd32fcb6f781582e39b6bcdc9673060d3485979a0c5e131d`.
- `analysis/sec_concept_mapping_composer.py` (T55/T57) — **unchanged**; sha256
  `b7a82d9d8053c86a881a15f21c631569894c34b39f062a70d38d8f02d85e6f9f`.
- Pre-existing prod files (`evidence_context_builder.py`, `metric_reconciliation.py`,
  `production_signer.py`) — untouched by T61.

Branch `agent/t18-a03-m5-phase1a-fix2`; HEAD `4f617bc` (unchanged before/after).

## 8. Work explicitly not performed

- No M5; no Telegram / live valuation wiring; no TTM or balance-sheet ingestion.
- No production signer / keys; `SecIngestionResult.qualified` remains structurally `False`.
- No valuation/WACC/growth/solver-tolerance/qualification-threshold changes.
- No weakening of any refusal or qualification rule; T42/T43/T45/T57 debt controls and the
  T55/T57 composer contract preserved.
- No enterprise multi-user security or unrelated infrastructure.
- No commit / push / merge / PR / deploy.
- The class-level monkeypatch runtime-tampering limit is **not** closed (documented).

---

**T61 Role A implementation complete — pending independent Role B review.**
Production Readiness remains BLOCKED. M5 remains PROHIBITED.

**Report SHA256:** `ea243bd0bd50a060cb7f365cfadb11514e2570316782f8e31b12bd9f33cf0e84`
