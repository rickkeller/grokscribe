"""Import one named export."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from grokscribe.archive import note_path, preserve_outside, render_day, write_atomic
from grokscribe.parser import Record, parse_export
from grokscribe.state import Index, content_hash


@dataclass(frozen=True, slots=True)
class ProcessResult:
    new_messages: int
    files_changed: int
    skipped_empty: int


def _merge(day: str, incoming: list[Record], stored: list[Record]) -> list[Record]:
    by_id = {record.identity: record for record in stored if record.local_date == day}
    for record in incoming:
        by_id[record.identity] = record
    return sorted(by_id.values(), key=lambda item: (item.timestamp_local, item.file_order, item.response_id))


def process(
    export_path: Path,
    archive_root: Path,
    state_path: Path,
    timezone: str,
    *,
    broad: bool = False,
) -> ProcessResult:
    export = parse_export(export_path, timezone, broad=broad)
    index = Index(state_path)
    try:
        known = index.identities()
        hashes = index.hashes()
        edge = index.edge_date()
        pending = [record for record in export.records if record.identity not in known]
        changed_days = {record.local_date for record in pending}
        if edge:
            for record in export.records:
                if record.local_date != edge:
                    continue
                prior = hashes.get(record.identity)
                if prior is not None and prior != content_hash(record):
                    changed_days.add(edge)
        if not changed_days:
            return ProcessResult(0, 0, export.stats.skipped_empty)
        by_day: dict[str, list[Record]] = {}
        for record in export.records:
            if record.local_date in changed_days:
                by_day.setdefault(record.local_date, []).append(record)
        now = datetime.now(UTC)
        changed = 0
        written: list[Record] = []
        for day in sorted(changed_days):
            merged = _merge(day, by_day.get(day, []), index.day(day))
            new_count = sum(1 for record in merged if record.identity not in known)
            target = note_path(archive_root, day)
            generated = render_day(day, merged, new_count=new_count, processed_at=now)
            if target.exists():
                generated = preserve_outside(target.read_text(encoding="utf-8"), generated)
                if target.read_text(encoding="utf-8") == generated:
                    written.extend(merged)
                    continue
            write_atomic(target, generated)
            written.extend(merged)
            changed += 1
        index.upsert(written)
        return ProcessResult(len(pending), changed, export.stats.skipped_empty)
    finally:
        index.close()
