# T269 — Independent Role-B Audit Handoff

This document hands off T269 (controlled SEC evidence acquisition + opt-in
qualification gate) for **independent** adversarial review. It is a request for
review, not a self-audit and not a production-readiness claim.

## Exact commit and files to inspect

- Branch: `agent/t18-a03-m5-phase1a-fix2`
- Commit under review: the T269 commit immediately after `2c33cde` (see the
  T269 report for the exact SHA).
- Files (all of T269):
  - `analysis/sec_evidence_acquisition.py` (new)
  - `analysis/sec_evidence_gate.py` (new)
  - `tests/test_t269_sec_evidence_acquisition.py` (new)
- Context (unchanged by T269, inspect for reuse/bypass):
  - `analysis/sec_submission_binding.py`, `analysis/sec_artifact_signer.py`
  - `analysis/sec_evidence_qualification.py`, `analysis/valuation_qualification.py`
  - `data/sec_edgar_client.py`, `data/filing_artifact_bundle.py`

## What T269 claims (and does not)

Claims: a single controlled acquirer fetches SEC Submissions (and the historical
shard when needed), the primary document, the filing index, and the XBRL
instance; validates CIK/accession/form/date/document relationships; recomputes
digests; mints T267 bindings; and an opt-in gate requires `PROCESS_ATTESTED`
before a qualified output.

Does **not** claim: SEC-origin authentication, that an HTTP 200 proves
authenticity, that the HMAC is an SEC signature, or production readiness. A
trusted internal acquisition process is not an external trust anchor.

## Attack surface the reviewer must challenge independently

1. Acquisition authenticity assumptions (HTTP response substitution).
2. Caching and stale artifacts (the live caller memoizes; T269 itself does not
   cache — confirm no stale-bytes path).
3. Accession/document substitution (same accession, different document).
4. Historical shard substitution (wrong shard, wrong CIK, stale shard).
5. XBRL instance substitution (index vs served instance).
6. Signer issuance boundary (can a public caller mint a valid binding?).
7. Process isolation (cross-process copy).
8. Qualification bypass (any path to a numeric output without PROCESS_ATTESTED).
9. Legacy-mode misrepresentation (legacy evidence labelled attested?).
10. Forged status flags / replay / stale evidence.

## Reviewer instructions

- Reproduce each attack against the actual committed code; do not accept the
  author's test results.
- Any reproducible false-qualification path ⇒ REJECT.
- Do not accept based on the author's summary.

## Known limitations to confirm (not defects to "fix" silently)

- Process-local HMAC; Python internals reachable (capability boundary).
- Live caller-supplied memoization is outside T269; document if it can serve
  stale bytes across a signer rotation.
- No external PKI / SEC public-key authentication / blockchain.
- No SOLVED authority; the gate is opt-in and additive.
