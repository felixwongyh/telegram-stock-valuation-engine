# T12.1.4R3.5 — Identity-Only Type Verification

**Scope:** close the four defects the T12.1.4R3.4 independent audit recorded as
still open (verdict at R3.4: **FAIL**). Not a redesign of Result Integrity; not
an expansion of SOTP valuation scope.

**Root cause, in one sentence:** every "exact type" decision in `models/base.py`
was an *equality-based* operation — `candidate in frozenset(...)`,
`dict.get(candidate)`, `type(v) in (...)` — and Python resolves all of those
through `__hash__` then `__eq__`, both of which a **metaclass** may define. A
hostile class could therefore inherit an approved identity without being that
type.

**Governing rule (unchanged from R3.4, now actually enforced on every layer):**

> No result may retain formal authorization unless its complete current payload
> passes the same exact-type policy that was applied when authorization was
> issued.

**Status:** implementation complete, **awaiting a new independent adversarial
audit**. This report does **not** declare a final security PASS.

**Baseline:** `HEAD = 69465f9`, pristine R3.4 snapshot at
`/tmp/t1214r35work/r34_pristine`. No commit, push, merge or PR was made.
**Only `models/base.py` changed** (plus one new test file). Every other source
file, and every pre-existing security test, is byte-identical to the R3.4
snapshot.

---

## 1. What R3.4 left open, stated as root causes

R3.4 replaced name-based type identity with a registry "keyed by the type object
itself". The registry was keyed by the object, but every *lookup* was still an
equality operation. Four defects were recorded:

| # | Severity | Root cause | R3.4 location |
| --- | --- | --- | --- |
| N-1 | CRITICAL | `_type_token` → `_TRUSTED_TYPE_TOKENS.get(cls)` hashes the candidate and runs its metaclass `__eq__`, so a forged `float` inherited the `float` token | `_type_token` |
| N-2 | HIGH | `type(value) not in _approved_dataclass_types()` (a `frozenset`) and `_APPROVED_SERIALIZERS.get(type(value))` both hash the candidate | `_canonical`, `_value_type_ok`, `_type_signature` |
| N-3 | HIGH | `type(value) in (float, int, str, bytes, bytearray)` in `_normalize_payload` / `_value_type_ok` / `_type_signature` is equality-based, so a forged scalar survived ingestion and hid terminal-value dominance | `_normalize_payload`, `_value_type_ok`, `_type_signature` |
| N-4 | MEDIUM | `_TRUSTED_TYPE_TOKENS` was a module-level mutable `dict` reachable through a reference | module scope |

The single shared root cause is: **`in` and `.get` on a type-keyed structure run
user code.** `is` does not.

## 2. Reproduced before any fix (Phase 0)

All four exploits were re-run against the pristine R3.4 snapshot before touching
the implementation, to confirm the audit's findings and to have a
before/after measurement.

| Exploit | R3.4 result | Expected (secure) |
| --- | --- | --- |
| N-1 forged `float`, post-hoc swap | `is_formal_evidence() is True`, fingerprint **byte-identical**, published median **1000.0** | standing revoked, median **20.0** |
| N-2 forged `ShareCount` | passed the approved-dataclass policy, denominator gate bypassed | refused, `B` excluded from consensus |
| N-3 forged `tv_percent_of_ev` | DCF weight **1.0** (dominance hidden) | refused; genuine 0.95 dominance keeps weight **0.5** |
| N-4 registry | `_TRUSTED_TYPE_TOKENS[Threat] = ...` succeeded | immutable |

## 3. The fix

### 3.1 One identity primitive

A new section at the top of `models/base.py` defines the only membership
semantics the module may use:

```python
def _identity_contains(candidate, approved) -> bool:
    return any(candidate is item for item in approved)

def _identity_get(candidate, registry):
    for key, value in registry:
        if candidate is key:
            return value
    return None
```

`is` cannot be overridden by a metaclass, so **no user code runs during a type
comparison**. That property, not any particular call site, is the fix.

### 3.2 Identity-safe containers (removes the footgun, not just today's callers)

Converting call sites alone would leave a second, equality-based membership
implementation reachable through the module's own internal API. Two containers
close that permanently:

