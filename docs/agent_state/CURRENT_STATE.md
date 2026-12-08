# CURRENT STATE — Reverse DCF Stress Test Agent

**Last updated:** 2026-12-03 (Session 18, T18-A03-M3-FIX1 integrity remediation)
**Repository:** `felixwongyh/telegram-stock-valuation-engine`
**Work branch:** `agent/reverse-dcf-stress-test`
**Main (untouched):** `730702d772c56c3ec1150dce4a79f58e9afcb76d`
**FIX3 code commit:** `ccc0e1e1a8967f34266674952fc1337f5411d116` — code/test change only, **not** a branch tip.

Chronology (historical vs current):
- **Historical — FIX4 completion:** FIX4 commit `b31b6ae143ae90a66f890afc18a92ea657e549d5`; remote branch HEAD immediately after FIX4 = `b31b6ae143ae90a66f890afc18a92ea657e549d5` (**not** the current tip).
- **Historical — FIX5 completion:** FIX5 documentation commit `d9f25eccefce2e09fc5b48e55b72d7d5cbd152a1`; remote branch HEAD immediately after FIX5 = `d9f25eccefce2e09fc5b48e55b72d7d5cbd152a1` (**not** the current tip).
- **Historical — FIX6 completion:** FIX6 documentation commit `20fbc116a9e55427446e0d630a0d2cbd3eedbe90`; remote branch HEAD immediately after FIX6 = same SHA (**not** the current tip).
- **Historical — FIX7 completion:** FIX7 documentation commit `8c2e7d06dac08c19014c00c234ed534306f6fea2`; tip-record commit `551ecaec60d12850ddc184ff1fc7dd49aab0ca94` (**not** the current tip).
- **Current — M2 completion:** M2 feature commit `1587f9102d957d4fd9d6d94d303d221b72d8dc5b` (code + tests + docs). The M2 tip-record commit is *this* documentation commit and cannot embed its own SHA; the **actual branch tip = `git ls-remote origin refs/heads/agent/reverse-dcf-stress-test`** (verified after push).
- **Current — M2-FIX1 completion:** FIX1 commits `723833c` (production fix) + `7ed23ea` (tests) + this docs commit. Addresses both M2 review findings (forged availability, unsafe tz fallback). Actual branch tip = `git ls-remote origin refs/heads/agent/reverse-dcf-stress-test`.

Prior (historical): FIX2 `52509a8` (code `c9e6f88`), FIX1 `b8e704d`, M1 feature `91f09ee`, M1 docs `8f923b4`.

---

## Current task

T18-A03-M3-FIX1 — SEC concept-resolver integrity remediation. **Complete,
awaiting independent review.** Addresses only the six independent-review findings
(FIX-A identity/definition binding; FIX-B per-field explicit status; FIX-C strict
namespace/taxonomy validation; FIX-D mapping-rule taxonomy-version binding; FIX-E
real M2 runtime-type validation; FIX-F complete deterministic audit evidence).
M3 was **not** verified before this fix. M4 (PIT cutoff), M5 (adversarial audit)
and production valuation integration remain NOT started.

Test totals: 48 original adversarial (assertions unchanged; fixtures completed to
carry taxonomy/taxonomy_version) + 9 original mutation (retargeted to new guards)
+ 62 new FIX1 adversarial + 8 new FIX1 mutation. All six guards source-mutation
verified (real source edited, targeted test failed, module restored byte-identical
sha256 `3231495…`). Full suite: 3223 passed, 25 skipped, 1 pre-existing error
(`fixture 'ticker' not found` in `scripts/test_phase1_refactoring.py`, unrelated).

## M2 deliverable

- `data/filing_facts.py` — SEC `companyfacts` → provenance-bearing,
  filing-dated observations. Period end / filing date / availability kept
  strictly apart; amendments are separate events; conflicts refused.
- `tests/audit/test_t18_a03_m2_filing_facts.py` (90) +
  `tests/audit/test_t18_a03_m2_filing_facts_mutations.py` (14) = 104 tests.
- `docs/audit/T18_A03_M2_FILING_FACTS.md` — data model, reason codes, results,
  FIX1 section.

### FIX1 (availability integrity)

- Finding A: availability is now validated against `provenance.filed` (single
  guard `_availability_issue`), not merely its timezone. Forged early availability
  refused (`AVAILABILITY_BEFORE_FILING`); missing refused
  (`AVAILABILITY_MISSING`); malformed `availability_policy` runtime type refused
  (`AVAILABILITY_POLICY_INVALID`). `check_eligibility` inherits the guard.
- Finding B: `availability_for` no longer falls back to next-day UTC midnight when
  the tz db is missing; it returns `None` and extraction refuses
  (`AVAILABILITY_UNRESOLVABLE`).

M2 is imported by no production valuation module and touches no SOLVED logic.

## Next step

See `NEXT_ACTION.md`.

---

## Session close (2026-12-03)

Protocol complete: T01–T12 + RES-01..05 all PASS.

- Full suite: **2662 passed, 25 skipped, 0 failed**.
- Stress suites: 182 tests across 13 files.
- Mutation: **17/17 killed**.
- Defects fixed: KI-02 (HIGH, false-SOLVED at report layer), KI-03 (WACC clamp
  undisclosed), KI-04 (warning evidence never left the model).
- Open, low: KI-05 (AMD missing from snapshot), KI-06 (run_benchmark.py path).

Not done, and recorded as such: a genuine **historical backtest** (T09's original
scope). The frozen snapshot contains one point in time per ticker, so there is no
price history to backtest against. T09 instead gates SOLVED-eligibility, which is
what the available data supports.

---

## Session 3 close (2026-12-06) — T17 fail-closed remediation + re-audit

