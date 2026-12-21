# T84 — Role A: Minimal T82 Amendments (R1–R3)

Narrow hardening of the T82 identity/share-count foundation. **No production route
wired.** Baseline `agent/t18-a03-m5-phase1a-fix2` @ `fd99f4f`; T76/T78/T80/T82
preserved. No commit/push/merge/PR/deploy.

Governing rule: **宁可少一只 SOLVED，也不能多一只错误的 SOLVED.** Uncertain identity
or evidence provenance fails closed.

## R1 — Harden `SecurityIdentity.verified_identifier()` — PASS

`analysis/security_identity.py::verified_identifier` no longer trusts
`validation_status` alone. It independently re-validates and returns `None` unless
**all** hold:
- `validation_status == VERIFIED`;
- `normalized_ticker` is non-empty, ticker-shaped, and already normalized;
- `original_ticker` normalizes to `normalized_ticker` (internal consistency);
- `issuer_cik` is present and all digits;
- `share_class` is present and non-blank;
- the input is a real `SecurityIdentity` (not a dict/label).

A directly constructed `SecurityIdentity(VERIFIED, ticker="GOOGL", issuer_cik=None,
share_class=None)` now returns `None`. `SecurityIdentity` is `frozen=True`, so
in-place mutation raises `FrozenInstanceError`.

Tests (`TestR1VerifiedIdentifier`, 9): missing CIK; missing share class; invalid
CIK; blank share class; inconsistent ticker; non-VERIFIED status with full fields;
valid builder VERIFIED still returns its identifier; frozen mutation rejected;
non-`SecurityIdentity` input → `None`.

## R2 — `MarketData.security_identifier` is not an identity authority — PASS

**Read-only-property route rejected.** Converting `security_identifier` to a
derived read-only property broke **314** tests: the T72 evidence-ingestion contract
assigns `market.security_identifier` (e.g. `tests/audit/test_t18_a04…`,
`tests/test_t78…`). That is an unnecessary compatibility break, which R2 explicitly
permits avoiding by retaining the representation **with proven tests**.

Retained representation (behaviour identical to T82; comment-only edit):
`security_identifier` and `security_identity` are plain (non-dataclass-field)
attributes, excluded from `valuation_input_identity._object_fields`. The boundary is
proven, not assumed:

- **Assignment cannot mint a VERIFIED identity:** assigning `security_identifier`
  never touches `security_identity`; `verified_identifier(security_identity)`
  stays `None`.
- **Mismatch fails the qualification boundary:** `_security_identity_issue`
  (T74/T76/T78 gate) returns `SECURITY_IDENTIFIER_MISMATCH` for a ticker that
  disagrees with the target, and `SECURITY_IDENTITY_UNVERIFIABLE` for a non-ticker
  string (e.g. a FIGI).
- **Changing it cannot upgrade `final_status`:** a wrong identifier is rejected by
  the gate; a matching one only satisfies the identity check (other gates remain).
- **Fingerprint exclusion:** `security_identifier`/`security_identity` are absent
  from `_object_fields(MarketData())`.

This is honestly a **mutable field**; it is not claimed to be intrinsically
non-forgeable. Its safety rests on (a) separation from the VERIFIED record and
(b) the qualification gate that validates it against the target ticker.

Tests (`TestR2MarketDataIdentity`, 5): assignment does not create a VERIFIED
identity; mismatched ticker rejected; non-ticker identifier unverifiable; the
verified record is separate from the identifier field; fingerprint exclusion.

## R3 — Bind `ShareFact` to trustworthy SEC provenance — PASS (fail closed)

The T82 builder trusted a caller-supplied `ShareFact`, so a fixture/manual fact
could yield `qualified=True`. Fix:

- `data/share_count_engine.py`: `ShareFact` gains
  `provenance: Optional[Any] = field(default=None, compare=False, repr=False)` —
  excluded from equality and from `as_dict()` (so serialising/copying drops it).
- `analysis/share_count_evidence.py::_trusted_provenance` reuses the existing
  **T66** capability (`_EvidenceProvenance` + `verify_production_provenance`) — no
  new cryptographic system. A plain `source="SEC"` string or a caller-selected
  enum is not provenance.
