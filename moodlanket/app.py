"""Application entry point and file-open integration."""
from __future__ import annotations

import sys
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("Gst", "1.0")
from gi.repository import Adw, Gio, Gst

from moodlanket import APP_ID
from moodlanket.library import Library
from moodlanket.sharing import import_sound_pack, load_preset_file
from moodlanket.ui import MainWindow


class MoodlanketApplication(Adw.Application):
    def __init__(self) -> None:
        super().__init__(
            application_id=APP_ID,
            flags=Gio.ApplicationFlags.HANDLES_OPEN,
        )
        self.library: Library | None = None
        self.window: MainWindow | None = None

    def do_activate(self) -> None:
        if self.window is None:
            self.library = Library()
            self.window = MainWindow(self, self.library)
        self.window.present()

    def do_open(self, files, n_files: int, _hint: str) -> None:
        self.do_activate()
        if not self.window:
            return
        for file in files[:n_files]:
            path_text = file.get_path()
            if not path_text:
                self.window._toast("Only local preset and sound-pack files are supported")
                continue
            path = Path(path_text)
            try:
                if path.suffix.lower() == ".zip":
                    count = import_sound_pack(self.library, path)
                    self.window.rebuild_sound_view()
                    self.window._toast(f"Imported {count} personal sound(s)")
                else:
                    data = load_preset_file(path)
                    self.window._import_preset_data(data)
            except Exception as error:
                self.window._toast(str(error))


def main(argv: list[str] | None = None) -> int:
    Gst.init(None)
    application = MoodlanketApplication()
    return application.run(argv if argv is not None else sys.argv)
