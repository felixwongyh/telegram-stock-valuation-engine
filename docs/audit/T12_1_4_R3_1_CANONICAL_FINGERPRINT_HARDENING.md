# T12.1.4R3.1 — Canonical Fingerprint Hardening

**Scope:** targeted hardening of the payload fingerprint introduced in T12.1.4R3.
This is **not** a redesign of Result Integrity and **not** an expansion of SOTP
valuation scope.

**Governing rule:** a payload that cannot be represented completely and
deterministically must **not** receive formal authorization.

**Status:** implementation complete, **awaiting a new independent adversarial
audit**. This report deliberately does not declare a final security PASS.

**Baseline:** `HEAD = 69465f9`, branch `fix/t12-1-4-immutable-model-identity`,
30 pre-existing uncommitted files. No commit, push, merge or PR was made.

---

## 1. Root cause of each defect

All three defects lived in `models/base._canonical`, the function that reduces a
result's payload to a JSON-safe form before it is hashed by
`_result_fingerprint`. The R3 design is sound — the digest lives only in the
module-private `_AUTHORIZED_RESULTS` registry, is recomputed on every
eligibility decision, and is never exposed on the result. The defects were
purely in *how one value is turned into canonical text*.

### Defect 1 — Opaque objects committed by `type + repr`

```python
# R3 (before)
as_dict = getattr(value, "as_dict", None)
if callable(as_dict):
    ...
# Unknown object: commit to its type and repr so a swap is at least visible.
return {"__opaque__": f"{type(value).__module__}.{type(value).__qualname__}",
        "repr": repr(value)}
```

`repr` is not a guaranteed-complete representation of an object's state. A class
whose `__repr__` returns a constant, or omits a field, is committed to a string
that does not change when its real fields do. An attacker who gets such an
object into a fingerprinted field *before* authorization can then mutate it
afterwards with no fingerprint change.

Reachability in R3: **not reachable from a real model** (a 14-model × 50-fixture
sweep found only `ValuationAssumption` — whose `repr` happens to be injective —
and `ShareCount`, which has `as_dict`). Exploitation required a hostile class
plus module-private issuance, i.e. in-process code. Severity LOW.

### Defect 2 — Depth truncation to a constant

```python
# R3 (before)
if _depth > 32:
    # Pathological nesting is not a legitimate valuation payload; fail the
    # fingerprint closed rather than recurse without bound.
    return {"__too_deep__": True}
```

The word "closed" was aspirational: returning a constant token does not fail
closed, it **succeeds lossily**. Every payload deeper than 32 canonicalized to
the same value, so `_canonical(deep(33, 1.0)) == _canonical(deep(33, 99999.0))`.
Two different payloads shared one fingerprint.

Reachability: real payloads reach depth 4 (`breakdown`). Severity LOW.

### Defect 3 — Float subclass committed by its (overridable) `repr`

```python
# R3 (before)
if isinstance(value, float):
    if math.isnan(value): ...
    if math.isinf(value): ...
    # repr round-trips exactly for a binary64; str() would not.
    return {"__float__": repr(value)}
```

`isinstance(v, float)` is true for subclasses, and `repr` is a normal method a
subclass can override. `class Lying(float): __repr__ = lambda self: "X"` makes
`Lying(1.0)` and `Lying(99999.0)` canonicalize identically. (The same class of
bug applied to `int` and `str` subclasses, and to container subclasses that can
override `items`/`__iter__`.)

Reachability: no real model emits a `float` subclass. Severity LOW. I
demonstrated a full chain during the R3 audit (authorize `EvilFloat(1.0)`,
replace with `EvilFloat(99999.0)`, median becomes `99999`) but it required
hostile injection plus private issuance.

---

## 2. What changed

One file changed: **`models/base.py`**. One test file added:
**`tests/test_t12_1_4_r3_1_canonical_fingerprint.py`**. No test was deleted,
weakened, skipped or xfailed; `git diff` shows zero removed assertions and zero
added `skip`/`xfail`.

### 2.1 Fail-closed error type

```python
class FingerprintError(ValueError):
    """A payload cannot be represented completely enough to authorize."""
```

### 2.2 Explicit supported-type allow-list

`_canonical` now enumerates exactly what it can represent, in this order:

| kind | representation | why complete |
|---|---|---|
| `None` | `None` | — |
| exact `bool` | `bool` | checked before `int`; `bool` cannot be subclassed, so no later branch can see a `bool` |
| exact `float` | `{"__float__": repr}` | binary64 `repr` round-trips; `nan`/`inf`/`-inf` tagged; `-0.0` distinct |
| exact `int` | `{"__int__": str}` | exact |
| exact `str` | the string | exact |
| exact `bytes`/`bytearray` | `{"__bytes__": hex}` | exact |
| **`float` subclass** | canonicalized as `float.__float__(v)` | reads the **true** binary64 via the base descriptor; ignores overridden `__float__`/`__repr__` |
| **`int` subclass** | canonicalized as `int.__int__(v)` | same |
| **`str` subclass** | `str.__str__(v)` | ignores overridden `__str__` |
| `Decimal` | `as_tuple()` → `[sign, digits, exponent]` | exact; `1.10` ≠ `1.1`; `nan`/`inf` tagged |
| `Enum` | `{"__enum__": Type.NAME}` | exact |
| `dict` / `list` / `tuple` / `set` / `frozenset` | base-type iteration (`dict.items`, `list.__iter__`, …) | ignores overridden `items`/`__iter__` |
| **container subclass** | `{"__container__", "base", "extra"}` | base contents **plus** the subclass's own `__slots__` (including inherited slots) and `__dict__` |
| type-level `as_dict()` | `{"__as_dict__": ...}` | project-owned projection; only a **type-level** method is trusted, not an instance attribute |
| dataclass / `__slots__` / `__dict__` record | `{"__record__", "fields": [[name, value], ...]}` | every **declared** field, including unset slots as `{"__absent__": True}` |
| **anything else** | **`raise FingerprintError`** | **no `repr` fallback** |

Why not simply `vars(obj)` (explicitly forbidden by the task): `vars()` sees
only `__dict__`, so it misses `__slots__`, misses dataclass fields that are
slots, and is fooled by an object that shadows `__dict__`. The implementation
reads the **declared** field set (`dataclasses.fields`, the MRO-wide
`__slots__` union, then the real `__dict__` via `object.__getattribute__`) so a
field cannot be hidden — including a slot declared on a *base* class.

### 2.3 Depth refusal and cycle detection

- `_MAX_FINGERPRINT_DEPTH = 32`. Exceeding it **raises** — it never truncates.
- A `_path` set of container/record `id`s on the current recursion stack
  detects a genuine reference cycle (`d["self"] = d`) and refuses it.
- The id is **discarded on return**, so the same object appearing twice (a DAG,
  not a cycle) is still canonicalized normally.

### 2.4 Authorization path

- `_result_fingerprint` raises `FingerprintError`; a new
  `_try_result_fingerprint` returns `(fingerprint, None)` or `(None, reason)`.
- `_authorize_result` refuses to mint standing for an unrepresentable payload,
  clears any prior entry, sets `_authorized = False`, and logs the reason.
- `_authorization_of` treats a `FingerprintError` as **no standing**.

---

## 3. Before / after behaviour

| attack | R3 | R3.1 |
|---|---|---|
| object with constant `repr`, mutate field post-auth | formal stays `True` | payload refused → formal `False` |
| depth 33 payload, two different leaves | identical fingerprint (collision) | both **refused** |
| `float` subclass, same `repr`, different value | identical fingerprint; median contaminated | distinct; replacement revokes standing |
| `float` subclass overriding `__float__` | value taken from lying `repr` | true base value used |
| `int`/`str` subclass lying `__str__`/`__repr__` | lossy | true base value used |
| container subclass overriding `items`/`__iter__` | could hide entries | base iteration + `extra` state |
| genuine SOTP payload | formal | **formal (unchanged)** |
| `copy`/`deepcopy`/`pickle`/`replace` | lose standing | lose standing (unchanged) |

---

## 4. Reverse tests (each defect) and results

`tests/test_t12_1_4_r3_1_canonical_fingerprint.py` — **39 tests, all passing.**

