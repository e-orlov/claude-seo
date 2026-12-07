---
name: seo-report-generator
description: >
  Generates SEO audit reports as landscape A4 Word documents (.docx) using the
  generic report_renderer. Derives document structure, section order, table columns
  and cell content from the preceding analysis — no fixed templates, no hardcoded
  columns, no client data in shared infrastructure.
user-invocable: true
argument-hint: "[topic]"
license: MIT
metadata:
  version: "4.4.0"
  category: seo-reporting
---

# SEO Report Generator

## Purpose

Convert confirmed SEO audit findings into a ready-to-deliver landscape A4 Word document.

This skill produces a **standalone Python script** that imports `report_renderer` and
calls `render(CFG, SECTIONS)`. When executed, it writes a `.docx` file to the path
resolved by `resolve_output_path(CFG)`.

After writing the script, execute it immediately with `python <script_path>` and confirm
the saved path printed to stdout.

---

## Where the script lives

Every generated script is saved to:

```
clients/<domain>/<date_slug>/work/<report_name>_<date_slug>.py
```

Example:
```
clients/example.com/2026-06/work/hreflang_diagnose_2026-06.py
```

The script is an audit artifact — it belongs to the specific audit, not to the project root.

**Never write report scripts to the project root.**

The infrastructure lives in the same directory as this skill:
```
.claude/skills/seo-report-generator/
  docx_helpers.py      ← stable — colors, helpers, setup_document()
  report_config.py     ← stable — output path resolution
  report_renderer.py   ← stable — generic renderer
```

---

## Mandatory Report Mockup (blocking gate)

**Before generating a report, show the user a mockup and wait for explicit approval.**
A question such as "is the task clear?" is answered with the mockup, not with a finished report.

The mockup is shown in the chat and lists:

1. Sections, in order
2. Tables per section, with their columns
3. Row granularity of every table (per file type, per cluster, per URL), including the
   final Handlungsempfehlungen table
4. The percentage base and the resulting priority colors (see "Priority and color rule")
5. The URL set the report covers: counts per file type and status or issue type,
   reconciled against the totals of the source data, with every exclusion and its reason
6. For every diagnosis: the page and the quoted sentence that will stand in "Quellen" (see
   "Sources rule"), and the findings left out because no such page exists

Evidence registration and the report script start only after the approval. If the
structure or the URL set changes afterwards, show the changed mockup again.

---

## One folder per report

Each report and the exports that belong to it are saved together in their own folder,
named after `CFG["report_name"]`:

```
clients/<domain>/<date_slug>/output/<report_name>/
  <report_name>_<date_slug>.docx
  <export files of this report>
```

- Nothing is saved directly into `output/`. The user must not have to sort files by hand.
- The renderer creates the folder. Get the same folder for exports with
  `resolve_report_dir(CFG)` from `report_config`; do not build the path by hand.
- An export that two reports need is saved into both folders.

---

## Mandatory Pre-Script Evidence Registration (blocking gate)

**This step must be completed before writing a single line of SECTIONS.**

Do not skip this step. Do not defer it to the pre-save checklist.

### Procedure

1. **Read `clients/evidence_registry.md`** — establish the current highest E-NNN.

2. **Enumerate every observation** that will become an Evidenz cell in the script.
   Go through every planned table row, one by one.
   Write out the list in plain text: observation → intended evidence reference.

3. **For each observation, ask: does a registered E-NNN exist whose description
   accurately and specifically covers this observation?**
   A match requires that the registered description names the same fact, metric, and URL
   count as the cell. "Close enough" or "related topic" is not a match.

4. **If no accurate match exists: register the new entry in `clients/evidence_registry.md`
   immediately** — before writing the script. Assign the next available ID.

5. **Only after all observations have a registered, accurate E-NNN** — write the script.

### What counts as a mismatch (do not recycle these)

- The registered description names a different metric (e.g., keyword presence vs. customer claim)
- The registered description names a different URL count or scope
- The registered description covers a related but distinct observation
- The only reason to use an ID is that it was the most recently assigned one

### Why this is a blocking gate, not a checklist item

Checklist items are verified after writing. This step must happen before writing,
because a wrong ID written into SECTIONS propagates into the registry update, the
evidence ledger, and the final .docx — all of which are hard to audit retroactively.

---

## Non-Negotiable Script Structure

Every generated script has exactly this structure — nothing else:

