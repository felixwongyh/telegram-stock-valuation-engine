# T18-A03-M3 — SEC Concept Resolver

Status: **M3 VERIFIED — INDEPENDENT AUDIT (ROLE B) AND FINAL ACCEPTANCE (ROLE C) PASSED**
(T18-A03-M5 entry-gate remediation). Scope: decide whether a raw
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

---

# T18-A03-M3-FIX1 — Integrity Remediation

Status: **FIX1 implemented, awaiting independent review.** M3 was **not**
verified: independent review raised six findings (FIX-A .. FIX-F) about whether
the resolver could be tricked into accepting a false identity, or produce
incomplete/ambiguous audit evidence. FIX1 addresses **only** those six findings.
It does not begin M4 (PIT cutoff), M5 (adversarial audit), or any production
valuation integration, and changes no SOLVED logic.

## FIX1-A — Source identity must be *proven* to describe the source definition

`resolve_concept` now binds the supplied `ConceptIdentity` to the supplied
`ConceptDefinition` via `_bind_source_identity` before the definition is used as
evidence. Refusals (each with its own stable code):

- `IDENTITY_DEFINITION_QNAME_MISMATCH` — QNames differ.
- `IDENTITY_DEFINITION_NAMESPACE_MISMATCH` — namespaces differ.
- `IDENTITY_DEFINITION_TAXONOMY_MISMATCH` — taxonomy missing or differs.
- `IDENTITY_DEFINITION_VERSION_MISMATCH` — taxonomy versions differ.
- `QNAME_TAXONOMY_INCONSISTENT` — QName prefix disagrees with the taxonomy id
  (e.g. `acme:Revenues` labelled `us-gaap`).

Previously a definition describing a *different* concept could be attached to an
identity and compared, admitting a false match. It is now refused.

## FIX1-B — Every structural field has an explicit status (missing ≠ compatible)

`_compare_fields` returns `(codes, field_status, checked, not_applicable)` and
treats a field as one of present / missing / invalid / not-applicable, per side.
A required field that is missing on either side is a refusal
(`PERIOD_TYPE_MISSING`, `UNIT_MISSING`, `DATA_TYPE_MISSING`, `BALANCE_MISSING`),
never silently "compatible". Malformed runtime types are refused
(`UNIT_INVALID`, `DATA_TYPE_INVALID`, `BALANCE_INVALID`). `NOT_APPLICABLE` is
honoured only when *both* sides declare it; one-sided NA is
`BALANCE_ATTRIBUTE_CONFLICT`. `require_version` makes a standard taxonomy without
a version a `TAXONOMY_VERSION_MISSING` refusal.

## FIX1-C — Strict namespace / hostname / taxonomy validation

`_parse_namespace` performs strict URI parsing (scheme, host, no userinfo, no
port, no query). `_taxonomy_for_namespace` requires an **exact** scheme + host and
a path that is exactly `<prefix><taxonomy>` optionally followed by a single clean
4-digit year segment. A lookalike host (`fasb.org.evil.example`), a marker that
merely appears in the path/host (`evil.example/fasb.org/us-gaap/2023`), a trailing
junk segment (`/us-gaap/2023.evil.example`), or extra segments (`/us-gaap/2023/x`)
never match. Namespace/taxonomy disagreement is `NAMESPACE_TAXONOMY_MISMATCH`; a
declared version that disagrees with the namespace version is
`NAMESPACE_VERSION_MISMATCH`.

## FIX1-D — Mapping-rule taxonomy version participates in authorization

`_rule_version_binding` proves each matched rule's `taxonomy` and
`taxonomy_version` against the source identity. A rule authored for a different
taxonomy is `MAPPING_RULE_TAXONOMY_MISMATCH`; a rule for a different version is
`MAPPING_RULE_VERSION_MISMATCH`; a missing rule version is
`TAXONOMY_VERSION_MISSING`. Target-definition versions are bound too
(`TAXONOMY_VERSION_MISMATCH` / `TAXONOMY_VERSION_MISSING`). A `rule_id` carrying
conflicting versions/targets is `CONFLICTING_MAPPING_EVIDENCE`.

## FIX1-E — The M2 bridge validates real runtime types

`concept_identity_from_observation` refuses anything but a genuine
`data.filing_facts.FilingFactObservation` with a genuine `SecProvenance`
(`_m2_runtime_types_ok`) — no duck typing. `is_extension` must be a real `bool`
(no `"false"`/`1` coercion). M2's complete `.issues()` gate stays authoritative: a
non-tuple return, an exception, or any reported issue is refused
(`MAPPING_PROVENANCE_INVALID` / the propagated M2 code). A duck-typed object that
merely *looks* like an observation can no longer become a `ConceptIdentity`.

## FIX1-F — `MappingDecision` carries complete, deterministic audit evidence

Every decision records the source identity, the source *and* target definition
attribute values, the exact rule (id, version, taxonomy, taxonomy_version,
rationale), the per-field status of every compared attribute, the checked and
not-applicable attribute sets, and the reason codes. `as_dict()` is JSON-safe;
`canonical_hash()`/`fingerprint()` are deterministic and stable under candidate
reordering, and materially different evidence yields a different record. Refusals
record the definitions they were judged against too.

## FIX1 test coverage

- `tests/audit/test_t18_a03_m3_concept_resolver.py` — original 48 adversarial
  tests, **unchanged assertions** (only fixtures completed to carry
  `taxonomy`/`taxonomy_version`).
- `tests/audit/test_t18_a03_m3_concept_resolver_mutations.py` — original 9
  mutation tests, retargeted to the new named guards; all pass.
- `tests/audit/test_t18_a03_m3_fix1_integrity.py` — 62 new adversarial tests, one
  or more per finding, each asserting a specific stable reason code.
- `tests/audit/test_t18_a03_m3_fix1_mutations.py` — 8 new patch-based mutation
  tests, each disabling exactly one production guard and observing the defect.

