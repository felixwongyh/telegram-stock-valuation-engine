# T18-A03-M3 — SEC Concept Resolver

Status: **M3 complete, awaiting independent review.** Scope: decide whether a raw
XBRL concept (as preserved by M2) means the same economic quantity as a concept
the valuation engine already knows, and prove it from evidence. This micro-task
does **not** decide point-in-time eligibility (M4), does not assemble a PIT
cutoff snapshot, does not run a historical backtest, does not integrate with
production valuation, and changes no SOLVED-decision logic.

Operating principle: 宁可少一只 SOLVED，也不能多一只错误的 SOLVED.

Module: `data/sec_concept_resolver.py` (imported by no production valuation
module; standard library only).
Tests: `tests/audit/test_t18_a03_m3_concept_resolver.py` (adversarial/positive/
determinism), `tests/audit/test_t18_a03_m3_concept_resolver_mutations.py`
(mutation).

## 1. The failure this layer exists to prevent

A **false concept identity**: quietly treating two different economic quantities
as the same because their names look alike, their values are close, or their
labels match. A wrong identity silently corrupts every downstream number, so M3
refuses far more than it accepts.

Concretely, from the M1/M2 work: `us-gaap:OperatingIncomeLoss` is **not** EBIT.
Treating them as identical produced a false 8.9% contradiction on MSFT
(155.2B operating income vs 169.0B EBIT). Name similarity and near-synonym
mapping are exactly how that happens, so M3 allows only value-equivalent,
structurally-proven identities.

## 2. What M3 guarantees

1. **A mapping is accepted only with a versioned rule and structural agreement.**
   Exactly one target must be licensed by a `MappingRule` (rule id + version +
   taxonomy), and every structural attribute that is present on both sides must
   agree: period type (instant vs duration), unit (exact), dimension signature,
   balance, data type, taxonomy version, namespace.
2. **Name / label similarity never establishes a mapping.** Hints are recorded for
   audit only; candidates without a licensing rule are refused.
3. **Extension concepts are never auto-promoted.** An issuer extension concept
   maps to a standard concept only with an explicit, versioned, rationale-bearing
   rule, and the target must be a recognised standard namespace. Otherwise it is
   refused (`EXTENSION_MAPPING_UNSUPPORTED` / `EXTENSION_TO_STANDARD_UNPROVEN`).
4. **Ambiguity is surfaced, never resolved by order.** Two distinct licensed
   targets → `AMBIGUOUS`; the first candidate is never picked.
5. **Conflicting evidence is refused.** A rule id carrying two versions/targets,
   or a candidate qname defined twice with different structure, is
   `CONFLICTING_MAPPING_EVIDENCE`.
6. **Fail-closed on missing/malformed evidence.** Missing taxonomy identity,
   definition, period type, malformed QName, empty/prefix namespace, illegal
   runtime types, missing rule version, forged/missing provenance, and empty
   evidence each produce a specific reason code — never a success.
7. **Deterministic.** Results depend only on input content, not on dict/set
   iteration or candidate order (`canonical_hash` is order-independent; verified
   across `PYTHONHASHSEED` values).
8. **M2's gate stays authoritative.** `concept_identity_from_observation()` — the
   only sanctioned bridge from a filing fact to a mapping input — refuses any fact
   M2 itself rejects, so M3 never re-derives or relaxes M2's availability/
   provenance checks.

## 3. Data model

### `ConceptIdentity` (frozen)
`qname`, `namespace` (URI), `taxonomy`, `is_extension`, optional
`taxonomy_version`, `source_evidence_id`, `source_sha256` (64-hex). `.issues()`
validates QName well-formedness, namespace URI validity, taxonomy identity,
`is_extension` runtime type, and provenance presence/format.

### `ConceptDefinition` (frozen)
`qname`, `namespace`, optional `taxonomy_version`, `period_type`
(`instant`/`duration`), `balance`, `data_type`, `unit`,
`dimensions: tuple[(axis, member)]`, optional `documentation`. `.issues()`
validates QName/namespace, period type presence/validity, and dimension-container
shape. `.dimension_signature` is the sorted dimension tuple.

