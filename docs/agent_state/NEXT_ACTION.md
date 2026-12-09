# NEXT ACTION

**CURRENT TASK:** T18-A03-M3-FIX3 complete (QName namespace binding + extension
source scope, findings M, N) — awaiting independent review before any M4 work.

**LAST VERIFIED STATE:** full suite `3317 passed, 25 skipped, 0 failures`. M3/FIX3
adds 35 adversarial + 7 mutation tests to the FIX2 total; M3 total = **223
passed** (181 + 42). All three FIX3 guards source-mutation-verified load-bearing;
module restored byte-identical (sha256 `84b10c7…`). M1+M2 = 184 passed. M1 = 69
unit + 11 mutation. M2 = 90 adversarial + 14 mutation.

**TESTS COMPLETED:** Baseline, T01–T12, RES-01..05, T16 audit, T17 re-audit,
T18-A02, T18-A03-M1, T18-A03-M2, T18-A03-M2-FIX1, T18-A03-M3, T18-A03-M3-FIX1,
T18-A03-M3-FIX2, T18-A03-M3-FIX3. All PASS.

**KNOWN FAILURES:** none.

**GITHUB STATUS:** pushed to `agent/reverse-dcf-stress-test`. The docs commit
cannot embed its own SHA, so the actual branch tip =
`git ls-remote origin refs/heads/agent/reverse-dcf-stress-test` (verified after
push). No PR opened, `main` untouched at
`730702d772c56c3ec1150dce4a79f58e9afcb76d`.

**NEXT ACTION:** independent review of the T18-A03-M3-FIX3 concept resolver
(`docs/audit/T18_A03_M3_CONCEPT_RESOLVER.md` §FIX3, `data/sec_concept_resolver.py`,
`tests/audit/test_t18_a03_m3_fix3_*.py`). Do **not** begin M4/M5 until that review
passes.

**ACCEPTANCE CRITERIA MET:** every suite has a report under
`reports/stress_tests/` (or `docs/audit/`); every mutated guard is caught by a
test (verified by source mutation for all FIX3 guards (M1/M2/M3 history as recorded)); false-SOLVED count is 0
(M2 touches no SOLVED logic).

---

## Update — Session 18 (T18-A03-M3 complete, awaiting review)

**TASK:** T18-A03-M3 SEC concept resolver — **DONE**, awaiting independent review.

- Module `data/sec_concept_resolver.py` (stdlib only; imported by no production
  module). Fail-closed concept identity: versioned rule + structural proof
  (period type, unit, dimensions, balance, data type, taxonomy version,
  namespace); name/label similarity never maps; extensions never auto-promote;
  ambiguity never first-picked; conflicting evidence refused; 22 reason codes.
  M2 bridge `concept_identity_from_observation` refuses any M2-rejected fact.
- Tests: 48 adversarial/positive/determinism + 9 mutation (9/9); all 9 guards
  source-mutation-verified load-bearing. M3 total 57.
- Full suite: 3153 passed, 25 skipped, 1 pre-existing unrelated script error.

**GITHUB STATUS:** pushed to `agent/reverse-dcf-stress-test`; module commit
`c5c07af`, tests commit `254d8e8`, plus this docs commit (tip via
`git ls-remote`). No PR, `main` untouched at
`730702d772c56c3ec1150dce4a79f58e9afcb76d`.

**NEXT ACTION:** independent review of T18-A03-M3
(`docs/audit/T18_A03_M3_CONCEPT_RESOLVER.md`, `data/sec_concept_resolver.py`,
`tests/audit/test_t18_a03_m3_concept_resolver*.py`). On approval, begin T18-A03-M4
(PIT cutoff resolver) only. Do NOT start M4–M5 in the same batch; stop after M3
until reviewed.

---

## Update — Session 18 (T18-A03-M3-FIX1 complete, awaiting review)

**TASK:** T18-A03-M3-FIX1 SEC concept-resolver integrity remediation — **DONE**,
awaiting independent review. M3 was **not** verified; only the six independent
review findings were fixed.

- FIX-A identity/definition binding (`_bind_source_identity`).
- FIX-B per-field explicit status, missing ≠ compatible (`_compare_fields`).
- FIX-C strict namespace/host/taxonomy validation (`_parse_namespace`,
  `_taxonomy_for_namespace`).
