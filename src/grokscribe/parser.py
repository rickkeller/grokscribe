"""Read one Grok export and normalize kept records."""

from __future__ import annotations

import json
import re
import zipfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from grokscribe.redaction import redact_text

_RENDER = re.compile(r"<grok:render\b([^>]*)>(.*?)</grok:render>", re.I | re.S)
_ATTR = re.compile(r"(\w+)=([\"'])(.*?)\2")
_BACKEND = "prod-grok-backend.json"
_AUTH = "prod-mc-auth-mgmt-api.json"
_BILLING = "prod-mc-billing.json"


@dataclass(frozen=True, slots=True)
class Record:
    identity: str
    conversation_id: str
    response_id: str
    local_date: str
    timestamp_utc: datetime
    timestamp_local: datetime
    sender: str
    title: str
    text: str
    model: str
    voice: bool
    grok_in_x: bool
    reply_to: str
    branch: str
    partial: bool
    attachments: tuple[str, ...]
    file_order: int
    kind: str = "message"


@dataclass
class ParseStats:
    skipped_empty: int = 0
    skipped_time: int = 0
    skipped_conversations: int = 0
    grok_bot_skipped: int = 0


@dataclass
class Export:
    records: list[Record]
    stats: ParseStats = field(default_factory=ParseStats)
    asset_ids: set[str] = field(default_factory=set)
    assets_known: bool = False


def _epoch_ms(value: object) -> datetime | None:
    if isinstance(value, dict):
        date = value.get("$date")
        if isinstance(date, dict) and "$numberLong" in date:
            try:
                return datetime.fromtimestamp(int(date["$numberLong"]) / 1000, tz=ZoneInfo("UTC"))
            except (TypeError, ValueError, OSError):
                return None
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    return None


def _cards(raw: object) -> dict[str, dict]:
    found: dict[str, dict] = {}
    if not isinstance(raw, list):
        return found
    for item in raw:
        if isinstance(item, str):
            try:
                item = json.loads(item)
            except json.JSONDecodeError:
                continue
        if isinstance(item, dict) and item.get("id"):
            found[str(item["id"])] = item
    return found


def _clean_message(text: str, cards: dict[str, dict]) -> tuple[str, list[str]]:
    attachments: list[str] = []

    def replace(match: re.Match[str]) -> str:
        attrs = {key: val for key, _quote, val in _ATTR.findall(match.group(1))}
        card_id = attrs.get("card_id", "")
        kind = attrs.get("card_type", "")
        card = cards.get(card_id, {})
        card_type = str(card.get("cardType") or kind)
        if card_type == "citation_card" and card.get("url"):
            return f" [source]({card['url']})"
        if card_type in {"image_card", "generated_image_card"} or kind in {
            "render_searched_image",
            "render_generated_image",
            "render_edited_image",
        }:
            attachments.append("- generated: image")
            return ""
        if card_type == "rendered_file_card" or kind == "render_file":
            name = card.get("file_name") or "file"
            attachments.append(f"- generated: {name}")
            return ""
        return ""

    cleaned = _RENDER.sub(replace, text)
    return cleaned.strip(), attachments


def _asset_ids(names: list[str]) -> set[str]:
    found: set[str] = set()
    for name in names:
        if "prod-mc-asset-server" not in name:
            continue
        parts = [part for part in name.split("/") if part and part != "content"]
        if parts:
            found.add(parts[-1])
    return found


def load_payload(path: Path, assets_dir: Path | None = None) -> tuple[dict, set[str], bool]:
    if path.is_dir():
        raise ValueError("export_path must name one file, not a folder")
    if path.suffix.lower() == ".zip" or zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as archive:
            names = archive.namelist()
            for name in names:
                if name.startswith("/") or ".." in Path(name).parts:
                    raise ValueError(f"refused export member: {name}")
                base = Path(name).name
                if base in {_AUTH, _BILLING}:
                    continue
            members = [name for name in names if Path(name).name == _BACKEND]
            if len(members) != 1:
                raise ValueError("export must contain exactly one prod-grok-backend.json")
            payload = json.loads(archive.read(members[0]))
            return payload, _asset_ids(names), True
    payload = json.loads(path.read_text(encoding="utf-8"))
    assets: set[str] = set()
    known = False
    if assets_dir is not None:
        known = True
        assets = _asset_ids([str(item.relative_to(assets_dir)) for item in assets_dir.rglob("*") if item.is_file()])
    return payload, assets, known


def _presence(asset_id: str, assets: set[str], known: bool) -> str:
    if not known:
        return "unknown"
    return "present in export" if asset_id in assets else "not in export"


