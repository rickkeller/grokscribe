from __future__ import annotations

import json
from pathlib import Path

from grokscribe.pipeline import process
from grokscribe.redaction import redact_text


def _export(path: Path, responses: list[dict], posts: list[dict] | None = None) -> None:
    path.write_text(
        json.dumps({"conversations": [{"conversation": {
            "id": "11111111-1111-1111-1111-111111111111",
            "title": "Example",
            "media_types": ["audio"],
            "creation_source": "grok_in_x",
        }, "responses": responses}], "media_posts": posts or []}),
        encoding="utf-8",
    )


def _response(response_id: str, message: str, millis: str, sender: str = "human") -> dict:
    return {"response": {
        "_id": response_id,
        "conversation_id": "11111111-1111-1111-1111-111111111111",
        "sender": sender,
        "message": message,
        "create_time": {"$date": {"$numberLong": millis}},
    }}


def test_repeat_import_leaves_old_day_and_checks_edge(tmp_path: Path) -> None:
    export = tmp_path / "export.json"
    root = tmp_path / "vault"
    state = tmp_path / "state.sqlite3"
    first = "1700000000000"  # 2023-11-14 22:13 UTC, still 2023-11-14 in New York
    second = "1700003600000"
    _export(export, [_response("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa", "first", first)])
    process(export, root, state, "America/New_York")
    day = next((root / "01 Daily Archives" / "Grok").rglob("*.md"))
    assert "source_chats:\n  - grok" in day.read_text(encoding="utf-8")
    assert "- voice: true" in day.read_text(encoding="utf-8")
    assert "creation_source: grok_in_x" in day.read_text(encoding="utf-8")
    again = process(export, root, state, "America/New_York")
    assert again.new_messages == 0
    assert again.files_changed == 0
    _export(export, [
        _response("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa", "first edited", first),
        _response("bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb", "second", second, "assistant"),
    ])
    third = process(export, root, state, "America/New_York")
    assert third.new_messages == 1
    assert third.files_changed == 1
    text = day.read_text(encoding="utf-8")
    assert "first edited" in text
    assert "second" in text
    assert text.count("^gs-") == 2


def test_narrow_redaction_keeps_ordinary_numbers() -> None:
    assert "[REDACTED]" in redact_text("key sk-live-secret-value and bearer abcdefghijklmnop")
    assert "4111111111111111" not in redact_text("card 4111111111111111")
    assert "123456789012" in redact_text("order 123456789012")


def test_zip_reads_only_backend(tmp_path: Path) -> None:
    import zipfile

    from grokscribe.parser import parse_export

    archive = tmp_path / "GrokExport.zip"
    payload = {"conversations": [], "media_posts": []}
    with zipfile.ZipFile(archive, "w") as handle:
        handle.writestr("ttl/30d/export_data/x/prod-grok-backend.json", json.dumps(payload))
        handle.writestr("ttl/30d/export_data/x/prod-mc-billing.json", "{\"secret\":1}")
    parsed = parse_export(archive, "America/New_York")
    assert parsed.records == []
