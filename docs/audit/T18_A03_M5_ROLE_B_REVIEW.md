# T18-A03-M5 — ROLE B INDEPENDENT PHASE 0 REVIEW

Role: **Independent Auditor — Role B**
Scope: audit the M5 Phase 0 report and its two deliverables, independently reproduce the
three mandatory gaps, resolve Q1–Q5, and recommend Phase 1 entry.
Branch reviewed: `agent/t18-a03-m5-phase0` @ `d6be0ce2f31902978cc16890fd6edab41844cd2a`.
No production source, existing test, Phase 0 document, `main`, or Git history was modified.
This review is an untracked file; it was **not committed**.

Evidence labels used below: **REPRODUCED** (ran it myself), **STATIC** (read-only source
inspection), **NOT REPRODUCED**, **INCONCLUSIVE**. A defect is never called reproduced
from Role A's text alone.

---

## 1. Independent baseline verification

| Claim | Verified value | Result |
|---|---|---|
| Branch | `agent/t18-a03-m5-phase0` | ✅ |
| HEAD SHA | `d6be0ce2f31902978cc16890fd6edab41844cd2a` | ✅ |
| `origin/main` | `38cf7abfc9e2b7f00ea4d4de5761b079e3762a25` | ✅ |
| Local `main` | `730702d772c56c3ec1150dce4a79f58e9afcb76d` (stale, untouched) | ✅ |
| Branch vs main | differs by exactly the 2 docs (`git diff --name-only origin/main..HEAD`) | ✅ |
| Working tree | clean | ✅ |
| Two docs present | `T18_A03_M5_PHASE0_BASELINE.md` (sha `aea7b21d…`), `T18_A03_M5_TEST_SPEC.md` (sha `24498645…`) | ✅ |
| No unauthorized source/test change | commit stat = 2 docs, +823 lines only | ✅ |
| Clone | shallow | ✅ |
| M4 branch ancestor of main | `b67289d` is ancestor of `38cf7ab` | ✅ |

### 1.1 PR #9 — **omitted by Role A; fix is absent from main** (FINDING B-0)

The directive required checking PR #9. Independently verified via the GitHub API and by
fetching `pull/9/head`:

- PR #9 title: `fix(benchmark): T18-A13-FIX1 fail-closed hostile price_timestamp serialization (F-R1-2)`.
- State: **merged**, but its **base** is `agent/t18-a03-m4-remediation` (sha `06989aa`), **not `main`**.
- Head: `agent/t18-a13-fix1-hostile-price-timestamp` @ `d9c47c49566b537370c8f317d8107344a7d18272`.
- Merge commit `2ce73b17…` is **not an ancestor of `origin/main`** (`git merge-base --is-ancestor` → NO; object absent locally).
- The PR's added test `tests/audit/test_t18_a13_fix1_collector_hostile_timestamp.py` is **ABSENT** from `origin/main` and from the Phase 0 branch.
- The PR modifies `benchmark/collector.py` (+58/−9): fail-closed `_serialize_price_timestamp` / `_capture_price_timestamp`, forcing `BLOCKED` when a hostile `price_timestamp` cannot be serialized.

**Impact on M5:** PR #9 is the benchmark-collector price-basis output layer (T18-A13-FIX1),
orthogonal to the M1–M4 SEC evidence chain, so it does not change the three gap
reproductions below. But the M5 baseline's "latest main SHA" is **not the full integration
tip**: a merged remediation commit exists that main does not contain. Role A's baseline
(§1.2) lists PRs #6/#7/#8 and stops; it never mentions PR #9. **Baseline-completeness
defect** (severity MEDIUM for baseline accuracy; LOW for M5 core). Required: record PR #9,
its merge destination, and decide whether M5 rebases onto it when it reaches `main`.

---

## 2. Document accuracy review

### 2.1 Claims verified accurate