def parse_export(
    path: Path,
    timezone: str,
    *,
    broad: bool = False,
    assets_dir: Path | None = None,
    redact: bool = True,
) -> Export:
    payload, assets, known = load_payload(path, assets_dir)
    conversations = payload.get("conversations")
    if not isinstance(conversations, list):
        raise ValueError("export is not a Grok backend file")
    zone = ZoneInfo(timezone)
    records: list[Record] = []
    stats = ParseStats()
    order = 0
    for item in conversations:
        if not isinstance(item, dict) or "conversation" not in item or "responses" not in item:
            raise ValueError("export is not a Grok backend file")
        conversation = item["conversation"]
        responses = item["responses"]
        if not isinstance(responses, list) or not responses:
            stats.skipped_conversations += 1
            continue
        title = redact_text(str(conversation.get("title") or ""), broad=broad) if redact else str(conversation.get("title") or "")
        voice = "audio" in (conversation.get("media_types") or [])
        grok_in_x = conversation.get("creation_source") == "grok_in_x"
        conversation_id = str(conversation.get("id") or "")
        parsed_rows = []
        for index, wrapper in enumerate(responses):
            response = wrapper.get("response") if isinstance(wrapper, dict) else None
            if not isinstance(response, dict):
                stats.skipped_time += 1
                continue
            when = _epoch_ms(response.get("create_time"))
            if when is None:
                stats.skipped_time += 1
                continue
            cards = _cards(response.get("card_attachments_json"))
            text, generated = _clean_message(str(response.get("message") or ""), cards)
            text = redact_text(text, broad=broad) if redact else text
            title = redact_text(title, broad=broad) if redact else title
            file_ids = response.get("file_attachments") or []
            attachments = [
                f"- attachment: {asset_id} ({_presence(str(asset_id), assets, known)})"
                for asset_id in file_ids
            ]
            attachments.extend(generated)
            if not text.strip() and not attachments:
                stats.skipped_empty += 1
                continue
            parsed_rows.append((index, response, when, text, tuple(attachments)))
        child_counts: dict[str, int] = {}
        ids = {str(row[1].get("_id")) for row in parsed_rows}
        for _index, response, _when, _text, _attachments in parsed_rows:
            parent = response.get("parent_response_id")
            if parent:
                child_counts[str(parent)] = child_counts.get(str(parent), 0) + 1
        newest = max(parsed_rows, key=lambda row: (row[2], row[0], str(row[1].get("_id"))))
        leaf_id = str(newest[1].get("_id"))
        for index, response, when, text, attachments in parsed_rows:
            response_id = str(response.get("_id") or "")
            parent = str(response.get("parent_response_id") or "")
            branch = ""
            if not voice and parent and child_counts.get(parent, 0) > 1 and response_id != leaf_id:
                branch = "alternate"
            local = when.astimezone(zone)
            sender = "Rick" if str(response.get("sender") or "").lower() == "human" else "Grok"
            model = ""
            metadata = response.get("metadata") if isinstance(response.get("metadata"), dict) else {}
            request_meta = metadata.get("request_metadata") if isinstance(metadata.get("request_metadata"), dict) else {}
            model = str(request_meta.get("resolved_model") or response.get("model") or "")
            records.append(
                Record(
                    identity=f"{conversation_id}:{response_id}",
                    conversation_id=conversation_id,
                    response_id=response_id,
                    local_date=local.date().isoformat(),
                    timestamp_utc=when,
                    timestamp_local=local,
                    sender=sender,
                    title=title,
                    text=text,
                    model=model,
                    voice=voice,
                    grok_in_x=grok_in_x,
                    reply_to=parent if parent in ids else "",
                    branch=branch,
                    partial=bool(response.get("partial")),
                    attachments=attachments,
                    file_order=order + index,
                )
            )
        order += len(responses)
    for post in payload.get("media_posts") or []:
        if not isinstance(post, dict):
            continue
        when = _epoch_ms(post.get("create_time"))
        if when is None:
            stats.skipped_time += 1
            continue
        local = when.astimezone(zone)
        prompt = redact_text(str(post.get("original_prompt") or ""), broad=broad) if redact else str(post.get("original_prompt") or "")
        post_id = str(post.get("id") or "")
        records.append(
            Record(
                identity=f"imagine:{post_id}",
                conversation_id="imagine",
                response_id=post_id,
                local_date=local.date().isoformat(),
                timestamp_utc=when,
                timestamp_local=local,
                sender="Grok",
                title="Imagine",
                text=prompt,
                model="",
                voice=False,
                grok_in_x=False,
                reply_to="",
                branch="",
                partial=False,
                attachments=(f"- imagine: {post.get('media_type') or 'media'}",),
                file_order=order,
                kind="imagine",
            )
        )
        order += 1
    records.sort(key=lambda item: (item.timestamp_local, item.file_order, item.response_id))
    return Export(records=records, stats=stats, asset_ids=assets, assets_known=known)