T16 concluded PARTIALLY VERIFIED / DO NOT MERGE. T17 fixed the confirmed
defects, then re-audited independently and found four more fail-open paths to
SOLVED (eligibility clause 4 hardcoded True; `converged is not False`; an
unrecorded residual skipping the finiteness test; a routed-out record carrying a
solver status). All four are closed; a routing-level invariant now catches the
A5 bypass directly.

- Full suite: **2810 passed, 25 skipped, 0 failed**.
- Mutation audit: **157 passed, all mutants killed**.
- Golden: 6 registry-forbidden names (AMT, CB, PLD, BRK-B, O, VICI) corrected
  from solved-shaped to `MODEL_NOT_APPLICABLE`.
- Pushed tip `316006e` (fast-forward from `a84a9ea`); `main` untouched at
  `730702d`. No PR, no force, no reset.

---

## Session 4 — T18-A01 historical data feasibility audit (2026-12-06)

Read-only audit; no production code changed. Report:
`docs/audit/T18_A01_DATA_FEASIBILITY_AUDIT.md`.

**Finding.** The production valuation path is NOT point-in-time: Yahoo core
statements carry only `period_end` + a retrieval clock, no filing date. A genuine
PIT channel already exists in-repo (SEC EDGAR XBRL `filed`/`accn`, used today by
the share-count engine) and exposes revenue/operating-income/OCF/capex with
filing dates. Probes: filing lags 25–51 days (MSFT/NVDA/KO/JNJ/WMT); delisted
XBRL-era statements exist (Twitter), pre-XBRL do not (Lehman 404); no FX
conversion, no index-membership data, no delisted-price handling.

**Verdict: PARTIALLY_VERIFIED — PROCEED, NARROWED** to US SEC XBRL-era filers;
statements from EDGAR as-filed; price/WACC/FX limitations recorded, not papered
over. Proposed micro-queue T18-A02..A10 recorded in TASK_QUEUE.md.

---

## Session 5 — T18-A02 point-in-time contracts (2026-12-06)

New module `data/pit_contracts.py` (contract-only; imported by no production
module). Defines immutable `PitObservation` / `PitValuationSnapshot`, 16 stable
reason codes, `IdentityBinding` for ticker reuse, deterministic
`resolve_observations`, and `canonical_hash`. Enforces
`public_availability <= information_cutoff`; refuses naive timestamps, missing
provenance, non-RAW price basis, missing FX/WACC vintages, period-end
substitution, conflicting duplicates, and reused tickers.

Four concerns kept separate per brief §6: structure, provenance, temporal,
eligibility. This layer answers structure + temporal only; it never promotes
data to VERIFIED and changes no existing SOLVED decision.

Tests: 42 adversarial (each asserts a specific reason code) + 8 mutation
(8/8 killed). Full suite 2862 passed, 25 skipped; one pre-existing unrelated
collection error in `scripts/test_phase1_refactoring.py` (present at 5ff419a).

---

## Session 6 — T18-A02-R1 review remediation (2026-12-06)

Fixed the three issues from the independent review of T18-A02. Contract layer
only; no fetcher, no reconstruction, no SOLVED change; module still imported by
no production code.

- **R1** `RestatementStatus.UNKNOWN` now fails closed (`RESTATEMENT_NOT_AVAILABLE`)
  instead of being treated as ORIGINAL. ORIGINAL passes; AMENDED needs a
  timezone-aware `restatement_timestamp` <= cutoff.
- **R2** WACC and FX are now `PitVintageRef` objects (version_id + availability +
  source) validated against the cutoff, not bare strings. Missing/naive/future/
  no-provenance all fail closed. Approach A; no fetching, nothing VERIFIED.
- **R3** `check_identity_binding` validates every binding first; malformed input
  (naive timestamps, invalid interval, empty ticker/entity) yields a clean
  refusal and never a TypeError; malformed bindings are not silently discarded.
- **Docs** reconciled: 18 reason codes (was mis-stated as 16); every code now
  documented and test-referenced (enforced by a coverage-guard test).

Tests: 43 base + 12 mutation (12/12 killed) + 29 remediation + 4 coverage = 88;
`tests/audit/` 234 passed; full suite 2900 passed, 25 skipped, plus the
pre-existing unrelated collection error in `scripts/test_phase1_refactoring.py`.

---

## Session 7 — T18-A02-R1-FIX1 (2026-12-06)

Fixed the remaining independent-review finding: `restatement_status` was checked
only by identity (`is UNKNOWN` / `is AMENDED`), so a non-enum value (`None`,
`"unknown"`, `"original"`, an arbitrary object) skipped both branches and was
admitted as if ORIGINAL.

- **Fix:** `check_structure` rejects any non-`RestatementStatus` value with the
  new `RESTATEMENT_STATUS_INVALID` code, so the refusal flows through
  `validate()` and `resolve_observations()`. No string coercion; nothing defaults
  to ORIGINAL. `check_temporal` also guards the identity comparisons so a
  malformed value can never be compared.
- **Valid behaviour preserved:** ORIGINAL admissible; AMENDED admissible only
  with a tz-aware `restatement_timestamp` <= cutoff; UNKNOWN still refused.
- **Reason codes:** now 19 (`RESTATEMENT_STATUS_INVALID` added; documented and
  test-referenced, enforced by the coverage-guard test).

Tests: 43 base + 13 mutation (13/13 killed) + 40 remediation + 4 coverage = 100;
`tests/audit/` 246 passed; full suite 2912 passed, 25 skipped, plus the
pre-existing unrelated collection error in `scripts/test_phase1_refactoring.py`
(from `5ff419a`).

---

## Session 8 — T18-A03-M1 (2026-12-06)

SEC as-filed data foundation, micro-task 1 of 5. **No** extraction, concept
resolution, PIT construction, or SOLVED/valuation change; module imported by no
production code.

