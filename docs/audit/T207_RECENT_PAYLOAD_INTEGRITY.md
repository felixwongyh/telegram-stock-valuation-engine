# T207 — Fail-Closed on Missing SEC Submissions Recent Data + T206 Test Amendments

**Verdict: FIXED.** `filings.recent` is now mandatory and structurally validated; a missing/malformed recent block
refuses the whole bundle (no BOUND). The four T206 test amendments are implemented. Tier-1 only; no production wiring,
no qualification/signer change.

Baseline: branch `agent/t18-a03-m5-phase1a-fix2`, HEAD `3942cb2b78b2a2398edf4da5f26047520881dbe0` (parent `69738b3…`).

---

## Source behavior (`analysis/submissions_accession_binder.py`)
The T206-identified gap was `_parallel_records(filings.get("recent") or {})`: a missing `filings.recent` key silently
became an empty recent set, so a historical-shard match could become BOUND without the recent portion ever being
checked for duplicate accessions. Closed:

- **Missing key** → `SUBMISSIONS_RECENT_MISSING` (refuse). The shard is not even fetched to manufacture a BOUND.
- **Present but not a dict** → `SUBMISSIONS_RECENT_MALFORMED` (refuse).
- **Present dict, missing required parallel arrays / non-list arrays / inconsistent lengths** → `SUBMISSIONS_RECENT_MALFORMED`
  (refuse). `_parallel_records(..., require_keys=True)` requires all five array keys present and lists.
- **Valid, explicitly empty recent** (`{"accessionNumber": [], "form": [], "filingDate": [], "reportDate": [],
  "primaryDocument": []}`) → accepted (empty recent set, not an error), preserving the parser contract and allowing a
  legitimate historical-shard lookup.
- On any such failure: the whole bundle is REFUSED; no observation BOUND; no `source_id`/`sha256`/provenance fabricated.

The shard path keeps the lenient parser (`require_keys=False`), so the T202 empty-shard-shape contract
(`ACCESSION_NOT_IN_SUBMISSIONS`) is unchanged. Historical fetching is not broadened; exact CIK/accession/form/
filingDate/reportDate and whole-bundle refusal are unchanged; T205 order independence and fetch-once behavior are
preserved.

## T206 test amendments
- **A. Per-observation permutation equality** (`tests/test_t204_order_independent_binding.py`):
  `test_complete_status_map_identical_across_permutations` runs all 6 permutations of a mixed bundle (A in recent, B/C
  in shard S which also duplicates A) and asserts the **complete** `{accession: status}` map is identical across
  permutations (A REFUSED, B/C BOUND), identical reasons, `AMBIGUOUS_ACCESSION`, no false BOUND.
- **B. No fabricated source metadata on refusal** (`tests/test_t203_binder_integrity.py`): CIK-mismatch, form-mismatch,
  and whole-bundle shard-failure refusals all assert every refused binding has `submissions_source_id is None` and
  `submissions_sha256 is None`.
- **C. Unparseable historical shard JSON** (T203): a shard whose `.json()` raises → `SUBMISSIONS_SHARD_UNPARSABLE`;
  whole bundle refused (both orders), no BOUND, even though another observation (A) matches recent.
- **D. Missing recent key** (T203): missing `recent` → `SUBMISSIONS_RECENT_MISSING`, no BOUND, shard not fetched;
  malformed recent (missing arrays / wrong type) → `SUBMISSIONS_RECENT_MALFORMED`; explicitly empty-but-valid recent
  with a historical match → accepted (BOUND).

## Adversarial review
- Missing recent + exact historical match → `SUBMISSIONS_RECENT_MISSING`, no BOUND, shard not fetched.
- Malformed recent arrays + recent-looking accession → `SUBMISSIONS_RECENT_MALFORMED`, no BOUND.
- Valid empty recent + valid historical shard → accepted (BOUND), as intended.
- One recent observation + another requiring a shard that returns invalid JSON → `SUBMISSIONS_SHARD_UNPARSABLE`, whole
  bundle refused, recent observation not BOUND.
- Every permutation of a mixed bundle → identical complete status map (A test).
- Refusal paths retain no source metadata (B test).
- Repeated calls / instance reuse: `_load` caches the validated result; a prior `_load_error` keeps refusing; a prior
  success reuses the validated records. No bypass of the new validation.

## Tests and lint
- T202 (18) + T203 (36, +8) + T204 (14, +1) + T205 (12) = **80 passed**.
- Focused T183/T185/T188/T191/T193/T195/T196/T197/T47/T59/T64/T169 = **251 passed**.
- Full suite: top-level **4174 / 21**, stress **183 / 1**, audit **1673 / 3** → **6030 passed / 25 skipped, 0 failed**.
- Ruff `E4,E7,E9,F` on changed files: **All checks passed**.

## Remaining bounded limitations (unchanged)
- Tier 1 only (filing-metadata binding; no filing-document/XBRL verification).
- Uniqueness bounded to `recent` + every relevant shard loaded for the bundle; recent-only bundles do not fetch
  historical shards; SEC `filingFrom`/`filingTo` range metadata is trusted.
- Binder not wired into production ingestion; production signer key not provisioned; no QUALIFIED/SOLVED path.