- Module line counts: M1 `657`, M2 `1176`, M3 `2208`, M4 `1880`, A04 `560`, price-basis `555` — all match `wc -l`.
- Test counts spot-checked: M4 integrity `265`, A04 `49`, M3 base `44` — match.
- Executed audit baseline: `pytest tests/audit -q` → **1415 passed** (independently rerun).
- A04 required set is `revenue`, `shares_outstanding`, derived `free_cash_flow`; `price` out of scope; **EBIT absent** — verified in `qualify_valuation_inputs`.
- `qualify_fact` re-runs M2 (`observation.issues()`, `check_eligibility`), M3 (`mapping_decision.accepted`, `_mapping_binds_to_observation`), M4 (`resolve_cutoff_eligibility`) — verified.
- `_mapping_binds_to_observation` compares **local names only** — verified.
- M4 on main uses exact-type `_is_genuine_observation` (`type(obj) is FilingFactObservation and type(prov) is SecProvenance`) — verified (REM-M4-A).
- A02 `PitValuationSnapshot` exists and is a distinct valuation-vintage contract — verified.
- M4 grouping key `(concept, unit, period_end)` and aggregate precedence `CUTOFF_INVALID > REFUSED > ELIGIBLE > INELIGIBLE` — verified.

### 2.2 Inaccuracies / material omissions

| ID | Document | Issue | Severity |
|---|---|---|---|
| D-1 | BASELINE §5 | GAP-M5-1 is classified **"NC (same-concept reuse)"** — a *test-coverage* gap. It is in fact a **reproduced behavioural defect**: M4 returns `ELIGIBLE` for a mapping whose `source_sha256`/`source_evidence_id` belong to a different observation/entity (see §3.1). The baseline understates severity. | HIGH |
| D-2 | BASELINE §7 / SPEC P0-4 | Neither document records that **`resolve_cutoff_snapshot` returns aggregate `ELIGIBLE` when only *one* fact is eligible**, and `eligible_facts()` then returns that subset while 2 of 3 facts are `INELIGIBLE`. The baseline only discusses A04 `QualifiedInputs.ok` (which does require all). This is the crux of GAP-M5-3 and is under-documented. | HIGH |
| D-3 | SPEC §3.1 / §5 | P0-1 is framed as "different accession / different entity"; it does **not** name the **`source_sha256` / `source_evidence_id` reuse** vector that GAP-M5-1 actually exploits. | MEDIUM |
| D-4 | SPEC §5 | P0-2 is **cross-accession only**; there is no **cross-entity (different CIK)** scenario, which is the GAP-M5-2 attack. | MEDIUM |
| D-5 | SPEC §3.4 D10 | D10 is classed **PC**; at the M4 snapshot level, partial→ELIGIBLE is **NC** (and behaves worse than "partial"). | LOW |
| D-6 | BASELINE §1.2 | PR #9 omitted (see §1.1). | MEDIUM |

The documents are otherwise accurate: contracts, APIs, coverage citations, and the
six-objective structure are grounded in source. No invented API names were found.

### 2.3 Architecture / dependency review of the proposed test spec

- Proposed composer lives in `analysis/` and imports `data.filing_facts`,
  `data.pit_cutoff_resolver`, `data.sec_concept_resolver` (and optionally
  `analysis.valuation_qualification`). Those `data` modules import nothing from
  `analysis`, so **no cycle** is introduced at the `data→analysis` layer.
- **Constraint (must be stated in Phase 1):** the composer must **not** import `models/`,
  `reporting/`, or `telegram_bot/`. `models/reverse_dcf` lazily imports
  `analysis.valuation_qualification`; a module-level `analysis → models` import would risk
  a `models ↔ analysis` cycle. Keep the composer dependency-free of `models`.
- **Mocks:** M5-A injects a fake HTTP **transport** into the real `SecEdgarClient`; M2/M3/M4
  run their real public APIs. This is acceptable and is **not** "testing only its own
  mocks". The spec must forbid asserting against a hand-rolled reimplementation of M2/M3/M4
  arithmetic.

---

## 3. Gap reproduction results

All reproductions were run offline against the real public APIs on branch
`agent/t18-a03-m5-phase0` @ `d6be0ce`. Harness: `/tmp/m5_roleb/repro_gaps.py` (not in repo).
M3 decisions are produced by the real `resolve_concept`; observations are real
`FilingFactObservation` objects with real `SecProvenance`; cutoffs are canonical UTC.

### 3.1 GAP-M5-1 — Mapping identity reuse — **REPRODUCED**

