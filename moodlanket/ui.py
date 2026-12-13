"""GTK4 user interface for Moodlanket."""
from __future__ import annotations

import math
import time
from pathlib import Path
from typing import Any, Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, GLib, Gtk

from moodlanket import APP_NAME, VERSION
from moodlanket.library import ACCENTS, Library
from moodlanket.playback import AudioMixer
from moodlanket.sharing import (
    decode_preset_string,
    encode_preset_string,
    export_sound_pack,
    import_sound_pack,
    load_preset_file,
    make_preset_data,
    save_preset_file,
)


EMOJI_CHOICES = [
    "🔊", "🎵", "🌿", "🌲", "🌧️", "🌊", "🔥", "💨", "❄️", "☁️",
    "🐦", "🐾", "🐸", "🐺", "🐈", "🐕", "🐝", "🏙️", "🏠", "📍",
    "🚆", "🚗", "✈️", "🚢", "☕", "📚", "🕯️", "🧘", "🌙", "⭐",
    "🪵", "🧰", "🎚️", "🌫️", "💧", "🍃", "🪨", "🎐", "📻", "🫧",
]

AUDIO_PATTERNS = ["*.mp3", "*.ogg", "*.oga", "*.opus", "*.wav", "*.flac", "*.m4a", "*.aac", "*.webm"]
IMAGE_PATTERNS = ["*.png", "*.jpg", "*.jpeg", "*.webp", "*.svg"]


def _make_icon(icon_value: str, size: int, library: Library) -> Gtk.Widget:
    icon_path = library.icon_path(icon_value)
    if icon_path:
        widget: Gtk.Widget = Gtk.Image.new_from_file(str(icon_path))
        widget.set_pixel_size(size)
        widget.set_size_request(size + 18, size + 18)
    else:
        label = Gtk.Label(label=icon_value if icon_value and not icon_value.startswith("image:") else "🔊")
        label.set_halign(Gtk.Align.CENTER)
        label.set_valign(Gtk.Align.CENTER)
        label.set_size_request(size + 18, size + 18)
        label.add_css_class("sound-icon")
        label.set_margin_top(2)
        widget = label
    widget.add_css_class("sound-icon")
    widget.set_halign(Gtk.Align.CENTER)
    widget.set_valign(Gtk.Align.CENTER)
    return widget


def _dialog(
    parent: Gtk.Window,
    title: str,
    accept_label: str = "_Save",
    cancel_label: str | None = "_Cancel",
) -> Gtk.Dialog:
    dialog = Gtk.Dialog(title=title, transient_for=parent, modal=True)
    dialog.set_resizable(False)
    if cancel_label:
        dialog.add_button(cancel_label, Gtk.ResponseType.CANCEL)
    if accept_label:
        accept = dialog.add_button(accept_label, Gtk.ResponseType.ACCEPT)
        dialog.set_default_widget(accept)
    return dialog


def _form_row(title: str, control: Gtk.Widget) -> Gtk.Box:
    row = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
    label = Gtk.Label(label=title)
    label.set_xalign(0)
    label.add_css_class("dim-label")
    row.append(label)
    row.append(control)
    return row


class SoundTile(Gtk.Box):
    """A Blanket-like sound tile with a loop toggle, volume and edit menu."""

    def __init__(self, window: "MainWindow", sound: dict[str, Any]) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        self.window = window
        self.sound = sound
        self.add_css_class("sound-card")
        self.set_size_request(124, 142)
        self.set_hexpand(True)
        self.set_valign(Gtk.Align.START)

        top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        top.set_halign(Gtk.Align.FILL)
        top.set_valign(Gtk.Align.CENTER)

        self.main_button = Gtk.Button()
        self.main_button.set_hexpand(True)
        self.main_button.set_has_frame(False)
        self.main_button.add_css_class("sound-main")
        self.main_button.set_tooltip_text(f"Play or stop {sound['name']}")
        contents = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        self.icon_widget = _make_icon(str(sound.get("icon", "🔊")), 40, window.library)
        contents.append(self.icon_widget)
        self.title_label = Gtk.Label(label=sound["name"])
        self.title_label.set_wrap(True)
        self.title_label.set_justify(Gtk.Justification.CENTER)
        self.title_label.set_xalign(0.5)
        self.title_label.set_lines(2)
        self.title_label.set_max_width_chars(13)
        self.title_label.add_css_class("sound-title")
        contents.append(self.title_label)
        self.main_button.set_child(contents)
        self.main_button.connect("clicked", lambda *_: window.toggle_sound(sound["id"]))
        top.append(self.main_button)

        self.menu_button = Gtk.MenuButton()
        self.menu_button.set_icon_name("view-more-symbolic")
        self.menu_button.add_css_class("flat")
        self.menu_button.set_valign(Gtk.Align.START)
        self.menu_button.set_tooltip_text(f"Options for {sound['name']}")
        self._build_menu()
        top.append(self.menu_button)
        self.append(top)

        self.volume = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0.0, 1.0, 0.01)
        self.volume.set_draw_value(False)
        self.volume.set_hexpand(True)
        self.volume.set_size_request(90, 22)
        self.volume.set_tooltip_text(f"Volume for {sound['name']}")
        self._setting_value = True
        self.volume.set_value(float(sound.get("volume", 0.55)))
        self._setting_value = False
        self.volume.connect("value-changed", self._volume_changed)
        self.append(self.volume)
        self.set_active(bool(sound.get("active", False)))

    def _build_menu(self) -> None:
        popover = Gtk.Popover()
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        box.set_margin_top(6)
        box.set_margin_bottom(6)
        box.set_margin_start(6)
        box.set_margin_end(6)
        edit = Gtk.Button(label="Edit sound…")
        edit.set_has_frame(False)
        edit.connect("clicked", lambda *_: self.window.edit_sound(self.sound["id"]))
        box.append(edit)
        if self.sound.get("custom"):
            remove = Gtk.Button(label="Remove sound…")
            remove.set_has_frame(False)
            remove.connect("clicked", lambda *_: self.window.confirm_remove_sound(self.sound["id"]))
            box.append(remove)
        popover.set_child(box)
        self.menu_button.set_popover(popover)

    def _volume_changed(self, scale: Gtk.Scale) -> None:
        if not self._setting_value:
            self.window.change_sound_volume(self.sound["id"], scale.get_value())

    def set_active(self, active: bool) -> None:
        if active:
            self.add_css_class("active")
            self.icon_widget.add_css_class("active")
            self.volume.set_opacity(1.0)
        else:
            self.remove_css_class("active")
            self.icon_widget.remove_css_class("active")
            self.volume.set_opacity(0.55)

    def update_record(self, sound: dict[str, Any]) -> None:
        self.sound = sound
        self.title_label.set_text(sound["name"])
        self.main_button.set_tooltip_text(f"Play or stop {sound['name']}")
        self._setting_value = True
        self.volume.set_value(float(sound.get("volume", 0.55)))
        self._setting_value = False
        self.set_active(bool(sound.get("active", False)))


