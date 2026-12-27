# T214 — Isolated XBRL Instance Fact Parser (parser-only)

**Verdict: FIXED (parser primitive delivered).** This is a standalone parsing primitive. It does **not** change
production ingestion, qualification, provenance minting, mapping, valuation, or SOLVED behaviour, and it is imported by no
production module.

Baseline: branch `agent/t18-a03-m5-phase1a-fix2`, HEAD `4833eb0fc0cdb38b444ebf89c83c3d1b690e63da`
(parent `e520d739dbaab2939abdf3df073549b1f22f628f`).

---

## Parser API and data contract
`parse_consolidated_facts(xml: bytes | str | None) -> FilingInstanceResult` — never raises; every failure is an explicit
issue. Uses stdlib `xml.etree.ElementTree` (no new dependency).

Immutable result model:
- `QName(namespace, local_name)` — namespace is the URI (`""` if none); `canonical()` gives `{uri}local`.
- `Unit(unit_id, numerator, denominator)` — divide units keep numerator/denominator apart; `is_divide()` / `canonical()`.
- `Period(period_type, instant, start, end, lexical)` — `period_type` is `instant` or `duration`; exact `date`s + raw text.
- `Dimension(kind, axis, member, typed_content)` — `kind` is `explicit` or `typed`; typed members keep serialized inner XML.
- `Context(context_id, entity_scheme, entity_identifier, period, dimensions)` — `is_consolidated` ⇔ no dimensions.
- `Fact(concept, lexical_value, value, numeric, is_nil, unit_ref, unit, context_id, context, decimals)`.
- `ParseIssue(code, detail, concept, context_id)`.
- `FilingInstanceResult(facts, issues)` — `ok` ⇔ no issues; `consolidated_facts()` filters empty-dimension contexts.

All facts (numeric and nonnumeric, dimensional and consolidated) are returned; dimensional facts are preserved as
dimensional and never promoted to consolidated or dropped.

## Numeric semantics
- Values are exact `decimal.Decimal`; the original lexical text is preserved (`lexical_value`).
- `decimals` is kept as raw metadata and is **never** applied as a multiplier or scale.
- Inline XBRL `scale` / `sign` attributes are **not** applied to instance facts.
- No `abs()`, guessed sign, rounding, or magnitude normalization.
- Nil (`xsi:nil`) is preserved as nil (`value=None`), never zero.
- Nonnumeric facts (no `unitRef`) stay nonnumeric (`numeric=False`, `value=None`).
- Empty, non-finite (`NaN`/`Infinity`) or otherwise unparsable numerics are refused with `MALFORMED_NUMERIC_VALUE`.

## Units and contexts
- Units resolved strictly from the instance's `<xbrli:unit>` declarations; divide units keep numerator/denominator;
  measures resolved to namespace-qualified `QName`s.
- Context references resolved strictly; entity scheme + identifier, exact period boundaries and all dimensions preserved.
- Missing context/unit → `MISSING_CONTEXT` / `MISSING_UNIT`; duplicate ids → `DUPLICATE_CONTEXT_ID` / `DUPLICATE_UNIT_ID`,
  and facts referencing them → `AMBIGUOUS_CONTEXT_REFERENCE` / `AMBIGUOUS_UNIT_REFERENCE` (no fabricated fact).
- Unresolved QName prefixes (dimension/member/measure) → `UNRESOLVED_QNAME_PREFIX` (no guessing).

## Duplicate handling (deterministic, fail-closed)
Fact identity = `(concept namespace, concept local, context id, unit ref)`.
- Exact duplicate (same identity, same `value`/`is_nil`) → keep the first occurrence deterministically.
- Conflicting duplicate (same identity, different value) → `CONFLICTING_DUPLICATE_FACT`; **all** facts for that identity are
  dropped (never silently select one).