- **`data/sec_edgar_client.py`** (new): read-only EDGAR client for
  `companyfacts`, `companyconcept`, `submissions`. Every acquisition returns an
  explicit `SecOutcome`; only `OK` means a trustworthy payload. 403/404/429/5xx,
  timeout, network error, empty body, malformed JSON each map to a distinct
  non-OK status. `NOT_FOUND` (missing) is separated from acquisition failure.
  Configurable UA (blank rejected), 0.11 s min interval, retry+backoff on
  429/5xx, terminal 403/404. Invalid CIK/taxonomy/tag never hit the network.
- **`SecRawEvidenceStore`**: content-addressed write-once bytes (`raw/<sha>.bin`),
  append-only `manifest.jsonl`, `divergences()` reproducibility gate, digest
  verification on read.
- **`.gitignore`**: `data/sec_raw_evidence/` excluded (evidence never committed).
- Tests: M1 now 69 unit + 11 mutation (11/11 killed; each guard verified
  load-bearing — FIX2-A guard removal fails its test; M3/M8/M9 run real mutants
  that differ from the original). `tests/audit/` 326 passed; full suite 2992
  passed, 25 skipped, plus the pre-existing unrelated
  `scripts/test_phase1_refactoring.py` setup error (`fixture 'ticker' not found`)
  reported separately, not counted as 0 errors.

---

## Session 18 — T18-A03-M3 SEC concept resolver (2026-12-03)

Micro-task 3 of 5. **No** PIT eligibility decision, no snapshot, no backtest, no
production valuation integration, no SOLVED change; module imported by no
production code; standard library only.

- **`data/sec_concept_resolver.py`** (new): decides whether a raw XBRL concept
  (as preserved by M2) means the same economic quantity as a known concept, and
  proves it from evidence. `ConceptIdentity`, `ConceptDefinition`,
  `MappingRule`, `MappingEvidence`, `MappingDecision` carry full provenance;
  `resolve_concept` is a pure, deterministic function. A mapping is `EXACT`/
  `ACCEPTED` only with a versioned rule licensing exactly one target and
  structural agreement (period type, unit, dimensions, balance, data type,
  taxonomy version, namespace). Name/label similarity never establishes a
  mapping; extension concepts never auto-promote; ambiguity is `AMBIGUOUS` (never
  first-picked); conflicting evidence is refused; missing/malformed evidence
  fails closed with one of 22 reason codes.
- **M2 bridge:** `concept_identity_from_observation()` is the only sanctioned
  path from a filing fact to a mapping input and refuses any fact M2 rejects, so
  M2's fail-closed availability/provenance gate stays authoritative.
- **Determinism:** verified across `PYTHONHASHSEED` values; `canonical_hash`
  independent of candidate order.
- Tests: 48 adversarial/positive/determinism + 9 mutation (9/9); all 9 guards
  source-mutation-verified load-bearing (file restored byte-identically).
- Full suite: **3153 passed, 25 skipped, 1 error** (pre-existing unrelated
  `scripts/test_phase1_refactoring.py::test_share_count`, `fixture 'ticker' not
  found`). Baseline was 3096; +57 = the M3 tests.
- Docs: `docs/audit/T18_A03_M3_CONCEPT_RESOLVER.md`.
- Safety: only the resolver, its tests and docs changed; `main` untouched at
  `730702d772c56c3ec1150dce4a79f58e9afcb76d`; no PR/force/reset.

---

## Session 18 — T18-A03-M3-FIX2 (taxonomy and evidence integrity, FIX-G..L)

Second independent-review remediation of M3. **M3 remains NOT VERIFIED**; only the
six taxonomy/evidence-integrity findings (FIX-G..L) were fixed. No M4/M5, no
production-valuation integration, no SOLVED change, no PR.

- **FIX-G** — target taxonomy identity mandatory (`_target_taxonomy_codes`):
  missing/blank → `TARGET_TAXONOMY_MISSING`; disagrees with namespace →
  `TARGET_TAXONOMY_MISMATCH`; QName prefix disagrees → `QNAME_TAXONOMY_INCONSISTENT`.
  Replaces the `if _is_str(...)` guard that silently passed `None`.
- **FIX-H** — `_namespace_version_binding` binds a standard namespace's embedded
  year to the declared version, at both source (`_bind_source_identity`) and
  target validation. Runs after FIX-D so genuine source/target differences keep
  `TAXONOMY_VERSION_MISMATCH`.
- **FIX-I** — `_provenance_taxonomy_codes` binds M2 provenance taxonomy to the
  caller's taxonomy; conflict/blank/malformed → `PROVENANCE_TAXONOMY_MISMATCH`;
  missing accepted (caller-supplied, namespace-validated). M2 `.issues()` stays
  authoritative.
- **FIX-J** — `MappingRule.target_taxonomy_version`; extension→standard rule must
  explicitly license the target version (`_extension_target_version_licensed`),
  else `RULE_TARGET_VERSION_UNSCOPED`; Step 8 records the version-scoped rule.
- **FIX-K** — ambiguous decisions retain every candidate qname, definition and
  licensing rule (sorted); ordering does not change decision/fingerprint.
- **FIX-L** — `MappingDecision.__post_init__` deep-freezes nested evidence; `as_dict`
  returns an independent JSON-safe copy.

Tests: 43 new adversarial + 11 new mutation. M3 total **181 passed**. M1+M2 184.
Full suite **3275 passed, 25 skipped, 0 failures** (the previous pre-existing
`scripts/test_phase1_refactoring.py` collection error did not occur this run).
All six FIX2 guards source-mutation-verified load-bearing; module restored
byte-identical (sha256 `12191213cb4145acab12c7f6e60f4cbe7390056c98fff594128b86637692e599`).

`main` unchanged at `730702d772c56c3ec1150dce4a79f58e9afcb76d`. No PR, no force,
no reset.

---

## Session 19 — T18-A03-M3-FIX3 (QName namespace binding + extension source scope, M, N)

