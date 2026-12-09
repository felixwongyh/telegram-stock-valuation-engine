# T18-A03-M4 — Point-in-Time Cutoff Resolver

Status: **M4 VERIFIED — INDEPENDENT AUDIT (ROLE B) AND FINAL ACCEPTANCE (ROLE C) PASSED** (latest: REM-M4-G-FIX2)
Module: `data/pit_cutoff_resolver.py`
Tests: `tests/audit/test_t18_a03_m4_cutoff_integrity.py`,
`tests/audit/test_t18_a03_m4_cutoff_mutations.py`

M4 is an independent, fail-closed PIT *eligibility* layer. It answers one
question — "was this already-extracted filing fact publicly usable at this
historical cutoff?" — and changes no production valuation, no SOLVED logic, no
M2/M3 behaviour. It is imported by no production module.

---

## 1. Data flow and what each prior layer already guarantees

```
SEC raw evidence (M1, content-addressed, write-once)
  → filing facts (M2: SecProvenance + FilingFactObservation, availability floor)
  → concept resolution (M3: ConceptIdentity + MappingDecision EXACT/ACCEPTED)
  → PIT cutoff eligibility (M4: this module)
```

Guaranteed upstream (M4 does **not** re-invent, but re-verifies independently):

| Concern | Owner | M4 stance |
|---|---|---|
| provenance field validity (cik/accession/form/concept/unit/source/sha) | M2 `SecProvenance.issues()` | re-calls it; any issue → REFUSED |
| value finite, bool excluded | M2 `_value_issue` | re-implements locally (no private import) |
| period_end ≠ filed; filed ≥ period_end | M2 `SecProvenance.issues()` | re-calls it |
| conservative availability floor from `filed` | M2 `availability_for()` policy fn | **re-verifies the floor itself** |
| availability present + canonical UTC | M2 | re-verifies |
| amendment role classifiable | M2 `classify_form` | re-calls it |
| concept authorization (EXACT/ACCEPTED) | M3 `MappingDecision` | consumes optionally; non-accepted → REFUSED |

M4 adds the one thing none of the above does: a **cutoff-relative** verdict with
an explicit, inclusive absolute-time boundary, deterministic conflict handling,
and audit evidence.

## 2. Input contract

`resolve_cutoff_eligibility(observation, cutoff, *, m2_eligibility=None,
mapping_decision=None, policy=CONSERVATIVE_NEXT_UTC_DAY,
require_concept_mapping=False) -> PitObservationVerdict`

`resolve_cutoff_snapshot(observations, cutoff, *, m2_eligibility=None,
mapping_decisions=None, policy=..., require_concept_mapping=False)
-> PitCutoffSnapshot`

- `observation` must be a genuine `data.filing_facts.FilingFactObservation`
  whose `.provenance` is a genuine `SecProvenance`. No duck typing.
- `cutoff` **and** every observation's `availability` are accepted only when
  they are **exact** `datetime` instances whose `tzinfo` **is** the canonical
  `datetime.timezone.utc` singleton (object identity, not equality). Non-UTC
  offsets, `ZoneInfo` instances (including caller-created
  `ZoneInfo.from_file` instances), separately-constructed zero-offset `timezone`
  objects, custom `tzinfo` implementations, naive datetimes, and `datetime`
  subclasses are rejected. The resolver does not convert or reinterpret
  noncanonical wall-clock timestamps (REM-M4-G-FIX2; see §3 and §13).
- `m2_eligibility` (optional) must be a genuine M2 `EligibilityResult`.
- `mapping_decision` (optional) must be a genuine M3 `MappingDecision`.
- `policy` must be a genuine `FilingAvailabilityPolicy` or an exact `str` equal
  to a member value.
- `m2_eligibility` / `mapping_decisions` (snapshot) are mappings keyed by
  `accession_number`.

## 3. Cutoff time semantics (the core)

- Cutoff is **rejected** if it is missing, not an **exact** `datetime` (any
  subclass is refused outright — REM-M4-G), naive (no `tzinfo`), carries a
  **non-canonical-UTC timezone** (`NON_UTC_TIMEZONE` — REM-M4-G-FIX2), or is not
  already in canonical UTC. No default to UTC, no local time, no "now".
- **Availability** must also be an exact `datetime`; a subclass (e.g. one
  overriding `astimezone()` to claim an earlier instant) is refused, and an
  availability carrying a **non-canonical-UTC timezone** is refused
  (`NON_UTC_TIMEZONE`) rather than trusted. A naive availability is refused
  (`NAIVE_TIMESTAMP`). `filed` / `period_end` must be exact `date` values; a
  `date` subclass is refused.
- **UTC-only boundary (REM-M4-G-FIX2).** An exact `datetime` is accepted **only**
  if its `tzinfo` **is** the canonical `datetime.timezone.utc` object (identity,
  not equality). Everything else is refused with `NON_UTC_TIMEZONE` *without
  calling any of its methods*:

  - any `zoneinfo.ZoneInfo` — genuine **or** forged via `ZoneInfo.from_file()`,
    because its offset derives from TZif data the caller can supply;
  - any non-UTC `datetime.timezone` fixed offset (e.g. `+08:00`), and any
    separately-constructed zero-offset object (e.g. `timezone(timedelta(0), "UTC")`,
    which is a distinct object);
  - any custom/subclassed `tzinfo`, and any `datetime` subclass.

  Trust is decided from **object identity** against the interpreter singleton;
  no `utcoffset()` / `dst()` / `tzname()` / `astimezone()` / comparison of a
  rejected object is ever invoked. This closes the FIX1 residual BLOCKER: FIX1
  trusted any exact `ZoneInfo`, but `ZoneInfo.from_file(custom_TZif)` builds an
  exact `ZoneInfo` with a forged offset that could turn a post-cutoff fact into
  `ELIGIBLE`. (`timezone(timedelta(0))` is interned by CPython to
  `timezone.utc`, so that object *is* canonical and is accepted.)
- All accepted instants are **already** canonical UTC, so no conversion is
  needed: the value is rebuilt from integer components into a plain base
  `datetime` in `timezone.utc`, so no overridable method or subclass survives.
  Equivalent canonical-UTC instants normalise to the same UTC value and therefore
  the same evidence fingerprint. Comparison is absolute-time with microsecond
  precision. (A non-UTC expression of the *same* instant is refused, not silently
  converted — see §13.)
- Boundary is **inclusive**: `availability <= cutoff` ⇒ time-qualified.
  `availability > cutoff` ⇒ `INELIGIBLE` (`FUTURE_INFORMATION`).
- **Period end is never a filing date or an availability instant.** `filed ==
  period_end` is refused by provenance validation (`PERIOD_END_SUBSTITUTED`);
  M4 never substitutes `period_end` for `filed` or `availability`.
- Availability must be present, in canonical UTC (an exact `datetime` whose
  `tzinfo` **is** `datetime.timezone.utc`), and **≥ the conservative floor**
  recomputed from `filed` under the same policy (`availability_for`). A
  canonical-UTC-but-forged early instant is refused
  (`AVAILABILITY_BEFORE_FILING`); a non-canonical-UTC availability is refused
  earlier at the boundary (`NON_UTC_TIMEZONE`). If the floor cannot be
  established (tz database unavailable) the fact is refused
  (`AVAILABILITY_UNRESOLVABLE`) — never guessed.
- DST is handled by the IANA rules inside `availability_for`; M4 only ever
  compares the resulting UTC instants.

## 4. Filing / accession / amendment handling

- **Exact duplicates collapse to one.** Two observations are identical only when
  they agree on *all* material evidence — same accession, value, availability,
  filed date, form, the full source provenance (CIK, taxonomy, source hash,
  source evidence id, fiscal year, fiscal period, period start, frame) and
  authorization evidence. Collapse is decided on the full verdict fingerprint,
  not on (accession, value) alone (REM-M4-C, REM-M4-F).
- Same accession, materially different evidence (differing availability, filed,
  form, value, **or any source-provenance field** such as CIK / taxonomy /
  source hash / fiscal frame) → ambiguous evidence for one accession →
  `MULTIPLE_OBSERVATIONS` → REFUSED. It is **never** silently collapsed to one,
  and the representative can never be chosen by input order (REM-M4-C,
  REM-M4-F).
- Same accession, differing value → `DUPLICATE_ACCESSION_CONFLICT` → REFUSED.
- Different accessions, differing value → `CONFLICTING_FILINGS` → REFUSED.
- Different accessions, same value → `MULTIPLE_OBSERVATIONS` → REFUSED
  (owning filing is ambiguous; never silently pick one).
- An amendment is treated as a **separate event**. M4 never assumes a `/A`
  amends a particular fact and never infers original↔amendment inheritance.
- A **future** amendment (availability > cutoff) is `INELIGIBLE` and is excluded
  from the candidate set used to select a fact, so it cannot leak into an
  earlier snapshot. An available original remains `ELIGIBLE` on its own evidence.
- An amendment available at the cutoff with a differing value is a genuine
  conflict → REFUSED (no "prefer the latest" look-ahead).

## 5. Conflict policy

Conflict is decided only among observations that are **time-qualified at the
cutoff**. Only observations identical on all material evidence (same accession,
value, availability, filed, form, full source provenance, authorization) are
equivalent. Equal value across distinct filings is **not** evidence of
equivalence. Conflicts retain the full candidate evidence and a stable reason
code.

**Determinism (REM-M4-C).** Candidate ordering uses a *total* key — the four
identity fields plus the verdict fingerprint — and duplicate detection uses the
full verdict fingerprint. Therefore, for a fixed evidence set, **input order
never affects the status, reason codes, candidate ordering, or fingerprint**,
in every permutation. This guarantee is permutation-tested (group U).

## 6. Output evidence

`PitObservationVerdict` (one observation): status, sorted reason codes,
identity (concept/unit/period_end/accession/form/filed/availability UTC), the
full M2 source provenance (CIK, taxonomy, source hash, source evidence id, fiscal
year/period, period start, frame — REM-M4-F), the normalised cutoff, M2
eligibility result + codes, M3 mapping status, per-check results, policy version;
`as_dict()` is JSON-safe; `fingerprint()` hashes the full payload, including
every provenance field above.

`PitCutoffDecision` (one concept/unit/period key): status, sorted codes,
selected verdict (or None), all candidate verdicts (with their own statuses),
cutoff, policy version.

`PitCutoffSnapshot`: aggregate status, sorted codes, cutoff, per-key decisions,
policy version. `eligible_facts()` returns the selected eligible verdicts **only
when the aggregate status is `ELIGIBLE`**; for any other aggregate status it
returns an empty tuple, so a consumer can never mistake a partial set of eligible
decisions for a valid snapshot (REM-M4-E, F6). Use `decisions` for per-decision
inspection.

`fingerprint()` covers cutoff, policy version, every decision, every candidate
(including every source-provenance field), every reason code and the selected
identity — so it cannot be narrowed without changing the observable fingerprint.

## 7. Status semantics

- `ELIGIBLE` — every provenance/time/identity/conflict check passed and the
  evidence proves the fact was public at the cutoff.