**Minimal case (official M3 bridge):**

```python
from datetime import date, datetime, timezone
import data.pit_cutoff_resolver as m4
from data.filing_facts import FilingFactObservation, SecProvenance, availability_for, FilingAvailabilityPolicy
from data.sec_concept_resolver import (concept_identity_from_observation, ConceptDefinition,
    MappingRule, MappingEvidence, resolve_concept)
NS="http://fasb.org/us-gaap/2023"; CUT=datetime(2024,6,1,tzinfo=timezone.utc)
def obs(cik, acc, sha, ev):
    p=SecProvenance(cik=cik, accession_number=acc, form="10-K", filed=date(2024,2,15),
        period_end=date(2023,12,31), concept="Revenues", unit="USD",
        source_evidence_id=ev, source_sha256=sha, taxonomy="us-gaap")
    return FilingFactObservation(provenance=p, value=100.0,
        availability=availability_for(date(2024,2,15)),
        availability_policy=FilingAvailabilityPolicy.CONSERVATIVE_NEXT_UTC_DAY)
A=obs("0000320193","0000320193-24-000001","a"*64,"ev-entity-A")
B=obs("0000000001","0000000001-24-000002","b"*64,"ev-entity-B")
ident_A,_=concept_identity_from_observation(A, taxonomy="us-gaap", namespace=NS, taxonomy_version="2023")
q="us-gaap:Revenues"
sdef=ConceptDefinition(qname=q, namespace=NS, taxonomy="us-gaap", taxonomy_version="2023",
    period_type="duration", balance="credit", data_type="monetaryItemType", unit="USD")
rule=MappingRule(rule_id="r", version="1.0.0", source_qname=q, target_qname=q, taxonomy="us-gaap", taxonomy_version="2023")
mapA=resolve_concept(MappingEvidence(source_identity=ident_A, source_definition=sdef,
    target_candidates=(sdef,), rules=(rule,)))
v=m4.resolve_cutoff_eligibility(B, CUT, mapping_decision=mapA)
print(v.status.value, v.codes(), v.mapping_identity_bound, v.mapping_authorized)
```

**Actual output (verified):**

```
bridge identity for A: qname= us-gaap:Revenues evidence_id= ev-entity-A sha256= aaaa…(64)
mapping_A status: exact | identity sha: aaaa…(64) | obs_B sha: bbbb…(64)
M4(obs_B, mapping_A) => eligible () | identity_bound: True | authorized: True
```

Additional reproduced variants:

| Variant | Observed |
|---|---|
| Mapping `source_sha256="a"*64` vs observation `"b"*64` | `ELIGIBLE`, `identity_bound=True`, `mapping_authorized=True` |
| Mapping `source_evidence_id="sec:cf:0000320193"` (CIK A) vs observation CIK `0000000001` | `ELIGIBLE` |
| `qualify_fact(...)` (A04) with the mismatched mapping | `qualified` |
| Mapping target unit `USD` vs observation unit `EUR` | `ELIGIBLE` |

**Determinations (requested):**

- **Does M4 return ELIGIBLE?** **Yes.**
- **Which identity attributes are checked?** In `_bind_mapping_identity` (M4 L960): exact
  `ConceptIdentity` type, `ident.issues()` empty, `source.local_name == prov` concept local
  name, and `prov.taxonomy == source.taxonomy`.
- **Which attributes are missing?** `source_sha256`, `source_evidence_id` (and the CIK
  embedded therein), `prov.cik`, `prov.accession_number`, and the observation's `unit`
  (mapping target unit vs observation unit) are **not** bound.
- **Exploitable through a public API?** **Yes** — `resolve_cutoff_eligibility(...,
  mapping_decision=...)` and `analysis.valuation_qualification.qualify_fact(...)`.
- **Defect location:** **M4 `_bind_mapping_identity`** under-binds relative to its own
  docstring ("Prove the M3 source identity authorizes **THIS observation's** provenance").
  M3 is correct: `concept_identity_from_observation` deliberately copies
  `source_evidence_id`/`source_sha256` from the observation's `SecProvenance`, i.e. the
  identity is observation-scoped **when built through the official bridge**. The
  integration (M4) ignores that scoping.
