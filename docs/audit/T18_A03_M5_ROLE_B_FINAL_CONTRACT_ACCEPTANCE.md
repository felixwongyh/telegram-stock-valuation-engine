# T18-A03-M5 — ROLE B FINAL CONTRACT ACCEPTANCE

Role: **Independent Auditor — Role B (final contract acceptance)**
Reviewed: `PHASE0_BASELINE.md`, `TEST_SPEC.md` (Rev2), `PHASE0_REVISION1.md`,
`PHASE0_REVISION2.md`, `ROLE_B_REVIEW.md`, `ROLE_B_FINAL_DESIGN_REVIEW.md`.
Branch: `agent/t18-a03-m5-phase0` @ `d6be0ce2f31902978cc16890fd6edab41844cd2a`.
Read-only: this is the only file added; no production source, existing test, Phase 0
document, `main`, or Git history was modified. No commit, no Phase 1.

Evidence labels: **VERIFIED** (ran/read it), **STATIC**, **REPRODUCED**, **NOT PROVEN**.

Governing principle: **宁可少一个 SOLVED，也不能多一个错误的 SOLVED。**

---

## 1. Revision 2 integrity

| Check | Result |
|---|---|
| Branch / HEAD | `agent/t18-a03-m5-phase0` @ `d6be0ce` (no commit; ending == starting) | ✅ |
| `origin/main` / local `main` | `38cf7ab` / `730702d` (untouched) | ✅ |
| Tracked changes | only `PHASE0_BASELINE.md` + `TEST_SPEC.md` (Rev1/Rev2 edits) | ✅ |
| Untracked | `PHASE0_REVISION1.md`, `PHASE0_REVISION2.md`, both Role B docs | ✅ |
| No production/test change | `git diff --name-only` = 2 docs | ✅ |
| RDC-1…RDC-7 present | TEST_SPEC §16.1–§16.7 | ✅ VERIFIED |
| Closed reason codes | 17 codes in `SnapshotReasonCode` | ✅ VERIFIED |
| Deferred items enumerated | 8 items (§16.11) | ✅ VERIFIED |
| PR #9 | not modified / not cherry-picked | ✅ |

Revision 2 is faithful and complete on the RDC list. The remaining issues are **contract
precision/safety gaps in RDC-1 and the reason-code mapping**, not revision-integrity
failures.

---

## 2. RDC-1 acceptance — sealed `QualifiedSnapshot` threat analysis

The design as written (TEST_SPEC §16.1) is a `@dataclass(frozen=True)` `QualifiedSnapshot`
with a module-private `_QUALIFIED_SEAL = object()`, a `__post_init__` identity check, and a
downstream gate using `isinstance(x, QualifiedSnapshot)` + `x.snapshot.status is QUALIFIED`.

### 2.1 Threat matrix (independently reproduced)

I reproduced the exact pattern in a standalone script (not the repo module; the module does
not exist yet). Observed:

```
replace FORGED: {'revenue': 999999999} | seal ok: True
copy facts: {'revenue': 1} | deepcopy facts: {'revenue': 1}
deepcopy nested mutation: {'revenue': 999999999}
pickle roundtrip facts: {'revenue': 1} | seal identity preserved: False
subclass isinstance: True | facts: {'revenue': 42}
__new__ FORGED: {'revenue': 999999999} | __post_init__ skipped
```

| Vector | Result | Class | Assessment |
|---|---|---|---|
| Direct construction without seal | blocked (`__post_init__` raises) | API | ✅ safe |
| Forged seal value | blocked unless the attacker imports `_QUALIFIED_SEAL` | process | ⚠ unavoidable in-process |
| **`dataclasses.replace(valid, snapshot=fake)`** | **FORGED** — the seal is copied; a hand-built `HistoricalEvidenceSnapshot(status=QUALIFIED)` passes `__post_init__` | **API** | ❌ **hole** |
| `copy.copy` / `copy.deepcopy` | copies preserve a valid-looking object; `__post_init__` is not re-run; deepcopy of a mutable nested `facts` dict can be mutated | API | ❌ **hole** (nested mutation) |
| **`pickle` round-trip / crafted payload** | unpickling skips `__post_init__`; seal identity is not preserved, but the gate checks only `isinstance` + status | API | ❌ **hole** |
| **Subclass of `QualifiedSnapshot`** | `isinstance` returns True; gate accepts | API | ❌ **hole** |
| Mutation of nested facts | if `facts`/`diagnostics` are plain dicts/lists, mutable after construction | API | ❌ **hole** |
| Reuse after source evidence changes | capability carries no cutoff/evidence binding; a stale capability can be reused | API | ❌ **hole** |
| Fingerprint substitution | gate does not recompute the fingerprint; a swapped snapshot is not detected | API | ❌ **hole** |
| `object.__new__` + `object.__setattr__` | bypasses `__post_init__`; needs the seal reference | process | ⚠ unavoidable in-process |
| Object reconstruction via `__reduce__` | default dataclass reduce reconstructs without `__post_init__` | API | ❌ **hole** |