**Source-level mutation verification** (edit the real module, watch the targeted
test fail, restore byte-identically) was run for all six guards; all six are
load-bearing and the module was restored byte-identical (sha256
`32314953953ed40857c8494abee524a800c7b2fc824681a857f5d5dac09d7ded`). This is
recorded separately from the monkeypatch mutation suite; the two are not
conflated.

## FIX1 scope confirmation

Touches only `data/sec_concept_resolver.py`, the M3/FIX1 tests, and M3/agent-state
documentation. `main` remains unchanged at
`730702d772c56c3ec1150dce4a79f58e9afcb76d`. No M4/M5, no production valuation
integration, no SOLVED change, no PR, no force, no reset.

# FIX2 — Taxonomy and evidence integrity (findings FIX-G .. FIX-L)

FIX2 addresses the second independent review of M3. M3 remains **NOT VERIFIED**;
these changes close the six taxonomy/evidence-integrity findings only. No M4/M5,
no production-valuation integration, no SOLVED-logic change, no PR.

## FIX2-G — Target taxonomy identity is mandatory

In `resolve_concept`, the target definition's `taxonomy` is no longer skipped when
`None`. `_target_taxonomy_codes` requires it to be a non-blank string that agrees
with the resolved standard namespace *and* with the QName prefix:

- missing / blank / non-string → `TARGET_TAXONOMY_MISSING`
- disagrees with the namespace's taxonomy → `TARGET_TAXONOMY_MISMATCH`
- QName prefix disagrees with the taxonomy → `QNAME_TAXONOMY_INCONSISTENT`

A target that omits its taxonomy can no longer borrow authority from a standard
namespace. This replaces the previous `if _is_str(tgt_def.taxonomy) and ...` guard,
which silently passed a `None` taxonomy.

## FIX2-H — Namespace year bound to declared version (source and target)

`_namespace_version_binding` makes the version-binding policy explicit. A
**standard** namespace that carries a year (`.../us-gaap/2023`) fixes the version:
the declared `taxonomy_version` must be present and equal it, else
`NAMESPACE_VERSION_AMBIGUOUS` (missing) or `NAMESPACE_VERSION_MISMATCH`
(different). A namespace with no year asserts nothing, so a declared version is
accepted as the sole version evidence (a missing declared version for a standard
taxonomy is `TAXONOMY_VERSION_MISSING`). Issuer extension namespaces are not
version-constrained (their year is part of the issuer URI).

Applied at both binding points: `_bind_source_identity` (source definition) and
the target validation step. The target check runs *after* FIX-D so a genuine
source/target version difference keeps its original `TAXONOMY_VERSION_MISMATCH`
code, while an internally inconsistent target definition (namespace year ≠ its own
declared version) is still refused as `NAMESPACE_VERSION_MISMATCH`.

## FIX2-I — M2 provenance taxonomy bound to the caller's taxonomy

`concept_identity_from_observation` now binds the optional M2 provenance
`taxonomy` to the caller-supplied `taxonomy` via `_provenance_taxonomy_codes`:

- present and equal → accepted
- present but blank / non-string → `PROVENANCE_TAXONOMY_MISMATCH`
- present but different → `PROVENANCE_TAXONOMY_MISMATCH`
- absent (`None`) → accepted, because the caller supplies it from the taxonomy
  layer and it is independently validated against the namespace

Caller parameters can never override a conflicting M2 provenance value. A
prefixed concept whose prefix disagrees with the bound taxonomy is
`QNAME_TAXONOMY_INCONSISTENT`. M2's `.issues()` gate remains authoritative.

## FIX2-J — Extension→standard rules must license the target version

`MappingRule` gains `target_taxonomy_version`. For an extension source,
`_extension_target_version_licensed` requires some rule for the target QName to
carry a `target_taxonomy_version` equal to the target definition's version;
otherwise the mapping is `RULE_TARGET_VERSION_UNSCOPED`. A rule with no
target-version scope can no longer silently authorise an arbitrary target
taxonomy version. The recorded licensing rule (Step 8) is the version-scoped rule
that actually authorised the mapping. Rules for the same `rule_id` that disagree
on `target_taxonomy_version` are `CONFLICTING_MAPPING_EVIDENCE` (Step 4b).

## FIX2-K — Ambiguous decisions preserve complete evidence

An `AMBIGUOUS` decision now records **every** licensed candidate QName, **every**
candidate definition, and **every** licensing rule (sorted) — never a first-picked
candidate. `candidate_qnames`, `candidate_definitions`, `licensing_rules` are part
of the serialized record, so the ambiguity is fully auditable and ordering does
not change the decision or fingerprint.

## FIX2-L — Deep immutability of audit evidence

`MappingDecision.__post_init__` deep-freezes all nested evidence
(`source_definition`, `target_definition`, `rule`, `candidate_definitions`,
`licensing_rules`): dicts become read-only `MappingProxyType`, lists become
tuples. No caller can mutate stored evidence through any nested level.
`as_dict()` returns a fresh, independent, JSON-safe copy via `_deep_thaw`, so
mutating a returned dict cannot alter the decision or its fingerprint.

## FIX2 test coverage

- `tests/audit/test_t18_a03_m3_fix2_integrity.py` — 43 new adversarial tests, one
  or more per finding, each asserting a specific stable reason code or evidence
  invariant.
- `tests/audit/test_t18_a03_m3_fix2_mutations.py` — 11 new patch-based mutation
  tests, each disabling exactly one production guard and observing the defect.
- Original M3 + FIX1 suites: fixtures for extension rules completed with
  `target_taxonomy_version` (fixture completion only — no assertion weakened; the
  rationale gate is still exercised).

M3 total after FIX2: **181 passed** (original 48 + 9 mutations + FIX1 62 + 8 + FIX2
43 + 11). M1+M2: 184 passed. Full suite: 3275 passed, 25 skipped, 0 failures.

