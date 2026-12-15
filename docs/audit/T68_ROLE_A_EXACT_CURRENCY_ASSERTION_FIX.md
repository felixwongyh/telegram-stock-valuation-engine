# T68 — Role A: Exact Currency Refusal Assertion Fix

Governing rule: **宁可少一只 SOLVED，也不能多一只错误的 SOLVED.**
Scope: T67 finding **R1 only** — make the A3 currency-refusal assertion exact.
**Test-only amendment; no production source change.**

## 1. Baseline

| Item | Value |
|---|---|
| Branch | `agent/t18-a03-m5-phase1a-fix2` |
| HEAD | `b85f8dd97f2edc395eef647b8cf97b9501b20e50` |
| Working tree | T64/T66 work present (uncommitted): `M CHANGELOG.md`, `M analysis/sec_evidence_ingestion.py`, `?? analysis/sec_evidence_bridge.py`, `?? tests/test_t64_sec_evidence_bridge.py`, T63–T67 docs |
| Production shas (pre-T68) | ingestion `bdd8f375…`, bridge `2ebb5a69…` |

## 2. Exact assertion change

`TestRealFinancialDataCurrencyRefusal::test_real_financial_data_reaches_currency_refusal`
(`tests/test_t64_sec_evidence_bridge.py`):

Before (membership — an unexpected extra reason could still pass):
```python
assert "CURRENCY:EVIDENCE_CURRENCY_MISSING" in built.reasons
```
After (exact tuple equality):
```python
assert tuple(built.reasons) == ("CURRENCY:EVIDENCE_CURRENCY_MISSING",)
```
All other assertions are preserved: no `IdentityError`, no
`CONTEXT_CONSTRUCTION_ERROR`, `built.status == "REJECTED"`, `built.status != "QUALIFIED"`,
`built.context is None`. The test still builds a genuine `FinancialData` with real
`MarketData` and `FinancialStatement` (no `SimpleNamespace`/mock).

## 3. Files changed

| File | Change | sha256 |
|---|---|---|
| `tests/test_t64_sec_evidence_bridge.py` | one assertion (membership → exact tuple) + comment | `64042910…` |

No production source changed: `analysis/sec_evidence_ingestion.py` and
`analysis/sec_evidence_bridge.py` hashes are **identical** to T66 (`bdd8f375…`,
`2ebb5a69…`).

## 4. Focused and full test results

| Group | Result |
|---|---|
| Focused `TestRealFinancialDataCurrencyRefusal` | 1 passed |
| Focused + regression batch (T64/T66, T61, T55, T57, T43, T41, T37×5, T39, T27, T29, T31, T33, reporting, share-basis, precision, golden) | **589 passed** |
| Full: top-level | 3104 passed / 22 skipped |
| Full: audit controls | 1673 passed / 3 skipped |
| Full: stress (excl t10) | 165 passed / 1 skipped |
| Full: stress t10 (mutation) | 18 passed |
| **Total** | **4960 passed / 0 failed / 26 skipped** |

## 5. Ruff

`ruff check --select E4,E7,E9,F tests/test_t64_sec_evidence_bridge.py` → **All checks passed!**

## 6. Mutation result

Temporarily augmented the observed reasons with an extra reason
(`tuple(built.reasons) + ("CURRENCY:EXTRA_UNEXPECTED",)`) to simulate an unexpected
additional refusal: the exact-tuple assertion **failed** (1 failed). Restored
immediately; sha re-verified (`64042910…`); **no mutation markers remain**
(`grep -c EXTRA_UNEXPECTED == 0`).

## 7. Final diff and hashes

- Only the test file changed (assertion + comment). Production ingestion/bridge hashes
  unchanged vs T66.
- Test file sha256: `640429101735e0e5b451e7777aa6eb2d7be735e709b002bc6eee4d6c92d2aa8f`.

## 8. Confirmation

No production ingestion/bridge code, provenance minting/digest/verification,
qualification logic, currency validation, `/val`, `ValuationPipeline`, `ModelRouter`,
routing, signer, TTM/BS, or M5 work was changed; no commit/push/merge/PR/deploy.
**Production Readiness remains BLOCKED.**

**T68 Role A implementation complete — pending independent Role B review.**