**Conclusion:** the seal as written provides **only construction-time** protection. It does
**not** prevent a normal caller from producing a valid capability via `dataclasses.replace`
with a hand-built `QUALIFIED` snapshot, nor via copy/pickle/subclass/nested mutation. The
contract's claim "a caller cannot forge one by setting `status=QUALIFIED` on a frozen
dataclass" is **false** for `dataclasses.replace`, because `HistoricalEvidenceSnapshot` is a
public constructible dataclass and the seal is copied by `replace`.

**Practical vs absolute:** an in-process attacker with `import` access can always import the
private sentinel, use `object.__new__`, or monkeypatch — no Python design prevents that. The
contract correctly disclaims cryptographic security. But `replace`, `copy`, `pickle`,
subclassing, and mutable nested facts are **standard API operations**, not process-level
attacks, and they must be closed.

### 2.2 Minimum runtime enforcement required (Condition C-1)

1. **Non-forgeable `QUALIFIED` status.** `HistoricalEvidenceSnapshot` must not be publicly
   constructible with `status=QUALIFIED`. Use a module-private status sentinel / private
   constructor (or a private `_Snapshot` with a read-only public view) so a hand-built
   snapshot cannot claim `QUALIFIED`.
2. **Final, non-replaceable capability.** `QualifiedSnapshot` must be `@final`-equivalent,
   not a public dataclass with init fields (or `_seal` `init=False`), with `__slots__`.
   Override `__copy__`/`__deepcopy__` to return `self`, and `__reduce__`/`__reduce_ex__` to
   raise `TypeError` (no pickle).
3. **Type-exact gate.** Use `type(x) is QualifiedSnapshot` (not `isinstance`) to block
   subclasses; re-validate `x.snapshot.status is QUALIFIED`.
4. **Fingerprint-bound seal.** Seal = `(sentinel, snapshot_fingerprint, cutoff, entity_cik)`;
   the gate **recomputes** the fingerprint over the exact snapshot content and compares it to
   the sealed value (closes `replace`/substitution).
5. **Cutoff/entity binding.** The gate checks the capability's cutoff/entity match the
   requested valuation (closes stale reuse).
6. **Deep-freeze nested evidence.** `facts`, `diagnostics`, and any nested mappings are
   `MappingProxyType`/tuples (closes nested mutation).
7. **Document process limits.** State explicitly that in-process malicious code can bypass
   any Python check; the goal is accidental/unintended qualification prevention.

**RDC-1 verdict:** **NOT ACCEPTED AS WRITTEN.** The design direction is correct, but the
concrete forgery vectors above require the C-1 refinement before Phase 1.

---

## 3. B1–B11 audit matrix

All paths exist (STATIC, verified in source). "Real-path assertion" is what the planned test
must do (not a mock).

