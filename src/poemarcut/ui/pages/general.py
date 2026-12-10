"""The General page (WindowPage): start-up, the window, feedback and the settings file."""

import logging
from pathlib import Path

from PyQt6.QtWidgets import QFileDialog

from poemarcut import settings, sound, startup
from poemarcut.i18n import tr
from poemarcut.ui.controller import Controller
from poemarcut.ui.pages.base import Page
from poemarcut.ui.widgets import Panel, SettingRow, Toggle, button, controls

logger = logging.getLogger(__name__)


class WindowPage(Page):
    """General app behaviour: start-up, the window, feedback and the settings file."""

    def __init__(self, controller: Controller) -> None:
        """Create the page.

        Args:
            controller (Controller): App state.

        Returns:
            None

        """
        super().__init__(tr("General"), tr("How PoEMarcut starts, sits on your desktop and lets you know what happened."))
        self.c = controller
        sm = controller.settings_manager
        g = sm.settings.gui
        self.on_top = Toggle(checked=g.always_on_top)
        self.to_tray = Toggle(checked=g.minimize_to_tray)
        self.start_min = Toggle(checked=g.start_minimized)
        self.autostart = Toggle(checked=g.start_with_windows)
        self.toast = Toggle(checked=g.show_toast)
        self.rows: dict[str, SettingRow] = {}
        auto_hint = tr("Open PoEMarcut in the tray, hotkeys on, when you sign in to Windows.")
        if not startup.is_supported():
            auto_hint = tr("Only available on Windows.")
            self.autostart.setEnabled(False)
        self.sounds = Toggle(checked=g.sounds)

        self.section(tr("Start-up"))
        start = Panel()
        self.rows["start_with_windows"] = start.add_row(tr("Start with Windows"), auto_hint, self.autostart)
        self.rows["start_minimized"] = start.add_row(
            tr("Start in the tray"),
            tr("Open hidden, with hotkeys on. Click the tray icon when you want the window."),
            self.start_min,
        )
        self.add(start)

        self.section(tr("Window"))
        window = Panel()
        self.rows["always_on_top"] = window.add_row(
            tr("Always on top"),
            tr("Keep this window above the others. Over the game this only works in windowed or borderless mode."),
            self.on_top,
        )
        self.rows["minimize_to_tray"] = window.add_row(
            tr("Minimize to tray"),
            tr("The \u2013 button tucks PoEMarcut into the tray instead of the taskbar. \u00d7 still quits."),
            self.to_tray,
        )
        self.add(window)

        self.section(tr("Feedback"))
        feedback = Panel()
        self.rows["show_toast"] = feedback.add_row(
            tr("Pop-ups"),
            tr("A small note by the cursor after each copy and new price. Problems pop up even with this off."),
            self.toast,
        )
        self.rows["sounds"] = feedback.add_row(
            tr("Sounds"),
            tr("A soft click when a key worked and a low tone when it didn't. Useful in fullscreen, where pop-ups can't show."),
            self.sounds,
        )
        self.add(feedback)
        self._add_settings_file()
        self.finish()

        def save(**changes: object) -> None:
            sm.update("gui", **changes)

        self.on_top.toggled.connect(lambda v: save(always_on_top=v))
        self.to_tray.toggled.connect(lambda v: save(minimize_to_tray=v))
        self.start_min.toggled.connect(lambda v: save(start_minimized=v))
        self.toast.toggled.connect(lambda v: save(show_toast=v))
        self.sounds.toggled.connect(self._on_sounds)
        self.autostart.toggled.connect(self._on_autostart)
        self._sm = sm
        sm.settings_changed.connect(self._on_setting)

    def _on_sounds(self, enabled: bool) -> None:  # noqa: FBT001
        """Save the sounds switch, and play the copy click when it turns on so the volume can be checked.

        Args:
            enabled (bool): Desired state.

        Returns:
            None

        """
        self._sm.update("gui", sounds=enabled)
        if enabled:
            sound.play("copied")

    def _on_autostart(self, enabled: bool) -> None:  # noqa: FBT001
        """Register or unregister start with Windows.

        Args:
            enabled (bool): Desired state.

        Returns:
            None

        """
        if startup.set_start_with_windows(enabled=enabled):
            self._sm.update("gui", start_with_windows=enabled)
        else:
            self.autostart.set_checked_quietly(not enabled)

    def _on_setting(self, field: str, value: object) -> None:
        """Show window choices changed elsewhere, e.g. by an imported settings file.

        Args:
            field (str): "section.field" that changed.
            value (object): New value.

        Returns:
            None

        """
        toggles = {
            "gui.always_on_top": self.on_top,
            "gui.minimize_to_tray": self.to_tray,
            "gui.start_minimized": self.start_min,
            "gui.show_toast": self.toast,
            "gui.sounds": self.sounds,
        }
        if field in toggles:
            toggles[field].set_checked_quietly(bool(value))

    def _add_settings_file(self) -> None:
        """Add the panel that exports settings to a file a friend can import, and imports one.

        Returns:
            None

        """
        self.section(tr("Settings file"))
        panel = Panel()
        self.export_button = button(tr("Export…"), on_click=self._export_settings)
        self.export_button.setToolTip(tr("Save your settings to a file"))
        self.import_button = button(tr("Import…"), on_click=self._import_settings)
        self.import_button.setToolTip(tr("Load settings from a file, e.g. one a friend exported"))
        self.rows["settings_file"] = panel.add_row(
            tr("Share with a friend"),
            tr(
                "Save your pricing, currencies, hotkeys and window choices to a file, or load someone else's. "
                "League, delays, start-up and developer mode stay as they are."
            ),
            controls(self.export_button, self.import_button),
        )
        self.add(panel)

    def _export_settings(self) -> None:
        """Ask where to save, then export the shareable settings.

        Returns:
            None

        """
        default = str(Path.home() / "poemarcut-settings.yaml")
        name, _filter = QFileDialog.getSaveFileName(self, tr("Export settings"), default, f"{tr('Settings files')} (*.yaml *.json)")
        if not name:
            return
        path = Path(name) if Path(name).suffix else Path(name).with_suffix(".yaml")
        try:
            self._sm.export_shared(path)
        except OSError:
            logger.exception("Couldn't export settings to %s.", path)
            self.c.notify.emit(tr("Couldn't save {file}.", file=path.name), "warn")
            return
        self.c.notify.emit(tr("Settings saved to {file}.", file=path.name), "ok")

    def _import_settings(self) -> None:
        """Ask for a settings file and import it; a bad file is refused and changes nothing.

        Returns:
            None

        """
        name, _filter = QFileDialog.getOpenFileName(
            self, tr("Import settings"), str(Path.home()), f"{tr('Settings files')} (*.yaml *.yml *.json);;{tr('All files')} (*)"
        )
        if not name:
            return
        path = Path(name)
        try:
            self._sm.import_shared(path)
        except settings.SharedSettingsError as e:
            logger.warning("Couldn't import settings from %s: %s", path, e)
            self.c.notify.emit(tr("Couldn't import {file}: {reason}.", file=path.name, reason=e), "warn")
            return
        self.c.notify.emit(tr("Settings imported from {file}.", file=path.name), "ok")


__all__ = ["WindowPage"]