- FIX-D mapping-rule taxonomy/version binding (`_rule_version_binding`).
- FIX-E real M2 runtime-type validation (`_m2_runtime_types_ok`).
- FIX-F complete deterministic audit evidence (`MappingDecision`).
- Tests: 48 original adversarial (assertions unchanged; fixtures completed) + 9
  original mutation (retargeted) + 62 new adversarial + 8 new mutation. All six
  guards source-mutation-verified (real source edited → targeted test failed →
  module restored byte-identical, sha256 `3231495…`).
- Full suite: 3223 passed, 25 skipped, 1 pre-existing unrelated script error.

**GITHUB STATUS:** pushed to `agent/reverse-dcf-stress-test` (tip via
`git ls-remote`). No PR, `main` untouched at
`730702d772c56c3ec1150dce4a79f58e9afcb76d`.

**NEXT ACTION:** independent review of T18-A03-M3-FIX1
(`docs/audit/T18_A03_M3_CONCEPT_RESOLVER.md` §FIX1, `data/sec_concept_resolver.py`,
`tests/audit/test_t18_a03_m3_*.py`). On approval, begin T18-A03-M4 (PIT cutoff
resolver) only. Do NOT start M4–M5 in the same batch; stop after M3-FIX1 until
reviewed.

---

## Update — Session 18 (T18-A03-M3-FIX2 complete, awaiting review)

**TASK:** T18-A03-M3-FIX2 taxonomy and evidence integrity — **DONE**, awaiting
independent review. M3 remains **NOT VERIFIED**; only findings FIX-G..L fixed.

- FIX-G target taxonomy identity mandatory (`_target_taxonomy_codes`).
- FIX-H namespace year bound to declared version, source and target
  (`_namespace_version_binding`).
- FIX-I M2 provenance taxonomy bound to caller taxonomy (`_provenance_taxonomy_codes`).
- FIX-J extension→standard target-version licensing
  (`MappingRule.target_taxonomy_version`, `_extension_target_version_licensed`).
- FIX-K complete, order-stable ambiguity evidence (candidates + definitions +
  rules).
- FIX-L deep-frozen, independently-serialized audit evidence.
- Tests: 43 new adversarial + 11 new mutation. M3 total 181; M1+M2 184. Full suite
  3275 passed, 25 skipped, 0 failures. All six FIX2 guards source-mutation-verified
  (module restored byte-identical, sha256 `12191213…`).

**GITHUB STATUS:** pushed to `agent/reverse-dcf-stress-test` (tip via
`git ls-remote`). No PR, `main` untouched at
`730702d772c56c3ec1150dce4a79f58e9afcb76d`.

**NEXT ACTION:** independent review of T18-A03-M3-FIX2
(`docs/audit/T18_A03_M3_CONCEPT_RESOLVER.md` §FIX2, `data/sec_concept_resolver.py`,
`tests/audit/test_t18_a03_m3_fix2_*.py`). On approval, begin T18-A03-M4 (PIT cutoff
resolver) only. Do NOT start M4–M5 in the same batch; stop after M3-FIX2 until
reviewed.

---

## Update — Session 18 (T18-A03-M3-FIX4 complete, awaiting review)

**TASK:** T18-A03-M3-FIX4 extension prefix binding & version scope — **DONE**,
awaiting independent review. M3 remains **NOT VERIFIED**; only findings O, P, Q
fixed. No M4/M5, no production-valuation integration, no SOLVED change, no PR.

- **FIX-O** — an extension/unknown-taxonomy prefix QName now requires an explicit
  `prefix → namespace` binding. Missing → `PREFIX_BINDING_MISSING`; conflicting →
  `PREFIX_BINDING_CONFLICT`; malformed container/non-string → `PREFIX_BINDING_INVALID`
  (new). Standard taxonomies keep the registry binding; an expanded QName needs no
  binding. `concept_identity_from_observation` gains a validated `prefix_bindings`
  parameter and can no longer manufacture a binding.
