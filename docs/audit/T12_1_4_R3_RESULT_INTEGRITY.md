# T12.1.4R3 — Result Integrity & Authorization Ownership

**Status:** implementation complete, awaiting fresh independent adversarial audit.
**Branch:** `fix/t12-1-4-immutable-model-identity`
**Predecessor:** T12.1.4R2 independent audit — **FAIL (CRITICAL)**,
`/tmp/t1214audit/T12_1_4_R2_INDEPENDENT_AUDIT.md`
**Directive:** 宁可少一只 Solved，也不能多一只错误的 Solved。

No commit, push, merge, or PR was made. T13 was not started.

---

## 1. Root cause

T12.1.4R bound authorization to the **identity object**. `_ISSUED_IDENTITIES`
proved that a `ModelIdentity` had been issued by a registered model class, and
`is_formal_evidence()` consulted it. It never proved that the object *holding*
that identity was the object the model produced.

Two properties of ordinary Python made that fatal:

1. `copy.copy(result)` copies `__dict__` **by reference**. The clone therefore
   held the *same* `ModelIdentity` object, which was still in the issuance
   registry and still genuine. The clone was a different result carrying a
   valid receipt.
2. Nothing recomputed anything at decision time. `value_per_share` and
   `breakdown` were plain dataclass fields, so an ordinary attribute write or a
   `dict` mutation after the model returned left the verdict intact.

Reproduced by the R2 audit:

```python
clone = copy.copy(genuine_result)
clone.value_per_share = 99999.0
clone.is_formal_evidence()      # True — the defect
```

The measured downstream harm, reproduced in this round with the new check
disabled:

```
genuine           : formal=True  median=173.82935948595414 solved=1
value-swap bypass : formal=True  median=99999.0             solved=1   <-- R2 behaviour
```

The test blind spot was structural: `test_b5` covered `copy.deepcopy(res)` (which
resets identity via `__post_init__`) but never `copy.copy(res)`, and no test
bound a valuation field to the provenance payload.

---

## 2. Authorization owner binding

Authorization is now a separate, owner-bound record, `_ResultAuthorization`,
held in `_AUTHORIZED_RESULTS` keyed by `id(result)`:

| Dimension | How it is bound |
| --- | --- |
| Exact result owner | `weakref.ref(result)`; the check requires `auth.owner() is result` |
| Stable model identity | `identity_id = id(result._identity)` — object identity, not value |
| Evidence authority | `authority_id = id(result.evidence_authority)`, or `None` |
| Evidence fingerprint | SHA-256 over the complete verdict-bearing payload |
| Complete payload | the fingerprint *is* the payload commitment (section 3) |
| Schema / version | `_AUTHORIZATION_SCHEMA = 1`; a bump invalidates every prior record |

`_authorization_of()` fails closed on **every** mismatch: absent entry, dead
owner, a different object at the same address, a schema bump, a changed
identity, a changed authority, or a changed fingerprint.

### Object-ID reuse

`id()` is never trusted on its own:

* the owner is a weak reference, so the entry dies with the result;
* the check compares `auth.owner() is result`, so a *new* object at a recycled
  address is a different object and is rejected;
* `_discard_authorization` removes the entry only when it is still the expected
  record, so collecting an old result cannot evict a live one that reuses its
  address;
* finalizer handles are tracked in `_FINALIZERS` and detached on
  re-authorization, so no handle leaks and no second finalizer stacks up.

Both properties are covered by tests (`test_authorization_registry_does_not_leak`,
`test_recycled_id_cannot_inherit_authorization`).

### Where authorization is issued

`_stamp_identity` (R2) attaches the identity. `_authorize_result` (R3) mints the
owner-bound record, and is called exactly once at the **outermost** model
boundary:

* the `calculate`/`run` guard authorizes on return, **unless** `run` is
  assembling the result;
* `run` sets `_defer_authorization = True` around its body and authorizes after
  its final mutation (`_validate`, `apply_share_basis_gate`). No model overrides
  `run`, so the flag cannot be bypassed by a subclass.

This ordering is why a half-built payload is never frozen or authorized.

---

## 3. Payload fingerprint coverage

`_result_fingerprint()` digests, under the schema version:

```
model_name, status, value_per_share, enterprise_value, equity_value,
assumptions, notes, breakdown, data_quality_score, share_count,
comparability, share_basis, evidence_authority
plus identity_id and identity_canonical
```

These are every field a consumer of `ValuationResult` reads to decide formal
eligibility, the displayed valuation, the solved count, the consensus median,
model weights, model agreement, comparability, or display-only classification.
`evidence_authority` is included because the SOTP gate re-consults it.

Canonicalisation (`_canonical`) guarantees:

* **deterministic** — dicts are sorted, sets are sorted by their canonical JSON;
* **`None` ≠ `0`** — `None` stays `None`, numbers are tagged;
* **NaN / inf are explicit** — tagged `{"__float__": "nan"|"inf"|"-inf"}` so they
  cannot silently compare equal or serialise as a bare token;
* **exact floats** — `repr()` round-trips a binary64; `str()` would not;
* **nested changes detected** — mappings, sequences, sets and objects exposing
  `as_dict()` (e.g. `ShareCount`) are walked recursively, so a change inside a
  nested dict or list changes the digest;
* **list vs tuple equivalence** — the same contents fingerprint identically, so
  an innocent round-trip is not mistaken for a mutation;
* **bounded depth** — pathological nesting fails closed at depth 32.

The fingerprint is **checked by the eligibility decision**, not merely reported:
`is_formal_evidence()` calls `_is_authorized_result(self)` before reading any
other state, and that recomputes the digest every time.

---

## 4. Mutation policy

The chosen policy is a hybrid, documented honestly:

**Finalize before authorizing, and retain a complete payload-integrity check.**

* `ValuationResult.__setattr__` refuses, on a finalized result, every rebinding
  of a verdict-bearing field (`_FROZEN_AFTER_AUTH`). The error is explicit:
  build a new result and revalidate.
* `model_name` is the one exception (`_MUTABLE_DISPLAY_FIELDS`). The code's own
  contract says the label is display metadata and the security decision reads
  `_identity`; refusing it would break the R-1 rename test. It is not a hole: a
  relabel changes the fingerprint, so the renamed result **loses** standing. The
  worst a caller can do is demote a result it is looking at.
* `_identity` rebinding is always refused (unchanged from R2).
* Nested containers are **not** converted to immutable types. `breakdown` is the
  documented JSON-safe reporting payload, and freezing it to tuples would break
  `json.loads(json.dumps(p)) == p` (an existing contract asserted by
  `test_02_reporting_payload_remains_a_json_serializable_dict`). Deep
  immutability of a nested dict is therefore impractical, and the task
  explicitly sanctions the fallback: *"If full immutability is impractical,
  retain a complete payload-integrity check that invalidates authorization after
  any relevant mutation."*
* Consequently no claim of frozen-dataclass protection over nested dicts is
  made. Instead every nested mutation — `breakdown[...] = ...`, `notes.append`,
  `assumptions.append`, `comparability[...] = ...`, a retained alias, or an
  `object.__setattr__` bypass — changes the fingerprint and revokes standing.
  All are tested.

`object.__setattr__` still reaches every field. That is arbitrary in-process code
execution, which no Python object can defend against and which the R2/T12.1.2
issuance note already scopes out. The point is that it does **not** buy standing:
the fingerprint refuses the result afterwards. This is asserted directly in the
`*_bypass_*` tests.

---

## 5. Copy and serialization semantics

| Operation | Identity | Authorization | Behaviour |
| --- | --- | --- | --- |
| `copy.copy` | shared (immutable) | **lost** | payload containers deep-copied, so the clone cannot corrupt the original |
| `copy.deepcopy` | new copy | **lost** | fully independent |
| `dataclasses.replace` | reset by `__post_init__` | **lost** | `_authorized` defaults to `False` |
| `pickle` round-trip | reset by `__setstate__` | **lost** | identity reset to `_UNTRUSTED_IDENTITY` |
| JSON round-trip | not carried | **lost** | rebuilt result is untrusted by construction |

Safe default: **a cloned or deserialized result has no formal authorization.**
Re-granting requires a trusted path to revalidate the complete result and call
`_authorize_result`, which re-commits the current payload.

One subtlety worth recording: a plain `copy.copy` shares nested containers, so a
clone's `breakdown` mutation would have corrupted the **original**. That is not a
privilege escalation, but it is a cross-object integrity failure, so `__copy__`
deep-copies the payload. `test_attack_b_clone_does_not_corrupt_the_original`
pins it.

---

## 6. The previous exploit, before and after

Against the real SOTP result (`173.82935948595414`) and the real
`ModelAgreementAnalyzer` path:

```
# authorization layer disabled (simulates R2)
genuine           : formal=True  median=173.82935948595414 solved=1 do=[]
value-swap bypass : formal=True  median=99999.0             solved=1 do=[]      <-- FAIL
breakdown mutate  : formal=True  median=173.82935948595414 solved=1 do=[]

# authorization layer enabled (this round)
genuine           : formal=True  median=173.82935948595414 solved=1 do=[] w={'SOTP': 1.0}
value-swap bypass : formal=False median=None  solved=0 do=['SOTP'] w={}
breakdown mutate  : formal=False median=None  solved=0 do=['SOTP'] w={}
clone+value       : formal=False median=None  solved=0 do=['SOTP'] w={}
```

