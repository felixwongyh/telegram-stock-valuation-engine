# T210 — Narrow Production Integration of Tier-1 SEC Submissions Binding

**Verdict: FIXED.** The real pilot now explicitly enables Tier-1 Submissions binding; the binder runs on the complete
cutoff-filtered observation set via the same controlled SEC client that fetched Company Facts; any failure refuses the
whole bundle (no BOUND, no provenance). Tier-1 only; production signer remains unavailable; no QUALIFIED/SOLVED.

Baseline: branch `agent/t18-a03-m5-phase1a-fix2`, HEAD `f3ee89d99a20f62fd8d04642285d96608cf19ebb` (parent `3942cb2…`).

---

## Exact production call path after integration
`run_sec_evidence_pilot` (real default) → `ingest_sec_evidence(data, cutoff, ticker, cik_resolver, verify_submissions=True)`
with `client=None` (builds the real `SecEdgarClient`) → `fetch_companyfacts` → `extract_facts` → cutoff gate →
**`bind_observations(client, target_cik, observations_for_composition)`** → M3 composition → annual reconciliation →
`EVIDENCE_READY_UNQUALIFIED` (or a refusal). The binder uses the **same** client (`fetch_submissions` + `fetch_raw` for
shards) — never a second client.

## Exact observation set passed to the binder
`observations_for_composition` — the complete `extract_facts` output after the T59 availability-cutoff filter. This is
exactly the set that can flow into M3 composition, annual history, balance-sheet context facts and the bridge. Not a
"latest summary" subset.

## Submissions and shard fetch behavior
- Binder fetches `https://data.sec.gov/submissions/CIK{cik}.json` for the exact target CIK.
- An observation whose accession is not in `filings.recent` resolves its own filing date to the single range-matching
  historical shard (exact SEC `name`), fetched at most once.
- Recent-only bundles perform zero historical fetches; unrelated shards are never fetched.

## Fail-closed behavior
When `verify_submissions=True`:
- If the client is not a real `SecEdgarClient` → `SOURCE_NOT_INDEPENDENT`
  (`SUBMISSIONS_VERIFICATION_REQUIRES_REAL_CLIENT`); this does not set `independent=True`.
- Submissions acquisition/parse/binding failure → `SUBMISSIONS_BINDING_FAILED` with stable reasons
  (`SUBMISSIONS_FETCH_FAILED:*`, `SUBMISSIONS_RECENT_MISSING`, `SUBMISSIONS_RECENT_MALFORMED`, `SUBMISSIONS_CIK_MISMATCH`,
  `FORM_MISMATCH`/`FILING_DATE_MISMATCH`/`REPORT_DATE_MISMATCH`, `AMBIGUOUS_ACCESSION`, `ACCESSION_NOT_IN_SUBMISSIONS`,
  `SHARD_RANGE_*`, `SUBMISSIONS_SHARD_*`). No `_EvidenceProvenance`; no `EVIDENCE_READY_UNQUALIFIED`; no secrets/headers/
  bodies in reasons.
- `SecIngestionResult.submissions_binding` is attached for every attempted binding (including failure results).

## Successful binding
- The exact `BindingResult` is attached; each `ObservationBinding` carries the Submissions `source_id`/`sha256`.
- Company Facts `source_id`/`payload_sha256` are preserved and remain distinct from Submissions provenance; original
  `FilingFactObservation`s are not mutated; financial values/periods/units/signs/share bases/mappings are untouched.
- Ingestion continues through the existing reconciliation/composition logic. The binding is Tier-1 metadata association
  only (not original-filing-document verification).

## T64 isolation
T64 and all direct `ingest_sec_evidence` callers omit `verify_submissions` (default `False`) → the binder never runs and
behavior is unchanged. T169 (the real pilot test) was amended to serve a Submissions endpoint (routing fake) because the
real pilot now verifies; the amendment strengthens the fixture (real verified path) without weakening any gate.

## Signer status / QUALIFIED boundary
`production_signer_status()` remains `UNAVAILABLE_NO_KEY`; `SecIngestionResult.qualified` is always `False`; Tier-1 BOUND
never becomes qualification authority; `build_qualification_context` cannot produce QUALIFIED/SOLVED from this path.

## Tests and lint
- New `tests/test_t210_submissions_production_wiring.py`: **20 passed** (A success, B historical shard fetch-once,
  C submissions failure, D companyfacts failure w/o submissions fetch, E metadata mismatches, F recent payload failures,
  G whole-bundle shard failure, H fake-client isolation, I pilot wiring, J no qualification).
- Focused set (T202–T205, T64, T183/T185/T188/T191/T193/T195/T196/T197, T47/T59/T61/T169/T171, T210): **397 passed**.
- Full suite: top-level **4194 / 21**, stress **183 / 1**, audit **1673 / 3** → **6050 passed / 25 skipped, 0 failed**.
- Ruff `E4,E7,E9,F` on changed Python files: **All checks passed**.

## Remaining bounded limitations
- Tier-1 only: filing-metadata association; no filing-document/XBRL fact verification, no SEC-origin authentication.
- Uniqueness bounded to `recent` + every relevant shard loaded for the bundle.
- Production signer not provisioned; no QUALIFIED/SOLVED path; production ingestion wiring is limited to the annual
  SEC pilot path (not the full M5 pipeline).