- **FIX-P** — every extension source rule must carry an explicit version scope:
  exact-version match, or `source_version_independent=True` (real `bool`; a non-bool
  fails closed as `MAPPING_RULE_INVALID`). Missing → `RULE_SOURCE_SCOPE_MISSING`;
  contradictory (independent + pinned version) → `RULE_SOURCE_SCOPE_CONTRADICTORY`
  (new).
- **FIX-Q** — the forced source==target version equality now applies only to a
  standard source; an extension→standard mapping authorises the source version via
  FIX-N/FIX-P and the target version via FIX-J, so the two need not be equal.
  Standard sources keep the strict equality requirement.

Tests: 32 new adversarial + 4 new mutation. M3 + FIX4 total **259 passed**; M1+M2
184 passed. Full suite **3355 passed, 25 skipped, 1 error** — the error is the
pre-existing unrelated `scripts/test_phase1_refactoring.py::test_share_count`
(`fixture 'ticker' not found`). All three FIX4 guards source-mutation-verified
load-bearing (real source edited → targeted test failed → module restored
byte-identically, sha256 `1748a79d10ca398e9fda3530745c281b5381258ec80021810aa6f46e35eeecde`).

**GITHUB STATUS:** pushed to `agent/reverse-dcf-stress-test` (tip via
`git ls-remote`). No PR, `main` untouched at
`730702d772c56c3ec1150dce4a79f58e9afcb76d`.

**NEXT ACTION:** independent review of T18-A03-M3-FIX4
(`docs/audit/T18_A03_M3_CONCEPT_RESOLVER.md` §FIX4, `data/sec_concept_resolver.py`,
`tests/audit/test_t18_a03_m3_fix4_*.py`). On approval, begin T18-A03-M4 (PIT cutoff
resolver) only. Do NOT start M4–M5 in the same batch; stop after M3-FIX4 until
reviewed.

---

## Update — Session 18 (T18-A03-M3-FIX5 complete, awaiting review)

**TASK:** T18-A03-M3-FIX5 ConceptIdentity evidence immutability & QName binding
evidence — **DONE**, awaiting independent review. M3 remains **NOT VERIFIED**;
only findings R1, R2 fixed. No M4/M5, no production-valuation integration, no
SOLVED change, no PR.

- **FIX-R1** — `ConceptIdentity` snapshots `prefix_bindings` at construction into a
  deep-frozen `MappingProxyType` over a fresh dict; the caller's dict is never
  retained, so post-construction mutation cannot change the identity, its binding
  evidence, its fingerprint, or any decision. Malformed bindings are stored as an
  invalid sentinel and fail closed (`PREFIX_BINDING_INVALID`), never raised.
  `as_dict()` returns a fresh JSON-safe copy; `__eq__`/`__hash__` are content-based.
- **FIX-R2** — `qname_binding_evidence()` records the namespace the resolver actually
  used and its source (`standard_registry` / `explicit_prefix_binding` /
  `expanded_qname`), plus `registry_namespace`, `effective_namespace`, `prefix`,
  `local_name`, `explicit_corroboration`, `explicit_conflict` — derived from the
  immutable identity, never re-read from caller data.

Tests: 26 new adversarial + 3 new mutation. M3 total **288 passed**; M1+M2 184
passed. Full suite **3402 passed, 7 skipped, 1 error** — the error is the
pre-existing unrelated `scripts/test_phase1_refactoring.py::test_share_count`
(`fixture 'ticker' not found`). Three real source-level mutants were each killed
(remove snapshot/freeze → 12 fail; drop registry evidence → 3 fail; leak internal
mapping from as_dict → 4 fail); module restored byte-identically (sha256
`477937e717f60fe92df599ca3058161c1d282730db52e9f7db9f1c1610470d66`).

**GITHUB STATUS:** pushed to `agent/reverse-dcf-stress-test`. No PR, `main`
untouched at `730702d772c56c3ec1150dce4a79f58e9afcb76d`.

**NEXT ACTION:** independent review of T18-A03-M3-FIX5
(`docs/audit/T18_A03_M3_CONCEPT_RESOLVER.md` §FIX5, `data/sec_concept_resolver.py`,
`tests/audit/test_t18_a03_m3_fix5_*.py`). Do NOT begin FIX6 or M4/M5 until reviewed.

---

## Update — Session 19 (T18-A03-M3-FIX6 complete, awaiting review)

