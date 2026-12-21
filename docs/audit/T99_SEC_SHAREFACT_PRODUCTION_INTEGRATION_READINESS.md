# T99 — Read-Only SEC ShareFact Production Integration Readiness Audit

**Role:** Role B — read-only architecture/readiness audit. No source/test changes.
**Governing rule:** 宁可少一只 SOLVED，也不能多一只错误的 SOLVED.

---

## 1. Repository integrity

- Branch `agent/t18-a03-m5-phase1a-fix2`; **HEAD `fd99f4f`** (matches expected).
- **T88–T90 binding intact**: `analysis/share_count_evidence.py` `994cd1e6…`.
- **T93 bridge intact**: `analysis/sec_evidence_ingestion.py` `c20f994c…`; `data/share_count_engine.py` `ed19a68a…`.
- **T95/T97 dimensions trust intact**: `ed19a68a…` (canonical_dimensions/parse_dimensions) + `_dimensions_trust_ok` = `is_trusted` (T97).
- **T98 review report present** (`docs/audit/T98_ROLE_B_INDEPENDENT_T95_T97_REVIEW.md`, 7930 bytes), unchanged.
- No unexpected modifications; no commit/push/merge/PR/deploy; no cache contamination.

## 2. Current real SEC share-data call path (production)

```
providers.py (L3017-3026)
  ShareCountEngine().fetch(ticker)
    → _enrich_from_filing_xbrl()                [data/share_count_engine.py:702]
      → FilingShareExtractor().extract(ticker, max_filings=3)   [data/filing_share_extractor.py]
          → _fetch_json(sec.gov/submissions/CIK{cik}.json)      [httpx, r.json()]
          → _get_latest_filings(cik, ["10-K","10-Q"])           [accession/form/period from submissions]
          → _fetch_text(sec.gov/Archives/.../{instance}.xml)    [httpx, **r.text**, NO sha256]
          → parse XBRL → FilingShareFact(accession, instance_filename, dimensions, caliber)
      → ShareFact(dimensions=canonical_dimensions(ff.dimensions), source="filing_xbrl", **provenance=None**)
    → ShareCountData → mkt.sec_share_count (+ sec_period_end_shares / sec_weighted_avg_diluted / sec_weighted_avg_basic)
share_count_selector.select_share_count(sec_share_count)   [models/multiples.py, models/bank.py]
```

- `ShareCountEngine` **is** in production (`providers.py`); the extractor (`FilingShareExtractor`) and selector (`share_count_selector`) **are** in production.
- The production `ShareFact` carries **`provenance=None`** (no `ShareFactProvenance`).

## 3. Existing vs missing components

| Component | Status |
|---|---|
| `ShareCountEngine` + `FilingShareExtractor` (direct httpx `_fetch_text`/`r.text`) | **Production** |
| `share_count_selector` → `models/multiples.py` / `models/bank.py` | **Production** |
| `canonical_dimensions` / `parse_dimensions` (T95) + `_dimensions_trust_ok` (T97) | **Production** (share_count_engine / share_count_evidence) |
| `fetch_raw` (T93; raw bytes + `sha256(body)`) | **Present, NOT wired** (only `sec_edgar_client.py`) |
| `ingest_sec_evidence` (T66 composition) | **Present, NO production consumer** |
| `compose_share_observations` | **ABSENT** |
| `ShareFactProvenance` / `_mint_share_fact_provenance` | **Present in `share_count_evidence.py`, NO production consumer** |
| `build_share_count_evidence` (T88–T98 qualification gate) | **Present, NO production consumer** |
| Genuine SEC `ShareFact` with `ShareFactProvenance` | **NOT AVAILABLE** (production fact has `provenance=None`) |

## 4. SEC source-authentication analysis