- `INELIGIBLE` — the evidence proves the fact was **not** yet public at the
  cutoff (availability after the cutoff).
- `REFUSED` — input missing/typed wrong, ambiguous time semantics, source
  conflict, or eligibility cannot be proven.

`REFUSED` is never downgraded to `INELIGIBLE`, and neither is ever downgraded to
`ELIGIBLE`.

## 8. Reason codes

Reused (stable strings from M2/PIT): `FUTURE_INFORMATION`, `AVAILABILITY_MISSING`,
`AVAILABILITY_BEFORE_FILING`, `AVAILABILITY_UNRESOLVABLE`,
`AVAILABILITY_POLICY_INVALID`, `NAIVE_TIMESTAMP`, `UNKNOWN_PUBLICATION_TIME`,
`AMENDMENT_SCOPE_UNKNOWN`, `DUPLICATE_ACCESSION_CONFLICT`,
`CONFLICTING_FILINGS`, `MULTIPLE_OBSERVATIONS`, `PERIOD_END_SUBSTITUTED`,
`FILING_DATE_MISSING`, `FILING_DATE_INVALID`, `SOURCE_PROVENANCE_MISSING`,
`DATA_VERSION_MISSING`, `VALUE_MISSING`, `VALUE_NON_FINITE`.

New M4 codes (documented, each with positive+negative tests):

| code | trigger |
|---|---|
| `CUTOFF_INVALID` | cutoff missing / not a datetime / naive / not canonical UTC |
| `NON_UTC_TIMEZONE` | timestamp carries a non-canonical-UTC tzinfo: any `ZoneInfo` (genuine or forged), any non-UTC fixed offset, a separately-constructed zero-offset `timezone`, or any custom/subclassed tzinfo (REM-M4-G-FIX2) |
| `OBSERVATION_INVALID` | input is not a genuine M2 observation/provenance |
| `POLICY_INVALID` | `policy` argument is not a recognised policy |
| `M2_REFUSED` | supplied M2 `EligibilityResult` is not eligible |
| `CONCEPT_MAPPING_INVALID` | supplied `MappingDecision` is not a genuine M3 object |
| `CONCEPT_MAPPING_NOT_ACCEPTED` | M3 status is AMBIGUOUS/REFUSED |
| `CONCEPT_MAPPING_MISSING` | mapping required (`require_concept_mapping`) but absent |
| `AMENDMENT_UNCERTAIN` | amendment evidence present but its relationship cannot be proven |

## 9. Determinism and immutability

All output dataclasses are frozen and store only primitives/strings/tuples.
`as_dict()` returns fresh copies. Mutating the caller's observation, the input
list, the policy, or a returned dict cannot change an already-built decision or
its fingerprint. Decisions are sorted by `(concept, unit, period_end, accession)`;
reason codes are sorted by value.

## 10. Explicit non-goals

M4 does not fetch, reconstruct, backfill, or infer. It does not touch WACC/ERP/
beta/growth/multiple, the Reverse DCF, SOLVED status, Telegram output, or any
production valuation path. It emits only a PIT eligibility decision and its
evidence.

---

## 11. Results

- **M4 adversarial tests:** 85 passed (`test_t18_a03_m4_cutoff_integrity.py`,
  groups A–H).
- **M4 mutation tests (patch-based):** 8 passed
  (`test_t18_a03_m4_cutoff_mutations.py`).
- **M4 total:** 93 passed.
- **M2 + M3 regression:** 508 passed (`tests/audit/test_t18_a03_m2_*.py` +
  `tests/audit/test_t18_a03_m3_*.py`).
- **Full suite (`tests/`):** **3609 passed, 7 skipped** (was 3516 before M4;
  +93 = the new M4 tests). See §13 for the separately-disclosed pre-existing
  `scripts/test_phase1_refactoring.py::test_share_count` collection/setup error,
  which is **not** counted as a pass and is unrelated to M4.
- **Lint:** `ruff check --select E4,E7,E9,F` (the project's documented default
  scope) — all checks passed on the module and both test files.

## 12. Real source-level mutation verification

Each mutant was applied to the **real** `data/pit_cutoff_resolver.py`, the M4
suites were run, the mutant was killed, and the module was restored
**byte-identically** (sha256
`bb01a9bb292e767ec449b982cc76fd4cc8a422624e1beedb0558699e03825e01`, the module
state after the initial M4 implementation commit `afc9636`). All eight mutants
were killed:

> Audit-hash correction (REM-M4-H): an earlier revision of this line cited
> `4e0a2e41…`, which matches no committed module state. The correct restore hash
> for this mutation run is `bb01a9bb…` above. The module has since been extended
> by REM-M4-F/G; see the "REM-M4-F-G-H" section at the end for the current hash.

| # | mutant | effect | killed by |
|---|---|---|---|
| M1 | boundary `<=` → `<` | equal-to-cutoff fact becomes INELIGIBLE | 3 tests fail |
| M2 | remove M2 availability floor | forged-early availability accepted | 2 tests fail |
| M3 | future amendment participates in conflict | future amendment leaks/refuses | 3 tests fail |
| M4 | remove conflict rejection | conflicting value silently chosen | 6 tests fail |
| M5 | accept a naive cutoff (assume UTC) | naive cutoff no longer refused | 3 tests fail |
| M6 | remove observation runtime-type guard | malformed input not refused | 8 tests fail |
| M7 | candidate key ignores identity (constant) | input order changes fingerprint | 2 tests fail |
| M8 | narrow fingerprint (drop cutoff recursively) | two cutoffs share a fingerprint | 2 tests fail |

This is recorded separately from the patch/mock mutation suite (§11); the two are
not conflated.

## 13. Known limitations and unresolved risks

- **Pre-existing, unrelated test error (disclosed, not counted as a pass):**
  `scripts/test_phase1_refactoring.py::test_share_count` raises a pytest
  collection/setup error (`fixture 'ticker' not found`) present before M4 at
  `a588330`. M4 does not touch it. The full suite is therefore **not** "0 errors".
  The current full-suite result (including the pre-existing error and the two
  pre-existing `test_c_f2_env_isolation` failures, both present on pristine
  `main`) is recorded in the "REM-M4-F-G-H" section at the end; those pre-existing
  items are never counted as passes.
- **Availability precision is bounded by EDGAR's date-only `filed`.** The
  conservative floor is end-of-filing-day in US/Eastern; a fact is never treated
  as public before that. This can make a fact INELIGIBLE at a cutoff that falls
  inside the filing day even if it was filed that morning — conservative by
  design, never early.
- **No intraday publication feed.** M4 does not fetch or infer an intraday
  filing time; if one is not present in the input, the conservative floor is
  used.
- **Timezone database dependency.** If the IANA US/Eastern rules are unavailable
  at runtime, `availability_for` returns ``None`` and M4 refuses the fact
  (`AVAILABILITY_UNRESOLVABLE`); it never substitutes a fixed offset.
- **The boundary enforces *representation*, not *authenticity* (REM-M4-G-FIX2).**
  M4 accepts only timestamps already expressed as the canonical
  `datetime.timezone.utc` object; every other timezone (including a legitimate
  IANA `ZoneInfo` and any non-UTC fixed offset) is refused with
  `NON_UTC_TIMEZONE`. This is a deliberate, strict representation policy: the
  resolver cannot verify that a caller-supplied offset is authentic, so it
  refuses to convert any wall time. Producers must therefore supply instants in
  canonical UTC. A non-UTC expression of an instant that would otherwise be
  `ELIGIBLE` is **refused**, not silently converted — a conservative failure that
  can only *withhold* eligibility, never grant it. The policy is *representation*,
  not provenance: a caller could still supply a canonical-UTC instant with a
  wrong (but authentic-looking) value; proving the source instant is authentic is
  the producer's responsibility (§14).
- **Amendment linkage is not inferred.** M4 treats each accession independently.
  It will not claim a `/A` amends a specific earlier fact; a same-period,
  same-value multi-filing set is refused as ambiguous rather than resolved.

## 14. What M4 cannot prove

- That a filing actually exists or says what the observation claims (M4 does not
  fetch EDGAR; M1/M2 own acquisition and extraction).
- That a concept mapping is economically correct (M3 owns that; M4 only consumes
  its EXACT/ACCEPTED verdict when supplied).
- That a fact was public at an instant finer than the conservative floor.
- That the historical dataset is complete, or that any ticker can be SOLVED.
  **M4 passing does not imply the historical dataset is complete or that any
  stock can be SOLVED.**

## 15. Scope confirmation

Touches only `data/pit_cutoff_resolver.py`, the two M4 test files, and M4/agent-
state documentation. No M5, no production valuation integration, no WACC/ERP/
beta/growth/multiple change, no Reverse DCF change, no SOLVED change, no Telegram
change, no new external data source, no historical backtest, no PR, no force, no
reset. `main` remains unchanged at `730702d772c56c3ec1150dce4a79f58e9afcb76d`.

---

# FIX1 — Bind M3 Identity to Observation + Strict Runtime Types

Status: **FIX1 IMPLEMENTATION COMPLETE — AWAITING INDEPENDENT REVIEW**

Binding principle: an M3 ACCEPTED/EXACT decision must authorize the exact M2
observation being evaluated; malformed runtime values must never become truthy
eligibility/acceptance through coercion.

## F1 — MappingDecision bound to the exact observation

New reason codes: `CONCEPT_MAPPING_IDENTITY_MISMATCH`,
`CONCEPT_MAPPING_IDENTITY_UNPROVABLE` (plus `M2_INVALID` from F2).

`_bind_mapping_identity()` proves the M3 source identity authorizes this
observation's provenance under an **exact, case-sensitive** rule (no fuzzy
matching, no suffix coincidence, no broad normalisation):

- `source.local_name` == the local concept name of `prov.concept`
  (`us-gaap:Revenues` / `Revenues` → `Revenues`), using the **same** QName split
  M3 uses (`_split_qname`).
- `source.taxonomy` == `prov.taxonomy` **exactly** when provenance carries one;
  a present-but-blank/non-string provenance taxonomy is unprovable.
- the M3 `ConceptIdentity.issues()` gate must be empty (namespace↔taxonomy
  identity consistent with the M3 contract); any issue → UNPROVABLE.
- a missing/non-genuine source identity, a missing source local name, or a
  missing provenance concept → UNPROVABLE.

If the M2 provenance cannot prove the M3 source identity, M4 refuses; it never
invents identity evidence. The binding is verified for **every** observation in
snapshot mode (per-accession lookup; a shared accession does not let one mapping
authorize a different concept). The full mapping identity and the
`identity_bound` result are stored in `PitObservationVerdict` and the fingerprint
payload (`mapping_identity`).

Explicit non-proofs (rejected): label similarity, string-suffix coincidence,
case-folding, stripping beyond QName parsing, taxonomy inference.

## F2 — Strict M2/M3 runtime types (no truthiness)

- `_strict_m2_verdict()`: requires the genuine `EligibilityResult` **exact** type
  (no subclass), `eligible` an actual `bool` (`type(x) is bool`), `codes()` a
  tuple/list of valid `FilingFactReasonCode` values, and refuses on any exception.
  `bool()`/`str()` are never used. Failures → `M2_INVALID`.