**TASK:** T18-A03-M3-FIX6 complete ConceptIdentity runtime immutability (finding S)
— **DONE**, awaiting independent review. M3 remains **NOT VERIFIED**; only finding S
fixed. No M4/M5, no production-valuation integration, no SOLVED change, no PR.

- Every `ConceptIdentity` field is snapshotted at construction to an immutable
  validated value or `_INVALID`; malformed runtime values fail closed with stable
  codes and never raise; `as_dict`/`qname_binding_evidence` are JSON-safe;
  `__eq__`/`__hash__` never raise; `MappingDecision` keeps the exact immutable
  source identity and deep-freezes caller evidence.

Tests: 41 adversarial (A–I) + 12 mutation. M3 total **341 passed**; M1+M2 184;
full suite **3455 passed, 7 skipped, 1 error** (pre-existing unrelated
`scripts/test_phase1_refactoring.py::test_share_count`). Three real source-level
mutants killed; module restored byte-identically (sha256 `f12f0c4c…`).

**GITHUB STATUS:** pushed to `agent/reverse-dcf-stress-test`. No PR, `main`
untouched at `730702d772c56c3ec1150dce4a79f58e9afcb76d`.

**NEXT ACTION:** independent review of T18-A03-M3-FIX6
(`docs/audit/T18_A03_M3_CONCEPT_RESOLVER.md` §FIX6, `data/sec_concept_resolver.py`,
`tests/audit/test_t18_a03_m3_fix6_*.py`). Do NOT begin FIX7 or M4/M5 until reviewed.

---

## Update — Session 20 (T18-A03-M3-FIX7 complete, awaiting review)

**TASK:** T18-A03-M3-FIX7 ConceptDefinition.taxonomy_version runtime-type integrity
(finding T) — **DONE**, awaiting independent review. M3 remains **NOT VERIFIED**;
only finding T fixed. No M4/M5, no production-valuation integration, no SOLVED
change, no PR.

- `ConceptDefinition.__post_init__` snapshots `taxonomy_version` to an exact
  `str`/`None` or `_INVALID`; a malformed version (int, float, bool, list, dict,
  object, hostile `str` subclass) is refused as `CONCEPT_DEFINITION_INVALID` and
  never coerced. All `str()` version comparisons replaced by exact equality;
  `as_dict()` serialises the sentinel to `null`.

Tests: 59 adversarial (A–H) + 4 mutation. M3 total **404 passed**; M1+M2 184; full
suite **3516 passed, 7 skipped** (pre-existing unrelated
`scripts/test_phase1_refactoring.py::test_share_count` unchanged). Four real
source-level mutants killed; module restored byte-identically (sha256 `0a9fbdf8…`).

**GITHUB STATUS:** pushed to `agent/reverse-dcf-stress-test`. No PR, `main`
untouched at `730702d772c56c3ec1150dce4a79f58e9afcb76d`.

**NEXT ACTION:** independent review of T18-A03-M3-FIX7
(`docs/audit/T18_A03_M3_CONCEPT_RESOLVER.md` §FIX7, `data/sec_concept_resolver.py`,
`tests/audit/test_t18_a03_m3_fix7_*.py`). Do NOT begin M4/M5 until the complete
A–T review passes.

---

## Update — Session 21 (T18-A03-M4 complete, awaiting review)

**TASK:** T18-A03-M4 PIT cutoff resolver — **IMPLEMENTATION COMPLETE — AWAITING
INDEPENDENT REVIEW.** Independent fail-closed eligibility layer; no production
valuation/SOLVED change, no M5, no PR.

- Module `data/pit_cutoff_resolver.py`; 85 adversarial + 8 mutation tests; 8/8
  real source-level mutants killed (module restored byte-identically, sha256
  `4e0a2e41…`). Full suite 3609 passed, 7 skipped; M2+M3 regression 508 passed.

**GITHUB STATUS:** pushed to `agent/reverse-dcf-stress-test` (source `8e84953`,
tests `5e0a99b`, plus this docs commit; actual tip = `git ls-remote`). No PR,
`main` untouched at `730702d772c56c3ec1150dce4a79f58e9afcb76d`.

