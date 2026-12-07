# Factor methods, block M

Code: `scripts/analysis/factors_m.py`. Block M checks the arithmetic and the scope of
the SISTRIX, Google generative AI and sentiment inputs. It does not rate the
values. Observed counts, shares and trends are stored in the evidence for later
use. Change the code, this file and the tests together.

## How a factor is built

- A factor runs named checks. A failed check is an affected unit.
- `validation_error_count` is the number of failed checks, `partial_record_rate`
  the share of records that lack a field most records of the same table carry.
- Exception M13: the units are calendar days of the window; its metrics follow the
  catalog (`valid_daily_points`, `scope_break_count`, `missing_day_rate`).
- Evidence cites one artifact per factor, the one of its first source.

## Run settings

| Key | Meaning |
|---|---|
| `country`, `configured_models` | scope of the audit as configured |
| `own_domains`, `own_brand` | for owned-source share (M11) and own-brand variants (M06) |
| `trend_window_days` | length of the M13 window, ending on the last day of the series |

Inputs: `export_*.ndjson` files from `analysis-inputs.sql`. The overview rows of
`geo_sistrix_overview` hold one row per scope (`brand_all_models`,
`domain_all_models`, `combined_all_models`) with the raw response.

## Checks

| Factor | Checks |
|---|---|
| M01, M02, M03 | model counts and country counts add up to the total; counts are non-negative integers; only the configured country; configured models have rows. M03 also reports the other two totals; their relation is undocumented and not checked |
| M04 | model counts add up; the model list equals the overview models; prompt and source records use only configured models; prompt records per model equal the overview count |
| M05 | country counts add up; prompt and source records carry only the configured country |
| M06 | every record has a name; records belong to the scope. Own-brand variants and duplicates are removed by name normalisation and reported, not counted as errors |
| M07 | prompt texts are unique; records equal the overview count and the latest daily count; every record has an answer |
| M08 | every source has a valid URL; URLs are unique; hosts, domains and URLs are consistent |
| M09 | `amount` numeric and non-negative; amounts per domain add up to the total |
| M10 | `prompt_count` is a non-negative integer and not above the scope's prompt count. Records with an amount below their prompt count are listed, not failed |
| M11 | record and amount denominators are not zero; owned share is not above the total |
| M12 | denominators not zero; top-1, top-5 and top-10 shares lie between 0 and 1 for amount and prompt count at URL, host and domain level |
| M13 | days of the window without a value; scope breaks of the requested scope |
| M14 | daily total equals country total and device total; impressions non-negative; click rate matches clicks and impressions |
| M15 | country and device totals equal the daily total; no page above the total; every page row has a page. Page rows may add up to more than the total |
| M16 | the displayed score equals (praise − criticism) / (praise + criticism), rounded; score in range |
| M17 | each displayed topic balance matches its counts; topic mentions do not exceed the overall mentions. The share of mentions outside the shown topics is the partial rate |

## Limits

The domain of a source is derived from its host (last two labels, with country
second-level exceptions). The scope break count cannot see a change of the tracked
prompt set. Counts are observed SISTRIX prompts, not all relevant user prompts.