Third independent-review remediation of M3. **M3 remains NOT VERIFIED**; only
findings **M** and **N** were fixed. No M4/M5, no production-valuation
integration, no SOLVED change, no PR.

- **FIX-M** — `_split_qname` stripped `{...}` braces, so every
  `prefix.startswith("{")` guard was dead: expanded QNames were always refused with
  `QNAME_TAXONOMY_INCONSISTENT`, and the embedded URI was never compared to the
  namespace. Now form-aware: an expanded QName's URI must parse
  (`QNAME_NAMESPACE_INVALID`) and equal the namespace (`QNAME_NAMESPACE_MISMATCH`);
  a prefix QName is bound deterministically — the standard-taxonomy registry, or an
  explicit `prefix_bindings` mapping (`PREFIX_BINDING_CONFLICT` /
  `QNAME_TAXONOMY_INCONSISTENT`). Dead brace checks in `_bind_source_identity`,
  `_target_taxonomy_codes`, and the M2 bridge replaced.
- **FIX-N** — extension rules had no source-side scope. `MappingRule` gains
  `source_namespace` + `source_version_independent`; `_extension_source_scope_codes`
  requires the exact source namespace and version coverage
  (`RULE_SOURCE_SCOPE_MISSING`, `RULE_SOURCE_NAMESPACE_MISMATCH`,
  `RULE_SOURCE_VERSION_MISMATCH`). FIX-D no longer owns extension source-version
  matching; Step 4b conflict signature includes source scope.
- **Evidence** — `MappingDecision.binding_evidence()` (in `as_dict()`) records
  qname binding, source scope, and target authorization for accepts and refusals.

Tests: 35 new FIX3 adversarial + 7 new FIX3 mutation. M3 total **223 passed**
(181 + 42). M1+M2 184. Full suite **3317 passed, 25 skipped, 0 failures**. All
three FIX3 guards source-mutation-verified load-bearing; module restored
byte-identical (sha256 `84b10c702c60ae5258864188d2f8e7e35428023b148a78b11dc974268b02656d`).

`main` unchanged at `730702d772c56c3ec1150dce4a79f58e9afcb76d`. No PR, no force,
no reset.

---

## Session 18 — T18-A03-M3-FIX4 (extension prefix binding & version scope, O/P/Q)

Third independent-review remediation of M3. **M3 remains NOT VERIFIED**; only
findings O, P, Q were fixed. No M4/M5, no production-valuation integration, no
SOLVED change, no PR.

- **FIX-O** — an extension/unknown-taxonomy prefix QName now requires an explicit
  `prefix → namespace` binding (`_prefix_binding_codes`): missing →
  `PREFIX_BINDING_MISSING`; conflicting → `PREFIX_BINDING_CONFLICT`; malformed
  container/non-string → `PREFIX_BINDING_INVALID` (new). Standard taxonomies keep
  the registry binding; expanded QNames need none. The source definition inherits
  the identity's binding (already proven equal by FIX-A). The M2 bridge
  `concept_identity_from_observation` gains a validated `prefix_bindings` argument
  and can no longer manufacture a binding for an extension concept.
- **FIX-P** — `_extension_source_scope_codes` requires every extension rule to
  carry an explicit version scope: an exact-version match, or
  `source_version_independent=True` (a real `bool`; non-bool fails closed as
  `MAPPING_RULE_INVALID`). Missing → `RULE_SOURCE_SCOPE_MISSING`; contradictory
  (independent + pinned version) → `RULE_SOURCE_SCOPE_CONTRADICTORY` (new).
- **FIX-Q** — the Step-6 forced source==target version equality now applies only to
  a standard source. An extension→standard mapping authorises the source version by
  FIX-N/FIX-P and the target version by FIX-J, so the two versions need not match;
  standard sources keep strict equality.

Reason codes: 56 total (`PREFIX_BINDING_INVALID`, `RULE_SOURCE_SCOPE_CONTRADICTORY`
added under FIX4).

Tests: 32 new adversarial (`test_t18_a03_m3_fix4_integrity.py`) + 4 new mutation
(`test_t18_a03_m3_fix4_mutations.py`). M3 + FIX4 total **259 passed**; M1+M2 184
passed. Full suite **3355 passed, 25 skipped, 1 error** (pre-existing unrelated
`scripts/test_phase1_refactoring.py::test_share_count`, `fixture 'ticker' not
found`). Existing M3/FIX1/FIX2/FIX3 fixtures were completed (bindings, version
scope) without weakening any assertion; two FIX3 tests encoding the old
contradictory semantics were corrected.

**Source-level mutation verification** for all three FIX4 guards: real module
edited → targeted test failed → module restored byte-identically (sha256
`1748a79d10ca398e9fda3530745c281b5381258ec80021810aa6f46e35eeecde`).

**GITHUB STATUS:** pushed to `agent/reverse-dcf-stress-test` (tip via
`git ls-remote`). No PR, `main` untouched at
`730702d772c56c3ec1150dce4a79f58e9afcb76d`.

---

## Session 18 — T18-A03-M3-FIX5 (ConceptIdentity evidence immutability & QName binding evidence, R1/R2)

Fourth independent-review remediation of M3. **M3 remains NOT VERIFIED**; only
findings R1, R2 were fixed. No M4/M5, no production-valuation integration, no
SOLVED change, no PR.

- **FIX-R1** — `ConceptIdentity.prefix_bindings` was stored by reference; the frozen
  dataclass blocked rebinding but not mutation of the referenced dict, so an ACCEPTED
  decision's evidence/fingerprint could drift. Now `__post_init__` snapshots through
  `_freeze_prefix_bindings` into a read-only `MappingProxyType` over a fresh dict;
  malformed bindings become an invalid sentinel that `issues()` refuses with
  `PREFIX_BINDING_INVALID` (never raised). `as_dict()` returns a fresh JSON-safe copy;
  `__eq__`/`__hash__` normalise the frozen mapping.
