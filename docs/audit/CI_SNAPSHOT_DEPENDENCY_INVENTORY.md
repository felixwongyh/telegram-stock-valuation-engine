# CI Snapshot Reproducibility — Dependency Inventory

Snapshot: `20261123`. Fixture root: `tests/fixtures/frozen_20261123/`.

## 1. Why this inventory exists

`resolve_snapshot_id()` (`data/providers.py:157`) keys every Yahoo cache file on
either `UVE_SNAPSHOT_ID` or, when unpinned, **today's UTC date**. A test that
needs recorded data but does not pin the snapshot therefore reads
`<TICKER>_<today>.json`, misses, and falls through to the live network. That is
how a "green" local run hid a network dependency: the developer's `.cache` held
a file for whatever day the tests were written.

The frozen fixtures pin the data instead, so the same bytes are read on any
machine on any date.

## 2. Cache locations

| Path | Producer | Content |
| --- | --- | --- |
| `.cache/yahoo_finance/<TICKER>_<SNAPSHOT>.json` | `YahooFinanceProvider` (`data/providers.py:1326`) | Serialized `FinancialData`, schema v5 |
| `.cache/treasury_yield/treasury_yield_<SNAPSHOT>.json` | `TreasuryYieldProvider` (`data/providers.py:97`) | Par yield curve, fixes the risk-free rate |

Both directories are git-ignored via the `.cache*` rule, so a pristine checkout
has neither. `scripts/seed_test_fixtures.py` materializes them from the versioned
fixtures.

## 3. Fixture set

51 files, 1,241,577 bytes, recorded by `MANIFEST.json`
(`snapshot_id`, per-file `path` / `sha256` / `bytes`).

* 50 × `yahoo_finance/<TICKER>_20261123.json` — NVDA MSFT AVGO ORCL CRM AMD GOOGL
  META NFLX VZ AMZN TSLA MCD NKE BKNG PG KO WMT COST XOM CVX SLB COP LIN FCX NUE
  CAT GE UPS BA UNP LLY JNJ PFE ISRG MRNA JPM BAC GS V CB BRK-B NEE DUK CEG SO
  PLD O AMT VICI, plus `^TNX` (index quote used for the risk-free rate).
* 1 × `treasury_yield/treasury_yield_20261123.json` — 238 bytes.

`AMD_20261123.json` is deliberately **absent**. The recorded snapshot has a real
data gap for AMD; the tests that cover it skip rather than assert on invented
values. Do not add a fabricated AMD file to make a skip go away.

## 4. Files → tests

The suites that read the frozen cache. Every entry below fails (correctly) when
the corresponding fixture is missing — this was verified by deleting one file at
a time, not assumed.

| Test file | Fixtures it needs |
| --- | --- |
| `test_bank_operating_income_p0.py` | all 50 yahoo files (parametrized over the universe) |
| `test_status_matrix.py` | all 50 yahoo files (status tally + the AMD gap) |
| `test_bank_ebitda_suppression.py` | the bank tickers (JPM, BAC, GS, V, CB) |
| `test_provenance_four_tickers.py` | NVDA, MSFT, JPM, XOM |
| `test_data_provenance.py` | treasury curve + the four provenance tickers |
| `test_determinism_contract.py` | treasury curve (risk-free rate must not move) |
| `test_snapshot_freeze.py` | treasury curve + representative yahoo files |
| `test_env_isolation.py` | exercises pinning; asserts a miss refuses to fetch |
| `test_reverse_dcf_search_band_invariance.py` | treasury curve (proven: removing it fails `test_root_outside_narrow_band_is_found_by_wider_search`) |

Two files that mention snapshots do **not** need fixtures and are listed here so
nobody adds one by mistake:

* `test_snapshot_contract.py` — pure unit tests of `resolve_snapshot_id()`; sets
  the env var itself.
* `test_shadow_snapshot.py` — writes everything under `tmp_path`; explicitly
  asserts it never touches `.cache`.

## 5. Empirical evidence

Run on a fresh `git clone` at `bff55ba` with the Task A files copied in, with all
outbound sockets blocked by a harness that raises on any non-loopback `connect`:

| Condition | Result |
| --- | --- |
| 51 fixtures seeded | **1586 passed, 7 skipped, 0 failed, 0 outbound connects** |
| treasury fixture removed | 1 failed (`test_root_outside_narrow_band_is_found_by_wider_search`) |
| `JPM_20261123.json` removed | 7 failed across `test_bank_operating_income_p0` and `test_status_matrix` |
| no cache at all | 18 failed, 9 errors (the pre-fixture baseline) |

The suite does not merely *pass* offline — it makes zero connection attempts.

## 6. Known pre-existing defect (not introduced by this work)

`SecondaryProfileProvider._MEM` (`data/secondary_profile.py:47`) is a
**class-level** dict shared by every instance. `get_sector_industry()` returns
early on a memo hit without writing the instance's `cache_path`:

```python
if t in self._MEM:
    return self._MEM[t]          # no _save_disk()
```

So `test_secondary_profile.py::test_result_persisted_to_disk_and_reused_offline`
fails whenever an earlier test in the same process resolved `XOM` through the
production fallback (`data/providers.py:2159`), because the memo hit skips the
disk write that the test asserts.

Reproduced on pristine `bff55ba` by pre-seeding `_MEM["XOM"]` before the test
runs — no Task A file is involved. It does not fire in CI because the committed
test set never warms that memo entry; it fired locally only in trees carrying
uncommitted test modules. Fixing it means clearing `_MEM` between tests or
persisting on memo hits — a production-behaviour change that belongs in its own
ticket, not in a reproducibility commit.

## 7. Reproducing

```bash
python scripts/seed_test_fixtures.py           # idempotent; refuses to overwrite divergent files
python scripts/seed_test_fixtures.py --check   # verify only, no writes; exit 1 on drift
python -m pytest tests/ -q
```