## Refusal codes
`MALFORMED_XML`, `CONTEXT_WITHOUT_ID`, `DUPLICATE_CONTEXT_ID`, `MISSING_CONTEXT`, `AMBIGUOUS_CONTEXT_REFERENCE`,
`MALFORMED_PERIOD`, `UNIT_WITHOUT_ID`, `DUPLICATE_UNIT_ID`, `MISSING_UNIT`, `AMBIGUOUS_UNIT_REFERENCE`, `EMPTY_UNIT`,
`MALFORMED_DIVIDE_UNIT`, `UNRESOLVED_QNAME_PREFIX`, `MALFORMED_NUMERIC_VALUE`, `CONFLICTING_DUPLICATE_FACT`.

## Test evidence (synthetic XML only, no network)
`tests/test_filing_instance_facts.py` → **21 passed**, covering: valid instant; valid duration; empty-dimension
consolidated; explicit dimension preserved (not promoted); typed dimension; QName namespace collision; simple unit; divide
unit (numerator/denominator); exact large Decimal; `decimals` not a multiplier; negative value; missing context; missing
unit; duplicate context+unit ids; `xsi:nil`; malformed numeric (`abc`/`NaN`); malformed XML; exact vs conflicting
duplicate; Inline `scale`/`sign` not applied; nonnumeric fact not numeric.

## Validation commands / results
- `pytest tests/test_filing_instance_facts.py` → **21 passed**.
- Relevant filing/evidence: `test_filing_evidence`, `test_sec_segment_xbrl`, `test_t100_sec_filing_instance_phase_a`,
  `test_t169_sec_evidence_pilot`, `test_t188_original_filing_only`, `test_t191_financial_statement_filing_eligibility`,
  `test_t47_sec_evidence_ingestion`, `test_t64_sec_evidence_bridge` (+ T214) → **234 passed**.
- Full suite: top-level **4216 / 21**, stress **183 / 1**, audit **1673 / 3** → **6072 passed / 25 skipped, 0 failed**.
- `ruff check --select E4,E7,E9,F` on the two new Python files → **All checks passed**.

## Limitations / explicit non-goals
This parser does **not** authenticate SEC origin, prove filing identity, verify primary-document (Inline XBRL)
correspondence, or establish Tier-2 provenance. It does not interpret Inline XBRL `scale`/`sign` (a separate task), does not
map concepts to metrics, does not assemble PIT cutoffs, and performs no valuation/SOLVED logic. Tier-2 is **not**
implemented; this is only an isolated parsing primitive.

## T215 hardening amendment
The parser was hardened by T215 (see `T215_PARSER_HARDENING.md`): namespace-scoped QName resolution (prefix rebinding +
default namespace via a scoped `iterparse` stack), strict XML Schema `decimal` lexical validation (no exponent /
underscores / NaN / Infinity), strict duplicate-fact equivalence (lexical/value/decimals/nil differences are conflicts),
context/entity/period structural validation (malformed contexts reject their facts), and strict `xsi:nil` boolean lexical
validation (`true/false/1/0` only; invalid lexicals refused, never treated as `false`). Tests: 75 in
`tests/test_filing_instance_facts.py`. Still parser-only; the non-goals above are unchanged.

## T216 lexical validation amendment
Strict XML Schema **date** lexical validation (only `YYYY-MM-DD`; basic ISO `YYYYMMDD`, week dates, malformed separators and impossible calendar dates rejected even where `date.fromisoformat` would accept them; timezone-bearing dates `Z`/`+HH:MM`/`-HH:MM` explicitly refused with `DATE_TIMEZONE_UNSUPPORTED` rather than silently reinterpreted). Strict **QName** lexical validation (at most one colon; non-empty prefix/local; NCName validation; `p:`/`:M`/`a:b:c`/`p:1a`/`p:a b`/`p:a/b` rejected as `MALFORMED_QNAME`; unresolved prefixes still `UNRESOLVED_QNAME_PREFIX`). Applied to `explicitMember` dimension/text, `typedMember` dimension, and unit `measure` values. Invalid values invalidate the context/unit and their facts. See `T216_LEXICAL_VALIDATION.md`. Tests: 106 in `tests/test_filing_instance_facts.py`. Parser-only; non-goals unchanged.