- **FIX-R2** — `qname_binding_evidence()` now records `effective_namespace` and
  `binding_source` (`standard_registry` / `explicit_prefix_binding` /
  `expanded_qname`) plus `registry_namespace`, `prefix`, `local_name`,
  `explicit_corroboration`, `explicit_conflict` — derived from the immutable identity.

Tests: 26 new adversarial (`test_t18_a03_m3_fix5_integrity.py`) + 3 new mutation
(`test_t18_a03_m3_fix5_mutations.py`). M3 total **288 passed**; M1+M2 184 passed.
Full suite **3402 passed, 7 skipped, 1 error** (pre-existing unrelated
`scripts/test_phase1_refactoring.py::test_share_count`, `fixture 'ticker' not
found`). Three real source-level mutants each killed; module restored byte-identically
(sha256 `477937e717f60fe92df599ca3058161c1d282730db52e9f7db9f1c1610470d66`).

**GITHUB STATUS:** pushed to `agent/reverse-dcf-stress-test`. No PR, `main`
untouched at `730702d772c56c3ec1150dce4a79f58e9afcb76d`.

---

## Session 19 — T18-A03-M3-FIX6 (complete ConceptIdentity runtime immutability, finding S)

Fifth independent-review remediation of M3. **M3 remains NOT VERIFIED**; only
finding S was fixed. No M4/M5, no production-valuation integration, no SOLVED
change, no PR.

- **Root cause** — FIX5 froze `prefix_bindings`, but the other fields (declared
  `str`/`bool`) were stored by reference, and the FIX-H year check used
  `str(declared_version).strip()`, so a non-string `taxonomy_version` (e.g. `2023`)
  passed validation (fail-open). `hash()` raised `TypeError` for unhashable fields.
- **Fix** — `ConceptIdentity.__post_init__` snapshots every field to an immutable
  validated value or the `_INVALID` sentinel: strings normalised to exact `str`
  via `str.__str__` (hostile subclasses neutralised), `is_extension` strictly an
  exact `bool` (no truthiness), bindings keys/values normalised to plain `str`.
  `issues()` refuses sentinels with existing stable codes; `as_dict()` /
  `qname_binding_evidence()` serialise sentinels to `null` (JSON-safe);
  `__eq__`/`__hash__` operate on an all-immutable tuple and never raise;
  `MappingDecision` keeps the exact immutable source identity and deep-freezes
  caller evidence.

Tests: 41 new adversarial (groups A–I) + 12 new mutation (5 patch-based). M3 total
**341 passed**; M1+M2 184 passed. Full suite **3455 passed, 7 skipped, 1 error**
(pre-existing unrelated `scripts/test_phase1_refactoring.py::test_share_count`,
`fixture 'ticker' not found`). Three real source-level mutants each killed (string
snapshot off → 26 fail; is_extension truthiness → 10 fail; MappingDecision
deep-freeze off → 2 fail); module restored byte-identically (sha256
`f12f0c4cb62c8121e65a0208ded00bfbfe927b692906a09ef78ed8d96e70ad67`).

**GITHUB STATUS:** pushed to `agent/reverse-dcf-stress-test`. No PR, `main`
untouched at `730702d772c56c3ec1150dce4a79f58e9afcb76d`.

---

## Session 20 — T18-A03-M3-FIX7 (ConceptDefinition.taxonomy_version runtime-type integrity, finding T)

Sixth independent-review remediation of M3. **M3 remains NOT VERIFIED**; only
finding T was fixed. No M4/M5, no production-valuation integration, no SOLVED
change, no PR.

- **Root cause** — FIX6 hardened `ConceptIdentity`, but `ConceptDefinition` still
  stored `taxonomy_version` as a plain `Any` and coerced it with `str()` in every
  comparison (`_namespace_version_binding`, `_bind_source_identity`,
  `_compare_fields`, `_rule_version_binding`, `_extension_source_scope_codes`,
  `_extension_target_version_licensed`, the `resolve_concept` target path, and the
  accept-path rule filter). `ConceptDefinition(taxonomy_version=2023)` stringified
  to `"2023"` and resolved to `EXACT`/`ACCEPTED`.
- **Fix** — `ConceptDefinition.__post_init__` snapshots `taxonomy_version` to an
  exact `str`/`None` or `_INVALID` via `_freeze_optional_str`; a malformed version
  is refused by `issues()` as `CONCEPT_DEFINITION_INVALID` (never raised, never
  coerced). Every `str()` version comparison replaced by exact equality on
  validated values; `_namespace_version_binding` gains a `malformed_code`
  parameter; `resolve_concept` refuses a malformed target version ahead of the
  missing-version check; `as_dict()` serialises the sentinel to `null` (JSON-safe).

Tests: 59 new adversarial (groups A–H) + 4 new mutation (patch-based). M3 total
**404 passed**; M1+M2 184 passed. Full suite **3516 passed, 7 skipped** (`tests/`);
the pre-existing unrelated `scripts/test_phase1_refactoring.py::test_share_count`
collection error remains unchanged. Four real source-level mutants each killed
(snapshot off → 16 fail; ns type-check off → 1 fail; compare coercion → 2 fail;
original `str()` snapshot → 32 fail); module restored byte-identically (sha256
`0a9fbdf8422afd22a6c2d587cd8392cff06b1e8613e868d1affe08b7b3f1352d`).

**GITHUB STATUS:** pushed to `agent/reverse-dcf-stress-test`. No PR, `main`
untouched at `730702d772c56c3ec1150dce4a79f58e9afcb76d`.

---

## Session 21 — T18-A03-M4 (PIT cutoff resolver)

Micro-task 4 of 5. Independent, fail-closed PIT eligibility layer. **No**
production valuation integration, no WACC/ERP/DCF change, no SOLVED change, no
snapshot/backtest; module imported by no production code; stdlib + M2 only.

