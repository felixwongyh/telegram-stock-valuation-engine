# T224 — Isolated Current-Period Selector and Observation↔XBRL-Fact Matcher

**Scope:** isolated Tier-2 verification primitive only. No production ingestion, no provenance signing, no
qualification/valuation/SOLVED change. **Tier-2 production integration is not implemented. SEC-origin authentication is
not established.**

Baseline: branch `agent/t18-a03-m5-phase1a-fix2`, HEAD `6d1034ddc346e9c25c7cf5d3638c6429b53f04aa`
(parent `abd466fb99ffe92cf3a99a5726499c2ac0573e2e`).

---

## 1. Implementation contract

New module `analysis/tier2_fact_matcher.py` (pure; imports only `data.filing_facts.FilingFactObservation` and
`data.filing_instance_facts` models — no parallel provenance model invented).

Public API:
- `MatchStatus` — `MATCHED | NO_MATCH | AMBIGUOUS | UNSUPPORTED | INVALID_INPUT | IDENTITY_MISMATCH`.
- `MatchResult` — frozen; `status`, `reason`, `detail`, observation metadata, `matched_fact`, `matched_artifact`,
  `candidate_count`, `diagnostics`, and a private `_authority` capability.
- `SelectionStatus` / `SelectionResult` — `ELIGIBLE_ONE | ELIGIBLE_MANY | NONE | UNSUPPORTED | INVALID_INPUT |
  IDENTITY_MISMATCH`.
- `select_eligible_facts(observation, instance_result, *, filing_bundle) -> SelectionResult`
- `match_observation_to_fact(observation, fact, *, filing_bundle) -> MatchResult`
- `verify_observation(observation, instance_result, *, filing_bundle) -> MatchResult` (select → require exactly one).

## 2. Selector behaviour (`select_eligible_facts`)
Current-period eligibility over `FilingInstanceResult.facts`, in this order:
1. `_validate_context` (observation validity, taxonomy known, filing identity binding) — refusal short-circuits.
2. Concept **local name** must equal the observation's; concept **namespace** must fall under the observation's
   taxonomy allow-list.
3. Entity: normalised CIK of `context.entity_identifier` must equal the observation CIK.
4. Period: **exact** — instant `instant == period_end`; duration `start == period_start` **and** `end == period_end`.
   No overlap, no inference, no comparative substitution.
Eligible facts are returned; `ELIGIBLE_ONE`/`ELIGIBLE_MANY`/`NONE`. Deterministic (input order preserved; the matcher
sorts only for the equivalent-duplicate representative).

## 3. Matcher behaviour (`match_observation_to_fact`)
Verifies every dimension the existing models carry, in this precedence:
1. `_validate_context` — observation `issues()` empty, taxonomy known, filing identity (CIK/accession/form, original-only).
2. **Concept** — exact local name; namespace must match the taxonomy allow-list (`_TAXONOMY_NAMESPACES`).
3. **Unit** — local-name canonical unit (`USD`, `USD/shares`, `shares`); exact string, no conversion/inference.
4. **Entity** — normalised CIK equality + CIK scheme.
5. **Period** — exact instant or exact (start,end) duration.
6. **Dimensions** — typed → `UNSUPPORTED`; observation issuer-wide vs dimensioned fact (either direction) → `NO_MATCH`;
   local-name set mismatch → `NO_MATCH`; observation pairs without namespace (local-only/`prefix:local`) →
   `UNSUPPORTED` (namespace unverifiable); Clark `{ns}local` pairs → exact namespace compare.
7. **Value** — exact numeric equality via `Decimal(str(obs.value)) == fact.value` (sign preserved, no `abs()`, no scale,
   no currency conversion); `nil`/non-numeric/`None` → `NO_MATCH`.
8. **decimals** — surfaced in `diagnostics`; never applied as a multiplier/scale. Precision compatibility is **not**
   independently verifiable from the observation (it carries no `decimals`), so it is not used to *accept*.

`verify_observation` composes selection + matching: `NONE` → `NO_MATCH`; one eligible → full match; multiple eligible →
if all are equivalent duplicates (same concept/unit/entity/period/dimensions/value/decimals/nil) → deterministic
representative → `MATCHED` with `candidate_count` and `duplicate_equivalent_facts`; otherwise → `AMBIGUOUS`.

