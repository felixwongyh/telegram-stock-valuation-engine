# T109 — Role B Independent Audit of T108 Phase C ShareFact Producer

**Role:** Independent Reviewer (Role B). Read-only. No code/tests changed.
**Governing rule:** 宁可少一只 SOLVED，也不能多一只错误的 SOLVED.

---

## 1. Verdict

**REJECT.**

The composition → construction → minting chain is internally careful (transplant/value/cik mutations rejected; N-1/N-2 resolved; no production wiring). However, the **public** `ingest_share_facts` mints **trusted** `ComposedShareProvenance` from **caller-fabricated `FilingShareFact`s** whose `FilingInstanceIdentity.payload_sha256` is only *format-checked* (64-hex), never verified against real fetched bytes. The authenticated fetch/extraction is **not** part of the minting boundary; the producer trusts the caller to have run the extractor. Separately, `ComposedShareProvenance` is a public frozen dataclass whose `marker` defaults to the real sentinel, so a directly-constructed provenance verifies. Both are material false-trust paths under the task's explicit rules.

---

## 2. Repository integrity

- Branch `agent/t18-a03-m5-phase1a-fix2`; **HEAD `fd99f4f`** before/after.
- T108 hashes **match**: producer `87cbccf8…`, composer `4d6d5919…`, test `b8b77bc0…`.
- Baseline intact: `filing_share_extractor` `06fe77bf…`, `share_count_engine` `ed19a68a…`, `share_count_evidence` `994cd1e6…`, `sec_evidence_ingestion` `c20f994c…`. T106/T107 docs intact. No source/test changed by the audit; no commit/push/merge/PR/deploy.

---

## 3. Findings

### A. Can callers forge a genuine observation? — PARTIAL (feeds the REJECT)
- `ComposedShareObservation` is a plain `@dataclass(frozen=True)` — publicly constructible.
- `produce_share_fact(obs)` accepts any `isinstance(obs, ComposedShareObservation)` and returns `ShareFact(..., provenance=None)` — so a caller-created observation yields an **untrusted** fact (good), but it is *accepted*, not rejected. `test_caller_created_observation_rejected` only rejects a `SimpleNamespace` (non-observation), not a real caller-built observation.
- The trusted path is `ingest_share_facts(facts, ...)`, which takes **`FilingShareFact`s** (not observations). The composer re-validates identity *fields* (CIK/accession/form/period/64-hex digest/URL), dimensions, caliber, cutoff — but **not** that `payload_sha256` matches actual fetched bytes. So the "genuine origin" of a fact is assumed, not established.

### B. Provenance minting / marker integrity — DEFECT
`analysis/share_fact_producer.py`:
- `ComposedShareProvenance.marker: object = field(default_factory=lambda: _FACT_PROVENANCE_MARKER)` (L149) — the default is the **real** sentinel, so any caller constructing `ComposedShareProvenance(...)` gets a valid marker. **Probe P6: a directly-constructed provenance verifies a fabricated fact → True.**
- `_mint_share_fact_provenance` is private but importable; minting is "only" via `ingest_share_facts` by convention, not enforced.
- `__reduce__` raises (non-serialisable) — prevents pickling, but not in-process construction/copy.
- The marker/frozen/non-serialisable are **not** a trust boundary (task pre-acknowledges this class of limitation; but combined with A it lets a caller mint/forge trusted provenance).

### C. Digest binding & transplant — MOSTLY GOOD
- `fact_digest` = sha256 over value/unit/concept/caliber/period_end/start/period_type/form_type/**accession_number**/dimensions. `observation_digest` = sha256 over the full observation (incl. cik/accession/form/url/payload_sha256/availability/metric/scope/class/dimensions).
- **Probe P2**: provenance for accession A verified against a same-content fact with accession B (no identity args) → **False** (accession is in `fact_digest`). **P3** value change → False. **P4** unchanged copy → True. **P5** wrong `cik` passed → False.
- **Gap (bounded)**: `verify(fact, *, cik=None, accession=None, payload_sha256=None)` — when identity args are omitted, only marker + `fact_digest` are checked; `cik`/`payload_sha256`/`availability`/`metric`/`scope` are **not** re-checked. Cross-accession transplant is still rejected (accession in fact_digest), but a fact with the same accession yet a *different* `payload_sha256` would pass `verify(fact)` (the stored `observation_digest` is never recomputed in `verify`). In practice accession ⇒ payload, so exploitability is low, but it is a real binding weakness.

### D. Provenance scope vs T93–T98 — COHERENT (bounded)
- The new `ComposedShareProvenance` is clearly distinct from T93–T98 `ShareFactProvenance`; it is not accepted by `_trusted_provenance`/`build_share_count_evidence` (Phase D pending) — no compatibility claim beyond its own scope. **Name collision**: `_mint_share_fact_provenance` exists in both `analysis/share_fact_producer.py` (Phase C → `ComposedShareProvenance`) and `analysis/share_count_evidence.py` (T93 → `ShareFactProvenance`); different modules, no runtime clash, but confusing. A Phase D adapter contract is needed before integration. Phase C can be judged on its own boundary (currently insufficient — see A/B).