**Source-level mutation verification** (edit the real module, watch the targeted
test fail, restore byte-identically) was run for all six FIX2 guards; all six are
load-bearing and the module was restored byte-identical (sha256
`12191213cb4145acab12c7f6e60f4cbe7390056c98fff594128b86637692e599`). Recorded
separately from the monkeypatch mutation suite; the two are not conflated.

## FIX2 scope confirmation

Touches only `data/sec_concept_resolver.py`, the M3/FIX2 tests, and M3/agent-state
documentation. `main` remains unchanged at
`730702d772c56c3ec1150dce4a79f58e9afcb76d`. No M4/M5, no production valuation
integration, no SOLVED change, no PR, no force, no reset.

---

# FIX3 — QName namespace binding and extension source scope (M, N)

Third independent-review remediation of M3. **M3 remains NOT VERIFIED**; only the
two findings **M** (QName ↔ namespace binding) and **N** (extension source scope)
are addressed. No M4/M5, no production-valuation integration, no SOLVED change, no
PR.

## FIX3-M — QName namespace binding

**Defect.** `_split_qname` strips the `{...}` braces and returns the inner URI as
the "prefix". Every guard that tested `prefix.startswith("{")` therefore tested a
string that could never start with `{` after stripping — the brace branches were
dead. Consequences:

- an expanded QName (`{uri}Local`) was *always* reported `QNAME_TAXONOMY_INCONSISTENT`
  (its stripped prefix is a URI, never equal to the taxonomy id);
- the URI embedded in an expanded QName was **never compared** to the declared
  `namespace`, so a forged `{http://evil.example/…}Revenues` under a trusted
  namespace was accepted;
- no prefix QName was ever bound to a namespace deterministically.

**Fix.** QName handling is now form-aware via `_qname_form` / `_expanded_qname_namespace`:

- **Expanded QName** — the embedded URI must parse (`QNAME_NAMESPACE_INVALID` if
  not) and equal the declared `namespace` exactly (`QNAME_NAMESPACE_MISMATCH`
  otherwise). A hostile URI is never trusted.
- **Prefix QName** — bound deterministically by `_prefix_binding_codes`:
  - *standard taxonomy* — the `_STANDARD_TAXONOMIES` registry is the binding: the
    prefix must equal the taxonomy id (`QNAME_TAXONOMY_INCONSISTENT`), and any
    supplied explicit binding must not contradict the namespace
    (`PREFIX_BINDING_CONFLICT`);
  - *extension / unknown taxonomy* — a supplied `prefix_bindings` entry must agree
    with the namespace (`PREFIX_BINDING_CONFLICT`); authority for an extension
    source comes from FIX-N, and a non-standard *target* is refused by
    `EXTENSION_TO_STANDARD_UNPROVEN`.

The dead brace checks in `_bind_source_identity`, `_target_taxonomy_codes` and the
M2 bridge were all replaced with these helpers. `ConceptIdentity` and
`ConceptDefinition` gain an optional `prefix_bindings: Mapping[str, str]`.
Target-definition prefix-vs-taxonomy consistency is intentionally left to FIX-G
(so its specific `TARGET_TAXONOMY_*` codes are preserved); a target's expanded URI
is still checked by `_qname_namespace_codes`.

## FIX3-N — extension source scope

**Defect.** Extension→standard mapping rules had no *source*-side scope. A rule
declaring the extension taxonomy could match any source namespace and any source
version; nothing tied it to the exact source it was authored for.

**Fix.** `MappingRule` gains `source_namespace` and `source_version_independent`.
`_extension_source_scope_codes` (run in `resolve_concept` after the FIX-J target
licensing gate) requires, for an extension source:

- the rule's `source_namespace` to be present (`RULE_SOURCE_SCOPE_MISSING`) and to
  equal the source identity's namespace (`RULE_SOURCE_NAMESPACE_MISMATCH`);
- the source taxonomy version to be covered: when the source is versioned, the rule
  either declares `source_version_independent=True`, or carries a matching
  `taxonomy_version` (`RULE_SOURCE_SCOPE_MISSING` if absent,
  `RULE_SOURCE_VERSION_MISMATCH` if different).

Source and target versions are bound independently (they legitimately differ
across taxonomies). The offending rule is recorded in the refusal. FIX-D's
`_rule_version_binding` no longer owns extension source-version matching (FIX-N
does, so its codes are reachable); the Step 4b conflict signature now includes
`source_namespace` and `source_version_independent`, so two rules that differ only
in source scope are correctly `CONFLICTING_MAPPING_EVIDENCE`.

## FIX3 audit evidence

`MappingDecision.binding_evidence()` (surfaced in `as_dict()`) records, for both
accepts and refusals, the `qname_binding` (form, URI, prefix binding),
`source_scope` (taxonomy, version, namespace, version-independence) and
`target_authorization` (rule id/version, licensed target version, resolved target
version). It is derived from stored evidence, so it is deterministic and present on
refusals too.

## FIX3 test coverage

- `tests/audit/test_t18_a03_m3_fix3_integrity.py` — 35 adversarial tests: expanded
  and prefix QName binding (hostile both ways, unparsable, empty/unclosed/nested
  braces, conflicting explicit binding), the M2 bridge, and extension source scope
  (namespace/version/independence, conflicting scopes, evidence retention).
- `tests/audit/test_t18_a03_m3_fix3_mutations.py` — 7 patch-based mutation tests,
  each disabling one production guard (`_qname_namespace_codes`,
  `_prefix_binding_codes`, `_extension_source_scope_codes`).
- Original M3 + FIX1/FIX2 suites: extension-rule fixtures completed with
  `source_namespace` (and `taxonomy_version=None` where the source is unversioned)
  — fixture completion only, no assertion weakened.

M3 total after FIX3: **223 passed** (181 after FIX2 + 35 FIX3 adversarial + 7 FIX3
mutation). M1+M2: 184 passed. Full suite: **3317 passed, 25 skipped, 0 failures**.

