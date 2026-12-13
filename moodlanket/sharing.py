"""Portable preset strings and ZIP sound-pack import/export."""
from __future__ import annotations

import base64
import json
import zipfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any

from moodlanket.library import AUDIO_EXTENSIONS, Library, _clean_name, _clamp_volume

PRESET_PREFIX = "moodlanket-preset:v1:"
PRESET_FORMAT = "moodlanket-preset"
SOUND_PACK_FORMAT = "moodlanket-sound-pack"
MAX_PRESET_BYTES = 1024 * 1024
MAX_MANIFEST_BYTES = 1024 * 1024
MAX_PACK_FILES = 500
MAX_PACK_TOTAL_BYTES = 250 * 1024 * 1024
MAX_PACK_SOUND_BYTES = 100 * 1024 * 1024


def make_preset_data(name: str, mix: dict[str, float]) -> dict[str, Any]:
    clean_mix = {
        sound_id: _clamp_volume(volume)
        for sound_id, volume in mix.items()
        if isinstance(sound_id, str) and _clamp_volume(volume) > 0
    }
    return {
        "format": PRESET_FORMAT,
        "version": 1,
        "name": _clean_name(name, "Moodlanket mix"),
        "created_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "mix": clean_mix,
    }


def encode_preset_string(data: dict[str, Any]) -> str:
    compact = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(compact) > MAX_PRESET_BYTES:
        raise ValueError("Preset is too large to share as text")
    payload = base64.urlsafe_b64encode(compact).decode("ascii").rstrip("=")
    return PRESET_PREFIX + payload


def decode_preset_string(text: str) -> dict[str, Any]:
    value = text.strip()
    if len(value) > (MAX_PRESET_BYTES * 2):
        raise ValueError("Preset text is too large")
    if value.startswith(PRESET_PREFIX):
        encoded = value[len(PRESET_PREFIX):]
        encoded += "=" * ((4 - len(encoded) % 4) % 4)
        try:
            raw = base64.urlsafe_b64decode(encoded.encode("ascii"))
        except (ValueError, UnicodeError) as error:
            raise ValueError("The preset string is not valid base64") from error
    else:
        raw = value.encode("utf-8")
    if len(raw) > MAX_PRESET_BYTES:
        raise ValueError("Preset data is too large")
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError("Could not read the preset JSON") from error
    if not isinstance(data, dict) or data.get("format") != PRESET_FORMAT or data.get("version") != 1:
        raise ValueError("This is not a supported Moodlanket preset")
    if not isinstance(data.get("mix"), dict) or len(data["mix"]) > 500:
        raise ValueError("The preset mix is invalid or too large")
    name = _clean_name(data.get("name"), "Imported preset")
    mix: dict[str, float] = {}
    for sound_id, volume in data["mix"].items():
        if not isinstance(sound_id, str) or len(sound_id) > 180:
            continue
        mix[sound_id] = _clamp_volume(volume)
    return {**data, "name": name, "mix": mix}


def save_preset_file(path: Path | str, data: dict[str, Any]) -> None:
    target = Path(path)
    target.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def load_preset_file(path: Path | str) -> dict[str, Any]:
    target = Path(path)
    if target.stat().st_size > MAX_PRESET_BYTES:
        raise ValueError("Preset file is too large")
    return decode_preset_string(target.read_text(encoding="utf-8"))


def export_sound_pack(library: Library, path: Path | str) -> int:
    sounds = library.custom_sounds()
    if not sounds:
        raise ValueError("Add at least one personal sound before exporting a sound pack")

    categories: dict[str, dict[str, Any]] = {}
    entries = []
    files: list[tuple[dict[str, Any], Path, str]] = []
    for index, sound in enumerate(sounds, start=1):
        source = Path(sound["path"])
        if not source.is_file():
            continue
        category_id = sound["category_id"]
        category = library.category_by_id(category_id)
        if category and category.get("custom"):
            categories[category_id] = {
                "id": category_id,
                "name": category["name"],
                "icon": category["icon"],
            }
        archive_name = f"sounds/{index:04d}{source.suffix.lower()}"
        entries.append(
            {
                "name": sound["name"],
                "icon": sound["icon"] if not str(sound["icon"]).startswith("image:") else "🔊",
                "category_id": category_id,
                "file": archive_name,
            }
        )
        files.append((sound, source, archive_name))
    if not entries:
        raise ValueError("No readable personal sounds were found")

    manifest = {
        "format": SOUND_PACK_FORMAT,
        "version": 1,
        "categories": list(categories.values()),
        "sounds": entries,
    }
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        archive.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
        for _sound, source, archive_name in files:
            archive.write(source, archive_name)
    return len(entries)