- **False ELIGIBLE possible?** **Yes** — a fact can be marked `ELIGIBLE` with a concept
  mapping derived from a different observation/entity. (Temporal eligibility is still
  correct; the defect is identity binding.)
- **Remediation required?** **Yes** (see Q4).

**Evidence class:** REPRODUCED (executed).

### 3.2 GAP-M5-2 — Cross-entity snapshot contamination — **REPRODUCED**

**Minimal case:**

```python
rev_a = obs(cik="0000320193", accession="0000320193-24-000001", concept="Revenues", value=100.0)
ebit_b= obs(cik="0000000001", accession="0000000001-24-000002", concept="OperatingIncomeLoss", value=10.0)
snap = m4.resolve_cutoff_snapshot([rev_a, ebit_b], CUT)
```

**Actual output (verified):**

```
snapshot status = eligible codes = ()
  decision concept='OperatingIncomeLoss' status=eligible selected_cik=0000000001
  decision concept='Revenues'          status=eligible selected_cik=0000320193
distinct CIKs in snapshot = {'0000320193', '0000000001'}
```

A04 with revenue from CIK A, shares from CIK B, FCF from CIK A:

```
QualifiedInputs.ok = True
  free_cash_flow: qualified
  revenue: qualified
  shares_outstanding: qualified
```

**Nuance (important):** same **concept**/period across different CIKs *is* refused, but only
incidentally by the duplicate/conflict logic — not by an entity check:

- same concept, different CIK, **same** value → `REFUSED` `MULTIPLE_OBSERVATIONS`;
- same concept, different CIK, **different** value → `REFUSED` `CONFLICTING_FILINGS`.

So cross-entity contamination is **not detected** when the facts are **different concepts**
(the realistic Revenue/EBIT/FCF/Shares snapshot), and the refusal that does occur for the
same-concept case carries no entity-specific reason code.

**Determinations:**

- **Does M4 accept the snapshot?** **Yes** — aggregate `ELIGIBLE` with two different CIKs.
- **Exposed through the public API?** **Yes** — `resolve_cutoff_snapshot` and A04 `qualify_valuation_inputs`.
- **Entity coherence checked anywhere else?** **No.** `grep` over `pit_cutoff_resolver.py`
  and `valuation_qualification.py` shows `cik` is only captured for lineage/evidence, never
  compared across facts. Group key is `(concept, unit, period_end)` — no CIK.
- **Is CIK sufficient as entity authority?** For consolidated statements, **yes** (see Q2),
  with explicit exceptions for co-registrant/guarantor structures.
- **False ELIGIBLE possible?** **Yes.**
- **Remediation required?** **Yes** (M5 entity-coherence guard; Q2).

**Evidence class:** REPRODUCED (executed).

### 3.3 GAP-M5-3 — Cross-period contamination — **REPRODUCED**

**Literal example (Revenue FY2023, EBIT FY2024, Shares disclosed 2025, cutoff mid-2024):**

```
aggregate: eligible codes: ('FUTURE_INFORMATION',)
eligible_facts() len: 1 -> ['Revenues']
decisions: [('CommonStockSharesOutstanding','ineligible'),
            ('OperatingIncomeLoss','ineligible'),
            ('Revenues','eligible')]
```

**All individually PIT-eligible but period-incoherent (Revenue period_end 2023-12-31;
EBIT and Shares period_end 2024-03-31, filed 2024-05-01):**

```
period-incoherent (all eligible) -> snapshot status = eligible codes = ()
  CommonStockSharesOutstanding: eligible (period_end=2024-03-31)
  OperatingIncomeLoss:          eligible (period_end=2024-03-31)
  Revenues:                     eligible (period_end=2023-12-31)
distinct period_end values = ['2023-12-31', '2024-03-31']
```

A04 with revenue FY2023 + shares/FCF Q1-2024:

```
QualifiedInputs.ok = True   (revenue, shares_outstanding, free_cash_flow all qualified)
```

**Determinations:**

- **Does the snapshot return ELIGIBLE?** **Yes** — in both the literal (2 of 3 facts
  `INELIGIBLE`) and the all-eligible period-incoherent cases.