### `MappingRule` (frozen)
`rule_id`, `version`, `source_qname`, `target_qname`, `taxonomy`, optional
`taxonomy_version`, `rationale`. `.issues()` validates ids, taxonomy, QNames, and
version.

### `MappingEvidence` (frozen)
`source_identity`, optional `source_definition`, `target_candidates: tuple`,
`rules: tuple`, `label_hints: tuple` (audit-only). `.issues()` validates runtime
types of every component and aggregates their issues.

### `MappingDecision` (frozen)
`source`, `status`, optional `target_qname`/`rule_id`/`rule_version`,
`checked_attributes`, `missing_attributes`, `reason_codes`, `detail`. `.accepted`
is true only for `EXACT`/`ACCEPTED`; `.refused` for `AMBIGUOUS`/`REFUSED`.
`.as_dict()` records full provenance; `.canonical_hash()` is a deterministic
SHA-256 of it. **A bare normalised string is never the output.**

### `MappingStatus`
`EXACT`, `ACCEPTED` (usable); `AMBIGUOUS`, `REFUSED` (never usable).

## 4. Decision procedure (`resolve_concept`)

All steps fail-closed:

1. Validate the evidence (identity, definition, rules). Any defect → `REFUSED`.
2. An extension concept without an explicit extension rule → `REFUSED`
   (`EXTENSION_MAPPING_UNSUPPORTED`).
3. Rules licensed for this exact source QName + taxonomy; none → `UNKNOWN_CONCEPT`
   (rules exist) or `MAPPING_RULE_INVALID` (only candidates supplied).
4. A rule id with conflicting versions/targets, or a candidate qname with
   conflicting definitions → `REFUSED` (`CONFLICTING_MAPPING_EVIDENCE`).
5. A licensed target with no supplied definition → `REFUSED`
   (`CONCEPT_DEFINITION_MISSING`).
6. More than one distinct licensed target → `AMBIGUOUS` (never first-picked).
7. Same QName but different namespace → `REFUSED` (`NAMESPACE_INVALID`); target
   not in a recognised standard namespace → `REFUSED`
   (`EXTENSION_TO_STANDARD_UNPROVEN`).
8. Structural comparison — any mismatch → `REFUSED` with the specific code;
   missing critical attribute (period type / unit) → `REFUSED`.
9. Only then: `ACCEPTED`, or `EXACT` when source and target QNames are identical.
   An extension→standard acceptance additionally requires a non-blank rationale.

## 5. Reason-code inventory (`ConceptReasonCode`, 22 codes)

Identity/namespace: `UNKNOWN_CONCEPT`, `TAXONOMY_IDENTITY_MISSING`,
`NAMESPACE_INVALID`, `CONCEPT_QNAME_MALFORMED`.
Definition/structure: `CONCEPT_DEFINITION_MISSING`, `CONCEPT_DEFINITION_INVALID`,
`PERIOD_TYPE_MISSING`, `PERIOD_TYPE_MISMATCH`, `UNIT_INCOMPATIBLE`,
`BALANCE_ATTRIBUTE_CONFLICT`, `DIMENSION_MISMATCH`, `TAXONOMY_VERSION_MISMATCH`,
`DATA_TYPE_INCOMPATIBLE`.
Extension: `EXTENSION_MAPPING_UNSUPPORTED`, `EXTENSION_TO_STANDARD_UNPROVEN`.
Ambiguity/conflict: `AMBIGUOUS_MAPPING`, `CONFLICTING_MAPPING_EVIDENCE`,
`MULTIPLE_CANDIDATES`.
Rule/provenance: `MAPPING_RULE_INVALID`, `MAPPING_RULE_VERSION_MISSING`,
`MAPPING_PROVENANCE_INVALID`, `EVIDENCE_EMPTY`.

## 6. Test results

- **Adversarial / positive / determinism:** 48 tests
  (`test_t18_a03_m3_concept_resolver.py`; 44 functions, one parametrised ×5).
- **Mutation:** 9 tests (`..._mutations.py`), each disabling a real production
  guard and showing the defect becomes observable.
