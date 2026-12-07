#!/usr/bin/env python3
"""Check reviewer judgments and write them as the block C inputs of run_factors.py.

The judgments live in `<judge-dir>/b*.py`, each defining `J`, a list of
(page_no, kind, volatility, dates, factors):
  dates   None or {"pub": visible publication date, "stale": verbatim excerpt that is out of date, "overdue": bool}
  factors {factor_id: {"s": [R1..R4], "x": verbatim excerpt, "r": reason for scores below 1}}
  scores  1, 0.5, 0, None (not applicable) or "auto" (computed by the code from crawl data)
`<inputs>/export_page_text.ndjson` holds the read text per `page_no`. Methods: references/factor-methods-c.md.
"""

from __future__ import annotations

import argparse
import glob
import json
import sys
import unicodedata
from collections import defaultdict
from pathlib import Path


def squash(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text).casefold().split())


def load(judge_dir: Path):
    for path in sorted(glob.glob(str(judge_dir / "b[0-9][0-9].py"))):
        namespace: dict = {}
        exec(compile(Path(path).read_text(encoding="utf-8"), path, "exec"), namespace)  # reviewer files are trusted project input
        yield from namespace["J"]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--judge-dir", required=True, type=Path)
    parser.add_argument("--inputs", required=True, type=Path)
    parser.add_argument("--reviewed-on", required=True, help="date of the review, YYYY-MM-DD")
    parser.add_argument("--check-only", action="store_true")
    args = parser.parse_args()
    pages = {r["page_no"]: r for r in map(json.loads, (args.inputs / "export_page_text.ndjson").read_text(encoding="utf-8").splitlines())}
    texts = {n: squash(r["text"]) for n, r in pages.items()}
    run_id = next(iter(pages.values()))["run_id"]
    problems, seen, count = [], set(), 0
    rubric: dict[str, list[dict]] = defaultdict(list)
    review = []
    for page, kind, volatility, dates, factors in load(args.judge_dir):
        if page in seen or page not in pages:
            problems.append(f"{page}: duplicate or unknown page")
            continue
        seen.add(page)
        url, dates = pages[page]["normalized_page_url"], dates or {}
        if dates.get("stale") and squash(dates["stale"]) not in texts[page]:
            problems.append(f"{page}: stale excerpt not found")
        review.append({"run_id": run_id, "unit_id": url, "page_no": page, "kind": kind, "volatility": volatility, "published": dates.get("pub"),
                       "stale_excerpt": dates.get("stale"), "overdue": bool(dates.get("overdue")), "reviewed_on": args.reviewed_on})
        for factor, j in factors.items():
            count += 1
            if squash(j["x"]) not in texts[page]:
                problems.append(f"{page} {factor}: excerpt not found: {j['x'][:60]}")
            if len(j["s"]) != 4 or any(s not in (1, 0.5, 0, None, "auto") for s in j["s"]):
                problems.append(f"{page} {factor}: bad scores {j['s']}")
            if any(isinstance(s, (int, float)) and s < 1 for s in j["s"]) and not j.get("r"):
                problems.append(f"{page} {factor}: score below 1 without reason")
            dims = [f"{factor}-R{i + 1}" for i in range(4)]
            scores = dict(zip(dims, j["s"]))
            rubric[factor].append({"run_id": run_id, "unit_id": url, "excerpt": j["x"], "scores": scores, "reviewed_on": args.reviewed_on,
                                   "reasons": {d: j["r"] for d, v in scores.items() if v in (0, 0.5)}})
    missing = sorted(set(pages) - seen)
    if missing:
        problems.append(f"pages without judgment file entry: {missing[:5]}")
    print(f"pages {len(seen)} judgments {count} problems {len(problems)}")
    for line in problems:
        print(line)
    if problems or args.check_only:
        return 1 if problems else 0
    for factor, rows in sorted(rubric.items()):
        (args.inputs / f"export_judgments_{factor.lower()}.ndjson").write_text(
            "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows), encoding="utf-8")
    (args.inputs / "export_page_review.ndjson").write_text("".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in review), encoding="utf-8")
    print({f: len(r) for f, r in sorted(rubric.items())})
    return 0


if __name__ == "__main__":
    sys.exit(main())