* `_IdentityTypes(tuple)` — an immutable tuple whose `__contains__` compares with
  `is`. `_approved_dataclass_types()`, `_approved_enum_types()`,
  `_EXACT_SCALARS` and `_EXACT_CONTAINERS` are all instances, so
  `cls in _approved_dataclass_types()` is now identity-only **by construction**.
* `_IdentitySerializerRegistry` — an immutable `type → serializer` registry whose
  `get`/`__getitem__`/`__contains__`/`__iter__` are identity-only and whose
  `__setitem__`/`__delitem__` raise `TypeError`. This replaces R3.4's
  `MappingProxyType`, which was immutable but still hashed on read.

There is now exactly one answer to "is this type approved", and it is `is`.

### 3.3 Registry immutability (N-4)

`_TRUSTED_TYPE_TOKENS` is a `tuple` of `(type, token)` pairs, assigned in a single
statement after both allow-lists resolve completely. `_UNTRUSTED_TYPE_IDS` — the
per-object cache for *unregistered* classes, used only by the structural encoder
— is keyed by `id(cls)` (an `int`) with the class stored alongside and re-checked
with `is`, so `id` reuse after collection cannot alias two classes and a forged
`__hash__`/`__eq__` cannot redirect a lookup.

### 3.4 Call sites converted

| Function | Before | After |
| --- | --- | --- |
| `is_approved_enum_type` | `cls in _approved_enum_types()` | `_identity_contains(cls, ...)` |
| `is_approved_dataclass_type` | *(new)* | `_identity_contains(cls, ...)` |
| `_serializer_for` | `_APPROVED_SERIALIZERS.get(type(v))` | identity registry `.get` |
| `_canonical` strict gate | `type(v) in _STRICT_SCALARS or ...` | `_identity_contains(...)` |
| `_canonical` container branch | `type(v) not in exact` (dict) | `_is_exact_container(v)` |
| `_canonical` record branch | `type(v) not in _approved_dataclass_types()` | `is_approved_dataclass_type(...)` |
| `_normalize_payload` | `type(v) in (float, int, str, ...)` | `_identity_contains(...)` |
| `_value_type_ok` | `type(v) in (...)` ×3 | `_is_exact_scalar` / `_is_exact_container` / `_serializer_for` |
| `_type_signature` | `type(v) in (list, tuple)` etc. | `_identity_contains(...)` |
| `_build_trusted_type_tokens` | `set` union, `in` | `_identity_contains`, `_type_sort_key` |

A final sweep for `type(x) in`, `.get(type(...))`, and membership on the old
registries returns no hits in `models/base.py` outside comments.

## 4. Verification

### 4.1 Full suite

| Run | Result |
| --- | --- |
| R3.4 baseline | **2213 passed, 7 skipped** |
| R3.5, fixed order | **2269 passed, 7 skipped** |
| R3.5, `--randomly-seed=1` | 2269 passed, 7 skipped |
| R3.5, `--randomly-seed=2` | 2269 passed, 7 skipped |
| R3.5, `--randomly-seed=3` | 2269 passed, 7 skipped |

2269 − 2213 = **56**, exactly the new tests. Zero regressions, zero skips added
(the one `skipif` in the new file is the R3.4-snapshot non-vacuity check, and the
snapshot was present, so it executed).

### 4.2 New regression suite — non-vacuity

`tests/test_t12_1_4_r3_5_identity_only_types.py` (56 tests) attacks the *vector*,
not the fix: each hostile metaclass records whether the security path ever called
its `__hash__`/`__eq__`, and every exploit is driven through the real
`ValuationModel.run` / `_authorize_result` / `ModelAgreementAnalyzer` paths.

| Tree | Result |
| --- | --- |
| **R3.4 (pristine)** | **42 failed, 14 passed** |
| **R3.5 (fixed)** | **56 passed** |

The 42 failures cover **23 distinct test functions**. The 14 that pass on both
are legitimate: positive controls (the genuine `ShareCount` still encodes; an
honest 0.95 TV percentage still halves the DCF weight; a foreign enum is still
refused) and the `_HashOnlyMeta` variant, which was never exploitable because a
hash collision alone does not satisfy a dict lookup without `__eq__`. Every
equality-based (`__eq__`) vector fails on R3.4 and passes on R3.5.

Metaclass flavours covered: `__eq__`-only, `__hash__`-only, `__hash__`+`__eq__`,
`__eq__` that raises, and `__eq__` that re-enters the security path.