**Source-level mutation verification** (edit the real module, watch the targeted
test fail, restore byte-identically) was run for the FIX3 guards — expanded-URI
comparison, prefix-binding validation, and extension source scope. All three are
load-bearing and the module was restored byte-identical (sha256
`84b10c702c60ae5258864188d2f8e7e35428023b148a78b11dc974268b02656d`). Recorded
separately from the monkeypatch mutation suite; the two are not conflated.

## FIX3 scope confirmation

Touches only `data/sec_concept_resolver.py`, the M3/FIX3 tests, and M3/agent-state
documentation. `main` remains unchanged at
`730702d772c56c3ec1150dce4a79f58e9afcb76d`. No M4/M5, no production valuation
integration, no SOLVED change, no PR, no force, no reset.

# FIX4 — Extension prefix binding & version scope (O, P, Q)

Independent-review findings O, P and Q were remediated under FIX4. Only these
three were in scope; M4/M5, production-valuation integration, SOLVED status and a
PR remain out of scope. `main` stays at
`730702d772c56c3ec1150dce4a79f58e9afcb76d`.

## FIX4-O — an extension prefix QName needs an explicit binding

**Defect.** FIX-M made an explicit `prefix → namespace` binding *required* only in
the docstring; the code applied it to standard taxonomies (registry) and treated a
missing binding for an extension/unknown taxonomy as acceptable. An extension
prefix QName such as `acme:TotalRevenue` was therefore accepted on the strength of
the prefix text and the declared `namespace` field alone — the prefix text never
proved the URI.

**Fix.** `_prefix_binding_codes` now, for a non-standard (extension/unknown)
taxonomy, requires the binding:

- absent → `PREFIX_BINDING_MISSING`;
- present but a different URI → `PREFIX_BINDING_CONFLICT`;
- a non-mapping container or non-string value → `PREFIX_BINDING_INVALID` (new).

Standard taxonomies keep the deterministic registry binding (prefix must equal the
taxonomy id; a contradicting explicit binding is `PREFIX_BINDING_CONFLICT`). An
expanded QName carries its own URI and needs no binding. The source *definition*
inherits the identity's binding (they are already proven equal by FIX-A) rather than
demanding a duplicate. `concept_identity_from_observation` gains an explicit
`prefix_bindings` parameter and validates it — it can no longer manufacture a
binding for an extension concept. The refusal records the actual binding (or its
absence) in `binding_evidence.qname_binding`; it never invents one.

## FIX4-P — an extension rule must explicitly cover the source version

**Defect.** An extension source with no taxonomy version, matched by a rule that
was neither versioned nor marked independent, was silently treated as covered:
missing version scope was read as "applies to everything".

**Fix.** `_extension_source_scope_codes` now requires, for every extension source,
exactly one explicit coverage mode:

- **exact version** — source and rule both carry a version and they match;
- **explicit version-independent** — `source_version_independent` is exactly
  `True` (a real `bool`; a non-bool fails closed as `MAPPING_RULE_INVALID`).

An unversioned source with neither mode is `RULE_SOURCE_SCOPE_MISSING`; a versioned
source whose rule carries no version (without independence) is also
`RULE_SOURCE_SCOPE_MISSING`; a mismatch is `RULE_SOURCE_VERSION_MISMATCH`. A rule
that declares version-independence *and* pins a version is contradictory →
`RULE_SOURCE_SCOPE_CONTRADICTORY` (new).

## FIX4-Q — source and target versions bind independently

**Defect.** The Step-6 version gate forced the target definition's version to equal
the source identity's version for *every* source. For an extension→standard
mapping the source version (extension taxonomy) and target version (standard
taxonomy) are distinct axes, so a legitimately version-different mapping was
refused.

**Fix.** The forced source==target equality now applies only to a standard source.
An extension source is authorised on the source side by FIX-N/FIX-P and on the
target side by FIX-J `target_taxonomy_version`; FIX-H still binds the target version
to its own namespace year. Standard sources keep the strict equality requirement.

## FIX4 reason codes added

`PREFIX_BINDING_INVALID`, `RULE_SOURCE_SCOPE_CONTRADICTORY`.

## FIX4 test coverage

- `tests/audit/test_t18_a03_m3_fix4_integrity.py` — 32 adversarial tests: extension
  prefix with no/hostile/other-prefix/malformed/non-string binding; standard-prefix
  registry binding preserved and conflict refused; expanded QName needs no binding;
  binding evidence recorded and not fabricated; M2 bridge binding gate; FIX-P
  missing/exact/mismatch/contradictory/invalid-type scope; FIX-Q unequal versions
  accepted, per-side scope still enforced, standard-source strictness preserved.
- `tests/audit/test_t18_a03_m3_fix4_mutations.py` — 4 patch-based mutation tests,
  each disabling one production guard (`_prefix_binding_codes`,
  `_extension_source_scope_codes`, and the FIX-Q equality gate).
- Existing M3/FIX1/FIX2/FIX3 fixtures were completed (extension sources now carry
  `prefix_bindings`; unversioned-source rules carry
  `source_version_independent=True`; versioned-source rules carry
  `source_version_independent=False`). No assertion was weakened. Two FIX3 tests
  that encoded the old (contradictory) semantics were corrected: versioned-source
  scope tests now set exact-version scope, and
  `test_n_source_and_target_versions_need_not_be_equal` now uses genuinely unequal
  versions (2022 vs 2023) instead of equal ones.

M3 + FIX4: **259 passed**. M1+M2: 184 passed. Full suite: **3355 passed, 25
skipped, 1 error** — the error is the pre-existing unrelated
`scripts/test_phase1_refactoring.py::test_share_count` (`fixture 'ticker' not
found`), untouched by FIX4.

**Source-level mutation verification** was run for all three FIX4 guards — mandatory
extension prefix binding, explicit source-version coverage, and independent
source/target version binding. Each mutation was applied to the real
`data/sec_concept_resolver.py`, the targeted FIX4 tests failed, and the module was
restored byte-identically (sha256
`1748a79d10ca398e9fda3530745c281b5381258ec80021810aa6f46e35eeecde`). This is
recorded separately from the monkeypatch mutation suite; the two are not conflated.