```python
# ══════════════════════════════════════════════════════════════════════════════
# SECTION 1 — CFG + SECTIONS
# Generated by Claude after analysis and confirmed with the user.
# All values are derived from the current audit's source files.
# No value may be invented, assumed from prior knowledge, or carried over
# from a previous audit without re-verification against the current data.
# ══════════════════════════════════════════════════════════════════════════════

CFG = {
    "domain":        "<domain>",
    "report_title":  "<ReportTitle>",
    "report_name":   "<report_name_stem>",
    "date_label":    "<MonthYear>",
    "date_slug":     "<YYYY-MM>",
    "data_sources":  "<source description>",
    "subtitle":      "<subtitle line for page 1>",
    "baseline":      0,      # indexable HTML URL count — from the current audit's crawl data
    "output_dir":    None,   # None = auto-resolve; only set if user specifies a path
}

SECTIONS = [
    # Populated by Claude from analysis results confirmed with the user.
    # Structure and column definitions are derived from the analysis,
    # not from fixed templates.
]

# ══════════════════════════════════════════════════════════════════════════════
# SECTION 2 — RENDER CALL (always identical)
# ══════════════════════════════════════════════════════════════════════════════

from report_renderer import render
render(CFG, SECTIONS)
```

---

## How to populate SECTIONS

### Block types

All supported block types. Use only these — the renderer raises an error on unknown types.

**Heading:**
```python
{"type": "heading", "text": "1.  Datenbasis", "level": 1}
{"type": "heading", "text": "2a.  Sub-section", "level": 2}
```
- `level=1`: always page break before, NAVY 13pt
- `level=2`: no page break, DBLUE 11pt

**Body text:**
```python
{"type": "bt", "text": "Freitext-Kommentar zum vorangegangenen Cluster..."}
```

**Note / caption:**
```python
{"type": "note", "text": "Basis: Screaming Frog Crawl Juni 2026. Scope: indexierbare HTML-URLs."}
```

**Spacer:**
```python
{"type": "spacer"}
```

**Table:**
```python
# SRC_A, SRC_B, SRC_C: lists of {"title", "url", "quote"}, see "Sources rule"
{
    "type":    "table",
    "columns": ["Col A", "Col B", "Col C", "Quellen", "Evidenz"],
    "widths":  [4.5, 5.0, 6.1, 6.0, 4.5],
    "rows": [
        {"bg": "LRED",   "cells": ["val1", "val2", "val3", SRC_A, "E-101 | file.csv | field"]},
        {"bg": "LORANGE", "cells": ["val4", "val5", "val6", SRC_B, "E-102 | file.csv | field"]},
        {"bg": "LYELL",  "cells": ["val7", "val8", "val9", SRC_C, "E-103 | file.csv | field"]},
    ],
    "summary": {"bg": "NAVY", "cells": ["Gesamt", "...", "...", "", "E-101, E-102, E-103 | file.csv"]},
}
```

---

## Rules for CFG

- `baseline` must come from the current audit's crawl data (indexable HTML URL count, e.g. a count query on the staged crawl table).
  If not yet available: stop, do not default to any number, ask the user.
- `output_dir`: leave as `None` unless the user explicitly provides a path.
- No hardcoded absolute paths anywhere in the script.

---

## Rules for SECTIONS

### Derivation rule

Column definitions, section order, cluster groupings and table structure are all
**derived from the analysis**, not from fixed templates.

After clustering and analysis, Claude decides:
- which sections the report needs
- what columns each table requires
- how many rows each table has

This means: two reports on the same topic may have different table structures
if the data warrants it. These decisions are shown in the report mockup and approved
before generation.

### Percentage rule

Every table that counts affected URLs shows both the number and the percentage in each
count cell, e.g. `38 (5,0 %)`. State the base above the table. The default base is all
URLs of the same file type in the audited URL set (all HTML URLs = 100 %, all PDF
URLs = 100 %).

### Column consistency rule

Tables of the same kind within a report use the same set of columns in the same order
(e.g. all cluster tables, all breakdown tables). A column does not appear in one of them
and disappear in the next.

### Value formatting rule

**All cell values must be pre-formatted strings before being written into `cells`.**

The renderer does no calculations. Every value that requires formatting must be
pre-computed by the script before writing it into `cells`.

You may use `pct()` from `docx_helpers` to format percentage values — call it
in the script body before assigning to `cells`, not inside the list literal:

```python
from docx_helpers import pct

# Correct — pre-formatted before assignment
count = 1180
baseline = 4866
"cells": [pct(count, baseline), "Hoch", "E-101 | internal.csv | count"]
# → "1180 (24,2 % von 4866 URLs)"

# Also correct — inline f-string
"cells": [f"{count} ({count/baseline*100:.1f} % von {baseline} URLs)", "Hoch", "E-101 | internal.csv | count"]
```

This applies to all computed values:
- percentage calculations via `pct(n, baseline)` or inline f-string
- date formatting
- number formatting with thousands separators
- any derived labels

### Handlungsempfehlung placement rule

Recommendations go into one separate table in the final "Handlungsempfehlungen" section.
Findings tables carry no "Handlungsempfehlung" column. (Summary reports follow their own
column structure, see below.)

- The row granularity (e.g. one row per file type, per cluster or per issue) is agreed in
  the report mockup.
- "Handlungsempfehlung" stands before "Quellen" and "Evidenz".
- Give it enough width for readable text; the table total stays ≈ 26.1 cm.

Column order:
```
[content columns...] | Handlungsempfehlung | Quellen | Evidenz
```

### Sources rule ("Quellen" column)

Every diagnosis links to an authoritative page that explicitly names the state as a problem
or requires the opposite state. Evidenz proves that the state exists on this site; Quellen
shows who says that it is bad.

- A diagnosis row is every row with a priority colour (`LRED`, `LORANGE`, `LYELL`). Its table
  has the column **"Quellen"** directly before "Evidenz"; the renderer fails without it.
- The cell is a list: `[{"title": "...", "url": "https://...", "quote": "..."}]`. The renderer
  writes a clickable link and the quote.
- Authoritative: documentation of the search engine or platform (Google, Bing), standards bodies
  (W3C), official government style guides. Agency blogs, tool vendors and correlation studies
  do not count on their own. Research papers may be added; a vendor opinion only when the user
  asks for it, with "(Branchenmeinung)" in the title and next to an authoritative source.
- Open the page and copy the quote verbatim. A page that only describes the topic does not count.
  Never quote from memory or from a search result snippet. Reading these documentation pages is
  not a website data source and is allowed.
- No such page: the finding does not go into the report. Name it to the user in the chat.
- A source covers the state, not the priority limits of this skill; do not present them as its.
- For GEO factors the checked entries are in `.claude/geo-audit/contracts/factor-sources.yaml`;
  reuse an entry when the diagnosis is the same.

### Evidence rule

Every table must have a final column named **"Evidenz"**.

Format for every evidence cell:
```
"E-NNN | <source_file> | <field or calculation>"
```

Several registered evidence entries for one observation are comma-separated:
`"E-318, E-319 | <source_file> | <field or calculation>"`.

The Issue ID is **not** written into the Evidenz cell. It lives in
`clients/evidence_registry.md`, in the row of the cited E-NNN.

Examples:
- `"E-101 | internal_redirection_(3xx)_inlinks.csv | count(Destination URL)"`
- `"E-204 | pyroweb.de-link-intersect.csv | DR >= 30, intersect=0"`
- `"E-318, E-319 | hreflang.csv | missing return link, rows 14-47"`

Never leave the Evidenz cell blank or use a string without a registered E-NNN.

### Issue ID format

Issue IDs follow `<AREA>-NNN` with a hyphen, e.g. `TECH-001`, `LINK-002`,
`RANK-003`. Optional sub-findings add a lowercase letter (`RANK-003a`).
Older registry rows without a hyphen (`ITECH001`, `IA11Y001`) and legacy `SRC…` /
`SITE-…` rows stay as they are — do not rename them. Use the hyphenated form
for every new Issue ID.

### Priority and color rule

The priority of a finding is set by the share of affected URLs, measured against the base
from the "Percentage rule". The number of inlinks does not change the priority.

| Share of affected URLs | Priority | `bg`      | Color  |
|------------------------|----------|-----------|--------|
| more than 5 %          | Kritisch | `LRED`    | red    |
| 1 % to 5 % (inclusive) | Hoch     | `LORANGE` | orange |
| less than 1 %          | Mittel   | `LYELL`   | yellow |

- Compare the unrounded share with the limits.
- The limits are percentages only; there is no minimum URL count.
- A finding without a URL count (e.g. a domain-wide setting) counts as 100 % of URLs
  affected and is therefore Kritisch.