- **`data/pit_cutoff_resolver.py`** (new): decides whether an M2
  `FilingFactObservation` was publicly usable at a specific historical cutoff.
  Three verdicts — `ELIGIBLE` / `INELIGIBLE` / `REFUSED` — never conflated.
  - Cutoff must be tz-aware, normalised to plain UTC; naive/hostile/non-datetime
    refused (never defaulted to UTC/local).
  - Inclusive boundary `availability <= cutoff`; future → `INELIGIBLE`.
  - Availability never derived from `period_end` and never trusted for a tz
    alone: must be ≥ the conservative floor recomputed from `filed`; forged-early
    refused; unresolvable floor refused, never guessed.
  - Deterministic conflict resolution; identical duplicates collapse; all genuine
    conflicts refused (never silently chosen); input order never affects output.
  - Amendments are separate events; future amendments excluded (no leakage);
    inheritance never inferred.
  - Runtime types re-verified (no duck typing); malformed inputs never raise and
    never yield ELIGIBLE; evidence immutable, JSON-safe; fingerprint covers
    cutoff/policy/decisions/candidates/reason codes.
  - Optional M2 eligibility / M3 mapping consumed fail-closed; a non-accepted
    mapping can never become ELIGIBLE.
- Tests: 85 adversarial (groups A–H) + 8 patch-based mutation.
- **Real source-level mutation:** 8/8 mutants killed; module restored
  byte-identically (sha256 `4e0a2e41…`).
- M4 total **93 passed**; M2+M3 regression **508 passed**; full suite **3609
  passed, 7 skipped** (the pre-existing unrelated
  `scripts/test_phase1_refactoring.py::test_share_count` setup error remains,
  disclosed separately, not counted as a pass).

`main` unchanged at `730702d772c56c3ec1150dce4a79f58e9afcb76d`. No PR, no force,
no reset.

---

## Session 22 — T18-A03-M4-FIX1 (M3 identity binding + strict runtime types)

Narrow remediation of M4. **No** production valuation/SOLVED change, no M1/M2/M3
contract change, no M5.

- **F1:** an M3 ACCEPTED/EXACT `MappingDecision` must authorize the exact M2
  observation. New `_bind_mapping_identity()` proves `source.local_name` == the
  provenance concept local name (exact, case-sensitive, same QName split as M3),
  `source.taxonomy` == `provenance.taxonomy` when present, and the source
  `ConceptIdentity.issues()` is empty. Missing/malformed/contradictory identity →
  REFUSED (`CONCEPT_MAPPING_IDENTITY_MISMATCH` / `_UNPROVABLE`). Verified per
  observation in snapshot mode; full identity + `identity_bound` in evidence and
  fingerprint.
- **F2:** no truthiness. `_strict_m2_verdict()` requires the exact
  `EligibilityResult` type, an actual `bool` `eligible`, and valid
  `codes()` values (else `M2_INVALID`); `_strict_m3_status()` requires the exact
  `MappingDecision` type and a genuine `MappingStatus` enum (no bare string, no
  overridable `accepted`). `bool()`/`str()` never used.
- Tests: group I (24) + mutants 9–12 (patch). M4 total **121 passed**; M2+M3
  **508 passed**; full suite **3637 passed, 7 skipped**.
- Real source-level mutation: 4/4 FIX1 mutants killed; module restored
  byte-identically (sha256 `c0004aae…`).
- Pre-existing `scripts/test_phase1_refactoring.py::test_share_count` setup error
  unchanged (not counted as a pass).

`main` unchanged at `730702d772c56c3ec1150dce4a79f58e9afcb76d`. No PR/force/reset.

---

## Session 29 — T18-A03-M4-FIX4-FIX2-FIX1-FIX1 (2026-12-03)

**TASK:** T18-A03-M4-FIX4-FIX2-FIX1-FIX1 — invalid-cutoff rejection-code
completeness. **IMPLEMENTATION COMPLETE — AWAITING INDEPENDENT REVIEW.** No M5; M4
not claimed VERIFIED.

- **Problem:** the invalid-cutoff helper preserved M2/M3 evidence but omitted the
  rejection codes (`M2_REFUSED`, `CONCEPT_MAPPING_NOT_ACCEPTED`,
  `CONCEPT_MAPPING_MISSING`), so identical inputs gave different codes at invalid
  vs valid cutoff.
- **Fix:** `_refuse_invalid_cutoff()` now appends `M2_REFUSED` (M2 ineligible),
  `CONCEPT_MAPPING_NOT_ACCEPTED` (M3 AMBIGUOUS/REFUSED), and, when
  `require_concept_mapping` and no mapping is supplied, `CONCEPT_MAPPING_MISSING`.
  New `require_concept_mapping` param passed from the call site. True/False/None,
  identity binding, strict validation, and valid-cutoff path unchanged.
- Tests: group R (12 public-API incl. fingerprint change/negative control).
  Mutations M1–M4 real source-level, all killed, module restored byte-identical
  (sha256 `046784f8…`).
- Results: M4 **215 passed**; M2+M3 **508 passed**; full **3733 passed / 7 skipped
  / 1 pre-existing error** (`test_share_count`, `fixture 'ticker' not found`).

`main` unchanged at `730702d772c56c3ec1150dce4a79f58e9afcb76d`. No PR/force/reset.

---

## Session 28 — T18-A03-M4-FIX4-FIX2-FIX1 (2026-12-03)

**TASK:** T18-A03-M4-FIX4-FIX2-FIX1 — invalid-cutoff M2/M3 evidence preservation.
**IMPLEMENTATION COMPLETE — AWAITING INDEPENDENT REVIEW.** No M5; M4 not claimed
VERIFIED.

- **Problem:** `resolve_cutoff_eligibility()` returned early on an invalid cutoff
  before M2/M3 validation, so snapshot preserved only M2/M3 field names, not real
  evidence; the old group-P test checked keys only and mis-stated
  `mapping_authorized=False` (it was `None`).