## FIX4 scope confirmation

Touches only `data/sec_concept_resolver.py`, the M3/FIX1/FIX2/FIX3/FIX4 tests, and
M3/agent-state documentation. No M4/M5, no production valuation integration, no
SOLVED change, no PR, no force, no reset. `main` remains unchanged at
`730702d772c56c3ec1150dce4a79f58e9afcb76d`.

# FIX5 — ConceptIdentity evidence immutability & QName binding evidence (R1, R2)

Fourth independent-review remediation of M3. Findings R1 and R2 were fixed under
FIX5. Only these two were in scope; M4/M5, production-valuation integration, SOLVED
status and a PR remain out of scope. M3 remains **NOT VERIFIED**. `main` stays at
`730702d772c56c3ec1150dce4a79f58e9afcb76d`.

## FIX5-R1 — ConceptIdentity must be genuinely immutable

**Root cause.** `ConceptIdentity` was declared `@dataclass(frozen=True)` and stored
`prefix_bindings` as the caller's mapping **by reference**. `frozen=True` only
blocks rebinding the attribute; it does not copy or freeze the referenced dict.
A caller could therefore keep the dict it passed and mutate it after a decision was
made, silently changing the identity, the stored `binding_evidence`, and the
`canonical_hash`/`fingerprint` of an already-returned `MappingDecision`. The
evidence of an `ACCEPTED` decision was not stable.

**Fix.** `ConceptIdentity.__post_init__` snapshots the bindings through
`_freeze_prefix_bindings`:

- `None` → `None` (no bindings supplied).
- A `Mapping` with all-string, non-blank keys/values → a read-only
  `MappingProxyType` over a **fresh** dict. The caller's dict is never retained.
- Anything else (non-mapping, non-string key/value, blank string, nested mapping
  value) → the `_INVALID_BINDINGS` sentinel, **stored, not raised**. `issues()`
  then refuses with `PREFIX_BINDING_INVALID` (the existing FIX-O code), so malformed
  input fails closed with a stable reason code and never raises an unhandled
  exception.

Because a `MappingProxyType` compares unequal to a plain `dict`, `__eq__`/`__hash__`
were made content-based via `_identity_field_tuple` (bindings normalised to a sorted
tuple). `as_dict()` returns a fresh, independent, JSON-safe copy every call. A
`MappingDecision` stores its source identity by value (frozen), so it no longer
depends on any caller-mutable object.

## FIX5-R2 — QName binding evidence must record the real source

**Root cause.** `qname_binding_evidence()` reported only the QName form and the
caller-supplied `prefix_binding`. For a standard-taxonomy prefix it never recorded
the actual registry namespace the resolver used, nor that the *registry* (not any
explicit binding) was the authoritative source. A matching explicit binding and the
registry were indistinguishable, and an expanded QName did not record its
`binding_source`.

**Fix.** `qname_binding_evidence()` now records, per form, the namespace the resolver
actually used and where it came from, derived only from the immutable identity:

- **expanded** — `effective_namespace` = the embedded URI; `binding_source =
  "expanded_qname"`; the embedded URI is authoritative and never replaced.
- **standard prefix** — `registry_namespace` and `effective_namespace` = the
  authoritative registry namespace; `binding_source = "standard_registry"`. An
  agreeing explicit binding is recorded separately as `explicit_corroboration`
  (never disguised as the sole source); a conflicting one is surfaced as
  `explicit_conflict` with both `expected_registry_namespace` and
  `conflicting_explicit_namespace`.
- **extension prefix** — `effective_namespace` = the explicit binding;
  `binding_source = "explicit_prefix_binding"`. Missing → `binding_source = None`,
  nothing manufactured.

All fields (`qname`, `qname_form`, `prefix`, `local_name`, `namespace`,
`effective_namespace`, `binding_source`, `registry_namespace`, `prefix_binding`) are
recorded for accepts **and** refusals, so `binding_evidence` is complete either way.

## FIX5 test coverage

- `tests/audit/test_t18_a03_m3_fix5_integrity.py` — 26 adversarial tests:
  - **A** mutate the caller's dict after identity creation → identity, binding
    evidence, and hash unchanged; equality/hash still content-based.
  - **B** mutate after `ACCEPTED` → status, source evidence, binding evidence and
    fingerprint unchanged.
  - **C** mutate after a `REFUSED` decision → reason codes, evidence and fingerprint
    unchanged.
  - **D** direct mutation of the internal mapping raises (`TypeError` /
    `AttributeError`), and the frozen dataclass blocks rebinding.
  - **E** mutating `as_dict()` output never changes the identity or a decision;
    each call returns a fresh, JSON-safe copy.
  - **F** malformed/nested/non-string/blank bindings (9 parametrised cases) fail
    closed with `PREFIX_BINDING_INVALID`, never raise; valid bindings are deep-frozen
    and not the caller's dict.
  - **R2** evidence records `standard_registry` / `explicit_prefix_binding` /
    `expanded_qname` sources, registry namespace, corroboration and conflict, and is
    present on refusals; evidence does not reflect post-validation mutation.
- `tests/audit/test_t18_a03_m3_fix5_mutations.py` — 3 patch-based mutation tests,
  each disabling one guard (snapshot/freeze, `as_dict` copy, registry evidence).

## FIX5 mutation verification (real source-level)

Each mutant was applied to the real `data/sec_concept_resolver.py`, the targeted
FIX5 tests failed, and the module was restored byte-identically (sha256
`477937e717f60fe92df599ca3058161c1d282730db52e9f7db9f1c1610470d66`):

- **Remove the snapshot/freeze** in `__post_init__` → 12 FIX5 tests fail (caller-dict
  mutation leaks into the identity, its evidence and its fingerprint).