def _safe_archive_sound_name(value: Any) -> str:
    if not isinstance(value, str) or len(value) > 200:
        raise ValueError("Sound pack contains an invalid file name")
    path = PurePosixPath(value)
    if path.is_absolute() or len(path.parts) != 2 or path.parts[0] != "sounds":
        raise ValueError("Sound pack file names must be under sounds/")
    if any(part in ("", ".", "..") for part in path.parts):
        raise ValueError("Sound pack contains an unsafe path")
    suffix = Path(path.name).suffix.lower()
    if suffix not in AUDIO_EXTENSIONS:
        raise ValueError("Sound pack contains an unsupported audio format")
    return str(path)


def import_sound_pack(library: Library, path: Path | str) -> int:
    source = Path(path)
    added_sound_ids: list[str] = []
    added_category_ids: list[str] = []
    try:
        with zipfile.ZipFile(source, "r") as archive:
            infos = archive.infolist()
            if len(infos) > MAX_PACK_FILES + 2:
                raise ValueError("Sound pack contains too many files")
            manifest_info = next((item for item in infos if item.filename == "manifest.json"), None)
            if manifest_info is None or manifest_info.file_size > MAX_MANIFEST_BYTES:
                raise ValueError("Sound pack is missing its manifest or the manifest is too large")
            manifest = json.loads(archive.read(manifest_info).decode("utf-8"))
            if not isinstance(manifest, dict) or manifest.get("format") != SOUND_PACK_FORMAT or manifest.get("version") != 1:
                raise ValueError("This is not a supported Moodlanket sound pack")
            sounds = manifest.get("sounds")
            source_categories = manifest.get("categories", [])
            if not isinstance(sounds, list) or not sounds or len(sounds) > MAX_PACK_FILES:
                raise ValueError("Sound pack has no sounds or exceeds the import limit")
            if not isinstance(source_categories, list) or len(source_categories) > 100:
                raise ValueError("Sound pack categories are invalid")

            info_by_name = {item.filename: item for item in infos}
            checked: list[tuple[dict[str, Any], str, zipfile.ZipInfo]] = []
            total_size = 0
            for item in sounds:
                if not isinstance(item, dict):
                    raise ValueError("Sound pack contains an invalid sound entry")
                entry_name = _safe_archive_sound_name(item.get("file"))
                info = info_by_name.get(entry_name)
                if info is None or info.is_dir():
                    raise ValueError("Sound pack is missing an audio file")
                if info.file_size > MAX_PACK_SOUND_BYTES:
                    raise ValueError("An imported sound is larger than 100 MB")
                total_size += info.file_size
                if total_size > MAX_PACK_TOTAL_BYTES:
                    raise ValueError("Sound pack expands to more than 250 MB")
                checked.append((item, entry_name, info))

            category_map: dict[str, str] = {}
            available = library.category_ids()
            for raw_category in source_categories:
                if not isinstance(raw_category, dict):
                    continue
                source_id = raw_category.get("id")
                if not isinstance(source_id, str) or not source_id.startswith("user:"):
                    continue
                category = library.add_category(
                    _clean_name(raw_category.get("name"), "Imported"),
                    _safe_icon(raw_category.get("icon")),
                )
                category_map[source_id] = category["id"]
                added_category_ids.append(category["id"])
                available.add(category["id"])

            for item, entry_name, info in checked:
                source_category = item.get("category_id", "legacy")
                category_id = category_map.get(source_category, source_category)
                if category_id not in available:
                    category_id = "legacy" if "legacy" in available else next(iter(available))
                name = _clean_name(item.get("name"), "Imported sound")
                icon = _safe_icon(item.get("icon"))
                contents = archive.read(info)
                if len(contents) != info.file_size:
                    raise ValueError("An audio file in the sound pack is incomplete")
                sound = library.add_custom_sound_bytes(
                    contents,
                    Path(entry_name).name,
                    name,
                    category_id,
                    icon,
                )
                added_sound_ids.append(sound["id"])
        return len(added_sound_ids)
    except (zipfile.BadZipFile, UnicodeDecodeError, json.JSONDecodeError) as error:
        for sound_id in added_sound_ids:
            library.remove_custom_sound(sound_id)
        for category_id in added_category_ids:
            library.remove_category(category_id)
        raise ValueError("Could not read this sound pack") from error
    except Exception:
        for sound_id in added_sound_ids:
            library.remove_custom_sound(sound_id)
        for category_id in added_category_ids:
            library.remove_category(category_id)
        raise


def _safe_icon(value: Any) -> str:
    if not isinstance(value, str) or len(value) > 80:
        return "🔊"
    if value.startswith("image:"):
        return "🔊"
    # Emoji are stored as plain text; image paths and markup are never accepted from packs.
    return value or "🔊"
