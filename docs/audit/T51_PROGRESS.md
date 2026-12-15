# T51 Progress

## Last completed steps
- [x] Recon: located defect (`_values_close` sign-blind, used only at NWC derivation fallback).
- [x] RA-A fix: `_reconcile_derived_nwc` (signed policy; SIGN_MISMATCH; zero explicit; non-finite/malformed refused); fallback routed through it.
- [x] T51 tests added: `tests/test_t51_nwc_derivation_sign_consistency.py` (30 passed).
- [x] Mutation A (remove sign check) → 4 fail; Mutation B (abs comparison) → 3 fail; both restored, no MUTATION markers.
- [x] Consolidated regression: 384 passed (T51 30 + T49/accepted controls 354).
- [x] Ruff clean on test + metric_reconciliation; evidence_context_builder pre-existing lint only.

## In progress
- [ ] Full suite (`/tmp/t51_full.log`) — compare vs 34-failure RA-5 baseline.

## Remaining
- [ ] Write `docs/audit/T51_ROLE_A_NWC_DERIVATION_SIGN_FIX.md`.
- [ ] CHANGELOG entry.
