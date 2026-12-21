# T217 Progress — XML NCName Standard Compliance

## Status
**FIXED** (parser-only). `_is_ncname` conforms to XML 1.0 Fifth Edition NCName productions; no production module touched.

## Baseline
Branch `agent/t18-a03-m5-phase1a-fix2`; HEAD `b26799097d1ffdf5aa369e98e120818b88c25455`
(T216 parent `376c5971331fe6fcbcb716282ca2d5486013f57b`).

## Changes
- `data/filing_instance_facts.py`: replaced `_is_ncname` (which used `str.isalpha()`/`str.isalnum()`) with exact XML 1.0
  Fifth Edition ranges via `_is_name_start_char` / `_is_name_char` (colon excluded), plus explicit surrogate rejection.
  No other parser logic changed; QName behavior, error-code split, and context/unit refusal are unchanged.
- `tests/test_filing_instance_facts.py`: +92 T217 cases (direct `_is_ncname` valid/invalid, Unicode boundary table,
  NameChar-subsequent checks, end-to-end Unicode accept / superscript + combining-mark-at-start reject). 198 total.

## Results
- Parser tests: 198 passed. Filing/evidence set: 411 passed.
- Full suite: 4393/21 + 183/1 + 1673/3 → **6249 passed / 25 skipped, 0 failed**. Ruff clean.

## Non-goals / limitations
Only QName component lexical validation conforms to NCName; not general XML/XBRL validation. Date grammar remains
`YYYY-MM-DD`. No SEC-origin authentication, no filing-identity proof, no primary-document (iXBRL) verification, no Tier-2
provenance, no valuation/SOLVED. Tier-2 is not implemented.