- **Is period coherence checked?** **No.** Grouping is per `(concept, unit, period_end)`;
  there is no cross-concept period alignment, no `period_type`, no `fiscal_period` check.
- **Are PIT eligibility and period coherence conflated?** **Yes.** Aggregate `ELIGIBLE`
  means "at least one fact is temporally eligible", which is then surfaced by
  `eligible_facts()` as a valid subset even when other required facts are `INELIGIBLE`.
  This contradicts `eligible_facts()`'s own docstring claim that a partial set must never
  be surfaced.
- **Correct policy?** Distinguish **three** orthogonal axes (see Q3): period-end/period-start
  + period-type coherence, and disclosure-time (`availability`) eligibility.
- **False ELIGIBLE possible?** **Yes** (partial and cross-period).
- **Remediation required?** **Yes** (M5 coherence guard; Q3).

**Evidence class:** REPRODUCED (executed).

### 3.4 Additional reproduced findings (beyond the three mandatory gaps)

| ID | Finding | Actual | Evidence |
|---|---|---|---|
| X-1 | **Partial-as-ELIGIBLE**: `resolve_cutoff_snapshot` returns `ELIGIBLE` when only 1 of 3 facts is eligible, and `eligible_facts()` returns that subset. | `eligible_facts()` len 1 of 3 | REPRODUCED |
| X-2 | **Observation unit not bound**: mapping target `USD` authorizes an observation with `unit="EUR"`. | `ELIGIBLE` | REPRODUCED |
| X-3 | **Same-concept cross-CIK is refused only incidentally** (`MULTIPLE_OBSERVATIONS`/`CONFLICTING_FILINGS`), with no entity-specific code. | refused, no entity code | REPRODUCED |
| X-4 | **PR #9 absent from main** (baseline completeness). | fix not in main | REPRODUCED |

---

## 4. Recommendations for Q1–Q5

### Q1 — Snapshot composition policy: P-a (M4 unchanged + separate guard) vs P-b (production `compose_snapshot()`)

**Recommendation: P-a, implemented as a single new `compose_snapshot()` entry point in the
`analysis/` layer; M4 unchanged.**

- M4 is heavily validated (265 integrity + 23 mutation tests, plus REM-M4-A/E/G remediation)
  and its job is *homogeneous* PIT eligibility + same-key conflict resolution. Changing it
  to model cross-fact composition would blur that contract and raise regression risk.
- A separate composer keeps concerns orthogonal: M4 = "was this fact public at the cutoff?",
  M5 = "do these facts describe one coherent entity/period snapshot?".
- To avoid the "two APIs, consumer bypasses the guard" risk of a pure P-a, make the
  composer the **single** composition entry point (not an optional side-check) and have
  `qualify_valuation_inputs` delegate to it. That is P-a architecturally but with one
  guarded API — no bypass.
- P-b (a production `compose_snapshot()` wired into ReverseDCF) is a **later** step, only
  after the composer passes its own audit; it is not needed for the Phase 1 test harness.
- Testability: high (pure function over evidence). Regression risk: low (M4 untouched).

### Q2 — Entity coherence: is CIK authoritative?

**Recommendation: CIK is the primary entity authority for a consolidated snapshot, with
explicit, narrow exceptions.**

Rules:
- **Accept** only when every required fact shares one normalized 10-digit CIK, and that CIK
  is **declared explicitly** on the snapshot (never inferred from the first fact).
- **Reject** any fact whose CIK differs from the snapshot's declared entity, with an
  explicit `ENTITY_MISMATCH` code (not a generic duplicate/conflict code).
- **Accession↔entity consistency:** the accession's leading 10 digits should equal the CIK
  (accessions are `CIK-YY-SEQ`); recommend enforcing this as a secondary binding.
- **Exceptions (must be explicit policy, out of Phase 1):** co-registrant/guarantor sets,
  successor/predecessor entities (mergers), and different share classes (same CIK, distinct
  `dei` tags). Never mix parent and subsidiary CIKs silently.
- Do **not** use ticker or company name as authority (unstable, non-unique).

### Q3 — Period coherence

**Recommendation: model three orthogonal axes and never conflate them.**

