#!/usr/bin/env python3
"""Plan the Ahrefs MCP reads of a GEO run and bound the API units they consume."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path
from typing import Any

# Keep sibling imports working when the interpreter does not put the script
# directory on sys.path (e.g. Windows Python with a ._pth file or -I/-P).
sys.path.insert(0, str(Path(__file__).resolve().parent))

from preflight_common import atomic_write_json, load_document, utc_now


MINIMUM_UNITS_PER_REQUEST = 50
# Window for lost links and for the comparable baseline totals.
BASELINE_DAYS = 90
# Fields requested per source with their documented per-row unit weights
# (Ahrefs MCP `doc` tool, checked on 2026-12-04).
SOURCE_READS: dict[str, dict[str, Any]] = {
    "AH-BL": {
        "tool": "site-explorer-all-backlinks",
        "limit_key": "max_backlink_rows",
        "parameters": {"mode": "subdomains", "aggregation": "1_per_domain", "order_by": ["domain_rating_source:desc"]},
        "select": {name: 1 for name in (
            "url_from", "url_to", "anchor", "link_type", "is_dofollow", "is_nofollow", "is_sponsored", "is_ugc",
            "domain_rating_source", "url_rating_source", "root_name_source", "languages", "first_seen_link",
            "last_seen", "is_lost",
        )},
    },
    "AH-RD": {
        "tool": "site-explorer-referring-domains",
        "limit_key": "max_refdomain_rows",
        "parameters": {"mode": "subdomains", "order_by": ["domain_rating:desc"]},
        "select": {name: 1 for name in (
            "domain", "domain_rating", "links_to_target", "dofollow_links", "first_seen", "last_seen", "is_spam",
        )},
    },
    "AH-BB": {
        "tool": "site-explorer-broken-backlinks",
        "limit_key": "max_broken_rows",
        "parameters": {"mode": "subdomains", "aggregation": "similar_links", "order_by": ["domain_rating_source:desc"]},
        "select": {name: 1 for name in (
            "url_from", "url_to", "anchor", "http_code_target", "is_dofollow", "domain_rating_source",
            "url_rating_source", "root_name_source", "languages", "first_seen_link", "last_seen",
        )},
    },
}
# Aggregates for the comparable baseline of the volume and referring-domain factors.
SUPPORTING_READS = (
    {"source_code": "AH-BL", "tool": "site-explorer-backlinks-stats", "purpose": "current totals", "requests": 1, "units": MINIMUM_UNITS_PER_REQUEST},
    {"source_code": "AH-BL", "tool": "site-explorer-backlinks-stats", "purpose": "baseline totals", "requests": 1, "units": MINIMUM_UNITS_PER_REQUEST},
    {"source_code": "AH-RD", "tool": "site-explorer-refdomains-history", "purpose": "monthly history", "requests": 1, "units": 2 * MINIMUM_UNITS_PER_REQUEST},
)


def request_units(rows: int, weight: int) -> int:
    return max(MINIMUM_UNITS_PER_REQUEST, rows * weight)


def build_plan(
    limits: dict[str, int], live_refdomains: int | None, units_available: int | None, confirmed: bool
) -> dict[str, Any]:
    created_at = utc_now()
    baseline_date = (dt.date.fromisoformat(created_at[:10]) - dt.timedelta(days=BASELINE_DAYS)).isoformat()
    reads = []
    expected_total: int | None = 0
    upper_total = 0
    for source_code, read in SOURCE_READS.items():
        limit = limits[read["limit_key"]]
        weight = sum(read["select"].values())
        # Backlinks are one per referring domain; the number of broken links is not known in advance.
        if source_code == "AH-BB" or live_refdomains is None:
            expected_rows = None
        else:
            expected_rows = min(limit, live_refdomains)
        upper = request_units(limit, weight)
        expected = None if expected_rows is None else request_units(expected_rows, weight)
        upper_total += upper
        expected_total = None if expected is None or expected_total is None else expected_total + expected
        parameters = {**read["parameters"], "limit": limit}
        if source_code != "AH-BB":
            parameters["history"] = f"since:{baseline_date}"
        reads.append({
            "source_code": source_code,
            "tool": read["tool"],
            "parameters": parameters,
            "select": list(read["select"]),
            "units_per_row": weight,
            "expected_rows": expected_rows,
            "unit_bounds": {"expected": expected, "upper": upper},
        })
    supporting = sum(item["units"] for item in SUPPORTING_READS)
    upper_total += supporting
    return {
        "plan_type": "ahrefs_unit_plan",
        "schema_version": 1,
        "created_at": created_at,
        "baseline_date": baseline_date,
        "transport": "mcp",
        "limits": dict(limits),
        "live_refdomains": live_refdomains,
        "reads": reads,
        "supporting_reads": [dict(item) for item in SUPPORTING_READS],
        "total_unit_bounds": {
            "expected": None if expected_total is None else expected_total + supporting,
            "upper": upper_total,
        },
        "units_available": units_available,
        "confirmed_by_user": confirmed,
        "assumptions": [
            "Ahrefs bills per returned row and selected field, with a minimum of 50 units per request.",
            "The preflight probes are separate one-row reads and are not part of these bounds.",
            "A null expected value is intentional: the number of rows is not known before the read.",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True, type=Path, help="Normalized audit config of the run")
    parser.add_argument("--live-refdomains", type=int, help="live_refdomains from site-explorer-backlinks-stats")
    parser.add_argument("--units-available", type=int, help="Remaining units from subscription-info-limits-and-usage")
    parser.add_argument("--confirmed", action="store_true", help="Set only after the user approved these bounds")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        for value in (args.live_refdomains, args.units_available):
            if value is not None and value < 0:
                raise ValueError("Counts must not be negative")
        plan = build_plan(load_document(args.config)["ahrefs"], args.live_refdomains, args.units_available, args.confirmed)
        atomic_write_json(args.output.resolve(), plan)
        print(json.dumps({
            "status": "PASS",
            "units": plan["total_unit_bounds"],
            "units_available": plan["units_available"],
            "confirmed_by_user": plan["confirmed_by_user"],
            "output": str(args.output.resolve()),
        }, sort_keys=True))
        return 0
    except (OSError, ValueError, KeyError, RuntimeError) as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