- Apply the colors the same way in every findings table.
- Exactly three levels. There is no low priority ("Niedrig"). No custom hex colors, no
  gradients. `LGREY` and `LGREEN` are not priorities.
- Source tables ("Datenbasis") use `WHITE` / `LGREY` as neutral backgrounds; summary and
  total rows use `NAVY`.
- State the limits once in a note below the first colored table.

---

## Document structure rules

### Default section order

The default structure is:

| # | Heading | Content |
|---|---------|---------|
| Title block | — | Handled by `setup_document(CFG)` — no block needed |
| 1 | Datenbasis | Source table: Quelle \| Stand \| Scope \| Limitierung (+ any relevant columns) |
| 2 | Zusammenfassung der Kernergebnisse | Color-coded summary of all clusters/issues |
| 3 | Gesamturteil | Verdict table + bt() paragraph |
| 4+ | \<Issue cluster sections\> | One or more sections, structure derived from analysis |
| Last | Handlungsempfehlungen | Prioritized action plan |

**This structure is the default, not a fixed template.** Additional sections may be added
or existing sections omitted when the analysis warrants it — decided per chat and per
audit scope. The title block is always present. Section order is determined by the analysis.

All section headings use `"level": 1` (page break before).
Sub-sections within a section use `"level": 2` (no page break).

### Column width constraint

Total usable width = 29.7 − 1.8 − 1.8 = **26.1 cm**

The sum of `widths` in every table must be ≈ 26.1 cm.

```
Narrow:  0.5–1.5 cm   (numbering, short codes)
Short:   2.0–3.0 cm   (labels, severity)
Medium:  4.0–6.0 cm   (names, categories)
Long:    7.0–11.0 cm  (descriptions, findings)
Evidenz: 4.0–6.0 cm   (always last column)
```

---

## Pre-save checklist

- [ ] **Report mockup shown and explicitly approved** — report matches it
- [ ] Count cells show number and percentage; base stated above each table
- [ ] Row colors follow the "Priority and color rule" (> 5 % `LRED`, 1–5 % `LORANGE`, < 1 % `LYELL`)
- [ ] Tables of the same kind have identical columns; recommendations only in the final table
      (not for summary reports)
- [ ] **Mandatory Pre-Script Evidence Registration gate completed** — every Evidenz cell
      has a registered E-NNN whose description specifically and accurately covers that observation
- [ ] Script saved to `clients/<domain>/<date_slug>/work/` — not to project root
- [ ] All SECTIONS values derived from current audit data and confirmed with user
- [ ] Every table has an "Evidenz" column as last column
- [ ] Every diagnosis row has "Quellen" before "Evidenz"; each quote was checked on its page
- [ ] Every evidence cell: `"E-NNN | <file> | <field>"` (Issue ID stays in the registry)
- [ ] No E-NNN recycled for a different observation — each ID used only for the
      observation described in its registry entry
- [ ] All cell values are pre-formatted strings — no calculations in cells
- [ ] `baseline` in CFG from the current crawl data — not assumed
- [ ] `output_dir` is `None` unless user specified a path
- [ ] Report and all its exports are in `output/<report_name>/`, nothing directly in `output/`
- [ ] Column widths sum ≈ 26.1 cm per table
- [ ] Section order follows default or explicitly agreed structure for this audit
- [ ] `level=1` headings for main sections, `level=2` for sub-sections
- [ ] No Claude/tool attribution in footer (handled by `setup_document`)
- [ ] Render call is exactly: `from report_renderer import render` / `render(CFG, SECTIONS)`

---

## When to use this skill

Invoke when user asks to:
- generate, create or write a new SEO report `.docx`
- update or regenerate an existing report script
- add a new audit topic report
- generate a cross-topic summary report (see below)

Do NOT invoke for:
- analysis itself (run the analytical skill first; this skill only renders confirmed findings)
- data processing / pandas (stage and query data in DuckDB)
- GEO audits (`seo-geo-report-generator` renders those)

---

## Summary Reports ("ToDo-Zusammenfassung" / "High-Priority Cross-Report")

### Purpose

A summary report aggregates high-priority findings across all topic reports of a single
audit into one consolidated action list. It does not re-render the individual reports —
it adds a new synthesis layer on top of them.

### Data source: gen_*.py scripts, NOT the .docx files

Do **not** read the generated `.docx` files to extract findings. Reading tables from Word
documents via `python-docx` is fragile and order-dependent.