**NEXT ACTION:** independent review of T18-A03-M4
(`docs/audit/T18_A03_M4_CUTOFF_RESOLVER.md`, `data/pit_cutoff_resolver.py`,
`tests/audit/test_t18_a03_m4_*.py`). Do NOT begin M5 until M4 review passes.

---

## Update — Session 22 (T18-A03-M4-FIX1 complete, awaiting review)

**TASK:** T18-A03-M4-FIX1 — M3 identity binding + strict runtime types.
**FIX1 IMPLEMENTATION COMPLETE — AWAITING INDEPENDENT REVIEW.** No M5.

- F1 binds `MappingDecision` source identity to the observation; F2 removes
  truthiness coercion for M2/M3. 121 M4 tests pass; 4/4 real source-level FIX1
  mutants killed (module restored byte-identically, sha256 `c0004aae…`).

**NEXT ACTION:** independent review of FIX1
(`docs/audit/T18_A03_M4_CUTOFF_RESOLVER.md` §FIX1, `data/pit_cutoff_resolver.py`,
`tests/audit/test_t18_a03_m4_*.py`). Do NOT begin M5 or claim M4 VERIFIED until
review passes.

---

## Update — Session 23 (T18-A03-M4-FIX2 complete, awaiting review)

**TASK:** T18-A03-M4-FIX2 — validate complete M3 authorization evidence (F1),
refuse unprovable taxonomy/namespace identity (F2), enforce M2 eligibility/code
consistency (F3).
**FIX2 IMPLEMENTATION COMPLETE — AWAITING INDEPENDENT REVIEW.** No M5.

- F1 replays each EXACT/ACCEPTED decision's stored evidence through M3's
  `resolve_concept`; acceptance needs an accepted, code-free replay that matches
  target/status and reproduces `as_dict()` exactly (else
  `CONCEPT_MAPPING_UNAUTHORIZED`). F2 requires an explicit provenance taxonomy;
  F3 enforces `eligible == (codes is empty)`. 145 M4 tests pass; 4/4 real
  source-level FIX2 mutants killed (module restored byte-identically, sha256
  `0255c82e…`).

**NEXT ACTION:** independent review of FIX2
(`docs/audit/T18_A03_M4_CUTOFF_RESOLVER.md` §FIX2, `data/pit_cutoff_resolver.py`,
`tests/audit/test_t18_a03_m4_*.py`). Do NOT begin M5 or claim M4 VERIFIED until
review passes.

---

## Update — Session 24 (T18-A03-M4-FIX3 complete, awaiting review)

**TASK:** T18-A03-M4-FIX3 — wire M3 authorization evidence into the production
eligibility path.
**FIX3 IMPLEMENTATION COMPLETE — AWAITING INDEPENDENT REVIEW.** No M5.

- F1: authorization result + detail preserved in the verdict, `checks`, and the
  fingerprint payload; authorizer wrapped to fail closed on raise; snapshot path
  authorizes each observation independently; `require_concept_mapping=False`
  cannot bypass. F2: group N (13 public-resolver tests) + mutants m17–m19 prove
  the guard is load-bearing on the public path (incl. call-count and patched
  false/raise). M4 161 passed; 3/3 real source-level FIX3 mutants killed (module
  restored byte-identically, sha256 `e264e2ab…`).

**NEXT ACTION:** independent review of FIX3
(`docs/audit/T18_A03_M4_CUTOFF_RESOLVER.md` §FIX3, `data/pit_cutoff_resolver.py`,
`tests/audit/test_t18_a03_m4_*.py`). Do NOT begin M5 or claim M4 VERIFIED until
review passes.

---

## Update — Session 25 (T18-A03-M4-FIX4 complete, awaiting review)

**TASK:** T18-A03-M4-FIX4 — preserve M3 authorization evidence across every
post-authorization verdict.
**FIX4 IMPLEMENTATION COMPLETE — AWAITING INDEPENDENT REVIEW.** No M5.

- All 11 downstream `_refuse_verdict()` calls (after identity binding) now route
  through a local `refuse()` closure that defaults `mapping_identity`, so every
  post-authorization refusal carries `mapping_authorized`, detail, identity
  binding, source identity, `checks.mapping_authorization`, and the payload/
  fingerprint. No-mapping path unchanged (no fabricated evidence). Group O (12
  public-resolver tests) + supplementary guards m20–m23; 5/5 real source-level
  FIX4 mutants killed (module restored byte-identically, sha256 `7ea49414…`).

