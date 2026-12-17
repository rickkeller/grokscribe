"""GrokScribe command line."""

from __future__ import annotations

import json
import shlex
import sys
from pathlib import Path

import click
import typer
import yaml
from pydantic import BaseModel, Field, ValidationError

from grokscribe.pipeline import StrictBlocked, process

app = typer.Typer(add_completion=False)


class Source(BaseModel):
    id: str
    export_path: Path
    enabled: bool = True


class Config(BaseModel):
    archive_root: Path
    state_path: Path
    timezone: str = "America/New_York"
    archive_redaction: bool = False
    sources: list[Source] = Field(default_factory=list)


def load_config(path: Path) -> Config:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    text = path.read_text(encoding="utf-8")
    if "sk-" in text or "xai-" in text or "BEGIN PRIVATE KEY" in text:
        raise ValueError("refused config that contains a secret")
    return Config.model_validate(raw)


@app.command()
def run(
    config: Path,
    strict: bool = typer.Option(False, "--strict", help="Stop on a real hit and do not rewrite the note."),
) -> None:
    """Import the configured export. A repeat import does not duplicate days."""
    try:
        loaded = load_config(config)
        source = next((item for item in loaded.sources if item.enabled and item.id == "grok"), None)
        if source is None:
            raise ValueError("bad config: set an enabled grok source")
        if source.export_path.is_dir():
            raise ValueError("export_path must name one file")
        result = process(
            source.export_path,
            loaded.archive_root,
            loaded.state_path,
            loaded.timezone,
            broad=loaded.archive_redaction,
            strict=strict,
        )
    except StrictBlocked as blocked:
        shown = shlex.quote(str(config))
        typer.echo(
            f"grokscribe: blocked (--strict): {blocked.name} pattern at {blocked.path}:{blocked.line_no}; "
            "value not shown. "
            f"Next: rerun grokscribe {shown} without --strict.",
            err=True,
        )
        raise typer.Exit(code=3) from blocked
    except FileNotFoundError as error:
        shown = shlex.quote(str(config))
        typer.echo(
            f"grokscribe: cannot read {error.filename or config}. "
            f"Next: fix that path and rerun grokscribe {shown}.",
            err=True,
        )
        raise typer.Exit(code=2) from error
    except json.JSONDecodeError:
        shown = shlex.quote(str(config))
        typer.echo(
            f"grokscribe: cannot read the export named in {config}. "
            f"Next: fix that export and rerun grokscribe {shown}.",
            err=True,
        )
        raise typer.Exit(code=2) from None
    except OSError as error:
        shown = shlex.quote(str(config))
        typer.echo(
            f"grokscribe: cannot read {getattr(error, 'filename', None) or config}. "
            f"Next: fix that path and rerun grokscribe {shown}.",
            err=True,
        )
        raise typer.Exit(code=2) from error
    except (yaml.YAMLError, ValidationError):
        shown = shlex.quote(str(config))
        typer.echo(
            f"grokscribe: bad config at {config}. Next: fix {shown} and rerun grokscribe {shown}.",
            err=True,
        )
        raise typer.Exit(code=2) from None
    except ValueError as error:
        shown = shlex.quote(str(config))
        typer.echo(
            f"grokscribe: {error}. Next: fix the config or the export and rerun grokscribe {shown}.",
            err=True,
        )
        raise typer.Exit(code=2) from error
    for name, line_no in result.masks:
        typer.echo(f"mask {name} line {line_no}", err=True)
    typer.echo(f"completed: {result.new_messages} new message(s), {result.files_changed} changed file(s)")


def main(argv: list[str] | None = None) -> None:
    """Console entry. Non-zero exits name the cause and the next command."""
    try:
        if argv is None:
            app(standalone_mode=False)
        else:
            app(args=list(argv), standalone_mode=False)
    except typer.Exit as exc:
        raise SystemExit(0 if exc.exit_code is None else exc.exit_code) from None
    except click.exceptions.Exit as exc:
        raise SystemExit(0 if exc.exit_code is None else exc.exit_code) from None
    except click.UsageError as exc:
        print(
            f"grokscribe: {exc.format_message()}. Next: grokscribe CONFIG",
            file=sys.stderr,
        )
        raise SystemExit(2) from None
    raise SystemExit(0)


if __name__ == "__main__":
    main()
