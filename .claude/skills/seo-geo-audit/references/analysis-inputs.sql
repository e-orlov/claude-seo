-- Export the staged tables of one run as inputs of scripts/analysis/run_factors.py.
-- Replace {run_id} and {dir} (forward slashes, existing directory), then run through the DuckDB MCP.
COPY (SELECT * FROM geo_sf_urls WHERE run_id = '{run_id}') TO '{dir}/urls.ndjson' (FORMAT JSON);
COPY (SELECT * FROM geo_url_clusters_horizontal WHERE run_id = '{run_id}') TO '{dir}/clusters_horizontal.ndjson' (FORMAT JSON);
COPY (SELECT * FROM geo_url_clusters_vertical WHERE run_id = '{run_id}') TO '{dir}/clusters_vertical.ndjson' (FORMAT JSON);
COPY (SELECT * FROM geo_url_cluster_memberships WHERE run_id = '{run_id}') TO '{dir}/memberships.ndjson' (FORMAT JSON);
COPY (SELECT run_id, normalized_page_url, extracted_fields_json FROM geo_html_raw WHERE run_id = '{run_id}') TO '{dir}/html_raw.ndjson' (FORMAT JSON);
COPY (SELECT run_id, normalized_page_url, extracted_fields_json FROM geo_html_rendered WHERE run_id = '{run_id}') TO '{dir}/html_rendered.ndjson' (FORMAT JSON);
COPY (SELECT * FROM geo_html_parity WHERE run_id = '{run_id}') TO '{dir}/html_parity.ndjson' (FORMAT JSON);
COPY (SELECT * EXCLUDE (audits_json) FROM geo_psi_lab WHERE run_id = '{run_id}') TO '{dir}/psi.ndjson' (FORMAT JSON);
COPY (SELECT * EXCLUDE (response_json) FROM geo_gsc_url_inspection WHERE run_id = '{run_id}') TO '{dir}/gsc_inspection.ndjson' (FORMAT JSON);
COPY (SELECT * FROM geo_gsc_page_query WHERE run_id = '{run_id}') TO '{dir}/export_gsc_page_query.ndjson' (FORMAT JSON);
COPY (SELECT run_id, page_url, impressions FROM geo_gsc_search_analytics WHERE run_id = '{run_id}') TO '{dir}/export_gsc_pages.ndjson' (FORMAT JSON);
COPY (SELECT run_id, page_url FROM geo_gsc_gai WHERE run_id = '{run_id}' AND page_url IS NOT NULL) TO '{dir}/export_gai_pages.ndjson' (FORMAT JSON);
COPY (SELECT * FROM geo_sistrix_overview WHERE run_id = '{run_id}') TO '{dir}/export_sx_overview.ndjson' (FORMAT JSON);
COPY (SELECT * FROM geo_sistrix_models WHERE run_id = '{run_id}') TO '{dir}/export_sx_models.ndjson' (FORMAT JSON);
COPY (SELECT * FROM geo_sistrix_competitors WHERE run_id = '{run_id}') TO '{dir}/export_sx_competitors.ndjson' (FORMAT JSON);
COPY (SELECT run_id, row_id, brand, domain, country, llm_model, prompt_text, answer_text IS NOT NULL AND answer_text <> '' AS has_answer FROM geo_sistrix_prompts WHERE run_id = '{run_id}') TO '{dir}/export_sx_prompts.ndjson' (FORMAT JSON);
COPY (SELECT * FROM geo_sistrix_prompt_counts WHERE run_id = '{run_id}') TO '{dir}/export_sx_prompt_counts.ndjson' (FORMAT JSON);
COPY (SELECT * EXCLUDE (response_json) FROM geo_sistrix_sources WHERE run_id = '{run_id}') TO '{dir}/export_sx_sources.ndjson' (FORMAT JSON);
COPY (SELECT * FROM geo_gsc_gai WHERE run_id = '{run_id}') TO '{dir}/export_gsc_gai.ndjson' (FORMAT JSON);
COPY (SELECT * FROM geo_sistrix_sentiment WHERE run_id = '{run_id}') TO '{dir}/export_sentiment.ndjson' (FORMAT JSON);
COPY (SELECT * FROM geo_ahrefs_backlinks WHERE run_id = '{run_id}') TO '{dir}/export_ah_backlinks.ndjson' (FORMAT JSON);
COPY (SELECT * FROM geo_ahrefs_refdomains WHERE run_id = '{run_id}') TO '{dir}/export_ah_refdomains.ndjson' (FORMAT JSON);
COPY (SELECT * FROM geo_ahrefs_broken WHERE run_id = '{run_id}') TO '{dir}/export_ah_broken.ndjson' (FORMAT JSON);
COPY (SELECT * FROM geo_dejan_agents WHERE run_id = '{run_id}') TO '{dir}/agents.ndjson' (FORMAT JSON);