- **Drop `registry_namespace` + `binding_source`** from standard-prefix evidence →
  3 FIX5 tests fail (`KeyError: 'binding_source'`).
- **Make `as_dict()` return the internal mapping instead of a fresh copy** → 4 FIX5
  tests fail (shared structure / non-JSON-safe / fingerprint not independent).

This is recorded separately from the patch/mock mutation suite; the two are not
conflated.

## FIX5 results

- M3 total: **288 passed** (259 after FIX4 + 26 FIX5 adversarial + 3 FIX5 mutation).
- M1 + M2: **184 passed**.
- Full suite: **3402 passed, 7 skipped, 1 error** — the error is the pre-existing,
  unrelated `scripts/test_phase1_refactoring.py::test_share_count`
  (`fixture 'ticker' not found`), untouched by FIX5. (The skip count differs from
  earlier sessions because this run used the CI-pinned venv
  `/workspace/telegram-stock-valuation-engine/.venv`, under which 18 previously
  skipped tests execute; the delta reconciles: 3355→3402 = +29 FIX5 +18 unskipped.)

## FIX5 regression confirmation (A–Q intact)

No prior rejection condition was weakened. All M3/FIX1/FIX2/FIX3/FIX4 suites pass
unchanged (288 = 259 + 29). FIX-A..Q guards — identity/definition binding, per-field
status, strict namespace, rule version, M2 runtime types/provenance, audit evidence,
target taxonomy, namespace-version binding, provenance taxonomy, target-version
authorisation, ambiguity evidence, deep immutability, expanded-QName binding,
extension source scope, mandatory extension prefix binding, explicit source-version
scope, and independent source/target versions — remain enforced.

## FIX5 scope confirmation

Touches only `data/sec_concept_resolver.py`, the FIX5 tests, and M3/agent-state
documentation. No M4/M5, no production valuation integration, no SOLVED change, no
PR, no force, no reset. `main` remains unchanged at
`730702d772c56c3ec1150dce4a79f58e9afcb76d`. M3 remains **NOT VERIFIED**, awaiting
independent review.

# FIX6 — Complete ConceptIdentity runtime immutability (finding S)

Fifth independent-review remediation of M3. Only finding S was in scope; M4/M5,
production-valuation integration, SOLVED status and a PR remain out of scope. M3
remains **NOT VERIFIED**. `main` stays at
`730702d772c56c3ec1150dce4a79f58e9afcb76d`.

## FIX6-S — ConceptIdentity was only partially immutable

**Root cause.** FIX5 froze `prefix_bindings`, but the other fields (`qname`,
`namespace`, `taxonomy`, `taxonomy_version`, `source_evidence_id`,
`source_sha256`, `is_extension`) were declared `str`/`bool` yet stored **whatever
runtime object the caller passed, by reference**. `@dataclass(frozen=True)` only
blocks rebinding; it does not copy or type-check a field. Two concrete defects
followed:

1. **Mutable reference retained.** A caller could pass a list/dict/object in a
   string field, mutate it after a decision was returned, and change that already
   returned REFUSED decision's evidence and fingerprint (`MappingDecision.source`
   is the same identity object).
2. **Silent coercion.** The FIX-H year-binding check compared
   `str(declared_version).strip()`, so a non-string `taxonomy_version` such as the
   integer `2023` passed validation (`str(2023).strip() == "2023"`) — a fail-open
   coercion. It also meant `hash(identity)` raised `TypeError` for unhashable
   fields, and `__eq__`/`as_dict()` could raise on hostile subclasses.

**Fix — strict validation + immutable snapshots.** `ConceptIdentity.__post_init__`
now snapshots every field:

- `_freeze_optional_str` — `None` stays `None`; a `str` (including a subclass) is
  normalised to an **exact** `str` via `str.__str__` (which copies the C-level
  representation without invoking an overridable `__str__`/`__eq__`/`__hash__`);
  any other runtime value (list, dict, int, bool, float, arbitrary object) becomes
  the `_INVALID` sentinel — **never coerced**.
- `_freeze_extension_flag` — an **exact** `bool` only; no truthiness coercion
  (`0`/`1`/`"true"`/`[]`/`{}`/a `bool` subclass all → `_INVALID`).
- `_freeze_prefix_bindings` — keys and values normalised to plain `str` as well.

`issues()` refuses a sentinel field with its existing stable code and never passes a
sentinel to a string parser:

| field | sentinel reason code |
| --- | --- |
| `qname` | `CONCEPT_QNAME_MALFORMED` |
| `namespace` | `NAMESPACE_INVALID` |
| `taxonomy` | `TAXONOMY_IDENTITY_MISSING` |
| `taxonomy_version` | `TAXONOMY_VERSION_MISMATCH` |
| `is_extension`, `source_evidence_id`, `source_sha256` | `MAPPING_PROVENANCE_INVALID` |

`__eq__`/`__hash__` operate on `_identity_field_tuple`, which is all-immutable by
construction, so they never raise (comparing to a non-identity returns
`NotImplemented`, i.e. `False`). `as_dict()` and `qname_binding_evidence()`
serialise sentinels to `null` and guard the (unhashable) sentinel in the taxonomy
lookup, so both are always JSON-safe. `MappingDecision` keeps the exact immutable
source identity used during validation and continues to deep-freeze caller-owned
nested evidence (FIX-L). No reason code was added; only existing codes are reused.

## FIX6 test coverage

- `tests/audit/test_t18_a03_m3_fix6_integrity.py` — 41 adversarial tests, groups
  A–I (mutable qname; mutable namespace; taxonomy/version independently, incl.
  non-string version never coerced; mutable provenance with no leaked reference;
  invalid `is_extension` with no truthiness and real bools still accepted;
  hash/equality never raise and are deterministic; accepted + refused decisions
  stable after mutating every input; serialization independence; hostile `str`
  subclasses normalised; `MappingDecision` source identity preserved).
