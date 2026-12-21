# T216 — Lexical Validation Amendment (date + QName; parser-only)

**Verdict: FIXED.** Two remaining input-validation gaps in the isolated T214/T215 parser are closed. Parser-only: no SEC
ingestion, SEC client, provenance, bridge, signer, qualification, valuation or SOLVED module changed; no new callers.

Baseline: branch `agent/t18-a03-m5-phase1a-fix2`, HEAD `376c5971331fe6fcbcb716282ca2d5486013f57b`
(parent `d850c3a0f16495cf4d8cc92f841c09fcda7b877e`).

This parser does **not** authenticate SEC origin, prove filing identity, verify primary-document correspondence, or
establish Tier-2 provenance. Tier-2 is **not** implemented.

---

## 1 — XML Schema date lexical validation
`_to_date()` now validates the lexical form before conversion instead of relying on `date.fromisoformat()`.

**Supported grammar:** `YYYY-MM-DD` only (`^\d{4}-\d{2}-\d{2}$`).

Rejected (even where Python accepts them):
- basic ISO `20230930`;
- week dates `2023-W01-1`;
- impossible calendar dates (`2023-02-30`, `2023-13-01`, …) via `date.fromisoformat`;
- wrong separators (`2023/09/30`), single-digit fields (`2023-9-30`), missing parts (`2023-09`), 2-digit year, datetimes
  (`2023-09-30T00:00:00`), empty / non-date strings.

**Timezone policy:** timezone-bearing XSD dates (`2023-09-30Z`, `2023-09-30+05:00`, `2023-09-30-08:00`) cannot be
represented by the immutable `Period` model and are **explicitly refused** with `DATE_TIMEZONE_UNSUPPORTED` — never
silently reinterpreted or stripped. No date/period is inferred.

Invalid dates make the period invalid → the context is marked invalid → every fact referencing it yields
`INVALID_CONTEXT_REFERENCE` and is not returned (fail closed).

Tests: `test_valid_xsd_date_preserved_exactly`, `test_invalid_xsd_date_lexicals_rejected` (11 forms),
`test_invalid_duration_date_rejected`, `test_timezone_bearing_date_explicitly_refused` (3 forms).

## 2 — QName lexical validation
`_resolve_qname()` now validates the full QName lexical form before resolving (returns `(QName, None)` or
`(None, code)`).

Rules:
- at most one colon;
- prefixed: non-empty prefix **and** local part, each a valid XML NCName (`_is_ncname`: first char `_` or a letter,
  remaining chars alphanumeric or `._-`);
- unprefixed: the local part must be a valid NCName and uses the in-scope default namespace (XML Schema QName rules);
- valid QNames preserve namespace URI + local name; scoped resolution, prefix rebinding and default-namespace semantics
  from T215 are preserved.

Rejection codes:
- malformed lexical / invalid NCName (`p:`, `:Member`, `a:b:c`, `p:1a`, `p:a b`, `p:a/b`, `1p:x`) → `MALFORMED_QNAME`;
- well-formed but prefix not in scope (`nosuch:Axis`) → `UNRESOLVED_QNAME_PREFIX` (unchanged).

Applied uniformly to: `explicitMember` `dimension` attribute, `explicitMember` QName text, `typedMember` `dimension`
attribute, and unit `measure` QName values. Malformed dimension/member values invalidate the context
(`INVALID_CONTEXT_REFERENCE`); malformed measures drop the measure (`EMPTY_UNIT`) so the unit is not built and facts get
`MISSING_UNIT`. No malformed value is stripped into a valid one.

Tests: `test_valid_prefixed_qname`, `test_valid_unprefixed_qname_uses_default_namespace`,
`test_valid_qname_with_hyphen_dot_underscore`, `test_rebinding_compatible_with_strict_qname_validation`,
`test_malformed_qname_dimension_rejected` (8 forms), `test_malformed_qname_member_text_rejected`,
`test_malformed_measure_qname_rejected`, `test_unresolved_prefix_still_distinct_from_malformed`.

## 3 — Context integrity
Invalid dates or invalid QName values continue to invalidate the affected context/unit, and every referencing fact is
refused. No invalid value is returned as a usable fact. Scope intentionally not broadened to general XBRL schema
validation.

## Validation (exact commands / results)
- `pytest tests/test_filing_instance_facts.py` → **106 passed**.
- Filing/evidence set (`test_filing_instance_facts`, `test_filing_evidence`, `test_sec_segment_xbrl`,
  `test_t100_sec_filing_instance_phase_a`, `test_t169`, `test_t188`, `test_t191`, `test_t47`, `test_t64`) → **319 passed**.
- Full suite: top-level **4301 / 21**, stress **183 / 1**, audit **1673 / 3** → **6157 passed / 25 skipped, 0 failed**.
- `ruff check --select E4,E7,E9,F` on the two changed Python files → **All checks passed**.

## Refusal codes (cumulative)
`MALFORMED_XML`, `CONTEXT_WITHOUT_ID`, `DUPLICATE_CONTEXT_ID`, `MISSING_CONTEXT`, `AMBIGUOUS_CONTEXT_REFERENCE`,
`CONTEXT_MISSING_ENTITY`, `CONTEXT_MISSING_IDENTIFIER`, `CONTEXT_INVALID_IDENTIFIER`, `CONTEXT_MISSING_PERIOD`,
`MALFORMED_PERIOD`, `DATE_TIMEZONE_UNSUPPORTED`, `INVALID_CONTEXT_REFERENCE`, `UNIT_WITHOUT_ID`, `DUPLICATE_UNIT_ID`,
`MISSING_UNIT`, `AMBIGUOUS_UNIT_REFERENCE`, `EMPTY_UNIT`, `MALFORMED_DIVIDE_UNIT`, `UNRESOLVED_QNAME_PREFIX`,
`MALFORMED_QNAME`, `MALFORMED_NUMERIC_VALUE`, `INVALID_XSI_NIL`, `CONFLICTING_DUPLICATE_FACT`.

## Remaining limitations
Parser-only. Date grammar is limited to `YYYY-MM-DD` (no timezone; XSD negative/expanded years unsupported). NCName
validation is ASCII/Unicode-letter pragmatic (not the full XML `NameStartChar` table). No SEC-origin authentication, no
filing-identity proof, no primary-document (Inline XBRL) verification, no Tier-2 provenance, no concept→metric mapping,
no PIT assembly, no valuation/SOLVED.

## T217 NCName standard-compliance amendment
The "pragmatic ASCII/Unicode-letter" NCName note above is **superseded**. `_is_ncname` now implements the exact XML 1.0
Fifth Edition `NameStartChar` / `NameChar` character ranges (colon excluded), replacing Python's `str.isalpha()` /
`str.isalnum()` predicates so characters Python reports as alphabetic/numeric but XML forbids (e.g. superscript numerals
U+00B2) are rejected. See `T217_NCNAME_STANDARD_COMPLIANCE.md`. Tests: 198 in `tests/test_filing_instance_facts.py`.
