# GrokScribe

This is the public install note.

GrokScribe reads one Grok official data export and writes one Markdown note per local day. It is a vault archive. It is not chat memory. It does not sign in, download an export, copy attachments, or change the export.

## What it does

`grokscribe config.yaml` imports the enabled source whose id is `grok`. The config path is positional. `--config` is refused.

A second run of the same export changes nothing. A later export is checked by message id and content. A day with nothing new is not rewritten. Text outside the daily-record markers survives a rewrite.

## Configuration

One YAML file. It names `archive_root`, `state_path`, `timezone`, and `sources`. Each source names `id`, `export_path`, and `enabled`. The running source id is `grok`. `export_path` is one file, either the downloaded zip or `prod-grok-backend.json`. `state_path` is SQLite and stays outside the vault.

The note path is `archive_root/01 Daily Archives/Grok/YYYY/YYYY-MM/YYYY-MM-DD.md`. A message belongs to the day of its timestamp in `timezone`.

Human lines are labeled You. Model lines are labeled Grok. Voice transcripts are kept. Hidden reasoning, tool calls, and search results are left out. Attachments and generated media are recorded, not copied. Edited prompts and regenerated replies are kept.

Markers are `grokscribe:BEGIN/END daily-records`. Block ids are `^gs-<conversation>-<message>`.

Narrow redaction always runs. Broad redaction, for email addresses, phone numbers, and long numbers, is off unless `archive_redaction` is set. A config file that contains a key-shaped value is refused.

The emailed-link pull is not built. Drop the export file yourself.
