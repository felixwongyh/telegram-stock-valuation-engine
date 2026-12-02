# T12.1.4R3.4 — Authorization-Time Type Revalidation

**Scope:** close the three residual defects the T12.1.4R3.3 independent audit
recorded as still open (verdict at R3.3: **FAIL**). Not a redesign of Result
Integrity; not an expansion of SOTP valuation scope.

**Governing rule (new, supersedes the weaker R3.2 phrasing):**

> No result may retain formal authorization unless its complete current payload
> passes the same exact-type policy that was applied when authorization was
> issued.

R3.2/R3.3 phrased the rule as "the fingerprint and the consumed data are the same
data." That was necessary but not sufficient, because the fingerprint itself was
forgeable and the policy was only ever enforced on the *write* path.

**Status:** implementation complete, **awaiting a new independent adversarial
audit**. This report does not declare a final security PASS.

**Baseline:** `HEAD = 69465f9`, 34 pre-existing uncommitted entries. No commit,
push, merge or PR was made. **Only `models/base.py` changed** (plus the new test
file); every other source file is byte-identical to the R3.3 audit baseline.

---

## 1. What R3.3 left open, stated as root causes

The R3.3 audit recorded F-A (CRITICAL), F-B (HIGH) and F-C (MEDIUM). They reduce
to five named root causes, all in `models/base.py`:

| # | Root cause | Location (R3.3 tree) |
| --- | --- | --- |
| 1 | Type identity built from modifiable `__module__`/`__qualname__` | `_type_signature` (`name = f"{type(value).__module__}.{type(value).__qualname__}"`) |
| 2 | Same-name but different Python type objects produce identical identity | `_type_signature`, `_canonical` `__record__`/`__container__`/`__enum__` branches |
| 3 | `_canonical` did not uniformly enforce the exact-type policy | `_canonical` (no policy gate at all) |
| 4 | `_authorization_of` only compared the fingerprint, never re-checked the payload type policy | `_authorization_of` |
| 5 | Public `result.breakdown` type pollution changed analyzer behaviour without revoking authorization | `_authorization_of` + `is_formal_evidence` path |

## 2. Reproduced before any fix (Phase 0)

Both exploits were re-run against the unmodified tree through the **real**
`ValuationModel.run()` and the **real** `ModelAgreementAnalyzer`:

```
F-A  spoofed builtins.float
  forged class claims __module__="builtins", __qualname__="float"
  formal after swap      = True            <-- BUG
  fingerprint identical  = True            <-- BUG
  ATTACK median=20.0 -> 1000.0, n_solved 3 -> 3

F-B  same-name dataclass clone
  canonical identical    = True            <-- BUG
  type_signature identical = True          <-- BUG
  assumptions/breakdown/notes authorized after clone swap = True  <-- BUG
```

The 50× median movement (and the weighted-median movement 20.0 → 260.0 via the
TV-dominance down-weight) is the harm F-A names.

## 3. The fix, by root cause

### 3.1 Root causes 1 & 2 — unforgeable type identity

A trusted-token registry replaces every name-based identity:

```python
_TRUSTED_TYPE_TOKENS: Dict[type, str]   # keyed by the *type object*
```

* built once from the trusted registry (the exact builtin table plus the
  import-resolved dataclass/enum/serializer allow-lists);
* builtins get literal labels (`"float"`), project types get deterministic
  `"@N"` tokens ordered by the **registry's own** classes;
* nothing is reconstructed from `__module__`/`__qualname__`, so there is no name
  to forge.

`_type_identity(cls)` returns the trusted token, or — for a class that is not in
the registry — a per-type-object token (`"!N"`) keyed by the class object. Two
distinct classes with identical names therefore get **different** identities, and
a forged name buys nothing.

`_type_signature`, and the `__record__` / `__container__` / `__enum__` branches of
`_canonical`, all emit `_type_identity(type(value))`. The remaining
`__module__.{__qualname__}` uses are **diagnostic only** (`_describe_type`) and
never feed a digest or a decision.

### 3.2 Root cause 3 — `_canonical` fails closed

`_canonical` gained a `_strict` mode. With `_strict=True` every node must be an
exact builtin, an exactly-approved project type, or an exact container of those;
anything else raises `FingerprintError` **before** any name could be consulted:

* scalar subclasses (`float`/`int`/`str`/`bytes`/`bytearray`/`Decimal`) → refused;
* container subclasses (`dict`/`list`/`tuple`/`set`/`frozenset`) → refused;
* dataclass subclasses, same-name clones, unregistered dataclasses, slotted
  objects → refused;
