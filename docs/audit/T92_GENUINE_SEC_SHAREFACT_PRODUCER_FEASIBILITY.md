# T92 — Genuine SEC ShareFact Producer: Feasibility Audit (read-only)

Read-only architecture / data-lineage audit. No source or test modified; no producer
built; no wiring; no M5.

Governing rule: **宁可少一只 SOLVED，也不能多一只错误的 SOLVED.**

## 1. Repository integrity

- Branch `agent/t18-a03-m5-phase1a-fix2`; HEAD `fd99f4f` **before and after** (no commit).
- T88–T90 ShareFact binding: CLOSED. T91 review: ACCEPTED (docs present).
- No source/test changes; no cache contamination; no production wiring.

## 2. Actual SEC ingestion data lineage (inspected)

**Financial-metric path (T66, the only minting site):**
`SecEdgarClient` (`data/sec_edgar_client.py`)
→ `fetch_companyfacts(cik)` (line 497; endpoint `_COMPANYFACTS_URL =
https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json`; also `fetch_submissions`
line 479, `fetch_companyconcept` line 486) — real transport; a non-`SecEdgarClient`
is refused with `SOURCE_NOT_INDEPENDENT` (line ~433).
→ `data.filing_facts.extract_facts(payload, source_evidence_id, source_sha256, …)`
(parses the `companyfacts` shape `facts.<taxonomy>.<Concept>.units.<Unit>[{accn,fy,fp,
form,filed,start,end,val,frame}]`; **no dimensions**).
→ M2 `FilingFactObservation` (provenance `SecProvenance`, `value`, `availability`,
`availability_policy`).
→ M3 `compose_snapshot` (`analysis/sec_concept_mapping_composer.py`) →
`ComposedObservation`.
→ `_composition_digest(composition)` → `_EvidenceProvenance(...)` minted in
`analysis/sec_evidence_ingestion.ingest_sec_evidence` (line 638).

**Share path (separate, NOT wired to T66):**
`data/filing_share_extractor.py` (filing-instance XBRL; **carries dimensions**)
→ `data/share_count_engine.py::_enrich_from_filing_xbrl` (line 602) builds `ShareFact`
(line 663).
→ `data/providers.py:3017` uses `share_count_engine` in production data retrieval.

**Key fact:** the only `_EvidenceProvenance` minting site is `ingest_sec_evidence`,
bound to the **companyfacts** payload. The share path fetches a **different** payload
(filing-instance XBRL) and produces `ShareFact` with **`provenance=None`**. Nothing
outside `share_count_evidence.py` / `sec_evidence_ingestion.py` mints
`ShareFactProvenance` or calls `ingest_sec_evidence` for shares.

## 3. Real share-related concepts found

`data/filing_share_extractor.py` (the genuine extractor) handles:

| Concept | Meaning |
|---|---|
| `dei:EntityCommonStockSharesOutstanding` | point-in-time outstanding (cover page) |
| `us-gaap:CommonStockSharesOutstanding` | point-in-time outstanding |
| `us-gaap:CommonStockSharesIssued` | issued |
| `us-gaap:WeightedAverageNumberOfSharesOutstandingBasic` | weighted-avg basic (NOT outstanding) |
| `us-gaap:WeightedAverageNumberOfDilutedSharesOutstanding` | weighted-avg diluted (NOT outstanding) |
| `us-gaap:WeightedAverageNumberOfShareOutstandingBasicAndDiluted` | weighted-avg combined |

`FilingShareFact` carries `dimensions: Dict[axis→member]`, `has_class_dimension()`,
`has_equity_dimension()`, `share_class_member()`. `parse_share_facts_from_xbrl` keeps
**dimensioned and un-dimensioned** facts and never double-counts.

`data/share_count_selector.py::ShareCaliber` distinguishes
`PERIOD_END_ISSUED / WEIGHTED_AVG_BASIC / WEIGHTED_AVG_DILUTED / TTM_STATEMENT /
MARKET_IMPLIED`; `SelectionStatus` = `VERIFIED / FALLBACK / …`. `MarketData` keeps
`sec_weighted_avg_basic` / `sec_weighted_avg_diluted` separate from `shares_outstanding`.

**Conclusion:** genuine SEC share extraction + caliber separation **already exist**.
Weighted-average is not silently treated as point-in-time outstanding.

## 4. Current schema limitations (blocking T66 binding)

1. **No shares canonical metric.** `CanonicalMetric` (`analysis/metric_reconciliation.py`)
   has revenue/operating_income/pretax/net/D&A/tax/capex/NWC/debt/cash/investments/
   total_debt — **no shares**. `ALLOWED_SEC_CONCEPTS` has no share concepts.
   `MATERIAL_INPUTS` = {revenue, operating_income, D&A, income_tax, capex}.