| ID | Source path | Current behaviour | Indiv. elig.? | Snapshot qual.? | Downstream? | Planned test | Real-path assertion required |
|---|---|---|---|---|---|---|---|
| B1 | `data/pit_cutoff_resolver.py:1054` `resolve_cutoff_eligibility` (default `require_concept_mapping=False`) | ELIGIBLE without mapping | **Yes** | No | No | `test_bypass_b1_*` | Call M4 directly; assert result is not accepted by the gate |
| B2 | `data/pit_cutoff_resolver.py:1712` `resolve_cutoff_snapshot` (default False) | aggregate ELIGIBLE on partial | Yes | **No** | No | `test_bypass_b2_*` | Call M4 snapshot; assert gate rejects `PitCutoffSnapshot` |
| B3 | `data/pit_cutoff_resolver.py:515` `eligible_facts()` | subset when aggregate ELIGIBLE | Yes | No | No | `test_bypass_b3_*` | Assert subset is not a `QualifiedSnapshot` |
| B4 | `analysis/valuation_qualification.py:202` `qualify_fact` (default True; caller can set False) | qualified without mapping if False | Yes | No | No | `test_bypass_b4_*` | Call with False; assert not a capability |
| B5 | `analysis/valuation_qualification.py:504` `qualify_valuation_inputs` | `ok=True` if all qualified; no EBIT/entity/period | Yes | No | No | `test_bypass_b5_*` | Assert `QualifiedInputs.ok` is not a capability |
| **B6** | `analysis/valuation_qualification.py:129` `QualifiedInputs.ok` → `models/reverse_dcf.py:374` | gate refuses if `not qualified.ok`; **authorizes if ok** | — | No | **Yes (latent)** | `test_bypass_b6_*` | Build `QualifiedInputs(ok=True)`; assert the new gate rejects it |
| **B7** | `models/reverse_dcf.py:446` `qualification_context=None`; `:1238` marker | opt-in; no context → SOLVED unchanged + `UNAVAILABLE_NO_EVIDENCE` | — | No | **Yes (active)** | `test_bypass_b7_*` | Call without context; assert result is not M5-qualified (marker present) |
| **B8** | `analysis/verified_fact.py:527` `build_production_verifier` → `models/sotp.py:204-206` | SOTP-specific verifier | separate | No | **Yes for SOTP** | `test_bypass_b8_*` | Assert SOTP verifier result is not a capability |
| **B9** | `models/base.py:2223` `price_basis_gate`; `analysis/sensitivity.py:282-288`; `analysis/scenario.py:114-120` | price/share basis only | No | No | Gate only | `test_bypass_b9_*` | Assert gate result is not evidence qualification |
| **B10** | `models/solved_eligibility.py:48` `SolvedEligibility.ok`; `models/reverse_dcf.py:1204-1208` | SOLVED gate | No | No | Gate only | `test_bypass_b10_*` | Assert distinct from `QualifiedInputs`/capability |
| **B11** | `analysis/valuation_qualification.py:486` `ValuationEvidenceContext` (public); `models/reverse_dcf.py:333` `isinstance` | caller-built context passes the type check | — | No | **Yes if passed** | `test_bypass_b11_*` | Build a context; assert the new gate rejects it |

**Findings:**
- **B6, B7, B11 are the live downstream bypasses.** B7 is the active production path today
  (no context supplied); B6 activates whenever a context is supplied; B11 is the construction
  vector. All three must be closed by making the gate accept only a hardened
  `QualifiedSnapshot` and by marking legacy results explicitly non-qualified.
- **B8/B9/B10 are adjacent gates**, not M5 qualification. They must be explicitly declared
  non-substitutable; SOTP integration remains a deferred decision.
- The planned tests exist by name (11 `test_bypass_b*`), but the contract does not yet pin
  the exact assertions; §16.8's "Real-path assertion required" column above must be adopted.
- **B1–B5 do not authorize downstream today**, but they are the raw materials a caller could
  feed into B11; the gate must reject all of them by type.

---

## 4. Aggregate contract acceptance

| Rule | Contract | Assessment |
|---|---|---|
| `REFUSED > PARTIAL > INCOHERENT > QUALIFIED` | §16.2 | ✅ complete and ordered |
| Empty ⇒ `REFUSED/NO_OBSERVATIONS` | §16.2 | ✅ (matches M4 `NO_OBSERVATIONS`) |
| PARTIAL + incoherence ⇒ PARTIAL, diagnostics retained | §16.2 | ✅ explicit |
| `missing` vs `failed` distinct | §16.3 | ✅ (`MISSING_EVIDENCE` vs `REJECTED`/`UNRESOLVED`) |
| Optional cannot satisfy required completeness | §16.3 | ✅ |
| `MISSING_EVIDENCE` per-fact, not top-level | §16.2 | ✅ consistent |
| Reason codes closed (17) | §16.7 | ✅ closed enum |