### E. ShareFact construction / field preservation — GOOD
`produce_share_fact` re-validates metric∈`_SHARE_METRICS`, share unit∈`_RAW_SHARE_UNITS`, finite `value>0`, trusted dimensions; rebuilds `ShareFact` with exact source fields (concept, caliber, period_end/start, period_type, filing_date, form_type, accession_number, canonical dimensions, `source="filing_xbrl"`). Weighted-avg basic/diluted/period-end stay distinct (enforced upstream by the composer's `CALIBER_PERIOD_MISMATCH`). Class-specific stays class-specific (composer `NON_CLASS_DIMENSION`). Constructing a `ShareFact` yields `provenance=None` (not trusted).

### F. Ingestion boundary / positive path — PARTIAL
`ingest_share_facts(facts, *, cutoff, target_cik)` runs `compose_share_observations` → `produce_share_fact` → `_mint_share_fact_provenance`. It does **not** fetch or extract. The genuine positive path requires the caller to run `FilingShareExtractor().extract(ticker)` first (`test_extractor_to_provenance` does this with a real digest). **But** the other positive tests feed `_fact()` — a fabricated `FilingShareFact` (identity sha `"a"*64`) — and `ingest_share_facts` mints trusted provenance from it (**Probe P1: fabricated fact → 1 fact, trusted=True**).

---

## 4. Mandatory transplant / omitted-identity results (probes)

| Case | Result |
|---|---|
| P1 fabricated `FilingShareFact` (sha `"a"*64`) → `ingest_share_facts` | **1 fact, trusted=True** (false-trust) |
| P2 verify provenance of accession A vs same-content fact accession B (no args) | False ✓ |
| P3 verify vs value-changed fact | False ✓ |
| P4 verify vs unchanged copy | True ✓ |
| P5 verify vs wrong `cik` passed | False ✓ |
| P6 directly-constructed `ComposedShareProvenance` vs fabricated fact | **True** (forged) |

---

## 5. T107 N-1 / N-2

- **N-1 RESOLVED**: `_resolve_conflicts` keeps distinct accessions as separate observations (`by_accession.setdefault`), collapses only same-accession duplicates, sorts by accession → order-independent. Verified in source (L294-325).
- **N-2 RESOLVED**: T106 report L124-129 now states top-level 3439/21, stress 183/1 (=165 excl. t10 + 18 t10, one partition), audit 1673/3, total **5295/25**. Documentation corrected.

---

## 6. Tests / mutation evidence

- Focused T108+T106: **52 passed** (T108 23 + T106 29). Ruff `E4,E7,E9,F` clean on the three files.
- T108's 23 tests cover many negatives (transplant, mutated value/caliber/dimensions, substituted digest, wrong cik/accession, naive/after cutoff, unsupported concept, weighted-avg-as-period-end, missing identity, companyfacts substitution, conflicting values, equal-value distinct-accession preservation, permutation, same-accession dedupe, extractor→provenance). **Gap**: the positive tests that mint via `_fact()` fixtures demonstrate P1 (a fabricated fact mints trusted provenance) — they are not proof of a source-verified boundary.
- Mutation claims (8/8) were **not** independently replayed; the boundary defects above are demonstrated directly by probes P1/P6.

---

## 7. Production wiring — ABSENT
No production module imports `analysis.share_fact_producer` (`produce_share_fact`/`ingest_share_facts`/`ComposedShareProvenance`). No Telegram/qualification/router wiring; no SOLVED path; M5 not activated. The `share_count_evidence.py` `_mint_share_fact_provenance` is the pre-existing T93 function, untouched.

---

## 8. Required amendments (for a later Role A pass — not implemented here)

1. **Establish origin in the minting boundary.** `ingest_share_facts` must not mint from caller-fabricated `FilingShareFact`s. Options (pick one, narrow): (a) take a ticker and run `FilingShareExtractor.extract` itself (single genuine producer); or (b) re-verify `identity.payload_sha256` against the actual authenticated bytes; or (c) require a creation capability on `FilingInstanceIdentity` set only by `fetch_filing_instance_authenticated`.
2. **Fix the marker default.** `ComposedShareProvenance.marker` must default to `None` (not `_FACT_PROVENANCE_MARKER`) and be set only inside `_mint_share_fact_provenance`; `verify` must reject `marker is not _FACT_PROVENANCE_MARKER`.
3. **Bind cik/payload/availability in `verify`.** Either fold `cik`, `payload_sha256`, `availability`, `metric`, `scope` into the fact digest (or a verified observation-digest recompute), or make the identity args mandatory for `trusted_share_provenance`.
4. **Clarify the `_mint_share_fact_provenance` name collision** with the T93 function before Phase D.

---

## 9. Authorization status

- Phase B composition: **INDEPENDENTLY ACCEPTED.**
- Phase C implementation: **REJECTED (material false-trust path)** — pending a narrow Role A amendment and re-review.
- Genuine SEC ShareFact producer: **NOT ESTABLISHED** (minting boundary trusts the caller).
- Genuine positive qualification path: **NOT AVAILABLE.**
- Production qualification wiring: **NOT AUTHORIZED.**
- Production readiness: **BLOCKED.**
- M5: **PROHIBITED.**

This REJECT authorizes no Phase D work and no production wiring. No code or tests were modified by Role B; nothing committed.

**Report SHA256:** `ae1a169a5e16116ee2b4a128f975ca20f836c2ff60c269d615b3bfbb0e90ede2`