- `tests/audit/test_t18_a03_m3_fix6_mutations.py` — 12 tests (5 patch-based, each
  disabling one guard).

## FIX6 mutation verification (real source-level)

Each mutant was applied to the real `data/sec_concept_resolver.py`, the targeted
FIX6 tests failed, and the module was restored byte-identically (sha256
`f12f0c4cb62c8121e65a0208ded00bfbfe927b692906a09ef78ed8d96e70ad67`):

- **Disable the string-field snapshot** (`_freeze_optional_str` → identity) →
  **26** FIX6 tests fail (mutable qname/namespace/taxonomy/version/provenance leak;
  non-string version coerced).
- **Coerce `is_extension` by truthiness** (`_freeze_extension_flag` → `bool`) →
  **10** FIX6 tests fail (`"false"`, `1`, `[]` … silently accepted).
- **Disable `MappingDecision` deep-freeze** (`__post_init__` → no-op) → **2** FIX6
  tests fail (caller-owned rule/evidence mutation changes a returned decision).

This is recorded separately from the patch/mock mutation suite; the two are not
conflated.

## FIX6 results

- M3 total: **341 passed** (288 after FIX5 + 41 FIX6 adversarial + 12 FIX6 mutation).
- M1 + M2: **184 passed**.
- Full suite: **3455 passed, 7 skipped, 1 error** — the error is the pre-existing,
  unrelated `scripts/test_phase1_refactoring.py::test_share_count`
  (`fixture 'ticker' not found`), untouched by FIX6. (Delta vs FIX5's 3402 is +53,
  exactly the new FIX6 tests.)

## FIX6 regression confirmation (A–R intact)

No prior rejection condition was weakened. All M3/FIX1–FIX5 suites pass unchanged
(341 = 288 + 53). The A–R guarantees — identity/definition binding, per-field
status, strict namespace/taxonomy, source+target version authorisation, M2 runtime
types/provenance, ambiguity evidence, deep-immutable decision evidence, expanded
QName binding, extension prefix + source scope, independent source/target versions,
prefix-binding snapshot and real QName binding source — remain enforced. Real
`bool` values for `is_extension` and all valid string fields are still accepted
(regression guards in group E and the M3 suites).

## FIX6 scope confirmation

Touches only `data/sec_concept_resolver.py`, the FIX6 tests, and M3/agent-state
documentation. No M4/M5, no production valuation integration, no SOLVED change, no
PR, no force, no reset. `main` remains unchanged at
`730702d772c56c3ec1150dce4a79f58e9afcb76d`. M3 remains **NOT VERIFIED**, awaiting
independent review of the complete A–S guarantee.

---

# FIX7 — ConceptDefinition.taxonomy_version runtime-type integrity (finding T)

## FIX7-T — the defect

FIX6 hardened `ConceptIdentity` so a non-string `taxonomy_version` is snapshotted
to a sentinel and refused. But `ConceptDefinition` was left untouched: its
`taxonomy_version` was a plain `Any` field, and every comparison that involved it
coerced with `str()`:

- `_namespace_version_binding` — `str(declared_version).strip() != parsed.version`
- `_bind_source_identity` — `str(src_id.taxonomy_version) != str(src_def.taxonomy_version)`
- `_compare_fields` — `str(src.taxonomy_version) != str(tgt.taxonomy_version)`
- `_rule_version_binding` — `str(r.taxonomy_version) != str(src_id.taxonomy_version)`
- `_extension_source_scope_codes` — `str(rule_version) != str(src_id.taxonomy_version)`
- `_extension_target_version_licensed` — `str(tgt_def.taxonomy_version).strip()`
- `resolve_concept` target authorization — `str(tgt_def.taxonomy_version) != str(src_id.taxonomy_version)`
  and the accept-path rule filter.

Consequence: `ConceptDefinition(taxonomy_version=2023)` (an `int`) stringified to
`"2023"` and compared equal to the identity's `"2023"`, so a malformed runtime
type resolved to `EXACT`/`ACCEPTED`. A `list`, `dict`, `float`, `bool` or arbitrary
object could equally masquerade as a version, and `as_dict()` emitted non-JSON-safe
values (a raw list/dict in the audit evidence).

## FIX7-T — the fix

- **Construction-time snapshot.** `ConceptDefinition.__post_init__` now stores
  `taxonomy_version` as an exact `str`/`None` or the `_INVALID` sentinel via
  `_freeze_optional_str` (the same helper FIX6 added for `ConceptIdentity`; it uses
  `str.__str__` so a hostile `str` subclass cannot override normalisation). No
  caller reference is retained and nothing is coerced through `str()`.
- **Fail-closed `issues()`.** A sentinel version is refused with
  `CONCEPT_DEFINITION_INVALID` for any taxonomy; a standard taxonomy still requires
  a present version (`TAXONOMY_VERSION_MISSING`). Never raises.
- **No coercion in any comparison.** Every `str()` around a version was replaced by
  exact equality on validated values. `_namespace_version_binding` gains a
  `malformed_code` parameter (source definition → `CONCEPT_DEFINITION_INVALID`,
  target → `CONCEPT_DEFINITION_INVALID`) and compares by exact string equality
  (retaining the pre-existing whitespace strip). `_compare_fields` reports
  `src=invalid`/`tgt=invalid` in its status map and refuses malformed versions
  before any equality test. `resolve_concept` adds an explicit malformed-target
  refusal ahead of the missing-version check so a list/dict/int is reported as
  malformed rather than merely absent.
- **JSON-safe serialization.** `ConceptDefinition.as_dict()` serialises the
  sentinel to `null`, so every decision snapshot and fingerprint is JSON-safe for
  any malformed input.

No reason code was added; only existing codes (`CONCEPT_DEFINITION_INVALID`,
`TAXONOMY_VERSION_MISSING`, `TAXONOMY_VERSION_MISMATCH`,
`IDENTITY_DEFINITION_VERSION_MISMATCH`, `NAMESPACE_VERSION_MISMATCH`,
`RULE_SOURCE_VERSION_MISMATCH`, `MAPPING_RULE_VERSION_MISMATCH`) are reused.