- **Fix:** new `_refuse_invalid_cutoff()` validates the cutoff-independent M2/M3
  evidence: real `m2_eligible`/`m2_codes`; M3 `_authorize_mapping_evidence` replay
  (True on success, False on executed failure, None when not run) and
  `_bind_mapping_identity` (True proven, False failed, None not run). Valid-cutoff
  path byte-identical (no regression).
- Semantics: True = executed success; False = executed failure; None = not run /
  unprovable. Invalid cutoff stays REFUSED, never ELIGIBLE/INELIGIBLE; exceptions
  fail closed.
- Tests: group Q (15 public-API incl. fingerprint change/negative control) +
  updated group P auth test. Mutations M1–M5 real source-level, all killed, module
  restored byte-identical (sha256 `125a4f27…`).
- Results: M4 **203 passed**; M2+M3 **508 passed**; full **3721 passed / 7 skipped
  / 1 pre-existing error** (`test_share_count`, `fixture 'ticker' not found`).

`main` unchanged at `730702d772c56c3ec1150dce4a79f58e9afcb76d`. No PR/force/reset.

---

## Session 27 — T18-A03-M4-FIX4-FIX2 (2026-12-03)

**TASK:** T18-A03-M4-FIX4-FIX2 — snapshot fail-closed remediation for the two
blockers the T18-A03-M4 final independent audit found. **IMPLEMENTATION COMPLETE —
AWAITING INDEPENDENT REVIEW.** No M5; M4 not claimed VERIFIED.

- **B1 (empty snapshot → INELIGIBLE):** now `resolve_cutoff_snapshot([], cutoff)`
  → `REFUSED` `NO_OBSERVATIONS` (valid or `None` cutoff). New
  `PitCutoffReasonCode.NO_OBSERVATIONS`. Empty input proves nothing; never
  INELIGIBLE/ELIGIBLE.
- **B2 (invalid cutoff dropped keyed verdicts):** removed the
  `if cutoff_utc is not None:` grouping gate; every group resolves, so an invalid
  cutoff yields REFUSED per-observation verdicts that RETAIN identity, reason
  codes, provenance, cutoff=None and fingerprint. `_resolve_group` cutoff widened
  to `Optional[datetime]`.
- Aggregate contract unchanged (0→REFUSED; any REFUSED→REFUSED; all-INELIGIBLE→
  INELIGIBLE; any-ELIGIBLE→ELIGIBLE; invalid cutoff→REFUSED). Not redefined.
- Tests: group P (10 public-API snapshot tests). Mutations S1–S6 real
  source-level, all killed, module restored byte-identical
  (sha256 `aec42e2cb98a485b06aaa62197f2088931ac2737a8289134f574a08cf8db5c69`).
- Results: M4 **188 passed** (165 integrity + 23 mutation); M2+M3 **508 passed**;
  full **3706 passed, 7 skipped, 1 pre-existing error**
  (`scripts/test_phase1_refactoring.py::test_share_count`, `fixture 'ticker' not
  found`).

`main` unchanged at `730702d772c56c3ec1150dce4a79f58e9afcb76d`. No PR/force/reset.

---

## Session 26 — T18-A03-M4-FIX4-FIX1 (2026-12-03)

**TASK:** T18-A03-M4-FIX4-FIX1 — isolate authorization evidence in the fingerprint
test. **FIX4-FIX1 IMPLEMENTATION COMPLETE — AWAITING INDEPENDENT REVIEW.** No M5;
M4 not claimed VERIFIED. Test-only remediation.

- **Finding:** the FIX4 fingerprint test compared an authorizing verdict against an
  authorization-refused verdict — different status/codes/checks/detail — so their
  fingerprints differed for unrelated reasons; it did not prove the authorization
  fields are in the payload.
- **Fix:** one genuine public-resolver verdict; a second built with
  `dataclasses.replace()` differing **only** in `mapping_authorized` /
  `mapping_authorization_detail`. Asserts all non-authorization fields and
  `as_dict()` entries are identical, the authorization fields differ and are
  exposed by `as_dict()`, and `fingerprint()` differs. Negative control: patching
  the payload to drop the two fields makes the fingerprints collide (test would
  fail).
- **Load-bearing proof (real source-level):** deleting the two authorization fields
  from `PitObservationVerdict._payload` makes the rewritten test **FAIL**; module
  restored byte-identically (sha256 `7ea49414…`).
- **Coverage correction:** added `test_o_floor_unresolvable_preserves_authorization`
  (patch `ff.availability_for→None` on a valid filing date) to exercise the real
  `floor_utc is None` → `AVAILABILITY_UNRESOLVABLE` branch (the old `filed=None`
  case is refused at `prov.issues()` and never reaches it).
- Tests: M4 **178 passed** (155 integrity + 23 mutation); M2+M3 **508 passed**.
  No production change.

`main` unchanged at `730702d772c56c3ec1150dce4a79f58e9afcb76d`. No PR/force/reset.

---

## Session 25 — T18-A03-M4-FIX4 (2026-12-03)

**TASK:** T18-A03-M4-FIX4 — preserve M3 authorization evidence across every
post-authorization verdict. **FIX4 IMPLEMENTATION COMPLETE — AWAITING
INDEPENDENT REVIEW.** No M5; M4 not claimed VERIFIED.

Narrow remediation of M4. **No** production valuation/SOLVED change, no M1/M2/M3
contract change, no M5.

- **Finding:** after a supplied EXACT/ACCEPTED mapping passed
  `_authorize_mapping_evidence()` + `_bind_mapping_identity()`, the 11 downstream
  `_refuse_verdict()` calls (after `checks["mapping_identity"]="bound"`) omitted
  `mapping_identity`, so their REFUSED verdicts lost the established
  authorization evidence + fingerprint completeness.
