# Factor methods, block B

Code: `scripts/analysis/factors_b.py`. Block B describes how the brand appears in AI
answers (SISTRIX), in the SISTRIX sentiment snapshot and in the Google generative
AI export. Change code, this file and the tests together.

## Reviewed judgments

Rubric factors (B10, B13, B16) and the flags and scores of B14, B15 and B22 rest on
judgments of a reviewer, stored as `export_judgments_<factor>.ndjson` (one row per
unit). The code accepts a judgment only when

- its unit belongs to the factor's universe,
- the excerpt occurs in the source text of that unit (case and spacing aside),
- every score is 1, 0.5, 0 or null (not applicable), and every score below 1 has a
  written reason naming the missing part.

Units without a judgment count as not analysed and lower the coverage. The
reviewer reads only the answer text and the saved sentiment page. No site-declared
truth source exists unless `site_truth_available` is set; B17 stays not determined
and B15 marks every attribute as externally unverified.

## Settings

`brand_terms`, `competitor_names` (competitors of the SISTRIX list that count as
comparison partners), `sentiment_critical_topics`, `site_truth_available`, plus the
settings of the other blocks (`country`, `configured_models`, `baseline_date`, ...).

## Methods

| Factor | Measured |
|---|---|
| B01 | checks: country, scope of prompt and source records, brand and domain of the overview, brand of the sentiment page (mismatch when they fail). Warnings: other models in the overview, domain-only count differing from the daily series, platforms of the sentiment page, competitor read without domain |
| B02, B03, B04 | observed count of the configured models in the overview. Baseline: the daily series at the baseline date, used only when its latest value equals the overview count (identical scope); otherwise the change is left out |
| B06, B07 | configured models and countries with results |
| B08, B09, B11 | completeness of prompt and source records, non-empty answer text |
| B10 | reviewed rubric of brand-containing answers |
| B12, B13, B16 | competitor inventory (no grade); reviewed rubric of answers naming the brand and a competitor |
| B14 | reviewed flag: brand in the lead, among the first three list positions, or primary recommendation |
| B15 | themes of the sentiment page: excerpt (computed), external verification (marked), scope (reviewed), repetition across mentions and platforms (computed) |
| B17 | not determined without a site-declared truth source |
| B18, B20 | Wilson interval of the share of praise among praise plus criticism |
| B19 | not determined: the page shows no counts per platform |
| B21 | Wilson interval per displayed topic |
| B22 | weak themes and their share; critical ones judged by reviewer |
| B23 | displayed percentile |
| B24 | themes with platform, quote and typed sources; sources that seem to concern another company are listed |
| B25 | change of the combined daily series against the baseline date |
| B26 | Google generative AI impressions and the change of the last 28 days against the 28 days before |
| B27 | critical-cluster pages with at least one generative AI impression (normalized exact join) |