### Phase 1 — unknown objects
- `test_constant_repr_object_is_refused` — a fixed-`repr` object raises.
- `test_repr_hiding_state_does_not_collide` — nested `object()` raises.
- `test_plain_object_without_as_dict_is_refused` — no `as_dict` raises.
- `test_nested_unknown_object_is_refused` — refusal reaches into containers.
- `test_dataclass_is_committed_structurally` — dataclass fields distinguish.
- `test_slots_object_is_committed_structurally` — slot values distinguish.
- `test_slots_object_hidden_field_is_still_committed` — an unset slot vs a set
  one differ (no silent skip).
- `test_valid_valuation_assumption_canonicalizes` — real type still works.
- `test_valid_share_count_canonicalizes` — real type still works.
- `test_unsupported_payload_cannot_obtain_formal_authorization` — end-to-end.
- `test_unsupported_payload_cannot_reach_consensus` — median `None`,
  `n_solved 0`, `SOTP` not in weights (real analyzer).

### Phase 2 — depth
- `test_depth_32_is_accepted`, `test_depth_33_is_refused`.
- `test_two_deep_payloads_do_not_collide` — depth 33 and 40 both refused, so no
  collision is possible.
- `test_deep_list_is_refused`, `test_cycle_is_refused`,
  `test_list_cycle_is_refused`, `test_shared_dag_is_allowed`.
- `test_over_deep_payload_cannot_obtain_formal_authorization`.
- `test_over_deep_payload_cannot_reach_consensus` — median `None`, `n_solved 0`.

### Phase 3 — float subclass
- `test_plain_float_representation_is_stable`.
- `test_lying_repr_float_reports_true_value`.
- `test_different_values_with_same_repr_do_not_collide` — asserts the attack
  premise (`repr(a) == repr(b)`) then asserts canonical forms differ.
- `test_overridden_float_dunder_is_ignored` — `__float__` returning `0.0` does
  not override the real `42.0`.
- `test_nan_and_infinity_are_tagged_distinctly`.
- `test_negative_zero_is_distinct_from_zero`.
- `test_int_subclass_lying_repr_reports_true_value`.
- `test_str_subclass_lying_str_reports_true_value`.
- `test_decimal_is_exact`.
- `test_float_subclass_post_auth_mutation_is_caught` — the full end-to-end
  chain.

### Phase 4 — end-to-end through the real analyzer
- `test_genuine_sotp_remains_formal_and_in_consensus` (positive control).
- `test_diagnostic_only_sotp_still_excluded` (revenue-only verifier →
  `display_only`, `n_solved 0`).
- `test_legitimate_payload_types_all_canonicalize` — real SOTP payload
  fingerprints successfully.
- `test_authorization_boundary_survives_copy_paths` — `copy`, `deepcopy`,
  `dataclasses.replace`, `pickle` all lose standing; original keeps it.

### Non-vacuity (verified, not assumed)

Each defect was reintroduced into the hardened code **individually** and the
suite re-run:

| reintroduced defect | failing tests |
|---|---|
| `repr` fallback | 5 (`TestUnknownObjectCanonicalization`) |
| constant `__too_deep__` | 4 (`TestMaxDepth`) |
| `repr(value)` for float subclass | 4 (`TestFloatSubclass`) |

So the tests genuinely pin the fixes rather than passing vacuously. The R3 audit
probes were also replayed against the hardened code: the float chain that
previously produced `median = 99999` now yields `median = None`
(`MEDIAN CONTAMINATED? False`), and the opaque-object mutation stays `False`.

---

## 5. Positive control — real SOTP still formal

The module-scope fixture builds a genuine formal SOTP (an attesting verifier
that vouches for both revenue and the multiple basis):

- `result.is_formal_evidence() is True`
- `_try_result_fingerprint(result)` returns a fingerprint, no reason
- consensus: `n_solved == 1`, `median == result.value_per_share`,
  `"SOTP" in model_weights`

A 14-model × 50-fixture sweep (700 executions) was run before and after the
change, in the same tree, swapping only `models/base.py`:

| | solved | formal | fingerprint-refused |
|---|---|---|---|
| R3 `base.py` (`16f74eeb…`) | 284 | 241 | 0 |
| R3.1 `base.py` (`4fbbf84e…`) | 284 | 241 | **0** |

Identical. The hardening rejects no legitimate payload. `SegmentProvenanceAssessment`
(which carries `Enum` fields and a tuple of `SegmentProvenance` dataclasses) was
checked specifically: it canonicalizes, and mutating an inner segment's field
revokes standing.

