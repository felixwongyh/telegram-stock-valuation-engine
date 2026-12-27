# T215 Progress — XBRL Instance Parser Hardening

## Status
**FIXED** (parser-only). Five T214 review gaps closed; no production module touched.

## Baseline
Branch `agent/t18-a03-m5-phase1a-fix2`; HEAD `d850c3a0f16495cf4d8cc92f841c09fcda7b877e`
(T214 parent `4833eb0fc0cdb38b444ebf89c83c3d1b690e63da`).

## Changes
- `data/filing_instance_facts.py`:
  1. `_scan` + `scope_by_id` — scoped namespace frames (prefix rebinding + default ns); `_resolve_qname` uses per-element
     scope; unresolved prefix → `UNRESOLVED_QNAME_PREFIX` + invalid context.
  2. `_DECIMAL_RE` strict `xs:decimal` lexical validation in `_parse_decimal` (rejects exponent/underscore/NaN/INF/etc.).
  3. `_fact_signature` + `_resolve_duplicates` — conservative equivalence (lexical/value/decimals/nil); any difference →
     `CONFLICTING_DUPLICATE_FACT`, drop all.
  4. `_build_context`/`_parse_period` structural validation + `invalid_ctx` → `INVALID_CONTEXT_REFERENCE` for facts;
     new codes `CONTEXT_MISSING_ENTITY`/`CONTEXT_MISSING_IDENTIFIER`/`CONTEXT_INVALID_IDENTIFIER`/`CONTEXT_MISSING_PERIOD`.
  5. `_parse_nil` strict `xsi:nil` lexical (`true/1/false/0`); invalid → `INVALID_XSI_NIL`, fact refused.
- `tests/test_filing_instance_facts.py`: +54 T215 tests (75 total).

## Results
- T214/T215: 75 passed. Filing/evidence set: 288 passed.
- Full suite: 4270/21 + 183/1 + 1673/3 → **6126 passed / 25 skipped, 0 failed**. Ruff clean.

## Non-goals / limitations
No SEC-origin authentication, no filing-identity proof, no primary-document (iXBRL) verification, no Tier-2 provenance,
no concept→metric mapping, no valuation/SOLVED. Tier-2 is not implemented.

## T216 amendment
Strict XSD `date` lexical validation (`YYYY-MM-DD`; timezone-bearing dates refused with `DATE_TIMEZONE_UNSUPPORTED`) and
strict QName lexical validation (`MALFORMED_QNAME` for `p:`/`:M`/`a:b:c`/invalid NCName; `UNRESOLVED_QNAME_PREFIX`
preserved). See `T216_LEXICAL_VALIDATION.md` / `T216_PROGRESS.md`. Tests: 106 total.
