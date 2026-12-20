# T116 — Role B Independent Audit: T115 D1 ShareFact Evidence Bridge

**Role:** Independent Reviewer (Role B). Read-only. No production/test files changed.
**Governing rule:** 宁可少一只 SOLVED，也不能多一只错误的 SOLVED.

---

## 1. Repository integrity

- Branch `agent/t18-a03-m5-phase1a-fix2`; **HEAD `fd99f4f`**.
- T115 hashes **match**: bridge `06bf8b71…`, `share_count_evidence` `b69e123e…`, T115 test `d06bc51a…`.
- Protected baseline **intact**: `share_fact_producer` `cc834614…`, `share_observation_composer` `4d6d5919…`, `filing_share_extractor` `eb474a27…`, `share_count_engine` `ed19a68a…`, `sec_evidence_ingestion` `c20f994c…`, `evidence_context_builder` `b1cdfa67…`, `telegram_bot` `e4403721…`. Only authorized change: `share_count_evidence.py` `994cd1e6…→b69e123e…` (additive D1 branch). No destructive git; no commit/push/merge/PR/deploy.

## 2. Scope / files inspected
`analysis/share_evidence_bridge.py` (190 lines), the additive D1 branch in `analysis/share_count_evidence.py` (`_BASIS_TO_CALIBER`, `_trusted_provenance`, `build_share_count_evidence`), `tests/test_t115_share_evidence_bridge.py` (27 tests), and the upstream Phase C / T93 trust code.

## 3. Trust-boundary analysis

### A — Phase C origin authenticity (SOUND)
`bridge_share_fact(...)` first calls `trusted_share_provenance(phase_c_fact, cik, accession, payload_sha256, form, period, instance_url, availability)`; failure → **ValueError (fail closed)**. Probe: a fabricated Phase C fact (no genuine provenance) → **ValueError**. A genuine `ComposedShareProvenance` has `marker` defaulting to `None` and only `_mint_composed_share_provenance` sets the sentinel, so a caller-constructed provenance cannot pass. The bridge never consults a caller-supplied `SecIngestionResult`.

### B — BridgedShareFactProvenance (SOUND)
- `marker: Optional[object] = None` (L68); only `_mint_bridged_provenance` supplies `_BRIDGED_MARKER` (L137). `__reduce__` raises (non-serialisable).
- `verify` (L73-126): checks `marker is _BRIDGED_MARKER`; `_dimensions_trust_ok(fact)`; `isinstance(pc, ComposedShareProvenance)`; **re-runs the full Phase C `pc.verify(fact, …)`** (recomputes both Phase C digests against the live fact); binds caller `cik`/`availability` to `pc`; re-derives the T93 `_fact_digest(fact, basis, scope, cik, availability=pc.availability, target_ticker, target_share_class)` and compares via `hmac.compare_digest`. Stored-only digests are never trusted (both are recomputed). Probe: direct `BridgedShareFactProvenance(phase_c=None, fact_digest='x')` → marker `None` → `verify` False.

### C — Evidence qualification (NOT bypassed)
`bridge_share_fact` returns a `ShareFact` with a bridged provenance — **no `qualified` field**. `build_share_count_evidence(...)` (signature has **no** `qualified` parameter) sets `qualified=True` only after every semantic check (basis/scope/CIK/accession/cutoff/unit/value/caliber/dimensions) **and** `_trusted_provenance(fact, …)` (L610). The bridge establishes A+B; the existing gate establishes C. A fabricated fact → `build_share_count_evidence` → `UNTRUSTED_PROVENANCE` refuse. The bridge does not manufacture qualification and does not bypass the gate.

## 4. T93 / T66 isolation (SOUND)
- `_trusted_provenance`: `if not _dimensions_trust_ok(fact): return False`; the `ShareFactProvenance` branch (L482-486) is **unchanged**; the `BridgedShareFactProvenance` branch is explicit (L487-495); **unknown types → `return False`** (fail closed). A fake T66 provenance cannot become trusted via the new branch.
- `_BASIS_TO_CALIBER` maps the T93 short calibers **and** the Phase C calibers, keeping period-end (`period_end`, `period_end_dei`, `period_end_common`, `period_end_issued`) distinct from weighted (`weighted_basic`/`weighted_avg_basic`, `weighted_diluted`/`weighted_avg_diluted`); no fallback — an unmapped caliber is rejected by `if caliber not in _BASIS_TO_CALIBER[basis]`.

