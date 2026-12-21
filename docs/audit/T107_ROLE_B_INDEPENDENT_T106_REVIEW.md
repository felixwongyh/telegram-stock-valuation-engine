# T107 — Role B Independent Review: T106 (Phase B Share Observation Composer)

**Role:** Independent Reviewer (Role B). Read-only. No production/test changes.
**Governing rule:** 宁可少一只 SOLVED，也不能多一只错误的 SOLVED.

---

## 1. Verdict

**ACCEPT.**

No material defect in identity binding, share semantics, dimensions, PIT availability, conflict handling, or the qualification boundary. The fail-closed boundary is intact; composition never qualifies. No production wiring, no provenance minting. One **non-material documentation note** on the T106 test-count arithmetic (reconciled below; the final total is correct).

---

## 2. Repository integrity

- Branch `agent/t18-a03-m5-phase1a-fix2`; **HEAD `fd99f4f`** before and after (matches expected).
- T106 hashes **match**: `analysis/share_observation_composer.py` `edc838ae…`; `tests/test_t106_share_observation_composer.py` `3f3a78a5…`.
- Baseline intact: `data/filing_share_extractor.py` `06fe77bf…`, `data/share_count_engine.py` `ed19a68a…`, `analysis/share_count_evidence.py` `994cd1e6…`, `analysis/sec_concept_mapping_composer.py` `cfb4784e…`, `analysis/sec_evidence_ingestion.py` `c20f994c…`.
- T106 files are new/untracked; T106 docs present. No unexpected prod/test changes; no commit/push/merge/PR/deploy; audit left the tree unchanged (hashes re-verified after testing).

---

## 3. Findings by audit area

### A. Fact-to-filing identity binding — PASS
`analysis/share_observation_composer.py::_compose_one` reads `fact.identity` **directly** (L178); it does not reconstruct identity from `as_dict`/`_raw_bytes`/`_identities`/list order. Rejections: `MISSING_IDENTITY` (L180), `INVALID_IDENTITY` (L183), `INVALID_CIK` (L187), `CIK_MISMATCH` vs `target_cik` (L189), `MISSING_ACCESSION`/`ACCESSION_MISMATCH` (dash-normalized via `_strip_dashes`, L194-196), `MISSING_FORM`/`FORM_MISMATCH` (L201-204), `MISSING_PERIOD`/`PERIOD_MISMATCH` (L207-212), `INVALID_PAYLOAD_DIGEST` (64-hex, L215), `INVALID_INSTANCE_URL` (`_url_identifies` → https + SEC host + cik/accession path, L217). The identity is the **structurally attached authenticated `FilingInstanceIdentity`** from T100/T102 (frozen; `payload_sha256` over the exact fetched bytes), so the checks bind to the filing bytes, not merely a string format. A fact whose identity belongs to another filing fails CIK/accession/form/period/url match.

### B. Share metric and caliber — PASS
`_CONCEPT_SHARE_METRIC` (L58-63) maps distinctly: `EntityCommonStockSharesOutstanding`/`CommonStockSharesOutstanding`/`CommonStockSharesIssued` → `SHARES_OUTSTANDING_PERIOD_END` (instant); `WeightedAverageNumberOfSharesOutstandingBasic` → `WEIGHTED_AVG_SHARES_BASIC` (duration); `WeightedAverageNumberOfDilutedSharesOutstanding` → `WEIGHTED_AVG_SHARES_DILUTED` (duration). The `expected_period_type` gate rejects a weighted-average presented as instant (`CALIBER_PERIOD_MISMATCH`, L228) and vice versa. Unsupported concepts (treasury/preferred/unknown) → `UNSUPPORTED_CONCEPT` (no fallback). Units must be raw shares (`UNIT_INCOMPATIBLE`); values must be finite, non-bool, `> 0` (`INVALID_VALUE`, L236-238). Basic vs diluted remain separate enum values. Probe: weighted-avg-as-instant rejected.

### C. Dimensions / issuer-wide vs class — PASS
Reuses the T93/T95/T97 gate: `parse_dimensions(canonical_dimensions(fact.dimensions))` (L243). `MISSING_DIMENSIONS` (L245), `UNTRUSTED_DIMENSIONS` for LEGACY_OPAQUE/INVALID (L247). `EMPTY_STRUCTURED` → `ISSUER_WIDE` (no class) (L250). `STRUCTURED` requires `has_class_dimension` else `NON_CLASS_DIMENSION` (L255) → `CLASS_SPECIFIC` with `target_share_class` + `dims`. Class-specific facts are never summed into issuer-wide (the composer emits per-observation scope; no aggregation). No fabricated/lossy representation can pass the trust gate (canonical_dimensions normalizes + parse_dimensions validates).