Instead, read all `gen_<topic>_<date_slug>.py` scripts in `clients/<domain>/<date_slug>/work/`.
These scripts contain the authoritative structured data behind every report:
- `CFG["report_title"]` → topic label
- `SECTIONS` rows with `"bg": "LRED"` or `"bg": "LORANGE"` → Kritisch / Hoch priority
  (scripts written before skill version 4.2.0 use `LYELL` for Hoch — check the script's
  priority cells before mapping)
- `cells` values → issue text, affected URL count, recommendation
- Last `cells` element (Evidenz column) → source evidence; the element before it → Quellen

### Extraction procedure

1. Glob all `gen_*.py` files in `work/` — exclude `gen_summary_*.py` to avoid recursion.
2. For each script, parse `SECTIONS` in Python (import or `ast.literal_eval` the data structure).
3. Collect all table rows where `bg in ("LRED", "LORANGE")`.
4. For each collected row, record:
   - `topic` from `CFG["report_title"]`
   - `issue_id` looked up in `clients/evidence_registry.md` via the first E-NNN of the Evidenz cell
   - `issue_text` from the first cell
   - `affected` from the cell that contains a number or percentage (typically cell 2 or 3)
   - `priority` from the cell containing "Kritisch" / "Hoch" / or derived from `bg`
   - `recommendation` from the corresponding Handlungsempfehlungen table row (matched by issue_id or topic)
   - `evidenz` from the last cell

5. Group by topic. Sort: Kritisch first, then Hoch. Within each group, preserve original row order.

### Practical note on parsing

The `gen_*.py` scripts are valid Python modules. The safest extraction approach is to
`exec()` the script body in a controlled namespace and read `CFG` and `SECTIONS` directly:

```python
import ast, pathlib

ns = {}
exec(pathlib.Path("gen_pagespeed_2026-06.py").read_text(encoding="utf-8"), ns)
cfg = ns["CFG"]
sections = ns["SECTIONS"]

high_rows = [
    (cfg["report_title"], row)
    for block in sections
    if block.get("type") == "table"
    for row in block.get("rows", [])
    if row.get("bg") in ("LRED", "LORANGE")
]
```

### Report name convention

The summary report script is named:

```
gen_summary_prio_<date_slug>.py
```

Output `.docx`:

```
clients/<domain>/<date_slug>/output/summary_prio/summary_prio_<date_slug>.docx
```

### Section structure for summary report

| Section | Content |
|---|---|
| 1. Grundlage / Quellen | Table: which gen_*.py files were read, topic, date |
| 2. Kritische Befunde | All LRED rows across all topics (omit if none) |
| 3. Befunde mit hoher Priorität | All LORANGE rows across all topics |
| 4. Handlungsempfehlungen | Consolidated action table, sorted by priority then topic |

Use `"level": 1` for all four sections.

### Column structure for summary table

```python
{
    "type": "table",
    "columns": ["Thema", "Issue", "Betroffene URLs", "Warum hohe Priorität", "Handlungsempfehlung", "Quellen", "Evidenz"],
    "widths":  [2.4, 4.5, 2.4, 4.2, 4.8, 5.4, 2.4],
    ...
}
```

Total must equal ≈ 26.1 cm. Adjust column widths to content — these are starting values.

### CFG for summary report

```python
CFG = {
    "domain":        "<domain>",
    "report_title":  "Audit-Zusammenfassung – Hohe Priorität",
    "report_name":   "summary_prio",
    "date_label":    "<MonthYear>",
    "date_slug":     "<YYYY-MM>",
    "data_sources":  "gen_*.py Audit-Scripts (<date_slug>) — <N> Themenreports",
    "subtitle":      "<N> Kritisch / Hoch-Befunde aus <M> Themenreports",
    "baseline":      <same as individual reports>,
    "output_dir":    None,
}
```

### Pre-save checklist additions for summary reports

- [ ] Source is `gen_*.py` scripts — not `.docx` files
- [ ] `gen_summary_*.py` excluded from source glob (no recursion)
- [ ] Every row traces back to an existing E-NNN (and its registry Issue ID) in an individual report
- [ ] `bg` in summary table matches original priority (LRED / LORANGE preserved)
- [ ] "Warum hohe Priorität" column contains a concise 1–2 sentence rationale
- [ ] No findings invented or inferred — strictly extracted from existing SECTIONS data