- `_strict_m3_status()`: requires the genuine `MappingDecision` **exact** type,
  a genuine `MappingStatus` enum (`type(x) is MappingStatus`, not a bare string),
  and never trusts an overridable `accepted` property. Acceptance is decided from
  the enum value only.
- Snapshot mapping dicts and their per-accession values get the same strictness
  (each is read through `_strict_m3_status`).

## FIX1 tests

- Group I in `test_t18_a03_m4_cutoff_integrity.py` (24 tests): Revenues mapping
  cannot authorize Liabilities; ACCEPTED wrong-taxonomy refused; matching
  taxonomy binds; missing/malformed/contradictory source identity refused; shared
  accession with different concepts cannot reuse one mapping; identity present in
  evidence+fingerprint; `eligible` = "false"/1/0/None/[]/object refused; subclass
  refused; malformed codes() refused; bare-string status refused; overridden
  `accepted` refused; valid EXACT/ACCEPTED still pass; order independence.
- `test_t18_a03_m4_cutoff_mutations.py` mutants 9–12 (patch-based): identity
  binding, strict bool, taxonomy binding, malformed M2 codes.

## FIX1 results

- M4 suites: **121 passed** (109 integrity + 12 mutation).
- M2+M3 regression: **508 passed**.
- Full suite (`tests/`): **3637 passed, 7 skipped** (was 3609; +28 FIX1).
- Pre-existing unrelated `scripts/test_phase1_refactoring.py::test_share_count`
  setup error remains (not counted as a pass).

## FIX1 real source-level mutation (production module, restored byte-identically)

| # | mutant | killed by |
|---|---|---|
| F1 | remove M3 source-identity binding (always bound) | 8 tests fail |
| F2 | replace strict bool with truthiness (`bool(x) is not None`) | 8 tests fail |
| F1 | bypass taxonomy identity binding | 2 tests fail |
| F2 | allow malformed M2 reason-code output | 2 tests fail |

All four killed. Module restored byte-identically (sha256
`c0004aaee49aef9fa325166e196e4480799f8cc209c1ceb3e355ecee0d4008ff`).

## FIX1 scope

Modifies only `data/pit_cutoff_resolver.py`, the two M4 test files, and M4/
agent-state documentation. No M1/M2/M3 contract change. No production valuation
import/integration; no WACC/ERP/DCF/SOLVED/Telegram/backtest change. `main`
unchanged at `730702d772c56c3ec1150dce4a79f58e9afcb76d`. No force/reset/rebase/PR/
merge.


---

# FIX2 — Validate M3 Authorization Evidence + Close M2 Eligibility Contradictions

Status: **FIX2 IMPLEMENTATION COMPLETE — AWAITING INDEPENDENT REVIEW**

Binding principle: 宁可少一只 SOLVED，也不能多一只错误的 SOLVED. An EXACT/ACCEPTED
enum value is not proof of an authorized M3 mapping, and an M2 `eligible=True`
value is not proof when its reason codes contradict it.

## F1 — Validate complete M3 authorization evidence

An EXACT/ACCEPTED `MappingDecision` is now authorized **only** when its complete
stored evidence re-resolves through M3's authoritative `resolve_concept` to the
same accepted decision. `_authorize_mapping_evidence()` reconstructs the
`ConceptIdentity`, source `ConceptDefinition`, target `ConceptDefinition` and
`MappingRule` from the decision's frozen snapshots, replays them through
`resolve_concept`, and requires all of:

- the replay is accepted (EXACT/ACCEPTED), not REFUSED/AMBIGUOUS;
- the replay carries **no** refusal reason codes;
- the replayed `target_qname` equals the decision's `target_qname`;
- the replayed status equals the declared status (no relabelling);
- the replay reproduces the decision's full `as_dict()` **byte-for-byte**
  (completeness/consistency — no missing definition, fabricated field status, or
  forged rule).

No parallel, weaker M3 rule is implemented: M3's own acceptance path is reused
verbatim. A hand-built `MappingDecision(source=..., status=EXACT)` with missing
authorization evidence is REFUSED with `CONCEPT_MAPPING_UNAUTHORIZED`. Forged
status-over-bad-evidence, missing target definition, missing rule, and status
downgrade are all refused. M3 contracts were not modified or weakened.

Test fixtures were replaced: valid decisions are now produced by the **real** M3
resolver (`resolve_concept`) and its versioned rule registry (`real_decision()`
helper); only deliberately malformed negative fixtures are hand-built.

## F2 — Refuse unprovable taxonomy / namespace identity

`_bind_mapping_identity()` no longer accepts a bare local-name match when the
provenance taxonomy is absent. The observation's M2 provenance must carry an
explicit taxonomy that binds **exactly** to the M3 source taxonomy:

- provenance taxonomy absent → `CONCEPT_MAPPING_IDENTITY_UNPROVABLE`;
- provenance taxonomy present but blank/non-string → UNPROVABLE;
- source taxonomy missing → UNPROVABLE;
- taxonomy mismatch → `CONCEPT_MAPPING_IDENTITY_MISMATCH`.

A bare local name, or a prefix QName with no proven namespace binding (which the
M3 `ConceptIdentity.issues()` gate already refuses), can never prove the source
taxonomy/namespace. Taxonomy is never inferred from labels, company identity,
common usage, or name familiarity.

## F3 — Enforce M2 eligibility/code consistency

`_strict_m2_verdict()` now additionally enforces `eligible == (codes is empty)`
via `_m2_consistency()`:

- `eligible=True` + empty codes → valid;
- `eligible=True` + any valid code → `M2_INVALID`;
- `eligible=False` + ≥1 valid code → `M2_REFUSED`;
- `eligible=False` + empty codes → `M2_INVALID`.

Contradictory states are never converted into a valid result, and non-empty codes
are never discarded because `eligible=True`. Malformed `codes()`/issues → M2_INVALID.
Genuine `check_eligibility` outputs (both eligible and future-information) remain
accepted as valid M2 inputs.

## FIX2 tests

- Group I (FIX1) rewritten to use real M3 decisions; new **Group J** (F1), **Group
  K** (F2), **Group L** (F3) and **Group M** (snapshot multi-observation) added.
- Integrity suite: **129 passed**. Mutation suite: **16 passed** (mutants 9–16,
  incl. F1 authorization bypass, missing-taxonomy bypass, `eligible=True`+codes,
  `eligible=False`+empty-codes).
- Snapshot: two observations sharing an accession but with distinct concepts are
  independently authorized — only the one whose own source identity and complete
  mapping evidence match becomes eligible.

## FIX2 results

- M4 suites: **145 passed** (129 integrity + 16 mutation).
- M2+M3 regression: **508 passed**.
- Full suite (`tests/`): **3663 passed, 7 skipped** (was 3637; +26 FIX2).
- Pre-existing unrelated `scripts/test_phase1_refactoring.py::test_share_count`
  setup error (`fixture 'ticker' not found`) remains — unchanged.

## FIX2 real source-level mutation (production module, restored byte-identically)

| # | mutant | targeted tests |
|---|---|---|
| F1 | remove M3 authorization-evidence validation (`auth_ok=True`) | 5 tests fail |
| F2 | bypass missing-taxonomy refusal (infer taxonomy from mapping) | 2 tests fail |
| F3 | allow `eligible=True` with non-empty codes | 1 test fails |
| F3 | allow `eligible=False` with empty codes | 1 test fails |

All four killed. Module restored byte-identically (sha256
`0255c82eb50d77db548b5a50274ac3cf7b81ab34a37693efcafeca5c3db340c2`).

## FIX2 scope

Modifies only `data/pit_cutoff_resolver.py`, the two M4 test files, and M4/
agent-state documentation. No M1/M2/M3 contract change. No production valuation
import/integration; no WACC/ERP/DCF/SOLVED/Telegram/backtest change. `main`
unchanged at `730702d772c56c3ec1150dce4a79f58e9afcb76d`. No force/reset/rebase/PR/
merge. `.agent_tmp/` and `docs/design/` preserved.


---

# FIX3 — Wire M3 Authorization Evidence into the Production Eligibility Path

Status: **FIX3 IMPLEMENTATION COMPLETE — AWAITING INDEPENDENT REVIEW**

Binding principle: a security/eligibility guard that exists but is not invoked by
the authoritative decision path provides no protection. A guard that is invoked
but whose result is discarded, or that can throw and be ignored, also provides
none.

## F1 — The authorizer is on the real ELIGIBLE path, and its result is preserved

`resolve_cutoff_eligibility()` (the public resolver, the only function that can
return `CutoffStatus.ELIGIBLE`) invokes `_authorize_mapping_evidence()` for
**every** supplied EXACT/ACCEPTED `MappingDecision`:

- It runs after strict M3 runtime/status validation and **before** the mapping can
  authorize the observation (before identity binding, before temporal checks).
- On failure it returns `REFUSED` with `CONCEPT_MAPPING_UNAUTHORIZED` and does
  **not** proceed to identity binding or temporal eligibility.
- `require_concept_mapping=False` cannot bypass it: whenever a mapping decision is
  supplied, the authorizer runs regardless of that flag. The flag only controls
  whether a *missing* mapping is refused.
- **Fail closed on raise (new in FIX3):** the call is wrapped so an authorizer
  that raises yields `REFUSED` (`CONCEPT_MAPPING_UNAUTHORIZED`) — the resolver
  never crashes and never continues past authorization.
- Snapshot mode (`resolve_cutoff_snapshot`) reaches the same path independently
  for every observation; each supplied decision is authorized separately.

The authorization result and its explanation are **preserved and fingerprinted**:

- New `PitObservationVerdict` fields `mapping_authorized: Optional[bool]` and
  `mapping_authorization_detail: str`, added to `as_dict()`/`fingerprint()`.
- `checks` records `mapping_authorization = authorized|unauthorized` (in addition
  to the existing `concept_mapping` check).
- Every mapping-path verdict (REFUSED / INELIGIBLE / ELIGIBLE) carries the fields.

Note on history: FIX2 already inserted the authorizer call on the production path.
FIX3 closes the remaining gap — the result was previously used only to refuse and
was otherwise discarded from the verdict/fingerprint, and a raising authorizer was
not caught. Both are now fixed, and the guard's presence on the public path is
proven by call-count and mutation tests rather than by helper-in-isolation tests.

## F2 — Proof the guard is load-bearing (public resolver, not the helper)

New group N in `test_t18_a03_m4_cutoff_integrity.py` (13 tests) calls the **public**
`resolve_cutoff_eligibility` / `resolve_cutoff_snapshot` only:

