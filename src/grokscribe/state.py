"""SQLite index outside the vault. Stores the redacted record so a later export cannot drop it."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

from grokscribe.parser import Record


def content_hash(record: Record) -> str:
    payload = "\n".join([record.text, record.sender, record.title, *record.attachments, record.branch])
    return hashlib.sha256(payload.encode()).hexdigest()


def _dump(record: Record) -> str:
    data = asdict(record)
    data["timestamp_utc"] = record.timestamp_utc.isoformat()
    data["timestamp_local"] = record.timestamp_local.isoformat()
    data["attachments"] = list(record.attachments)
    return json.dumps(data, sort_keys=True)


def _load(raw: str) -> Record:
    data = json.loads(raw)
    data["timestamp_utc"] = datetime.fromisoformat(data["timestamp_utc"])
    data["timestamp_local"] = datetime.fromisoformat(data["timestamp_local"])
    data["attachments"] = tuple(data["attachments"])
    return Record(**data)


class Index:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self.connection = sqlite3.connect(path)
        self.connection.execute(
            """
            CREATE TABLE IF NOT EXISTS messages (
              identity TEXT PRIMARY KEY,
              local_date TEXT NOT NULL,
              content_hash TEXT NOT NULL,
              record_json TEXT NOT NULL
            )
            """
        )

    def close(self) -> None:
        self.connection.close()

    def identities(self) -> set[str]:
        return {row[0] for row in self.connection.execute("SELECT identity FROM messages")}

    def hashes(self) -> dict[str, str]:
        return {row[0]: row[1] for row in self.connection.execute("SELECT identity, content_hash FROM messages")}

    def edge_date(self) -> str | None:
        row = self.connection.execute("SELECT MAX(local_date) FROM messages").fetchone()
        return row[0] if row and row[0] else None

    def day(self, day: str) -> list[Record]:
        rows = self.connection.execute(
            "SELECT record_json FROM messages WHERE local_date = ? ORDER BY identity",
            (day,),
        )
        return [_load(row[0]) for row in rows]

    def upsert(self, records: list[Record]) -> None:
        self.connection.executemany(
            """
            INSERT INTO messages (identity, local_date, content_hash, record_json)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(identity) DO UPDATE SET
              local_date = excluded.local_date,
              content_hash = excluded.content_hash,
              record_json = excluded.record_json
            """,
            [(record.identity, record.local_date, content_hash(record), _dump(record)) for record in records],
        )
        self.connection.commit()
