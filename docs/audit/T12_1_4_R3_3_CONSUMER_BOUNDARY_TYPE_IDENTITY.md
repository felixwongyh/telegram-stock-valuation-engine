# T12.1.4R3.3 — Consumer-Boundary Type Integrity (Adversarial Review Round)

**Scope:** an independent adversarial attack on the T12.1.4R3.2 consumer boundary,
followed by the fixes those attacks proved necessary. Not a redesign of Result
Integrity; not an expansion of SOTP valuation scope.

**Governing rule (unchanged from R3.2):** the canonical fingerprint, the
authorized payload, and the values the analyzer actually consumes must be the
same validated data and behaviour.

**Status:** implementation complete, **awaiting a new independent adversarial
audit**. This report does not declare a final security PASS.

**Baseline:** `HEAD = 69465f9`, 30 pre-existing uncommitted files. No commit,
push, merge or PR was made.

---

## 1. The one defect class, stated once

R3.2 closed four findings, all of the form *"a permissive check stood in for an
identity check."* The audit for this round asked whether any **permissive type
test still remains on the path between the fingerprint and the consumer.** Two
did:

| Finding | Permissive test | Why it fails | Harm |
| --- | --- | --- | --- |
| **F-1** | `dataclasses.is_dataclass(value)` | True for every subclass, and for the class object itself | Fingerprint commits stored state; consumer reads an overridden `__getattribute__` |
| **F-2** | `isinstance(value, Enum)` | True for any caller-defined enum, including one whose `__eq__` returns `True` | Result fingerprints as a refusal, consumers read "solved" |

Both are the *same* defect: a structural test accepted in place of an exact-type
test. Both were reproduced end-to-end through the real
`ModelAgreementAnalyzer`, and both moved the published median.

## 2. F-1 — fingerprint commits one number, consumer reads another

`_canonical` reads dataclass fields with `object.__getattribute__` so a lying
`__getattribute__` cannot poison the *digest*. That is correct, but the analyzer
reads the **object**, not the digest. A subclass could therefore store the true
denominator and report a different one:

```python
class ReadingShareCount(ShareCount):          # probe: /tmp/r33probes/phase0_repro.py
    def __getattribute__(self, name):
        if name == "shares_used":
            return object.__getattribute__(self, "_reported")
        return super().__getattribute__(name)
```

Stored `9.0e15`, reported `1.0`. Before the fix:

```
formal: True      violations: []
fingerprint commits: 9.0e15      analyzer consumes: 1.0
HONEST: n_solved=2 median=15.0
ATTACK: n_solved=3 median=20.0   <-- the 10% comparable-denominator gate was bypassed
```

The exploit was not confined to `ShareCount`. Any dataclass — including one with
no approved parent — passed `_value_type_ok`, so an arbitrary object could sit in
`breakdown` and steer the DCF terminal-value weight or the
`classification_confidence` low-confidence downgrade (`phase0_variants.py`).

**Fix.** `_value_type_ok` requires `type(value) in _approved_dataclass_types()`:
an exact membership test against a lazily-resolved, empirically-derived allow-list
(`ShareCount`, `ValuationAssumption`, `ImpliedSolve`, `WaccBreakdown`,
`TerminalGrowthRange`, `SegmentProvenance`, `SegmentProvenanceAssessment`).
Subclasses, unregistered dataclasses, and dataclass *class objects* are refused.
`_normalize_payload` refuses rather than silently passing them through, and
deliberately keeps the original object (no rebuild) so `_issuance` identity
binding and post-authorization alias visibility are preserved.

After the fix: `formal=False`, `violations=['share_count']`, the attack row is
demoted to `display_only`, and the median stays `15.0` with `n_solved=2`.

## 3. F-2 — a foreign enum that claims to be every status

Found while attacking F-1's neighbourhood. `_value_type_ok` returned `True` for
*any* `Enum`. A caller-defined enum can implement `__eq__` to return `True`
unconditionally, so a result can be filed under a name the fingerprint commits as
`INSUFFICIENT_DATA` while `is_success()` and the analyzer's `== SolverStatus.X`
branches read whatever the attacker needs:

```
HONEST (real refusal): n_solved=2 median=15.0
ATTACK (foreign enum): n_solved=3 median=20.0
fingerprint commits: INSUFFICIENT_DATA     is_formal_evidence(): True
```

