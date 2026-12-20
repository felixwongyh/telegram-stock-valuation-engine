# T134 — Unified Valuation PIT Gate (implementation)

Role A. Isolated, fail-closed, reusable; **no** production wiring. Rule: **宁可少一只
SOLVED，也不能多一只错误的 SOLVED.**

## Integrity

- Branch `agent/t18-a03-m5-phase1a-fix2`; HEAD `fd99f4f` (unchanged).
- Protected hashes verified: D4 verifier `57638118`, D4 test `5c87c45f`, D3 `0ffa3ab3`,
  D2 `d95c0d8f`, D1 `06bf8b71`, Phase C `cc834614`, builder `b1cdfa67`,
  `valuation_qualification.py` `598730d4`, telegram `e4403721` — all unchanged.
- **Discrepancy noted:** the task lists `analysis/final_qualification.py` = `598730d4`, but
  `598730d4` is actually `analysis/valuation_qualification.py` (clean, matches). `final_qualification.py`
  is `62991e6d` and shows `M` — a **pre-existing** T76/T78 security-identity change (not made by
  T134; preserved per standing instructions). No unexpected drift introduced by T134.

## Changed files (only the two authorized new files)

- `analysis/valuation_pit_gate.py` — new (`003eb0d4`).
- `tests/test_t134_unified_valuation_pit_gate.py` — new (`8a28655d`).
- No existing production module or test modified; no CHANGELOG; no production caller.

## API and result schema

`check_valuation_pit_availability(required_inputs, cutoff, *, expected_inputs=None) -> PitAvailabilityResult`
- `required_inputs`: `Mapping[str, datetime]` (name → original tz-aware availability) **or** a
  sequence of `(name, timestamp)` pairs (duplicates refused). No implicit timestamps; no
  defaults; no inferred availability.
- `cutoff`: explicit tz-aware `datetime`.
- `expected_inputs` (optional): the required names, so omission/extra inputs are refused
  (distinguishes *key absent* from *key present + timestamp missing*).
- `PitAvailabilityResult(ok, effective_availability, cutoff, reasons)`.
  - Success: `ok=True`, `effective_availability == max(all input timestamps)`,
    `cutoff >= effective` (inclusive).
  - Refusal: `ok=False`, `effective_availability` present only when safely computable
    (valid inputs), machine-readable `reasons`.

## D4 helper reuse

Reuses the accepted D4 helpers `combined_effective_availability` / `is_combined_available`
(`from analysis.share_mapping_verifier import ...`). The gate depends on D4; **D4 does not import
the gate** (verified). No second copy of the time logic.

## Behavior

- Maximum availability: share 00:00 + revenue 04:00 + FCF 03:00 → effective **04:00**.
- Inclusive cutoff: 03:59 refused; 04:00 accepted; after 04:00 accepted.
- Original timestamps/objects never mutated; the share 00:00 is never rewritten to 04:00;
  effective availability is a separate derived value.
- Refusal reasons: `NO_REQUIRED_INPUTS`, `REQUIRED_INPUTS_INVALID`, `INPUT_NAME_INVALID`,
  `DUPLICATE_INPUT:<name>`, `MISSING_REQUIRED_INPUT:<name>`, `UNEXPECTED_INPUT:<name>`,
  `CUTOFF_MISSING`, `CUTOFF_NAIVE`, `AVAILABILITY_MISSING:<name>`,
  `AVAILABILITY_INVALID_TYPE:<name>`, `AVAILABILITY_NAIVE:<name>`,
  `AVAILABILITY_UNCOMPUTABLE`, `CUTOFF_BEFORE_EFFECTIVE_AVAILABILITY`.

## Provenance boundary (explicit)

Timestamp-availability gate only — **not** a provenance authenticator. It does not verify SEC
filing authenticity, Evidence provenance, CIK/accession identity, currency, share basis, or
Revenue/FCF semantics. Callers must supply timestamps from already-validated Evidence; a caller
timestamp is not proof of authenticated Evidence. No provenance minted; no Evidence qualified.

## Tests

- T134: **25 passed** (max availability, inclusive cutoff, same-instant different-tz consistency,
  preservation, completeness incl. missing-key/duplicate/unexpected/empty, timestamp validity
  incl. None/naive/invalid-type, naive/missing cutoff, mixed naive+aware, mutation checks).
- Mutation (load-bearing, restored by `monkeypatch`): max→min, any-input→all-input,
  inclusive→exclusive each change the observed result (tests fail under the mutation). The
  naive-as-UTC mutation is intentionally omitted — the gate has defense-in-depth (two independent
  naive checks), so a single patch does not bypass it; the positive naive test covers the behavior.
- Regression: T134+D4+D3+D2+D1+Phase C+T93+T66 **221 passed**; qualification **174 passed**
  (no behavior change).
- Full suite (partitioned): top-level **3631 / 21**, stress **183 / 1** (165 + 18),
  audit **1673 / 3** → **5487 passed / 25 skipped / 0 failed**.
- Ruff `E4,E7,E9,F`: **All checks passed** (both files).

## Remaining limitations

- Not wired into Qualification / Router / Telegram / Dashboard; production PIT integration **not**
  implemented (by design). Reusing it later requires a separate, authorized wiring task that feeds
  timestamps from validated Evidence.
- Revenue/FCF production Evidence remains **ABSENT** (unchanged by T134).

## Final status

- **T134 implementation: COMPLETE**
- D4 helper reuse: **PASS**
- Maximum required-input availability: **PASS**
- Inclusive cutoff policy: **PASS**
- Missing-input refusal: **PASS**
- Naive/invalid timestamp refusal: **PASS**
- Original timestamp preservation: **PASS**
- No provenance claims: **PASS**
- Production PIT integration: **NOT IMPLEMENTED**
- Qualification wiring: **NOT AUTHORIZED**
- Router/Telegram/Dashboard wiring: **NOT AUTHORIZED**
- Production SOLVED: **NOT AUTHORIZED**
- Revenue/FCF production Evidence: **ABSENT**
- M5: **PROHIBITED**

Next: **Role B independent audit** of the T134 PIT gate.
