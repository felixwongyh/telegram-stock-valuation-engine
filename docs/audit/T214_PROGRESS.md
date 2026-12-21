# T214 Progress — Isolated XBRL Instance Fact Parser

## Status
**FIXED** (parser primitive only). No production module imported or changed.

## Baseline
Branch `agent/t18-a03-m5-phase1a-fix2`; HEAD `4833eb0fc0cdb38b444ebf89c83c3d1b690e63da`
(parent `e520d739dbaab2939abdf3df073549b1f22f628f`).

## Deliverables
- `data/filing_instance_facts.py` — `parse_consolidated_facts()` + immutable model (`QName`, `Unit`, `Period`, `Dimension`,
  `Context`, `Fact`, `ParseIssue`, `FilingInstanceResult`). Stdlib ElementTree; exact `Decimal`; dimensional facts
  preserved; explicit issues; deterministic duplicate handling.
- `tests/test_filing_instance_facts.py` — 21 synthetic-XML tests.
- Docs: `T214_XBRL_INSTANCE_PARSER.md`, `T214_PROGRESS.md`.

## Contract highlights
- Numeric text is the instance value; `decimals` is metadata only; Inline `scale`/`sign` never applied; nil ≠ zero;
  nonnumeric stays nonnumeric; unparsable numerics refused.
- Units keep numerator/denominator for divide units; measures/dimensions resolved to namespace-qualified `QName`s.
- Strict context/unit resolution; duplicate/missing refs fail closed; conflicting duplicates dropped entirely.

## Results
- T214: 21 passed. Filing/evidence set: 234 passed.
- Full suite: 4216/21 + 183/1 + 1673/3 → **6072 passed / 25 skipped, 0 failed**. Ruff clean.

## Non-goals / limitations
No SEC-origin authentication, no filing-identity proof, no primary-document (iXBRL) verification, no Tier-2 provenance,
no concept→metric mapping, no valuation/SOLVED. Tier-2 is not implemented.

## T215 hardening (amendment)
Parser hardened (see `T215_PARSER_HARDENING.md` / `T215_PROGRESS.md`): scoped QName resolution, strict decimal lexical
validation, strict duplicate equivalence, context/entity/period structural validation, strict `xsi:nil` lexical
validation. Tests: 75 passed in `tests/test_filing_instance_facts.py`; full suite 6126 passed / 25 skipped. Still
parser-only; non-goals unchanged.
