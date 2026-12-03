"""Composite fingerprint of the golden report baseline (Gate C5).

The golden file ``tests/golden/report_fingerprints.json`` holds one compact
fingerprint per ticker. A per-ticker digest answers "did ticker X drift?"; this
composite answers "did the *baseline as a whole* drift?", in one digest that a
third party can reproduce without trusting the test run.

Canonical form — specified exactly so the digest is reproducible:

1. Load ``tests/golden/report_fingerprints.json`` as JSON.
2. Re-serialise with ``json.dumps(obj, sort_keys=True, ensure_ascii=False)``:
   keys sorted at every level, no ``indent``, default ``", "`` / ``": "``
   separators, non-ASCII emitted literally rather than ``\\uXXXX``-escaped.
3. Encode as UTF-8 (no BOM) and SHA-256 the bytes.

The digest covers the *content* of the baseline, not the file's formatting: a
pure re-indent of the JSON does not change it, but any value change does.

Usage::

    python scripts/verify_composite_fingerprint.py [--json]

Exit code 0 when the digest and byte count match the recorded values, 1
otherwise.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
GOLDEN = REPO / "tests" / "golden" / "report_fingerprints.json"

#: Recorded at the T12 final sign-off. Any change here is a baseline change and
#: must be reviewed, not silently accepted.
EXPECTED_DIGEST = "5607ca175b469c67dd4234e4b8795216e0a99d5dd3f3cbf7510346854138def8"
EXPECTED_BYTES = 15564


def canonical_bytes(path: Path = GOLDEN) -> bytes:
    """The canonical UTF-8 encoding described in the module docstring."""
    obj = json.loads(path.read_text(encoding="utf-8"))
    return json.dumps(obj, sort_keys=True, ensure_ascii=False).encode("utf-8")


def composite_digest(path: Path = GOLDEN) -> str:
    return hashlib.sha256(canonical_bytes(path)).hexdigest()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--json", action="store_true", help="emit a JSON summary")
    args = ap.parse_args(argv)

    data = canonical_bytes()
    digest = hashlib.sha256(data).hexdigest()
    ok = digest == EXPECTED_DIGEST and len(data) == EXPECTED_BYTES

    if args.json:
        print(json.dumps({
            "digest": digest,
            "bytes": len(data),
            "expected_digest": EXPECTED_DIGEST,
            "expected_bytes": EXPECTED_BYTES,
            "match": ok,
        }, indent=2))
    else:
        print(f"composite digest : {digest}")
        print(f"canonical bytes  : {len(data)}")
        print(f"expected digest  : {EXPECTED_DIGEST}")
        print(f"expected bytes   : {EXPECTED_BYTES}")
        print("RESULT           :", "MATCH" if ok else "MISMATCH")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