* foreign enums → refused;
* unknown objects → refused;
* dict **keys** are checked as well as values, and the policy recurses.

`_strict=False` remains the *structural* encoder. This is deliberate: the R3.1
and R3.2 suites assert that `_canonical` can describe an arbitrary object graph,
and those tests are contract, not accident. Splitting the two roles is what lets
the policy tighten without weakening an existing guarantee.

### 3.3 Root cause 4 — revalidate on read

`_authorization_of` now re-runs the full policy over the payload **as it is now**,
before the fingerprint comparison:

```python
try:
    violations = _payload_type_violations(result)
except Exception:          # any failure to validate means "not proven"
    return None
if violations:
    return None
```

This check does not depend on the digest at all, so it holds even if a future
digest were again forgeable. A validation error is a refusal, never a grant.

### 3.4 Root cause 5 — no unauthorized data reaches a consumer

`is_formal_evidence()` is the single choke point the analyzer consults, and it
re-derives from the registry on **every** call — there is no cached eligibility
to go stale between stages. A public `result.breakdown[...] = ...` write (or an
attribute swap) changes the digest and/or the policy verdict, so standing is lost
immediately and the analyzer excludes the result.

### A note on keeping the digest total

The digest must remain a *total* function: a value-preserving type swap has to
change it (that is how R3.2 Finding 1 is caught), so the fingerprint cannot simply
raise on an unapproved type. The design therefore separates concerns:

* the **digest** stays total and commits an unforgeable per-type token, so two
  classes never collide;
* the **policy** refusal is enforced independently by `_payload_type_violations`
  at authorization and on every read.

A regression test (`test_encoder_policy_and_runtime_policy_agree`) asserts the
encoder policy and the runtime policy answer identically across a sample set, so
the two implementations cannot drift apart silently.

## 4. Verification

| Check | Result |
| --- | --- |
| Full suite, default order | **2213 passed, 7 skipped** (2168 baseline + 45 new) |
| Full suite, random order seeds 1/2/3 | **2213 passed, 7 skipped** each |
| `tests/golden/report_fingerprints.json` | **byte-identical** (`09835c38…`) |
| 18-ticker basket | **112 results, 0 type violations**, golden rows match |
| `pyflakes` on changed files | clean |
| Files changed | `models/base.py` only (+ new test file) |

### 4.1 The new tests are not vacuous

Running the behavioural tests against the **pre-fix** `models/base.py`
(`ae97b4b4…`) produces **9 failures**, including the original attack:

```
FAILED …::test_forged_value_cannot_contaminate_the_median
FAILED …::test_public_breakdown_write_cannot_raise_dcf_weight
FAILED …::test_swap_between_stages_cannot_reach_final_output
FAILED …::test_forged_float_revokes_standing
… (9 total)
E  assert 3 == 2   # n_solved, with median_value=1000.0
```

19 tests pass pre-fix (the positive controls and the already-closed historical
protections), which is the expected split.

### 4.2 Attack surface after the fix

`/tmp/r34/phase67.py` — 40/40 checks:

* **Historical (25):** `copy.copy`, `copy.deepcopy`, `dataclasses.replace`,
  `pickle`, in-place attribute mutation, in-place dict mutation, nested list
  mutation, external alias mutation, mutation+restoration, `ModelIdentity`
  replacement, authority replacement, identity rebind refusal, unknown object,
  depth overflow, cycle, `float` subclass, `Decimal` subclass, container subclass,
  enum subclass, dataclass subclass, frozen serializer registry, private slot
  commitment, finalizer cleanup, `id` reuse isolation.
* **Real consensus (15):** with the original attacks — forged median stays
  **20.0**, `n_solved` does not increase, DCF weight stays **0.5**, weighted
  median stays **20.0**; and the positive controls (honest result formal and in
  the consensus at 42.0) still hold.

## 5. What is *not* claimed

* No claim of final security PASS. This round closes the three named findings and
  the five named root causes; an independent audit should attempt to reopen them
  and to find new ones.
* `breakdown` remains a plain mutable dict. Deep immutability was rejected in
  R3 for the documented JSON-safe contract; the fallback is complete
  payload-integrity checking, now enforced on *both* the write and the read path.
* The per-process token numbering (`"@N"`, `"!N"`) is stable within a process and
  intentionally not portable across processes. Nothing persists a fingerprint, so
  cross-process stability is not required. Golden report artifacts contain no
  fingerprints.