## 4. Refusal conditions (all explicit)
`INVALID_INPUT`: observation type/`issues()` invalid; empty concept; non-`Fact` candidate.
`UNSUPPORTED`: taxonomy missing/unknown; no filing bundle; incomplete filing identity; instance identity missing;
unverifiable concept namespace; typed dimension; unverifiable dimension namespace; ambiguous dimension locals.
`IDENTITY_MISMATCH`: CIK/accession/form mismatch; amendment (`/A`) on either side; entity identifier missing/invalid/
mismatch; non-CIK entity scheme.
`NO_MATCH`: concept local/namespace mismatch; unit/currency mismatch; period type/instant/start/end mismatch;
dimension presence/member mismatch; nil/non-numeric; value/sign/scale/precision mismatch.
`AMBIGUOUS`: >1 non-equivalent eligible fact (conflicting duplicates, ambiguous contexts).

## 5. Does MATCHED identify the exact artifact and fact?
Yes. `MatchResult.matched_fact` is the exact parsed `Fact` object (with `concept` QName, `context`/`period`/`unit`,
`value`, `decimals`). `MatchResult.matched_artifact` is the supplied `filing_bundle.xbrl_instance.identity` (CIK,
accession, URL, SHA-256, byte length, source id). A `MATCHED` result therefore pins the exact parsed fact and the exact
filing-artifact identity used. It is a **correspondence anchor, not SEC authenticity**.

## 6. Can a caller fabricate a trusted MATCHED?
No. `MatchResult.__post_init__` requires a module-private capability (`_MATCH_AUTHORITY`) for `status is MATCHED`, and
forbids `matched_fact`/`matched_artifact`/`_authority` on non-`MATCHED` results. Supplying metadata alone raises
`ValueError`. (Python cannot make the private sentinel unimportable; it is deliberately private and the tests assert the
guard.) The caller-supplied `filing_bundle` is a *claim* of artifact identity, not proof of provenance.

## 7. Test coverage and results
`tests/test_t224_fact_matcher.py` — **40 tests**, synthetic fixtures only, no network:
exact instant / exact duration / decimals surfaced; wrong instant; wrong duration start/end; comparative substitution;
instant-vs-duration; different concept local; different namespace; different unit; different currency; different entity
identifier; non-CIK entity scheme; different explicit dimensions; local-only dimension namespace → `UNSUPPORTED`; Clark
dimension namespace → `MATCHED`; typed dimension → `UNSUPPORTED`; wrong sign; wrong value; scale mismatch; precision
incompatibility; numeric-equality-alone cannot match; duplicate identical facts resolve; conflicting duplicates →
`AMBIGUOUS`; ambiguous contexts → `AMBIGUOUS`; wrong accession; amendment (bundle form and observation form); missing
filing identity; missing required metadata; taxonomy missing; non-Fact candidate; nil fact; deterministic repeated
execution; selector `ELIGIBLE_ONE`/`NONE`/`ELIGIBLE_MANY`; MATCHED cannot be fabricated; non-MATCHED cannot carry a fact.

Results (this task):
- `pytest tests/test_t224_fact_matcher.py` → **40 passed**.
- Relevant regressions (T224 + `test_filing_instance_facts` + T218 + T219 + `test_filing_evidence` +
  `test_sec_segment_xbrl` + `test_t47`/`test_t64`/`test_t169` + `test_t93` + `tests/audit/test_t18_a03_m1_sec_fetcher`)
  → **549 passed**.
- Full suite: top-level **4515 / 21**, stress **183 / 1**, audit **1673 / 3** → **6371 passed / 25 skipped, 0 failed**.
- `ruff check --select E4,E7,E9,F analysis/tier2_fact_matcher.py tests/test_t224_fact_matcher.py` → **All checks passed**.

## 8. Remaining limitations
- **Dimension namespace verification requires namespaced observation pairs.** The existing observation path stores
  dimension axis/member as **local names** (the share extractor strips prefixes), so a dimensioned observation is
  `UNSUPPORTED` (`dimension_namespace_unverified`) rather than `MATCHED`. Full dimension-namespace correspondence needs
  the observation model to carry Clark/namespaced pairs — a model change, out of scope here.
- **`decimals`/precision is not independently verifiable** from the observation (no `decimals` field); it is surfaced but
  not used as a matching gate.
- **Taxonomy allow-list is explicit and finite** (`us-gaap`, `ifrs-full`, `dei`, `srt`, `invest`, `country`, `currency`,
  `stpr`, `ecd`); an unknown namespace → `UNSUPPORTED`, never accepted.
- **No authenticity**: a SHA-256 in the artifact identity is retained, not treated as proof of SEC origin.
- **No production integration**: this primitive is not wired into ingestion/qualification; Tier-2 remains unintegrated.

## 9. Success criterion
Every `MATCHED` result has an exact, deterministic, explainable source-fact correspondence (concept namespace+local,
unit, entity, exact period, dimensions, value), while uncertain cases (`UNSUPPORTED`/`AMBIGUOUS`/`NO_MATCH`) are
rejected. Numeric equality alone never yields `MATCHED`.