### D. Point-in-time availability / cutoff — PASS
`_norm_cutoff` requires a tz-aware datetime; naive/missing → every fact `CUTOFF_INVALID` (L329-337). `availability_for(filed)` is the existing conservative policy (end-of-filing-day US Eastern; never backdated; explicit non-UTC/naive timestamps refused). `avail.astimezone(utc) > cutoff_utc` → `NOT_AVAILABLE_AT_CUTOFF` (L266). Missing/malformed filing date → `MISSING_AVAILABILITY`/`INVALID_AVAILABILITY`. Probe: naive cutoff → `CUTOFF_INVALID`.

### E. Output integrity / qualification boundary — PASS
`ComposedShareObservation.qualified: bool = False` (default) and `compose_share_observations` returns `ShareCompositionResult(..., qualified=False)` (explicit). The composer imports/calls **none** of `_mint`/`_trusted_provenance`/`ShareFactProvenance`/`_EvidenceProvenance`/`_composition_digest`/`build_share_count_evidence` (only docstrings reference them). `FilingInstanceIdentity` is carried as source fields, **not** treated as provenance. Probe: `qualified: False` on the result. A caller cannot upgrade via fields (the dataclass is emitted only here; `qualified` is not caller-settable through the public function).

### F. Conflict handling / determinism — PASS (bounded note)
`_resolve_conflicts` groups by `(metric, scope, target_share_class, dimensions, period_end)`; `distinct = {round(value,6)}`; `len(distinct) > 1` → `CONFLICTING_VALUES` reject (fail closed, not resolved by order). Equal-value duplicates dedupe to `same[0]`. **Bounded note (non-material):** when two same-value observations come from different accessions, the retained observation is the first (`same[0]`); since the value is identical this is a dedupe, not a conflicting-value accept, but the retained identity is the first-seen one. Acceptable for composition-only; Phase C must treat the identity as the retained filing's.

---

## 4. Tests and mutations independently verified

- T106 test file: **29 `def test_`**, focused run **29 passed**. Test names cover: genuine positive (valid identity), missing identity, wrong/target CIK, accession/form/period mismatch, invalid digest, URL host/path mismatch, companyfacts substitution, missing/legacy/malformed/structured dimensions, class-specific vs issuer-wide, basic vs diluted, weighted-avg vs period-end, before/at/after cutoff, naive/missing cutoff, conflicting values + permutation, non-finite/non-positive values, unconditional `qualified=False`.
- **Mutations:** T106 reports 9/9. I did **not** independently replay all 9; I verified the invariants by source inspection (A-F) and the focused 29 passed. The mutation claims are consistent with the code paths but are **not** independently re-executed here.

---

## 5. Test-count reconciliation

Independently measured partitions (this audit):
- `tests/test_[a-m]*.py`: **772** passed / 19 skipped
- `tests/test_[n-z]*.py`: **2667** passed / 2 skipped → top-level = **3439** / 21 skipped
- `tests/stress/`: **183** passed / 1 skipped
- `tests/audit/`: **1673** passed / 3 skipped
- **Total: 3439 + 183 + 1673 = 5295 passed / 25 skipped / 0 failed.**

The T106 report's "165 + 18" is the stress partition (183 total); its intermediate `3439 + 165 + 1673 = 5277` omitted the 18 stress tests, but the final `5295 / 25` is **correct**. The "18" are stress-partition tests already included in the 183 — not an extra unexecuted group. Baseline reconciliation: T105 = 5266; + 29 new T106 tests = **5295** ✓.

---

## 6. Production-wiring audit — absent

`grep` for `compose_share_observations` across `data/ models/ reporting/ telegram_bot/ benchmark/ analysis/` (non-test) returns **only** the composer definition; **no production caller**. No change to Telegram flow, qualification builder, SEC ingestion path, share evidence qualification, or M5. Production `ShareFact.provenance` default remains `None` (`share_count_engine.py:199`). T106 introduced no minting and no qualification wiring.

---

## 7. Required amendments

None material. Optional (non-blocking) for a later Role A pass:
- **N-1 (documentation):** when re-deduping equal-value observations from different accessions, either retain a deterministic (sorted) representative or record that the first-seen accession is kept; harmless for composition-only but worth noting before Phase C.
- **N-2 (documentation):** correct the T106 report's intermediate arithmetic (165 → 183 stress) so the partition sum is self-consistent (final total is already correct).

---

## 8. Authorization status

- Phase B implementation: **independently ACCEPTED** (composition-only).
- Genuine SEC ShareFact producer: **NOT AVAILABLE.**
- Genuine positive qualification path: **NOT AVAILABLE.**
- ShareFact provenance: **NOT MINTED.**
- Live qualification wiring: **NOT AUTHORIZED.**
- Production readiness: **BLOCKED.**
- M5: **PROHIBITED.**

This ACCEPT covers composition only; it does **not** authorize Phase C, provenance minting, production wiring, or SOLVED qualification.

No production code or tests were modified by Role B; nothing committed.

**Report SHA256:** `ecc2600b3da4852038426ccc512703aa40f2a6e5a184435e432ec0dbfa4825df`
