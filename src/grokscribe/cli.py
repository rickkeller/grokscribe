"""GrokScribe command line."""

from __future__ import annotations

from pathlib import Path

import typer
import yaml
from pydantic import BaseModel, Field

from grokscribe.pipeline import process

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
def run(config: Path) -> None:
    """Import the configured export. A repeat import does not duplicate days."""
    loaded = load_config(config)
    source = next(item for item in loaded.sources if item.enabled and item.id == "grok")
    if source.export_path.is_dir():
        raise typer.BadParameter("export_path must name one file")
    result = process(
        source.export_path,
        loaded.archive_root,
        loaded.state_path,
        loaded.timezone,
        broad=loaded.archive_redaction,
    )
    typer.echo(f"completed: {result.new_messages} new message(s), {result.files_changed} changed file(s)")


if __name__ == "__main__":
    app()
