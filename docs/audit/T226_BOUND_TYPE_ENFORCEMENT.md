# T226 — Enforce ArtifactBoundInstance at Both Public Matcher Boundaries

**Scope:** narrowly scoped input-validation fix to the isolated T224/T225 matcher. No production ingestion, signing,
qualification, valuation, FCF/NWC/TTM, dashboard/Telegram or SOLVED change. No parser/architecture change; T218
transport untouched; no live SEC requests. Tier-2 remains unintegrated; SEC-origin authentication is **not** established.

Baseline: branch `agent/t18-a03-m5-phase1a-fix2`, HEAD `1cee393f0446f9b49156012a5a9639340f673d8d`
(parent `ad5795fb0a27c00052651c144dc81de9d1f7867e`).

---

## 1. The gap
T225 required a fact to be an object-identity member of a bound parse before `MATCHED`, but neither public entry point
validated the **runtime type** of `bound=`:
- `match_observation_to_fact(..., bound=...)` accepted any object and later read `bound.instance_result`, `bound.sha256`,
  `bound.identity`.
- `_filing_ref()` treated every non-`ArtifactBoundInstance` as a bundle-like object, so a duck-typed object carrying
  `cik/accession/form/xbrl_instance.identity` passed `_validate_context`.
- `verify_observation()` did not reject an arbitrary `bound=` before using it.

A caller-created duck-typed object could therefore imitate the attributes without passing
`ArtifactBoundInstance.__post_init__`.

**Reproduced against the T225 module (`1cee393`)** with an otherwise-matching fact and a fully attribute-complete
`types.SimpleNamespace` (identity, instance_result, facts, sha256, cik, accession, form, byte_length, and a
bundle-like `xbrl_instance.identity`):

```
OLD(T225, pre-T226) match : MATCHED | exact_correspondence
OLD(T225, pre-T226) verify: MATCHED | exact_correspondence
```

## 2. Fix — exact runtime type enforcement at both boundaries
`analysis/tier2_fact_matcher.py`:

- `match_observation_to_fact(observation, fact, *, filing_bundle=None, bound=None)` now begins with:
  ```python
  if bound is not None and not isinstance(bound, ArtifactBoundInstance):
      return _refusal(MatchStatus.UNSUPPORTED, "bound_instance_type_invalid",
                      f"bound must be an ArtifactBoundInstance, got {type(bound).__name__}",
                      observation)
  ```
- `verify_observation(observation, instance_result, *, filing_bundle=None, bound=None)` applies the **same** check
  first, **before** unwrapping `instance_result`.
- `_filing_ref()` documents that it is only called with an already-validated source; invalid `bound=` is rejected at
  the boundaries before it is reached, so a duck-typed object is never treated as an ordinary bundle.

Preserved behaviour:
- Passing an `ArtifactBoundInstance` directly as `instance_result` still works (the type check on `bound` is skipped
  when `bound is None`, then `instance_result` is unwrapped).
- When both `instance_result` and a valid `bound=` are supplied, the existing identity requirement
  (`instance_result is bound.instance_result`) is unchanged.
- No matching semantics changed; the gate is an early return before any matching.

## 3. How duck-typed and raw objects are refused
- `bound=` not an `ArtifactBoundInstance` (SimpleNamespace, ordinary object, `int`/`str`/`list`/`dict`, partial duck,
  raw `FilingInstanceResult`, ordinary bundle) → `UNSUPPORTED` / `"bound_instance_type_invalid"`, on both paths, with no
  attribute access on the invalid object (so no `AttributeError`/`TypeError`).
- A raw `FilingInstanceResult`/`Fact` without a valid bound instance still cannot yield `MATCHED` (T225 gate:
  `unbound_fact` / `fact_not_from_artifact` / `instance_result_not_from_artifact`).

## 4. Regression tests (added to `tests/test_t225_artifact_binding.py`)
Using otherwise-matching synthetic facts and a fully attribute-complete duck (`_duck_bound_like`):
- duck via `match_observation_to_fact(bound=duck)` → `UNSUPPORTED` / `bound_instance_type_invalid`;
- duck via `verify_observation(..., bound=duck)` → `UNSUPPORTED` / `bound_instance_type_invalid`;
- duck with otherwise-matching facts never `MATCHED`;
- raw `FilingInstanceResult` as `bound=` refused (both paths);
- ordinary bundle as `bound=` refused (both paths);
- `object()/123/"bound"/[]/{}` as `bound=` refused without raising (`isinstance(result, MatchResult)`);
- partial duck (`SimpleNamespace(cik, accession, form)`) refused without `AttributeError`;
- a valid `ArtifactBoundInstance` still matches through `match_observation_to_fact`, `verify_observation(bound)`, and
  `verify_observation(bound.instance_result, bound=bound)`.

All existing T224/T225 cross-artifact, digest, role, identity, concept, unit, entity, period, dimension, value and
amendment tests remain in place and pass.

## 5. Tests and lint (actually run)
- `pytest tests/test_t225_artifact_binding.py tests/test_t224_fact_matcher.py` → **73 passed**.
- Filing/provenance regressions (T225+T224 + `test_filing_instance_facts` + T218 + T219 + `test_filing_evidence` +
  `test_sec_segment_xbrl` + `test_t47`/`test_t64`/`test_t169` + `test_t93` + `tests/audit/test_t18_a03_m1_sec_fetcher`)
  → **582 passed**.
- Full suite: top-level **4548 / 21**, stress **183 / 1**, audit **1673 / 3** → **6404 passed / 25 skipped, 0 failed**.
- `ruff check --select E4,E7,E9,F analysis/tier2_fact_matcher.py tests/test_t225_artifact_binding.py` → **All checks passed**.

## 6. Remaining limitations
- **SEC-origin authentication is not established.** A matching SHA-256 proves the parsed bytes match the recorded
  digest, not that they came from SEC.
- The runtime type check and the module-private capability are structural guards against accidental misuse, **not** a
  security boundary against arbitrary malicious code executing in the same Python process.
- Dimension namespace verification still requires Clark-namespaced observation pairs (local-only → `UNSUPPORTED`).
- Tier-2 is **not** wired into production ingestion/qualification; this remains an isolated primitive.

## 7. Git
Branch `agent/t18-a03-m5-phase1a-fix2`. Parent `ad5795fb0a27c00052651c144dc81de9d1f7867e` → HEAD recorded in the final
report. Only T226 files are staged; pre-existing untracked documents are preserved.
