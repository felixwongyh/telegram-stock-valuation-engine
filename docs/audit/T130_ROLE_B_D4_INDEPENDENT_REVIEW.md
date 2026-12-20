# T130 — Role B Independent Adversarial Audit: T129 D4 Share-Mapping Verifier

**Role:** Independent adversarial auditor (Role B). Read-only. No source/test/config/CHANGELOG changes.
**Governing rule:** 宁可少一只 SOLVED，也不能多一只错误的 SOLVED.

---

## 1. Repository integrity — PASS
- Branch `agent/t18-a03-m5-phase1a-fix2`; **HEAD `fd99f4f`**.
- T129 files **match**: `analysis/share_mapping_verifier.py` `4603f1de…`; `tests/test_t129_d4_share_mapping_verifier.py` `90f2e5fe…`.
- Protected prior **intact**: D3 composer `0ffa3ab3…`, D3 test `44b26416…`, D2 adapter `d95c0d8f…`, D1 bridge `06bf8b71…`, Phase C producer `cc834614…`, obs-composer `4d6d5919…`. No destructive git; no commit/push.

## 2. D4 API / fail-closed — PASS
`verify_share_mapping(mapping_decision, observation, target_share_basis, target_share_scope)` requires explicit `ShareBasis`/`ShareScope` (no defaults); every refusal returns `ok=False, mapping=None` with a stable reason. Probes: missing basis → `BASIS_REQUIRED`; missing scope → `SCOPE_REQUIRED`; wrong observation type → `OBSERVATION_INVALID`; `accepted=False` → `MAPPING_NOT_ACCEPTED`; manual mismatched `accepted=True` mapping → `MAPPING_MISMATCH`; period-end-as-weighted / basic-vs-diluted → `OBSERVATION_NOT_MAPPABLE:BASIS_MISMATCH`; issued shares → `ISSUED_SHARES_REJECTED`. The success result carries the **independently re-derived** `expected.mapping_decision`, not the supplied object. No minting / no capability promotion.

## 3. Original-observation re-binding — PASS (for source ids)
The verifier re-derives the expected mapping from the observation via the accepted D3 composer (`compose_share_mapping`) and requires full `fingerprint()` equality, then re-binds concept/taxonomy/`source_evidence_id`/`source_sha256`/target. Probes: change `source_evidence_id` → `MAPPING_MISMATCH`; change `source_sha256` → `MAPPING_MISMATCH`; change unit → `UNIT_INCOMPATIBLE`; change concept → `BASIS_MISMATCH`. So the mapping is bound to the observation's **source ids**.

## 4. MATERIAL FINDING — accession / CIK / period are NOT bound to the authenticated source
Probes (genuine mapping `m` for observation `o`, mutate `o` keeping `source_evidence_id`/`source_sha256`):
| Mutation | Result |
|---|---|
| A1 change `accession_number` | **`ok=True` (VERIFIED)** |
| A2 change `cik` | **`ok=True` (VERIFIED)** |
| A3 change `period_end` | **`ok=True` (VERIFIED)** |
| P1 fabricated-but-structurally-valid observation + matching fabricated mapping | **`ok=True` (VERIFIED)** |

The verifier only format-checks `cik` (isdigit), `accession` (non-blank), `period_end` (a `date`); it never cross-checks them against the authenticated `source_evidence_id`/`source_sha256`, and it does not re-authenticate the observation. So a caller can relabel the filing identity (different accession/CIK/period) or fabricate a structurally-valid observation+mapping and be accepted. This directly answers the task's adversarial question: **a mapping from a different accession/CIK/period is incorrectly accepted** (the value is unaffected, but the provenance identity is not bound).
- Structural equality: **done** (fingerprint).
- Source-identity verification: **done** (mapping ↔ observation source ids).
- Authenticated provenance verification: **NOT done** (observation authenticity assumed from D2).

**Smallest correction:** in `verify_share_mapping`, bind `cik`/`accession_number`/`period_end` to the authenticated source — e.g. assert the `source_evidence_id` (instance URL) embeds the `cik`+`accession`, and the `period_end` equals the filing period — **or** accept the D2 `ShareCountEvidence` (D1-authenticated `ShareFact`) and re-run the D1 bridge instead of trusting a bare `FilingFactObservation`. Do not accept D4 as final until this is closed.

## 5. PIT helpers (standalone) — PASS
`combined_effective_availability(00:00, 04:00)` → effective `04:00`, both inputs preserved (no rewrite/backdate); `is_combined_available` cutoff `03:59` → False, `04:00` → True (inclusive); naive / missing (`None`) / no-inputs → refused; inputs not mutated. **Production PIT integration: NOT IMPLEMENTED** — passing helpers is not production PIT safety.

## 6. Mutation checks
Bypassing the original-observation re-derivation / fingerprint equality / source-id binding is covered by A4/A5 (rejected). Issued-share rejection and explicit basis/scope are covered (§2). The availability gate is fail-closed (naive/`None` refused). One gate is missing: cik/accession/period → source binding (§4).

## 7. Regression (independently verified)
- Focused D4+D3+D2+D1+Phase C+T93/T66: **224 passed**.
- Full suite: `[a-m]` 772/19; `[n-z]` 2826/2 (=3598 top-level, +28 for D4); stress 183/1; audit 1673/3 → **5454 passed / 25 skipped / 0 failed**.
- Ruff `E4,E7,E9,F` clean on both D4 files.

## 8. Verdict: **ACCEPT WITH REQUIRED AMENDMENTS**
D4 is a fundamentally sound read-side verifier (re-derivation, fingerprint equality, source-id binding, issued rejection, explicit basis/scope, fail-closed, correct standalone PIT helpers). **Required amendment:** bind the observation's `cik`/`accession`/`period_end` to the authenticated source so a caller cannot relabel the filing identity (A1/A2/A3) or fabricate a structurally-valid observation (P1). This is a bounded correction; D4 cannot receive final acceptance until it is closed.

## 9. Mandatory final status
- Repository integrity: **PASS**
- D4 API fail-closed behavior: **PASS**
- Original-observation re-binding: **PASS** (source ids)
- Authenticated source identity verification: **FAIL** (observation not authenticated; cik/accession/period not bound)
- Manual MappingDecision rejection: **PASS**
- Cross-observation substitution rejection: **PASS** (source id/sha256); **FAIL** for cik/accession/period relabel
- Accession/CIK/period binding: **FAIL**
- Issued-share rejection: **PASS**
- Explicit target basis/scope: **PASS**
- Standalone combined PIT policy: **PASS**
- Production PIT integration: **NOT IMPLEMENTED**
- D1/D2/Phase C unchanged: **YES**
- Revenue/FCF production Evidence: **ABSENT**
- Qualification/Router/Telegram/Dashboard wiring: **NOT AUTHORIZED**
- Production SOLVED: **NOT AUTHORIZED**
- M5: **PROHIBITED**
- D4 final acceptance: **NOT GRANTED** (pending the §4 amendment)
- Recommended next task: Role A minimal correction — bind cik/accession/period to the authenticated source (or re-authenticate the observation via D1/D2), then re-audit.

No production source/tests/config/CHANGELOG modified; nothing committed.

**Report SHA256:** `b46c999460074a4513ef8668cf5ade910cd598e95b92e6ca7705d1da773b86d1`
