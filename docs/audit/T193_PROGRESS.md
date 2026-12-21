# T193 Progress — Same-Accession Filing Form Consistency

## Status
**COMPLETE — FIXED — SAME-ACCESSION FORM CONSISTENCY ENFORCED.** Committed to `agent/t18-a03-m5-phase1a-fix2`.

## Baseline
Branch `agent/t18-a03-m5-phase1a-fix2`; parent HEAD `e38fafcfaa460dac67645a043d16b1cfc7760fa2`; protected hashes
unchanged.

## Implementation
- `analysis/metric_reconciliation.py`:
  - New status `FILING_FORM_INCONSISTENT`.
  - `select_balance_sheet_snapshot`: after T183/T185/T188/T191, require
    `len({o.form.strip().upper() for o in retained}) == 1`; more than one distinct normalized form refuses the entire
    snapshot (`candidates` preserved; `observations == ()`, `accession is None`).

## Refusal semantics
`FILING_FORM_INCONSISTENT` with `detail=...<n> distinct forms [<sorted>]...`. Case/whitespace normalized; equivalent
forms accepted; no preferred-form pick; no merge/backfill; no amendment supersession; annual selection untouched;
T191 allowlist and `classify_form` unchanged.

## Tests
- New `tests/test_t193_same_accession_form_consistency.py`: 18 passed.
- T183/T185/T188/T191 regressions: 108 passed.
- Focused regression: 357 passed.
- Full suite: top-level 4052/21, stress 183/1, audit 1673/3 → **5908 passed / 25 skipped**.
- Ruff E4,E7,E9,F on changed files: All checks passed.

## Qualification safety
No `balance_sheet:` producer introduced; no synthetic production evidence; no attestation change; no new
SOLVED/QUALIFIED path. Missing producer remains `UNQUALIFIED`/`UNAVAILABLE_NO_EVIDENCE`.

## False-SOLVED
Mixed distinct eligible forms under one accession (10-K + 10-Q) now refuse the whole snapshot; other gates
(T183/T185/T188/T191) preserved and ordered.

## Repo
Only T193-authorized files staged; pre-existing untracked T161–T192 docs preserved. No merge/PR/deploy/signing.
