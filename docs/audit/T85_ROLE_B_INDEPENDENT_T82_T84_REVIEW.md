# T85 — Role B Independent Review: T82 + T84 Closure

**Role:** Independent Reviewer (Role B). Read-only. No source/test changes.
**Governing rule:** 宁可少一只 SOLVED，也不能多一只错误的 SOLVED.

---

## 1. Repository integrity

- Branch `agent/t18-a03-m5-phase1a-fix2`; **HEAD `fd99f4f`** (matches expected), before and after review.
- **T76/T78 hashes unchanged**: `historical_evidence_snapshot.py` `40fd7df0…`, `evidence_context_builder.py` `b1cdfa67…`, `models/reverse_dcf.py` `12da38e4…`, `final_qualification.py` `62991e6d…`, `test_t78…` `68fefd14…`.
- **T82/T84 hashes** (current): `analysis/security_identity.py` `c7e0e5b6…`, `analysis/share_count_evidence.py` `ead57f12…`, `data/models.py` `b6ccc3c9…`, `data/providers.py` `19730368…`, `data/share_count_engine.py` `f205029a…`, `tests/test_t84_amendments.py` `0e27979e…`.
- T84 footprint vs T82: `security_identity.py` (R1), `share_count_evidence.py` (R3), `share_count_engine.py` (+`provenance` field), `data/models.py`/`data/providers.py` (comments + non-field attrs), `tests/test_t84_amendments.py` (22 tests). No unexpected source/test changes. No commit/push/merge/PR/deploy.

## 2. R1 — SecurityIdentity direct-construction integrity: **CLOSED**

`verified_identifier()` no longer trusts `validation_status` alone. It re-validates:
- `isinstance(identity, SecurityIdentity)` (rejects dict/label input);
- `validation_status is VERIFIED`;
- `normalized_ticker` non-empty, ticker-shaped, already normalized (`normalize_ticker(nt)==nt`);
- **internal consistency**: `normalize_ticker(original_ticker)==normalized_ticker`;
- `_valid_cik(issuer_cik)` (present, all digits);
- `_valid_share_class(share_class)` (present, non-blank).

Adversarial probe (all return `None` except the valid builder): missing CIK; missing share class; non-digit CIK; blank share class; invalid ticker; inconsistent `original_ticker`; lowercase normalized ticker; non-VERIFIED status with full fields; dict input. Valid builder VERIFIED → `'GOOGL'`. `SecurityIdentity` is `frozen=True` → mutation raises `FrozenInstanceError`. Cross-class (GOOG vs GOOGL) are distinct tickers → distinct identifiers (the identifier is the ticker; `build_security_identity` never produces an inconsistent VERIFIED). **No caller can obtain a non-None verified identifier from an internally inconsistent identity; no cross-security reuse.**

## 3. R2 — MarketData mutable `security_identifier` boundary: **ACCEPTABLE (documented mutable)**

T84 retained the plain mutable attribute (a read-only property broke **314** tests because the T72 evidence-ingestion contract assigns `market.security_identifier`). It is **honestly a mutable field, not intrinsically non-forgeable**. Its safety rests on separation + gate:
- Assignment never touches `security_identity`; `verified_identifier(security_identity)` stays `None` (assignment cannot mint a VERIFIED identity).
- `_security_identity_issue` (T74/T76/T78 gate): mismatch ticker → `SECURITY_IDENTIFIER_MISMATCH`; non-ticker (FIGI) → `SECURITY_IDENTITY_UNVERIFIABLE`; matching ticker → `None` (passes identity only; other gates remain — cannot upgrade `final_status` alone).
- Target ticker independently bound at the qualification boundary (T76 builder `target_ticker=data.ticker`; T78 `ticker=data.ticker`).
- `security_identifier`/`security_identity` excluded from `valuation_input_identity._object_fields` (`dataclasses.fields`) → no fingerprint perturbation.
- Verified separately: arbitrary assignment, mismatch rejection, FIGI rejection, match → None.

## 4. R3 — Provenance-to-ShareFact binding: **FAIL-CLOSED (safe); fact-level binding = missing link**

`data/share_count_engine.py`: `ShareFact` gains `provenance: Optional[Any] = field(default=None, compare=False, repr=False)`; it is **frozen** and the field is excluded from `as_dict` and from equality.

`analysis/share_count_evidence.py::_trusted_provenance(fact)`:
- requires `isinstance(fact.provenance, _EvidenceProvenance)` AND `verify_production_provenance(fact)`.

`_EvidenceProvenance` (T66) authenticates: the **`composition_digest`** (HMAC of the M3 composition — accepted observations + mapping decisions + refusals + debt_selection_ok) + `cik` + `accession` + `payload_sha256`, and requires `status is EVIDENCE_READY_UNQUALIFIED`, `independent is True`, marker identity. `verify_production_provenance(result)` calls `prov.verify(result.composition, cik, accession, payload_sha256)`.

