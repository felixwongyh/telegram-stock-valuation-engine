# SOTP segment ↔ SEC XBRL association

**Status:** implemented, validated against four real filings
**Module:** `data/sec_segment_xbrl.py`
**Tests:** `tests/test_sec_segment_xbrl.py` (58 offline tests)
**Baseline:** `b379e28` (`fix/sotp-external-provenance-hardening`)

## The question this answers

The previous sprint made `segment_associated` unreachable from any supported
interface, which was correct but left the SOTP external-segment path with no
honest way to ever reach `validated`. This work supplies the missing evidence:
given a citation and a claimed segment, does the cited filing actually establish
*this* segment's numbers?

The answer must come from the filing's own XBRL, and specifically from the
definition linkbase, because that is the only machine-readable statement of what
an axis *means*. Name matching cannot distinguish an operating segment from a
financing-receivable portfolio or a geography.

## Axis semantics come from the domain graph, not the axis name

Each axis resolves through `dimension-domain` and `domain-member` arcs:

| Axis | Domain | Classified as |
|---|---|---|
| `us-gaap:StatementBusinessSegmentsAxis` | `us-gaap:SegmentDomain` | `operating_segment` |
| `us-gaap:FinancingReceivablePortfolioSegmentAxis` | `...PortfolioSegmentDomain` | not a segment |
| `srt:StatementGeographicalAxis` | `srt:SegmentGeographicalDomain` | `geography` |
| `srt:ProductOrServiceAxis` | `srt:ProductsAndServicesDomain` | `product` |

The second row is the trap: "Segment" appears in the axis name, and CAT reports
both it and a real business-segment axis in the same filing. Classifying by name
would accept it. Classifying by domain does not.

An axis with no `dimension-domain` arc is `unknown`, never guessed.

## Real-world variance that the reader has to absorb

Discovered by reading actual filings, not from documentation:

1. **Linkbase layout varies.** BRK-B embeds `definitionLink`/`labelLink` inside
   the `.xsd`. CAT and JPM ship separate `_def.xml` / `_lab.xml`. Both are
   supported. Guessed filenames 404, so the filing directory must be enumerated.
2. **Member identity cannot rely on labels.** BRK-B's segment members carry no
   label entries at all. The QName is the identity; the label is optional, and
   `member_label` is honestly `None` when the filing has none.
3. **QName spelling differs by source.** Facts use `prefix:Local`; taxonomy
   `href` fragments use `prefix_Local`. `canonical_qname()` normalises both.
4. **Units are in `measure` text, not the tag.** `iso4217:USD` normalises to
   `USD`.
5. **Revenue concept is issuer-specific.** JPM's segment revenue is
   `RevenuesNetOfInterestExpense`, not `Revenues`. A hardcoded concept list
   would fail every bank.
6. **Presentation axes are not subdivisions.**
   `srt:ConsolidationItemsAxis = OperatingSegmentsMember` labels the fact as the
   operating-segment view; it does not narrow it. This is allowlisted. Any other
   extra dimension does narrow it and causes refusal.
7. **The same segment figure can be stated twice with different values.** See
   below.

## The duplicate-disclosure problem

BRK-B states Manufacturing `Revenues` for FY2025 twice:

- `78,390,000,000` — bare segment axis
- `78,487,000,000` — same, plus `ConsolidationItemsAxis = OperatingSegmentsMember`

A "first match wins" reader silently picks one. The resolver instead applies a
documented precedence rule — *fewest dimensions wins*, on the reading that the
bare segment-axis fact is the direct segment-table disclosure and an extra
presentation axis marks a restated view — and records **both** candidate values
in `alternative_values` keyed by context id, so the choice is auditable.

If the minimal shape is still duplicated with differing values, nothing
separates them and the resolver returns `DIMENSION_AMBIGUOUS` rather than
guessing.

## Verification results on real filings

| Issuer | Segment | Concept | Value | Result |
|---|---|---|---|---|
| BRK-B | Manufacturing Businesses | `us-gaap:Revenues` | 78,390,000,000 | VERIFIED |
| JPM | Consumer & Community Banking | `us-gaap:RevenuesNetOfInterestExpense` | 76,029,000,000 | VERIFIED |
| CAT | Construction Industries | `us-gaap:Revenues` | 25,060,000,000 | VERIFIED |
| V | Data Processing Revenues | — | — | `NO_OPERATING_SEGMENT_AXIS` |

CAT controls, all correctly refused:

- `14,064,000,000` — the same member subdivided by `StatementGeographicalAxis`.
  Not the segment total.
- `-260,000,000` — intersegment elimination for the same member.
- `+400,000` on the true value — inside `decimals=-6` tolerance (±500,000),
  accepted.
- `+900,000` — outside tolerance, `VALUE_MISMATCH`.

V is the negative control: it discloses only product and geography axes, so a
product line can never be promoted to a segment.

## Attribution: a hole found and closed

EDGAR serves a filing directory under **any** CIK in the URL. A real accession
can therefore be fetched through a different issuer's path. During validation
the wrong-CIK case was initially blocked only because the artifact happened to
404 — an accident, not a guarantee.

Attribution is now gated on the issuer's own submissions index. An accession
absent from `data.sec.gov/submissions/CIK{cik}.json` is refused with
`ACCESSION_NOT_FILED_BY_ISSUER`, regardless of whether the artifacts fetched.
This is pinned by a test that simulates a hostile mirror serving genuine BRK-B
content under a forged CIK.

The adapter also resolves the CIK from the ticker via `data/identity_resolver.py`
rather than accepting it from the caller, so a citation cannot be retargeted at
another issuer.

## Defects fixed in `data/filing_evidence.py`

Both were proven by observation, not inspection:

1. **`offline=True` still opened sockets.** `latest_filing()` reached
   `data.sec.gov` with a spy client attached. `_get()` now returns `None`
   immediately when offline, so no socket is opened by any entry point.
2. **Segment contexts were flattened.** `_parse_contexts` kept only the first
   segment axis and discarded every other dimension, and `_AXIS_PRIORITY`
   treated geography and product axes as segments — the exact shortcut that
   fabricates a segment mix. It now requires exactly one genuine segment axis
   and no subdividing companion dimension, and `_AXIS_PRIORITY` lists only
   `StatementBusinessSegmentsAxis` and the IFRS `SegmentsAxis`.

## Scope discipline

`segment_associated` is one of four independent components. Reaching it sets
nothing else: `economic_activity_validated`, `valuation_basis_validated` and
`reconciliation_validated` remain `False`. A verified segment figure is not a
verified valuation.

## Residual limits

- The precedence rule for duplicate statements is a documented policy, not a
  derivation from the filing. It is recorded, not hidden, but a different policy
  is defensible.
- Only `revenue` and `ebit` metrics are mapped. Segment capex, D&A and assets are
  present in the filings and unread.
- The label fallback is a substring match over taxonomy labels. It is used only
  when no exact QName match exists, and a label-only match is weaker evidence
  than a QName match; the reason code records which path was taken.
- No XBRL library is installed, so the parser is hand-rolled. It handles the
  structures observed in these four filings, not the full specification.
