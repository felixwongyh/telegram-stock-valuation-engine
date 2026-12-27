# T304 — TTM Constituent Fact Verification

## Verdict: FIXED

T304 closes the F-3 TTM value-authenticity gap at the fact level: every numeric
TTM constituent must now match exactly one eligible fact in the acquired,
digest-bound XBRL instance before the production SEC gate can qualify the TTM.

This is **not** SEC-origin authentication and does not remediate F-2. Production
readiness remains **BLOCKED** and is not claimed.

## Baseline

- Branch: `agent/t18-a03-m5-phase1a-fix2`
- Initial HEAD: `a04d230f07e53a88f35f05123e97fef32a948ead`
- Initial tracked worktree: clean
- Initial untracked files: 61 preserved

## Design note and reuse

The TTM verifier is a narrow adapter over the existing SOTP/Tier-2 fact matcher:

- `analysis/tier2_fact_matcher.bind_artifact_instance()` re-checks the exact
  acquired instance bytes, artifact role, CIK/accession, digest, byte length,
  and parses the instance.
- `analysis/tier2_fact_matcher.verify_observation()` performs exact concept,
  taxonomy namespace, entity/CIK, period start/end, unit, dimensions, value and
  bound-artifact checks, with duplicate-equivalence and ambiguity handling.
- `analysis/ttm_fact_verification.py` adds only the TTM-specific adapter:
  map FY/CUR/PY selections to TTM roles, require the composition to recompute,
  require each immutable `TtmConstituent` to match its selected observation, and
  build the bound instance from `AcquiredSecEvidence.instance_bytes` and its
  process-attested binding.

No second HTTP client, parser, or evidence architecture was introduced.

## Actual production call chain

`build_production_sec_evidence_requirement()`
→ Company Facts extraction and TTM selection/composition
→ `SecEvidenceAcquirer` (existing controlled transport)
→ `AcquiredSecEvidence.instance_bytes` + `instance_binding`
→ `SecEvidenceRequirement(fact_source_sha256=...)`
→ `ReverseDCFModel` / `ValuationPipeline`
→ `enforce_production_sec_evidence()`
→ `evaluate_ttm_sec_evidence()`
→ `verify_ttm_fact_binding()`
→ `bind_artifact_instance()` + `verify_observation()`.

The gate re-derives the match at gate time. It never trusts `fact_verified`, a
model-reported qualification flag, a cached verification boolean, or a
Company Facts value copied into a second object.

## Fact identity and numeric contract

Each constituent is bound to:

- CIK and issuer entity identifier;
- accession and filing identity;
- XBRL taxonomy and local concept name;
- exact duration start and end;
- unit local identity;
- dimensions / context identity;
- exact numeric value;
- eligible filing form and original-filing status;
- the acquired instance digest and process-attested binding.

Numeric comparison reuses the Tier-2 contract: the parsed XBRL value is exact
`Decimal`, observation values are converted through `Decimal(str(value))`, and
there is no float equality, rounding, scale coercion, or first-match selection.
Nil facts, unsupported types, dimensioned/non-dimensioned mismatches, unit
mismatches, ambiguous candidates and missing facts are refused.

Duplicate equivalent facts are accepted only when the existing matcher proves
them semantically equivalent. Conflicting candidates are refused as ambiguous.

## Refusal taxonomy

- `TTM_FACT_UNVERIFIED` — no eligible fact, identity/context mismatch, missing
  acquired instance/binding, or unsupported match.
- `TTM_FACT_MISMATCH` — value mismatch, composition mismatch, source digest
  mismatch, or constituent/observation mismatch.
- `TTM_FACT_AMBIGUOUS` — more than one non-equivalent eligible fact.

On failure the gate returns no qualified TTM value, no numeric Reverse DCF
result, no implied expectations/anchors, no GVA and no report. Existing
T284–T297 suppression behavior is preserved.

## Amendment-role verification

Original-filing eligibility is checked against the acquired submission form and
the artifact binding. An amended acquisition cannot pass by asserting an
original observation: qualification or the fact matcher refuses the form
mismatch. A `/A` form is never accepted as original.

## Regression matrix

| Case | Result |
|---|---|
| Genuine observations match acquired instance | Verified positive control |
| Fabricated value with genuine provenance | `TTM_FACT_MISMATCH` |
| Observation value mutated after composition | Refused |
| Fact absent from instance | `TTM_FACT_UNVERIFIED` |
| Duplicate conflicting facts | `TTM_FACT_AMBIGUOUS` |
| Same concept/period, different dimensions | `TTM_FACT_UNVERIFIED` |
| Unit mismatch | `TTM_FACT_UNVERIFIED` |
| Wrong accession/filing identity | Refused |
| Amended filing asserting original | Refused |
| Observation source digest mutation | `TTM_FACT_MISMATCH` |
| Composition value/list mutation | Refused |
| Instance bytes/binding mutation before gate | Refused |
| Multiple XBRL instances | Fail-closed |
| Valid positive control through Pipeline | Numeric result/report |
| Fact failure through Pipeline | No numeric/report |
| Decimal/precision boundary | Exact-value mismatch |
| Equivalent duplicate facts | Accepted under matcher contract |

## Validation

- T304 tests: **24 passed**
- T274–T304 + TTM/SOTP/Reverse-DCF selection: **573 passed, 2 skipped**
- Full top-level suite (excluding audit/stress): **5033 passed, 21 skipped**
- Audit suite: **1690 passed, 3 skipped**
- Ruff changed files: **All checks passed**
- `git diff --check`: clean

## Preserved invariants

T247, T249, T250, T253/T254, T256, T264, T266, T267–T273, T274–T283,
T284–T297, T298–T299 and T300–T302 invariants remain intact. Existing SOTP
fact-verification, Tier-2 matcher, TTM composition and SEC acquisition tests
pass unchanged.

## Remaining trust-boundary limitations

T304 does **not** establish:

- SEC-origin authenticity;
- an external trust anchor;
- resistance to same-process malicious code;
- F-2 signer capability access;
- authenticity of downloaded bytes against a compromised transport or process;
- Company Facts payload authenticity beyond matching the acquired instance.

The defensible claim is narrower: accepted TTM constituent values equal the
uniquely matched facts in the acquired, digest-bound instance under the
documented parser and matcher contract.

## T305 readiness

T305 independent Role-B audit is ready to review the T304 implementation and
tests. Production readiness remains BLOCKED until that independent review and
the remaining F-2 / trust-anchor work are complete.
