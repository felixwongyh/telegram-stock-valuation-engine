# T83 — Role B: Independent Review of T82 Security Identity and Share-Count Contract

**Role:** Independent Reviewer (Role B). Read-only. No source/test changes.
**Governing rule:** 宁可少一只 SOLVED，也不能多一只错误的 SOLVED.

---

## 1. Repository integrity

- Branch `agent/t18-a03-m5-phase1a-fix2`; **HEAD `fd99f4f`** (matches expected). T82 uncommitted; T76/T78/T80 preserved.
- **T76/T78 hashes unchanged**: `historical_evidence_snapshot.py` `40fd7df0…`, `evidence_context_builder.py` `b1cdfa67…`, `models/reverse_dcf.py` `12da38e4…`, `final_qualification.py` `62991e6d…`, `test_t78…` `68fefd14…`.
- **T82 footprint**: new `analysis/security_identity.py` `8f56f485…`, `analysis/share_count_evidence.py` `ed79847d…`, `tests/test_t82_security_identity.py` `5c61e04b…`, `tests/test_t82_share_count_evidence.py` `02c7aca0…`; modified `data/models.py` `76e34f05…` (+14), `data/providers.py` `2ef70d37…` (+26). No other production change.
- No unexpected modifications. No commit/push/merge/PR/deploy.

## 2. SecurityIdentity integrity

`analysis/security_identity.py`:
- `VERIFIED` requires **ticker + issuer CIK + share class** (`build_security_identity` only returns VERIFIED when `cik and cls`). ✓
- **CIK-only → `ISSUER_ONLY`** (`CIK_NOT_SHARE_CLASS`); **ticker-only → `TICKER_ONLY`** (`TICKER_NOT_INDEPENDENT_PROOF`). ✓
- Conflicting ticker/CIK → **`AMBIGUOUS`** (`TICKER_CONFLICT`/`CIK_CONFLICT`). ✓
- Empty/invalid ticker → **`ABSENT`** (`TICKER_INVALID`). ✓
- `normalize_ticker` = `str(value or "").strip().upper()` — suffix (`0700.HK`) and leading zeros (`00700`) preserved; **no int coercion**. ✓
- `SecurityIdentity` is a **frozen** dataclass (mutation → `FrozenInstanceError`, verified). ✓

**Adversarial findings (verified by direct probe):**
- **A1 (LOW — defense-in-depth, not reachable in production):** `verified_identifier()` trusts `validation_status` only. A **directly-constructed** `SecurityIdentity(validation_status=VERIFIED, issuer_cik=None, share_class=None)` → `is_verified()==True` → `verified_identifier()` returns `'GOOGL'` (an identifier for an **internally inconsistent** record). `build_security_identity` never produces such a record (VERIFIED needs cik+cls), and **no production consumer calls `verified_identifier` on a caller-built `SecurityIdentity`** — the only production call is the Yahoo provider on a `build_security_identity` result (TICKER_ONLY → `None`). **Minimum fix:** `is_verified()`/`verified_identifier()` must additionally require `issuer_cik and share_class` (re-check internal consistency, not just the status flag). **Required test:** `verified_identifier(SecurityIdentity(VERIFIED, issuer_cik=None, share_class=None)) is None`.
- **A2 (LOW — validated downstream):** `MarketData.security_identifier` is a plain mutable attribute; a caller can set it to an arbitrary string (`'FOO'`, verified). It is **not** a qualification authority: the T74 `_validate_context` compares it to the current target ticker (`SECURITY_IDENTIFIER_MISMATCH`), and T82 never sets it to a non-`None` value (Yahoo is TICKER_ONLY → `None`). **Minimum fix:** make it read-only / derive it from `security_identity` at read time, or document that T74 validates it. No false VERIFIED reachable in production.

`VERIFIED` is **caller-declared** (the `issuer_cik`/`share_class` args). This is acceptable for a narrow foundation: the provider is the only production builder and supplies neither, so production can never mint VERIFIED. A future SEC-backed builder must source CIK/class from SEC facts.

