#!/usr/bin/env python3
"""Sync declarative provider/policy catalogs from packages/provider-rules into apps/extension/src/data."""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = ROOT / "packages" / "provider-rules"
DST_DIR = ROOT / "apps" / "extension" / "src" / "data"
FILES = ("providers.json", "policy-presets.json")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check",
        action="store_true",
        help="Fail with non-zero status if extension copies are out of sync.",
    )
    args = parser.parse_args()

    DST_DIR.mkdir(parents=True, exist_ok=True)
    drifted: list[str] = []

    for filename in FILES:
        src = SRC_DIR / filename
        dst = DST_DIR / filename
        if args.check:
            if not dst.exists() or dst.read_bytes() != src.read_bytes():
                drifted.append(filename)
        else:
            shutil.copy2(src, dst)
            print(f"Synced {filename} -> {dst.relative_to(ROOT)}")

    if args.check:
        if drifted:
            print(
                f"ERROR: Out-of-sync catalog files in apps/extension/src/data: {', '.join(drifted)}. "
                "Run `python3 scripts/sync_provider_rules.py`.",
                file=sys.stderr,
            )
            sys.exit(1)
        print("OK: provider-rules and extension catalogs are in sync.")


if __name__ == "__main__":
    main()
