# `data/imports/` Provenance Manifest

Every external dataset placed in `data/imports/` must be documented in [`MANIFEST.yaml`](./MANIFEST.yaml) before it can be imported into ArogyaPath.

## Fields in `MANIFEST.yaml`

### Auto-verified fields (do not edit manually unless regenerating)
- `file_name`: File basename inside `data/imports/`.
- `size_bytes`: Exact file size in bytes.
- `sha256`: SHA-256 checksum of the file.
- `last_modified`: File modification timestamp (UTC ISO-8601).
- `record_count`: Number of rows (CSV) or records (JSON).
- `fields`: Column headers (CSV) or object keys (JSON).
- `data_description`: Short description of what the file contains.

### Human-verified provenance fields (`TO FILL`)
You or a teammate must replace **`TO FILL`** with verified provenance before running any import script:
- `source_name`: Official name of the publishing organisation or registry.
- `source_url`: Exact URL where the dataset was downloaded or published.
- `date_retrieved`: Date the file was downloaded (`YYYY-MM-DD`).
- `permission_or_licence`: Licence or permission terms (e.g. `ODbL`, `Government Open Data`, `Public portal`).
- `collected_by`: Name or handle of the teammate who retrieved the file.
- `notes`: Any caveats, filtering, or manual steps applied.

## Import Enforcement & `--allow-unknown-source`
- By default, import scripts **refuse to run** on any file in `data/imports/` that still has `TO FILL` (or empty) provenance fields.
- Passing `--allow-unknown-source` overrides this block for local testing only and labels every imported record from that file as **`Source unknown`** in the app and in `data_quality_report.md`.