**Contradiction found (Condition C-2):** the **reason-code → status mapping** is not fully
specified, and two rules can disagree:
- §16.5 says `PERIOD_TYPE_UNPROVEN` ⇒ **REFUSED**; §16.2 says period-coherence failure ⇒
  **INCOHERENT**. If a required fact is individually eligible but its period type is absent,
  which status wins? (Recommended: `PERIOD_TYPE_UNPROVEN` ⇒ REFUSED, because coherence
  cannot be established; `PERIOD_MISMATCH`/`MIXED_ANNUAL_QUARTERLY`/`INSTANT_MISALIGNED` ⇒
  INCOHERENT.)
- `UNIT_MISMATCH` has no assigned status (REFUSED or INCOHERENT?).

**Required:** a normative reason-code → status table (C-2). Without it, Phase 1 tests cannot
assert deterministic statuses.

---

## 5. Entity and period acceptance

| Rule | Contract | Assessment |
|---|---|---|
| 10-digit canonical CIK | §16.4 | ✅ |
| Leading-zero normalization | §16.4 (`_normalise_cik` semantics) | ✅ |
| Accession prefix = CIK | §16.4 (`accession[:10] == normalize_cik`) | ✅ (M2 validates `NNNNNNNNNN-NN-NNNNNN`) |
| Cross-CIK refusal | §16.4 (`ENTITY_MISMATCH`) | ✅ |
| Mapping source period type | §16.5 (`source_definition["period_type"]`) | ✅ (M4 verdict lacks period_type; mapping has it) |
| Annual/quarterly refusal | §16.6 | ✅ |
| Duration/instant compatibility | §16.5 | ✅ (minor: state instant as-of = `period_end`) |
| Shares exact as-of alignment | §16.6 (`share_asof_tolerance_days = 0`) | ✅ |
| Restatement conflict refusal | §16.6 | ✅ |
| TTM unsupported | §16.6 (`TTM_UNSUPPORTED`) | ✅ |

**Unsupported assumptions to record (non-blocking):**
- `period_type` value type: `source_definition["period_type"]` is `Any`; Phase 1 must accept
  only `PeriodType.DURATION`/`INSTANT` and refuse anything else (`PERIOD_TYPE_UNPROVEN`).
- `fiscal_period`/`fiscal_year` may be `None`; annual/quarterly coherence cannot be assessed
  → refuse (`PERIOD_MISMATCH`) rather than guess.
- Accession prefix for co-registrant/guarantor filings may differ from the subject CIK; the
  contract refuses it (conservative) — correct for Phase 1.
- Instant facts: define `as_of = period_end` explicitly (M2 has no separate as-of field).

---

## 6. Deferred-risk assessment

| Deferred item | Safe to defer? | Can it produce a falsely qualified result? | Condition |
|---|---|---|---|
| `source_evidence_id` scope | ✅ | No — `source_sha256` + CIK/accession are bound | Document residual risk |
| Cross-entity exceptions | ✅ | No — refused in Phase 1 | — |
| Shares tolerance | ✅ | No — exact equality is conservative | — |
| TTM | ✅ | No — unsupported/refused | — |
| Latest-restatement-wins | ✅ | No — refuse-on-conflict | — |
| EBIT/shares/FCF concept identities | ⚠ | No — absence yields PARTIAL/refused | **Functional blocker** for a four-fact `QUALIFIED`; Phase 1 can build the machinery but cannot reach `QUALIFIED` until these are locked |
| SOTP integration (B8) | ⚠ | **Only if SOTP claims M5 qualification** | Declare SOTP `verified_fact` explicitly non-M5-qualified; add B8 test |
| Legacy no-context ReverseDCF | ⚠ | **Only if a consumer ignores the marker** | Enforce `UNAVAILABLE_NO_EVIDENCE` is machine-readable and consumers check it; test B7 |

No deferred item leaves a **composer-level** false-qualified path, provided C-1 is applied.
The two ⚠ items are consumer-boundary conditions, not composer holes.

---

## 7. Phase 1 readiness

### 7.1 Dependency order (updated with acceptance conditions)

1. **Contract types + immutable result objects** — including the hardened capability
   (C-1) and the reason-code → status table (C-2).
