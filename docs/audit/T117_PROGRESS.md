# T117 Progress — G1 Read-Side Phase C Provenance Substitution Test

## Status
G1 test added (test-only). A `BridgedShareFactProvenance` whose embedded Phase C provenance
is substituted with one from a **different accession** is now proven rejected.

## Changed
- `tests/test_t115_share_evidence_bridge.py` (`d06bc51a` → `3b4047ad`): added
  `TestG1ReadSideSubstitution::test_substituted_different_accession_rejected` (+ fixture
  imports). **Only this file changed.** Production source byte-identical.

## Verified
- Genuine fact A trusted; substituted different-accession PC_B rejected
  (`_trusted_provenance is False`), original stays trusted, `build_share_count_evidence`
  refuses with `UNTRUSTED_PROVENANCE`.
- Second fact shares cik + availability, so only read-side `pc.verify` rejects it → isolates M1.
- M1 mutation (skip `pc.verify`): G1 fails `assert True is False` (intended); restored →
  passes; bridge hash `06bf8b71` re-verified.
- T115 28; Phase C + T93 236; top-level 3519/21; stress 183/1 (165+18); audit 1673/3 →
  **5375 passed / 25 skipped / 0 failed**. Ruff clean.

## Final status
**G1 CLOSED — PENDING INDEPENDENT ROLE B REVIEW**
- D1: ACCEPT WITH REQUIRED AMENDMENTS (pending Role B review of G1 closure).
- D2–D6 / Telegram / qualification / SOLVED / M5: NOT AUTHORIZED / PROHIBITED.
- Production readiness: BLOCKED.