**NEXT ACTION:** independent review of FIX4
(`docs/audit/T18_A03_M4_CUTOFF_RESOLVER.md` §FIX4, `data/pit_cutoff_resolver.py`,
`tests/audit/test_t18_a03_m4_*.py`). Do NOT begin M5 or claim M4 VERIFIED until
review passes.

---

## Update — Session 26 (T18-A03-M4-FIX4-FIX1 complete, awaiting review)

**TASK:** T18-A03-M4-FIX4-FIX1 — isolate authorization evidence in the fingerprint
test. **FIX4-FIX1 IMPLEMENTATION COMPLETE — AWAITING INDEPENDENT REVIEW.** No M5.
Test-only.

- Rewrote `test_o_fingerprint_changes_with_authorization_evidence` to build a
  `dataclasses.replace()` twin identical in every field except `mapping_authorized`
  / `mapping_authorization_detail`; asserts non-authorization fields + `as_dict()`
  entries equal, authorization fields differ and are exposed, and `fingerprint()`
  differs. Negative control: payload without the fields → fingerprints collide.
- Real source-level proof: deleting the two fields from
  `PitObservationVerdict._payload` makes the test fail; module restored
  byte-identically (sha256 `7ea49414…`).
- Added `test_o_floor_unresolvable_preserves_authorization` for the real
  `floor_utc is None` → `AVAILABILITY_UNRESOLVABLE` branch.
- M4 **178 passed**; M2+M3 **508 passed**. No production change.

**NEXT ACTION:** independent review of FIX4-FIX1
(`docs/audit/T18_A03_M4_CUTOFF_RESOLVER.md` §FIX4-FIX1,
`tests/audit/test_t18_a03_m4_cutoff_integrity.py`). Do NOT begin M5 or claim M4
VERIFIED until review passes.

---

## Update — Session 27 (T18-A03-M4-FIX4-FIX2 complete, awaiting review)

**TASK:** T18-A03-M4-FIX4-FIX2 — snapshot fail-closed remediation of the two
blockers found by the T18-A03-M4 final independent audit.
**FIX4-FIX2 IMPLEMENTATION COMPLETE — AWAITING INDEPENDENT REVIEW.** No M5.

- B1: empty snapshot now REFUSED `NO_OBSERVATIONS` (was INELIGIBLE with no codes).
- B2: removed the `cutoff_utc is not None` grouping gate so invalid-cutoff keyed
  verdicts are preserved (REFUSED, evidence retained) instead of dropped.
- Aggregate contract unchanged; not redefined.
- Group P (10 public-API tests); mutations S1–S6 real source-level all killed,
  module restored byte-identical (`aec42e2c…`).
- M4 **188 passed**; M2+M3 **508 passed**; full **3706 passed / 7 skipped / 1
  pre-existing error**.

**NEXT ACTION:** independent review of FIX4-FIX2
(`docs/audit/T18_A03_M4_CUTOFF_RESOLVER.md` §FIX4-FIX2,
`data/pit_cutoff_resolver.py`, group P in
`tests/audit/test_t18_a03_m4_cutoff_integrity.py`). Do NOT begin M5 or claim M4
VERIFIED until review passes.

---

## Update — Session 28 (T18-A03-M4-FIX4-FIX2-FIX1 complete, awaiting review)

**TASK:** T18-A03-M4-FIX4-FIX2-FIX1 — invalid-cutoff M2/M3 evidence preservation.
**FIX4-FIX2-FIX1 IMPLEMENTATION COMPLETE — AWAITING INDEPENDENT REVIEW.** No M5.

- `_refuse_invalid_cutoff()` now preserves real M2/M3 evidence on the invalid-
  cutoff path (previously returned before M2/M3 validation). Real `m2_eligible`
  and `m2_codes`; M3 authorization replay (True/False/None = success/executed-
  failure/not-run) and identity binding (True/False/None). Valid-cutoff path
  unchanged.
- Group Q (15 public-API tests incl. fingerprint change + negative control) +
  updated group P auth test. Mutations M1–M5 real source-level, all killed,
  module restored byte-identical (`125a4f27…`).