2. **M4 `source_sha256` identity binding** — equality with `prov.source_sha256`.
3. **Composer skeleton + required-fact completeness** — `require_concept_mapping=True`.
4. **Entity coherence** — normalized CIK + accession prefix.
5. **Period coherence** — `period_type` from M3 mapping; annual/quarterly; instant shares.
6. **Aggregate status + reason codes** — §16.2 + C-2 table.
7. **Snapshot fingerprint** — commits to facts + mappings + cutoff + policy + entity +
   period + codes; stable across ordering/`PYTHONHASHSEED`.
8. **Consumer authorization enforcement** — hardened capability; gate accepts only it;
   B6/B7/B11 closed; SOTP/legacy marked non-qualified.
9. **Adversarial P0/P1 + B1–B11 tests** — real production paths, exact assertions.
10. **Mutation tests MT-1…MT-12** — killed; byte-identical restore.
11. **Full regression** — `pytest tests/audit` (≥1415) + full suite; disclose pre-existing
    failures; golden zero-drift.

### 7.2 Missing architectural prerequisite

The specification is missing a **forgery-resistant capability contract**: the current
`frozen dataclass + object() sentinel + isinstance` design is forgeable via
`dataclasses.replace`, copy/pickle, subclassing, and mutable nested facts (reproduced). This
must be resolved (C-1) **before** Step 8 can be implemented safely.

### 7.3 Can Phase 1 begin without changing the approved contract?

**No.** C-1 (seal hardening) and C-2 (reason-code → status mapping) require a contract
revision. The rest of Phase 1 (M4 bind, composer, entity/period coherence, fingerprint,
tests) can proceed once C-1/C-2 are recorded.

---

## 8. Exact remaining conditions

### C-1 (blocking) — Forge-resistant capability
- Non-forgeable `QUALIFIED` status (private status sentinel / private constructor).
- `QualifiedSnapshot` final, non-replaceable; `__copy__`/`__deepcopy__` return self;
  `__reduce__`/`__reduce_ex__` raise.
- Gate uses `type(x) is QualifiedSnapshot`, re-validates status, **recomputes** fingerprint,
  checks cutoff/entity binding.
- Deep-freeze `facts`/`diagnostics`.
- Document in-process process-security limits.

### C-2 (blocking) — Reason-code → status table
- Normative mapping, e.g.:
  - `NO_OBSERVATIONS`, `INVALID_CUTOFF`, `SNAPSHOT_ERROR`, `CIK_INVALID`,
    `ACCESSION_CIK_MISMATCH`, `ENTITY_MISMATCH`, `PERIOD_TYPE_UNPROVEN`, `UNIT_MISMATCH`,
    `TTM_UNSUPPORTED`, `RESTATEMENT_CONFLICT`, `CROSS_ACCESSION`, `MAPPING_NOT_AUTHORIZED`
    ⇒ **REFUSED**.
  - `MISSING_REQUIRED`, `INELIGIBLE_REQUIRED` ⇒ **PARTIAL**.
  - `PERIOD_MISMATCH`, `MIXED_ANNUAL_QUARTERLY`, `INSTANT_MISALIGNED` ⇒ **INCOHERENT**.
- Resolve the §16.2 vs §16.5 conflict explicitly.

### C-3 (Phase 1 obligation, non-blocking to start)
- Gate wiring: `ReverseDCFModel` accepts only the hardened capability; B6/B7/B11 closed.
- B1–B11 tests exercise the real production path with the exact assertions in §3.
- SOTP/legacy marked non-M5-qualified.

### C-4 (functional, non-blocking to safety)
- Lock EBIT/shares/FCF concept identities before a four-fact `QUALIFIED` can be produced;
  until then expect `PARTIAL`.

---

## 9. Verdict

**ACCEPT WITH CONDITIONS — PHASE 1 BLOCKED UNTIL CONDITIONS RESOLVED.**

RDC-2…RDC-7 are accepted as specified. RDC-1's direction is correct, but its concrete
`frozen dataclass + object() sentinel + isinstance` design is **forgeable through standard
API operations** (reproduced: `dataclasses.replace`, copy/deepcopy nested mutation, pickle,
subclass, `__new__`), and the aggregate contract lacks a normative reason-code → status
table. Phase 1 must not begin until **C-1** and **C-2** are incorporated; C-3/C-4 are
implementation obligations. No production source, test, Phase 0 document, `main`, or history
was modified; no Phase 1 work was started.

*End of Role B final contract acceptance.*
