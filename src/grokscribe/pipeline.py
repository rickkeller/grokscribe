"""Import one named export."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path

from grokscribe.archive import note_path, preserve_outside, render_day, write_atomic
from grokscribe.parser import Record, parse_export
from grokscribe.redaction import mask_sensitive, redact_text
from grokscribe.state import Index, content_hash


@dataclass(frozen=True, slots=True)
class ProcessResult:
    new_messages: int
    files_changed: int
    skipped_empty: int
    masks: tuple[tuple[str, int], ...] = ()


class StrictBlocked(Exception):
    """A --strict run found a match and did not rewrite the note."""

    def __init__(self, path: Path, name: str, line_no: int) -> None:
        self.path = path
        self.name = name
        self.line_no = line_no
        super().__init__(name)


def _redacted(record: Record, *, broad: bool) -> Record:
    return replace(
        record,
        title=redact_text(record.title, broad=broad),
        text=redact_text(record.text, broad=broad),
    )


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
    strict: bool = False,
) -> ProcessResult:
    export = parse_export(export_path, timezone, broad=broad, redact=False)
    raw_by_id = {record.identity: record for record in export.records}
    export.records = [_redacted(record, broad=broad) for record in export.records]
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
        mask_log: list[tuple[str, int]] = []

        def _rendered(day: str, merged: list[Record], new_count: int) -> tuple[Path, str]:
            target = note_path(archive_root, day)
            rows = [raw_by_id.get(record.identity, record) for record in merged]
            generated = render_day(day, rows, new_count=new_count, processed_at=now)
            if target.exists():
                generated = preserve_outside(target.read_text(encoding="utf-8"), generated)
            return target, generated

        if strict:
            for day in sorted(changed_days):
                merged = _merge(day, by_day.get(day, []), index.day(day))
                new_count = sum(1 for record in merged if record.identity not in known)
                target, generated = _rendered(day, merged, new_count)
                _masked, events = mask_sensitive(generated, broad=broad)
                if events:
                    raise StrictBlocked(target, events[0][0], events[0][1])
        for day in sorted(changed_days):
            merged = _merge(day, by_day.get(day, []), index.day(day))
            new_count = sum(1 for record in merged if record.identity not in known)
            target, generated = _rendered(day, merged, new_count)
            masked, events = mask_sensitive(generated, broad=broad)
            if target.exists() and target.read_text(encoding="utf-8") == masked:
                written.extend(merged)
                continue
            write_atomic(target, masked)
            written.extend(merged)
            changed += 1
            mask_log.extend(events)
        index.upsert(written)
        return ProcessResult(len(pending), changed, export.stats.skipped_empty, tuple(mask_log))
    finally:
        index.close()