## FIX7 test coverage

- `tests/audit/test_t18_a03_m3_fix7_integrity.py` — 59 adversarial tests, groups
  A–H: standard source and target definitions each independently refuse every
  malformed type (`2023`, `2023.0`, `True`, `["2023"]`, `{"v":"2023"}`, `object()`);
  identity/definition binding only accepts an exact matching string; namespace-year
  binding is exact; source/target comparison never stringifies (two `int 2023`
  sides do not compare equal); extension scope is preserved for both
  version-independent and exact-version rules and the independent source/target
  version axes are kept; refusal evidence is stable after caller mutation; and
  serialization never raises and never leaks the malformed value.
- `tests/audit/test_t18_a03_m3_fix7_mutations.py` — 4 patch-based mutation tests,
  each disabling one FIX-T guard (version snapshot, namespace-year type check,
  compare-fields equality, target-version licensing) with the upstream snapshot
  bypassed so the specific downstream guard is shown load-bearing in isolation.

## FIX7 mutation verification (real source-level)

Each mutant was applied to the real `data/sec_concept_resolver.py`, the targeted
FIX7 suites failed, and the module was restored byte-identically (sha256
`0a9fbdf8422afd22a6c2d587cd8392cff06b1e8613e868d1affe08b7b3f1352d`):

- **Disable the `ConceptDefinition` version snapshot** (`__post_init__` → no-op) →
  **16** FIX7 tests fail (list/dict/int retained and never refused).
- **Reintroduce `str()` coercion in `_namespace_version_binding`** (drop the strict
  type check) → **1** FIX7 test fails (int `2023` matches `/2023`).
- **Reintroduce `str()` coercion in `_compare_fields`** → **2** FIX7 tests fail
  (two `int 2023` sides compare equal).
- **Reintroduce the original finding-T defect** (snapshot via `str()`) → **32**
  FIX7 tests fail.

This is recorded separately from the patch/mock mutation suite; the two are not
conflated.

## FIX7 results

- M3 total: **404 passed** (341 after FIX6 + 59 FIX7 adversarial + 4 FIX7 mutation).
- M1 + M2: **184 passed**.
- Full suite: **3516 passed, 7 skipped** (`tests/`); the pre-existing, unrelated
  `scripts/test_phase1_refactoring.py::test_share_count` collection error remains
  unchanged (`fixture 'ticker' not found`), untouched by FIX7. (Delta vs FIX6's
  3455 is +61, the new FIX7 tests.)

## FIX7 regression confirmation (A–S intact)

No prior rejection condition was weakened. All M3/FIX1–FIX6 suites pass unchanged
(404 = 341 + 63). The A–S guarantees remain enforced, including FIX6's
`ConceptIdentity` immutability. Real `bool` `is_extension`, valid string versions,
extension exact-version scope (e.g. source `2022` → target `2023`), and
version-independent scope are all still accepted (regression guards in group F and
the M3 suites).

## FIX7 scope confirmation

Touches only `data/sec_concept_resolver.py`, the FIX7 tests, and M3/agent-state
documentation. No M4/M5, no production valuation integration, no SOLVED change, no
PR, no force, no reset. `main` remains unchanged at
`730702d772c56c3ec1150dce4a79f58e9afcb76d`. M3 remains **NOT VERIFIED**, awaiting
independent review of the complete A–T guarantee.

---

# M3 INDEPENDENT AUDIT — ROLE B + ROLE C ACCEPTANCE (T18-A03-M5 entry-gate)

Status: **M3 VERIFIED — INDEPENDENT AUDIT (ROLE B) AND FINAL ACCEPTANCE (ROLE C) PASSED.**

This record closes the M3 entry gate that blocked T18-A03-M5. It was produced by an
independent audit that drove only the real public API (`data.sec_concept_resolver`)
from the outside and did not rely on the implementation report or the existing M3
unit tests for its verdict.

**Module under audit (unchanged by the audit):**
`data/sec_concept_resolver.py` sha256 =
`0a9fbdf8422afd22a6c2d587cd8392cff06b1e8613e868d1affe08b7b3f1352d`.

**Role B (independent adversarial audit) — PASSED.** 48-case independent probe
(identity, authorization, evidence integrity, adversarial runtime inputs,
fail-closed) all pass; no BLOCKER/HIGH/MEDIUM. M3 suite 404 passed at audit start.

**Role C (final acceptance) — PASSED.** Independently re-derived representative
mutations (killed), audited production behavior of the public API (7/7), and
verified the one remediation below. No BLOCKER/HIGH/MEDIUM.

**Mutation testing (12 classes, disposable worktree, real suite, restored
byte-identical each time):** 10 killed; 2 (M1 exact-qname→local-name, M3
field-level taxonomy-version compare) are provably EQUIVALENT (unreachable because
`_bind_source_identity` forces source-id/source-def version equality and step-6
forces target equality; fuzzed 12+27 cases with identical status). **1 real gap
found and remediated:** removing the runtime-type guard in `MappingEvidence.issues()`
(M10) let a duck-typed object mimicking `ConceptIdentity` be accepted as EXACT while
the whole suite still passed. Remediated by adding
`test_e_mapping_evidence_rejects_duck_typed_source_identity`
(`tests/audit/test_t18_a03_m3_fix1_integrity.py`), which fails under M10 and passes
on the real code. No production code changed. M3 suite 404 → 405.

**Evidence:** `.agent_tmp/t18-a03-m5/` — `role_b_m3_probe.py`,
`m3_mutation_harness.py`, `CHECKPOINT.phaseB.md` … `CHECKPOINT.phaseD.md`.

**Scope discipline:** M3 remains a concept-identity layer; it does not decide PIT
eligibility, assemble a snapshot, or integrate with production valuation. No
SOLVED-decision logic changed. `main` unchanged.
