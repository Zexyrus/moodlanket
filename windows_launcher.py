"""PyInstaller entry point that configures the bundled GTK/GStreamer runtime."""
from __future__ import annotations

import os
import sys
from pathlib import Path


def _prepare_windows_runtime() -> None:
    app_dir = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
    runtime = app_dir / "runtime"
    if not runtime.is_dir():
        # PyInstaller's one-file extraction layout is useful for local diagnostics.
        runtime = Path(getattr(sys, "_MEIPASS", app_dir)) / "runtime"
    runtime = runtime.resolve()
    bin_dir = runtime / "bin"
    lib_dir = runtime / "lib"
    share_dir = runtime / "share"

    def set_path(name: str, value: Path) -> None:
        if value.exists():
            os.environ[name] = str(value)

    if bin_dir.is_dir():
        os.environ["PATH"] = str(bin_dir) + os.pathsep + os.environ.get("PATH", "")
    set_path("GTK_DATA_PREFIX", runtime)
    set_path("GTK_EXE_PREFIX", runtime)
    set_path("GI_TYPELIB_PATH", lib_dir / "girepository-1.0")
    set_path("GSETTINGS_SCHEMA_DIR", share_dir / "glib-2.0" / "schemas")
    set_path("GIO_EXTRA_MODULES", lib_dir / "gio" / "modules")
    set_path("GST_PLUGIN_PATH_1_0", lib_dir / "gstreamer-1.0")
    set_path("GST_PLUGIN_SYSTEM_PATH_1_0", lib_dir / "gstreamer-1.0")
    set_path("GST_PLUGIN_SCANNER", runtime / "libexec" / "gstreamer-1.0" / "gst-plugin-scanner.exe")
    if share_dir.is_dir():
        os.environ["XDG_DATA_DIRS"] = str(share_dir) + os.pathsep + os.environ.get("XDG_DATA_DIRS", "")

    local_app_data = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    registry_dir = local_app_data / "Moodlanket"
    registry_dir.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("GST_REGISTRY", str(registry_dir / "gst-registry.bin"))


if __name__ == "__main__":
    _prepare_windows_runtime()
    from moodlanket.app import main

    raise SystemExit(main())