- `build_share_count_evidence` runs all semantic checks first (basis/caliber,
  scope, CIK, accession, cutoff, unit, value), then requires trusted provenance.
  `ShareFact` is **not** produced by the controlled ingestion path and has no
  `composition`/`payload_sha256`, so `_trusted_provenance` returns `False` for every
  caller-supplied fact → `qualified=False`, reason `UNTRUSTED_PROVENANCE`.

Because the ingestion capability cannot be safely bound to `ShareFact` without
production wiring, the builder **fails closed** — it never returns `qualified=True`
for a caller-supplied fact. The three T82 "accept" tests were updated accordingly:
semantics are still verified (basis/scope/value populated) but `qualified is False`
with `UNTRUSTED_PROVENANCE`.

Tests (`TestR3ProvenanceBinding`, 8): manual `source="SEC"` rejected;
fixture-derived rejected; string/enum provenance cannot mint trust; a forged
`_EvidenceProvenance` still fails (no composition); replacing provenance after
construction rejected; frozen in-place mutation rejected; serialise round-trip drops
authority; semantic rejections still precede the provenance gate.

**Limitation (honest):** trusted *live* SEC provenance cannot be established
without production integration; the builder therefore refuses every
caller-supplied fact. The `qualified=True` branch is only reachable once the
ingestion path mints a genuine `_EvidenceProvenance` bound to the fact — not done
here.

## Tests and mutation

- T82 (25) + T84 (22) = **47 passed**.
- Mutation 4/4 caught (restored, hashes verified):
  - M1 drop CIK check → `test_direct_verified_missing_cik_is_rejected` fails.
  - M2 drop share-class check → `…missing_share_class…` fails.
  - M3 drop `_trusted_provenance` gate → `…manual_fact_claiming_sec_source…` fails.
  - M4 drop VERIFIED status gate → `…non_verified_status_with_full_fields…` fails.

## Regression (vs T82 baseline 5056)

| Group | T82 | T84 |
|---|---|---|
| Top-level | 3200 / 21 skip | **3222 / 21 skip** (+22) |
| Stress (excl t10) | 165 / 1 | **165 / 1** |
| Stress t10 | 18 | **18** |
| Audit | 1673 / 3 | **1673 / 3** |

**Total: 5078 passed / 25 skipped / 0 failed** (5056 + 22 T84). No regression.

## Ruff

`ruff check --select E4,E7,E9,F` on all touched files → **All checks passed.**

## Changed files and SHA256

| File | sha256 |
|---|---|
| `analysis/security_identity.py` | `c7e0e5b6…` |
| `analysis/share_count_evidence.py` | `ead57f12…` |
| `data/models.py` | `b6ccc3c9…` |
| `data/providers.py` | `19730368…` |
| `data/share_count_engine.py` | `f205029a…` |
| `tests/test_t82_share_count_evidence.py` | `1e2151dd…` |
| `tests/test_t84_amendments.py` (new) | `0e27979e…` |

## Integrity

- Branch `agent/t18-a03-m5-phase1a-fix2`; HEAD `fd99f4f` (unchanged; **no commit**).
- T76/T78/T80 file hashes **all unchanged** (`sha256sum -c` OK).
- `security_identity`/`share_count_evidence` are **not** imported by
  `models/`, `telegram_bot/`, or `reporting/` — no `/val`, pipeline, router,
  ingestion, signer, report, dashboard, or M5 wiring.
- No `.cache` files used/modified as fixtures; developer cache untouched.

## Final status

- **R1 identity validation: PASS**
- **R2 MarketData identity mutability: PASS** (retained representation + proven
  boundary; read-only route rejected as an unnecessary 314-test compatibility break)
- **R3 SEC provenance binding: PASS** (reuses T66; fail closed for all
  caller-supplied facts)
- **Production SEC integration: NOT AUTHORIZED**
- **Live qualification wiring: NOT AUTHORIZED**
- **Production readiness: BLOCKED**
- **M5: PROHIBITED**
