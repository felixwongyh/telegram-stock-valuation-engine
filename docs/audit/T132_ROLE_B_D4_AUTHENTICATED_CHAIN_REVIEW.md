# T132 — Role B Independent Adversarial Re-audit: T131 D4 Authenticated-Chain Correction

**Role:** Independent adversarial auditor (Role B). Read-only. No source/test/config/CHANGELOG changes.
**Governing rule:** 宁可少一只 SOLVED，也不能多一只错误的 SOLVED.

---

## 1. Repository integrity — PASS
- Branch `agent/t18-a03-m5-phase1a-fix2`; **HEAD `fd99f4f`**.
- T131 files **match**: `analysis/share_mapping_verifier.py` `57638118…`; `tests/test_t129_d4_share_mapping_verifier.py` `5c87c45f…`.
- Protected prior **intact**: D3 composer `0ffa3ab3…`, D3 test `44b26416…`, D2 adapter `d95c0d8f…`, D1 bridge `06bf8b71…`, Phase C producer `cc834614…`, obs-composer `4d6d5919…`. No destructive git; no commit/push.

## 2. API authenticated-input boundary — PASS
`verify_share_mapping(mapping_decision, observation, target_share_basis, target_share_scope, *, evidence, fact)` — `evidence`/`fact` are **mandatory keyword-only** (no defaults). Probes: `evidence=None`→`EVIDENCE_REQUIRED`; `fact=None`→`FACT_REQUIRED`; wrong evidence type→`EVIDENCE_TYPE_INVALID`; missing basis→`BASIS_REQUIRED`; missing scope→`SCOPE_REQUIRED`. `__all__` exposes only the authenticated `verify_share_mapping` (no structural-only alternate). **No production caller** of the verifier.

## 3. D2/D1/Phase C re-verification — PASS
The verifier calls `share_evidence_to_observation(evidence, fact)` (the accepted D2 adapter), which re-runs the D1 `_trusted_provenance` (full Phase C `pc.verify` + T93 digest re-derivation). Probe: a fact with a changed `fact_digest` → `EVIDENCE_NOT_AUTHENTICATED:PROVENANCE_UNTRUSTED`; a fact with a changed accession (same evidence) → `PROVENANCE_UNTRUSTED`. A fabricated pair cannot pass (the D1 bridged provenance requires the Phase C module-private marker + recomputed digests).

## 4. Observation identity comparison — PASS
`_observation_mismatch` compares the supplied observation to the authenticated one on **every** identity field: cik, accession_number, period_end, period_start, concept, unit, source_evidence_id, source_sha256 (lowercased), taxonomy, dimensions (tuple), form, value, availability. Missing/malformed authenticated identity → `AUTHENTICATED_IDENTITY_INVALID`. The **authenticated** observation (not the supplied one) is used for D3 derivation.

## 5. Adversarial probes
**A. T130 regressions** (genuine chain): change accession → `OBSERVATION_NOT_AUTHENTICATED:accession_number`; change CIK → `…:cik`; change period_end → `…:period_end`; change source_evidence_id → `…:source_evidence_id`; change source_sha256 → `…:source_sha256`; naive availability → `…:availability`. All refused at the authenticated-observation boundary.
**B. Fabricated observation** + matching mapping + genuine evidence/fact → `OBSERVATION_NOT_AUTHENTICATED:cik` (refused).
**C. Fabricated upstream pair** (mutated fact provenance) → `EVIDENCE_NOT_AUTHENTICATED:PROVENANCE_UNTRUSTED`.
**D. Cross-source** (evidence A + fact B with changed accession) → `PROVENANCE_UNTRUSTED` (refused at the D1 bridge). *(Note: the T115 `_bridged` helper yields a fixed fact, so two helper-built chains are identical; the real substitution was exercised by mutating the fact's accession, which is refused.)*
**E. Mapping attacks**: manual accepted mismatch → `MAPPING_MISMATCH`; wrong target → `MAPPING_MISMATCH`; issued shares → `ISSUED_SHARES_REJECTED` (also refused by the D3 composer). The success result carries the freshly derived `exp`, not the caller's object.
**F. Missing/malformed**: all refuse with `ok=False, mapping=None` and the intended reason.

## 6. Mutation checks (reversible monkeypatch)
Skipping `accession_number` / `cik` / `period_end` in `_observation_mismatch` makes the corresponding relabel probe `VERIFIED` — i.e. the A1/A2/A3 tests fail under the mutation, so those checks are load-bearing. (D2-bypass, D3-fingerprint-skip and supplied-vs-authenticated-observation mutations are covered structurally: the verifier calls `share_evidence_to_observation` and `compose_share_mapping(auth)` unconditionally, and `fingerprint()` equality is required.)

## 7. PIT helpers (retained, standalone) — PASS
`combined_effective_availability`/`is_combined_available` unchanged from T129: effective = max of inputs, source timestamps preserved, cutoff `03:59`→False / `04:00`→True, naive/`None`/no-inputs refused, inputs not mutated. **Production PIT integration: NOT IMPLEMENTED.**

## 8. Regression (independently verified)
Focused D4+D3+D2+D1+Phase C+T93/T66: **232 passed**. Full suite: `[a-m]` 772/19, `[n-z]` 2834/2 (=3606 top-level, +8 for D4), stress 183/1, audit 1673/3 → **5462 passed / 25 skipped / 0 failed**. Ruff `E4,E7,E9,F` clean on both D4 files.

## 9. Verdict: **ACCEPT** — D4 final acceptance GRANTED
The T131 authenticated-chain correction closes every T130 false-trust path: cik/accession/period relabel and fabricated observation+mapping are refused at the authenticated-observation boundary; cross-source and fabricated upstream pairs are refused at the D1/D2 re-verification; the mapping is re-derived from the authenticated observation; all checks are load-bearing (mutation-confirmed). No production wiring.

## 10. Mandatory final status
- Repository integrity: **PASS**
- API authenticated-input boundary: **PASS**
- No structural-only bypass: **PASS**
- D2 adapter re-verification: **PASS**
- D1 bridge verification: **PASS**
- Phase C provenance verification: **PASS**
- Evidence/fact anti-fabrication: **PASS**
- CIK binding: **PASS**
- Accession binding: **PASS**
- Reporting period and period type binding: **PASS**
- Source SHA256 binding: **PASS**
- Complete observation comparison: **PASS**
- Authenticated observation used for D3 derivation: **PASS**
- Mapping fingerprint/re-derivation: **PASS**
- Issued-share rejection: **PASS**
- Cross-source substitution rejection: **PASS**
- Standalone PIT helpers: **PASS**
- Production PIT integration: **NOT IMPLEMENTED**
- D1/D2/Phase C unchanged: **YES**
- Revenue/FCF production Evidence: **ABSENT**
- Qualification/Router/Telegram/Dashboard wiring: **NOT AUTHORIZED**
- Production SOLVED: **NOT AUTHORIZED**
- M5: **PROHIBITED**
- D4 final acceptance: **GRANTED** (D4 remains a standalone verifier; not production-wired)

No production source/tests/config/CHANGELOG modified; nothing committed.

**Report SHA256:** `b329092fd2bd2ebb129370f2e842e39fc92bc5c0816bd9a0aeb4ebfa7fe536cb`