(Note: `SolverStatus` itself cannot be subclassed — CPython forbids extending an
enum with members — so this is not a subclass attack, which is exactly why the
R3.2 subclass tests missed it.)

**Fix.** The same exact-type rule, applied at all three enum sites: `_canonical`
raises `FingerprintError` for an unapproved enum, `_normalize_payload` refuses
it, and `_value_type_ok` returns `is_approved_enum_type(type(value))`. The
allow-list is `SolverStatus`, `ShareCountBasis`, `DataAvailability`,
`ProvenanceTier` — the enums the project's own payload types actually declare,
derived empirically from the full 18-ticker golden basket, not guessed.

After the fix the attack row is refused (`violations=['status']`), stays
`display_only`, and the median stays `15.0`.

## 4. F-3 — the serializer registry was mutable (R3.2 Finding D-1)

`_APPROVED_SERIALIZERS` was a plain dict populated at import time, so any code
path could install a constant-output serializer for an approved type and collide
two payloads. It is now rebuilt and rebound to a `MappingProxyType` after
population, so item assignment raises `TypeError`.

## 5. Completeness — the allow-list must not refuse genuine evidence

An exact-type allow-list that is too narrow fails *closed* but wrongly. Verified
against the real pipeline over all 18 `BASKET` tickers
(`/tmp/r33probes/completeness.py`):

```
results checked: 112
violations found: 0
```

Every genuine `ValuationResult` (112 of them) still authorizes and still
fingerprints. The allow-list was derived from this same corpus, so the policy is
complete for the payload shapes the project actually produces.

## 6. Verification

- **Full suite: 2168 passed, 7 skipped.** Baseline was 2158 passed / 7 skipped;
  the 10 new tests are additive. The 7 skips are byte-for-byte the pre-existing
  data-availability skips — no skip was added, and no existing test was weakened
  or edited except for the additive block in the R3.2 suite.
- **Order independence:** default order, `-p no:randomly`, and randomized seeds
  1337 / 90210 / 424242 all report 2168 passed / 7 skipped.
- **Golden artifacts byte-identical:** `tests/golden/report_fingerprints.json`
  is still `09835c38fc…b44a6a`; `git diff HEAD -- tests/golden/` is empty.
- **The new tests are load-bearing.** The F-1 policy is enforced in two places
  (`_normalize_payload` refuses, `_value_type_ok` rejects), so reverting *both*
  is what restores the hole: 5 attack tests then fail
  (`test_getattribute_override_subclass_is_refused`,
  `test_arbitrary_unregistered_dataclass_is_refused`,
  `test_dataclass_class_object_is_refused`,
  `test_subclass_nested_inside_breakdown_is_refused`,
  `test_hostile_denominator_cannot_enter_the_consensus`), and reverting the F-2
  fix alone fails `test_foreign_enum_status_is_refused`. Reverting only one F-1
  layer fails 2 of the 5, so each layer is independently observable. The 5
  positive controls pass under every revert — which is what distinguishes a
  security test from one that merely asserts "everything is refused".
- `pyflakes` clean on both changed files.

## 7. Files touched

- `models/base.py` — exact-type allow-lists for dataclasses and enums
  (`_approved_dataclass_types`, `_approved_enum_types`,
  `_resolve_type_sources`, `is_approved_enum_type`); exact-type enforcement in
  `_value_type_ok`, `_normalize_payload`, `_canonical`; `_APPROVED_SERIALIZERS`
  frozen to a read-only mapping.
- `tests/test_t12_1_4_r3_2_consumer_boundary.py` — additive `Focus 6` block,
  10 tests (7 attack, 3 positive control).

## 8. Unresolved limitations

1. **In-process code execution remains out of scope**, unchanged from R3.1/R3.2.
   Code that can import `models.base` can call `_authorize_result` directly.
2. **The allow-lists are policy, not proof.** A future model that legitimately
   puts a new dataclass or enum in a formal payload will be refused (fail closed,
   loud). The fix is to add it to `_EXTRA_DATACLASS_SOURCES` /
   `_EXTRA_ENUM_SOURCES` deliberately — which is the point: expanding what may be
   trusted should require a code change and a review, not just an import.
3. **`ShareCountBasis` is in the enum allow-list but is not currently reached**
   by the golden basket (basis is stored as a plain `str`). It is included
   because it is the declared type of `ShareCount.basis`'s enum form; removing it
   would be a latent regression if a model starts storing the enum directly.

**Not committed. Not pushed. No PR. Awaiting independent adversarial audit.**
