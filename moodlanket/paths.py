"""Resource and per-user data locations for Moodlanket."""
from __future__ import annotations

import os
import sys
from pathlib import Path


def resource_root() -> Path:
    """Find the installed read-only application data directory."""
    override = os.environ.get("MOODLANKET_DATA")
    candidates: list[Path] = []
    if override:
        candidates.append(Path(override).expanduser())

    frozen_root = getattr(sys, "_MEIPASS", None)
    if frozen_root:
        candidates.append(Path(frozen_root) / "data")

    # Source checkout and an unbundled Windows development install.
    candidates.append(Path(__file__).resolve().parent.parent / "data")

    # Flatpak / conventional Linux installation locations.
    candidates.extend(
        [
            Path("/app/share/moodlanket"),
            Path(sys.prefix) / "share" / "moodlanket",
            Path("/usr/share/moodlanket"),
        ]
    )
    for candidate in candidates:
        if (candidate / "catalog.json").is_file():
            return candidate
    raise FileNotFoundError("Moodlanket data files could not be found")


def user_data_root() -> Path:
    """Return a writable, platform-appropriate directory for the user library."""
    explicit = os.environ.get("MOODLANKET_USER_DATA")
    if explicit:
        return Path(explicit).expanduser()

    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
        return base / "Moodlanket"

    base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    return base / "moodlanket"