2. **`SecProvenance` has no `dimensions`** (fields: cik, accession_number, form, filed,
   period_end, concept, unit, source_evidence_id, source_sha256, taxonomy, fiscal_year,
   fiscal_period, period_start, frame). `companyfacts` carries no dimensional facts.
3. **`ComposedObservation` cannot express a share fact** — it has metric/fact/decision/
   concept/namespace/unit/period_end/accession_number/cik/form/rule_id/priority; it
   **lacks** dimensions, caliber, scope, period_start, availability, target identity.
   This is exactly why `_composition_has_matching_share_obs` returns no match today.
4. **`ShareFact` lacks `cik`** (only `accession_number`); `dimensions` is stored as
   `str(dict)` (e.g. `"{'us-gaap:StatementClassOfStockAxis': 'ClassA'}"`) — lossy /
   order-dependent, not a canonical representation.
5. **`ShareFact.provenance` is `None`** for filing-XBRL facts (T84 field never set by
   the share path) → `build_share_count_evidence` returns `UNTRUSTED_PROVENANCE`.
6. **Different payloads.** `_EvidenceProvenance.payload_sha256` covers the
   `companyfacts` payload; shares come from the filing-instance XBRL payload.

## 5. Field-by-field availability matrix (ShareFact required fields)

| Field | Existing source | Independently verified? | Missing / ambiguous? | Proposed solution |
|---|---|---|---|---|
| value | `FilingShareFact.value` | yes (filing XBRL) | no | bind in fact digest |
| unit | `"shares"` | yes | no | canonicalize unit |
| concept | `FilingShareFact.concept` | yes | no | keep |
| basis/caliber | `ShareCaliber` / `_CONCEPT_CALIBER` | derived | must not conflate WA vs outstanding | keep caliber; bind |
| scope | **absent on ShareFact** | no | **ambiguous** | add explicit scope (issuer-wide vs class) |
| dimensions | `FilingShareFact.dimensions` (dict) | yes (filing XBRL) | stored as `str(dict)` (lossy) | canonical axis→member dict; add to T66 |
| CIK | **absent on ShareFact** | from ingestion | **missing** | add `cik`; bind to `_EvidenceProvenance.cik` |
| accession | `ShareFact.accession_number` | yes | no | keep; bind |
| period_start | `ShareFact.period_start` | yes | absent on ComposedObservation | add to composition |
| period_end | `ShareFact.period_end` | yes | no | keep |
| availability/cutoff | `FilingFactObservation.availability` (T66) / `ShareFact.filing_date` | policy-derived | `ShareFact` has filing_date, not the availability instant | carry availability through share composition |
| target ticker | identity layer | `security_identity` | **absent on fact** | bind from verified identity, not from fact |
| target share class | dimensions member | derived | **must not infer from ticker/exchange/CIK** | bind from class dimension member only |
| composition digest | `_EvidenceProvenance.composition_digest` | T66 | shares not in it | extend composition to include share facts |
| accepted mapping decision | `ComposedObservation.decision.fingerprint()` | T66 | shares not mapped | add share mapping decision |

Never fill a missing source field from caller ShareFact data; never infer share class
from ticker/exchange/CIK; never default dimensions/basis/scope/availability.

## 6. T66 provenance compatibility

`_EvidenceProvenance` binds (verified in `verify`): private `marker`, `status`,
`independent`, `composition_digest == _composition_digest(composition)`, and
`(cik, accession, payload_sha256)`. `_composition_digest` hashes, per accepted
observation: metric, concept, unit, period_end, accession, cik, `fact.value`,
`fact.provenance.as_dict()` (incl. `source_sha256`), and `decision.fingerprint()`.

A future producer **can** bind a ShareFact to: genuine ingestion (`payload_sha256`),
issuer CIK, accession, original payload hash (`source_sha256`, inside the composition
digest), accepted mapping decision (`decision.fingerprint()`), composition digest, and
the complete ShareFact field digest (`_fact_digest`, already implemented T86/T88).

**Requirement:** the share facts must be part of the **same composition** whose digest
`_EvidenceProvenance` authenticates, and the producer must run **inside** the ingestion
boundary (where `_EvidenceProvenance` is minted). A caller-supplied observation/fact
cannot mint provenance (the T88 `_mint_share_fact_provenance` refuses without a genuine
upstream; T66 `verify_production_provenance` is a separate mandatory check).

**Constraint:** `_EvidenceProvenance` binds a single `payload_sha256` (companyfacts),
but shares come from the filing-instance XBRL payload. Therefore the producer must
either (a) fetch both payloads inside one ingestion and set `payload_sha256` to a
composite hash while `_composition_digest` covers each fact's `source_sha256`, or (b)
fetch shares from the same payload — **without** creating a new signer/authority and
**without** modifying `_EvidenceProvenance`'s class/marker. Option (a) is the feasible
path; option (b) is preferred if a single-payload share concept is available.