- M4 **203 passed**; M2+M3 **508 passed**; full **3721 passed / 7 skipped / 1
  pre-existing error**.

**NEXT ACTION:** independent review of FIX4-FIX2-FIX1
(`docs/audit/T18_A03_M4_CUTOFF_RESOLVER.md` §FIX4-FIX2-FIX1,
`data/pit_cutoff_resolver.py` `_refuse_invalid_cutoff`, group Q in
`tests/audit/test_t18_a03_m4_cutoff_integrity.py`). Do NOT begin M5 or claim M4
VERIFIED until review passes.

---

## Update — Session 29 (T18-A03-M4-FIX4-FIX2-FIX1-FIX1 complete, awaiting review)

**TASK:** T18-A03-M4-FIX4-FIX2-FIX1-FIX1 — invalid-cutoff rejection-code
completeness. **FIX4-FIX2-FIX1-FIX1 IMPLEMENTATION COMPLETE — AWAITING INDEPENDENT
REVIEW.** No M5.

- `_refuse_invalid_cutoff()` now emits the same M2/M3 rejection codes as the
  valid-cutoff path: `M2_REFUSED` (M2 ineligible), `CONCEPT_MAPPING_NOT_ACCEPTED`
  (M3 AMBIGUOUS/REFUSED), and `CONCEPT_MAPPING_MISSING` (no mapping when
  `require_concept_mapping`). New `require_concept_mapping` param wired from the
  call site. True/False/None, identity binding, strict validation, and the
  valid-cutoff path unchanged.
- Group R (12 public-API incl. fingerprint change + negative control). Mutations
  M1–M4 real source-level, all killed, module restored byte-identical
  (`046784f8…`).
- M4 **215 passed**; M2+M3 **508 passed**; full **3733 passed / 7 skipped / 1
  pre-existing error**.

**NEXT ACTION:** fresh independent audit of REM-M4-A-E
(`docs/audit/T18_A03_M4_CUTOFF_RESOLVER.md` §REM-M4-A-E,
`data/pit_cutoff_resolver.py`, groups S/T/U/V/W in
`tests/audit/test_t18_a03_m4_cutoff_integrity.py`). This remediates the three
blockers (B1 false-ELIGIBLE subclass, B2 floor crash, B3 order-dependent
duplicate) and risks F2/F5/F6 from the audit of `b67289d`. Do NOT begin M5 or
claim M4 VERIFIED until that fresh audit passes.

---

## Update — Session 30 (T18-A03-M4-REM-G-FIX2 complete; Role B + Role C PASSED)

**TASK:** T18-A03-M4-REM-M4-G-FIX2 — UTC-only eligibility boundary.
**STATUS: M4 VERIFIED — INDEPENDENT AUDIT (ROLE B) AND FINAL ACCEPTANCE (ROLE C)
PASSED.** No M5.

- REM-M4-G-FIX2 enforces a canonical-UTC-only trust boundary: `_is_canonical_utc`
  requires `dt.tzinfo is timezone.utc` (object identity, no method invocation);
  `_to_utc_for` is the single gate both public APIs route through. Producer
  `filing_timestamp` branch rejects any non-canonical-UTC timestamp.
- Implementation sha256 (current checkout, reviewed by both roles):
  `data/pit_cutoff_resolver.py` = `a72b0a8fdb9193664098cbcd00feb07f9df9307e77c18df78b6c0b6836b82c7f`;
  `data/filing_facts.py` = `b59622c9824581fcc0959ada47a67c4a5424945357a78d025080e91089022426`;
  `tests/audit/test_t18_a03_m4_cutoff_integrity.py` = `e9d42d7a4be3e02204dbe86d345ed4e6d05f31734fc50e307d72705d9686439f`.
- **Role B (independent adversarial audit): M4 VERIFIED — INDEPENDENT AUDIT
  PASSED.** No BLOCKER/HIGH/MEDIUM; 55/55 adversarial public-API cases; 12 required
  mutations killed for intended reason or shown equivalent/diD; A–G preserved.
  Evidence: `.agent_tmp/t18-a03-m4-g-fix2-role-b/`.