- Origin: HTTPS GET of `www.sec.gov` (`_SEC_SUBMISSIONS`, `_SEC_FILING_INDEX`, `_SEC_ARCHIVE_FILE`). SEC origin is established only by the TLS fetch of the official host.
- **Raw bytes NOT preserved**: `_fetch_text` returns `r.text` (decoded string); **no `sha256` computed** over the instance bytes. The T93 `fetch_raw` (which returns `resp.content` + `sha256(body)`) is **not used**.
- CIK/accession/form/period come from the **submissions JSON**, not bound to the instance-document bytes.
- **Gap:** there is no binding between the submissions-declared (cik, accession, filing period) and the exact instance bytes actually parsed; no payload hash. A digest proves byte consistency, **not** SEC origin; today even byte consistency is not recorded. A caller/network substitution of the instance body would not be detected.
- companyfacts (`/api/xbrl/companyfacts`) and filing-instance XBRL are **distinct** payloads; the extractor uses the **filing-instance** path (`Archives/.../{instance}.xml`), while `sec_edgar_client.fetch_companyfacts` is a different endpoint. They must not be conflated.

**Required independent authentication step (missing):** fetch the instance through `fetch_raw` (raw bytes + sha256), then bind the submissions-declared (cik, accession, period, form) to that exact payload; reject on mismatch. No new signer needed — reuse `fetch_raw` + the submissions index as the authority.

## 5. Exact proposed integration boundaries (smallest safe path)

1. **Fetch (Phase A)** — `data/filing_share_extractor.py::_fetch_text` → replace direct `r.text` with `data/sec_edgar_client.SecEdgarClient.fetch_raw(url)`; keep the raw bytes + `sha256`.
2. **Identity binding (Phase A)** — validate the instance belongs to the requested issuer: CIK (submissions → archive path), accession (index.json `accessionNumber`), form (10-K/10-Q), filing period; bind `(cik, accession, form, period)` to the instance `sha256`. Reject on any mismatch.
3. **Extraction (existing)** — `FilingShareExtractor.extract` → `FilingShareFact` (already parses concept/caliber/dimensions/period); preserve `dimensions` via `canonical_dimensions` (T95).
4. **Composition (Phase B, NEW)** — `compose_share_observations`: `FilingShareFact` → `ComposedObservation` (T93 fields: `period_start`, `availability`, `dimensions`, `caliber`, `scope`, `target_ticker`, `target_share_class`) with an accepted `MappingDecision` (fingerprint). Owner: `analysis/sec_concept_mapping_composer.py` (extend) or a new `analysis/share_observation_composer.py`; do **not** create a second trust pipeline.
5. **Mint (Phase C)** — inside the controlled ingestion boundary, `ShareFact(provenance=_mint_share_fact_provenance(..., upstream=ingest_result))`; `_mint` already requires `verify_production_provenance`.
6. **Verify (existing)** — `build_share_count_evidence` → `_trusted_provenance` (T88–T98) verifies the fact digest + T66 upstream + composition digest + exactly-one observation.

## 6. Financial correctness risks

- Calibers must remain distinct: period-end outstanding, shares issued, weighted-avg basic, weighted-avg diluted, TTM statement-derived, market-implied. The extractor's `_CONCEPT_CALIBER` + `has_class_dimension`/`is_dimensioned`/`share_class` already separate some; the **composition** must carry `caliber`/`scope` explicitly so they cannot be substituted.
- Point-in-time vs period-average: `caliber` + `period_start`/`period_end` + `availability` must be bound; never treat a weighted-average as a period-end count.
- Restatements/amendments: latest accepted filing wins; a superseding amended filing must invalidate prior evidence (bind accession).
- Multiple share classes / XBRL dimensions: `dimensions` (canonical) + `scope` (issuer-wide vs class-specific) bound; class-specific facts must not be summed into issuer-wide silently.
- Duplicate/conflicting facts: exactly-one matching observation required (T88–T90); ambiguity → reject.
- Unit/scale: raw `shares` only; reject `shares_millions`/scale mismatches (existing `UNIT_MISMATCH`).
- Market-implied fallback: must **never** be presented as SEC-reported; the current `mkt.sec_share_count` vs Yahoo reconciliation already separates them — the producer must keep `sec_*` distinct.

## 7. Failure-scenario test matrix (expected fail-closed)

