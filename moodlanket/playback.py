"""GStreamer-backed concurrent looping audio players."""
from __future__ import annotations

import math
from pathlib import Path
from typing import Callable

from gi.repository import GLib, Gst


class LoopingPlayer:
    def __init__(self, sound_id: str, path: str, on_error: Callable[[str, str], None] | None = None) -> None:
        self.sound_id = sound_id
        self.path = Path(path)
        self.on_error = on_error
        self.pipeline = Gst.ElementFactory.make("playbin", f"moodlanket-{sound_id.replace(':', '-')}")
        if self.pipeline is None:
            raise RuntimeError("GStreamer could not create an audio player")
        self.pipeline.set_property("uri", self.path.resolve().as_uri())
        self.bus = self.pipeline.get_bus()
        self.bus.add_signal_watch()
        self.bus_handler = self.bus.connect("message", self._on_message)
        self.closed = False

    def _on_message(self, _bus, message) -> None:
        if self.closed:
            return
        if message.type == Gst.MessageType.EOS:
            # Seek at EOS instead of rebuilding the decoder; this keeps loop seams short.
            result = self.pipeline.seek_simple(
                Gst.Format.TIME,
                Gst.SeekFlags.FLUSH | Gst.SeekFlags.KEY_UNIT,
                0,
            )
            if result:
                self.pipeline.set_state(Gst.State.PLAYING)
            else:
                self.pipeline.set_state(Gst.State.READY)
                self.pipeline.set_state(Gst.State.PLAYING)
        elif message.type == Gst.MessageType.ERROR:
            error, debug = message.parse_error()
            self.stop()
            if self.on_error:
                detail = error.message if error else "Unknown audio decoder error"
                self.on_error(self.sound_id, detail)

    def play(self) -> None:
        if not self.closed:
            self.pipeline.set_state(Gst.State.PLAYING)

    def pause(self) -> None:
        if not self.closed:
            self.pipeline.set_state(Gst.State.PAUSED)

    def set_volume(self, volume: float) -> None:
        if not self.closed:
            value = float(volume)
            if not math.isfinite(value):
                value = 0.0
            self.pipeline.set_property("volume", min(1.0, max(0.0, value)))

    def stop(self) -> None:
        if self.closed:
            return
        self.closed = True
        self.pipeline.set_state(Gst.State.NULL)
        try:
            self.bus.disconnect(self.bus_handler)
            self.bus.remove_signal_watch()
        except (TypeError, RuntimeError):
            pass


class AudioMixer:
    """Keeps one independent GStreamer playbin per selected sound."""

    def __init__(self, on_error: Callable[[str, str], None] | None = None) -> None:
        self.players: dict[str, LoopingPlayer] = {}
        self.active_sounds: dict[str, tuple[str, float]] = {}
        self.playing = False
        self.master_volume = 0.8
        self._fade_source = 0
        self._fade_multiplier = 1.0
        self._fade_original_master = self.master_volume
        self.on_error = on_error

    def _player_error(self, sound_id: str, message: str) -> None:
        self.remove_sound(sound_id)
        if self.on_error:
            self.on_error(sound_id, message)

    def _ensure_player(self, sound_id: str) -> LoopingPlayer | None:
        if sound_id in self.players:
            return self.players[sound_id]
        record = self.active_sounds.get(sound_id)
        if not record:
            return None
        path, _volume = record
        if not Path(path).is_file():
            self._player_error(sound_id, "Sound file not found")
            return None
        try:
            player = LoopingPlayer(sound_id, path, self._player_error)
        except Exception as error:  # GStreamer may lack a decoder/plugin for this file.
            self._player_error(sound_id, str(error))
            return None
        self.players[sound_id] = player
        self._update_player_volume(sound_id)
        return player

    def _update_player_volume(self, sound_id: str) -> None:
        player = self.players.get(sound_id)
        record = self.active_sounds.get(sound_id)
        if player and record:
            _path, volume = record
            player.set_volume(volume * self.master_volume * self._fade_multiplier)

    def set_sound(self, sound_id: str, path: str, volume: float, active: bool) -> None:
        if not active:
            self.remove_sound(sound_id)
            return
        try:
            level = float(volume)
        except (TypeError, ValueError):
            level = 0.0
        if not math.isfinite(level):
            level = 0.0
        self.active_sounds[sound_id] = (path, min(1.0, max(0.0, level)))
        player = self._ensure_player(sound_id)
        if player:
            self._update_player_volume(sound_id)
            if self.playing:
                player.play()
            else:
                player.pause()

    def remove_sound(self, sound_id: str) -> None:
        self.active_sounds.pop(sound_id, None)
        player = self.players.pop(sound_id, None)
        if player:
            player.stop()
        if not self.active_sounds:
            self.playing = False

    def set_sound_volume(self, sound_id: str, volume: float) -> None:
        current = self.active_sounds.get(sound_id)
        if current:
            self.active_sounds[sound_id] = (current[0], min(1.0, max(0.0, float(volume))))
            self._update_player_volume(sound_id)

    def set_master_volume(self, volume: float) -> None:
        try:
            value = float(volume)
        except (TypeError, ValueError):
            value = self.master_volume
        if not math.isfinite(value):
            value = self.master_volume
        self.master_volume = min(1.0, max(0.0, value))
        self._fade_original_master = self.master_volume
        for sound_id in tuple(self.players):
            self._update_player_volume(sound_id)

    def set_playing(self, playing: bool) -> None:
        self.cancel_fade(restore_volume=True)
        self.playing = bool(playing)
        if self.playing:
            for sound_id in list(self.active_sounds):
                player = self._ensure_player(sound_id)
                if player:
                    player.play()
        else:
            for player in tuple(self.players.values()):
                player.pause()

    def fade_out(self, seconds: float = 8.0, finished: Callable[[], None] | None = None) -> None:
        self.cancel_fade(restore_volume=True)
        if not self.playing or not self.players:
            self.set_playing(False)
            if finished:
                finished()
            return
        duration = max(0.1, float(seconds))
        started = GLib.get_monotonic_time() / 1_000_000.0
        self._fade_original_master = self.master_volume

        def tick() -> bool:
            elapsed = GLib.get_monotonic_time() / 1_000_000.0 - started
            progress = min(1.0, elapsed / duration)
            self._fade_multiplier = 1.0 - progress
            for sound_id in tuple(self.players):
                self._update_player_volume(sound_id)
            if progress >= 1.0:
                self._fade_source = 0
                self._fade_multiplier = 1.0
                self.playing = False
                for player in tuple(self.players.values()):
                    player.pause()
                for sound_id in tuple(self.players):
                    self._update_player_volume(sound_id)
                if finished:
                    finished()
                return GLib.SOURCE_REMOVE
            return GLib.SOURCE_CONTINUE

        self._fade_source = GLib.timeout_add(100, tick)

    def cancel_fade(self, restore_volume: bool = False) -> None:
        if self._fade_source:
            GLib.source_remove(self._fade_source)
            self._fade_source = 0
        self._fade_multiplier = 1.0
        if restore_volume:
            for sound_id in tuple(self.players):
                self._update_player_volume(sound_id)

    def close(self) -> None:
        self.cancel_fade()
        for player in tuple(self.players.values()):
            player.stop()
        self.players.clear()
        self.active_sounds.clear()
        self.playing = False
