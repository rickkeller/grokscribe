# GrokScribe

Local importer for one Grok official data export. It writes one Markdown note per local day. It does not sign in, download an export, or copy attachments.

If `docs/delivery/` exists, that folder is the private execution record. Do not copy it. In that checkout, a clean scan of `.` is not the export check.

The config path is positional. `--config` is not a flag. `state_path` is a SQLite file (`state.sqlite3`).

```bash
git clone https://github.com/rickkeller/grokscribe
cd grokscribe
uv sync
uv run grokscribe config.yaml
```

## Configuration

```yaml
archive_root: /path/to/vault
state_path: /path/to/grokscribe-state/state.sqlite3
timezone: America/New_York
archive_redaction: false
sources:
  - id: grok
    export_path: /path/to/prod-grok-backend.json
    enabled: true
```

`export_path` must name one file: the zip as downloaded, or the extracted `prod-grok-backend.json`. The tool does not scan a folder for exports. The enabled source id must be `grok`.

Notes go under `archive_root/01 Daily Archives/Grok/YYYY/YYYY-MM/YYYY-MM-DD.md`. The state file stays outside the vault. A message belongs to the day of its time in `timezone`.

A second run of the same export changes nothing. A later export on the same local day is checked by message id and content. Older days whose message ids already match are left alone. Text you write outside the generated markers survives a rewrite.

Human lines are labeled You. Model lines are labeled Grok. Hidden reasoning, tool calls, and search results are left out. Attachments and generated media are recorded, not copied. Voice transcripts are kept.

Narrow redaction always runs. Hiding email addresses, phone numbers, and long numbers is off unless `archive_redaction` is true. A config file that contains a key-shaped value is refused.

A vault run masks a matched value in the note, keeps the label, skips a value that is already `[REDACTED]`, and exits 0. It logs the pattern and the line and does not log the value. `--strict` does not rewrite, and a real hit exits 3. The publish check is `python -m grokscribe.preflight FILE`. It does not rewrite the file. Exit 3 means do not publish. `python -m grokscribe.preflight --mask FILE` rewrites that file and is not the publish path.

The step that requests an export and pulls an emailed link is not built. Until it is, drop the file yourself.

## Tests

```bash
uv run pytest
```

## License

MIT. See [LICENSE](LICENSE).
