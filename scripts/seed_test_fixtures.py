#!/usr/bin/env python3
"""Seed the frozen test fixtures into ``.cache`` from version-controlled data.

Why this exists
---------------
The recorded 20261123 benchmark snapshot is the input the BANK-P0,
status-matrix, provenance and determinism suites assert against. ``.cache`` is
git-ignored, so a pristine checkout has none of it, and those suites either fail
loudly (correctly) or - worse - silently reach for live network data.

This script closes that gap without violating any of the rules the audit set:

* It reads **only** ``tests/fixtures/frozen_20261123/``. It never reads the
  developer's ``.cache``, so a machine with a stale or edited cache cannot
  influence what CI verifies.
* It never fetches from the network. There is no provider import here at all.
* It never regenerates a snapshot. Bytes are copied verbatim from the versioned
  fixture, and every byte is checked against ``MANIFEST.json`` before and after.
* It never overwrites an existing file that differs. A divergent target aborts
  the run rather than being silently replaced: the developer's cache is theirs,
  and a mismatch is evidence of drift that someone needs to look at.

Usage
-----
    python scripts/seed_test_fixtures.py            # seed (idempotent)
    python scripts/seed_test_fixtures.py --check    # verify only, no writes
    python scripts/seed_test_fixtures.py --verify-only
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
FIXTURE_ROOT = REPO_ROOT / "tests" / "fixtures" / "frozen_20261123"
MANIFEST = FIXTURE_ROOT / "MANIFEST.json"
CACHE_ROOT = REPO_ROOT / ".cache"


class FixtureError(RuntimeError):
    """A fixture is missing, corrupt, or would overwrite divergent data."""


def load_manifest() -> dict:
    if not MANIFEST.exists():
        raise FixtureError(f"manifest not found: {MANIFEST}")
    try:
        return json.loads(MANIFEST.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise FixtureError(f"manifest is not valid JSON: {exc}") from exc


def verify_source(manifest: dict) -> list[tuple[Path, Path, str]]:
    """Check every fixture against the manifest; return (src, dst, sha) tuples.

    Verifying the source *before* touching the cache means a corrupt checkout
    fails with nothing half-seeded.
    """
    triples = []
    for entry in manifest["files"]:
        rel = entry["path"]
        src = FIXTURE_ROOT / rel
        if not src.exists():
            raise FixtureError(f"missing fixture: {src}")
        digest = hashlib.sha256(src.read_bytes()).hexdigest()
        if digest != entry["sha256"]:
            raise FixtureError(
                f"fixture hash mismatch for {rel}: manifest says "
                f"{entry['sha256'][:16]}..., file is {digest[:16]}..."
            )
        if src.stat().st_size != entry["bytes"]:
            raise FixtureError(
                f"fixture size mismatch for {rel}: manifest {entry['bytes']} "
                f"!= {src.stat().st_size}"
            )
        triples.append((src, CACHE_ROOT / rel, entry["sha256"]))
    return triples


def verify_targets(triples) -> list[str]:
    """Return a list of problems found in already-seeded cache files."""
    problems = []
    for _src, dst, sha in triples:
        if not dst.exists():
            problems.append(f"absent: {dst.relative_to(CACHE_ROOT)}")
        elif hashlib.sha256(dst.read_bytes()).hexdigest() != sha:
            problems.append(f"divergent: {dst.relative_to(CACHE_ROOT)}")
    return problems


def seed(triples) -> tuple[int, int]:
    """Copy fixtures into the cache. Never overwrite a divergent file."""
    written = skipped = 0
    for src, dst, sha in triples:
        dst.parent.mkdir(parents=True, exist_ok=True)
        if dst.exists():
            existing = hashlib.sha256(dst.read_bytes()).hexdigest()
            if existing == sha:
                skipped += 1
                continue
            raise FixtureError(
                f"refusing to overwrite {dst}: existing file differs from the "
                "frozen fixture. Move it aside if it is stale, or investigate "
                "why the cache drifted."
            )
        shutil.copyfile(src, dst)
        written += 1
    return written, skipped


def verify_after(triples) -> None:
    problems = verify_targets(triples)
    if problems:
        raise FixtureError(
            "post-seed verification failed:\n  " + "\n  ".join(problems)
        )


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--check", action="store_true",
        help="verify only; do not write anything",
    )
    parser.add_argument(
        "--verify-only", action="store_true",
        help="alias for --check",
    )
    args = parser.parse_args(argv)
    check_only = args.check or args.verify_only

    try:
        manifest = load_manifest()
        triples = verify_source(manifest)
        print(
            f"manifest: {manifest['snapshot_id']} - "
            f"{len(triples)} files, {manifest['total_bytes']} bytes"
        )
        if check_only:
            problems = verify_targets(triples)
            if problems:
                print("cache does NOT match the frozen fixtures:", file=sys.stderr)
                for p in problems:
                    print(f"  {p}", file=sys.stderr)
                return 1
            print("cache matches the frozen fixtures")
            return 0
        written, skipped = seed(triples)
        verify_after(triples)
        print(f"seeded: {written} written, {skipped} already correct")
        return 0
    except FixtureError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
