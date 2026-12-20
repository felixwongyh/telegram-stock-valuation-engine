# T97 — R-B1 Dimensions Trust Gate Tightening

Bounded fix: `_dimensions_trust_ok` now accepts **only** explicitly trusted
dimensions (`DimensionInfo.is_trusted` = STRUCTURED / EMPTY_STRUCTURED). MISSING is
now rejected (R-B1). Baseline `agent/t18-a03-m5-phase1a-fix2` @ `fd99f4f`.

Governing rule: **宁可少一只 SOLVED，也不能多一只错误的 SOLVED。**

## 1. Integrity

- Branch `agent/t18-a03-m5-phase1a-fix2`; HEAD `fd99f4f` **before and after**.
- No commit/push/merge/PR/deploy; no cache contamination; no unrelated files.

## 2. Changed files (SHA256)

| File | sha256 | Change |
|---|---|---|
| `analysis/share_count_evidence.py` | `994cd1e6…` | `_dimensions_trust_ok` → `parse_dimensions(...).is_trusted` (single authoritative rule) |
| `tests/test_t97_dimensions_trust_gate.py` | `095c2fe7…` | new (17 tests) |
| `tests/test_t95_dimensions_trust.py` | `41830700…` | 1 assertion updated: MISSING is now rejected |

No `telegram_bot/`, `reporting/`, `models/router`, `main.py`; no `_EvidenceProvenance`
/ `_composition_digest` / `_fact_binding_payload` change; no ingestion wiring.

## 3. Implementation

Before (R-B1 defect): `return kind not in (LEGACY_OPAQUE, INVALID)` — **accepted
MISSING**. After:

```python
def _dimensions_trust_ok(fact: Any) -> bool:
    return parse_dimensions(_get(fact, "dimensions")).is_trusted
```

`DimensionInfo.is_trusted` is the single authoritative rule:
`kind in (STRUCTURED, EMPTY_STRUCTURED)`. Thus:
- STRUCTURED → accepted;
- EMPTY_STRUCTURED → accepted (issuer-wide);
- MISSING → **rejected**;
- LEGACY_OPAQUE → rejected;
- INVALID → rejected;
- unexpected types / malformed / parser errors → `parse_dimensions` returns INVALID →
  `is_trusted` False → fail closed.

No duplicated trust logic (the three call sites — `verify`, `_mint`,
`_trusted_provenance` — all delegate to the one gate). No new signer/authority/bypass.

## 4. MISSING representation (confirmed)

- **Genuine extraction**: `_enrich_from_filing_xbrl` uses
  `canonical_dimensions(ff.dimensions)` → `v1:[]` (EMPTY_STRUCTURED) for issuer-wide,
  `v1:[...]` (STRUCTURED) otherwise — never MISSING. So genuine issuer-wide facts
  remain trusted.
- **Legacy callers**: `ShareFact(dimensions="")` → LEGACY_OPAQUE;
  `ShareFact(dimensions=None)` → MISSING. Both rejected (correct: neither is a
  genuine structured issuer-wide).

MISSING is **not** converted to EMPTY_STRUCTURED; legacy strings are not parsed or
upgraded; axis/member are not stripped/lowercased/casefolded.

## 5. Tests

`tests/test_t97_dimensions_trust_gate.py` (17):
- STRUCTURED accepted; EMPTY_STRUCTURED accepted.
- MISSING / LEGACY_OPAQUE / untagged-legacy / INVALID rejected.
- Unexpected types and malformed values (42, [], dict, bytes, non-string member,
  non-list, unsorted) fail closed.
- A MISSING-dimensions ShareFact cannot become trusted through the gate
  (`UNTRUSTED_PROVENANCE`).
- A **crafted** `xbrl-dims/v1:[[…]]` string classifies as STRUCTURED but still yields
  `UNTRUSTED_PROVENANCE` — classification is not provenance authentication.
- T88 fact digest changes with dimensions; T90 decision-fingerprint bound in
  `_composition_digest`.

## 6. Mutation results (executed)

All executed against `tests/test_t97_dimensions_trust_gate.py`; source restored and
hash-verified (`restored OK: True`):

| Mutation | Result |
|---|---|
| M1 gate accepts MISSING | **caught** |
| M2 gate accepts every non-legacy value | **caught** |
| M3 gate accepts INVALID | **caught** |
| M4 gate rejects EMPTY_STRUCTURED | **caught** |
| M5 bypass `is_trusted` (always True) | **caught** |

5/5 executed and caught. No mutation claimed without execution.

## 7. Regression

| Group | T95 | T97 |
|---|---|---|
| Top-level | 3347 / 21 | **3364 / 21** (+17) |
| Stress (excl t10) | 165 / 1 | **165 / 1** |
| Stress t10 | 18 | **18** |
| Audit | 1673 / 3 | **1673 / 3** |

**Total: 5220 passed / 25 skipped / 0 failed.** Focused T95/T93/T88–T90: 177 passed.
Ruff (`E4,E7,E9,F`) on changed files → **All checks passed.**

## 8. Invariants intact

- T66 `_EvidenceProvenance` **unchanged**; `_composition_digest` **unchanged**.
- T93 tagged representation + canonical serialization **unchanged**.
- T95 collision prevention + legacy fail-closed **preserved** (MISSING tightened only).
- T88–T90 fact binding, exact-one matching, decision-fingerprint binding, CIK/
  accession/payload identity checks **unchanged**.
- `_trusted_provenance` / `_mint` / `verify` **not weakened** (MISSING now also fails).
- No `/val`, router, report, dashboard, Telegram, or SOLVED-qualification change.

## 9. Final status

- T88–T90 binding: **CLOSED**
- T91 review: **ACCEPTED**
- T93 bridge components: **implemented but not fully wired**
- T94 R-A1 / T96 R-B1: **fixed by T95/T97, pending Role B review**
- **Genuine SEC ShareFact producer: NOT AVAILABLE**
- **Positive genuine SEC ShareFact path: NOT AVAILABLE**
- Production SEC integration: **NOT AUTHORIZED**
- Live qualification wiring: **NOT AUTHORIZED**
- Production readiness: **BLOCKED**
- M5: **PROHIBITED**
