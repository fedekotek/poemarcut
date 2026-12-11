"""Tests for the tray icon's menu: open, the hotkeys switch, and quit (offscreen)."""

import pytest
from PyQt6.QtWidgets import QApplication, QSystemTrayIcon

from poemarcut import settings
from poemarcut.ui.controller import Controller
from poemarcut.ui.window import MainWindow
from tests.test_ui import sm, window  # noqa: F401  (fixtures)


def _labels(win: MainWindow) -> list[str]:
    return ["---" if a.isSeparator() else a.text() for a in win.tray_menu.actions()]


def test_menu_lists_open_switches_and_quit(window: MainWindow) -> None:  # noqa: F811
    assert _labels(window) == ["Open PoEMarcut", "---", "Hotkeys on", "---", "Quit"]
    assert window.tray_hotkeys.isCheckable()


def test_open_shows_the_window(window: MainWindow) -> None:  # noqa: F811
    window.hide()
    window.tray_open.trigger()
    assert window.isVisible()


def test_hotkeys_check_follows_the_app_both_ways(window: MainWindow, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    asked: list[bool] = []
    monkeypatch.setattr(window.c, "set_hotkeys", lambda *, enabled: asked.append(enabled))  # no real keyboard hook

    window.tray_hotkeys.trigger()
    assert asked == [True]

    window.c._set_hotkeys_state(enabled=True)  # e.g. the sidebar switch
    assert window.tray_hotkeys.isChecked()
    window.c._set_hotkeys_state(enabled=False)  # e.g. F6
    assert not window.tray_hotkeys.isChecked()


def test_quit_from_the_tray(window: MainWindow) -> None:  # noqa: F811
    window.tray_quit.trigger()
    assert window._quit_done  # nothing repriced this session: quits at once


def test_without_a_system_tray_the_menu_still_works(window: MainWindow) -> None:  # noqa: F811
    window.tray = None
    window.minimize()  # falls back to the taskbar
    window.tray_quit.trigger()
    assert window._quit_done


def test_tray_icon_gets_the_menu(qapp: QApplication, sm: settings.SettingsManager, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: ARG001, F811
    monkeypatch.setattr(QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True))
    w = MainWindow(Controller(sm))
    try:
        assert w.tray is not None
        assert w.tray.contextMenu() is w.tray_menu
    finally:
        if w.tray is not None:
            w.tray.hide()
        w.toast.hide()
        w.deleteLater()