- **Role C (final acceptance): ROLE C PASSED.** Independently re-derived 6 mutations
  + M9/M11 on disposable copies; re-ran branch full suite (3877/7/2) and pristine
  `58e8e12` (3740/7/2); delta +137 = M4. No BLOCKER/HIGH/MEDIUM. Evidence:
  `.agent_tmp/t18-a03-m4-g-fix2-role-c/`.
- Findings: F1 LOW (stale §2 doc phrasing — corrected by DOC-FIX1, documentation
  only); F2 informational (representation ≠ authenticity; already accurate).
- **M4 focused suite:** 352 passed. **M2+M3+M4:** 860 passed. **Full `tests/`:**
  3877 passed / 7 skipped / 2 failed (the 2 failures are the pre-existing
  `tests/test_c_f2_env_isolation.py` env-isolation tests, identical on pristine
  `58e8e12`).
- DOC-FIX1 (documentation-only, three hunks) corrected stale timezone wording; it
  did not re-verify the implementation and did not change any source/test.

**NEXT ACTION:** T18-A03-M5 adversarial audit may now proceed for M4. M5 remains
BLOCKED on independent M3 review (M3 is still "DONE (awaiting review)"; no
independent M3 audit artifact exists). Do NOT claim M5 VERIFIED until M3 has
independent Role B + Role C PASS evidence and M5's own composed verification is
run against the committed M1–M4 versions.

---

## Update — Session 31 (T18-A03-M5 entry-gate remediation: M3 independent audit PASSED)

**TASK:** T18-A03-M5 entry-gate remediation, M3 independent audit, final verification.
**RESULT: M3 VERIFIED — INDEPENDENT AUDIT (ROLE B) AND FINAL ACCEPTANCE (ROLE C)
PASSED.** The M3 entry gate that blocked M5 is now satisfied. M4 was already VERIFIED
(Role B + Role C) and is now committed.

- **Phase A (M4 durability):** committed `f20e697` — the REM-M4-G-FIX2 remediation
  (2 source + 1 test + 1 audit doc + 2 agent_state files), byte-identical to the
  Role-C-reviewed implementation (`pit_cutoff_resolver` a72b0a8f…, `filing_facts`
  b59622c9…, test e9d42d7a…). Not pushed.
- **Phase B (M3 Role B):** independent 48-case probe against the real public API
  (`.agent_tmp/t18-a03-m5/role_b_m3_probe.py`) — 48/48 pass; no BLOCKER/HIGH/MEDIUM.
- **Phase C (M3 mutation):** 12 source-level mutations on a disposable worktree run
  against the real M3 suite — 10 killed, 2 proven equivalent, **1 real gap (M10)**:
  removing the `MappingEvidence.issues()` runtime-type guard let a duck-typed
  identity be accepted as EXACT while the suite still passed. Fixed by +1 regression
  test (no production change); M3 suite 404 → 405.
- **Phase D (M3 Role C):** independent re-derivation of mutations (killed), 7/7
  production-behavior audit, and a completeness check confirming M10 was the only
  such direct-construction gap. PASSED.
- **Phase E (M5 e2e):** 31/31 deterministic across PYTHONHASHSEED {0,1,42,12345};
  non-vacuity proven (bypassing the real M2_REFUSED gate flips 2 checks to fail).
- **Phase F (regression):** branch full suite **3878 passed / 7 skipped / 2 failed**
  vs pristine origin/main **3740 / 7 / 2**; delta +138 = M4 (+137) + new M3 test (+1);
  the 2 failures are the pre-existing T16 `test_c_f2_env_isolation.py` tests (no
  M2/M3/M4 imports). M2+M3+M4 core 861; all `tests/audit/` 1187.

**Commits:** `f20e697` (M4 durability + status), `9394e91` (M3 M10 regression test).
M3 + M4 audit docs and `TASK_QUEUE.md:48` updated to VERIFIED. Not pushed.

**NEXT ACTION:** M5 may proceed under the repo's "adversarial audit" reading. NOTE:
the launch directive's alternative title "Evidence Integrity & Qualification Engine"
still has **no authoritative specification in the repo** (see M5_SCOPE.md); do not
implement an invented engine without an authoritative spec. M5's own composed
verification has been run against the committed M1–M4 versions (31/31).
