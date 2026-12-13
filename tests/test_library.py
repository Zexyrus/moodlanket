from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from moodlanket.library import Library
from moodlanket.sharing import (
    decode_preset_string,
    encode_preset_string,
    export_sound_pack,
    import_sound_pack,
    make_preset_data,
)


class LibraryTests(unittest.TestCase):
    def test_catalogue_has_moodist_categories_and_legacy_sounds(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            library = Library(data_dir=Path(directory) / "user")
            categories = library.categories()
            self.assertEqual(
                [category["name"] for category in categories],
                ["Nature", "Rain", "Animals", "Urban", "Places", "Transport", "Things", "Noise", "Legacy"],
            )
            counts = {category["name"]: len(category["sounds"]) for category in categories}
            self.assertEqual(sum(counts[name] for name in ("Nature", "Rain", "Animals", "Urban", "Places", "Transport", "Things", "Noise")), 84)
            self.assertEqual(counts["Legacy"], 14)
            self.assertTrue(all(Path(sound["path"]).is_file() for category in categories for sound in category["sounds"]))

    def test_library_persists_custom_category_sound_and_icon_override(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            user_dir = Path(directory) / "user"
            source = Path(directory) / "test.wav"
            source.write_bytes(b"test audio")
            library = Library(data_dir=user_dir)
            category = library.add_category("My sounds", "🌙")
            sound = library.add_custom_sound(source, "Little rain", category["id"], "🌧️")
            library.update_sound(sound["id"], "Night rain", "💧", "legacy")
            library.update_category(category["id"], "Personal", "⭐")

            reloaded = Library(data_dir=user_dir)
            loaded = reloaded.sound_by_id(sound["id"])
            self.assertEqual(loaded["name"], "Night rain")
            self.assertEqual(loaded["icon"], "💧")
            self.assertEqual(loaded["category_id"], "legacy")
            self.assertEqual(reloaded.category_by_id(category["id"])["name"], "Personal")
            self.assertTrue(Path(loaded["path"]).is_file())

    def test_preset_string_roundtrip_and_unknown_sound_handling(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            library = Library(data_dir=Path(directory) / "user")
            data = make_preset_data(
                "River break",
                {"moodist:nature/river": 0.7, "not-installed:sound": 0.2},
            )
            encoded = encode_preset_string(data)
            decoded = decode_preset_string(encoded)
            self.assertEqual(decoded["name"], "River break")
            self.assertEqual(decoded["mix"]["moodist:nature/river"], 0.7)
            preset, loaded, unknown = library.import_preset(decoded)
            self.assertEqual(preset["name"], "River break")
            self.assertEqual(loaded, 1)
            self.assertEqual(unknown, 1)
            self.assertEqual(library.active_mix(), {"moodist:nature/river": 0.7})

    def test_sound_pack_roundtrip_includes_audio_and_custom_category(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            source = base / "wind-chime.wav"
            source.write_bytes(b"some sample sound data")
            first = Library(data_dir=base / "first")
            category = first.add_category("Home recordings", "🎙️")
            first.add_custom_sound(source, "Wind chime", category["id"], "🎐")
            archive = base / "sound-pack.zip"
            self.assertEqual(export_sound_pack(first, archive), 1)

            second = Library(data_dir=base / "second")
            self.assertEqual(import_sound_pack(second, archive), 1)
            imported_category = next(item for item in second.categories() if item["name"] == "Home recordings")
            imported_sound = imported_category["sounds"][0]
            self.assertEqual(imported_sound["name"], "Wind chime")
            self.assertEqual(imported_sound["icon"], "🎐")
            self.assertEqual(Path(imported_sound["path"]).read_bytes(), source.read_bytes())

    def test_sound_pack_rejects_traversal_paths(self) -> None:
        import zipfile

        with tempfile.TemporaryDirectory() as directory:
            archive = Path(directory) / "unsafe.zip"
            manifest = {
                "format": "moodlanket-sound-pack",
                "version": 1,
                "categories": [],
                "sounds": [{"name": "bad", "file": "../escape.wav", "category_id": "legacy"}],
            }
            with zipfile.ZipFile(archive, "w") as output:
                output.writestr("manifest.json", json.dumps(manifest))
                output.writestr("../escape.wav", b"not extracted")
            library = Library(data_dir=Path(directory) / "user")
            with self.assertRaises(ValueError):
                import_sound_pack(library, archive)
            self.assertEqual(library.custom_sounds(), [])

    def test_preset_decoder_rejects_wrong_format(self) -> None:
        with self.assertRaises(ValueError):
            decode_preset_string('{"format":"unknown","version":1,"mix":{}}')


if __name__ == "__main__":
    unittest.main()
