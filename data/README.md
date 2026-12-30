# Data

Local data artifacts for development live here.

- `downloads/` holds raw source files fetched from SEC EDGAR, grouped by year.
- `markdown/` holds Docling-converted Markdown with the same year directories and a conversion manifest.
- Downloaded payloads are gitignored because the corpus can get large.
- Fetch a sample corpus with `uv run data/download.py` 
- Convert `.htm` filings with `uv run --project backend data/convert_html_to_markdown.py`.
  Existing Markdown files are preserved; pass `--overwrite` to regenerate them.
- Ingest the Markdown filings into Supabase/Postgres with
  `uv run --project backend python backend/ingest/ingest_markdown.py`.

The converter follows Docling's
[Python quickstart](https://docling-project.github.io/docling/getting_started/quickstart/)
and uses its [XBRL support](https://docling-project.github.io/docling/usage/supported_formats/)
for these SEC inline-XBRL `.htm` filings. It uses Docling's structured table
cells to avoid repeating merged cells and drops repeated table-of-contents page
headers. Referenced public taxonomies are loaded using SEC source URLs from the
download manifest.
