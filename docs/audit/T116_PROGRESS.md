# T116 Progress — Role B independent audit of T115 D1 ShareFact→Evidence bridge

## Status: complete — verdict ACCEPT WITH REQUIRED AMENDMENTS. Actual code preserves trust boundaries (A Phase C origin, B bridged provenance, C existing qualification gate); T93/T66 isolated; no production wiring; no false-trust path. Bounded test-coverage gaps: M1 (read-side pc.verify not covered) + M4 (bridge dimensions gate redundant). Production BLOCKED.

## Verified
- Integrity: HEAD fd99f4f; T115 hashes match (bridge 06bf8b71, share_count_evidence b69e123e, test d06bc51a); protected baseline intact (producer cc834614, composer 4d6d5919, extractor eb474a27, engine ed19a68a, ingestion c20f994c, evidence_context_builder b1cdfa67, telegram e4403721). Only authorized change: share_count_evidence 994cd1e6->b69e123e.
- A Phase C origin: bridge_share_fact requires trusted_share_provenance(7 args); fabricated fact -> ValueError (probe); ComposedShareProvenance marker None default.
- B BridgedShareFactProvenance: marker default None; only _mint_bridged_provenance sets _BRIDGED_MARKER; verify re-runs full pc.verify (both digests) + re-derives T93 _fact_digest; direct construction -> verify False (probe).
- C qualification: build_share_count_evidence (no qualified param) sets qualified=True only after semantic checks + _trusted_provenance gate (L610); bridge establishes A+B only; no bypass.
- T93 isolation: ShareFactProvenance branch unchanged; BridgedShareFactProvenance explicit; unknown -> False. _BASIS_TO_CALIBER maps T93+PhaseC calibers; period-end/weighted/basic/diluted distinct; no fallback.
- Dimensions/units/semantics: Phase C verify binds dims/metric/caliber/scope; build gate re-validates caliber<->basis, scope<->dims, unit, value, cik/accession/cutoff.
- Tests: 27 T115; focused T115+T112+T110+T108 = 79 passed.
- Mutations (restored 06bf8b71): M1 skip read-side pc.verify -> 27 passed NOT CAUGHT (coverage gap; actual code calls pc.verify L96); M2 marker default -> 1 failed caught; M3 skip T93 digest -> 1 failed caught; M4 skip bridge dims gate -> 27 passed NOT CAUGHT (redundant with _trusted_provenance dims gate L478). 12/12 claim not fully reproduced.
- Full suite: 772 + 2746 + 183 + 1673 = 5374 passed / 25 skipped / 0 failed. Ruff clean on 3 T115 files.
- Production integration: none (no non-test caller of bridge_share_fact except _trusted_provenance isinstance branch); no SOLVED path.

## Required amendment
G1: add a T115 test that a substituted/tampered phase_c (e.g. replace(bridged, phase_c=<different accession provenance>)) fails _trusted_provenance/verify — catches M1. G2 (bridge dims gate redundant) optional.

## Status preserved
D1 independently accepted (pending G1); D2-D6 NOT AUTHORIZED; Qualification Builder/Router/Telegram NOT AUTHORIZED; Production SOLVED wiring NOT AUTHORIZED; M5 PROHIBITED; Production readiness BLOCKED. No production/test files changed by Role B.
