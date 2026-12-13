# T27 — Trusted Execution Boundary

## Purpose

T26 found that the T25 trusted qualification could be forged and was bound to an
incomplete input fingerprint. T27 defines a simpler, auditable boundary:

- **Untrusted:** serialized facts, cached records, caller-supplied statuses,
  caller-supplied gate results, copied proofs, copied identities, fabricated
  result objects.
- **Trusted execution:** the controlled `ReverseDCFModel.run` path normalizes
  inputs, executes the six mandatory gates against those inputs, and creates a
  process-local execution record.
- **Out of scope:** arbitrary malicious Python code already executing in the same
  interpreter. The HMAC is an integrity check, not a sandbox.

## Input identity

`analysis/valuation_input_identity.py` builds a complete canonical identity from:

- security identity: ticker, market ticker, company name, sector, industry,
  instrument type, currency;
- all normalized `MarketData` fields, including price, price timestamp, debt,
  cash, shares, beta, risk-free rate and provenance;
- all TTM, annual and quarterly income statements (every dataclass field,
  including OCF, capex, FCF, operating income, periods, provenance sidecars);
- annual/quarterly balance sheets and cash-flow rows;
- quality flags, reconciliation records and revenue composition;
- the model result: status, values, assumptions, breakdown (including WACC,
  terminal growth, solver meta and projection inputs), share-count basis and
  comparability;
- the exact evidence context or qualified snapshot, including cutoff, facts,
  mappings, derived components and provenance;
- valuation cutoff, model/config versions and qualification contract version.

Serialization is type-preserving (`int`, `float`, `str`, `bool`, `datetime`,
`date`, `Decimal`, `Enum`, `Mapping`, `list`, `tuple`, `dataclass`) and rejects
unsupported objects or non-finite floats. There is no `default=str`.

A proof is valid only if the **current** identity supplied at validation matches
the identity captured at execution. A stored fingerprint is not accepted as proof
that inputs are unchanged.

## Issuance

There is no public gate-accepting issuance method. `_execute_and_issue` requires
the exact registered result, executes the six gates itself and constructs the
execution record. `TrustedQualification`
has no public constructor, no `_issue`, and no `_create`.

The record binds:

- the exact facts used for the gates;
- the complete canonical identity;
- the actual gate results (all six, `owner="model-execution"`,
  `executed=True`);
- model and contract versions;
- an HMAC integrity tag.

## Exact result binding

`ReverseDCFModel.run` registers the **exact result object** before attaching the
final qualification. `attach_result_final_qualification` requires that exact
object to be registered. A copied identity, `SimpleNamespace`, shallow copy or
deep copy is not registered and cannot authorize a result. `ValuationResult`
clones explicitly drop the qualification record.

## Evidence binding

`build_qualification_context` requires:

- explicit target CIK (`target_cik`);
- explicit valuation cutoff;
- context cutoff equality;
- all context observations belong to the target CIK;
- context period intersects the statement periods;
- value binding for revenue, shares and FCF components.

A context for AAPL cannot qualify MSFT. An older context cannot qualify a later
cutoff. Missing target identity fails closed.

`validate_snapshot_values` compares the snapshot against the caller's target CIK
and cutoff before `require_qualified`; a snapshot cannot supply its own authority.

## Production ingestion

Production M1–M5 ingestion is **not implemented**. Telegram passes no evidence
context; the benchmark collector accepts only caller-supplied context/snapshot.
No real stock can currently produce a qualified `SOLVED`. This is reported as
`PRODUCTION_EVIDENCE_INGESTION_NOT_IMPLEMENTED`; no evidence is fabricated.

## Benchmark lifecycle

A live capability is not serialized. If aggregation cannot revalidate the exact
in-process execution and current identity, the row is explicitly unqualified.
Benchmark report rows never promote a cached/serialized record to `SOLVED`.

## Invariants

1. No material input mutation preserves old `SOLVED` authority.
2. No forged gate result mints authority.
3. No copied identity authorizes a fake result.
4. No foreign/stale context or snapshot qualifies.
5. No serialized proof authorizes `SOLVED`.
6. Every malformed/unprovable input fails closed.
7. No previous false-`SOLVED` regression returns.