A mutated result can no longer contribute to formal consensus at all: it is not
formal, so it is excluded from the solved count, the median, and the weights, and
it is reported as display-only.

### Note on defence in depth

The `copy.copy` + value-mutation path is *also* caught by the T12.1.1/T12.1.2
segment-assessment seal, because a SOTP result carries an authority whose
fingerprint covers the payload. That is why some copy attacks still fail when the
new authorization layer is disabled. To prove the **new** layer is what stops the
remaining attacks, the test module includes a non-SOTP (`DCF`) section where no
segment seal applies:

```
test_non_sotp_shallow_copy_is_denied_by_the_authorization_layer
test_non_sotp_in_place_mutation_is_denied_by_the_authorization_layer
test_non_sotp_nested_alias_is_denied_by_the_authorization_layer
test_non_sotp_identity_swap_is_denied_by_the_authorization_layer
```

Disabling `_is_authorized_result` makes these fail. They are the regression
tests for *this* fix specifically.

---

## 7. Nested alias tests

`test_attack_i_retained_alias_after_finalization_revokes` holds
`result.breakdown` across the model's return, then mutates it. The result was
formal, and is not formal afterwards. The same is proven for `notes`,
`assumptions`, `comparability`, and `share_count`
(`test_share_count_changes_revoke_standing`, parametrised over
`None → value`, `value → None`, and `value → different value`).

A payload-identical replacement (`test_value_identical_share_count_replacement_keeps_standing`)
keeps standing, because the fingerprint commits to content, not object identity —
otherwise legitimate revalidation would be impossible.

---

## 8. Adversarial reproductions (Phase 5)

| Attack | Test | Outcome |
| --- | --- | --- |
| A — in-place value | `test_attack_a_in_place_value_mutation_is_refused` | `AttributeError`; value and standing unchanged |
| B — shallow copy | `test_attack_b_shallow_copy_carries_no_authorization`, `..._value_write_cannot_reach_consensus` | clone not formal; median `None` |
| C — nested breakdown | `test_attack_c_nested_breakdown_mutation_revokes`, `..._on_original_revokes` | not formal |
| D — comparability | `test_attack_d_comparability_mutation_revokes`, `..._rebinding_is_refused` | not formal / refused |
| E — evidence authority | `test_attack_e_authority_transplant_revokes`, `..._rebinding_on_original_is_refused`, `..._swap_bypass_revokes` | not formal / refused |
| F — status | `test_attack_f_status_mutation_revokes` (both directions) | not formal |
| G — identity / display | `test_attack_g_model_name_substitution_cannot_raise_standing`, `..._identity_substitution_is_refused`, `..._identity_swap_bypass_revokes` | demoted or refused |
| H — original in-place | `test_attack_h_*` (incl. consensus median) | refused / revoked; median `None` |
| I — nested alias | `test_attack_i_retained_alias_after_finalization_revokes` | revoked |

45 tests in `tests/test_t12_1_4_r3_result_integrity.py`. With
`_is_authorized_result` short-circuited, **14 of them fail**, which is what makes
them meaningful rather than decorative.

---

## 9. Downstream consensus (Phase 6)

`test_attack_h_in_place_bypass_cannot_move_the_consensus_median` is parametrised
over `value`, `status`, and `breakdown`, and asserts against the real
`ModelAgreementAnalyzer`:

* `is_formal_evidence()` is `False`;
* the genuine median is `173.82935948595414`, and the forged median is `None`
  (never `99999.0`);
* `n_solved == 0`;
* `"SOTP"` appears in `display_only_models`;
* `model_weights == {}`.

`test_positive_control_genuine_result_is_formal_and_authorized` proves the
un-attacked path still yields `n_solved == 1`, the true median, and weight `1.0`,
so the gate did not simply block everything.

---

## 10. Preserved earlier protections (Phase 7)

All T12 suites pass together (210 tests):

| Round | Protection | Status |
| --- | --- | --- |
| R-1 | direct `ModelIdentity` forgery | intact (`test_r1_*`) |
| R-1 | cross-model identity transplant | intact |
| R-2a | `verified_multiple_basis` binding | intact |
| R-2b | capability vs actual attestation | intact |
| R-5 | unknown identity fails closed | intact |
| R-3 | public-API receipt issuance boundary | intact |
| R-2 | production SOTP diagnostic-only boundary | intact |

Four pre-existing tests needed adjustment because they mutated a result after
finalization. In every case the change **strengthens** the assertion — none was
weakened, deleted, skipped, or xfailed:

* `test_b4_replaced_assessment_object_is_refused` and
  `test_b9_cross_result_reuse_of_an_issued_assessment`: reach past the new
  ergonomic guard with `object.__setattr__` so the *fingerprint* is what refuses
  the transplant. This tests the deeper layer.