## 3. MarketData fingerprint boundary

- `security_identifier`/`security_identity` are **non-dataclass fields** set in `MarketData.__post_init__` (`data/models.py`), so `valuation_input_identity._object_fields` (which enumerates `dataclasses.fields`, L111) **excludes** them → **zero perturbation** of any existing valuation-input fingerprint (verified by `test_identity_attrs_excluded_from_valuation_input_fingerprint`). ✓
- T82 did **not** alter any existing `MarketData` declared field → existing valuation inputs unchanged. ✓
- The exclusion does not let a changed target ticker retain a prior identity: the current target ticker is independently checked at the qualification boundary (T76 builder `target_ticker=data.ticker`; T78 `evidence_qualification_from_snapshot(..., ticker=data.ticker)`), and T82 sets no non-`None` identity in production. ✓

## 4. Yahoo provider identity

`data/providers.py` records `security_identity` from the fields Yahoo actually returns — `ticker`, `currency`, `instrumentType`, `exchange` — via `build_security_identity(original_ticker=ticker, source="yahoo", provenance={...})`. Yahoo exposes **no CIK and no share class**, so the record is **`TICKER_ONLY`** and `security_identifier` stays **`None`** (fail closed). `instrumentType`/`exchange` are recorded in `provenance` only — **never** treated as a share-class identifier. Synthetic data sets no identity (`None`). **Correct: the provider can establish ticker-level identity only; status PARTIAL.**

## 5. SEC share-count semantic integrity

`analysis/share_count_evidence.py`:
- `ShareBasis ∈ {POINT_IN_TIME_OUTSTANDING, WEIGHTED_AVG_BASIC, WEIGHTED_AVG_DILUTED}`; `ShareScope ∈ {ISSUER_WIDE, CLASS_SPECIFIC}`.
- `build_share_count_evidence` refuses (named reason) on: `BASIS_MISSING`/`SCOPE_MISSING`; `BASIS_MISMATCH` (the fact `caliber` must match the requested basis via `_BASIS_TO_CALIBER`, so weighted-avg basic/diluted can never satisfy point-in-time, and vice-versa); `CIK_MISMATCH`; `ACCESSION_MISMATCH`; `AVAILABILITY_AFTER_CUTOFF`/`AVAILABILITY_UNPARSEABLE`; `UNIT_MISMATCH` (raw share units only — `shares_millions` refused); `VALUE_INVALID` (non-positive); `ISSUER_SCOPE_IS_CLASS`/`CLASS_SCOPE_UNSUPPORTED`/`CLASS_MEMBER_MISMATCH`. ✓
- **Scope/basis substitution blocked:** the caller declares basis/scope, but the fact's `caliber`/`dimensions` must be consistent → an arbitrary basis/scope cannot manufacture an accepted record **from a well-formed fact**. ✓
- **Residual (LOW):** the contract **trusts the caller-supplied `ShareFact`** — it validates semantics but does not verify the fact is **live SEC** (no `source`/provenance-liveness check). A caller could construct a `ShareFact` (caliber/basis/CIK/accession/unit/value all self-consistent) and obtain `qualified=True`. **Not wired into any production route**; `data/share_count_engine.py` is the real extractor. A future consumer must bind the `ShareFact` to the live SEC `source`/accession before trusting `qualified`. **Minimum fix:** carry `source` into `ShareCountEvidence` and reject non-SEC sources (or require the fact originate from `share_count_engine`). Not a false-SOLVED today.

## 6. Adversarial / mutation summary

