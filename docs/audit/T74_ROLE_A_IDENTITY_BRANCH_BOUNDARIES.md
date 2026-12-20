# T74 — Role A: Qualification Branch Identity Boundaries (R2)

Companion to T74 R2. Documents how each `build_qualification_context` branch establishes
identity. **Documentation only** — no qualification architecture was redesigned.

## Identity dimensions (kept distinct)

| Dimension | Meaning | Where it lives |
|---|---|---|
| **Ticker identity** | The market symbol the model prices (e.g. `AAPL`, `9988.HK`). | `data.ticker`, `ValuationEvidenceContext.ticker`, `security_identifier` (ticker-based assertion). |
| **SEC entity identity (CIK)** | The issuer entity (10-digit SEC CIK). | Observations' provenance `cik`; `QualifiedSnapshot.payload.entity_cik`; `target_cik`. |
| **Evidence provenance** | Filing/accession/period/unit/hash + in-process capability seal. | Observation provenance, `source_records`, `provenance_digest`, `ProvenanceAttestation`. |
| **Qualification authority** | Who may mint a QUALIFIED result. | `ProvenanceAttestation` (signer) for contexts; `QualifiedSnapshot` (opaque capability) for snapshots. |

## Branch 1 — `observations` / `mappings` (evidence-ingestion)

- **Authoritative identity:** ticker (cross-checked) + issuer CIK from observation provenance.
- **Independently compared:** `context.security_identifier` **and** `data.market.security_identifier`
  against `target_ticker`; `context.ticker` vs target ticker; observation CIKs vs `target_cik`.
- **Missing ticker:** rejected (`TARGET_TICKER_MISSING`). **Missing identifier:** rejected
  (`SECURITY_IDENTITY_UNVERIFIABLE`). **Inconsistent identifier:** rejected
  (`SECURITY_IDENTIFIER_MISMATCH`).
- **Blocking gate for missing evidence:** share-concept / provenance digest / attestation /
  TTM / annual / balance-sheet gates (all after the identity gate).
- **Reach QUALIFIED?** No. Even with a consistent identity it refuses (no signer →
  `CONTEXT_PROVENANCE_UNATTESTED`; annual-only evidence lacks TTM/shares/FCF).
- **Serialization:** the built context is fresh per call; the bridge result's provenance is an
  in-process capability (unpicklable), so it cannot be reconstructed from `as_dict`.

## Branch 2 — `qualification_context` (caller-supplied `ValuationEvidenceContext`)

- **Authoritative identity:** ticker (cross-checked) + the context's declared provenance/CIK.
- **Independently compared:** `context.security_identifier` **and** `data.market.security_identifier`
  against the ticker **when present**; `context.ticker` vs target ticker; context CIKs vs `target_cik`.
- **Missing ticker:** rejected (`TARGET_TICKER_MISSING`). **Missing identifier:** *not* rejected
  for identity (absence → `None`); it proceeds to the share-concept / attestation / TTM gates,
  which still refuse. **Inconsistent identifier (either side):** rejected
  (`SECURITY_IDENTIFIER_MISMATCH`).
- **Blocking gate for missing evidence:** share concept → provenance digest → source records →
  attestation → TTM/annual/balance-sheet.
- **Reach QUALIFIED?** Only if the caller supplies a fully valid context (currency, source
  records, provenance digest, a valid `ProvenanceAttestation`, TTM facts, annual, balance
  sheet). Without a production signer → `CONTEXT_PROVENANCE_UNATTESTED`.
- **Serialization:** a context reconstructed from `evidence_context_payload`/`as_dict` lacks
  the attestation → `CONTEXT_PROVENANCE_UNATTESTED`.

## Branch 3 — `qualified_snapshot` (`QualifiedSnapshot` capability)

- **Authoritative identity:** **SEC entity (CIK)** — `validate_snapshot_values` compares
  `payload.entity_cik` to `target_cik` (`SNAPSHOT_ENTITY_MISMATCH`) and `payload.cutoff` to the
  cutoff (`SNAPSHOT_CUTOFF_MISMATCH`), plus per-fact period/mapping-authorization checks.
- **Independently compared:** entity CIK, cutoff, qualified facts. It does **not** read
  `security_identifier`/ticker — the snapshot payload carries `entity_cik`+`cutoff` only.
- **Missing ticker/identifier:** not applicable — this branch is entity-based, not ticker-based.
- **Reach QUALIFIED?** Yes, by design — **but only** with a genuine `QualifiedSnapshot`, an
  opaque, non-serializable capability issuable only by the qualification authority (requires the
  production signer). No signer is provisioned today → the branch is **not reachable**.

## Flagged limitation (reported, not redesigned)

The `qualified_snapshot` branch binds the **issuer entity (CIK) + cutoff + qualified facts**, not
the specific **ticker / share class**. For a dual-class issuer (e.g. two share classes sharing
one CIK), a genuine snapshot for one class would be *entity-consistent* with the other class's
data. This is:
- **Pre-existing** (T33/T35 `QualifiedSnapshot` design; not introduced by T74),
- **Signer-gated** (no production signer → no genuine snapshot exists → not a live path today),
- **Out of T74 scope** ("Do not silently redesign the qualification architecture").

**Reported for T75 / pre-live-wiring:** before live integration, the snapshot must bind the
ticker (or share class / security identifier) so a dual-class snapshot cannot authorize a
different share class. This is recorded as a **live-integration blocker item**, not a T74 defect.

## Summary

| Branch | Identity authority | Missing identifier | Can reach QUALIFIED | Serialization |
|---|---|---|---|---|
| observations/mappings | ticker (cross-checked) + CIK | rejected | No (signer/TTM/BS) | capability-sealed, not reconstructable |
| qualification_context | ticker (cross-checked) + CIK | not rejected for identity (refused later) | only with signer + full TTM/BS | loses attestation on reconstruction |
| qualified_snapshot | **entity CIK** + cutoff + facts | n/a | yes, with a genuine (signer-issued) snapshot | opaque capability, not serializable |

No branch reaches QUALIFIED with a **contradictory ticker identity**. The only identity gap is the
pre-existing, signer-gated entity-vs-share-class limitation of the snapshot branch (flagged above).