* `test_f2_stripping_breakdown_keys_does_not_launder_a_diagnostic`: now asserts
  the ordinary write raises `AttributeError` *and* that the bypassed variant
  still fails closed.
* `test_r1_genuine_issuance_still_reaches_formal_standing`: goes through
  `_authorize_result`, as the real model boundary does.

`tests/_identity_support.py:stamped` now authorizes after stamping, mirroring
production.

---

## 11. Regression counts (Phase 8)

| Run | Result |
| --- | --- |
| Baseline (R2) | 2043 passed, 7 skipped |
| Full suite, fixed order | **2088 passed, 7 skipped** |
| Randomized order 1 | 2088 passed, 7 skipped |
| Randomized order 2 | 2088 passed, 7 skipped |
| Randomized order 3 | 2088 passed, 7 skipped |
| T12 suites together | 210 passed |

The delta is exactly the 45 new tests. No pre-existing test was removed.

### Golden fingerprints

All 53 files in the Phase 0 golden manifest verify `OK`
(`sha256sum -c /tmp/t1214r3/evidence/golden_hashes.txt` → 53 OK, exit 0).

`tests/golden/report_fingerprints.json` (18 tickers) is byte-identical to the
baseline: `09835c38fcc9d87ca5114ed2bbb7fdfb64549b85895dee02fabd5b5fecb44a6a`.
`git diff` on `tests/golden/` and `tests/golden_report.py` is empty.
`tests/test_golden_report.py` and `tests/test_avgo_audit_remediation.py` pass
(18 tests).

---

## 12. Residual limitations

1. **`object.__setattr__` and direct `__dict__` writes still reach the payload.**
   No Python object can prevent this; it is arbitrary in-process code execution.
   The guarantee is that such a write cannot buy standing — the fingerprint
   refuses the result. Anything able to rewrite both the payload *and* re-mint
   `_authorize_result` has full in-process control and is out of scope, as stated
   since T12.1.2.
2. **Nested containers are mutable.** `breakdown`, `comparability`, `notes`,
   `assumptions` are plain dicts/lists. Immutability is enforced by detection
   (fingerprint mismatch) rather than by refusal. This is the documented
   fallback, chosen to preserve the JSON-safe reporting contract.
3. **`model_name` remains writable.** It is display metadata. Writing it demotes
   the result (fingerprint change), never promotes it.
4. **The fingerprint is recomputed on every `is_formal_evidence()` call.** That is
   the cost of failing closed. It is a SHA-256 over a small dict and is not on a
   hot path in tests (full suite: 32 s).
5. **The non-SOTP consensus assertion is deliberately weaker.**
   `test_non_sotp_in_place_bypass_does_not_reach_consensus` asserts
   non-formality rather than a `None` median, because a `DCF` result is not a
   consensus participant in the frozen fixture. The median-level proof is carried
   by the SOTP tests, which is the model the audit measured.
6. **Authorization is in-process only.** It is not a cryptographic receipt; it
   does not survive serialization by design (section 5). A distributed deployment
   would need a signed equivalent, which is out of scope here.

---

## 13. Files changed

| File | Change |
| --- | --- |
| `models/base.py` | `_ResultAuthorization`, `_AUTHORIZED_RESULTS`, `_FINALIZERS`, `_canonical`, `_result_fingerprint`, `_authorize_result`, `_authorization_of`, `_is_authorized_result`, `_discard_authorization`; `__setattr__` freeze policy; `__copy__`/`__deepcopy__`/`_clone`/`__getstate__`/`__setstate__`; `is_formal_evidence` authorization check; `run` deferral |
| `tests/_identity_support.py` | `stamped` authorizes |
| `tests/test_t12_1_4_r3_result_integrity.py` | new, 45 tests |
| `tests/test_t12_1_2_evidence_authenticity.py` | 2 tests reach past the guard to test the fingerprint |
| `tests/test_t12_1_3_trusted_verifier_boundary.py` | 1 test asserts refusal + bypass fails closed |
| `tests/test_t12_1_4_immutable_identity.py` | positive control authorizes |

---

## 14. Reproducing the evidence

```bash
cd /workspace/t12-1-4-immutable-identity
/workspace/telegram-stock-valuation-engine/.venv/bin/python -m pytest tests/ -q -p no:randomly
/workspace/telegram-stock-valuation-engine/.venv/bin/python -m pytest tests/ -q -p randomly   # x3
/workspace/telegram-stock-valuation-engine/.venv/bin/python -m pytest tests/test_t12_1_4_r3_result_integrity.py -q
sha256sum -c /tmp/t1214r3/evidence/golden_hashes.txt
```

Stopping here. Awaiting a fresh independent adversarial audit.
