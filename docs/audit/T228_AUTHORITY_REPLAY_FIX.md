# T228 — Close Dataclass Authority Replay and Subclass Forgery in the Tier-2 Matcher

## Root cause
`analysis/tier2_fact_matcher.py` carried the private capability `_authority` as an **ordinary dataclass init field**
(`field(default=None, repr=False, compare=False)`) on both `ArtifactBoundInstance` and `MatchResult`. Two ordinary
public Python constructs therefore forged authority:

1. **Replay** — `dataclasses.replace()` passes all `init=True` fields, so `replace(boundA, instance_result=…)` and
   `replace(matched, matched_fact=…)` copied `_authority` into a new instance that passed `__post_init__`.
2. **Subclass** — a subclass overriding `__post_init__` (no-op) skipped the base guard while passing `isinstance()`.

## Repair design
- **`_authority` is `init=False`** on both classes. `dataclasses.replace()` only forwards `init=True` fields, so a
  reconstructed object gets the class default `None` and `__post_init__` fails closed (`ValueError`).
- **Module-private factories** `_construct_bound(...)` / `_construct_match(...)` build the **exact** type via
  `object.__new__(ExactClass)` + `object.__setattr__` and set the capability. They take **no caller-supplied
  `_authority`** parameter and are called only on verified paths (`bind_artifact_instance`, `match_observation_to_fact`,
  and the duplicate-equivalent branch of `verify_observation`).
- **Exact runtime type at both public boundaries**: `match_observation_to_fact` and `verify_observation` use
  `type(x) is ArtifactBoundInstance` (not `isinstance`), so a subclass is refused. `__post_init__` also rejects
  subclasses (`type(self) is …`) as defense-in-depth.
- **`MatchResult.ok`** now requires `type(self) is MatchResult` **and** `status is MATCHED` **and**
  `_authority is _MATCH_AUTHORITY`, so a subclass or a reconstructed result is never `.ok`.
- **`verify_observation` duplicate handling preserved**: the former `replace(result, candidate_count=…,
  diagnostics=…+("duplicate_equivalent_facts",))` is replaced by `_construct_match(...)` **after** the matcher has
  established a legitimate `MATCHED` and the candidates are all `_facts_equivalent`. This internal reconstruction is
  safe under the stated same-process threat model (ordinary public constructs; not arbitrary `object.__new__` /
  `object.__setattr__` misuse) because it is only reachable on the already-verified MATCHED path.
- **No legitimate checks weakened**: `bind_artifact_instance` still validates role, CIK/accession, recomputed
  SHA-256, byte length, and parses the exact bytes before construction.

## Why `dataclasses.replace` can no longer replay authority
`replace()` reconstructs via `__init__` passing only `init=True` fields. `_authority` is `init=False`, so the new
object has `_authority=None`; `__post_init__` then raises for a MATCHED/bound reconstruction. Empirically the T228
`replace` tests fail if `init=False` is reverted to `init=True`.

## Why subclass overrides cannot bypass exact-type enforcement
A subclass's no-op `__post_init__` still leaves `_authority=None` (class default) and `type(sub) is not
ArtifactBoundInstance`, so both matcher entry points refuse it before use; `.ok` also requires the exact type.
Empirically the subclass test fails if the exact-type checks are reverted to `isinstance`.

## Mandatory attack regressions (all pass)
- **A** `replace(boundA, instance_result=boundB.instance_result)` → `ValueError`; both matchers reject a forged
  bound-like object; bound A and B still match their own facts.
- **B** `ArtifactBoundInstance` subclass (no-op `__post_init__`) → both matcher entry points return non-MATCHED.
- **C** `replace(matched, matched_fact=…)`, `replace(matched, matched_artifact=…)`, `replace(matched, status=NO_MATCH)`
  → `ValueError`; original result stays authoritative.
- **D** `MatchResult` subclass → `.ok is False`; ordinary non-MATCHED base results behave normally.
- **E** duplicate-equivalent path → `status MATCHED`, `candidate_count == 2`, `duplicate_equivalent_facts` present,
  and `replace(res, candidate_count=99)` → `ValueError`.
- **F** all existing T224/T225/T226 tests pass unchanged.

## Test & lint results (executed)
- `pytest tests/test_t224_fact_matcher.py tests/test_t225_artifact_binding.py` → **79 passed** (73 existing + 6 new).
- Focused regression (T224/T225, `test_filing_instance_facts`, T218, T219, T64) → **397 passed**.
- Mutation check: `init=False`→`init=True` → 3 `replace` tests fail; `isinstance`+`if False` → subclass test fails
  (both restored).
- `ruff check --select E4,E7,E9,F analysis/tier2_fact_matcher.py tests/test_t225_artifact_binding.py` → **All checks passed**.

## Remaining same-process limitations
This closes ordinary public constructs (dataclasses, subclassing). It does **not** defend against arbitrary malicious
code using `object.__new__(ArtifactBoundInstance)` + `object.__setattr__(obj, "_authority", _BIND_AUTHORITY)`, or
direct imports of the module-private sentinels/factories — those are out of scope for this personal, single-process
system. A SHA-256 digest is a content anchor, not SEC-origin authentication.

## Explicit non-claims
No SEC-origin authentication is established; Tier-2 is not integrated into production ingestion; no signer key; no
cryptographic security. T224–T226 matching semantics are preserved.