## 5. Dimensions / units / share semantics (SOUND)
The bridge re-runs the Phase C verify (dimensions/metric/caliber/scope bound in the Phase C fact+observation digests) and `build_share_count_evidence` re-validates caliber↔basis, scope↔dimensions (`parse_dimensions` kind-aware: empty structured/legacy ≠ class dimension), unit ∈ raw share units, value > 0, CIK/accession/cutoff. A class-specific observation cannot become an issuer-wide count (scope mismatch refused); period-end cannot satisfy a weighted basis; basic ≠ diluted.

## 6. Adversarial test findings
27 tests: positive (`_bridged` → `build_share_count_evidence` → `qualified is True`); negatives for fabricated fact, direct construction of both provenance types (marker cleared / fake), transplant, wrong cik/accession/payload/form/availability/metric/caliber/dimensions/share class/value/unit, legacy/fake T66, wrong target class. Quality is genuine (they assert refusal/`qualified is False`, not just "no crash").

## 7. Independent mutation results (reversible; restored `06bf8b71`)
| Mutation | Result |
|---|---|
| M1 skip read-side `pc.verify` in `BridgedShareFactProvenance.verify` | **27 passed — NOT caught** |
| M2 marker default → sentinel | 1 failed (caught) |
| M3 skip T93 digest compare (`return True`) | 1 failed (caught) |
| M4 skip bridge `_dimensions_trust_ok` | **27 passed — NOT caught** |

- M4 is **non-exploitable**: `_trusted_provenance` independently calls `_dimensions_trust_ok(fact)` before the bridge branch, so the bridge's own check is defense-in-depth (redundant).
- M1 is a **test-coverage gap**, not a code defect: the actual code **does** call `pc.verify` (L96), so the read-side re-verifies the full Phase C chain. The T115 suite does not exercise a tampered/substituted `phase_c` against the read-side `verify`, so this line is uncovered.
- The T115 "12/12 mutations caught" claim was **not fully reproduced**: M1 and M4 survive my representative mutations. Deeper mutations not replayed → NOT INDEPENDENTLY VERIFIED beyond the above.

## 8. Production integration (ABSENT — correct for D1)
No non-test caller of `bridge_share_fact` / `BridgedShareFactProvenance` except `share_count_evidence._trusted_provenance`'s lazy `isinstance` branch. No `ingest_share_facts` / `ShareCountEngine` / evidence-context / qualification-builder / router / Telegram consumer of a bridged fact. No SOLVED path is reachable through D1.

## 9. Tests / Ruff (reconciled)
- Focused T115+T112+T110+T108: **79 passed** (T115 27 + 52).
- Full suite: `[a-m]` 772/19 skip; `[n-z]` 2746/2 skip (=3518 top-level, +27 vs T113); stress 183/1 skip; audit 1673/3 skip → **5374 passed / 25 skipped / 0 failed** (matches the claimed aggregate).
- Ruff `E4,E7,E9,F` clean on the three T115 files.

## 10. Defects / gaps
- No material code defect: all A/B/C trust-boundary checks pass in the actual code; T93/T66 isolated; qualification not bypassed; no false-trust or false-SOLVED path.
- **Bounded gap G1 (test coverage):** no test asserts the read-side `BridgedShareFactProvenance.verify` re-runs `pc.verify` (M1 survives). Add a test that a substituted/tampered `phase_c` (e.g. `replace(bridged, phase_c=<provenance of a different accession>)`) fails `_trusted_provenance`/`verify`.
- **Bounded gap G2 (redundant check):** the bridge's `_dimensions_trust_ok` duplicates `_trusted_provenance`'s; M4 survives but is non-exploitable. No action strictly required.

## 11. Formal verdict

**ACCEPT WITH REQUIRED AMENDMENTS.**

The D1 implementation is correct and preserves the trust boundaries (A: Phase C origin; B: Evidence-layer provenance; C: existing qualification gate), with T93/T66 isolation intact and no production wiring. The only gaps are bounded test-coverage issues (G1; G2 redundant), with no false-trust or false-SOLVED path in the actual code. Required amendment: **G1** (add the tampered-`phase_c` read-side test). G2 is optional.

## 12. Next-step restrictions
This ACCEPT-WITH-AMENDMENTS does **not** authorize production readiness or any integration.
- D1 is only independently accepted (pending G1).
- D2–D6: **NOT AUTHORIZED.**
- Qualification Builder / Router / Telegram integration: **NOT AUTHORIZED.**
- Production SOLVED wiring: **NOT AUTHORIZED.**
- M5: **PROHIBITED.**
- Production readiness: **BLOCKED.**

No production source or tests were modified; nothing committed. Await separate authorization.

**Report SHA256:** `6c091db63908e0907037b87677fd8ac02b73553552ca1f6a7f0fc53e5ab426f3`
