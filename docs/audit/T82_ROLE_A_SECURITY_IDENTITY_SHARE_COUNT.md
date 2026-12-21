# T82 — Role A: MarketData Security Identity + SEC Share-Count Evidence

Narrow foundation for Reverse DCF. **No production route wired.** Baseline
`agent/t18-a03-m5-phase1a-fix2` @ `fd99f4f`; T76/T78/T80 preserved (uncommitted).
No commit/push/merge/PR/deploy.

Governing rule: **宁可少一只 SOLVED，也不能多一只错误的 SOLVED.**

## 1. MarketData identity schema (Part A)

`MarketData` (data/models.py) gains two **non-dataclass-field** attributes, set in
`__post_init__` with defaults, so they are **excluded** from
`analysis.valuation_input_identity._object_fields` (which enumerates
`dataclasses.fields`) — zero perturbation of any existing valuation-input
fingerprint:

| Attribute | Type | Meaning |
|---|---|---|
| `security_identifier` | `Optional[str]` | Canonical **verified** identifier string. Set **only** when the security identity is fully `VERIFIED`; otherwise `None` (fail closed). |
| `security_identity` | `Optional[SecurityIdentity]` | The auditable record: `identifier_type`, `original_ticker`, `normalized_ticker`, `issuer_cik`, `share_class`, `source`, `provenance`, `validation_status`, `reasons`. |

Contract module `analysis/security_identity.py`:
- `SecurityIdentityStatus ∈ {VERIFIED, ISSUER_ONLY, TICKER_ONLY, AMBIGUOUS, ABSENT}`.
- `build_security_identity(...)`: `VERIFIED` requires **ticker + issuer CIK +
  share class**; **CIK-only → ISSUER_ONLY** (a CIK identifies the *issuer*, not a
  share class); **ticker-only → TICKER_ONLY** (not independent proof); conflicting
  ticker/CIK → **AMBIGUOUS**; empty → **ABSENT**.
- `verified_identifier(identity)` returns the canonical string **only** for a
  `VERIFIED` identity, else `None` — so an unverified identity can never
  masquerade as verified in `MarketData`.
- `normalize_ticker`: upper/strip only — suffixes (`0700.HK`) and leading zeros
  (`00700`) preserved; never `int()`-coerced; no equivalence inference.

## 2. Yahoo provider identity support (Part B) — PARTIAL

The Yahoo `MarketData(...)` construction (data/providers.py) now records
`security_identity` from the attributes Yahoo actually returns — `ticker`,
`currency`, `instrumentType`, `exchange` — via the same builder. Yahoo exposes
**no CIK and no share class**, so the record is **TICKER_ONLY** and
`security_identifier` stays **None** (fail closed). Provenance is stored per
attribute (`provider="yahoo"`, ticker/currency/instrument_type/exchange).

Synthetic data (data/providers.py:1065) sets **no** identity (synthetic is not a
verified security) — `security_identifier`/`security_identity` remain `None`.

No hardcoded local mapping is used as provider evidence; nothing claims a fully
verified identity the provider cannot establish.

## 3. SEC share-count evidence (Part C)

The existing `data/share_count_engine.py` already extracts provenance-rich
`ShareFact`s (value/unit/concept/caliber/period/filing_date/form/accession/source/
dimensions) and aggregates `ShareCountData`. T82 adds a **semantic validation
contract** on top (`analysis/share_count_evidence.py`):

- `ShareBasis ∈ {POINT_IN_TIME_OUTSTANDING, WEIGHTED_AVG_BASIC, WEIGHTED_AVG_DILUTED}`;
  `ShareScope ∈ {ISSUER_WIDE, CLASS_SPECIFIC}`.
- `build_share_count_evidence(fact, basis, scope, cik, expected_cik,
  expected_accession, cutoff, expected_unit, availability, class_member)` refuses
  (fails closed, with a named reason) on:
  - `BASIS_MISSING` / `SCOPE_MISSING` (not the enum),
  - `BASIS_MISMATCH` — the fact's caliber must match the requested basis, so
    **weighted-average basic/diluted can never be used as point-in-time
    outstanding** (and vice-versa),
  - `CIK_MISMATCH`, `ACCESSION_MISMATCH`, `AVAILABILITY_AFTER_CUTOFF` /
    `AVAILABILITY_UNPARSEABLE`,
  - `UNIT_MISMATCH` — a raw share count is required; `shares_millions` refused,
  - `VALUE_INVALID` (non-positive),
  - `ISSUER_SCOPE_IS_CLASS` — a dimensioned (class) fact cannot be an issuer-wide
    total; `CLASS_SCOPE_UNSUPPORTED` — an issuer-wide fact cannot be presented as
    a class count; `CLASS_MEMBER_MISMATCH` — wrong class dimension.
- Preserved per accepted metric: concept, CIK, accession, form, period, filing
  date, availability, unit, value, basis, scope, mapping decision, cutoff check.