| Attack | Result |
|---|---|
| Directly construct `SecurityIdentity(VERIFIED, no cik/cls)` | `verified_identifier` → `'GOOGL'` (**A1 LOW**, not production-reachable) |
| Mutate identity after build | `FrozenInstanceError` (blocked) ✓ |
| `build_security_identity` ticker-only | `TICKER_ONLY`, `verified_identifier=None` ✓ |
| Reuse one identity for another ticker | `build` rejects via `conflicting_ticker`→`AMBIGUOUS`; T76 binds ticker ✓ |
| Arbitrary `MarketData.security_identifier` | settable (**A2 LOW**), validated by T74 vs ticker |
| Basic/diluted/point-in-time substitution | `BASIS_MISMATCH` (refused) ✓ |
| Issuer/class scope substitution | `ISSUER_SCOPE_IS_CLASS`/`CLASS_SCOPE_UNSUPPORTED` (refused) ✓ |
| Wrong CIK / accession / cutoff / unit / non-positive | refused with named reasons ✓ |
| Missing concept provenance (`basis`) | `BASIS_MISSING` (refused) ✓ |

**Do the 25 tests protect the production-facing contracts?** They cover levels, conflicts, ticker fidelity, MarketData integration, and the share basis/scope/CIK/accession/cutoff/unit/value refusals — i.e. the **`build_*` builders and their semantics**. They do **not** cover the `verified_identifier` direct-construction inconsistency (A1) nor the `ShareFact` liveness trust (§5 residual). Recommend adding those two tests.

## 7. Regression

| Group | Result |
|---|---|
| T82 focused (25) | 25 passed |
| Targeted T82+T76+T78+T80+T72+T70+T64+T59+T55 | 206 passed |
| Top-level `[a-m]` | 772 passed / 19 skipped |
| Top-level `[n-z]` | 2428 passed / 2 skipped |
| Stress | 183 passed / 1 skipped |
| Audit | 1673 passed / 3 skipped |
| **Total** | **5056 passed / 25 skipped / 0 failed** |

Matches the T80 baseline (5056 / 25 / 0) — **T82 introduced 0 regressions**. Ruff on the six T82 files: **clean** (0 findings).

## 8. Production boundary

Confirmed: no SEC production fetch added; no production composer/bridge consumption added; no `/val`, pipeline, router, or M5 wiring; no production signer; no guessed Yahoo share-class mapping. The only production touch is the Yahoo provider populating a **TICKER_ONLY** `security_identity` (identifier stays `None`) — a data-layer record, not a qualification consumer. `analysis/share_count_evidence.py` is imported only by tests.

## 9. Verdict

**ACCEPT WITH REQUIRED AMENDMENTS.**

- **R1 (LOW, required):** `is_verified()`/`verified_identifier()` must re-check internal consistency (`issuer_cik and share_class`), so a directly-constructed inconsistent `VERIFIED` record yields `None`. Add the direct-construction test.
- **R2 (LOW, required):** make `MarketData.security_identifier` non-forgeable (derive at read time / read-only), or explicitly document that it is not a qualification authority and is validated by the T74 ticker gate. 
- **R3 (LOW, recommended):** carry `source` into `ShareCountEvidence` and refuse non-SEC sources so a fixture-derived `ShareFact` cannot be represented as live SEC evidence.

No false-SOLVED path exists in the current (unwired) production route; all gaps are defense-in-depth for the **future** wiring.

## 10. Status lines

- **SecurityIdentity integrity:** sound for `build_security_identity`; A1 (direct-construction trust) = LOW amendment.
- **MarketData identity integrity:** non-field, fingerprint-excluded, fail-closed; A2 (mutable attr) = LOW amendment.
- **Yahoo identity support:** PARTIAL / TICKER_ONLY (correct; no CIK/class from Yahoo).
- **Share-count semantic integrity:** basis/scope/CIK/accession/cutoff/unit/value enforced; residual = trusts caller `ShareFact` (R3).
- **SEC provenance boundary:** intact (not wired; no signer; no guessed mapping).
- **T82 implementation acceptance:** ACCEPT WITH REQUIRED AMENDMENTS (R1–R3, all LOW).
- **Production readiness: BLOCKED.** Live wiring: NOT AUTHORIZED. M5: PROHIBITED.

No source or test changes were made by Role B; nothing committed.

**Report SHA256:** `c11ba47f1612e064955ebd1ea02385a6b8fcf16a43b744abb5f3ecfb8a79f167`
