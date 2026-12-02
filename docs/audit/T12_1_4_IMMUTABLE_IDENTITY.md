# T12.1.4 — Immutable Model Identity & Reachable Evidence Authorization

**Branch:** `t12-1-4-immutable-identity`
**Scope:** Close the five findings of independent audit T12.1.3R (verdict **FAIL**).
**Verdict:** PASS — each finding has a reproduction that fails before the change
and passes after, and R-2 carries a positive control proving the capability gate
refuses *production* SOTP formal standing without refusing SOTP itself.

---

## 0. Summary of findings and dispositions

| Finding | Severity | Disposition |
|---|---|---|
| **R-1** rename attack on `model_name` | CRITICAL | **Fixed** — immutable `ModelIdentity` |
| **R-2** unreachable formal eligibility | HIGH | **Fixed as designed** — structured capability state + enforcement (Option 2) |
| **R-3** issuance bypass | HIGH | **Fixed** — private issuance path only; authority bound to identity |
| **R-4** kwarg injection | HIGH | **Fixed** — base-class guard on every model |
| **R-5** unknown-identity handling | MEDIUM | **Asserted as deliberate** — fail-open for labelled buckets, fail-closed for nameless |

The directive for R-2 was explicit: **do not remove SOTP support**, but
production SOTP must remain **diagnostic-only until an independently verifiable
peer-multiple evidence pipeline exists**, and the following shortcuts are
forbidden — `market.ev_to_ebitda`, static sector multiples, hardcoded or assumed
multiples, or any evidence that is not independently verifiable. Option 2 is
implemented literally: the limitation is *stated structurally in the result* and
*enforced*, and it is derived from what the verifier can actually attest rather
than written down as a constant.

---

## 1. R-1 (CRITICAL) — model identity was a mutable string

`ValuationResult.model_name` is a plain dataclass field. Eligibility rules keyed
off it, so one assignment moved a diagnostic SOTP into a DCF bucket and out of
SOTP's evidence policy:

```python
result = SOTPModel().run(data, profile, segments=unverified)
result.is_formal_evidence()      # False  (correct)
result.model_name = "DCF"
result.is_formal_evidence()      # True   (attack succeeded)
```

### 1.1 Fix

Identity is now an immutable `ModelIdentity`, derived once from the producer's
name at construction:

* `ModelIdentity.derive(name)` canonicalises (`casefold` + strip) so `"sotp"`,
  `" SOTP "` and `"SOTP"` all resolve to the same identity — a case variant
  cannot dodge the policy.
* It carries `canonical`, `known` (is this a model the engine produces?) and the
  `is_sotp` predicate.
* `ValuationResult.__post_init__` sets `_identity`; the field is frozen after
  construction (`__setattr__` raises `AttributeError: ... immutable`).
* `is_formal_evidence()` reads `self.identity`, **never** `self.model_name`.
  `model_name` stays a mutable *display* label; changing it cannot change the
  verdict.

`dataclasses.replace()` cannot relabel either: it copies `_identity` from the
source object rather than re-deriving it.

**Tests:** `test_r1_identity_derives_from_the_producer_name`,
`test_r1_identity_cannot_be_reassigned_after_construction`,
`test_r1_rename_does_not_change_identity_or_eligibility`,
`test_r1_dataclasses_replace_cannot_relabel_a_result`.

---

## 2. R-2 — formal eligibility is unreachable in production (Option 2)

### 2.1 The honest problem

Formal SOTP standing requires *independent multiple evidence*: a verifier must
attest the comparable-company multiple applied to each segment. The production
composition root installs `SecVerifiedFactVerifier`, which reads segment
**revenue** from the filing — it cannot attest a multiple, because no
peer-multiple source exists in this repository. So every production SOTP is
diagnostic, and the code had no way to *say so* other than in prose.

### 2.2 What was forbidden, and is not done

None of the following is used to manufacture reachability:

* `market.ev_to_ebitda` — the subject's own multiple. The frozen `V` fixture
  carries `ev_to_ebitda = 27.18`; the capability report stays unsupported and
  the test asserts this explicitly
  (`test_r2_forbidden_shortcuts_do_not_flip_the_capability`).
* static sector multiples — `SECTOR_PEER_MULTIPLES` exists in
  `models/multiples.py` for the multiples model, but is **never** referenced by
  `analysis/segment_provenance.py`; asserted by source inspection
  (`test_r2_static_sector_multiples_are_not_used_as_evidence`).
* hardcoded/assumed multiples — none added.
* non-independent evidence — the provenance gate is unchanged; it still reads
  `verified_values` from the verification itself.

### 2.3 Fix — a derived, enforced capability state

`SOTPModel._capability_report(provenance)` returns:

```json
{
  "formal_eligibility_supported": false,
  "blocking_dimension": "multiple_evidence",
  "unsupported_reason": "no independently verifiable peer-multiple evidence pipeline exists: the installed verifier attests ['revenue'] but not 'multiple', so formal SOTP eligibility is unreachable and any SOTP figure is diagnostic only",
  "verifier_authority": "sec_xbrl_segment",
  "verifier_metrics": ["revenue"]
}
```

Reachability is **derived from two independent signals**, never hardcoded:

1. `verifier.verifiable_metrics` — a declaration added to
   `SecVerifiedFactSource` (`{"revenue", "ebit"}`, the two concepts
   `data.sec_segment_xbrl.METRIC_CONCEPTS` maps), the `SecVerifiedFactVerifier`
   adapter (`{"revenue"}`, what `verify` actually asks for) and
   `FailClosedVerifier` (`∅`). An undeclared verifier counts as attesting
   nothing.
2. **demonstrated attestation** — if any segment's
   `multiple_evidence_verified` came out `True` on this run, the verifier can
   attest a multiple regardless of what it declared.

Signal 2 is what keeps the positive control honest: a test-only verifier that
genuinely attests multiples flips the state to supported *by producing the
evidence*, not by being on a list. So a future real pipeline needs no second
edit here — install a verifier that attests multiples and the report follows.

### 2.4 Enforcement, not just reporting

The report is a label unless it changes behaviour. Two consequences are wired in:

* `display_only = True` whenever the capability is unsupported — the figure is
  produced (it is a useful diagnostic) but is excluded from the consensus
  median, from formal targets and from `peer_valid`.
* `formal_evidence = False` whenever the capability is unsupported — formal
  standing is impossible without an attesting verifier, even for a set the
  arithmetic would otherwise call `SOLVED`.

Both only ever **downgrade**; neither re-upgrades a refusal.

A caveat note is emitted for *every* state, including a would-be SOLVED one,
because the limitation belongs to the verifier, not the input:

> ⚠️ 正式证据资格在生产配置下不可达（仅展示）：… 这是能力边界而非输入缺陷 ——
> 增加分部、提高倍数精度或标注 independent 都不会改变这一结论。

**Production probe** (`V`, frozen fixture):

```
formal_eligibility_supported  False
blocking_dimension            multiple_evidence
sotp_state                    INSUFFICIENT_DATA
display_only                  True
formal_evidence               False
is_formal_evidence()          False
peer_valid                    False
market.ev_to_ebitda           27.18323324634759   (present, ignored)
```

**Positive control:** `_MultipleAttestingVerifier` (attests revenue *and*
multiple) yields `formal_eligibility_supported=True`,
`multiple_evidence_verified=True`, `is_formal_evidence()=True`, and the result
enters `model_weights` and is absent from `display_only_models`
(`test_r2_positive_control_reaches_formal_standing`). This proves R-2 is a
capability gate, not a blanket refusal of SOTP.

### 2.5 What a real pipeline must provide (future work)

To make production SOTP formal, a Peer Evidence Engine must supply, per segment,
an *independently verifiable* comparable-company multiple: a source that is not
the subject, not a static table and not caller-supplied, resolving to a
verification whose `verified_values["multiple"]` the gate can bind. Until such a
verifier exists and declares `verifiable_metrics` including `"multiple"`, this
report correctly stays unsupported. No code change is required to *enable* it —
only the pipeline.

---

## 3. R-3 — the trusted issuance boundary

### 3.1 Audit finding

`_issue()` (`analysis/segment_provenance.py`) mints the HMAC receipt that grants
formal standing. The underscore prefix was the only defence: any in-process
caller could mint a formally-eligible assessment for a fabricated segment set.

### 3.2 Disposition

The boundary is drawn at the same place T12.1.3 drew it, and for the same
reason: **no supported interface accepts a verifier.**

* `assess_segment_set` (public, in `__all__`) takes no `verifier`,
  `source_verifier` or `resolver`. Introspected by
  `test_r3_public_assessment_path_takes_no_verifier`.
* The minting path is `_assess_with_verifier`, which is **not** in `__all__`, as
  are `_issue`, `_ISSUED` and `_ISSUANCE_KEY`
  (`test_r3_issuance_requires_the_private_verifier_path`).
* Public construction of `SegmentProvenanceAssessment` plus `seal()` yields a
  content seal that `is_intact()` accepts but that `formal_eligibility()`
  refuses, because no receipt was issued
  (`test_r3_hand_built_assessment_cannot_be_issued_publicly`).
* An issued assessment authorises **only** the SOTP identity. Transplanting it
  onto a `P/E` result leaves `is_formal_evidence()` `False`
  (`test_r3_segment_assessment_cannot_authorise_a_non_sotp_model`), because
  eligibility is `identity.is_sotp AND authority granted`.

### 3.3 Residual risk, stated

