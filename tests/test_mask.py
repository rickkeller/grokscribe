"""Masking, strict stop, and the publish check."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from grokscribe.pipeline import StrictBlocked, process
from grokscribe.preflight import main as preflight_main
from grokscribe.redaction import mask_sensitive, redact_text


def _export(path: Path, message: str) -> None:
    path.write_text(
        json.dumps({"conversations": [{"conversation": {
            "id": "11111111-1111-1111-1111-111111111111",
            "title": "Example",
        }, "responses": [{"response": {
            "_id": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
            "conversation_id": "11111111-1111-1111-1111-111111111111",
            "sender": "human",
            "message": message,
            "create_time": {"$date": {"$numberLong": "1700000000000"}},
        }}]}], "media_posts": []}),
        encoding="utf-8",
    )


def test_mask_matches_redact_and_skips_the_marker() -> None:
    samples = [
        "key sk-abc" + "defghij1234",
        "bearer abcdefghijklmnop",
        "card 4111111111111111",
        "order 123456789012",
        "password:" + " hunter2xx",
        "code 123456",
        "password: " + "[REDACTED]",
    ]
    for sample in samples:
        masked, events = mask_sensitive(sample)
        assert masked == redact_text(sample)
        assert sample.split()[-1] not in "".join(name for name, _line in events)


def test_default_masks_the_note_and_names_the_line(tmp_path: Path) -> None:
    export = tmp_path / "export.json"
    root = tmp_path / "vault"
    state = tmp_path / "state.sqlite3"
    raw = "sk-abcde" + "fghij1234"
    _export(export, raw)
    result = process(export, root, state, "America/New_York")
    text = next((root / "01 Daily Archives" / "Grok").rglob("*.md")).read_text(encoding="utf-8")
    assert raw not in text
    assert "[REDACTED]" in text
    assert result.masks
    assert all(name == "openai_key" for name, _line in result.masks)
    assert result.files_changed == 1


def test_strict_does_not_rewrite(tmp_path: Path) -> None:
    export = tmp_path / "export.json"
    root = tmp_path / "vault"
    state = tmp_path / "state.sqlite3"
    raw = "sk-abcde" + "fghij1234"
    _export(export, raw)
    with pytest.raises(StrictBlocked) as caught:
        process(export, root, state, "America/New_York", strict=True)
    assert caught.value.name == "openai_key"
    assert raw not in str(caught.value)
    assert list(root.rglob("*.md")) == []


def test_preflight_stops_without_rewriting(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    note = tmp_path / "day.md"
    raw = "sk-abcde" + "fghij1234"
    note.write_text(f"hello {raw}\n", encoding="utf-8")
    assert preflight_main([str(note)]) == 3
    assert note.read_text(encoding="utf-8") == f"hello {raw}\n"
    err = capsys.readouterr().err
    assert "openai_key" in err
    assert raw not in err
    assert "python -m grokscribe.preflight --mask" in err
    assert "value not shown" in err


def _config(tmp_path: Path, export: Path, root: Path, state: Path) -> Path:
    path = tmp_path / "config.yaml"
    path.write_text(
        "archive_root: "
        + str(root)
        + "\nstate_path: "
        + str(state)
        + "\ntimezone: America/New_York\nsources:\n  - id: grok\n    export_path: "
        + str(export)
        + "\n    enabled: true\n",
        encoding="utf-8",
    )
    return path


def _combined(result) -> str:
    return (result.output or "") + (getattr(result, "stderr", None) or "")


def test_cli_masks_and_the_message_hides_the_value(tmp_path: Path) -> None:
    from typer.testing import CliRunner

    from grokscribe.cli import app

    export = tmp_path / "export.json"
    root = tmp_path / "vault"
    state = tmp_path / "state.sqlite3"
    secret = ("hunter2xyz")
    _export(export, f"password" + f": {secret}")
    result = CliRunner().invoke(app, [str(_config(tmp_path, export, root, state))])
    text = _combined(result)
    note = next((root / "01 Daily Archives" / "Grok").rglob("*.md")).read_text(encoding="utf-8")
    assert result.exit_code == 0
    assert secret not in note
    assert "password: " + "[REDACTED]" in note
    assert "mask password line " in text
    assert secret not in text
    assert export.read_text(encoding="utf-8").count(secret) == 1


def test_cli_strict_exits_3_without_rewriting(tmp_path: Path) -> None:
    from typer.testing import CliRunner

    from grokscribe.cli import app

    export = tmp_path / "export.json"
    root = tmp_path / "vault"
    state = tmp_path / "state.sqlite3"
    secret = ("hunter2xyz")
    _export(export, f"password" + f": {secret}")
    before = export.read_bytes()
    result = CliRunner().invoke(app, ["--strict", str(_config(tmp_path, export, root, state))])
    text = _combined(result)
    assert result.exit_code == 3
    assert list(root.rglob("*.md")) == []
    assert export.read_bytes() == before
    assert "value not shown" in text
    assert "password pattern at " in text
    assert ": " in text
    assert "without --strict" in text
    assert secret not in text


def test_preflight_mask_is_not_the_publish_path(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    note = tmp_path / "day.md"
    secret = ("hunter2xyz")
    original = f"password" + f": {secret}\n"
    note.write_text(original, encoding="utf-8")
    assert preflight_main([str(note)]) == 3
    assert note.read_text(encoding="utf-8") == original
    err = capsys.readouterr().err
    assert f"python -m grokscribe.preflight --mask {note}" in err
    assert "value not shown" in err
    assert secret not in err
    assert preflight_main(["--mask", str(note)]) == 0
    assert note.read_text(encoding="utf-8") == "password: [REDACTED]\n"
    masked_err = capsys.readouterr().err
    assert "mask password line 1" in masked_err
    assert secret not in masked_err


def test_already_redacted_is_not_a_hit(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from typer.testing import CliRunner

    from grokscribe.cli import app

    note = tmp_path / "day.md"
    original = "password: [REDACTED]\n"
    note.write_text(original, encoding="utf-8")
    assert preflight_main([str(note)]) == 0
    assert note.read_text(encoding="utf-8") == original
    assert capsys.readouterr().err == ""
    masked, events = mask_sensitive(original)
    assert masked == original
    assert events == []

    export = tmp_path / "export.json"
    root = tmp_path / "vault"
    state = tmp_path / "state.sqlite3"
    _export(export, "password: " + "[REDACTED]")
    result = CliRunner().invoke(app, [str(_config(tmp_path, export, root, state))])
    text = _combined(result)
    written = next((root / "01 Daily Archives" / "Grok").rglob("*.md")).read_text(encoding="utf-8")
    assert result.exit_code == 0
    assert "password: " + "[REDACTED]" in written
    assert "mask password line " not in text
    assert "blocked" not in text


def test_publish_check_leaves_a_card_until_mask(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    note = tmp_path / "card.md"
    card = "4111111111111111"
    original = f"pay {card}\n"
    note.write_text(original, encoding="utf-8")
    assert preflight_main([str(note)]) == 3
    assert note.read_text(encoding="utf-8") == original
    err = capsys.readouterr().err
    assert "card pattern at " in err
    assert card not in err
    assert preflight_main(["--mask", str(note)]) == 0
    assert note.read_text(encoding="utf-8") == "pay [REDACTED]\n"
    assert card not in capsys.readouterr().err


def test_non_card_number_is_not_a_publish_hit(tmp_path: Path) -> None:
    note = tmp_path / "order.md"
    note.write_text("order 123456789012\n", encoding="utf-8")
    before = note.read_bytes()
    assert preflight_main([str(note)]) == 0
    assert note.read_bytes() == before


def test_vault_help_has_no_mask_flag() -> None:
    from typer.testing import CliRunner

    from grokscribe.cli import app

    result = CliRunner().invoke(app, ["--help"])
    assert result.exit_code == 0
    assert "--strict" in result.output
    assert "--mask" not in result.output
    assert "--config" not in result.output


def test_missing_config_names_the_next_command(tmp_path: Path) -> None:
    from typer.testing import CliRunner

    from grokscribe.cli import app

    missing = tmp_path / "missing.yaml"
    result = CliRunner().invoke(app, [str(missing)])
    text = _combined(result)
    assert result.exit_code == 2
    assert "cannot read" in text
    assert str(missing) in text
    assert "Next:" in text
    assert text.count("\n") <= 2