class MainWindow(Adw.ApplicationWindow):
    def __init__(self, application: Adw.Application, library: Library) -> None:
        super().__init__(application=application)
        self.library = library
        self.mixer = AudioMixer(self._on_audio_error)
        self.mixer.set_master_volume(float(library.state.get("master_volume", 0.8)))
        self.set_title(APP_NAME)
        self.set_default_size(980, 760)
        self.set_size_request(440, 520)
        self.add_css_class("moodlanket-window")
        self._save_source = 0
        self._search_source = 0
        self._sleep_source = 0
        self._sleep_deadline: float | None = None
        self._tiles: dict[str, SoundTile] = {}
        self._css_provider = Gtk.CssProvider()
        self._build_ui()
        self._apply_appearance()
        self.rebuild_sound_view()
        self._update_play_button()
        self._update_sleep_status()
        self.connect("close-request", self._on_close_request)

    def _build_ui(self) -> None:
        toolbar = Adw.ToolbarView()
        header = Adw.HeaderBar()
        header.set_show_end_title_buttons(True)

        self.preset_button = Gtk.MenuButton()
        preset_contents = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        preset_icon = Gtk.Image.new_from_icon_name("document-open-recent-symbolic")
        preset_contents.append(preset_icon)
        preset_contents.append(Gtk.Label(label="Presets"))
        self.preset_button.set_child(preset_contents)
        self.preset_button.set_tooltip_text("Choose or share a sound mix")
        header.pack_start(self.preset_button)

        self.timer_button = Gtk.Button.new_from_icon_name("alarm-symbolic")
        self.timer_button.set_tooltip_text("Sleep timer")
        self.timer_button.connect("clicked", lambda *_: self.show_sleep_timer())
        header.pack_end(self.timer_button)

        share_button = Gtk.Button.new_from_icon_name("document-send-symbolic")
        share_button.set_tooltip_text("Share current mix")
        share_button.connect("clicked", lambda *_: self.show_share_dialog())
        header.pack_end(share_button)

        self.header_menu_button = Gtk.MenuButton()
        self.header_menu_button.set_icon_name("open-menu-symbolic")
        self.header_menu_button.set_tooltip_text("More options")
        header.pack_end(self.header_menu_button)
        self._build_header_menu()
        toolbar.add_top_bar(header)

        self.toast_overlay = Adw.ToastOverlay()
        self.scroller = Gtk.ScrolledWindow()
        self.scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.scroller.set_hexpand(True)
        self.scroller.set_vexpand(True)
        self.content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        self.content.set_margin_top(16)
        self.content.set_margin_bottom(18)
        self.content.set_margin_start(20)
        self.content.set_margin_end(20)

        self.search_entry = Gtk.SearchEntry()
        self.search_entry.set_placeholder_text("Search sounds")
        self.search_entry.set_tooltip_text("Search across sound names and categories")
        self.search_entry.connect("search-changed", self._on_search_changed)
        self.content.append(self.search_entry)

        self.section_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=22)
        self.content.append(self.section_box)
        self.scroller.set_child(self.content)
        self.toast_overlay.set_child(self.scroller)
        toolbar.set_content(self.toast_overlay)

        action_bar = Gtk.ActionBar()
        self.sleep_status = Gtk.Label(label="")
        self.sleep_status.add_css_class("dim-label")
        self.sleep_status.set_visible(False)
        action_bar.pack_start(self.sleep_status)

        center = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=18)
        center.set_halign(Gtk.Align.CENTER)

        self.volume_button = Gtk.MenuButton()
        self.volume_button.set_icon_name("audio-speakers-symbolic")
        self.volume_button.set_tooltip_text("Master volume")
        self.volume_button.add_css_class("circular")
        self._build_volume_popover()
        center.append(self.volume_button)

        self.play_button = Gtk.Button.new_from_icon_name("media-playback-start-symbolic")
        self.play_button.add_css_class("playpause")
        self.play_button.add_css_class("suggested-action")
        self.play_button.set_tooltip_text("Play selected sounds")
        self.play_button.connect("clicked", lambda *_: self.toggle_playback())
        center.append(self.play_button)

        self.more_button = Gtk.MenuButton()
        self.more_button.set_icon_name("view-more-symbolic")
        self.more_button.set_tooltip_text("Sounds and tools")
        self.more_button.add_css_class("circular")
        self._build_more_menu()
        center.append(self.more_button)

        action_bar.set_center_widget(center)
        toolbar.add_bottom_bar(action_bar)
        self.set_content(toolbar)
        self._build_preset_popover()

    def _button_row(self, label: str, icon: str, callback: Callable[[], None]) -> Gtk.Button:
        button = Gtk.Button()
        button.set_has_frame(False)
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        image = Gtk.Image.new_from_icon_name(icon)
        row.append(image)
        text = Gtk.Label(label=label)
        text.set_xalign(0)
        text.set_hexpand(True)
        row.append(text)
        button.set_child(row)
        button.connect("clicked", lambda *_: callback())
        return button

    def _popover(self, button: Gtk.MenuButton, entries: list[tuple[str, str, Callable[[], None]]]) -> Gtk.Popover:
        popover = Gtk.Popover()
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        box.set_margin_top(6)
        box.set_margin_bottom(6)
        box.set_margin_start(6)
        box.set_margin_end(6)
        for label, icon, callback in entries:
            box.append(self._button_row(label, icon, callback))
        popover.set_child(box)
        button.set_popover(popover)
        return popover

    def _build_header_menu(self) -> None:
        self._popover(
            self.header_menu_button,
            [
                ("Import preset…", "document-open-symbolic", self.show_import_preset_dialog),
                ("Share current mix…", "document-send-symbolic", self.show_share_dialog),
                ("Preferences…", "preferences-system-symbolic", self.show_preferences),
                ("About Moodlanket", "help-about-symbolic", self.show_about),
            ],
        )

    def _build_more_menu(self) -> None:
        self._popover(
            self.more_button,
            [
                ("Add sound…", "list-add-symbolic", lambda: self.begin_add_sound()),
                ("Create category…", "folder-new-symbolic", self.show_add_category),
                ("Import sound ZIP…", "document-open-symbolic", self.begin_import_sound_pack),
                ("Export my sounds as ZIP…", "document-save-symbolic", self.begin_export_sound_pack),
                ("Breathing exercise…", "weather-clear-symbolic", self.show_breathing),
                ("Preferences…", "preferences-system-symbolic", self.show_preferences),
                ("About Moodlanket", "help-about-symbolic", self.show_about),
            ],
        )

    def _build_volume_popover(self) -> None:
        popover = Gtk.Popover()
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.set_margin_top(12)
        box.set_margin_bottom(12)
        box.set_margin_start(14)
        box.set_margin_end(14)
        box.set_size_request(250, -1)
        title = Gtk.Label(label="Master volume")
        title.set_xalign(0)
        title.add_css_class("heading")
        box.append(title)
        self.master_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0.0, 1.0, 0.01)
        self.master_scale.set_draw_value(False)
        self.master_scale.set_value(float(self.library.state.get("master_volume", 0.8)))
        self.master_scale.connect("value-changed", self._on_master_volume_changed)
        box.append(self.master_scale)
        helper = Gtk.Label(label="Controls the combined level of every sound.")
        helper.set_xalign(0)
        helper.add_css_class("dim-label")
        helper.set_wrap(True)
        box.append(helper)
        popover.set_child(box)
        self.volume_button.set_popover(popover)

    def _build_preset_popover(self) -> None:
        popover = Gtk.Popover()
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        box.set_size_request(275, -1)
        box.set_margin_top(7)
        box.set_margin_bottom(7)
        box.set_margin_start(7)
        box.set_margin_end(7)
        heading = Gtk.Label(label="Sound mixes")
        heading.set_xalign(0)
        heading.add_css_class("heading")
        heading.set_margin_start(8)
        heading.set_margin_bottom(3)
        box.append(heading)

        for preset in self.library.presets():
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
            button = self._button_row(
                preset.get("name", "Preset"),
                "media-playback-start-symbolic",
                lambda preset_id=preset["id"]: self.apply_preset(preset_id),
            )
            button.set_hexpand(True)
            row.append(button)
            if not preset.get("builtin"):
                remove = Gtk.Button.new_from_icon_name("user-trash-symbolic")
                remove.set_tooltip_text(f"Delete {preset.get('name', 'preset')}")
                remove.add_css_class("flat")
                remove.connect("clicked", lambda *_args, preset_id=preset["id"]: self.delete_preset(preset_id))
                row.append(remove)
            box.append(row)

        separator = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
        separator.set_margin_top(4)
        separator.set_margin_bottom(4)
        box.append(separator)
        box.append(self._button_row("Save current mix…", "document-save-symbolic", self.show_save_preset_dialog))
        box.append(self._button_row("Share current mix…", "document-send-symbolic", self.show_share_dialog))
        box.append(self._button_row("Import preset…", "document-open-symbolic", self.show_import_preset_dialog))
        popover.set_child(box)
        self.preset_button.set_popover(popover)

    def _apply_appearance(self) -> None:
        scheme = (
            Adw.ColorScheme.FORCE_LIGHT
            if self.library.state.get("theme") == "light"
            else Adw.ColorScheme.FORCE_DARK
        )
        Adw.StyleManager.get_default().set_color_scheme(scheme)
        accent = self.library.state.get("accent", ACCENTS["Ocean blue"])
        css = f"""
        .moodlanket-window {{
            background-color: @window_bg_color;
        }}
        .sound-card {{
            border-radius: 16px;
            padding: 6px 5px 2px;
            transition: background-color 160ms ease;
        }}
        .sound-card:hover {{ background-color: alpha(currentColor, 0.045); }}
        .sound-card.active {{ background-color: alpha({accent}, 0.11); }}
        .sound-main {{ padding: 4px; border-radius: 14px; background: transparent; box-shadow: none; }}
        .sound-main:hover {{ background: transparent; }}
        .sound-title {{ min-height: 34px; font-size: 0.94em; }}
        .sound-icon {{
            border-radius: 999px;
            padding: 6px;
            font-size: 38px;
            transition: background-color 180ms ease;
        }}
        .sound-icon.active {{ background-color: alpha({accent}, 0.23); }}
        .category-heading {{ margin-top: 2px; margin-bottom: 0; }}
        .category-heading .sound-icon {{ font-size: 22px; padding: 2px; }}
        .category-heading separator {{ opacity: 0.30; }}
        .category-heading label.category-title {{ font-size: 1.08em; font-weight: 650; }}
        button.playpause {{ padding: 8px; }}
        """
        try:
            self._css_provider.load_from_data(css.encode("utf-8"))
            display = Gdk.Display.get_default()
            if display:
                Gtk.StyleContext.add_provider_for_display(
                    display,
                    self._css_provider,
                    Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
                )
        except Exception:
            pass

    def _on_search_changed(self, _entry: Gtk.SearchEntry) -> None:
        if self._search_source:
            GLib.source_remove(self._search_source)
        self._search_source = GLib.timeout_add(120, self._finish_search)

    def _finish_search(self) -> bool:
        self._search_source = 0
        self.rebuild_sound_view()
        return GLib.SOURCE_REMOVE

    def rebuild_sound_view(self) -> None:
        old_scroll = self.scroller.get_vadjustment().get_value() if hasattr(self, "scroller") else 0
        while self.section_box.get_first_child():
            self.section_box.remove(self.section_box.get_first_child())
        self._tiles.clear()
        query = self.search_entry.get_text().strip().casefold()
        for category in self.library.categories():
            matches = []
            for sound in category.get("sounds", []):
                if not query or query in sound["name"].casefold() or query in category["name"].casefold():
                    matches.append(sound)
            if query and not matches:
                continue
            self.section_box.append(self._build_category_header(category))
            grid = Gtk.FlowBox()
            grid.set_selection_mode(Gtk.SelectionMode.NONE)
            grid.set_activate_on_single_click(True)
            grid.set_min_children_per_line(2)
            grid.set_max_children_per_line(6)
            grid.set_column_spacing(8)
            grid.set_row_spacing(8)
            grid.set_homogeneous(True)
            grid.set_valign(Gtk.Align.START)
            for sound in matches:
                tile = SoundTile(self, sound)
                self._tiles[sound["id"]] = tile
                grid.insert(tile, -1)
            self.section_box.append(grid)
        GLib.idle_add(self._restore_scroll, old_scroll)

    def _restore_scroll(self, value: float) -> bool:
        self.scroller.get_vadjustment().set_value(value)
        return GLib.SOURCE_REMOVE

    def _build_category_header(self, category: dict[str, Any]) -> Gtk.Widget:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=9)
        row.add_css_class("category-heading")
        row.set_margin_start(2)
        row.set_margin_end(2)
        row.append(_make_icon(str(category.get("icon", "🔊")), 22, self.library))
        title = Gtk.Label(label=category["name"])
        title.set_xalign(0)
        title.add_css_class("category-title")
        row.append(title)
        separator = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
        separator.set_hexpand(True)
        separator.set_valign(Gtk.Align.CENTER)
        row.append(separator)

        menu_button = Gtk.MenuButton()
        menu_button.set_icon_name("view-more-symbolic")
        menu_button.add_css_class("flat")
        entries = [
            ("Add sound here…", "list-add-symbolic", lambda cid=category["id"]: self.begin_add_sound(cid)),
            ("Edit category…", "document-edit-symbolic", lambda cid=category["id"]: self.edit_category(cid)),
        ]
        if category.get("custom"):
            entries.append(("Remove category…", "user-trash-symbolic", lambda cid=category["id"]: self.confirm_remove_category(cid)))
        self._popover(menu_button, entries)
        row.append(menu_button)
        return row

    def _schedule_save(self) -> None:
        if self._save_source:
            GLib.source_remove(self._save_source)
        self._save_source = GLib.timeout_add(400, self._save_later)

    def _save_later(self) -> bool:
        self._save_source = 0
        self.library.save()
        return GLib.SOURCE_REMOVE

    def _current_active_ids(self) -> set[str]:
        return set(self.library.state.get("active_sounds", []))

    def _sync_mixer(self, start: bool) -> None:
        self.mixer.close()
        self.mixer.set_master_volume(float(self.library.state.get("master_volume", 0.8)))
        active = self._current_active_ids()
        for sound in self.library.all_sounds():
            if sound["id"] in active:
                self.mixer.set_sound(sound["id"], sound["path"], sound["volume"], True)
        self.mixer.set_playing(bool(start and active))
        self._update_tile_states()
        self._update_play_button()

    def toggle_sound(self, sound_id: str) -> None:
        sound = self.library.sound_by_id(sound_id)
        if not sound:
            return
        active = sound_id not in self._current_active_ids()
        self.library.set_active(sound_id, active)
        if active:
            self.mixer.set_sound(sound_id, sound["path"], self.library.get_volume(sound_id), True)
            if not self.mixer.playing:
                # Like Blanket, activating a tile starts its sound immediately.
                self.mixer.set_playing(True)
        else:
            self.mixer.remove_sound(sound_id)
        self._update_tile_states()
        self._update_play_button()

    def change_sound_volume(self, sound_id: str, volume: float) -> None:
        self.library.set_volume(sound_id, volume, persist=False)
        active = sound_id in self._current_active_ids()
        if volume > 0.001:
            if not active:
                self.library.set_active(sound_id, True)
                sound = self.library.sound_by_id(sound_id)
                if sound:
                    self.mixer.set_sound(sound_id, sound["path"], volume, True)
                    if not self.mixer.playing:
                        self.mixer.set_playing(True)
            else:
                self.mixer.set_sound_volume(sound_id, volume)
        else:
            if active:
                self.library.set_active(sound_id, False)
            self.mixer.remove_sound(sound_id)
        self._schedule_save()
        self._update_tile_states()
        self._update_play_button()

    def _update_tile_states(self) -> None:
        active = self._current_active_ids()
        for sound_id, tile in self._tiles.items():
            tile.set_active(sound_id in active)

    def toggle_playback(self) -> None:
        if self.mixer.playing:
            self.mixer.set_playing(False)
            self._update_play_button()
            self._toast("Playback paused")
            return
        active = self._current_active_ids()
        if not active:
            self._toast("Choose one or more sounds first")
            return
        for sound in self.library.all_sounds():
            if sound["id"] in active and sound["id"] not in self.mixer.active_sounds:
                self.mixer.set_sound(sound["id"], sound["path"], sound["volume"], True)
        self.mixer.set_playing(True)
        self._update_play_button()

    def _update_play_button(self) -> None:
        if not hasattr(self, "play_button"):
            return
        if self.mixer.playing:
            self.play_button.set_icon_name("media-playback-pause-symbolic")
            self.play_button.set_tooltip_text("Pause all sounds")
        else:
            self.play_button.set_icon_name("media-playback-start-symbolic")
            self.play_button.set_tooltip_text("Play selected sounds")

    def _on_master_volume_changed(self, scale: Gtk.Scale) -> None:
        value = scale.get_value()
        self.library.set_master_volume(value, persist=False)
        self.mixer.set_master_volume(value)
        self._schedule_save()

    def apply_preset(self, preset_id: str) -> None:
        self.library.apply_preset(preset_id)
        self._sync_mixer(start=True)
        preset = self.library.preset_by_id(preset_id)
        if preset:
            self._toast(f"Applied “{preset['name']}”")

    def delete_preset(self, preset_id: str) -> None:
        if self.library.delete_preset(preset_id):
            self._build_preset_popover()
            self._toast("Preset removed")

    def show_save_preset_dialog(self) -> None:
        dialog = _dialog(self, "Save current mix")
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        content.set_margin_top(12)
        content.set_margin_bottom(12)
        content.set_margin_start(16)
        content.set_margin_end(16)
        name = Gtk.Entry()
        name.set_text("My soundscape")
        name.set_placeholder_text("Preset name")
        content.append(_form_row("Name", name))
        hint = Gtk.Label(label="The active sounds and their individual volumes will be saved.")
        hint.set_xalign(0)
        hint.set_wrap(True)
        hint.add_css_class("dim-label")
        content.append(hint)
        dialog.get_content_area().append(content)

        def response(_dialog: Gtk.Dialog, result: int) -> None:
            if result == Gtk.ResponseType.ACCEPT:
                try:
                    preset = self.library.save_preset(name.get_text())
                    self._build_preset_popover()
                    self._toast(f"Saved “{preset['name']}”")
                except Exception as error:
                    self._toast(str(error))
            dialog.destroy()

        dialog.connect("response", response)
        dialog.present()

    def show_share_dialog(self) -> None:
        dialog = _dialog(self, "Share current mix", accept_label="_Close", cancel_label=None)
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        content.set_margin_top(12)
        content.set_margin_bottom(12)
        content.set_margin_start(16)
        content.set_margin_end(16)
        name = Gtk.Entry()
        name.set_text("My Moodlanket mix")
        content.append(_form_row("Preset name", name))
        instructions = Gtk.Label(label="Copy this string or save it as a .json preset file. Paste the string into Import preset on another device.")
        instructions.set_xalign(0)
        instructions.set_wrap(True)
        instructions.add_css_class("dim-label")
        content.append(instructions)
        share_text = Gtk.TextView()
        share_text.set_editable(False)
        share_text.set_monospace(True)
        share_text.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        share_text.set_size_request(520, 135)
        share_buffer = share_text.get_buffer()
        scroll = Gtk.ScrolledWindow()
        scroll.set_min_content_height(135)
        scroll.set_child(share_text)
        content.append(scroll)
        data_holder: dict[str, Any] = {}

        def update_text(*_args) -> None:
            data = make_preset_data(name.get_text(), self.library.active_mix())
            data_holder["data"] = data
            share_buffer.set_text(encode_preset_string(data))

        name.connect("changed", update_text)
        update_text()
        buttons = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        copy_button = Gtk.Button(label="Copy string")
        save_button = Gtk.Button(label="Save preset file…")
        buttons.append(copy_button)
        buttons.append(save_button)
        content.append(buttons)

        def copy_share(*_args) -> None:
            display = Gdk.Display.get_default()
            if display:
                start, end = share_buffer.get_bounds()
                display.get_clipboard().set(share_buffer.get_text(start, end, True))
                self._toast("Share string copied")

        def save_share(*_args) -> None:
            def save_to(path: Path) -> None:
                target = path if path.suffix.lower() == ".json" else path.with_suffix(".json")
                try:
                    save_preset_file(target, data_holder["data"])
                    self._toast(f"Preset saved to {target.name}")
                except Exception as error:
                    self._toast(str(error))

            self._choose_file(dialog, "Save preset file", "save", save_to, patterns=["*.json"], suggested_name="Moodlanket-preset.json")

        copy_button.connect("clicked", copy_share)
        save_button.connect("clicked", save_share)
        dialog.get_content_area().append(content)
        dialog.connect("response", lambda *_: dialog.destroy())
        dialog.present()

    def show_import_preset_dialog(self) -> None:
        dialog = _dialog(self, "Import preset", accept_label="_Import")
        dialog.set_default_size(600, 360)
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        content.set_margin_top(12)
        content.set_margin_bottom(12)
        content.set_margin_start(16)
        content.set_margin_end(16)
        instruction = Gtk.Label(label="Paste a Moodlanket share string or preset JSON below, or import a .json file.")
        instruction.set_xalign(0)
        instruction.set_wrap(True)
        content.append(instruction)
        text_view = Gtk.TextView()
        text_view.set_monospace(True)
        text_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        text_view.set_size_request(520, 190)
        scroller = Gtk.ScrolledWindow()
        scroller.set_vexpand(True)
        scroller.set_child(text_view)
        content.append(scroller)
        from_file = Gtk.Button(label="Import from file…")
        from_file.set_halign(Gtk.Align.START)
        content.append(from_file)

        def load_file(path: Path) -> None:
            try:
                data = load_preset_file(path)
                self._import_preset_data(data)
                dialog.destroy()
            except Exception as error:
                self._toast(str(error))

        from_file.connect(
            "clicked",
            lambda *_: self._choose_file(dialog, "Open preset file", "open", load_file, patterns=["*.json", "*.moodlanket-preset"]),
        )
        dialog.get_content_area().append(content)

        def response(_dialog: Gtk.Dialog, result: int) -> None:
            if result == Gtk.ResponseType.ACCEPT:
                buffer = text_view.get_buffer()
                start, end = buffer.get_bounds()
                text = buffer.get_text(start, end, True)
                try:
                    if not text.strip():
                        raise ValueError("Paste a preset string or choose a preset file")
                    self._import_preset_data(decode_preset_string(text))
                    dialog.destroy()
                except Exception as error:
                    self._toast(str(error))
            else:
                dialog.destroy()

        dialog.connect("response", response)
        dialog.present()

    def _import_preset_data(self, data: dict[str, Any]) -> None:
        _preset, loaded, unknown = self.library.import_preset(data)
        self._build_preset_popover()
        self._sync_mixer(start=True)
        message = f"Imported mix with {loaded} available sound(s)"
        if unknown:
            message += f"; skipped {unknown} sound(s) not in this library"
        self._toast(message)

    def show_add_category(self) -> None:
        self._show_category_editor(None)

    def edit_category(self, category_id: str) -> None:
        category = self.library.category_by_id(category_id)
        if category:
            self._show_category_editor(category)

    def _show_category_editor(self, category: dict[str, Any] | None) -> None:
        creating = category is None
        dialog = _dialog(self, "Create category" if creating else "Edit category")
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        content.set_margin_top(12)
        content.set_margin_bottom(12)
        content.set_margin_start(16)
        content.set_margin_end(16)
        name = Gtk.Entry()
        name.set_text("" if creating else category["name"])
        name.set_placeholder_text("Category name")
        content.append(_form_row("Name", name))
        initial_icon = "🔊" if creating else str(category.get("icon", "🔊"))
        icon_drop = Gtk.DropDown.new_from_strings(EMOJI_CHOICES)
        icon_drop.set_selected(EMOJI_CHOICES.index(initial_icon) if initial_icon in EMOJI_CHOICES else 0)
        selected_image: list[str | None] = [initial_icon if initial_icon.startswith("image:") else None]
        icon_drop.connect("notify::selected", lambda *_: selected_image.__setitem__(0, None))
        content.append(_form_row("Category icon", icon_drop))
        choose_image = Gtk.Button(label="Choose image icon…")
        image_hint = Gtk.Label(label="Use an emoji above, or choose a local image.")
        image_hint.set_xalign(0)
        image_hint.add_css_class("dim-label")

        def choose_icon(*_args) -> None:
            def selected(path: Path) -> None:
                try:
                    selected_image[0] = self.library.copy_icon(path)
                    image_hint.set_text(f"Custom image: {path.name}")
                except Exception as error:
                    self._toast(str(error))
            self._choose_file(dialog, "Choose category icon", "open", selected, patterns=IMAGE_PATTERNS)

        choose_image.connect("clicked", choose_icon)
        content.append(choose_image)
        content.append(image_hint)
        dialog.get_content_area().append(content)

        def response(_dialog: Gtk.Dialog, result: int) -> None:
            if result == Gtk.ResponseType.ACCEPT:
                try:
                    icon = selected_image[0] or EMOJI_CHOICES[icon_drop.get_selected()]
                    if creating:
                        self.library.add_category(name.get_text(), icon)
                    else:
                        self.library.update_category(category["id"], name.get_text(), icon)
                    self.rebuild_sound_view()
                    self._toast("Category saved")
                    dialog.destroy()
                except Exception as error:
                    self._toast(str(error))
            else:
                dialog.destroy()

        dialog.connect("response", response)
        dialog.present()

    def confirm_remove_category(self, category_id: str) -> None:
        category = self.library.category_by_id(category_id)
        if not category:
            return
        dialog = _dialog(self, "Remove category", accept_label="_Remove")
        message = Gtk.Label(label=f"Remove “{category['name']}”? Sounds in this category will be moved to Legacy.")
        message.set_wrap(True)
        message.set_margin_top(14)
        message.set_margin_bottom(14)
        message.set_margin_start(18)
        message.set_margin_end(18)
        dialog.get_content_area().append(message)

        def response(_dialog: Gtk.Dialog, result: int) -> None:
            if result == Gtk.ResponseType.ACCEPT:
                moved = self.library.remove_category(category_id)
                self.rebuild_sound_view()
                self._toast(f"Category removed; moved {moved} sound(s) to Legacy")
            dialog.destroy()

        dialog.connect("response", response)
        dialog.present()

    def edit_sound(self, sound_id: str) -> None:
        sound = self.library.sound_by_id(sound_id)
        if not sound:
            return
        dialog = _dialog(self, "Edit sound")
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        content.set_margin_top(12)
        content.set_margin_bottom(12)
        content.set_margin_start(16)
        content.set_margin_end(16)
        name = Gtk.Entry()
        name.set_text(sound["name"])
        content.append(_form_row("Name", name))
        categories = self.library.categories()
        category_names = [item["name"] for item in categories]
        category_ids = [item["id"] for item in categories]
        category_drop = Gtk.DropDown.new_from_strings(category_names)
        category_drop.set_selected(category_ids.index(sound["category_id"]) if sound["category_id"] in category_ids else 0)
        content.append(_form_row("Category", category_drop))
        initial_icon = str(sound.get("icon", "🔊"))
        icon_drop = Gtk.DropDown.new_from_strings(EMOJI_CHOICES)
        icon_drop.set_selected(EMOJI_CHOICES.index(initial_icon) if initial_icon in EMOJI_CHOICES else 0)
        selected_image: list[str | None] = [initial_icon if initial_icon.startswith("image:") else None]
        icon_drop.connect("notify::selected", lambda *_: selected_image.__setitem__(0, None))
        content.append(_form_row("Sound icon", icon_drop))
        choose_image = Gtk.Button(label="Choose image icon…")
        image_hint = Gtk.Label(label="Choose an emoji or a local PNG, JPG, WEBP or SVG image.")
        image_hint.set_xalign(0)
        image_hint.add_css_class("dim-label")

        def choose_icon(*_args) -> None:
            def selected(path: Path) -> None:
                try:
                    selected_image[0] = self.library.copy_icon(path)
                    image_hint.set_text(f"Custom image: {path.name}")
                except Exception as error:
                    self._toast(str(error))
            self._choose_file(dialog, "Choose sound icon", "open", selected, patterns=IMAGE_PATTERNS)

        choose_image.connect("clicked", choose_icon)
        content.append(choose_image)
        content.append(image_hint)
        dialog.get_content_area().append(content)

        def response(_dialog: Gtk.Dialog, result: int) -> None:
            if result == Gtk.ResponseType.ACCEPT:
                try:
                    icon = selected_image[0] or EMOJI_CHOICES[icon_drop.get_selected()]
                    selected_category = category_ids[category_drop.get_selected()]
                    self.library.update_sound(sound_id, name.get_text(), icon, selected_category)
                    self.rebuild_sound_view()
                    self._toast("Sound updated")
                    dialog.destroy()
                except Exception as error:
                    self._toast(str(error))
            else:
                dialog.destroy()

        dialog.connect("response", response)
        dialog.present()

    def begin_add_sound(self, category_id: str | None = None) -> None:
        def selected(path: Path) -> None:
            self._show_add_sound_details(path, category_id)
        self._choose_file(self, "Choose an audio file", "open", selected, patterns=AUDIO_PATTERNS)

    def _show_add_sound_details(self, path: Path, category_id: str | None) -> None:
        dialog = _dialog(self, "Add sound")
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        content.set_margin_top(12)
        content.set_margin_bottom(12)
        content.set_margin_start(16)
        content.set_margin_end(16)
        name = Gtk.Entry()
        name.set_text(path.stem.replace("_", " ").replace("-", " ").title())
        content.append(_form_row("Name", name))
        categories = self.library.categories()
        category_names = [item["name"] for item in categories]
        category_ids = [item["id"] for item in categories]
        category_drop = Gtk.DropDown.new_from_strings(category_names)
        selected_index = category_ids.index(category_id) if category_id in category_ids else 0
        category_drop.set_selected(selected_index)
        content.append(_form_row("Category", category_drop))
        icon_drop = Gtk.DropDown.new_from_strings(EMOJI_CHOICES)
        content.append(_form_row("Icon", icon_drop))
        selected_image: list[str | None] = [None]
        icon_drop.connect("notify::selected", lambda *_: selected_image.__setitem__(0, None))
        choose_image = Gtk.Button(label="Choose image icon…")
        image_hint = Gtk.Label(label=f"Selected file: {path.name}")
        image_hint.set_xalign(0)
        image_hint.add_css_class("dim-label")

        def choose_icon(*_args) -> None:
            def selected(image_path: Path) -> None:
                try:
                    selected_image[0] = self.library.copy_icon(image_path)
                    image_hint.set_text(f"Audio: {path.name} · icon: {image_path.name}")
                except Exception as error:
                    self._toast(str(error))
            self._choose_file(dialog, "Choose sound icon", "open", selected, patterns=IMAGE_PATTERNS)

        choose_image.connect("clicked", choose_icon)
        content.append(choose_image)
        content.append(image_hint)
        dialog.get_content_area().append(content)

        def response(_dialog: Gtk.Dialog, result: int) -> None:
            if result == Gtk.ResponseType.ACCEPT:
                try:
                    icon = selected_image[0] or EMOJI_CHOICES[icon_drop.get_selected()]
                    selected_category = category_ids[category_drop.get_selected()]
                    self.library.add_custom_sound(path, name.get_text(), selected_category, icon)
                    self.rebuild_sound_view()
                    self._toast("Sound added to your library")
                    dialog.destroy()
                except Exception as error:
                    self._toast(str(error))
            else:
                dialog.destroy()

        dialog.connect("response", response)
        dialog.present()

    def confirm_remove_sound(self, sound_id: str) -> None:
        sound = self.library.sound_by_id(sound_id)
        if not sound or not sound.get("custom"):
            return
        dialog = _dialog(self, "Remove sound", accept_label="_Remove")
        message = Gtk.Label(label=f"Remove “{sound['name']}” and its copied audio file from your library?")
        message.set_wrap(True)
        message.set_margin_top(14)
        message.set_margin_bottom(14)
        message.set_margin_start(18)
        message.set_margin_end(18)
        dialog.get_content_area().append(message)

        def response(_dialog: Gtk.Dialog, result: int) -> None:
            if result == Gtk.ResponseType.ACCEPT:
                self.mixer.remove_sound(sound_id)
                self.library.remove_custom_sound(sound_id)
                self.rebuild_sound_view()
                self._update_play_button()
                self._toast("Sound removed")
            dialog.destroy()

        dialog.connect("response", response)
        dialog.present()

    def begin_import_sound_pack(self) -> None:
        def import_file(path: Path) -> None:
            try:
                count = import_sound_pack(self.library, path)
                self.rebuild_sound_view()
                self._toast(f"Imported {count} personal sound(s)")
            except Exception as error:
                self._toast(str(error))
        self._choose_file(self, "Import Moodlanket sound pack", "open", import_file, patterns=["*.zip"])

    def begin_export_sound_pack(self) -> None:
        def export_file(path: Path) -> None:
            target = path if path.suffix.lower() == ".zip" else path.with_suffix(".zip")
            try:
                count = export_sound_pack(self.library, target)
                self._toast(f"Exported {count} personal sound(s)")
            except Exception as error:
                self._toast(str(error))
        self._choose_file(
            self,
            "Export personal sounds",
            "save",
            export_file,
            patterns=["*.zip"],
            suggested_name="Moodlanket-sounds.zip",
        )

    def show_preferences(self) -> None:
        dialog = _dialog(self, "Preferences", accept_label="_Apply")
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        content.set_margin_top(12)
        content.set_margin_bottom(12)
        content.set_margin_start(16)
        content.set_margin_end(16)
        theme_names = ["Dark (default)", "Light"]
        theme_drop = Gtk.DropDown.new_from_strings(theme_names)
        theme_drop.set_selected(1 if self.library.state.get("theme") == "light" else 0)
        content.append(_form_row("Appearance", theme_drop))
        accent_names = list(ACCENTS.keys())
        accent_drop = Gtk.DropDown.new_from_strings(accent_names)
        current_accent = self.library.state.get("accent")
        accent_names_to_color = list(ACCENTS.values())
        accent_drop.set_selected(accent_names_to_color.index(current_accent) if current_accent in accent_names_to_color else 0)
        content.append(_form_row("Accent color", accent_drop))
        note = Gtk.Label(label="The accent is used for active sound tiles. Moodlanket remembers your choices.")
        note.set_xalign(0)
        note.set_wrap(True)
        note.add_css_class("dim-label")
        content.append(note)
        dialog.get_content_area().append(content)

        def response(_dialog: Gtk.Dialog, result: int) -> None:
            if result == Gtk.ResponseType.ACCEPT:
                theme = "light" if theme_drop.get_selected() == 1 else "dark"
                accent = accent_names_to_color[accent_drop.get_selected()]
                self.library.set_theme(theme)
                self.library.set_accent(accent)
                self._apply_appearance()
                self._toast("Preferences saved")
            dialog.destroy()

        dialog.connect("response", response)
        dialog.present()

    def show_sleep_timer(self) -> None:
        dialog = _dialog(self, "Sleep timer", accept_label="_Start timer")
        if self._sleep_deadline is not None:
            stop_button = dialog.add_button("_Stop timer", Gtk.ResponseType.REJECT)
            stop_button.add_css_class("destructive-action")
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        content.set_margin_top(12)
        content.set_margin_bottom(12)
        content.set_margin_start(16)
        content.set_margin_end(16)
        if self._sleep_deadline is not None:
            current = max(0, int(self._sleep_deadline - time.monotonic()))
            label = Gtk.Label(label=f"Timer running · {self._format_time(current)} remaining. Playback fades out when it ends.")
            label.set_xalign(0)
            label.set_wrap(True)
            content.append(label)
        spin = Gtk.SpinButton.new_with_range(1, 480, 1)
        spin.set_value(30)
        spin.set_numeric(True)
        content.append(_form_row("Minutes until playback fades out", spin))
        quick = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        for minutes in (15, 30, 45, 60, 90):
            button = Gtk.Button(label=f"{minutes}m")
            button.connect("clicked", lambda _button, value=minutes: spin.set_value(value))
            quick.append(button)
        content.append(quick)
        dialog.get_content_area().append(content)

        def response(_dialog: Gtk.Dialog, result: int) -> None:
            if result == Gtk.ResponseType.ACCEPT:
                self._start_sleep_timer(spin.get_value_as_int())
            elif result == Gtk.ResponseType.REJECT:
                self._cancel_sleep_timer()
            dialog.destroy()

        dialog.connect("response", response)
        dialog.present()

    def _start_sleep_timer(self, minutes: int) -> None:
        self._cancel_sleep_timer(show_message=False)
        self._sleep_deadline = time.monotonic() + max(1, minutes) * 60
        self._sleep_source = GLib.timeout_add_seconds(1, self._sleep_tick)
        self._update_sleep_status()
        self._toast(f"Sleep timer set for {minutes} minutes")

    def _cancel_sleep_timer(self, show_message: bool = True) -> None:
        if self._sleep_source:
            GLib.source_remove(self._sleep_source)
            self._sleep_source = 0
        was_running = self._sleep_deadline is not None
        self._sleep_deadline = None
        self._update_sleep_status()
        if show_message and was_running:
            self._toast("Sleep timer cancelled")

    def _sleep_tick(self) -> bool:
        if self._sleep_deadline is None:
            self._sleep_source = 0
            return GLib.SOURCE_REMOVE
        remaining = max(0, int(self._sleep_deadline - time.monotonic()))
        self._update_sleep_status(remaining)
        if remaining > 0:
            return GLib.SOURCE_CONTINUE
        self._sleep_source = 0
        self._sleep_deadline = None
        self._update_sleep_status()
        self._toast("Sleep timer finished · fading out")
        self.mixer.fade_out(8, self._finish_sleep)
        return GLib.SOURCE_REMOVE

    def _finish_sleep(self) -> None:
        for sound_id in tuple(self.mixer.active_sounds):
            self.mixer.remove_sound(sound_id)
        self.library.clear_active_sounds()
        self._update_tile_states()
        self._update_play_button()
        self._toast("Playback stopped")

    @staticmethod
    def _format_time(seconds: int) -> str:
        return f"{seconds // 60:02d}:{seconds % 60:02d}"

    def _update_sleep_status(self, remaining: int | None = None) -> None:
        active = self._sleep_deadline is not None
        if active and remaining is None:
            remaining = max(0, int(self._sleep_deadline - time.monotonic()))
        self.sleep_status.set_visible(active)
        if active:
            self.sleep_status.set_text(f"Sleep · {self._format_time(remaining or 0)}")
            self.timer_button.set_tooltip_text(f"Sleep timer · {self._format_time(remaining or 0)} remaining")
            self.timer_button.add_css_class("suggested-action")
        else:
            self.sleep_status.set_text("")
            self.timer_button.set_tooltip_text("Sleep timer")
            self.timer_button.remove_css_class("suggested-action")

    def show_breathing(self) -> None:
        BreathingDialog(self, self.library.state.get("accent", ACCENTS["Ocean blue"])).present()

    def show_about(self) -> None:
        dialog = _dialog(self, f"About {APP_NAME}", accept_label="_Close", cancel_label=None)
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        content.set_margin_top(16)
        content.set_margin_bottom(16)
        content.set_margin_start(20)
        content.set_margin_end(20)
        name = Gtk.Label(label=APP_NAME)
        name.add_css_class("title-1")
        content.append(name)
        version = Gtk.Label(label=f"Version {VERSION} · Native GTK4 soundscape mixer")
        version.add_css_class("dim-label")
        content.append(version)
        description = Gtk.Label(label="Inspired by Blanket’s simple sound tiles and Moodist’s layered sound library. Includes a breathing exercise, presets, a sleep timer and personal sound packs.")
        description.set_wrap(True)
        content.append(description)
        warning = Gtk.Label(label="Personal project made with AI assistance. Provided without quality assurance or warranty; use at your own risk.")
        warning.set_wrap(True)
        warning.add_css_class("dim-label")
        content.append(warning)
        license_note = Gtk.Label(label="Moodlanket code: AGPL-3.0-or-later. No warranty; see the LICENSE file.")
        license_note.set_wrap(True)
        license_note.add_css_class("dim-label")
        content.append(license_note)
        dialog.get_content_area().append(content)
        dialog.connect("response", lambda *_: dialog.destroy())
        dialog.present()

    def _choose_file(
        self,
        parent: Gtk.Window,
        title: str,
        action: str,
        callback: Callable[[Path], None],
        patterns: list[str] | None = None,
        suggested_name: str | None = None,
    ) -> None:
        save = action == "save"
        native = Gtk.FileChooserNative.new(
            title,
            parent,
            Gtk.FileChooserAction.SAVE if save else Gtk.FileChooserAction.OPEN,
            "_Save" if save else "_Open",
            "_Cancel",
        )
        if patterns:
            file_filter = Gtk.FileFilter()
            file_filter.set_name("Supported files")
            for pattern in patterns:
                file_filter.add_pattern(pattern)
            native.add_filter(file_filter)
        if suggested_name and save:
            native.set_current_name(suggested_name)

        def response(dialog: Gtk.FileChooserNative, result: int) -> None:
            try:
                if result == Gtk.ResponseType.ACCEPT:
                    file = dialog.get_file()
                    path_text = file.get_path() if file else None
                    if not path_text:
                        self._toast("Choose a local file")
                    else:
                        callback(Path(path_text))
            except Exception as error:
                self._toast(str(error))
            finally:
                dialog.destroy()

        native.connect("response", response)
        native.show()

    def _on_audio_error(self, sound_id: str, message: str) -> None:
        if sound_id in self._current_active_ids():
            self.library.set_active(sound_id, False)
        tile = self._tiles.get(sound_id)
        if tile:
            tile.set_active(False)
        self._update_play_button()
        sound = self.library.sound_by_id(sound_id)
        name = sound["name"] if sound else "Sound"
        self._toast(f"Could not play {name}: {message}")

    def _toast(self, message: str) -> None:
        if hasattr(self, "toast_overlay"):
            self.toast_overlay.add_toast(Adw.Toast.new(message))

    def _on_close_request(self, *_args) -> bool:
        if self._save_source:
            GLib.source_remove(self._save_source)
            self._save_source = 0
        if self._search_source:
            GLib.source_remove(self._search_source)
            self._search_source = 0
        if self._sleep_source:
            GLib.source_remove(self._sleep_source)
            self._sleep_source = 0
        try:
            self.library.save()
        except OSError:
            pass
        self.mixer.close()
        return False