- **Fix:** a local `refuse()` closure right after the mapping block defaults
  `mapping_identity` (and `concept_mapping_status`) to the current values; all 11
  downstream calls converted to `refuse(...)`. Each keeps its own `m2_*`/status.
  Successful authorization → `mapping_authorized=True`, detail `""`,
  `identity_bound=True`, source identity, `checks.mapping_authorization=authorized`
  on every downstream refusal; authorization refusal keeps `False`+detail. The
  no-mapping `elif require_concept_mapping` path stays a direct `_refuse_verdict`
  (no fabricated evidence). No M2/M3/temporal/amendment/conflict check weakened.
- **Tests:** group O (12 public-resolver tests): invalid provenance/value,
  missing/naive availability, unresolved floor, before-floor, unknown amendment,
  INELIGIBLE future-info; authorization-refusal False+detail; no-mapping control;
  fingerprint-changes test. Supplementary guards m20–m23.
- **Real source-level mutation:** 5/5 killed (helper drops identity; value path;
  before-filing path; unknown-amendment path; payload omits evidence); module
  restored byte-identically (sha256 `7ea49414…`).
- Tests: M4 **177 passed** (154 integrity + 23 mutation); M2+M3 **508 passed**;
  full suite **3695 passed, 7 skipped**.
- Pre-existing `scripts/test_phase1_refactoring.py::test_share_count` setup error
  (`fixture 'ticker' not found`) unchanged — disclosed, not counted as a pass.

`main` unchanged at `730702d772c56c3ec1150dce4a79f58e9afcb76d`. No PR/force/reset.

---

## Session 24 — T18-A03-M4-FIX3 (2026-12-03)

**TASK:** T18-A03-M4-FIX3 — wire M3 authorization evidence into the production
eligibility path. **FIX3 IMPLEMENTATION COMPLETE — AWAITING INDEPENDENT
REVIEW.** No M5; M4 not claimed VERIFIED.

Narrow remediation of M4. **No** production valuation/SOLVED change, no M1/M2/M3
contract change, no M5.

- **F1:** the public resolver already invoked `_authorize_mapping_evidence` on the
  ELIGIBLE path (FIX2); FIX3 closes the remaining gaps — (a) the authorization
  result + detail are now preserved in `PitObservationVerdict`
  (`mapping_authorized`, `mapping_authorization_detail`), in `checks`
  (`mapping_authorization`), and in the fingerprint payload; (b) the call is
  wrapped to **fail closed** if the authorizer raises (REFUSED, never crash/
  continue). `require_concept_mapping=False` cannot bypass it; snapshot mode
  authorizes each observation independently.
- **F2:** group N (13 public-resolver tests) proves the guard is load-bearing:
  genuine EXACT/ACCEPTED proceed; status-only/missing-evidence/forged/replay-
  refused/status-mismatch refused; patched-helper false and patched-helper raise
  both refused; snapshot validates two decisions independently; explicit
  call-count (one accepted mapping → 1 call; snapshot two → 2; refused-status
  mapping → 0). Mutation guards m17–m19 neutralise the guard on the public path.
- Tests: M4 **161 passed** (142 integrity + 19 mutation); M2+M3 **508 passed**;
  full suite **3679 passed, 7 skipped**.
- Real source-level mutation: 3/3 FIX3 mutants killed by public-resolver tests
  (remove invocation; ignore failure; bypass replay check); module restored
  byte-identically (sha256 `e264e2ab…`).
- Pre-existing `scripts/test_phase1_refactoring.py::test_share_count` setup error
  unchanged (not counted as a pass).

`main` unchanged at `730702d772c56c3ec1150dce4a79f58e9afcb76d`. No PR/force/reset.

---

## Session 23 — T18-A03-M4-FIX2 (2026-12-03)

**TASK:** T18-A03-M4-FIX2 — validate M3 authorization evidence + close M2
eligibility contradictions. **FIX2 IMPLEMENTATION COMPLETE — AWAITING
INDEPENDENT REVIEW.** No M5; M4 not claimed VERIFIED.

Narrow remediation of M4. **No** production valuation/SOLVED change, no M1/M2/M3
contract change, no M5.

- **F1:** an EXACT/ACCEPTED `MappingDecision` enum is no longer sufficient. The
  decision's complete stored evidence (source identity, source/target
  definitions, licensing rule) is replayed through M3's authoritative
  `resolve_concept`; acceptance requires an accepted, code-free replay that
  matches `target_qname`, matches the declared status, and reproduces the
  decision's `as_dict()` byte-for-byte. Otherwise → `CONCEPT_MAPPING_UNAUTHORIZED`.
  A hand-built status-only `MappingDecision` is refused. M3 not weakened.
- **F2:** provenance taxonomy must be present and bind exactly to the M3 source
  taxonomy; a bare local name (or prefix QName with no proven namespace) is
  unprovable → `CONCEPT_MAPPING_IDENTITY_UNPROVABLE` / `_MISMATCH`.
- **F3:** `eligible == (codes is empty)` enforced; `eligible=True`+codes and
  `eligible=False`+no-codes → `M2_INVALID`; `eligible=False`+code → `M2_REFUSED`.
- Test fixtures: valid decisions now produced by the real M3 resolver
  (`real_decision()`), not status-only. Groups J (F1), K (F2), L (F3), M
  (snapshot multi-observation) added; group I rewritten on real decisions.
- Tests: M4 **145 passed** (129 integrity + 16 mutation); M2+M3 **508 passed**;
  full suite **3663 passed, 7 skipped**.
- Real source-level mutation: 4/4 FIX2 mutants killed; module restored
  byte-identically (sha256 `0255c82e…`).
- Pre-existing `scripts/test_phase1_refactoring.py::test_share_count` setup error
  unchanged (not counted as a pass).

`main` unchanged at `730702d772c56c3ec1150dce4a79f58e9afcb76d`. No PR/force/reset.
