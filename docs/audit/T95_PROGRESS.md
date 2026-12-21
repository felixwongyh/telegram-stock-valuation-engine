# T95 Progress — R-A1 Legacy Dimensions Ambiguity Fix

## Status
R-A1 fixed: structured vs legacy dimensions can no longer collide; legacy opaque /
invalid dimensions fail closed. HEAD `fd99f4f` unchanged. Pending Role B review.

## Changed
- `data/share_count_engine.py` (`ed19a68a…`): tagged `canonical_dimensions`
  (`xbrl-dims/v1:` structured / `xbrl-dims/legacy:` legacy / `None` missing);
  `DimensionKind` + `DimensionInfo` + `parse_dimensions`; extraction always tags
  (issuer-wide → `v1:[]`).
- `analysis/share_count_evidence.py` (`51babc4f…`): `_dimensions_trust_ok` gate in
  `_trusted_provenance` / `_mint` / `verify`; kind-aware `is_dimensioned`.
- `tests/test_t95_dimensions_trust.py` (`f8879232…`): new (25).
- `tests/test_t93_sharefact_provenance_bridge.py` (`07bc2b99…`): 4 assertions updated.

## Verified
- Collision prevented (structured `v1:` vs legacy `legacy:` never equal; prefix
  stripping → untagged → LEGACY_OPAQUE). No silent upgrade of legacy strings.
- Fail-closed: legacy/invalid never qualify a ShareFact; caller facts remain
  `UNTRUSTED_PROVENANCE`.
- Fact digest binds the tagged dimensions (representation/trust change → new digest).
- Mutation **9/9 caught**, restored + hash-verified.
- Regression: top-level 3347/21; stress 165/1 + 18; audit 1673/3 →
  **5203 passed / 25 skipped / 0 failed**. Ruff clean.
- T66 `_EvidenceProvenance` unchanged; no `/val`/router/report/dashboard; no cache.

## Final status
- T88–T90 binding: CLOSED
- T91 review: ACCEPTED
- T93 bridge components: implemented but not fully wired
- T94 R-A1: fixed by T95, pending Role B review
- Genuine SEC ShareFact producer: NOT AVAILABLE
- Positive genuine SEC ShareFact path: NOT AVAILABLE
- Production SEC integration: NOT AUTHORIZED
- Live qualification wiring: NOT AUTHORIZED
- Production readiness: BLOCKED
- M5: PROHIBITED