class BreathingDialog:
    """A paced, animated four-part breathing exercise."""

    PHASES = [("Inhale", 4.0), ("Hold", 4.0), ("Exhale", 6.0), ("Hold", 2.0)]

    def __init__(self, parent: Gtk.Window, accent: str) -> None:
        self.dialog = Gtk.Dialog(title="Breathing exercise", transient_for=parent, modal=True)
        self.dialog.set_resizable(False)
        self.dialog.add_button("_Close", Gtk.ResponseType.CLOSE)
        self.dialog.set_default_size(350, 440)
        self.accent = accent
        self.started_at: float | None = None
        self.elapsed_before_pause = 0.0
        self.paused = True
        self.phase_index = 0
        self.phase_progress = 0.0
        self.timer_source = 0
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        content.set_margin_top(18)
        content.set_margin_bottom(16)
        content.set_margin_start(20)
        content.set_margin_end(20)
        intro = Gtk.Label(label="Follow the circle · 4 seconds in, hold, 6 seconds out")
        intro.set_wrap(True)
        intro.set_justify(Gtk.Justification.CENTER)
        content.append(intro)
        self.drawing = Gtk.DrawingArea()
        self.drawing.set_content_width(220)
        self.drawing.set_content_height(220)
        self.drawing.set_draw_func(self._draw)
        content.append(self.drawing)
        self.phase_label = Gtk.Label(label="Ready when you are")
        self.phase_label.add_css_class("title-2")
        content.append(self.phase_label)
        self.cycle_label = Gtk.Label(label="A slow, steady breath is enough.")
        self.cycle_label.add_css_class("dim-label")
        content.append(self.cycle_label)
        self.start_button = Gtk.Button(label="Start")
        self.start_button.add_css_class("suggested-action")
        self.start_button.set_halign(Gtk.Align.CENTER)
        self.start_button.connect("clicked", self._toggle)
        content.append(self.start_button)
        self.dialog.get_content_area().append(content)
        self.dialog.connect("response", self._close)

    def present(self) -> None:
        self.dialog.present()

    def _toggle(self, *_args) -> None:
        if self.paused:
            if self.started_at is None:
                self.elapsed_before_pause = 0.0
            self.started_at = time.monotonic()
            self.paused = False
            self.start_button.set_label("Pause")
            if not self.timer_source:
                self.timer_source = GLib.timeout_add(100, self._tick)
        else:
            self.elapsed_before_pause += time.monotonic() - (self.started_at or time.monotonic())
            self.started_at = None
            self.paused = True
            self.start_button.set_label("Resume")

    def _tick(self) -> bool:
        if self.paused:
            self.timer_source = 0
            return GLib.SOURCE_REMOVE
        elapsed = self.elapsed_before_pause + time.monotonic() - (self.started_at or time.monotonic())
        cycle_length = sum(duration for _name, duration in self.PHASES)
        within_cycle = elapsed % cycle_length
        self.phase_index = 0
        for index, (_name, duration) in enumerate(self.PHASES):
            if within_cycle < duration:
                self.phase_index = index
                self.phase_progress = within_cycle / duration
                remaining = max(1, math.ceil(duration - within_cycle))
                break
            within_cycle -= duration
        phase_name = self.PHASES[self.phase_index][0]
        self.phase_label.set_text(f"{phase_name} · {remaining}")
        self.cycle_label.set_text(f"Cycle {int(elapsed // cycle_length) + 1} · continue at your own pace")
        self.drawing.queue_draw()
        return GLib.SOURCE_CONTINUE

    def _draw(self, _area, cr, width: int, height: int, _data=None) -> None:
        try:
            red = int(self.accent[1:3], 16) / 255.0
            green = int(self.accent[3:5], 16) / 255.0
            blue = int(self.accent[5:7], 16) / 255.0
        except (ValueError, IndexError):
            red, green, blue = (0.38, 0.63, 0.92)
        if self.paused:
            radius = 46.0
        elif self.phase_index == 0:
            radius = 46.0 + 40.0 * self.phase_progress
        elif self.phase_index == 1:
            radius = 86.0
        elif self.phase_index == 2:
            radius = 86.0 - 40.0 * self.phase_progress
        else:
            radius = 46.0
        cr.arc(width / 2, height / 2, radius, 0, math.tau)
        cr.set_source_rgba(red, green, blue, 0.20)
        cr.fill_preserve()
        cr.set_source_rgba(red, green, blue, 0.92)
        cr.set_line_width(3.0)
        cr.stroke()

    def _close(self, *_args) -> None:
        if self.timer_source:
            GLib.source_remove(self.timer_source)
            self.timer_source = 0
        self.dialog.destroy()