- **Axis 1 — period boundaries:** every *duration* fact carries `period_end` (+
  `period_start` when present) and `fiscal_year`/`fiscal_period`. A coherent snapshot
  requires the duration facts to share the same `period_end` and, when present, the same
  `period_start` and `fiscal_period`.
- **Axis 2 — period type:** derive duration-vs-instant from the M3 `ConceptDefinition`
  (`PeriodType`). **Instant** facts (e.g. `dei:EntityCommonStockSharesOutstanding`) are not
  required to share the duration boundary; they must instead carry an explicit `as_of` that
  is ≤ cutoff and within a documented tolerance of the snapshot period (or be refused).
- **Axis 3 — disclosure time:** PIT eligibility uses `availability` (filing-derived floor),
  **not** `period_end`. A fact with `period_end=2023-12-31` may be disclosed
  `2024-02-15`; the two must remain independent.
- **Annual vs quarterly:** do not mix in one snapshot without an explicit
  `period_policy` (`ANNUAL_ONLY` / `TTM`). TTM construction is out of M5 scope.
- **Restatements:** for Phase 1, **refuse on same-period conflicting values** (consistent
  with M4's conflict policy). "Latest admissible restatement wins" is a Phase 2 policy
  decision and must be explicit, with provenance retained.
- **Shares:** instant; align to `period_end` or an explicit `as_of` with tolerance; same
  CIK; record the alignment relation.
- Proposed coherence kinds: `PERIOD_ALIGNED`, `PERIOD_MISMATCH`, `MIXED_ANNUAL_QUARTERLY`,
  `INSTANT_MISALIGNED`, `MISSING_PERIOD`.

### Q4 — GAP-M5-1 fix scope: is a minimal M4 `_bind_mapping_identity` correction necessary?

**Recommendation: YES — but first resolve the semantic scope of
`ConceptIdentity.source_evidence_id`/`source_sha256`.**

Evidence:
- `concept_identity_from_observation` copies **both** `source_evidence_id` and
  `source_sha256` from the observation's `SecProvenance` → **observation-scoped by
  construction**.
- However, the existing M4/A04 test fixtures construct `ConceptIdentity` directly with
  `source_evidence_id="sec:cf:0000320193"` while the observation uses `source_evidence_id="e"`
  (definition-scoped in fixtures), while **both use the same `source_sha256`**.

Therefore:
- **Minimal, low-risk M4 fix (recommended):** in `_bind_mapping_identity`, require
  `ident.source_sha256 == prov.source_sha256` (both fields are mandatory — `issues()`
  refuses if missing/malformed — so the check is always applicable). Mismatch →
  **REFUSED** `CONCEPT_MAPPING_IDENTITY_MISMATCH`. This is compatible with all existing
  fixtures (same SHA) and closes the "different observation payload" attack.
- **Do not bind `source_evidence_id` blindly:** existing fixtures use different values
  (`"e"` vs `"sec:cf:…"`), and its scope is ambiguous. Decide Q4a:
  - if observation-scoped (matches the bridge), bind it too and **update the fixtures**
    (deliberate, reviewed test change); or
  - if definition-scoped, leave it unbound and close the entity gap in M5 (Q2).
- **Defense-in-depth in M5:** bind `prov.cik` and `accession` to the snapshot's declared
  entity (Q2), so cross-entity reuse is refused even if a caller bypasses the bridge.
- **Owner:** M4 `_bind_mapping_identity` for `source_sha256` (and `source_evidence_id` if
  observation-scoped); M5 composer for `cik`/`accession`.
- **Fail-closed:** any mismatch → `REFUSED`, never `ELIGIBLE`.
- **Compatibility risk:** `source_sha256` bind = low (fixtures share the SHA);
  `source_evidence_id` bind = high (fixtures differ → must update).
- **Required regression tests:** sha mismatch → REFUSED; sha equal → ELIGIBLE; evidence_id
  mismatch (if bound) → REFUSED; cross-entity CIK → REFUSED (M5); A04 `qualify_fact` with a
  mismatched mapping → `REJECTED`; and a mutation killing the new equality guard.

### Q5 — A02 scope: should `data/pit_contracts.py` remain outside M5 core scope?

**Recommendation: YES — keep A02 outside M5 core scope.**

- A02 `PitValuationSnapshot`/`PitObservation`/`IdentityBinding` is a **valuation-vintage**
  snapshot (a PIT record of a valuation), not a multi-fact SEC **evidence** snapshot. The
  lifecycles, inputs, and identity rules differ.
- Reusing A02's `PitValuationSnapshot` for M5 would conflate two "snapshot" concepts and
  create a naming/semantic collision (already flagged as Q9 in the Phase 0 spec).
- Necessary integration dependency: if an M5 evidence snapshot later feeds a valuation
  vintage, the vintage should **reference** the M5 snapshot's `entity_cik`, `cutoff`, and
  fingerprint as an input — but that is a Phase 2 wiring, not Phase 1.
- Do not duplicate A02's `IdentityBinding` logic; if a shared notion of entity binding is
  needed, factor it explicitly rather than importing the valuation-vintage contract.

---

## 5. Additional attack scenarios the Phase 0 spec does not fully cover

The directive's §5 list, mapped to the spec:

| # | Scenario | Spec status | Recommendation |
|---|---|---|---|
| 1 | Same CIK, different accession | Partial (P0-2 cross-accession, not same-CIK explicit) | Add explicit same-CIK/different-accession case. |
| 2 | Same accession, different filing document/form | **Missing** | Add P1: same accession with different `form`/index must not be merged silently. |
| 3 | Same concept, incompatible units | **Missing** (X-2 reproduced) | Add **P0**: observation `unit` must equal the authorized unit; currently ELIGIBLE. |
| 4 | Duration fact substituted for instant fact | **Missing** | Add P1: `PeriodType` must be bound (shares instant vs revenue duration). |
| 5 | Annual fact substituted for quarterly fact | **Missing** | Add P1: `fiscal_period`/`period_start` coherence. |
| 6 | Amendment vs original conflict | Covered (M2/M4) | Keep AC. |
| 7 | Duplicate facts, different provenance | Covered (M2/M4 dedup by full fingerprint incl. cik/sha) | Keep AC. |
| 8 | Evidence object mutation after mapping | Partial (M3 deep-freeze) | Add P1: mutate observation/mapping after construction → decision unchanged or refused. |
| 9 | Mapping copied between companies | **Missing** (GAP-M5-1) | Add **P0**: mapping `source_sha256`/`source_evidence_id` from entity A applied to entity B. |
| 10 | Same-period facts, different disclosure timestamps | **Missing** | Add P1: same period, different `availability`; ensure no silent pick. |
| 11 | Post-cutoff amendment affecting replay | Covered (M2/M4, C2) | Keep AC. |
| 12 | Missing required snapshot components | Covered (D10) | Keep, but target M4 aggregate too (X-1). |
| 13 | Snapshot fingerprint instability | Covered (D12/F3) | Keep. |
| 14 | Conflicting facts hidden by input ordering | Covered (D6/F1) | Keep. |

New P0/P1 cases to add: **same-concept incompatible units (P0)**, **mapping copied between
companies / sha-evidence reuse (P0)**, **cross-entity different-concept snapshot (P0)**,
**same accession different document (P1)**, **duration↔instant substitution (P1)**,
**annual↔quarterly substitution (P1)**, **evidence mutation after mapping (P1)**,
**same-period different disclosure timestamps (P1)**.

---

## 6. Regression and safety

| Check | Result |
|---|---|
| `pytest tests/audit -q` | **1415 passed** (independently rerun) |
| `pytest test_t18_a03_m3_concept_resolver.py test_t18_a03_m4_cutoff_integrity.py test_t18_a04_valuation_qualification.py -q` | **426 passed** |
| `pytest tests/test_c_f2_env_isolation.py -q` | 1 failed, 10 passed — pre-existing (`tests/audit/test_t16_adversarial_solved.py:24-25` module-level `os.environ`) |
| `pytest scripts/test_phase1_refactoring.py -q` | 2 passed, **1 error** — pre-existing (`fixture 'ticker' not found`) |
| PR #9 test present on branch/main | **ABSENT** |

No production source, existing test, Phase 0 document, `main`, or Git history was modified.
The reproduction harness lives in `/tmp/m5_roleb/` (outside the repo). This review file is
untracked and not committed. PR #9 was not cherry-picked.

---

## 7. Risk classification

| ID | Risk | Severity | False ELIGIBLE? | Status |
|---|---|---|---|---|
| R-1 | GAP-M5-1 mapping identity reuse (sha/evidence_id/cross-entity) | **HIGH** | **Yes** | REPRODUCED; fix required (Q4) |
| R-2 | GAP-M5-2 cross-entity snapshot (different concepts, different CIKs) | **HIGH** | **Yes** | REPRODUCED; fix required (Q2) |
| R-3 | GAP-M5-3 partial-as-ELIGIBLE + cross-period incoherence | **HIGH** | **Yes** | REPRODUCED; fix required (Q3) |
| R-4 | Observation unit not bound (EUR authorized by USD mapping) | **MEDIUM** | **Yes** | REPRODUCED; add P0 |
| R-5 | PR #9 fix absent from main; baseline omitted it | **MEDIUM** (baseline) / LOW (M5 core) | No | REPRODUCED; baseline correction |
| R-6 | Baseline under-classifies R-1/R-3 as test gaps | **MEDIUM** (documentation) | No | Required change |
| R-7 | Test spec omits sha/evidence_id + cross-CIK P0 cases | **MEDIUM** | No | Required change |
| R-8 | Open Q1–Q9 block implementation | **MEDIUM** (process) | No | Decide Q4/Q2/Q3 first |

---

## 8. Explicit Phase 1 entry recommendation

**Phase 1 may enter only after the following required changes are made to the Phase 0
deliverables and the blocking decisions are recorded.** The Phase 0 work is fundamentally
sound and independently reproducible; it is not rejected.

Required changes (documentation only, before Phase 1 implementation):
1. **Baseline §1:** record PR #9 (merged into `agent/t18-a03-m4-remediation`, head
   `d9c47c4`, **absent from main**) and state the rebase/merge plan.
