# T121 — D2 ShareFact → Evidence Observation Adapter (Implementation)

Role A. Owner-authorized D2 only. Pure, self-contained adapter; no production wiring.
Rule: **宁可少一只 SOLVED，也不能多一只错误的 SOLVED.**

## Baseline / integrity

- Branch `agent/t18-a03-m5-phase1a-fix2`; HEAD `fd99f4f` (unchanged). T120 docs present.
- Protected hashes verified before/after (unchanged): bridge `06bf8b71`,
  `share_count_evidence` `b69e123e`, T115 test `3b4047ad`, producer `cc834614`,
  composer `4d6d5919`, extractor `eb474a27`, engine `ed19a68a`, T66 `c20f994c`,
  context `b1cdfa67`, telegram `e4403721`.

## Files changed

- `analysis/share_evidence_adapter.py` — **new** (`d95c0d8f`).
- `tests/test_t121_d2_share_evidence_adapter.py` — **new** (`da50fc7b`).
- No other source/test modified. No CHANGELOG change. No production wiring.

## Adapter contract

`share_evidence_to_observation(evidence, fact, *, target_ticker=None, target_share_class=None)
-> ShareObservationResult(ok, observation, input_name="shares_outstanding", basis, scope, reasons)`

- **Input:** a genuine `ShareCountEvidence` (output of `build_share_count_evidence`) plus
  its underlying D1-bridged `ShareFact` (carries `BridgedShareFactProvenance`).
- **Output:** a faithful `data.filing_facts.FilingFactObservation` (the M2 observation for
  `facts["shares_outstanding"]`) preserving value, concept, unit, CIK, accession, period,
  dimensions and availability — or a refusal with a machine-readable reason code.

## Trust checks (fail-closed, in order)

1. Real `ShareCountEvidence` type (`EVIDENCE_TYPE_INVALID`).
2. `evidence.qualified is True` (`EVIDENCE_NOT_QUALIFIED`).
3. Required fields present — basis/scope/value/unit/concept/cik/accession/period_end/
   availability (`EVIDENCE_FIELD_MISSING:*`).
4. Provenance present (`PROVENANCE_MISSING`) and of the D1 bridged type
   (`PROVENANCE_NOT_D1_BRIDGED`).
5. **Read-side re-verification** via `analysis.share_count_evidence._trusted_provenance`
   (`PROVENANCE_UNTRUSTED`) — re-runs the full Phase C chain against the live fact.
6. Evidence↔fact consistency — value/concept/accession/period_end/unit
   (`EVIDENCE_FACT_MISMATCH`); detects fact/evidence substitution.
7. `SecProvenance.issues()` empty (`PROVENANCE_INVALID:*`); value finite > 0
   (`VALUE_INVALID`); availability parseable (`AVAILABILITY_UNPARSEABLE`) and tz-aware
   (`AVAILABILITY_NOT_TZ_AWARE`).

The adapter never mints provenance, never fabricates a concept mapping, never infers a
share count, and never calls `qualify_fact`/`qualify_valuation_inputs`.

## Provenance verification path

`_trusted_provenance(fact, basis, scope, cik, availability, target_ticker, target_share_class)`
→ `BridgedShareFactProvenance.verify(...)` re-runs the full Phase C chain (both Phase C
digests recomputed against the live fact) and re-derives the T93 fact digest bound to the
declared basis/scope/target. `SecProvenance` is built from the fact + genuine
`phase_c.payload_sha256` / `phase_c.instance_url`; the accession is normalized to the SEC
dashed form.

## Metric / share-basis mapping

No `CanonicalMetric` change is required: the qualification observation
(`FilingFactObservation`) is **concept-level** (it carries `SecProvenance.concept` +
`unit`, consumed by `qualify_fact`), not `CanonicalMetric`-level. Share-metric identity is
preserved via the fact's `concept` + `caliber` + `scope`; the requested `ShareBasis`
(`point_in_time_outstanding` / `weighted_avg_basic` / `weighted_avg_diluted`) is validated
by `build_share_count_evidence` (`_BASIS_TO_CALIBER`) and re-verified by
`_trusted_provenance`, so a period-end fact can never satisfy a weighted basis (and vice
versa). The observation keeps `concept` (`dei:EntityCommonStockSharesOutstanding`) and
`unit` (`shares`) unchanged.

## Tests (20)

- Positive (4): genuine qualified evidence → observation; exact value; concept/unit/CIK/
  dashed-accession/period/source-sha/dimensions/basis/scope preserved; period-end basis
  supported.
- Negative (13): unqualified; non-evidence; missing provenance; unknown provenance type;
  substituted accession; invalid CIK; invalid dimensions; invalid unit; invalid
  metric/caliber; invalid PIT availability; unsupported basis; weighted-vs-period-end
  distinct; no default share count.
- No-qualification (1): `qualify_valuation_inputs` never yields `QUALIFIED` for
  `shares_outstanding` from the observation alone (no M3 mapping, no revenue/FCF).
- Mutation (2): neutering `_trusted_provenance` lets a **tampered `fact_digest`** pass
  (baseline rejects it) — proving the read-side gate is necessary; altering the basis is
  caught.

## Verification results

- D2 tests: **20 passed**.
- D1 + Phase C + T93 + T66 (`test_t115/t108/t110/t112/t106/t93/t95/t97/t64`): **212 passed**.
- Qualification regression (`t23/t25/t27/t29/t37/t39/t41/t70/t78`): **214 passed**.
- Full suite (partitioned): top-level **3539 / 21**, stress **183 / 1** (165 + 18),
  audit **1673 / 3** → **5395 passed / 25 skipped / 0 failed** (baseline 5375 + 20 D2).
- Ruff `E4,E7,E9,F` on changed files: **All checks passed.**

## D4 forward constraint

`build_qualification_context` must pass `target_share_basis` **explicitly** (not rely on
the `"ttm"` default). D2 preserves the evidence-derived basis; it does not interpret the
builder default as an authorized share-basis decision.

## Remaining limitations

- **M2 availability policy vs share availability:** the share evidence's availability
  (next UTC day 00:00) is earlier than the financial `FilingFactObservation` conservative
  floor (04:00). D2 preserves the share availability faithfully and does **not** enforce
  the financial policy (a D4 reconciliation concern). `qualify_fact` will therefore still
  see an availability-policy issue until D4 reconciles it — no false-trust path is created.
- **No M3 `MappingDecision` for shares** (no genuine share concept mapping exists yet), so
  a share observation alone cannot qualify. D4 must obtain/produce the M3 mapping.
- No production wiring (by design); financial Evidence production wiring still ABSENT.

## Status

- D1: FINAL ACCEPTED.
- **D2: IMPLEMENTED.**
- D2 independent review: PENDING.
- D3–D6: NOT AUTHORIZED.
- Financial Evidence production wiring: ABSENT (unchanged).
- Qualification Builder / Router / Telegram / Dashboard wiring: NOT AUTHORIZED.
- Production SOLVED: NOT AUTHORIZED. M5: PROHIBITED. Production readiness: BLOCKED.