**Exactly what the T66 capability authenticates:** the **upstream M3 composition/payload** (and CIK/accession/payload_sha256) — **not** the individual `ShareFact` fields (value/unit/basis/scope/period/availability/target identity). A `ShareFact` has **no `composition`/`payload_sha256`**, so `verify_production_provenance(fact)` sees `composition is None` → `False` → `UNTRUSTED_PROVENANCE`.

Verified fail-closed (all `qualified=False`): fixture fact; manual fact claiming `source="SEC"`; string/enum provenance; forged `_EvidenceProvenance` attached (composition None → verify False; and `ShareFact` is frozen so `provenance` cannot be assigned post-construction → `FrozenInstanceError`); `dataclasses.replace` drops provenance (default None); `as_dict` excludes it. **No reachable caller path yields `qualified=True`** — the builder is fail-closed for every ordinary caller, fixture, mock, or manually modified fact.

**Missing link (required amendment for future wiring):** the T66 capability binds the **composition**, not the exact `ShareFact` fields. To ever qualify a genuine SEC `ShareFact`, the fact must carry the composition digest (or a new capability that HMAC-binds value/unit/basis/scope/cik/accession/period/availability/target identity). Until then the builder must remain fail-closed. This is not a current false-qualified path — it is the honest gap between "semantic pass" and "trusted SEC provenance".

## 5. Share-count semantic integrity

Effective (independently verified, adversarial combinations): basis↔caliber (`BASIS_MISMATCH`); weighted-average vs point-in-time distinction; issuer-wide vs class-specific scope (`ISSUER_SCOPE_IS_CLASS`/`CLASS_SCOPE_UNSUPPORTED`/`CLASS_MEMBER_MISMATCH`); CIK (`CIK_MISMATCH`); accession (`ACCESSION_MISMATCH`); availability cutoff (`AVAILABILITY_AFTER_CUTOFF`/`UNPARSEABLE`); raw-share unit (`UNIT_MISMATCH`); positive value (`VALUE_INVALID`); missing basis/scope. A semantic pass is distinct from trusted provenance (the `UNTRUSTED_PROVENANCE` gate is checked **after** the semantic checks, so a semantically valid fact still fails closed without provenance).

## 6. Production integration status

- No SEC production ingestion wiring (ingestion/bridge/composer imported only by tests + the bridge itself).
- No `/val`, pipeline, router, report, or dashboard qualification wiring from T82/T84 (`analysis/share_count_evidence.py` imported only by tests; `analysis/security_identity.py` imported only by the Yahoo provider to record a TICKER_ONLY record with `security_identifier=None`).
- No production signer; no M5 activation.
- T76/T78/T80 protections unchanged (hashes match).
- No developer cache contamination introduced (T80 isolation intact; full suite green).

## 7. Regression

| Group | Result |
|---|---|
| T82 focused (25) + T84 focused (22) | **47 passed** |
| Full suite `pytest tests/` | **5078 passed / 25 skipped / 0 failed** |
| Ruff (E4,E7,E9,F) on T82/T84 files | clean |

5078 = T80 baseline 5056 + 22 T84 tests — **matches the T84 reported regression exactly; 0 new failures.**

## 8. Verdict

**ACCEPT WITH REQUIRED AMENDMENTS.**

- **R1 — CLOSED.** `verified_identifier` fully re-validates; no inconsistent identity yields an identifier; frozen; no cross-security reuse.
- **R2 — ACCEPTABLE.** `security_identifier` is a documented mutable metadata field (not a VERIFIED identity, not qualification authority); safety via separation from `security_identity` + the ticker gate. Not claimed non-forgeable.
- **R3 — FAIL-CLOSED (safe).** No caller/fixture/mock/manual fact can obtain `qualified=True`; provenance is frozen and dropped on replace/serialize. **Required amendment:** fact-level binding to the exact `ShareFact` fields is not demonstrated — the T66 capability binds the upstream composition, and `ShareFact` carries no composition; a genuine-SEC `ShareFact` binding must be added before any future qualification.

No material identity/provenance/qualification bypass and no false-VERIFIED / false-qualified / false-SOLVED path exists in the reviewed scope (production is unwired; the builder fails closed). The remaining R3 item is a bounded, documented amendment for the future wiring, not a live defect.

## 9. Status lines

1. R1 identity integrity: **CLOSED.**
2. R2 MarketData identity boundary: **ACCEPTABLE (documented mutable; fail-closed via gate).**
3. R3 provenance-to-ShareFact binding: **FAIL-CLOSED (safe); fact-level binding = required amendment (missing link).**
4. Share-count semantic integrity: **enforced.**
5. Production SEC integration: **NOT AUTHORIZED.**
6. Production readiness: **BLOCKED.**
7. M5: **PROHIBITED.**

No source or test changes were made by Role B; nothing committed.

**Report SHA256:** `6133a4b7029b080d85ca624c64378b1d4ad1695a77a7b796b94eb02d1fdbbbe6`
