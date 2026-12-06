# KNOWN ISSUES

Issues found during the stress-test protocol, with status and evidence.
Severity is about *valuation trustworthiness*, not code aesthetics.

| ID | Severity | Area | Summary | Status |
| --- | --- | --- | --- | --- |
| KI-01 | INFO | test infra | `.cache/yahoo_finance/` can be polluted by live fetches; 9 extras incl. `AMD_20261123.json` broke a provenance test until removed | MITIGATED (backed up, cache reset) |

_(New issues appended as discovered. Each entry must cite a reproducible probe
and a report under `reports/stress_tests/`.)_
