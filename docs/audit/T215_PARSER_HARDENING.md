# T215 — XBRL Instance Parser Hardening (parser-only amendment to T214)

**Verdict: FIXED.** Five parser-correctness gaps from independent review of T214 are closed. Parser-only: no production
ingestion, SEC client, bridge, signer, qualification, valuation or SOLVED module changed; no new callers.

Baseline: branch `agent/t18-a03-m5-phase1a-fix2`, HEAD `d850c3a0f16495cf4d8cc92f841c09fcda7b877e`
(parent of T214 `4833eb0fc0cdb38b444ebf89c83c3d1b690e63da`).

This parser does **not** authenticate SEC origin, prove filing identity, verify primary-document correspondence, or
establish Tier-2 provenance. Tier-2 is **not** implemented.

---

## Fix 1 — Namespace-scoped QName resolution
- Replaced the global first-wins prefix map with a single `iterparse` pass that maintains a **stack of namespace frames**;
  each element carries the prefix bindings actually in scope at that element (`_scan` → `scope_by_id`).
- Handles **prefix rebinding** in nested scopes and **default-namespace** semantics for unprefixed QName values
  (XML Schema QName rules). Prefixed values resolve through their in-scope prefix; unresolved prefixes yield an explicit
  `UNRESOLVED_QNAME_PREFIX` issue (never guessed) and invalidate the context.
- Element-tag QName parsing (already namespace-expanded by ElementTree) is unchanged.
- Tests: `test_prefix_rebinding_resolves_per_scope`, `test_unprefixed_qname_uses_default_namespace`,
  `test_unresolved_prefix_produces_issue_and_rejects_fact`, `test_same_local_name_two_namespaces_distinct`.

## Fix 2 — Strict XML Schema `decimal` lexical validation
- `_DECIMAL_RE = ^[+-]?(?:\d+(?:\.\d*)?|\.\d+)$` — validates the `xs:decimal` lexical space before `Decimal()`.
- Rejects exponent (`1E3`/`1e3`), underscores (`1_000`), `NaN`/`INF`/`-Infinity`, empty, bare signs, bare `.`, multiple
  points, `0x10`, thousands separators, internal whitespace. Valid values keep the exact `Decimal` and original lexical
  text; `decimals` is never applied; no rounding/rescale/magnitude normalization; no `float`.
- Every rejected numeric produces `MALFORMED_NUMERIC_VALUE` and the fact is not returned.
- Tests: `test_valid_decimal_lexical_forms` (9 forms), `test_invalid_decimal_lexical_forms` (15 forms).

## Fix 3 — Strict duplicate-fact equivalence
- Fact identity = `(concept namespace, concept local, context id, unit ref)`.
- Within an identity, exact duplicate iff `(lexical_value, Decimal value, is_nil, decimals)` all match → collapsed
  deterministically (keep first). Any difference → `CONFLICTING_DUPLICATE_FACT`; **all** facts for that identity are
  dropped (never silently selected). No equivalence is invented across different context or unit ids.
- Tests: `test_conflict_on_decimals_difference`, `test_conflict_on_lexical_difference_same_decimal`,
  `test_conflict_nil_vs_numeric` (plus the T214 exact/conflicting duplicate tests).

## Fix 4 — Context / entity / period structural validation
- A context with empty dimensions is **not** treated as valid merely for being dimension-less. `_build_context` now
  validates: entity present (`CONTEXT_MISSING_ENTITY`), identifier present (`CONTEXT_MISSING_IDENTIFIER`), non-blank scheme
  and value (`CONTEXT_INVALID_IDENTIFIER`), period present (`CONTEXT_MISSING_PERIOD`), valid dates (`MALFORMED_PERIOD`),
  no instant/duration mix, duration needs start+end, start must strictly precede end, and no multiple period
  declarations (`MALFORMED_PERIOD`).
- A structurally invalid context is marked invalid; every fact referencing it yields `INVALID_CONTEXT_REFERENCE` and is
  not returned. No entity/fiscal-year/period inference from filing dates; valid boundaries preserved exactly.
- Tests: 10 `test_context_*` cases covering each condition.

## Fix 5 — Strict `xsi:nil` boolean lexical validation
- Accept only `true`, `1` (nil) and `false`, `0` (not nil), case-sensitive (XML Schema `boolean`). Any other lexical
  (e.g. `yes`, `TRUE`, `2`, empty) → `INVALID_XSI_NIL`; the fact is refused and is **never** interpreted as `false`.
- A valid nil fact stays `value=None` (never zero). Existing strict context/unit reference behavior preserved.
- Tests: `test_valid_nil_lexicals` (true/1/false/0), `test_invalid_nil_lexicals_are_refused` (8 lexicals).

## API and compatibility
Public API unchanged: `parse_consolidated_facts(xml) -> FilingInstanceResult`; immutable `QName`/`Unit`/`Period`/
`Dimension`/`Context`/`Fact`/`ParseIssue`. Only additive issue codes. All 21 T214 tests retained and still pass; total 75
tests in `tests/test_filing_instance_facts.py`.

## Validation (exact commands / results)
- `pytest tests/test_filing_instance_facts.py` → **75 passed**.
- Filing/evidence set (`test_filing_evidence`, `test_sec_segment_xbrl`, `test_t100_sec_filing_instance_phase_a`,
  `test_t169`, `test_t188`, `test_t191`, `test_t47`, `test_t64`, + T214/T215) → **288 passed**.
- Full suite: top-level **4270 / 21**, stress **183 / 1**, audit **1673 / 3** → **6126 passed / 25 skipped, 0 failed**.
- `ruff check --select E4,E7,E9,F` on the two changed Python files → **All checks passed**.

## Remaining limitations
Parser-only. No SEC-origin authentication, no filing-identity proof, no primary-document (Inline XBRL) verification, no
Tier-2 provenance, no concept→metric mapping, no PIT assembly, no valuation/SOLVED. Inline `scale`/`sign` is intentionally
not interpreted here.

## T216 lexical validation amendment
Further hardened by T216 (see `T216_LEXICAL_VALIDATION.md`): strict XML Schema `date` lexical validation (`YYYY-MM-DD`
only; basic ISO / week dates / malformed separators / impossible calendar dates rejected; timezone-bearing dates refused
with `DATE_TIMEZONE_UNSUPPORTED`) and strict QName lexical validation (at most one colon, NCName-checked prefix/local;
malformed forms → `MALFORMED_QNAME`; unresolved prefixes remain `UNRESOLVED_QNAME_PREFIX`). Tests: 106 total.