## 7. Proposed producer architecture (future implementation)

Layers must stay separate (they must not collapse into one caller-controlled builder):

1. **Data extraction** — `data/filing_share_extractor.py` (exists): filing-instance
   XBRL → `FilingShareFact` (value, unit, concept, dimensions, period_start/end,
   filing_date, accession, form). Add `cik` (from submissions/filing metadata).
2. **Semantic classification** — `share_count_selector.ShareCaliber` (exists):
   distinguish outstanding vs weighted-avg basic/diluted vs issued; **never** conflate.
   Add explicit `scope` (issuer-wide vs class) derived from dimensions.
3. **Source authentication** — `ingest_sec_evidence` (exists): fetch + extract +
   compose, mint `_EvidenceProvenance`. **Extend** the composition to carry share
   facts (a shares `CanonicalMetric` or a share-specific observation) **with
   dimensions**, and set `payload_sha256` to cover the share payload.
4. **ShareFact construction** — build `ShareFact` from the composed share observation
   (add `cik`; canonicalize `dimensions` to a sorted axis→member map).
5. **Provenance minting** — inside the ingestion boundary, mint `ShareFactProvenance`
   via the private `_mint_share_fact_provenance(fact, …, upstream=result)`; attach to
   the frozen `ShareFact` at construction. No caller-controlled minting.
6. **Final qualification** — `build_share_count_evidence` (exists) + the T88 matcher
   (exists): `_composition_has_matching_share_obs` must find exactly one accepted
   observation matching every dimension (now expressible because the composition
   carries dimensions/caliber/scope/period_start/availability/target).

**Fail-closed conditions (all → no qualified ShareFact, never SOLVED):**
- share concept/metric unsupported, or extraction unavailable;
- dimensions missing while the concept is class-specific (scope ambiguous);
- weighted-average vs outstanding ambiguity for the requested caliber;
- CIK/accession/period/unit mismatch; amended vs original filing ambiguity;
- availability/cutoff missing or look-ahead;
- duplicate/ambiguous candidate observations;
- any T66/`ShareFactProvenance` verification failure.

## 8. Adversarial test plan (future)

weighted-average presented as outstanding; multiple share classes; missing dimensions;
missing accession; CIK mismatch; amended filing; unavailable filing date; period
mismatch; unsupported unit; conflicting SEC facts; duplicate observations;
caller-created ShareFact; modified fact after provenance creation; substituted
composition; substituted mapping decision; fabricated upstream provenance; stale
cached evidence; wrong ticker/issuer identity. Ambiguous → rejection/UNQUALIFIED.

## 9. Expected files for a future implementation task (not done here)

- `analysis/metric_reconciliation.py` (add shares canonical metric + allowed concepts)
- `data/filing_facts.py` (`SecProvenance.dimensions`; share extraction)
- `analysis/sec_concept_mapping_composer.py` (`ComposedObservation` share fields:
  dimensions/caliber/scope/period_start/availability/target)
- `analysis/sec_evidence_ingestion.py` (compose shares; `payload_sha256` covering the
  share payload — **no** `_EvidenceProvenance` class change)
- `data/filing_share_extractor.py` (add `cik`; canonical dimensions)
- `data/share_count_engine.py` (canonical dimensions; set `provenance` only via mint)
- `data/share_count_selector.py` (explicit scope)
- tests: extraction / selection / T66 binding / fact binding / adversarial / mutation.

## 10. Unresolved questions

- Can shares be sourced from the **companyfacts** payload (single `payload_sha256`), or
  must the ingestion fetch the filing-instance XBRL too (composite payload hash)?
- Does `companyfacts` expose any share concept at all (point-in-time outstanding), and
  with what fidelity, vs the filing-instance XBRL?
- How to represent issuer-wide vs class-specific scope canonically (new field vs derived
  from dimensions)?
- Amended/restated filing selection rule (latest accession by filing date, with
  supersession detection)?

## 11. Production-readiness assessment

The **hard part exists** (genuine filing-instance XBRL share extraction with dimensions
+ caliber separation + `ShareFact` construction in production). What is **missing** is
the **T66 binding**: shares are not in the authenticated composition, `SecProvenance`/
`ComposedObservation` cannot carry dimensions, `ShareFact` lacks `cik`, and nothing
mints `ShareFactProvenance` for a real share fact. This is a **bounded, feasible**
extension — but it is **not implemented**, so:

- T88–T90 ShareFact binding: **CLOSED**
- T91 independent review: **ACCEPTED**
- T66 provenance boundary: **INTACT**
- Genuine SEC ShareFact producer: **NOT AVAILABLE**
- Positive genuine SEC ShareFact path: **NOT AVAILABLE**
- Production SEC integration: **NOT AUTHORIZED**
- Live qualification wiring: **NOT AUTHORIZED**
- Production readiness: **BLOCKED**
- M5: **PROHIBITED**