- Share counts are raw counts → `currency_applicable=False` always.

## 4. Integration boundary (Part D) — NOT WIRED

Nothing new is wired into `/val`, `ValuationPipeline`, `ModelRouter`, production
SEC ingestion, the signer, historical snapshot wiring, or M5. The
`security_identifier` stays `None` for provider data, so the existing
evidence-ingestion branch still fails closed with `SECURITY_IDENTITY_UNVERIFIABLE`.
No new path turns missing identity/share-count evidence into QUALIFIED.

## 5. Adversarial tests (Part E)

- `tests/test_t82_security_identity.py` (13): verified identity; missing → ABSENT;
  CIK-only → ISSUER_ONLY; conflicting ticker/CIK → AMBIGUOUS; same CIK different
  share class are distinct; international suffix preserved; leading zeros not
  coerced; MarketData defaults fail closed; identity excluded from the valuation
  fingerprint; synthetic data carries no verified identity.
- `tests/test_t82_share_count_evidence.py` (12): point-in-time accepted for its
  role; weighted-basic/diluted refused as point-in-time; diluted accepted for its
  own role; class-specific ≠ issuer-wide; issuer-wide not allocated to a class;
  class accepted with matching member; wrong CIK; wrong accession; availability
  after cutoff; unit mismatch; missing basis; non-positive value.

Both files drive the **production builders** (`build_security_identity`,
`build_share_count_evidence`, `ShareFact`), not hand-built expectations. Facts are
fixture-derived (hand-constructed `ShareFact`s), clearly not live SEC evidence.

**Result: 25 passed.**

## 6. Mutation results

| Mutation | Outcome |
|---|---|
| M1 drop identity conflict check | **1 failed** (caught) |
| M2 CIK-only becomes VERIFIED | **1 failed** (caught) |
| M3 drop `BASIS_MISMATCH` | **1 failed** (caught) |
| M4 drop `ISSUER_SCOPE_IS_CLASS` | **1 failed** (caught) |

All restored; hashes verified.

## 7. Full regression (vs T80 baseline)

| Group | T80 | T82 |
|---|---|---|
| Top-level | 3175 / 21 skip | **3200 / 21 skip** (+25 T82) |
| Stress (excl t10) | 165 / 1 skip | **165 / 1 skip** |
| Stress t10 | 18 | **18** |
| Audit | 1673 / 3 skip | **1673 / 3 skip** |

**Total: 5056 passed / 25 skipped / 0 failed** (T80 5031 + 25 T82). No regression;
T80 cache isolation behaviour preserved (T80 tests green).

## 8. Ruff

`ruff check --select E4,E7,E9,F` on all touched files → **All checks passed.**
(`data/providers.py` even drops 1→0 pre-existing findings.)

## 9. Changed files and hashes

| File | sha256 |
|---|---|
| `analysis/security_identity.py` (new) | `8f56f485…` |
| `analysis/share_count_evidence.py` (new) | `ed79847d…` |
| `data/models.py` (identity attrs) | `76e34f05…` |
| `data/providers.py` (identity record) | `2ef70d37…` |
| `tests/test_t82_security_identity.py` (new) | `5c61e04b…` |
| `tests/test_t82_share_count_evidence.py` (new) | `02c7aca0…` |

## 10. Repository integrity

- Branch `agent/t18-a03-m5-phase1a-fix2`; HEAD `fd99f4f` (unchanged; **no commit**).
- T76/T78/T80 file hashes **all unchanged** (verified via `sha256sum -c`).
- No production route/pipeline/router/signer/ingestion/snapshot change; only
  additive identity fields + a provider identity record.
- No `.cache` files used/modified as fixtures; developer cache untouched.

## 11. Remaining limitations

- The provider cannot establish share-class identity (Yahoo), so
  `security_identifier` is `None` and the evidence-ingestion branch remains
  fail-closed. This is intentional — the field is a foundation, not a wiring.
- SEC share-count **fetching** (live) and **composer/bridge** consumption of the
  new contract are out of scope (not wired). The contract validates whatever
  `ShareFact`s are supplied.
- A live-verified identity (ticker + CIK + share class) would require an SEC
  identity source to be wired; not authorized in this task.

## 12. Final status

- **Security identity contract: ACCEPTED** (ticker text alone cannot fabricate a
  verified identity; CIK ≠ share-class; missing/ambiguous → fail closed).
- **Yahoo provider identity support: PARTIAL** (ticker/issuer-level only; no CIK,
  no share class).
- **SEC share-count evidence: ACCEPTED** (semantics cannot be silently mixed;
  provenance + cutoff preserved).
- **Production integration: NOT AUTHORIZED**
- **Production readiness: BLOCKED**
- **Live wiring: NOT AUTHORIZED**
- **M5: PROHIBITED**