Calling `_issue()` directly — like `object.__setattr__`, `importlib` or editing
the file — requires executing code in this process. That is outside every trust
boundary in this module and is the same limitation recorded in T12.1.2 §4 and
T12.1.3 §1.1. Removing the underscore would not change it; removing the *public*
parameter did, and that is done. This is recorded so a future audit does not
re-report it as an open bypass without noting it was a deliberate boundary.

---

## 4. R-4 — kwarg injection

### 4.1 Audit finding

`calculate(**kwargs)` accepted arbitrary keyword arguments. A caller could pass
`verifier=`, `evidence_authority=` or a renamed variant and have a model
consume it.

### 4.2 Fix

`models/base.py` gains a normalised-name guard installed by
`ValuationModel.__init_subclass__`:

* `_SECURITY_KWARG_MARKERS = ("verifier", "issuance", "signing", "evidence_author")`.
* `_normalise_kwarg_name()` casefolds and strips separators, so
  `sourceVerifier`, `source_verifier` and `Segment-Verifier` all normalise to a
  form containing the marker.
* The guard raises `TypeError` mentioning **"trusted dependency"**, applied to
  both `run()` (base method) and every subclass `calculate()` override.
* Installation is by the **base class**, so a model written later cannot omit
  it (`test_r4_guard_is_installed_by_the_base_class_not_by_hand`,
  `test_r4_guard_is_installed_on_every_concrete_model`).

Legitimate drivers are untouched — `beta`, `roe_override`, `segments`,
`wacc`, `mode`, `multiple`, `ramp_years`, `benchmark_yield`, `dcf_value`,
`normalized_growth_hint`, `price_residual_tol`, `skip_monte_carlo`,
`conglomerate_discount` all pass (`test_r4_legitimate_driver_kwargs_still_pass`).

18 injection spellings × `run`/`calculate` are covered parametrically, plus an
unknown-but-security-shaped name (`my_custom_verifier`).

---

## 5. R-5 — unknown identity

### 5.1 The finding, and why it is a decision rather than a defect

A model whose name is not in the known set (e.g. `"Bull"`, `"Bear"`, `"Base"`)
has no identity. Making every unknown name fail closed would break caller-
labelled scenario buckets, which are legitimate and are judged by the
comparability gate on their declared caliber, not by model identity.

The rule is therefore:

* **nameless** (empty, whitespace, `None`, non-string) → identity `canonical=""`,
  `known=False`, `is_sotp=False`, and `is_formal_evidence()` fails closed;
* **labelled but unknown** (`"Bull"`) → a usable identity, judged by the
  comparability gate, not downgraded;
* **case/space variants of a known model** (`"sotp"`, `" SOTP "`) → resolve to
  the known identity, so they cannot dodge a model-specific policy.

### 5.2 Tests

`test_r5_unknown_identity_is_usable_but_cannot_inherit_sotp_policy`,
`test_r5_unknown_identity_named_sotp_case_insensitively_is_still_sotp`,
`test_r5_empty_identity_fails_closed`,
`test_r5_caller_labelled_buckets_are_not_downgraded_in_aggregation`
(the R-5 revert: `n_solved == 3` for DCF + Bull + Bear).

---

## 6. Regression and integrity

* Full suite: **2035 passed, 7 skipped** (was 1993 before the 42 new tests).
* All five golden fingerprints unchanged — `nwc_estimator`, `nwc_sensitivity`,
  `report`, `routing` and the frozen-fixture `MANIFEST`:
  `30b36313…`, `4f70a11a…`, `fa07d5e4…`, `d07e7ed4…`, `4f7cfeb9…`.
* No dependency changes. `functools` (stdlib) added to `models/base.py`.

## 7. Files changed

| File | Change |
|---|---|
| `models/base.py` | immutable `ModelIdentity`; kwarg guard (`_normalise_kwarg_name`, `_SECURITY_KWARG_MARKERS`, `_guard_security_kwargs`) installed via `__init_subclass__` |
| `models/sotp.py` | `_capability_report()`; capability in `breakdown`; enforcement on `display_only` / `formal_evidence`; capability note; removed redundant `segment_verifier` check |
| `analysis/segment_provenance.py` | `_attested_metrics_of()`, `MULTIPLE_EVIDENCE_METRIC` |
| `analysis/verified_fact.py` | `verifiable_metrics` on the SEC source, adapter and fail-closed stub |
| `tests/test_t12_1_4_immutable_identity.py` | 42 new tests, R-1…R-5 |

## 8. Out of scope, deliberately

* Building the peer-multiple pipeline itself. R-2 requires that production stay
  diagnostic until it exists; it does not ask for it to be invented here, and
  every shortcut to fake it is forbidden and tested against.
* Defending against arbitrary in-process code execution (`_issue()` called
  directly, `object.__setattr__`, monkeypatching). Same boundary as T12.1.2 §4
  and T12.1.3 §1.1.
