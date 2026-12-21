# T216 Progress — Lexical Validation (date + QName)

## Status
**FIXED** (parser-only). Two input-validation gaps closed; no production module touched.

## Baseline
Branch `agent/t18-a03-m5-phase1a-fix2`; HEAD `376c5971331fe6fcbcb716282ca2d5486013f57b`
(T215 parent `d850c3a0f16495cf4d8cc92f841c09fcda7b877e`).

## Changes
- `data/filing_instance_facts.py`:
  1. `_XSD_DATE_RE` / `_XSD_DATE_TZ_RE` + strict `_to_date` — only `YYYY-MM-DD`; basic ISO / week dates / wrong
     separators / impossible calendar dates → `MALFORMED_PERIOD`; timezone-bearing dates → `DATE_TIMEZONE_UNSUPPORTED`.
  2. `_is_ncname` + tuple-returning `_resolve_qname` — at most one colon, NCName-validated prefix/local; malformed →
     `MALFORMED_QNAME`, unresolved prefix → `UNRESOLVED_QNAME_PREFIX`; default-namespace + rebinding preserved.
  3. Callers updated (`explicitMember` dimension/text, `typedMember` dimension, unit `measure`) to propagate the specific
     error code; malformed values invalidate the context/unit and their facts.
- `tests/test_filing_instance_facts.py`: +31 T216 tests (106 total).

## Results
- Parser tests: 106 passed. Filing/evidence set: 319 passed.
- Full suite: 4301/21 + 183/1 + 1673/3 → **6157 passed / 25 skipped, 0 failed**. Ruff clean.

## Non-goals / limitations
No SEC-origin authentication, no filing-identity proof, no primary-document (iXBRL) verification, no Tier-2 provenance,
no concept→metric mapping, no valuation/SOLVED. Tier-2 is not implemented.

## T217 amendment
`_is_ncname` now uses the exact XML 1.0 Fifth Edition `NameStartChar`/`NameChar` ranges (colon excluded) instead of
`str.isalpha()`/`str.isalnum()`. See `T217_NCNAME_STANDARD_COMPLIANCE.md` / `T217_PROGRESS.md`. Tests: 198 total; full
suite 6249 passed / 25 skipped.