| # | case | expectation |
|---|---|---|
| 1 | genuine EXACT | helper runs → ELIGIBLE; `mapping_authorized=True`; `checks.mapping_authorization=authorized` |
| 2 | genuine ACCEPTED | helper runs → ELIGIBLE; evidence preserved |
| 3 | status-only hand-built EXACT | REFUSED `CONCEPT_MAPPING_UNAUTHORIZED`; `mapping_authorized=False` |
| 4 | missing source definition | REFUSED |
| 5 | missing target definition | REFUSED |
| 6 | missing rule | REFUSED |
| 7 | forged rule / mismatched target QName | REFUSED |
| 8 | M3 replay REFUSED / AMBIGUOUS | REFUSED |
| 9 | replay status ≠ declared status | REFUSED |
| 10 | patched helper returns False | REFUSED |
| 11 | patched helper raises | REFUSED (no crash) |
| 12 | snapshot, two decisions, one forged | exactly one eligible, one refused |
| 13 | call-count: one accepted mapping → exactly one authorizer call; snapshot two → exactly two; a refused-status mapping → zero |

Existing F2 (taxonomy) and F3 (M2 consistency) groups remain intact and pass.

Mutation guards m17–m19 in `test_t18_a03_m4_cutoff_mutations.py` neutralise the
guard on the **public** path (remove invocation; ignore failure; bypass the replay
result check) and are killed by public-resolver assertions.

## FIX3 results

- M4 suites: **161 passed** (142 integrity + 19 mutation; was 145; +13 group N,
  +3 mutants).
- M2+M3 regression: **508 passed**.
- Full suite (`tests/`): **3679 passed, 7 skipped** (was 3663; +16 FIX3).
- Pre-existing unrelated `scripts/test_phase1_refactoring.py::test_share_count`
  setup error (`fixture 'ticker' not found`) remains — unchanged, not a pass.

## FIX3 real source-level mutation (production module, restored byte-identically)

| # | mutant | killed by |
|---|---|---|
| M1 | remove the authorizer invocation from the public resolver | public tests n_* fail |
| M2 | ignore an authorization failure (treat failure as success) | public tests n_* fail |
| M3 | bypass the M3 replay result check (accept unconditionally) | public tests n_* fail |

All three killed. Targeted suite = the public group-N resolver tests. Module
restored byte-identically (sha256
`e264e2abfa75428a31d80358700e6304d391f4530c05b8ef39d511fa9e7e6048`).

## FIX3 scope

Modifies only `data/pit_cutoff_resolver.py`, the two M4 test files, and M4/
agent-state documentation. No M1/M2/M3 contract change. No production valuation
import/integration; no WACC/ERP/DCF/SOLVED/Telegram/backtest change. `main`
unchanged at `730702d772c56c3ec1150dce4a79f58e9afcb76d`. No force/reset/rebase/PR/
merge. `.agent_tmp/` and `docs/design/` preserved.


---

# FIX4 — Preserve M3 Authorization Evidence Across Every Post-Authorization Verdict

Status: **FIX4 IMPLEMENTATION COMPLETE — AWAITING INDEPENDENT REVIEW**

## Finding

FIX3 preserved `mapping_authorized`, `mapping_authorization_detail`, and mapping
identity in the verdicts built inside/around the M3 mapping block, but **not** in
the independent checks that run afterwards. After a supplied EXACT/ACCEPTED
mapping had passed `_authorize_mapping_evidence()` and `_bind_mapping_identity()`,
every subsequent `_refuse_verdict()` call omitted `mapping_identity`. Eleven
downstream terminal paths were affected (all `_refuse_verdict()` calls after
`checks["mapping_identity"] = "bound"`):

1. provenance `issues()` raised
2. provenance `issues()` returned a malformed shape
3. provenance issues present (e.g. `FORM_MISSING`, period-end substitution, …)
4. invalid / non-finite value
5. missing availability
6. naive / invalid availability
7. missing/invalid filing date (floor unresolvable)
8. conservative floor could not be established
9. availability before the filing floor
10. amendment role could not be determined
11. unknown amendment role

Each produced a `REFUSED` verdict stripped of the authorization evidence already
established — an incomplete verdict and an incomplete fingerprint.

## Fix — one consistent propagation mechanism

Added a local `refuse()` closure immediately after the M3 mapping block whose
defaults capture the current `mapping_status` and `mapping_identity` (which, after
a successful bind, already contains `identity_bound=True` plus the FIX3
`mapping_authorized` / `mapping_authorization_detail` keys). All eleven downstream
`return _refuse_verdict(...)` calls were converted to `return refuse(...)`. Every
call keeps its own `m2_eligible` / `m2_codes` / `concept_mapping_status`; only the
mapping evidence is supplied by the closure. The helper is defined *after* the
mapping block, so:

- a successful authorization → `mapping_authorized=True` + detail `""` +
  `identity_bound=True` + source identity flow into every downstream refusal;
- an authorization refusal → `mapping_authorized=False` + explanation (that path
  returns before the helper is defined, carrying evidence directly);
- `checks.mapping_authorization` (`authorized`/`unauthorized`) is already in
  `checks`, which every downstream verdict copies;
- `as_dict()` / `fingerprint()` include the evidence via the shared payload.

The `elif require_concept_mapping` "no mapping supplied" path remains a direct
`_refuse_verdict()` call (before the helper), so no authorization evidence is
fabricated when no mapping was provided — the fields stay `None` / `""`.

No M2/M3/temporal/amendment/conflict check was weakened: only the evidence
carried into an already-refusing verdict changed.

## FIX4 public-resolver tests (group O, 13 tests)

Each supplies a **genuine EXACT** mapping (authorizes + binds), forces one
independent downstream failure, and asserts the resulting verdict has the expected
`REFUSED`/`INELIGIBLE` status and reason code, `mapping_authorized is True`,
empty authorization detail, `mapping_identity_bound is True`, source identity
(`source_qname`/`source_taxonomy`/`source_sha256`), `checks.mapping_authorization
== "authorized"`, and the same evidence in `as_dict()` and its fingerprint payload:

| test | forced failure | code |
|---|---|---|
| invalid provenance | blank form | `FORM_MISSING` |
| invalid value | `NaN` | `VALUE_NON_FINITE` |
| missing value | `None` | `VALUE_MISSING` |
| missing availability | `None` | `AVAILABILITY_MISSING` |
| naive availability | naive `datetime` | `NAIVE_TIMESTAMP` |
| unresolved filing date | `filed=None` (refused at provenance) | `FILING_DATE_MISSING` |
| floor unresolvable | valid `filed`, `availability_for()→None` | `AVAILABILITY_UNRESOLVABLE` |
| availability before floor | floor − 1s | `AVAILABILITY_BEFORE_FILING` |
| unknown amendment role | form `XYZ-99` | `AMENDMENT_SCOPE_UNKNOWN` |
| future information | availability = floor > cutoff | `INELIGIBLE` |

Plus: authorization-refusal verdict keeps `mapping_authorized=False` + non-empty
detail + `checks.mapping_authorization=="unauthorized"`; a no-mapping control
confirms no evidence is fabricated (`mapping_authorized is None`, detail `""`, no
`mapping_authorization` check).

The fingerprint test (FIX4-FIX1, see below) builds a second verdict via
`dataclasses.replace()` that is identical in every field except the authorization
evidence, then asserts all non-authorization fields/`as_dict()` entries are equal,
the authorization fields differ, and `fingerprint()` differs.

## FIX4-FIX1 — fingerprint test now isolates authorization evidence

**Finding:** the original FIX4 fingerprint test compared an authorizing verdict
(`auth=True`, downstream value refusal) against an authorization-refused verdict
(`auth=False`). Those differ in `status`, `reason_codes`, `checks`, `detail`, and
mapping outcome, so their fingerprints differ for reasons unrelated to the
authorization fields — the test did not prove the stated guarantee.

**Fix (test-only):** one genuine verdict from the public resolver; a second built
with `dataclasses.replace()` differing **only** in `mapping_authorized` /
`mapping_authorization_detail`. Asserts: (1) every non-authorization dataclass
field and every non-authorization `as_dict()` entry is identical; (2) the
authorization fields differ and `as_dict()` exposes the change; (3) `fingerprint()`
differs; (4) negative control — when the payload drops the two authorization
fields (patched), the fingerprints collide, so the guarantee fails. A
`assert set(p_base) == set(p_changed)` guard precedes the per-key comparison so a
differing payload key set cannot slip past the loop (independent-review hardening).

**Load-bearing proof (real source-level):** deleting the two authorization fields
from `PitObservationVerdict._payload` in `data/pit_cutoff_resolver.py` makes the
rewritten test **fail**; the module was then restored byte-identically
(sha256 `7ea494145710e2dbd4e0352b96905d921497d7ec6a5f149029f12890a6e58f4b`).