- **Total M3:** 57 tests, all pass (~0.1 s).
- **Regression:** M1 80 pass, M2 104 pass, M3 57 pass.
- **Full suite:** 3153 passed, 25 skipped, 1 error — the error is the
  pre-existing unrelated `scripts/test_phase1_refactoring.py::test_share_count`
  (`fixture 'ticker' not found`), present before M3 and not caused by it.

### Guard load-bearing verification (source mutation)

Each of the 9 guards below was disabled by editing `data/sec_concept_resolver.py`
**directly** (not by patching), the relevant test(s) were confirmed to **fail**,
and the file was restored byte-identically (`diff -q` clean):

| # | Guard | Mutation | Result |
|---|-------|----------|--------|
| 1 | Taxonomy identity | drop `TAXONOMY_IDENTITY_MISSING` | test fails |
| 2 | Namespace URI validity | drop the `:` scheme requirement | test fails |
| 3 | Period type | drop `PERIOD_TYPE_MISMATCH` | test fails |
| 4 | Unit | drop `UNIT_INCOMPATIBLE` | test fails |
| 5 | Dimensions | drop `DIMENSION_MISMATCH` | test fails |
| 6 | Extension fail-closed | drop the extension-rule requirement | test fails |
| 7 | Ambiguity | drop the multi-target `AMBIGUOUS` return | test fails |
| 8 | Rule version | drop `MAPPING_RULE_VERSION_MISSING` | test fails |
| 9 | Provenance | drop `MAPPING_PROVENANCE_INVALID` | test fails |

All 9 are load-bearing. The mutation suite additionally exercises these by
patching the production callables, so the property is covered in CI as well as
in this one-off source verification.

### Namespace guard note

Namespace validity is protected in two places (URI-validity check and standard-
taxonomy recognition). The isolating test uses a namespace that carries a standard
marker but no URI scheme (`fasb.org/us-gaap/2023`) with source and target sharing
it, so dropping the scheme requirement is the only way to admit it.

## 7. What M3 deliberately does NOT do

- No point-in-time decision. A successful mapping says only that two concepts
  share an economic identity; it never asserts the fact was public at a cutoff.
- No re-derivation of filing date / availability, no amendment merging, no
  assumption of public availability — all owned by M2 and untouched.
- No production valuation integration (nothing imports the resolver yet).
- No SOLVED-decision change.
- No historical backtest, no PIT snapshot reconstruction (M4+).

## 8. Known limitations

- M3 is a pure function over caller-supplied evidence. It does not fetch taxonomy
  documentation or XBRL definition linkbases; the caller supplies
  `ConceptDefinition` for each side. Producing those definitions from SEC
  taxonomy files is a later integration step, out of M3 scope.
- `_is_standard_namespace` recognises a narrow marker set
  (`fasb.org/us-gaap`, `fasb.org/srt`, `xbrl.sec.gov/dei`, `sec.gov/dei`). A
  standard taxonomy outside that set would be treated as non-standard and its
  targets refused — fail-closed by design; extend the marker set only with
  evidence.
- Dimension compatibility is exact-signature equality. It does not reason about
  axis/member taxonomy semantics; equal signatures are required, and anything
  else is refused.

## 9. Recovery instructions

- Module: `data/sec_concept_resolver.py` (stdlib only).
- Tests: `tests/audit/test_t18_a03_m3_concept_resolver*.py`.
- Run: `python -m pytest tests/audit/test_t18_a03_m3_concept_resolver*.py -q`.
- Full suite: `python -m pytest -q` (expect 3153 passed, 25 skipped, 1 pre-existing
  script error).
- To re-verify guard load-bearing: temporarily edit each guard in the module to a
  no-op, confirm the matching test fails, then restore (git checkout the file).

## 10. Scope confirmation

Touches only `data/sec_concept_resolver.py`, the M3 tests, and M3/agent-state
documentation. No M4–M5, no production valuation integration, no SOLVED change,
`main` unchanged at `730702d772c56c3ec1150dce4a79f58e9afcb76d`. No PR, no force,
no reset.
