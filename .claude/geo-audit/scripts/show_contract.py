#!/usr/bin/env python3
"""Print only the part of the large GEO contracts that is needed right now."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

import yaml


CONTRACT_DIR = Path(__file__).resolve().parents[1] / "contracts"
FILES = {"catalog": ("factor-catalog.yaml", "factors"), "policy": ("scoring-matrix.yaml", "rules")}


def load(contract: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Return the contract's global sections and its per-factor entries."""
    name, key = FILES[contract]
    value = yaml.safe_load((CONTRACT_DIR / name).read_text(encoding="utf-8"))
    entries = value.pop(key)
    return value, entries


def select(entries: list[dict[str, Any]], block: str | None, factors: list[str]) -> list[dict[str, Any]]:
    if block:
        return [item for item in entries if item["factor_id"].startswith(block)]
    by_id = {item["factor_id"]: item for item in entries}
    unknown = [factor for factor in factors if factor not in by_id]
    if unknown:
        raise ValueError(f"Unknown factor IDs: {', '.join(unknown)}")
    return [by_id[factor] for factor in factors]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("contract", choices=sorted(FILES))
    scope = parser.add_mutually_exclusive_group(required=True)
    scope.add_argument("--globals", action="store_true", help="everything except the per-factor entries")
    scope.add_argument("--list", action="store_true", help="factor IDs only")
    scope.add_argument("--block", choices=["T", "B", "C", "S", "O", "M"])
    scope.add_argument("--factor", nargs="+")
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        header, entries = load(args.contract)
        if args.list:
            print(" ".join(item["factor_id"] for item in entries))
            return 0
        value = header if args.globals else select(entries, args.block, args.factor or [])
        print(yaml.safe_dump(value, allow_unicode=True, sort_keys=False, width=120), end="")
        return 0
    except (OSError, ValueError, yaml.YAMLError) as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