### 4.3 The four exploits, after the fix

| Exploit | R3.5 result |
| --- | --- |
| N-1 post-hoc forged float | `is_formal_evidence() is False`, `_is_authorized_result() is False`, fingerprint **differs**, median **20.0**, `B` display-only |
| N-1 hostile value from `calculate()` | stripped at ingestion to exact `float` 20.0; no behavioural disagreement survives |
| N-2 forged `ShareCount` | `_payload_type_violations == ["share_count"]`, excluded from weights, median 20.0 |
| N-2 nested in `assumptions` / `breakdown` | caught by the recursive policy walk |
| N-3 forged `tv_percent_of_ev` | revoked; genuine 0.95 dominance keeps DCF weight **0.5**, forged comparison override cannot reach 1.0 |
| N-4 registry mutation | `TypeError` / `AttributeError`; registry is a `tuple` |

### 4.4 Positive controls (no over-rejection)

18-ticker basket through the real pipeline:

```
tickers=18  results=112  type_violations=0
unintended formal rejections (success but not formal): 0
golden rows identical: True
```

### 4.5 Golden artifacts and historical protections

* `tests/golden/report_fingerprints.json` —
  `09835c38fcc9d87ca5114ed2bbb7fdfb64549b85895dee02fabd5b5fecb44a6a`,
  **byte-identical** to baseline.
* Historical corpus: **17 passed, 0 failed** — every R2/R3/R3.1/R3.2/R3.3/R3.4
  and F-2/F-3 protection re-exercised.
* Pre-existing security tests (`r3_2`, `r3_4` and the other immutable-identity
  suites) are **byte-identical** to R3.4 — no test was weakened, no assertion
  relaxed, no skip or xfail added.

### 4.6 Static checks

`pyflakes` clean on `models/base.py` and the new test file.

## 5. Residual risk and limits

1. **Module-global rebinding.** Any code that can execute inside the process can
   do `models.base._TRUSTED_TYPE_TOKENS = ...`. That requires write access to the
   module namespace — equivalent to arbitrary code execution, which no in-process
   defence can survive. It is unchanged from every prior round and is out of
   scope; the fix removes the *data-driven* path, not the *code-execution* path.
2. **`id()` reuse.** Handled, not merely mitigated: `_UNTRUSTED_TYPE_IDS` stores
   the class object and re-checks with `is` on every hit, so a recycled `id`
   returns a miss and mints a fresh token rather than aliasing two classes.
3. **Non-strict `_canonical` is a structural encoder.** It commits a scalar
   subclass by its base value, so two distinct forged `float` classes can produce
   the same structural body. This is deliberate and harmless: the body is never
   an authorization decision, and the identity used by the security path
   distinguishes them. `test_non_strict_never_mints_trusted_identity` pins this.
4. **Standing is a state predicate.** Restoring the exact authorized payload
   regains standing. This is R3's documented semantics, unchanged here.

## 6. What an independent audit should try to break

1. A metaclass that overrides `__hash__`, `__eq__`, `__ne__`, `__instancecheck__`,
   `__subclasscheck__`, or `__class__` and presents as any approved type.
2. `__eq__` that re-enters `_type_token`/`_canonical` mid-comparison (reentrancy).
3. `__eq__`/`__hash__` that raise, to see whether an exception can become an
   approval or a crash on the security path.
4. A dataclass clone with copied `__module__`/`__qualname__` and matching fields.
5. Forged values nested inside `breakdown`, `assumptions`, lists, dicts, tuples,
   sets, and inside dataclass fields.
6. Attempts to mutate `_APPROVED_SERIALIZERS`, `_TRUSTED_TYPE_TOKENS`,
   `_approved_dataclass_types()`, `_EXACT_SCALARS` through a reference.
7. The same forgery supplied directly by `calculate()` versus swapped in after
   authorization.
8. Positive controls: the genuine types must still encode and still be
   authorized.

## 7. Files changed

* `models/base.py` — identity-only primitive, identity-safe containers,
  immutable registry, all equality-based type decisions converted.
* `tests/test_t12_1_4_r3_5_identity_only_types.py` — new (56 tests).
* `docs/audit/T12_1_4_R3_5_IDENTITY_ONLY_TYPE_VERIFICATION.md` — this report.

No other file changed. No commit, push, merge or PR was made.
