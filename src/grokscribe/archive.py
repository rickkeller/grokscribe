"""Daily note rendering."""

from __future__ import annotations

import os
import re
from datetime import datetime
from pathlib import Path

from grokscribe.parser import Record

BEGIN = "<!-- grokscribe:BEGIN daily-records -->"
END = "<!-- grokscribe:END daily-records -->"


def note_path(archive_root: Path, day: str) -> Path:
    year, month, _day = day.split("-")
    target = archive_root / "01 Daily Archives" / "Grok" / year / f"{year}-{month}" / f"{day}.md"
    return _safe(archive_root, target)


def _safe(root: Path, target: Path) -> Path:
    root = root.resolve()
    if target.is_symlink() or any(part.is_symlink() for part in target.parents if part.exists()):
        raise ValueError("refused symlinked archive path")
    resolved = target.resolve() if target.exists() else target
    if root not in resolved.parents and resolved != root:
        # parents of a missing file are not resolved; check lexical containment
        try:
            target.relative_to(root)
        except ValueError as error:
            raise ValueError("refused archive path outside the vault") from error
    return target


def _fence(text: str) -> str:
    runs = re.findall(r"`+", text)
    fence = "`" * max(3, max((len(run) for run in runs), default=0) + 1)
    return f"{fence}text\n{text}\n{fence}"


def render_day(day: str, records: list[Record], *, new_count: int, processed_at: datetime) -> str:
    lines = [
        "---",
        f"date: {day}",
        "source_chats:",
        "  - grok",
        f"total_messages: {len(records)}",
        f"new_messages: {new_count}",
        f"processed_at: {processed_at.isoformat()}",
        "---",
        "",
        f"# Grok Archive — {day}",
        "",
        "## Daily Summary",
        "",
        "- summary: not generated",
        "",
        "## Projects Mentioned",
        "",
        "- none recorded",
        "",
        "## Extracted Tasks, Ideas, and Decisions",
        "",
        "- none recorded",
        "",
        "## Complete Conversation Records",
        "",
        BEGIN,
    ]
    for record in records:
        clock = record.timestamp_local.strftime("%H:%M")
        who = "Imagine" if record.kind == "imagine" else "Grok message"
        lines.append(f"### {clock} — {who} ^gs-{record.conversation_id}-{record.response_id}")
        lines.append(_fence(record.text or "Unsupported or empty Grok content."))
        lines.append(f"- source_chat: {record.conversation_id}")
        lines.append(f"- conversation_title: {json_quote(record.title)}")
        lines.append(f"- source_identity: {record.identity}")
        lines.append(f"- timestamp_utc: {json_quote(record.timestamp_utc.isoformat())}")
        lines.append(f"- sender: {json_quote(record.sender)}")
        if record.model:
            lines.append(f"- model: {json_quote(record.model)}")
        if record.voice:
            lines.append("- voice: true")
        if record.grok_in_x:
            lines.append("- creation_source: grok_in_x")
        if record.reply_to:
            lines.append(f"- reply_to: {json_quote(record.reply_to)}")
        if record.branch:
            lines.append(f"- branch: {record.branch}")
        if record.partial:
            lines.append("- partial: true")
        lines.append("- classification: unclassified")
        lines.extend(record.attachments)
    lines.append(END)
    lines.append("")
    return "\n".join(lines)


def json_quote(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def preserve_outside(existing: str, generated: str) -> str:
    if BEGIN not in existing or END not in existing:
        return generated
    start = existing.index(BEGIN)
    end = existing.index(END) + len(END)
    gen_start = generated.index(BEGIN)
    gen_end = generated.index(END) + len(END)
    return existing[:start] + generated[gen_start:gen_end] + existing[end:]


def write_atomic(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(content, encoding="utf-8")
    os.replace(temporary, path)