**Optional coverage correction:** the previous `filed=None` case is refused at
`prov.issues()` (`FILING_DATE_MISSING`) and never reaches the `floor_utc is None`
branch. Added `test_o_floor_unresolvable_preserves_authorization`, which patches
`data.filing_facts.availability_for` to return `None` for an otherwise valid
filing date, exercising the real floor-unresolvable branch
(`AVAILABILITY_UNRESOLVABLE`, detail "conservative availability floor could not be
established") and confirming it retains the established authorization evidence.

## FIX4 mutation — real source-level (authoritative proof)

`data/pit_cutoff_resolver.py` edited directly, public group-O tests run, module
restored byte-identically. All killed:

| # | mutant | result |
|---|---|---|
| M1 | `refuse()` helper drops `mapping_identity` (all downstream paths) | KILLED |
| M2 | value-refusal path uses `_refuse_verdict` (omits evidence) | KILLED |
| M3 | availability-before-filing path omits evidence | KILLED |
| M4 | unknown-amendment path omits evidence | KILLED |
| M5 | payload omits authorization evidence (fingerprint collision) | KILLED |

Restored module sha256: **`7ea494145710e2dbd4e0352b96905d921497d7ec6a5f149029f12890a6e58f4b`**.

In-suite guards m20–m23 (`test_t18_a03_m4_cutoff_mutations.py`) additionally show
the public path detects each regression; these are supplementary — the
source-level harness above is the load-bearing proof, not the patch-based guards.

## FIX4 results (commands and results)

- `python -m pytest tests/audit/test_t18_a03_m4_cutoff_integrity.py
  tests/audit/test_t18_a03_m4_cutoff_mutations.py -q` → **177 passed**
  (154 integrity + 23 mutation; was 161; +12 group O, +4 guards).
- `python -m pytest tests/audit/test_t18_a03_m2_*.py tests/audit/test_t18_a03_m3_*.py -q`
  → **508 passed**.
- `python -m pytest -q` (full `tests/`) → **3695 passed, 7 skipped, 1 error**
  (was 3679; +16 FIX4).
- The single error is the pre-existing, unrelated
  `scripts/test_phase1_refactoring.py::test_share_count` **setup** error
  (`fixture 'ticker' not found`). It is disclosed separately and is **not**
  counted as a pass; the suite is **not** zero-error.

All results above are from tests actually executed in this session; no result is a
static check or an agent-reported guess.

## FIX4-FIX1 results (commands and results)

- `python -m pytest tests/audit/test_t18_a03_m4_cutoff_integrity.py
  tests/audit/test_t18_a03_m4_cutoff_mutations.py -q` → **178 passed**
  (155 integrity + 23 mutation; was 177; +1 floor-unresolvable test).
- `python -m pytest tests/audit/test_t18_a03_m2_*.py tests/audit/test_t18_a03_m3_*.py -q`
  → **508 passed**.
- Real source-level mutation: removing the two authorization fields from
  `PitObservationVerdict._payload` makes the rewritten fingerprint test **FAIL**
  (killed); module restored byte-identically (sha256
  `7ea494145710e2dbd4e0352b96905d921497d7ec6a5f149029f12890a6e58f4b`).

FIX4-FIX1 is test-only: no production logic changed, no M1/M2/M3 change, no
production valuation/SOLVED/Telegram/backtest change, no M5. `main` unchanged at
`730702d772c56c3ec1150dce4a79f58e9afcb76d`.

## FIX4-FIX2 — snapshot fail-closed (B1 empty snapshot, B2 invalid-cutoff evidence drop)

**Source:** the T18-A03-M4 final independent audit (`NOT VERIFIED — BLOCKERS FOUND`)
found two snapshot-level fail-closed violations. Both are fixed here; neither was
a false-ELIGIBLE/future-leak hole — they were "unknown/degenerate input does not
fail closed" and "evidence dropped".

### B1 — empty snapshot returned INELIGIBLE

- **Before:** `resolve_cutoff_snapshot([], valid_cutoff)` → `INELIGIBLE`,
  `reason_codes=()`, `decisions=0`. An empty input proves nothing, so this
  contradicted the status contract (INELIGIBLE means *proven* not-yet-public) and
  invariant 3.F (empty snapshot must fail closed).
- **After:** `resolve_cutoff_snapshot([], cutoff)` (valid or `None`) →
  `REFUSED`, `reason_codes=("NO_OBSERVATIONS",)`, `decisions=()`. A new
  `PitCutoffReasonCode.NO_OBSERVATIONS` was added (no existing code expressed
  "no input" precisely; the contract has an open enum of M4 codes). The guard is
  placed right after the sequence-type check; `len()` failure on a hostile
  sequence is itself REFUSED (`OBSERVATION_INVALID`).

### B2 — invalid cutoff dropped keyed per-observation verdicts

- **Before:** the decision loop was gated on `if cutoff_utc is not None:`; with an
  invalid cutoff every per-observation verdict was REFUSED, but because grouping
  was skipped the keyed verdicts were discarded — only *unkeyed* verdicts
  survived. Evidence was lost.
- **After:** every group is resolved regardless of cutoff validity. When the
  cutoff is invalid each verdict is REFUSED (`CUTOFF_INVALID`), so the group
  resolves to REFUSED **retaining** its candidates (identity, reason codes,
  provenance, cutoff=None, fingerprint). `_resolve_group`'s `cutoff_utc`
  annotation was widened to `Optional[datetime]` (it only stores the value; it is
  never compared against for an invalid cutoff because all verdicts are REFUSED).

### Aggregate state-transition matrix (unchanged contract, now fail-closed)

| Observations | Cutoff | Aggregate | Notes |
|---|---|---|---|
| 0 | any | **REFUSED** `NO_OBSERVATIONS` | B1 (was INELIGIBLE) |
| ≥1, any REFUSED | any | **REFUSED** | a refused sibling is never masked |
| ≥1, cutoff invalid | invalid | **REFUSED** `CUTOFF_INVALID` | keyed verdicts preserved (B2) |
| all INELIGIBLE | valid | **INELIGIBLE** | only when every decision is INELIGIBLE |
| any ELIGIBLE (none refused) | valid | **ELIGIBLE** | |
| mixed ELIGIBLE/INELIGIBLE | valid | **ELIGIBLE** | existing contract: ≥1 eligible wins (not redefined) |

No existing aggregate semantics were redefined; only the two fail-closed gaps were
closed.

### FIX4-FIX2 tests (group P, 10 public-API tests)

`test_t18_a03_m4_cutoff_integrity.py` group P calls only the public
`resolve_cutoff_snapshot`: empty snapshot (valid cutoff, `None` cutoff, not-
INELIGIBLE, stable `as_dict`/`fingerprint`), invalid-cutoff single + multi
verdict preservation, authorization-evidence retention, no duplicate/overwrite,
not-become-INELIGIBLE, and valid-cutoff no-regression.

### FIX4-FIX2 mutations (S1–S6, real source-level, public path)

`data/pit_cutoff_resolver.py` edited directly, the public integrity suite run,
module restored byte-identically (sha256
`aec42e2cb98a485b06aaa62197f2088931ac2737a8289134f574a08cf8db5c69`). All killed:

| # | mutant | result |
|---|---|---|
| S1 | remove empty-snapshot REFUSED guard | KILLED |
| S2 | restore empty-snapshot → INELIGIBLE (old behaviour) | KILLED |
| S3 | re-introduce `cutoff_utc is not None` grouping gate | KILLED |
| S4 | drop one observation's keyed verdict | KILLED |
| S5 | aggregate ignores a REFUSED observation | KILLED |
| S6 | duplicate key overwrites previous verdict | KILLED |

### FIX4-FIX2 results

- `pytest tests/audit/test_t18_a03_m4_cutoff_integrity.py
  tests/audit/test_t18_a03_m4_cutoff_mutations.py -q` → **188 passed**
  (165 integrity + 23 mutation; was 178; +10 group P).
- `pytest tests/audit/test_t18_a03_m2_*.py tests/audit/test_t18_a03_m3_*.py -q`
  → **508 passed**.
- `pytest -q` (full) → **3706 passed, 7 skipped, 1 error** (was 3696; +10). The
  error is the same pre-existing `scripts/test_phase1_refactoring.py::test_share_count`
  setup error (`fixture 'ticker' not found`); not counted as a pass; not zero-error.

FIX4-FIX2 changes only `data/pit_cutoff_resolver.py` + the M4 integrity test file +
M4 docs. No M1/M2/M3 change, no production valuation/SOLVED/Telegram/backtest
change, no M5, no PIT snapshot builder. `main` unchanged at
`730702d772c56c3ec1150dce4a79f58e9afcb76d`.

## FIX4-FIX2-FIX1-FIX1 — invalid-cutoff rejection-code completeness

**Source:** independent review of FIX4-FIX2-FIX1 found the invalid-cutoff helper
preserved M2/M3 *evidence* but emitted an incomplete set of *rejection codes*:
`M2_REFUSED`, `CONCEPT_MAPPING_NOT_ACCEPTED`, and `CONCEPT_MAPPING_MISSING` were
missing. The same M2/M3 inputs therefore produced different reason codes at an
invalid cutoff than at a valid cutoff.

### Fix

`_refuse_invalid_cutoff()` now emits the same M2/M3 rejection codes the valid-cutoff
path would, and accepts `require_concept_mapping`:

- **M2** eligible=True → keep `True`, no M2 code. eligible=False → keep `False` +
  original `m2_codes` + **`M2_REFUSED`**. malformed/contradictory →
  `m2_eligible=None` + `M2_INVALID`. not supplied → `None`, no fabricated code.
- **M3** EXACT/ACCEPTED → replay+bind (True/False + detail, or True +
  `identity_bound=False` + identity code). AMBIGUOUS/REFUSED →
  `mapping_authorized=None` + **`CONCEPT_MAPPING_NOT_ACCEPTED`**. malformed →
  unverified + `CONCEPT_MAPPING_INVALID`. no mapping + `require_concept_mapping` →
  **`CONCEPT_MAPPING_MISSING`**. no mapping, not required → no M3 code.

True/False/None semantics, identity binding, strict validation, and the
valid-cutoff path are all unchanged. Invalid cutoff stays REFUSED (never
ELIGIBLE/INELIGIBLE).

### Code parity table (invalid cutoff)

| Input | reason codes added (besides `CUTOFF_INVALID`) | `m2_eligible` | `mapping_authorized` |
|---|---|---|---|
| M2 eligible | — | `True` | — |
| M2 ineligible | `M2_REFUSED` (+ codes kept) | `False` | — |
| M2 malformed/contradictory | `M2_INVALID` | `None` | — |
| M3 EXACT/ACCEPTED, replay fail | `CONCEPT_MAPPING_UNAUTHORIZED` | — | `False` |
| M3 EXACT/ACCEPTED, bind fail | identity code | — | `True` |
| M3 AMBIGUOUS/REFUSED | `CONCEPT_MAPPING_NOT_ACCEPTED` | — | `None` |
| M3 malformed | `CONCEPT_MAPPING_INVALID` | — | `None` |
| no mapping, required | `CONCEPT_MAPPING_MISSING` | — | `None` |
| no mapping, not required | — | — | `None` |

### Tests (group R, 12 public-API tests) + fingerprint

A (M2 ineligible → `M2_REFUSED` + original codes + `False`), B (M2 eligible → no
`M2_REFUSED`/`M2_INVALID`), C (M3 ambiguous → `NOT_ACCEPTED`, auth/bind `None`),
D (M3 refused → `NOT_ACCEPTED`), E (M3 malformed → `CONCEPT_MAPPING_INVALID`, no
fabricated auth), F (`require_concept_mapping=True` → `CONCEPT_MAPPING_MISSING`),
G (not required → no M3 code), H (valid-cutoff regression controls: identical codes
unchanged). Fingerprint: M2-eligible vs M2-ineligible differ; NOT_ACCEPTED vs
MISSING differ; identical inputs stable; a `reason_codes`-drop payload mutation
collapses an isolated twin (codes are load-bearing).

### Mutations (M1–M4, real source-level, public path)

Module edited directly, public integrity suite run, restored byte-identically
(sha256 `046784f8a80fffa43d9f414a691659af6b029053ae4c9601e1a21216b5710f6e`):

| # | mutant | killed by |
|---|---|---|
| M1 | delete `M2_REFUSED` | `test_r_a` |
| M2 | delete `CONCEPT_MAPPING_NOT_ACCEPTED` | `test_r_c`, `test_r_d` |
| M3 | ignore `require_concept_mapping` | `test_r_f` |
| M4 | fingerprint payload drops `reason_codes` | 16 tests incl. `test_q_*`, `test_r_*` |

### Results

- M4 suite → **215 passed** (192 integrity + 23 mutation; was 203; +12).
- M2+M3 → **508 passed**.
- Full suite → **3733 passed, 7 skipped, 1 error** (was 3721; +12). Error is the
  same pre-existing `scripts/test_phase1_refactoring.py::test_share_count`
  (`fixture 'ticker' not found`); not counted as a pass; not zero-error.

FIX4-FIX2-FIX1-FIX1 changes only `data/pit_cutoff_resolver.py` + the M4 integrity
test file + M4 docs. No M1/M2/M3 change, no production valuation/SOLVED/Telegram/
backtest change, no M5. `main` unchanged at
`730702d772c56c3ec1150dce4a79f58e9afcb76d`.

## FIX4-FIX2-FIX1 — invalid-cutoff M2/M3 evidence preservation

**Source:** independent review of FIX4-FIX2 found that
`resolve_cutoff_eligibility()` returned early on an invalid cutoff **before**
M2/M3 validation, so a snapshot given genuine M2/M3 inputs preserved no real
authorization evidence — only the field names. The old group-P test only checked
key presence and its comment mis-stated `mapping_authorized=False` (it was
`None`).

### Fix

`resolve_cutoff_eligibility()`'s invalid-cutoff branch now calls a new
`_refuse_invalid_cutoff()` helper that validates and records the M2/M3 evidence
that is **independent of the cutoff**:

- **M2 eligibility** (`_strict_m2_verdict`): a valid result preserves its real
  `m2_eligible` bool and `m2_codes`; an invalid/contradictory result adds
  `M2_INVALID` and leaves `m2_eligible=None`.
- **M3 mapping** (`_strict_m3_status` → `_authorize_mapping_evidence` →
  `_bind_mapping_identity`): a genuine EXACT/ACCEPTED decision runs the real
  authorization replay; success is recorded as `mapping_authorized=True`, an
  executed-and-failed replay as `False` (+ detail + `CONCEPT_MAPPING_UNAUTHORIZED`),
  and a proven bind as `identity_bound=True` / failed bind `False`
  (+ identity code).

The valid-cutoff path is **byte-for-byte unchanged** (zero regression risk);
only the invalid-cutoff branch was rewired.

### Semantics preserved (never collapsed)

| State | `mapping_authorized` | `identity_bound` |
|---|---|---|
| replay ran, succeeded, bind proven | `True` | `True` |
| replay ran, succeeded, bind failed | `True` | `False` |
| replay ran, failed | `False` | `None` (bind not attempted) |
| genuine non-EXACT/ACCEPTED (auth not run) | `None` | `None` |
| no mapping supplied | `None` | `None` |
| invalid/non-genuine mapping input | `None` | `None` |

An invalid cutoff still yields `REFUSED` with `CUTOFF_INVALID`; it can never
produce `ELIGIBLE`/`INELIGIBLE`. Exceptions remain fail-closed (REFUSED). A
source identity is only marked bound after `_bind_mapping_identity` proves it.

### Tests (group Q, 15 public-API tests, plus updated group P)

A (valid mapping → real identity + auth True + bind True), B (incomplete decision
→ replay runs and fails, `mapping_authorized=False` + detail, not `None`/`True`),
B2 (authorized but concept-mismatch → `True` + `identity_bound=False` +
`IDENTITY_MISMATCH`), C/C2 (valid M2 eligible/ineligible values preserved), D/D2
(invalid + contradictory M2 → `M2_INVALID` not hidden), E/E2 (no inputs and
genuine-non-accepted → `None`, nothing fabricated), F (multi-observation evidence
kept separate, no cross-reuse). Fingerprint: changing mapping auth / identity /
M2 evidence changes the fingerprint; identical inputs are stable; a
payload-drop negative control collapses the isolated variants (proving the fields
are load-bearing in the fingerprint).

### Mutations (M1–M5, real source-level, public path)

Module edited directly, public integrity suite run, restored byte-identically
(sha256 `125a4f2767f9303c323fd072560c8f67a4a65b4e4f711589f59459d1a89d1612`):

| # | mutant | killed by |
|---|---|---|
| M1 | drop M2 evidence preservation | `test_q_c*`, `test_q_f*` |
| M2 | drop M3 identity evidence preservation | `test_p_invalid_cutoff_preserves_authorization_evidence`, `test_q_a/b/b2/f` |
| M3 | executed-failure auth wrongly constant `False` (breaks True path) | `test_p_...`, `test_q_a/b2/f` |
| M4 | unexecuted (non-accepted) auth wrongly `True` | `test_q_e2` |
| M5 | fingerprint payload drops M2/M3 evidence | `test_q_c/c2/d/e/f` |

### Results

- M4 suite → **203 passed** (180 integrity + 23 mutation; was 188; +15).
- M2+M3 → **508 passed**.
- Full suite → **3721 passed, 7 skipped, 1 error** (was 3706; +15). Error is the
  same pre-existing `scripts/test_phase1_refactoring.py::test_share_count`
  (`fixture 'ticker' not found`); not counted as a pass; not zero-error.

FIX4-FIX2-FIX1 changes only `data/pit_cutoff_resolver.py` + the M4 integrity test
file + M4 docs. No M1/M2/M3 change, no production valuation/SOLVED/Telegram/
backtest change, no M5. `main` unchanged at
`730702d772c56c3ec1150dce4a79f58e9afcb76d`.

## FIX4 scope

Modifies only `data/pit_cutoff_resolver.py`, the two M4 test files, and M4/
agent-state documentation. No M1/M2/M3 contract change. No production valuation
import/integration; no WACC/ERP/DCF/SOLVED/Telegram/backtest change. No M5. `main`
unchanged at `730702d772c56c3ec1150dce4a79f58e9afcb76d`. No force/reset/rebase/PR/
merge. `.agent_tmp/` and `docs/design/` preserved.

# REM-M4-A-E — remediation after independent audit (blockers B1/B2/B3, F2/F5/F6)

An independent audit of `b67289d` found three blockers and two residual risks.
This section records the remediation. It does **not** claim M4 VERIFIED; a fresh
independent audit is required.

## REM-M4-A — exact-type observation/provenance trust boundary (blocker B1)

**Defect.** `_is_genuine_observation()` used `isinstance`. A `SecProvenance`
subclass overriding `issues()` to return `()` could hide a genuine provenance
defect (invalid CIK / empty form / empty source hash) and force a **false
ELIGIBLE**. `FilingFactObservation` subclasses could similarly override
`availability` / `value`.

**Fix.** Require the *exact* trusted types —
`type(obj) is FilingFactObservation and type(obj.provenance) is SecProvenance` —
rejecting every subclass, mirroring the exact-type checks already applied to
`bool` / `MappingStatus` / `ConceptIdentity` / `EligibilityResult` /
`MappingDecision`. A rejected input is REFUSED with `OBSERVATION_INVALID`; it can
never reach ELIGIBLE. No overridable method is trusted for eligibility.

**Tests (group S, 5).** Provenance subclass hiding `issues()`; subclass with
invalid CIK / empty form / empty hash; observation subclass overriding
`availability`; observation subclass overriding `value`; plus a control proving
a genuine exact-type observation is still ELIGIBLE. Both public APIs asserted.

## REM-M4-B — availability-floor arithmetic fails closed (blocker B2)

**Defect.** A type-valid extreme `filed` (e.g. `date.max`) made
`availability_for()` raise `OverflowError` from `filed + timedelta(days=1)`; the
exception escaped the public API.

**Fix.** A narrow `try/except Exception` around *only* the floor computation maps
any failure to `AVAILABILITY_UNRESOLVABLE` (REFUSED). It never becomes
eligibility, never substitutes a date, and never uses `period_end`. The handler is
scoped to the floor, not the whole resolver; `BaseException` is not caught.

**Tests (group T, 5).** `filed=date.max`; floor raising `OverflowError`; floor
raising a generic exception; fingerprint stability for the refused extreme date;
valid filing date unchanged. Both public APIs.

## REM-M4-C — deterministic duplicate/conflict semantics (blocker B3)

**Defect.** Dedup used `(accession, value)` and the candidate sort key omitted
availability/filed/form, so two same-accession+same-value observations differing
in other evidence produced order-dependent candidate ordering and fingerprint,
falsifying the documented guarantee.

**Policy (Option B — deterministic conflict refusal, with total ordering).**
Identical observations are those agreeing on *all* material evidence, decided on
the full verdict fingerprint. A same-accession set whose members differ in any
material evidence is ambiguous and is REFUSED with `MULTIPLE_OBSERVATIONS`,
deterministically and independent of input order; the representative can never be
chosen by iteration order. Candidate ordering uses a *total* key (four identity
fields + verdict fingerprint), so ordering is stable too. Nothing materially
distinct is discarded; conflicting evidence never increases eligibility.

**Tests (group U, 8).** Exhaustive permutations for: same accession+value with
differing availability / filed / form; exact duplicate; same accession differing
value; different accessions differing value; a no-material-disappears check; and a
conflict-never-increases-eligibility check. Each asserts identical status, codes,
candidate ordering and fingerprint across permutations.

## REM-M4-D — M2 evidence preservation regression tests (risk F5)

Three historical real-source mutations (M2D mapping-invalid, M2C closure
`refuse()`, M3N not-accepted) had survived. The implementation preserved the
evidence but nothing guarded it. **Tests (group V, 6)** assert M2 evidence
(`m2_eligible` True/False/None distinct, `m2_codes`) survives through the verdict,
`as_dict()`, the snapshot decision candidate and the snapshot fingerprint on the
mapping-invalid, closure-refusal and not-accepted paths. All three historical
mutations are now killed.

## REM-M4-E — iteration fail-closed (F2) and aggregate-gated `eligible_facts()` (F6)

**F2.** A hostile `Sequence` raising mid-iteration escaped the API. The snapshot
loop now catches ordinary exceptions from `iter()` and `next()`, retains verdicts
already observed (audit evidence) but forces aggregate status REFUSED with an
explicit `OBSERVATION_INVALID` code. `BaseException` (e.g. `KeyboardInterrupt`) is
deliberately not caught.

**F6.** `eligible_facts()` could return a partial set of eligible facts while the
aggregate status was REFUSED. It now returns `()` whenever the aggregate status is
not `ELIGIBLE`; `decisions` remains available for per-decision inspection.

**Tests (group W, 9).** Mid-iteration raise; `__iter__` raise; `__len__` raise;
`KeyboardInterrupt` propagation; all-eligible; eligible+refused (empty);
eligible+ineligible (only eligible surfaced); empty snapshot; invalid cutoff.

## REM results

- M4 focused suite → **248 passed** (was 215; +33: S5 + T5 + U8 + V6 + W9).
- M2+M3 → **508 passed**.
- Full suite → **3775 passed, 7 skipped, 1 error, 2 failed**. The 1 error
  (`scripts/test_phase1_refactoring.py::test_share_count`, missing `ticker`
  fixture) and the 2 failures (`tests/test_c_f2_env_isolation.py::…`) are
  **pre-existing on the untouched `origin/main` baseline** (verified by running
  the full suite on a pristine `58e8e12` worktree: identical 2 failed / 1 error).
  They are unrelated to M4 and are not counted as passes.

## REM real source-level mutation (production module, restored byte-identically)

Nine mutations, one at a time, each restored and SHA-verified
(`bb01a9bb292e767ec449b982cc76fd4cc8a422624e1beedb0558699e03825e01`): B1
(isinstance acceptance), B2 (remove floor guard), B3 (dedup by accession+value;
remove fingerprint tiebreak), M2D, M2C, M3N, F2 (let mid-iteration escape), F6
(bypass aggregate gate). **All nine KILLED.**

## REM scope

Modifies only `data/pit_cutoff_resolver.py`, the M4 integrity test file, and this
M4 audit doc. No M1/M2/M3 contract change. No production valuation/SOLVED/
Telegram/backtest change. No M5. No force/reset/rebase/PR/merge. `.agent_tmp/` and
`docs/design/` preserved.

---

# REM-M4-F-G-H — final findings remediation (provenance identity, datetime trust, docs)

Independent audit (T18-A03-M4 final audit) confirmed REM-M4-A–E remediated
blockers B1/B2/B3 and risks F2/F5/F6, and raised two residual findings plus a
documentation-accuracy item. This section records their remediation.

## REM-M4-F — full source-provenance evidence identity (finding F-1)

**Defect.** `PitObservationVerdict._payload()` (the single canonical
representation behind both `as_dict()` and `fingerprint()`) omitted the M2 source
identity. Two observations that agreed on every cutoff-relevant field but
differed only in `cik`, `taxonomy`, `source_sha256`, `source_evidence_id`,
`fiscal_year`, `fiscal_period`, `period_start` or `frame` produced the **same**
fingerprint and collapsed to one ELIGIBLE representative — an evidence-identity
ambiguity that contradicted the §4 "never silently collapsed" guarantee.

**Fix.**
- Added all eight material provenance fields to `PitObservationVerdict` and to
  its canonical `_payload()`. Because `PitCutoffDecision` and
  `PitCutoffSnapshot` build their payloads from `verdict.as_dict()`, the fields
  propagate automatically into every decision/snapshot `as_dict()` and
  `fingerprint()`.
- Populated them on every terminal path — `_refuse_verdict` (via the new
  `_provenance_identity` helper), the INELIGIBLE verdict and the ELIGIBLE
  verdict — so a refusal never hides provenance and an eligibility never loses it.
- The dedup signature is still the full verdict fingerprint, which now covers the
  complete provenance identity, so a provenance-only difference yields a distinct
  signature → the same-accession set is ambiguous → `MULTIPLE_OBSERVATIONS` →
  REFUSED. Deduplication can therefore never make a snapshot *more* permissive.
- Values are copied only when their exact trusted runtime type holds
  (`type(x) is str` / `type(x) is int` / `type(x) is date`); `bool` is excluded
  from `fiscal_year`. A hostile/malformed field becomes `None`, never a fake.

**Tests (group X, 25).** Parametrised over each of the eight fields: distinct
fingerprint; never collapses (REFUSED, `MULTIPLE_OBSERVATIONS`, both candidates
retained, `selected is None`); order-independent. Plus multi-field differences,
exact-duplicate-still-ELIGIBLE, exact-duplicate order independence, payload
coverage of every field with real values, snapshot-fingerprint distinction,
no-permissive-dedup, `None`-vs-present distinction, and provenance surviving into
the snapshot candidate payload.

## REM-M4-G — exact-type datetime trust boundary (finding F-3)

**Defect.** `_to_utc` called `dt.astimezone(...)`. A `datetime` **subclass**
overriding `astimezone()` could report an early instant regardless of its true
value, turning a fact genuinely available *after* the cutoff into **ELIGIBLE**
(a false-ELIGIBLE path). Pre-existing, but within the directive's scope.

**Fix.**
- New `_is_exact_datetime(dt)` → `type(dt) is datetime`. `_is_aware` and `_to_utc`
  require it, so **no** `datetime` subclass is trusted for either the cutoff or
  the observation availability. A subclass is refused (`CUTOFF_INVALID` for the
  cutoff, `NAIVE_TIMESTAMP` for availability) before any overridable method runs.
- `_is_real_date` now requires `type(x) is date` (exact), so a `date` subclass
  cannot distort the availability-floor arithmetic or comparisons.
- `_to_utc` still rebuilds a plain `datetime` from integer components, so no
  subclass survives into later comparisons. `BaseException` is still never caught.

**Tests (group Y, 22).** Subclasses overriding `astimezone()` (lying and raising)
and `utcoffset()` (raising): availability and cutoff, both public APIs — never
ELIGIBLE; the true-future-fact-with-lying-availability and future-fact-with-lying-
cutoff cases; genuine plain `datetime` still ELIGIBLE; genuine tz-aware `datetime`
still ELIGIBLE; naive cutoff / naive availability refused; `date` subclass `filed`
refused; extreme dates still fail closed.

> **Correction (REM-M4-G-FIX1).** REM-M4-G closed the *datetime-subclass* vector
> only. An **exact-type** `datetime` carrying a **custom `tzinfo`** still reached
> `astimezone()`, so a malicious `utcoffset()` could move the instant and produce
> a false `ELIGIBLE` (independent-audit BLOCKER). That gap is closed by
> REM-M4-G-FIX1 (§3 above and the section at the end). This section's "no
> overridable method can alter ordering" statement was true for the datetime
> object but **not** for its attached timezone until REM-M4-G-FIX1.

## REM-M4-H — documentation and audit-hash correction

- Corrected the stale mutation-restore hash in §12 (`4e0a2e41…`, which matches no
  committed module state) to the real restore hash `bb01a9bb…` (module state at
  commit `afc9636`), with an explicit correction note.
- Rewrote §2/§3/§4/§5/§6 to state the exact-type datetime/date policy and to
  enumerate the full provenance identity now covered by the payload and
  fingerprint. The claims now match the implementation; no requirement was
  weakened to make the code appear compliant.

## REM-M4-F-G-H real source-level mutation (production module, restored byte-identically)

Each mutation was applied to the **real** `data/pit_cutoff_resolver.py` in a
disposable git worktree, the M4 suite was run, and the module was restored
byte-identically (SHA-256
`c3b5d049148ec6c6a98ac65ed30d533c2d2e0f8e445d93e48ef65f100b56d8a8`). **All
six KILLED by public-API tests for the intended invariant.**

| # | mutant | intended invariant | killed by |
|---|---|---|---|
| F1 | remove the 8 provenance fields from the payload | fingerprint covers provenance | 22 fail (all `test_x_a`, `test_x_g_payload`, `test_x_h`) |
| F2 | dedup by `(accession, value)` instead of the full fingerprint | provenance-only differences never collapse | 16 fail (all `test_x_b`, `test_x_c`, `test_x_d`) |
| G1 | `type(dt) is datetime` → `isinstance` | datetime subclass rejected | 7 fail (`test_y_a`, `test_y_b`, `test_y_k`) |
| G2 | `_is_aware` exact-type → `isinstance` | exact-type policy holds | 7 fail (`test_y_a`, `test_y_c`) |
| G3 | remove the naive/aware guard in `_to_utc` | naive timestamp refused | 12 fail (`test_y_g`, `test_y_h`) |
| G4 | silently coerce an invalid cutoff instead of refusing | invalid cutoff refused | 34 fail (`test_a_cutoff_*`, `test_y_c`) |

## REM-M4-F-G-H results

- **M4 focused suite:** **295 passed** (was 248; +47 = group X 25 + group Y 22).
- **M2 + M3 audit:** **508 passed** (unchanged — no M1/M2/M3 contract change).
- **Full `tests/` suite:** **3820 passed, 7 skipped, 2 failed** (`EXIT=1`). The 2
  failures are `tests/test_c_f2_env_isolation.py::test_no_test_module_writes_env_at_import_time`
  and `::test_nested_pins_restore_to_the_outer_value` — **pre-existing**, proven by
  running the full `tests/` suite on a pristine `58e8e12` worktree: identical
  **3740 passed, 7 skipped, 2 failed**. The +80 passed on this branch is exactly
  the M4 test growth (215→295), with no non-M4 change.
- **Pre-existing `scripts/` fixture error (disclosed, not counted):**
  `scripts/test_phase1_refactoring.py::test_share_count` (`fixture 'ticker' not
  found`) is a setup ERROR, identical on pristine main; `scripts/` is outside
  `tests/` and not part of the full-suite pass count above.
- **Determinism:** a multi-candidate, multi-provenance, multi-group snapshot
  fingerprint is identical across `PYTHONHASHSEED` 0/1/12345/99999 and across all
  permutations of a provenance-differing candidate set (single fingerprint, single
  `MULTIPLE_OBSERVATIONS`).
- **A–E adversarial suites:** all previously passing M4 tests still pass (the
  248 pre-existing M4 tests are a subset of the 295).
- **Lint:** `ruff check --select E4,E7,E9,F` — all checks passed (also removed a
  pre-existing unused `MappingStatus` import in the integrity test file).

## REM-M4-F-G-H scope

Modifies only `data/pit_cutoff_resolver.py`, `tests/audit/test_t18_a03_m4_cutoff_integrity.py`,
and this M4 audit doc. No M1/M2/M3 contract change. No production
valuation/SOLVED/Telegram/backtest change. No M5. No force/reset/rebase/PR/merge.
`.agent_tmp/` and `docs/design/` preserved.

## REM-M4-G-FIX1 — trusted timezone boundary (independent-audit BLOCKER)

> **SUPERSEDED by REM-M4-G-FIX2 (see the last section).** FIX1's exact-type
> allowlist still trusted `ZoneInfo`, which `ZoneInfo.from_file()` can forge from
> caller-supplied TZif bytes. FIX2 replaces it with a UTC-only (object-identity)
> boundary and renames the reason code `UNTRUSTED_TIMEZONE` → `NON_UTC_TIMEZONE`.
> The text below records FIX1's design and results for the historical record; it
> no longer describes the live policy.

**Defect (audited).** REM-M4-G refused `datetime` *subclasses* but trusted any
`tzinfo` attached to an **exact-type** `datetime`. `_to_utc` then called
`dt.astimezone(timezone.utc)`, which consults the tzinfo's `utcoffset()`. A custom
`tzinfo` returning a forged offset moved the instant, so a fact genuinely public
*after* the cutoff became `ELIGIBLE` — in **both** `resolve_cutoff_eligibility`
and `resolve_cutoff_snapshot`. Four vectors were reproduced: lying `utcoffset`
(+23:59), stateful `utcoffset` (None then +23:59), `dst()` raising with a forged
offset, and a negative-offset malicious cutoff.

**Fix — trusted timezone allowlist, exact-type, no untrusted method calls.**
- New `_is_trusted_tz(tz)` → `type(tz) in _TRUSTED_TZ_TYPES`, where the allowlist
  is exactly `datetime.timezone` and (if present) `zoneinfo.ZoneInfo`. Trust is
  decided from the **type alone**; no `utcoffset`/`dst`/`tzname`/comparison of an
  untrusted object is ever called to decide trust.
- `_is_aware` now requires an exact `datetime` **and** a trusted exact tzinfo
  **before** it calls `utcoffset` (a safe, deterministic interpreter
  implementation for trusted types only).
- `_to_utc` normalises only trusted input to a plain base `datetime` in
  `timezone.utc`, rebuilt from integer components.
- New `_to_utc_for(dt, code)` returns `(None, UNTRUSTED_TIMEZONE)` for an exact
  `datetime` with a non-None untrusted tzinfo, and `(None, code)` otherwise
  (naive → `NAIVE_TIMESTAMP` for availability / `CUTOFF_INVALID` for cutoff;
  wrong types and subclasses keep their established codes). Wired into the
  cutoff path, the availability path, and the snapshot aggregate (which surfaces
  `UNTRUSTED_TIMEZONE` when the cutoff is untrusted).
- New reason code `UNTRUSTED_TIMEZONE`. `BaseException` is still never caught
  (KeyboardInterrupt / SystemExit propagate — verified).

**What remains outside the trust boundary.** Only `datetime.timezone` and
`zoneinfo.ZoneInfo` are trusted. Any other tzinfo (custom class, subclass of a
trusted type, third-party implementation) is refused — this is a deliberate
strict policy, not an oversight. `zoneinfo` depends on the system tz database;
if it is absent the allowlist falls back to `datetime.timezone` only. `filed` /
`period_end` remain exact `date`s; the availability floor still fails closed if
the tz database is unavailable.

**Tests (group Z, 29).** A: the original audit attacks (lying/stateful/raising-dst
availability, negative-offset malicious cutoff, malicious availability and cutoff
tz) — never ELIGIBLE in either API. B: hostile variants (None offset, raising
utcoffset/dst/tzname, non-timedelta offset, out-of-range offset, custom subclass,
constructible `ZoneInfo` subclass) — refused, and a call-counter proves untrusted
methods are **not** invoked for rejection. C: trusted controls (`timezone.utc`,
fixed-offset `timezone`, `ZoneInfo`) still ELIGIBLE; naive refused; cutoff
equality / ±1µs boundary; UTC-vs-+08:00 equivalent instants agree; verdict
timestamps are normalised to UTC and equivalent instants share one fingerprint.
D: cross-API consistency across every hostile tz (both APIs agree, never
ELIGIBLE). E: producer paths — `availability_for` rejects a naive
`filing_timestamp`, passes a trusted one through to full resolver validation, and
an untrusted tz on the observation is refused even when its wall clock is before
the cutoff.

**Mutation (real source, disposable worktree, restored byte-identically —
`12b1d82b773f1624709ae43c8ccabe1ce237c0590335ad2998ea25273f6c2601`).** All seven
KILLED by public-API tests:

| # | mutant | killed by |
|---|---|---|
| M1 | remove the tz type allowlist | 17 fail (16 group-Z) |
| M2 | restore acceptance of arbitrary tzinfo | 11 fail (all group-Z) |
| M3 | `astimezone()` before tz validation | 1 fail (`test_z_b1[_CountingTZ]`) |
| M4 | bypass cutoff tz validation | 3 fail (`test_z_a4`, `test_z_d`) |
| M5 | bypass availability tz validation | 17 fail (13 group-Z) |
| M6 | trust raw tzinfo / skip UTC normalisation | 2 fail (`test_z_c7`, `test_z_c8`) |
| M7 | restore the audited pre-fix (G5) `_is_aware` | 11 fail (all group-Z) |

**Results.**
- **M4 focused suite:** **324 passed** (295 pre-existing + 29 group-Z).
- **M2 + M3 audit:** **508 passed** (unchanged — no M1/M2/M3 contract change).
- **Full `tests/` suite:** **3849 passed, 7 skipped, 2 failed**. The 2 failures are
  the pre-existing `tests/test_c_f2_env_isolation.py::test_no_test_module_writes_env_at_import_time`
  and `::test_nested_pins_restore_to_the_outer_value` (identical on pristine
  `58e8e12`). The +29 over the prior 3820 is exactly group Z; no non-M4 change.
- **Determinism:** a multi-group snapshot fingerprint (including a +08:00 input) is
  identical across `PYTHONHASHSEED` 0/42 and across all permutations of the input
  set — one fingerprint, no hash-order dependence.
- **Lint:** `ruff check --select E4,E7,E9,F` — all checks passed.

**Scope.** Modifies only `data/pit_cutoff_resolver.py`,
`tests/audit/test_t18_a03_m4_cutoff_integrity.py`, and this M4 audit doc. No M1/M2/M3
contract change. No production valuation/SOLVED/Telegram/backtest change. No M5.
No commit/push/merge. `.agent_tmp/` and `docs/design/` preserved.

# REM-M4-G-FIX2 — UTC-only eligibility boundary (independent-audit BLOCKER)

Status: **M4 VERIFIED — INDEPENDENT AUDIT (ROLE B) AND FINAL ACCEPTANCE (ROLE C) PASSED**

**Defect (audited).** REM-M4-G-FIX1 trusted any **exact-type**
`zoneinfo.ZoneInfo`. But `ZoneInfo.from_file(fileobj, key=...)` builds an exact
`ZoneInfo` from caller-supplied **TZif bytes**, so a forged single-`ttinfo`
offset (±23:59) could move a genuinely post-cutoff instant before the cutoff and
turn it `ELIGIBLE` — in **both** `resolve_cutoff_eligibility` and
`resolve_cutoff_snapshot`, on both the availability and cutoff vectors. The
existing 324-test M4 suite did **not** catch it (an M8-style probe passed).
Fixed offsets via `datetime.timezone` were an equivalent (unfixed) vector.

**Fix — UTC-only boundary, object identity, no conversion.**
- Removed the `zoneinfo` import, `_TRUSTED_TZ_TYPES`, and `_is_trusted_tz`.
  Added `_is_canonical_utc_tz(tz) → tz is timezone.utc` (**identity**, not
  equality) and `_is_canonical_utc(dt) → type(dt) is datetime and dt.tzinfo is
  timezone.utc`.
- `_to_utc(dt)` returns `None` unless `dt` is canonical UTC; otherwise it
  **rebuilds** a plain base `datetime` from integer components. It never calls
  `astimezone`, so no tzinfo is consulted and no wall time is converted.
- `_to_utc_for(dt, code)` returns `(None, NON_UTC_TIMEZONE)` for an exact
  `datetime` with a non-None tzinfo that is not the canonical `timezone.utc`
  object; otherwise `(None, code)` for naive/wrong-type/subclass
  (`NAIVE_TIMESTAMP` / `CUTOFF_INVALID`). Decided from object identity alone.
- Reason code `UNTRUSTED_TIMEZONE` replaced by `NON_UTC_TIMEZONE`.
- Removed the now-dead `_is_aware` (no production caller after FIX2; the a02
  contract tests patch `data.pit_contracts._is_aware`, a different module).

**Producer path tightened (`data/filing_facts.py::availability_for`).** The
explicit `filing_timestamp` branch now accepts only an exact `datetime` whose
`tzinfo is timezone.utc`; a naive, non-UTC, `ZoneInfo`, or subclassed timestamp
returns `None` (the fact is refused upstream) instead of being preserved
verbatim. The conservative default path already returns canonical UTC (via
`.astimezone(timezone.utc)`), so ordinary filings are unaffected.

**What the boundary proves — and does not.** It enforces *representation*: an
accepted instant is a canonical UTC value, and no caller-supplied offset can be
used to reinterpret it. It does **not** prove the source instant is authentic
(a caller could still pass a canonical-UTC value that is simply wrong). See §13.

**Tests (group FIX2, 28 public-API tests).**
- A: forged `ZoneInfo` via `ZoneInfo.from_file` with ±23:59 offsets (incl. the
  same `key` as a legitimate zone) and a forged cutoff — all `REFUSED` with
  `NON_UTC_TIMEZONE`, never `ELIGIBLE`, in both APIs. The exact audit scenario
  (honest NY post-cutoff vs forged NY) is never `ELIGIBLE`.
- B: non-UTC fixed offsets (+23:59, −23:59, ±1/5/8/12 h) and a separately
  constructed zero-offset `timezone(timedelta(0), "UTC")` are `REFUSED`;
  canonical `timezone.utc` (and the interned `timezone(timedelta(0))`) are
  accepted.
- C: every hostile custom `tzinfo` (counting/stateful/None/raising/non-timedelta/
  out-of-range/negative) is refused, and a call-counter proves no method is
  invoked; hostile cutoffs refused on both APIs.
- D: canonical-UTC controls eligible; ±1 µs cutoff boundary; `datetime.min/max`
  UTC never crash; producer default path eligible; direct construction eligible.
- E: cross-API no-disagreement for forged `ZoneInfo` (availability + cutoff);
  stateful tz never yields API disagreement; producer rejects a non-UTC
  `filing_timestamp` and passes canonical UTC through.

**Real source-level mutation (production module, restored byte-identically —
`a72b0a8fdb9193664098cbcd00feb07f9df9307e77c18df78b6c0b6836b82c7f`).** All nine
KILLED by the full M4 suite (integrity + patch-mutation files):

| # | mutant | result | killed by (approx.) |
|---|---|---|---|
| M1 | re-allow any `ZoneInfo` (FIX1 regression) | KILLED | 17 fail (group FIX2/Z) |
| M2 | accept any non-None tz | KILLED | 42 fail |
| M3 | `==` instead of `is` (named zero-offset slips in) | KILLED | 1 fail (`test_fx2_b4`) |
| M4 | `_to_utc` drops the canonical-UTC guard | KILLED | 50 fail |
| M5 | `_is_exact_datetime` uses `isinstance` (subclasses) | KILLED | 9 fail |
| M6 | `_to_utc_for` returns the generic code, not `NON_UTC_TIMEZONE` | KILLED | 42 fail |
| M7 | `_is_canonical_utc` drops the tz check | KILLED | 50 fail |
| M8 | `_is_canonical_utc` drops the exact-datetime check | KILLED | 56 fail |
| M9 | `_to_utc_for` never emits `NON_UTC_TIMEZONE` | KILLED | 42 fail |

**Results.**
- **M4 focused suite:** **352 passed** (324 prior, updated to the new policy, + 28
  group FIX2).
- **M2 + M3 + M4:** **860 passed** — no M1/M2/M3 contract change.
- **Full `tests/` suite:** **3877 passed, 7 skipped, 2 failed**. The 2 failures are
  the pre-existing `tests/test_c_f2_env_isolation.py` env-isolation tests
  (identical on pristine `58e8e12`); +28 over baseline's 3849 is exactly group
  FIX2. Zero regressions.
- **Determinism:** the 28 FIX2 tests pass under `PYTHONHASHSEED` 0/1/42/12345; a
  forged-zone verdict and its snapshot fingerprint are byte-identical across
  seeds (`refused` / `NON_UTC_TIMEZONE` / same fingerprint).
- **Lint:** `ruff check --select E4,E7,E9,F` on the changed files — all checks
  passed (the project's gate; the ruff-default ruleset flags pre-existing
  style-only items across the repo, unchanged in kind).

**Scope.** Modifies only `data/pit_cutoff_resolver.py`,
`data/filing_facts.py` (producer `filing_timestamp` branch only),
`tests/audit/test_t18_a03_m4_cutoff_integrity.py`, and this M4 audit doc. No
M1/M2/M3 contract change beyond the tightened producer timestamp branch. No
production valuation / SOLVED / Telegram / backtest change. No M5. No
commit/push/merge. `.agent_tmp/` and `docs/design/` preserved.

**Independent review record.** Role B (independent adversarial audit) and Role C
(final acceptance) both PASSED with no BLOCKER/HIGH/MEDIUM findings; the only
findings were one LOW documentation phrasing (F1, corrected by DOC-FIX1) and one
informational note (F2, representation ≠ authenticity, already accurate). Both
roles verified the implementation at sha256
`a72b0a8fdb9193664098cbcd00feb07f9df9307e77c18df78b6c0b6836b82c7f`, which is the
current checkout. Evidence: `.agent_tmp/t18-a03-m4-g-fix2-role-b/` and
`.agent_tmp/t18-a03-m4-g-fix2-role-c/`. DOC-FIX1 (documentation-only, three hunks)
corrected the stale §2/§3 timezone wording; it did not re-verify the implementation.
