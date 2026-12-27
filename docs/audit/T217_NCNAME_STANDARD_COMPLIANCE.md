# T217 — XML NCName Standard Compliance (parser-only)

**Verdict: FIXED.** `_is_ncname()` now implements the exact XML 1.0 Fifth Edition NCName character productions instead of
Python's `str.isalpha()` / `str.isalnum()` predicates. Parser-only: no SEC ingestion, SEC client, provenance, bridge,
signer, qualification, valuation or SOLVED module changed; no new callers.

Baseline: branch `agent/t18-a03-m5-phase1a-fix2`, HEAD `b26799097d1ffdf5aa369e98e120818b88c25455`
(parent `376c5971331fe6fcbcb716282ca2d5486013f57b`).

This parser does **not** authenticate SEC origin, prove filing identity, verify primary-document correspondence, or
establish Tier-2 provenance. Tier-2 is **not** implemented. This is **not** full XML/XBRL document validation — only QName
component lexical validation is made conformant to the documented NCName character productions.

---

## Character productions implemented
Source: W3C **XML 1.0 (Fifth Edition)**, §2.2 / §2.3.

```
NameStartChar ::= ":" | [A-Z] | "_" | [a-z] | [#xC0-#xD6] | [#xD8-#xF6] | [#xF8-#x2FF]
                | [#x370-#x37D] | [#x37F-#x1FFF] | [#x200C-#x200D] | [#x2070-#x218F]
                | [#x2C00-#x2FEF] | [#x3001-#xD7FF] | [#xF900-#xFDCF] | [#xFDF0-#xFFFD]
                | [#x10000-#xEFFFF]
NameChar      ::= NameStartChar | "-" | "." | [0-9] | #xB7 | [#x0300-#x036F] | [#x203F-#x2040]
```

`_is_ncname` uses these ranges **minus `:`** (NCName, not Name):
- `_is_name_start_char(cp)` — the `NameStartChar` ranges, colon excluded.
- `_is_name_char(cp)` — `NameStartChar` plus `-`, `.`, `0-9`, `U+00B7`, `U+0300–U+036F`, `U+203F–U+2040`.
- `_is_ncname(value)` — first code point must be a `NameStartChar`; the rest must be `NameChar`; empty rejected;
  surrogate code points (`U+D800–U+DFFF`) always rejected (they are in a gap between `#xD7FF` and `#xF900` and excluded
  explicitly for clarity). No normalisation, deletion or replacement is performed.

## Unicode range behavior
- Accepts permitted Unicode `NameStartChar` (e.g. Latin-1 letters, CJK, astral `U+10000`) and permitted `NameChar`
  (combining marks `U+0300–U+036F`, middle dot `U+00B7`, undertie/character-tie `U+203F–U+2040`, digits, `-`, `.`, `_`).
- Rejects characters Python reports as alphabetic/numeric but XML forbids in the position, e.g. superscript/subscript
  numerals `U+00B2`, `U+00B3`, `U+00B9`.
- Rejects range-gap code points (`U+037E`, `U+2190`, `U+2FF0`, `U+3000`, `U+F8FF`, `U+FDD0`, `U+FFFE`) and anything above
  `U+EFFFF` (`U+F0000`).

## Preserved T215/T216 behavior
At most one colon; prefixed QName needs non-empty valid NCName prefix and local part; unprefixed QName uses the default
namespace; scoped resolution / prefix rebinding / default-namespace semantics unchanged; `MALFORMED_QNAME` (invalid
lexical/NCName) vs `UNRESOLVED_QNAME_PREFIX` (well-formed, prefix not in scope) distinction preserved; namespace URI +
local-name identity preserved. Validation still applies to `explicitMember` dimension + text, `typedMember` dimension,
and unit `measure`. Invalid values still invalidate the context/unit and prevent referencing facts from being returned.

## Regression tests
`tests/test_filing_instance_facts.py` (+92 T217 cases; 198 total). Direct `_is_ncname` and end-to-end parser refusal:
- valid: ASCII letters/underscore start, digits/hyphen/period after first, Latin-1/CJK/astral `NameStartChar`, combining
  mark / middle dot / undertie / ZWNJ in subsequent positions, existing prefixed/unprefixed QNames;
- invalid: leading digit, colon, whitespace, slash, superscript numerals `U+00B2/00B3/00B9`, combining mark at start,
  range gaps, ideographic space, surrogates (`U+D800`, embedded), noncharacter `U+FFFE`, beyond `U+EFFFF`;
- boundary table around `#x2FF/300/36F/370/37D/37E/37F/1FFF/2000/200C–200E/2070/218F/2190/2C00/2FEF/2FF0/3000/3001/
  D7FF/D800/F8FF/F900/FDCF/FDD0/FDF0/FFFD/FFFE/10000/EFFFF/F0000`;
- end-to-end: `us-gaap:Café` and combining-mark local accepted; `us-gaap:A²`, combining-mark-at-start, and `A²:X` prefix
  refused (`MALFORMED_QNAME`, context invalid, no fact).

## Validation (exact commands / results)
- `pytest tests/test_filing_instance_facts.py` → **198 passed**.
- Filing/evidence set (parser + `test_filing_evidence`, `test_sec_segment_xbrl`, `test_t100_sec_filing_instance_phase_a`,
  `test_t169`, `test_t188`, `test_t191`, `test_t47`, `test_t64`) → **411 passed**.
- Full suite: top-level **4393 / 21**, stress **183 / 1**, audit **1673 / 3** → **6249 passed / 25 skipped, 0 failed**.
- `ruff check --select E4,E7,E9,F` on the two changed Python files → **All checks passed**.

## Remaining limitations
Parser-only. Only QName component lexical validation conforms to XML 1.0 NCName productions; this is not general XML or
XBRL schema validation. Date grammar remains `YYYY-MM-DD` (no timezone). No SEC-origin authentication, no filing-identity
proof, no primary-document (Inline XBRL) verification, no Tier-2 provenance, no concept→metric mapping, no PIT assembly,
no valuation/SOLVED.
