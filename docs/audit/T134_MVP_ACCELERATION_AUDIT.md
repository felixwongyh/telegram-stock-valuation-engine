# T134 (MVP) — Reverse DCF MVP Acceleration: Production Readiness Audit

Read-only audit + plan + golden set. **No source/test changes.** Core rule: **false SOLVED
is unacceptable — prefer rejecting a stock over an unsupported valuation.**

## 1. Repository integrity

- Branch `agent/t18-a03-m5-phase1a-fix2`; HEAD `fd99f4f` (verified; not committed).
- Working tree also contains prior uncommitted work: the accepted Share chain (Phase C/D1/D2/D3/D4),
  the T133 readiness docs, and the T134 unified PIT gate (`analysis/valuation_pit_gate.py`).
- `production_signer_status() == UNAVAILABLE_NO_KEY` (verified).
- Synthetic market fallback is **off by default** (`YAHOO_ALLOW_SYNTHETIC_FALLBACK`).

## 2. Production pipeline trace (stage → connected? genuine?)

| Stage | Where | Connected to production? | Genuine? |
|---|---|---|---|
| Ticker → Market data | `YahooFinanceProvider` (`data/providers.py`) | Yes | Yes (real Yahoo; synthetic off by default) |
| Market freshness / PIT | `valuation_cutoff`, builder cutoff gate | Yes (per-input) | Partial (no unified combined-PIT) |
| SEC financial ingestion | `ingest_sec_evidence` (`analysis/sec_evidence_ingestion.py`) | **No** — no production caller | Code is genuine; **not invoked** |
| SEC→canonical bridge | `bridge_sec_evidence` | **No** — no production caller | Safe (T66 capability + independent) but **not invoked** |
| Share-count evidence (D1–D4) | `build_share_count_evidence`/`share_evidence_to_observation` | **No** — no production caller | Accepted, but **not invoked** |
| Financial normalization | `FinancialNormalizer` | Yes | Yes |
| Evidence qualification | `build_qualification_context` (`telegram_bot.py:166`) | **Called without observations/mappings** → unqualified | Fails closed |
| Reverse DCF | `models/reverse_dcf.py:482` `qualify_valuation_inputs(context)` | Yes | Fails closed (no qualified context) |
| Final qualification | `analysis/final_qualification.py` | Yes | Emits `UNAVAILABLE_NO_EVIDENCE`; **no SOLVED** |
| Report / dashboard | `reporting/dashboard.py` | Yes | Gates on `is_formal_evidence`/fail-closed; refuses to display unqualified SOLVED |

**Conclusion:** the pipeline **runs end-to-end and fails closed**, but **cannot produce a genuine
SOLVED** because (a) no authenticated SEC financial evidence and (b) no authenticated share-count
evidence reach the qualification context, and (c) the production signing key is unprovisioned.

## 3. Existing production capabilities

- Real Yahoo market data; explicit synthetic fallback **off** by default.
- Fail-closed qualification architecture (`build_qualification_context`, `qualify_valuation_inputs`,
  `FinalQualification`, `UNAVAILABLE_NO_EVIDENCE`).
- Dashboard evidence gating (display-only / hostile-evidence refusal).
- Genuine, accepted evidence machinery exists but is **unwired**: `ingest_sec_evidence` (Phase C,
  `client=None`→independent), `bridge_sec_evidence` (SAFE), D1/D2/D3/D4 share chain, unified PIT
  gate (T134, standalone).

## 4. Missing production capabilities (blockers)

- **P0-1**: No production caller supplies authenticated SEC **Revenue/FCF** evidence to
  `build_qualification_context` → Reverse DCF always fails closed.
- **P0-2**: Production **signing key unprovisioned** (`UNAVAILABLE_NO_KEY`) → a qualified context
  cannot be minted even if wired.
- **P0-3**: No production caller supplies authenticated **share-count** evidence (D1–D4) → the
  shares input is unqualified.
- **P0-4**: No **unified combined-PIT** gate in production (per-input checks only; T134 gate is
  standalone/unwired).

## 5. P0 / P1 / P2

**P0 (blocks reliable screening — no genuine SOLVED possible today):**
1. Provision the production signing key + verifier trust anchor (ops prerequisite).
2. Wire SEC financial evidence: `ingest_sec_evidence` → `bridge_sec_evidence` →
   `build_qualification_context(observations=, mappings=)`, fail-closed.
3. Wire share-count evidence (D1–D4) into the same qualification context.
4. Apply the unified PIT gate (T134) across the combined inputs.

**P1 (required for reliable decisions):**
5. D&A fallback disclosure / fail-closed on material missing D&A (no silent 5%).
6. Operating-income metric identity (no pretax-as-operating-income) reconciliation vs SEC.
7. FCF derivation disclosure (`OCF − CapEx`), currency hard-gate enforcement end-to-end.
8. Final revalidation of the executed result + evidence in the report path.

**P2 (post-MVP):**
9. Golden-set automation/regression harness; dashboard polish; multi-currency extension.

## 6. Golden Stock Test Set (design; values verified vs SEC, not fabricated)

For each: verify inputs from the issuer's 10-K/20-F (concept + annual period + unit), then confirm
the **expected qualification behavior** (a hypothesis to validate, not an asserted value).

| # | Company | Profile | Inputs to verify (annual SEC) | Expected behavior (hypothesis) |
|---|---|---|---|---|
| 1 | KO | Stable mature | Revenue, OperatingIncome, D&A, IncomeTax, CapEx, OCF, diluted shares | SOLVED if all reconcile |
| 2 | NVDA | High-growth | same set | SOLVED or NO_SOLUTION (growth band) |
| 3 | FCX | Cyclical | same set | SOLVED if FCF positive & reconciles |
| 4 | T | Highly leveraged | same set + debt/cash for bridge | SOLVED or DATA_QUALITY (leverage/caliber) |
| 5 | MRNA | Unstable/negative FCF | same set | NO_SOLUTION / DATA_QUALITY (negative base FCF) |
| 6 | SNOW | Material dilution | same set + diluted vs basic shares | DATA_QUALITY or SOLVED (dilution handled) |
| 7 | (invalid) wrong CIK | Identity fault | fabricated/mismatched CIK vs filing | **REFUSED** (identity binding) |
| 8 | (invalid) stale/currency | PIT/currency fault | stale price / non-USD filer | **REFUSED** (PIT / CURRENCY_MISMATCH) |

No expected financial numbers are asserted; the test verifies provenance, period, currency, share
basis, reconciliation and qualification behavior.

## 7. MVP release gate

See `MVP_RELEASE_GATE.md` (created). A failed critical criterion must prevent SOLVED.

## 8. Verdict

**NOT READY — BLOCKERS IDENTIFIED.** The pipeline runs and fails closed, but no authenticated SEC
financial or share-count evidence reaches qualification, and the production signing key is absent,
so a genuine SOLVED cannot be produced or verified end-to-end. Unit-test success is not production
readiness.

## 9. Single highest-priority P0 blocker / recommended next task

**Blocker:** the production qualification path receives **no authenticated SEC financial evidence**
(`ingest_sec_evidence`/`bridge_sec_evidence` have no production caller), so Reverse DCF always fails
closed — the system cannot produce a genuine SOLVED.

**Next implementation task (awaiting authorization):** build the **Financial Evidence →
Qualification adapter** — a fail-closed production caller chaining `ingest_sec_evidence(client=None)`
→ `bridge_sec_evidence` → `build_qualification_context(observations=..., mappings=...)`, gated so it
**refuses** when the production signer is unavailable. Prerequisite (ops): provision the signing key.
Do not start other features until authorized.