| Scenario | Expected |
|---|---|
| Wrong CIK | reject (identity binding) |
| Wrong accession | reject |
| Payload hash mismatch | reject (`fetch_raw` sha256 ≠ bound) |
| Caller-substituted payload | reject (hash/identity) |
| Invalid/empty SEC response | reject (`fetch_raw` EMPTY_BODY / non-200) |
| Wrong filing period | reject |
| Filing unavailable at cutoff | reject (`AVAILABILITY_AFTER_CUTOFF`) |
| Amended filing supersedes | reject old accession |
| Duplicate/conflicting facts | reject (not exactly-one) |
| Wrong share-count caliber | reject (`BASIS_MISMATCH`) |
| Missing dimensions | reject (`_dimensions_trust_ok` = False, T97) |
| Legacy opaque dimensions | reject (LEGACY_OPAQUE) |
| Forged `xbrl-dims/v1:` dimensions | reject (no genuine T66 provenance) |
| Multiple share classes | require `scope`/`class_member` match |
| Issuer-wide vs class conflict | reject (`ISSUER_SCOPE_IS_CLASS`/`CLASS_MEMBER_MISMATCH`) |
| Unit/scale mismatch | reject (`UNIT_MISMATCH`) |
| Observation/provenance mismatch | reject (fact digest) |
| Fact mutation after mint | reject (re-derived digest) |
| Reused provenance other issuer/period | reject (digest/observation) |
| Caller-created composition digest | reject (`verify_production_provenance`) |
| Missing genuine SEC source auth | reject (no upstream) |

## 8. Minimal staged implementation plan

- **Phase A — authenticated filing-instance fetch + identity binding.** Files: `data/filing_share_extractor.py` (`_fetch_text` → `fetch_raw`), `data/sec_edgar_client.py` (already has `fetch_raw`). Tests: wrong CIK/accession/hash/empty/period/availability. Mutation: drop sha256 bind, drop accession bind, drop CIK bind. Risk: low (read-only fetch). Prohibited: mint, qualification wiring.
- **Phase B — trusted share observation composition.** Files: `analysis/sec_concept_mapping_composer.py` (share fields already present) + new `compose_share_observations`. Tests: caliber/scope/dimensions/period/availability/target binding; duplicate → reject. Mutation: drop a share field from the digest. Prohibited: mint.
- **Phase C — ShareFact construction + provenance minting (inside controlled ingestion).** Files: `data/share_count_engine.py` (`ShareFact.provenance`), `analysis/share_count_evidence.py` (`_mint` already exists). Tests: mint refuses fake upstream; `build_share_count_evidence` → qualified only with genuine T66. Prohibited: `/val` wiring, SOLVED change.
- **Phase D — real SEC end-to-end positive + negative tests.** The full failure matrix (§7) with a controlled live fetch, cached.
- **Phase E — independent Role B review.**

Each phase is independently reviewable; do not combine unrelated refactors. No phase may enable live qualification wiring or M5.

## 9. Unresolved questions

- Does the SEC submissions index reliably expose `periodOfReport`/`form` for the instance we parse (binding source)? Confirm for 10-K/10-Q across the universe.
- `_fetch_text` → `fetch_raw` migration: confirm `fetch_raw` accepts the archive instance URL and preserves XML bytes (it does — arbitrary bytes + sha256).
- Restatement policy: which accession is "latest accepted" when an amendment (10-K/A) exists — needs a documented rule.
- Whether `sec_share_count` (multiples/bank) should eventually be provenance-gated too, or remain a separate reconciled input.

## 10. Recommendation on Phase A

**Phase A is SAFE to authorize** — it is read-only (fetch + identity binding), introduces no `ShareFactProvenance`, no qualification wiring, and no SOLVED change. It closes the concrete source-authentication gap (raw bytes + sha256 + cik/accession/period binding). Preconditions: route the instance fetch through `fetch_raw` (not `r.text`), bind the submissions-declared identity to the payload hash, preserve `dimensions` via `canonical_dimensions`, and do **not** mint provenance or wire `build_share_count_evidence` in Phase A.

## Status (preserved)

- Genuine SEC ShareFact producer: **NOT AVAILABLE** (production `ShareFact.provenance=None`; no `ShareFactProvenance` minted; no authenticated payload hash).
- Genuine positive SEC ShareFact path: **NOT AVAILABLE.**
- Production SEC integration: **NOT AUTHORIZED.**
- Live qualification wiring: **NOT AUTHORIZED.**
- Production readiness: **BLOCKED.**
- M5: **PROHIBITED.**

No production code or tests were modified by Role B; nothing committed.

**Report SHA256:** `0628af25594eaa23bc1c73a776080b03eb9d28ea7ce2440fa12c1f19c1536055`