---

## 6. Analyzer / consensus path results

For each injected defect the result is refused *before* reaching the median, and
the real `ModelAgreementAnalyzer` reports:

| payload | formal | median | n_solved | weights |
|---|---|---|---|---|
| genuine SOTP | True | value | 1 | `{'SOTP': …}` |
| + unsupported object | False | `None` | 0 | `{}` |
| + depth-40 payload | False | `None` | 0 | `{}` |
| float-subclass replacement | False | `None` | 0 | `{}` |
| diagnostic-only SOTP | False | `None` | 0 | `{}` (`display_only`) |

---

## 7. Full regression

- **2127 passed, 7 skipped** in three independent random orders
  (`pytest -p randomly`), each identical. That is the R3 baseline of
  **2088 passed / 7 skipped** plus the **39** new tests.
- The 7 skips are byte-for-byte the pre-existing data-availability skips
  (`no frozen AMD snapshot`, `no captured facts` ×3, `no recorded full-run
  facts`, `criterion declined this point`, `fixture does not bracket a root`).
  No skip was added.
- R3 dedicated suite: **45 passed**. Golden invariants: **7 passed**.
- `tests/golden/report_fingerprints.json` is **byte-identical**
  (`09835c38fc…`); `git diff HEAD -- tests/golden/` is empty.
- JSON round-trip contract holds: `json.loads(json.dumps(breakdown)) == breakdown`
  on the real SOTP payload.
- `copy.copy`, `deepcopy`, `pickle`, `dataclasses.replace` all still lose
  standing; the original keeps it.
- Registry/finalizer lifecycle: 500 create/drop cycles return the registry and
  finalizer maps to their baseline size (0 orphans); 2000 fresh results are all
  authorized (no `id`-reuse false denial); 200 re-authorizations leave exactly
  one entry and one finalizer (no stacking).
- `pyflakes` clean on both changed files.

---

## 8. Unresolved limitations and threat model

1. **In-process code execution is still out of scope.** Code that imports
   `models.base` can call `_stamp_identity` / `_authorize_result` directly and
   mint standing for a hand-built result (this predates R3 — verified identical
   in the R2 baseline). Hardening the canonicalizer does not change that. Moving
   `ModelIdentity.from_model_class` behind a module capability would be a
   separate change and is *not* part of this round.
2. **Depth ceiling is a policy choice.** Legitimate payloads reach depth 4; the
   ceiling is 32. A future model that legitimately nests deeper than 32 would be
   refused (fail closed, loud, not silent). If that ever happens the fix is to
   raise the ceiling deliberately, not to reintroduce truncation.
3. **Container subclass extra state** is committed from declared `__slots__`
   (walked across the whole MRO, so slots inherited from a base class are
   included) and the real `__dict__` (both). A slotted `list`/`dict` subclass
   therefore cannot hide extra state, and a `dict` subclass overriding `items`
   cannot hide an entry. Pinned by
   `test_inherited_slot_state_is_committed`,
   `test_container_subclass_extra_slot_state_is_committed`,
   `test_container_subclass_extra_dict_state_is_committed`, and
   `test_container_subclass_hiding_items_is_not_trusted`. **Two of these gaps
   were found and closed during this round** — an earlier draft read only
   `type(v).__slots__` (missing inherited slots) and only `__dict__` (missing
   slotted container subclasses). Both were caught by probing the
   implementation directly rather than trusting the design.
4. **`MultiplesModel` never produces formal results** (no class-level `NAME`),
   identical to R2 and R3. Pre-existing documented fail-closed design; unchanged
   here.

---

## 9. Files touched

- `models/base.py` — `_canonical` rewritten; added `FingerprintError`,
  `_MAX_FINGERPRINT_DEPTH`, `_dataclass_field_values`, `_extra_instance_state`,
  `_as_plain_str`, `_try_result_fingerprint`; `_authorize_result` and
  `_authorization_of` fail closed on unrepresentable payloads.
- `tests/test_t12_1_4_r3_1_canonical_fingerprint.py` — new, 39 tests.

**Not committed. Not pushed. No PR. Awaiting independent adversarial audit.**
