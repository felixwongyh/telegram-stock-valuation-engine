# T159 Progress — SEC ingestion & authenticity readiness audit

## Status
**COMPLETE (read-only audit). Verdict: BLOCKED — AUTHENTICITY MODEL INSUFFICIENT.**

## What was done
Read-only inspection of the SEC ingestion, evidence-context, signing, and qualification code and the
actual production call graph. No source/test/config changed.

## Key findings
- `analysis/production_signer.py`: capability only; `production_signer_status()` = `UNAVAILABLE_NO_KEY`
  by default; `sign_context()` raises `SignerUnavailable`; **no production caller**.
- `analysis/evidence_context_builder.py`: verifier `_trusted_public_key()` defaults to a **test-support
  key** (private half in `tests/support/t33_provenance.py`); production key only via
  `UVE_ATTESTATION_PUBLIC_MODULUS`; `UVE_REQUIRE_PRODUCTION_SIGNER` → fail-closed. `_validate_context`
  refuses with `CONTEXT_PROVENANCE_UNATTESTED` without a valid attestation.
- `analysis/sec_evidence_ingestion.py`: real SEC fetch via `data/sec_edgar_client.py` but **annual-only**
  (10-K/20-F), returns `EVIDENCE_READY_UNQUALIFIED` (never QUALIFIED), not production-wired.
- `telegram_bot/telegram_bot.py:158-165`: `build_qualification_context(data, ticker, cutoff)` with no
  SEC evidence → `UNAVAILABLE_NO_EVIDENCE`; production stays unqualified (fail-closed, no SOLVED).
- No 10-Q / amendment ingestion; Q4/cross-FY/non-calendar/52-53-week handled only from caller-supplied
  raws in `ttm_composer`/qualifier.
- T137–T158 modules present; share/T137 modules not in production graph.

## Integrity
HEAD `fd99f4f`; protected hashes unchanged (`valuation_qualification` `c3ed1aa0`, `test_…` `1adc6f94`,
`fcf_evidence_bundle` `cf50fa75`, `nwc_derivation` `2a36c253`, `quarterly_fact_normalizer` `375cf515`,
`ttm_composer` `70865b50`). Worktree preserved; only the two T159 docs added.

## Verdict & next step
BLOCKED — AUTHENTICITY MODEL INSUFFICIENT. Single smallest safe next task: **RA-4 — provision a
production signing key, enable `UVE_REQUIRE_PRODUCTION_SIGNER`, and give `sign_context()` a genuine
production caller** (proving default test-key attestations are refused), before wiring annual SEC
ingestion into `build_qualification_context`.

No production integration, key creation, evidence fabrication, commit/push/PR/deploy, or branch change.
