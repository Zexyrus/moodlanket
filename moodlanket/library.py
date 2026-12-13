"""User library, settings, sound catalogue and preset persistence."""
from __future__ import annotations

import copy
import json
import os
import shutil
import uuid
from pathlib import Path
from typing import Any

from moodlanket.paths import resource_root, user_data_root


SCHEMA_VERSION = 1
DEFAULT_ACCENT = "#62a0ea"
ACCENTS = {
    "Ocean blue": "#62a0ea",
    "Mint": "#33c7a5",
    "Leaf green": "#8ff0a4",
    "Sunset": "#ff8c42",
    "Rose": "#f66151",
    "Lavender": "#c061cb",
    "Amber": "#f9c440",
    "Ice": "#78dce8",
}
AUDIO_EXTENSIONS = {".mp3", ".ogg", ".oga", ".opus", ".wav", ".flac", ".m4a", ".aac", ".webm"}
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".svg"}

DEFAULT_PRESETS = [
    {
        "id": "builtin:rainy-desk",
        "name": "Rainy Desk",
        "builtin": True,
        "mix": {
            "moodist:rain/rain-on-window": 0.55,
            "moodist:places/cafe": 0.2,
            "moodist:things/keyboard": 0.14,
        },
    },
    {
        "id": "builtin:forest-evening",
        "name": "Forest Evening",
        "builtin": True,
        "mix": {
            "moodist:nature/river": 0.48,
            "moodist:nature/wind-in-trees": 0.3,
            "moodist:animals/crickets": 0.24,
        },
    },
    {
        "id": "builtin:quiet-focus",
        "name": "Quiet Focus",
        "builtin": True,
        "mix": {
            "moodist:noise/pink-noise": 0.24,
            "moodist:places/library": 0.2,
        },
    },
]


def _clamp_volume(value: Any, default: float = 0.0) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    if not (number == number):  # NaN
        return default
    return min(1.0, max(0.0, number))


def _clean_name(value: Any, fallback: str = "") -> str:
    if not isinstance(value, str):
        return fallback
    name = " ".join(value.split()).strip()
    return name[:80] if name else fallback


