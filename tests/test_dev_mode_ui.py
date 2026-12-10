"""Tests for the developer mode panel and its warning dialog (offscreen)."""

import time
from collections.abc import Iterator
from pathlib import Path

import pytest
from PyQt6.QtWidgets import QApplication, QVBoxLayout, QWidget

from poemarcut import settings
from poemarcut.keyboard import HotkeyEvent
from poemarcut.ui.controller import Controller
from poemarcut.ui.dev_mode import BROKEN_RULES, DevModePanel
from poemarcut.ui.theme import AMBER
from poemarcut.ui.window import MainWindow
from tests.test_ui import sm  # noqa: F401  (fixture)


@pytest.fixture
def panel(qapp: QApplication, sm: settings.SettingsManager) -> Iterator[DevModePanel]:  # noqa: ARG001, F811
    host = QWidget()
    host.resize(800, 600)
    lay = QVBoxLayout(host)
    captured: list[str] = []
    p = DevModePanel(Controller(sm), captured.append)
    lay.addWidget(p)
    host.show()
    yield p
    host.hide()
    host.deleteLater()


def test_starts_off_with_its_options_hidden(panel: DevModePanel) -> None:
    assert panel.sm.settings.logic.dev_mode is False
    assert not panel.toggle.isChecked()
    assert not panel.key_row.isVisible()
    assert not panel.wait_row.isVisible()
    assert "banned" in panel.main_row.hint.text()


def test_turning_on_asks_first_and_cancel_keeps_it_off(panel: DevModePanel) -> None:
    panel.toggle.click()

    assert panel.overlay is not None
    assert panel.overlay.isVisible()
    assert panel.sm.settings.logic.dev_mode is False  # not on until confirmed
    assert not panel.toggle.isChecked()
    deadline = time.time() + 0.3
    while time.time() < deadline:
        QApplication.processEvents()
    assert panel.toggle._pos == 0.0  # the knob stays off behind the warning

    panel.overlay.cancel_button.click()

    assert panel.sm.settings.logic.dev_mode is False
    assert not panel.toggle.isChecked()
    assert not panel.key_row.isVisible()


def test_confirming_turns_it_on_and_shows_the_key(panel: DevModePanel) -> None:
    panel.toggle.click()
    assert panel.overlay is not None
    panel.overlay.confirm_button.click()

    assert panel.sm.settings.logic.dev_mode is True
    assert panel.toggle.isChecked()
    assert panel.key_row.isVisible()
    assert panel.wait_row.isVisible()
    assert "F5" in panel.main_row.hint.text()
    assert AMBER.name(AMBER.NameFormat.HexArgb) in panel.main_row.hint.styleSheet()


def test_turning_off_needs_no_confirmation(panel: DevModePanel) -> None:
    panel.sm.update("logic", dev_mode=True)
    assert panel.toggle.isChecked()

    panel.toggle.click()

    assert panel.sm.settings.logic.dev_mode is False
    assert panel.overlay is None


def test_warning_quotes_ggg_rules_word_for_word(panel: DevModePanel) -> None:
    readme = Path(__file__).resolve().parents[1].joinpath("README.md").read_text(encoding="utf-8")
    panel.toggle.click()
    assert panel.overlay is not None
    shown = [q.label.text() for q in panel.overlay.quotes]
    for rule in BROKEN_RULES:
        assert rule in readme  # same wording as the policy quoted in the README
        assert f"“{rule}”" in shown
    panel.overlay.cancel_button.click()


@pytest.fixture
def win(qapp: QApplication, sm: settings.SettingsManager) -> Iterator[MainWindow]:  # noqa: ARG001, F811
    controller = Controller(sm)
    w = MainWindow(controller)
    controller.start(network=False, hotkeys=False)
    controller.hotkeys_enabled = True
    yield w
    w.toast.hide()
    if w.tray is not None:
        w.tray.hide()
    w.hide()
    w.deleteLater()


def test_hotkeys_page_has_the_dev_mode_panel_and_checks_key_clashes(win: MainWindow) -> None:
    page = win.hotkeys
    assert page.dev.isVisibleTo(page)
    page.dev.key_field.captured.emit("f3")  # already the reprice key
    assert win.sm.settings.keys.combo_key == "f5"
    assert "already used" in page.subtitle.text()


def test_sidebar_and_about_show_dev_mode_while_on(win: MainWindow) -> None:
    assert win.sidebar.status_text()[1] != "Dev mode on"
    assert not win.about.dev_row.isVisibleTo(win.about)

    win.sm.update("logic", dev_mode=True)

    assert win.sidebar.status_text() == ("Hotkeys on", "Dev mode on")
    assert win.about.dev_row.isVisibleTo(win.about)
    assert "F5" in win.about.dev_row.hint.text()

    win.sidebar.dev_mode_clicked.emit()
    assert win.stack.currentWidget() is win.hotkeys


def test_about_turn_off_button_turns_dev_mode_off(win: MainWindow) -> None:
    win.sm.update("logic", dev_mode=True)
    win.about.dev_row.control.click()  # type: ignore[union-attr]
    assert win.sm.settings.logic.dev_mode is False
    assert not win.about.dev_row.isVisibleTo(win.about)


def test_reprice_pop_up_gets_the_times_lowered(win: MainWindow) -> None:
    for price in (3, 2):
        win.c._on_event(HotkeyEvent("repriced", "", "Hate Corona", price, "chaos", price - 1, "chaos", 30.0))
    assert win.toast.times_lowered == 2