2. **Baseline §5 / §7:** reclassify GAP-M5-1 from "NC test gap" to **reproduced behavioural
   defect**; document that `resolve_cutoff_snapshot` returns aggregate `ELIGIBLE` on a
   partial set and that `eligible_facts()` returns the subset (X-1).
3. **Test spec §5:** add **P0** for (a) mapping `source_sha256`/`source_evidence_id` reuse
   across observations/entities, (b) cross-entity (different CIK) snapshots, (c) same
   concept incompatible units; add **P1** for same-accession different document,
   duration↔instant, annual↔quarterly, evidence mutation, and same-period different
   disclosure timestamps.
4. **Resolve Q4/Q2/Q3** (and confirm Q1/Q5) with explicit decisions recorded; Q4a
   (observation- vs definition-scoped `ConceptIdentity.source_*`) is the gate for whether
   the M4 bind includes `source_evidence_id`.
5. **State the architecture constraint**: the M5 composer lives in `analysis/`, must not
   import `models/`/`reporting/`/`telegram_bot/`, and must be the single composition entry
   point (no bypass of the coherence guard).

Phase 1 implementation must then be test-first, fail-closed, and must not weaken any
existing M1–M4 guarantee. M4 changes (if any) require their own mutation-backed regression
tests and a compatibility audit of fixtures.

---

## 9. Final verdict

**ACCEPT WITH REQUIRED CHANGES**

Rationale: the Phase 0 deliverables are accurate on contracts and coverage and the six-
objective test design is sound; the three mandatory gaps are all **independently
REPRODUCED** and confirm the documents' direction. However, the baseline omits PR #9,
under-classifies GAP-M5-1 (and under-documents the partial-as-ELIGIBLE behaviour), and the
test spec omits the two most important reproduced P0 vectors (sha/evidence_id reuse and
cross-CIK contamination). These are correctable documentation changes plus decisions on
Q2/Q3/Q4; once made, Phase 1 may begin.

**Do not start Phase 1 implementation until the required changes and decisions above are
recorded and independently re-reviewed.**

*End of Role B review. No source, test, Phase 0 document, main, or history was modified;
no commit, no push, no cherry-pick.*