def _atomic_json_write(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


class Library:
    """A small persistent catalogue layered on top of bundled sound assets."""

    def __init__(
        self,
        data_dir: Path | str | None = None,
        catalogue_file: Path | str | None = None,
    ) -> None:
        self.resource_dir = resource_root()
        self.data_dir = Path(data_dir) if data_dir else user_data_root()
        self.sounds_dir = self.data_dir / "sounds"
        self.custom_sounds_dir = self.sounds_dir / "custom"
        self.icons_dir = self.data_dir / "icons"
        self.state_file = self.data_dir / "library.json"
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.custom_sounds_dir.mkdir(parents=True, exist_ok=True)
        self.icons_dir.mkdir(parents=True, exist_ok=True)

        path = Path(catalogue_file) if catalogue_file else self.resource_dir / "catalog.json"
        loaded = json.loads(path.read_text(encoding="utf-8"))
        if loaded.get("schema_version") != 1 or not isinstance(loaded.get("categories"), list):
            raise ValueError("Unsupported or invalid sound catalogue")
        self.catalogue: dict[str, Any] = loaded
        self.state = self._read_state()
        self._normalise_state()
        self._discard_missing_active_sounds()

    @staticmethod
    def _blank_state() -> dict[str, Any]:
        return {
            "schema_version": SCHEMA_VERSION,
            "theme": "dark",
            "accent": DEFAULT_ACCENT,
            "master_volume": 0.8,
            "sound_volumes": {},
            "active_sounds": [],
            "category_overrides": {},
            "sound_overrides": {},
            "custom_categories": [],
            "custom_sounds": [],
            "presets": copy.deepcopy(DEFAULT_PRESETS),
        }

    def _read_state(self) -> dict[str, Any]:
        if not self.state_file.exists():
            return self._blank_state()
        try:
            state = json.loads(self.state_file.read_text(encoding="utf-8"))
            if not isinstance(state, dict) or state.get("schema_version") != SCHEMA_VERSION:
                raise ValueError("Unsupported state schema")
            return state
        except (OSError, json.JSONDecodeError, ValueError):
            # Preserve a bad file for recovery rather than silently overwriting it.
            try:
                shutil.copy2(self.state_file, self.state_file.with_suffix(".corrupt.json"))
            except OSError:
                pass
            return self._blank_state()

    def _normalise_state(self) -> None:
        defaults = self._blank_state()
        for key, value in defaults.items():
            if key not in self.state:
                self.state[key] = copy.deepcopy(value)
        self.state["theme"] = "light" if self.state.get("theme") == "light" else "dark"
        accent = self.state.get("accent")
        if accent not in ACCENTS.values():
            self.state["accent"] = DEFAULT_ACCENT
        self.state["master_volume"] = _clamp_volume(self.state.get("master_volume"), 0.8)
        for key in ("category_overrides", "sound_overrides", "sound_volumes"):
            if not isinstance(self.state.get(key), dict):
                self.state[key] = {}
        for key in ("custom_categories", "custom_sounds", "presets", "active_sounds"):
            if not isinstance(self.state.get(key), list):
                self.state[key] = copy.deepcopy(defaults[key])
        if not self.state["presets"]:
            self.state["presets"] = copy.deepcopy(DEFAULT_PRESETS)

        self.state["sound_volumes"] = {
            str(sound_id): _clamp_volume(volume, 0.55)
            for sound_id, volume in self.state["sound_volumes"].items()
            if isinstance(sound_id, str)
        }
        self.state["active_sounds"] = list(
            dict.fromkeys(item for item in self.state["active_sounds"] if isinstance(item, str))
        )

    def save(self) -> None:
        _atomic_json_write(self.state_file, self.state)

    def _base_catalogue(self) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        categories = []
        sounds = []
        for category in self.catalogue["categories"]:
            if not isinstance(category, dict) or not category.get("id"):
                continue
            cat = {key: copy.deepcopy(value) for key, value in category.items() if key != "sounds"}
            cat["custom"] = False
            override = self.state["category_overrides"].get(cat["id"], {})
            if isinstance(override, dict):
                cat["name"] = _clean_name(override.get("name"), cat.get("name", "Sounds"))
                cat["icon"] = override.get("icon", cat.get("icon", "🔊"))
            categories.append(cat)
            for sound in category.get("sounds", []):
                if not isinstance(sound, dict) or not sound.get("id"):
                    continue
                item = copy.deepcopy(sound)
                item["category_id"] = cat["id"]
                item["custom"] = False
                item["storage"] = "builtin"
                sounds.append(item)
        return categories, sounds

    def category_ids(self) -> set[str]:
        categories, _ = self._base_catalogue()
        categories.extend(copy.deepcopy(self.state["custom_categories"]))
        return {str(item["id"]) for item in categories if item.get("id")}

    def all_sounds(self) -> list[dict[str, Any]]:
        categories, sounds = self._base_catalogue()
        by_category = {str(item["id"]): item for item in categories}
        for item in self.state["custom_categories"]:
            if isinstance(item, dict) and item.get("id"):
                by_category[str(item["id"])] = {**copy.deepcopy(item), "custom": True}

        for item in self.state["custom_sounds"]:
            if not isinstance(item, dict) or not item.get("id"):
                continue
            sounds.append({**copy.deepcopy(item), "custom": True, "storage": "custom"})

        output = []
        for sound in sounds:
            sound_id = str(sound.get("id", ""))
            override = self.state["sound_overrides"].get(sound_id, {})
            if isinstance(override, dict):
                sound["name"] = _clean_name(override.get("name"), sound.get("name", "Sound"))
                sound["icon"] = override.get("icon", sound.get("icon", "🔊"))
                sound["category_id"] = override.get("category_id", sound.get("category_id", "legacy"))
            category_id = str(sound.get("category_id", "legacy"))
            if category_id not in by_category:
                category_id = "legacy" if "legacy" in by_category else next(iter(by_category), "")
                sound["category_id"] = category_id
            sound["volume"] = self.get_volume(sound_id)
            sound["active"] = sound_id in self.state["active_sounds"]
            sound["path"] = str(self._resolve_sound(sound))
            output.append(sound)
        return output

    def categories(self) -> list[dict[str, Any]]:
        categories, _ = self._base_catalogue()
        for custom in self.state["custom_categories"]:
            if isinstance(custom, dict) and custom.get("id"):
                categories.append({**copy.deepcopy(custom), "custom": True})
        sound_groups: dict[str, list[dict[str, Any]]] = {str(c["id"]): [] for c in categories}
        for sound in self.all_sounds():
            sound_groups.setdefault(sound["category_id"], []).append(sound)
        for category in categories:
            category["sounds"] = sound_groups.get(str(category["id"]), [])
        return categories

    def _resolve_sound(self, sound: dict[str, Any]) -> Path:
        relative = Path(str(sound.get("file", "")))
        if relative.is_absolute() or ".." in relative.parts:
            raise ValueError("Invalid sound path in library")
        if sound.get("storage") == "custom":
            return self.sounds_dir / relative
        return self.resource_dir / "sounds" / relative

    def sound_by_id(self, sound_id: str) -> dict[str, Any] | None:
        return next((sound for sound in self.all_sounds() if sound["id"] == sound_id), None)

    def category_by_id(self, category_id: str) -> dict[str, Any] | None:
        return next((category for category in self.categories() if category["id"] == category_id), None)

    def icon_path(self, icon_value: str) -> Path | None:
        if not isinstance(icon_value, str) or not icon_value.startswith("image:"):
            return None
        name = Path(icon_value[6:]).name
        path = self.icons_dir / name
        return path if path.is_file() else None

    def get_volume(self, sound_id: str) -> float:
        return _clamp_volume(self.state["sound_volumes"].get(sound_id, 0.55), 0.55)

    def set_volume(self, sound_id: str, value: float, persist: bool = True) -> None:
        self.state["sound_volumes"][sound_id] = _clamp_volume(value, 0.55)
        if persist:
            self.save()

    def clear_active_sounds(self) -> None:
        self.state["active_sounds"] = []
        self.save()

    def set_active(self, sound_id: str, active: bool) -> None:
        if not self.sound_by_id(sound_id):
            return
        active_ids = set(self.state["active_sounds"])
        if active:
            if self.get_volume(sound_id) <= 0:
                self.state["sound_volumes"][sound_id] = 0.55
            active_ids.add(sound_id)
        else:
            active_ids.discard(sound_id)
        self.state["active_sounds"] = sorted(active_ids)
        self.save()

    def active_mix(self) -> dict[str, float]:
        return {
            sound_id: self.get_volume(sound_id)
            for sound_id in self.state["active_sounds"]
            if self.sound_by_id(sound_id) is not None
        }

    def apply_mix(self, mix: dict[str, Any]) -> tuple[int, int]:
        known = {sound["id"] for sound in self.all_sounds()}
        active: dict[str, float] = {}
        unknown = 0
        for sound_id, value in mix.items():
            if not isinstance(sound_id, str) or sound_id not in known:
                unknown += 1
                continue
            volume = _clamp_volume(value, 0.0)
            if volume > 0:
                active[sound_id] = volume
                self.state["sound_volumes"][sound_id] = volume
        self.state["active_sounds"] = sorted(active)
        self.save()
        return len(active), unknown

    def presets(self) -> list[dict[str, Any]]:
        return copy.deepcopy(self.state["presets"])

    def preset_by_id(self, preset_id: str) -> dict[str, Any] | None:
        return next((item for item in self.state["presets"] if item.get("id") == preset_id), None)

    def apply_preset(self, preset_id: str) -> tuple[int, int]:
        preset = self.preset_by_id(preset_id)
        if not preset:
            return 0, 0
        return self.apply_mix(preset.get("mix", {}))

    def save_preset(self, name: str, mix: dict[str, Any] | None = None) -> dict[str, Any]:
        clean_name = _clean_name(name)
        if not clean_name:
            raise ValueError("Give the preset a name")
        selected = mix if mix is not None else self.active_mix()
        known = {sound["id"] for sound in self.all_sounds()}
        clean_mix = {
            sound_id: _clamp_volume(volume)
            for sound_id, volume in selected.items()
            if sound_id in known and _clamp_volume(volume) > 0
        }
        preset = {
            "id": f"user:{uuid.uuid4().hex}",
            "name": clean_name,
            "builtin": False,
            "mix": clean_mix,
        }
        self.state["presets"].append(preset)
        self.save()
        return copy.deepcopy(preset)

    def delete_preset(self, preset_id: str) -> bool:
        before = len(self.state["presets"])
        self.state["presets"] = [
            item for item in self.state["presets"] if item.get("id") != preset_id or item.get("builtin")
        ]
        changed = len(self.state["presets"]) != before
        if changed:
            self.save()
        return changed

    def set_theme(self, theme: str) -> None:
        self.state["theme"] = "light" if theme == "light" else "dark"
        self.save()

    def set_accent(self, color: str) -> None:
        self.state["accent"] = color if color in ACCENTS.values() else DEFAULT_ACCENT
        self.save()

    def set_master_volume(self, value: float, persist: bool = True) -> None:
        self.state["master_volume"] = _clamp_volume(value, 0.8)
        if persist:
            self.save()

    def add_category(self, name: str, icon: str) -> dict[str, Any]:
        clean_name = _clean_name(name)
        if not clean_name:
            raise ValueError("Give the category a name")
        category = {
            "id": f"user:{uuid.uuid4().hex}",
            "name": clean_name,
            "icon": icon or "🔊",
            "custom": True,
        }
        self.state["custom_categories"].append(category)
        self.save()
        return copy.deepcopy(category)

    def update_category(self, category_id: str, name: str, icon: str) -> None:
        clean_name = _clean_name(name)
        if not clean_name:
            raise ValueError("Give the category a name")
        for category in self.state["custom_categories"]:
            if category.get("id") == category_id:
                category["name"] = clean_name
                category["icon"] = icon or "🔊"
                self.save()
                return
        if category_id not in {item["id"] for item in self.catalogue["categories"]}:
            raise ValueError("Category no longer exists")
        self.state["category_overrides"][category_id] = {"name": clean_name, "icon": icon or "🔊"}
        self.save()

    def remove_category(self, category_id: str) -> int:
        category = next(
            (item for item in self.state["custom_categories"] if item.get("id") == category_id), None
        )
        if not category:
            return 0
        moved = 0
        for sound in self.state["custom_sounds"]:
            if sound.get("category_id") == category_id:
                sound["category_id"] = "legacy"
                moved += 1
        for sound_id, override in list(self.state["sound_overrides"].items()):
            if isinstance(override, dict) and override.get("category_id") == category_id:
                override["category_id"] = "legacy"
                moved += 1
        self.state["custom_categories"] = [
            item for item in self.state["custom_categories"] if item.get("id") != category_id
        ]
        self.save()
        return moved

    def update_sound(self, sound_id: str, name: str, icon: str, category_id: str) -> None:
        if not self.sound_by_id(sound_id):
            raise ValueError("Sound no longer exists")
        if category_id not in self.category_ids():
            raise ValueError("Choose an existing category")
        clean_name = _clean_name(name)
        if not clean_name:
            raise ValueError("Give the sound a name")
        self.state["sound_overrides"][sound_id] = {
            "name": clean_name,
            "icon": icon or "🔊",
            "category_id": category_id,
        }
        self.save()

    def add_custom_sound(self, source: Path | str, name: str, category_id: str, icon: str = "🔊") -> dict[str, Any]:
        path = Path(source)
        if not path.is_file():
            raise ValueError("The selected audio file could not be read")
        suffix = path.suffix.lower()
        if suffix not in AUDIO_EXTENSIONS:
            raise ValueError("Choose an MP3, OGG, WAV, FLAC, M4A, AAC, OPUS or WEBM audio file")
        if path.stat().st_size > 100 * 1024 * 1024:
            raise ValueError("Audio files are limited to 100 MB")
        if category_id not in self.category_ids():
            raise ValueError("Choose an existing category")
        filename = f"{uuid.uuid4().hex}{suffix}"
        destination = self.custom_sounds_dir / filename
        shutil.copy2(path, destination)
        return self._register_custom_sound(destination, filename, name, category_id, icon)

    def add_custom_sound_bytes(
        self, data: bytes, filename: str, name: str, category_id: str, icon: str = "🔊"
    ) -> dict[str, Any]:
        suffix = Path(filename).suffix.lower()
        if suffix not in AUDIO_EXTENSIONS:
            raise ValueError("Unsupported audio type in sound pack")
        if len(data) > 100 * 1024 * 1024:
            raise ValueError("Audio files are limited to 100 MB")
        if category_id not in self.category_ids():
            raise ValueError("Choose an existing category")
        generated = f"{uuid.uuid4().hex}{suffix}"
        destination = self.custom_sounds_dir / generated
        destination.write_bytes(data)
        return self._register_custom_sound(destination, generated, name, category_id, icon)

    def _register_custom_sound(
        self, path: Path, filename: str, name: str, category_id: str, icon: str
    ) -> dict[str, Any]:
        clean_name = _clean_name(name, path.stem)
        if not clean_name:
            path.unlink(missing_ok=True)
            raise ValueError("Give the sound a name")
        sound = {
            "id": f"custom:{uuid.uuid4().hex}",
            "name": clean_name,
            "category_id": category_id,
            "icon": icon or "🔊",
            "file": f"custom/{filename}",
            "custom": True,
            "storage": "custom",
        }
        self.state["custom_sounds"].append(sound)
        self.state["sound_volumes"][sound["id"]] = 0.55
        self.save()
        return copy.deepcopy(sound)

    def custom_sounds(self) -> list[dict[str, Any]]:
        custom_ids = {item.get("id") for item in self.state["custom_sounds"]}
        return [sound for sound in self.all_sounds() if sound.get("id") in custom_ids]

    def remove_custom_sound(self, sound_id: str) -> bool:
        match = next((item for item in self.state["custom_sounds"] if item.get("id") == sound_id), None)
        if not match:
            return False
        path = self._resolve_sound({**match, "storage": "custom"})
        self.state["custom_sounds"] = [item for item in self.state["custom_sounds"] if item.get("id") != sound_id]
        self.state["sound_overrides"].pop(sound_id, None)
        self.state["sound_volumes"].pop(sound_id, None)
        self.state["active_sounds"] = [item for item in self.state["active_sounds"] if item != sound_id]
        self.save()
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass
        return True

    def copy_icon(self, source: Path | str) -> str:
        path = Path(source)
        if not path.is_file() or path.suffix.lower() not in IMAGE_EXTENSIONS:
            raise ValueError("Choose a PNG, JPG, WEBP or SVG image")
        if path.stat().st_size > 10 * 1024 * 1024:
            raise ValueError("Icon images are limited to 10 MB")
        filename = f"{uuid.uuid4().hex}{path.suffix.lower()}"
        shutil.copy2(path, self.icons_dir / filename)
        return f"image:{filename}"

    def import_preset(self, data: dict[str, Any]) -> tuple[dict[str, Any], int, int]:
        if data.get("format") != "moodlanket-preset" or data.get("version") != 1:
            raise ValueError("This is not a supported Moodlanket preset")
        name = _clean_name(data.get("name"), "Imported preset")
        mix = data.get("mix")
        if not isinstance(mix, dict) or len(mix) > 500:
            raise ValueError("The preset mix is invalid or too large")
        known = {sound["id"] for sound in self.all_sounds()}
        unknown = sum(1 for sound_id in mix if sound_id not in known)
        preset = self.save_preset(name, mix)
        loaded, _ignored = self.apply_mix(preset["mix"])
        return preset, loaded, unknown

    def _discard_missing_active_sounds(self) -> None:
        available = {sound["id"] for sound in self.all_sounds() if Path(sound["path"]).is_file()}
        active = [sound_id for sound_id in self.state["active_sounds"] if sound_id in available]
        if active != self.state["active_sounds"]:
            self.state["active_sounds"] = active
            self.save()
