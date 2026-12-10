"""Tests for the theme engine (dark/light, mono/gold) and the Appearance page."""

import re
from collections.abc import Iterator
from pathlib import Path

import pytest
from PyQt6 import sip
from PyQt6.QtCore import QPointF, Qt
from PyQt6.QtGui import QColor
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication
from yaml import SafeDumper, dump

from poemarcut import currency, settings
from poemarcut.ui import theme
from poemarcut.ui.controller import Controller
from poemarcut.ui.theme import INK  # imported by name, like the UI modules do
from poemarcut.ui.widgets import Label
from poemarcut.ui.window import MainWindow

SRC = Path(__file__).resolve().parents[1] / "src"
TOKENS = [*theme.PALETTE, *theme.ACCENT_PALETTE]
OVERVIEW = {
    "core": {"primary": "divine", "items": [{"id": "divine", "name": "Divine Orb"}, {"id": "chaos", "name": "Chaos Orb"}]},
    "items": [{"id": "exalted", "name": "Exalted Orb"}],
    "lines": [{"id": "divine", "primaryValue": 1}, {"id": "chaos", "primaryValue": 0.1947}, {"id": "exalted", "primaryValue": 0.001858}],
}


def _rgba(name: str) -> int:
    return getattr(theme, name).rgba()


def _spec(name: str, mode: str, accent: str = "mono") -> int:
    if name in theme.PALETTE:
        return QColor(*theme._rgba(theme.PALETTE[name][theme.MODES.index(mode)])).rgba()
    return QColor(*theme._rgba(theme.ACCENT_PALETTE[name][mode, accent])).rgba()


@pytest.fixture(autouse=True)
def dark_again() -> Iterator[None]:
    """Put the default theme back after each test, with the app's style sheet as it was."""
    app = QApplication.instance()
    sheet = app.styleSheet() if isinstance(app, QApplication) else ""
    yield
    theme.apply("dark", "mono")
    if isinstance(app, QApplication):
        app.setStyleSheet(sheet)


@pytest.fixture
def sm(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> settings.SettingsManager:
    monkeypatch.setenv("POEMARCUT_HOME", str(tmp_path))
    monkeypatch.setattr(settings, "SETTINGS_FILE", tmp_path / "settings.yaml")
    currency.store.clear()
    prices = currency.parse_overview("Standard", OVERVIEW, fetched_at=1e12)  # far future = fresh
    assert prices is not None
    currency.store._by_league["Standard"] = prices
    monkeypatch.setattr(currency.CurrencyStore, "_download", staticmethod(lambda _league: None))
    monkeypatch.setattr(currency, "icon_file", lambda *_a: None)
    return settings.SettingsManager()


@pytest.fixture
def window(qapp: QApplication, sm: settings.SettingsManager) -> Iterator[MainWindow]:  # noqa: ARG001
    controller = Controller(sm)
    w = MainWindow(controller)
    controller.start(network=False, hotkeys=False)
    yield w
    w.toast.hide()
    if w.tray is not None:
        w.tray.hide()
    w.hide()
    w.deleteLater()


def _write_settings(path: Path, data: object) -> None:
    path.write_text(dump(data, sort_keys=False, Dumper=SafeDumper), encoding="utf-8")


# --- settings ---------------------------------------------------------------------------------


def test_theme_defaults_to_dark_mono(sm: settings.SettingsManager) -> None:
    assert sm.settings.gui.theme == "dark"
    assert sm.settings.gui.accent == "mono"


def test_old_settings_file_without_theme_still_loads(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "settings.yaml"
    monkeypatch.setattr(settings, "SETTINGS_FILE", path)
    _write_settings(path, {"gui": {"show_toast": False, "minimize_to_tray": True}, "logic": {"discount_percent": 15}})

    s = settings.SettingsManager().settings

    assert (s.gui.theme, s.gui.accent) == ("dark", "mono")
    assert s.gui.show_toast is False
    assert s.gui.minimize_to_tray is True
    assert s.logic.discount_percent == 15


def test_saved_theme_loads_and_bad_values_fall_back(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "settings.yaml"
    monkeypatch.setattr(settings, "SETTINGS_FILE", path)
    _write_settings(path, {"gui": {"theme": "light", "accent": "gold"}})
    g = settings.SettingsManager().settings.gui
    assert (g.theme, g.accent) == ("light", "gold")

    _write_settings(path, {"gui": {"theme": "purple", "accent": "neon", "show_toast": False}})
    g = settings.SettingsManager().settings.gui
    assert (g.theme, g.accent) == ("dark", "mono")
    assert g.show_toast is False  # valid neighbours still load


# --- theme engine -----------------------------------------------------------------------------


def test_tokens_start_with_the_dark_mono_values() -> None:
    assert theme.current() == ("dark", "mono")
    for name in TOKENS:
        assert _rgba(name) == _spec(name, "dark"), name


def test_apply_switches_tokens_both_ways_and_back_to_the_exact_dark_values(qapp: QApplication) -> None:
    dark = {name: _rgba(name) for name in TOKENS}
    dark_sheet = theme.STYLE_SHEET
    ink = INK  # the object a module imported at start

    theme.apply("light", "gold")

    assert theme.current() == ("light", "gold")
    assert theme.is_light()
    for name in TOKENS:
        assert _rgba(name) == _spec(name, "light", "gold"), name
    assert ink is theme.INK
    assert ink.rgba() != dark["INK"]  # recoloured in place, so imported names follow
    assert theme.WIN.lightness() > 200
    assert theme.ACCENT.name() == "#94701f"
    assert dark_sheet != theme.STYLE_SHEET
    assert qapp.styleSheet() == theme.STYLE_SHEET

    theme.apply("dark", "gold")
    assert theme.ACCENT.name() == "#d8b45a"
    assert theme.ON_ACCENT.lightness() < 40  # dark text on the bright gold button

    theme.apply("light", "mono")
    assert theme.ACCENT.name() == "#18181b"
    assert theme.ON_ACCENT.lightness() > 240

    theme.apply("dark", "mono")
    assert {name: _rgba(name) for name in TOKENS} == dark
    assert dark_sheet == theme.STYLE_SHEET


def test_apply_ignores_unknown_values() -> None:
    theme.apply("light", "gold")
    theme.apply("purple", "neon")

    assert theme.current() == ("dark", "mono")
    assert INK.rgba() == _spec("INK", "dark")


def test_overlays_flip_between_white_and_black() -> None:
    assert theme.tint(20) == QColor(255, 255, 255, 20)
    assert theme.shadow(100) == QColor(0, 0, 0, 100)

    theme.apply("light", "mono")

    assert (theme.tint(20).red(), theme.tint(20).alpha()) == (0, 17)
    assert theme.shadow(100).alpha() == 25
    assert theme.sheen(10) == QColor(255, 255, 255, 100)


def test_apply_tells_widgets_and_labels_restyle(qapp: QApplication) -> None:  # noqa: ARG001
    calls: list[int] = []

    def changed() -> None:
        calls.append(1)

    theme.changes.changed.connect(changed)
    label = Label("Hint", color=theme.INK2)
    assert "a1a1a6" in label.styleSheet()

    theme.apply("light", "mono")

    assert calls
    assert theme.INK2.name() == "#52525b"
    assert "52525b" in label.styleSheet()

    sip.delete(label)  # a destroyed label must not break the next switch
    theme.apply("dark", "mono")
    theme.changes.changed.disconnect(changed)
    assert len(calls) == 2


# --- the page and the window ------------------------------------------------------------------


def test_appearance_page_sits_after_window_in_the_sidebar(window: MainWindow) -> None:
    pages = window.pages
    assert pages.index(window.appearance) == pages.index(window.window_page) + 1


def test_appearance_page_saves_and_applies(window: MainWindow, sm: settings.SettingsManager) -> None:
    page = window.appearance
    window.sidebar.page_selected.emit(window.pages.index(page))
    window.resize(1200, 900)
    window.show()
    QApplication.processEvents()

    light = QPointF(page.theme.width() - 10, page.theme.height() / 2)  # second option
    QTest.mouseClick(page.theme, Qt.MouseButton.LeftButton, pos=light.toPoint())

    assert sm.settings.gui.theme == "light"
    assert theme.current() == ("light", "mono")
    assert "theme: light" in settings.SETTINGS_FILE.read_text(encoding="utf-8")

    page.accent.changed.emit("gold")
    assert sm.settings.gui.accent == "gold"
    assert theme.current() == ("light", "gold")
    assert not page.grab().isNull()

    sm.update("gui", theme="dark", accent="mono")  # changed elsewhere: the page follows
    assert (page.theme.value(), page.accent.value()) == ("dark", "mono")
    assert theme.current() == ("dark", "mono")


def test_window_built_in_light_mode_paints(qapp: QApplication, sm: settings.SettingsManager) -> None:
    theme.apply("light", "gold")
    controller = Controller(sm)
    w = MainWindow(controller)
    controller.start(network=False, hotkeys=False)
    w.resize(1100, 860)
    try:
        for index in range(len(w.pages)):
            w.sidebar.page_selected.emit(index)
            assert not w.grab().isNull()
        qapp.processEvents()
        theme.apply("dark", "mono")  # and switches back live
        assert not w.grab().isNull()
    finally:
        w.toast.hide()
        if w.tray is not None:
            w.tray.hide()
        w.hide()
        w.deleteLater()


def test_no_colour_literals_outside_theme() -> None:
    files = [*sorted((SRC / "poemarcut" / "ui").glob("*.py")), SRC / "poemarcut_gui.py"]
    literal = re.compile(r"""QColor\(\s*["']|QColor\(\s*\d|#[0-9a-fA-F]{6}\b""")
    found = [
        f"{path.name}:{n}: {line.strip()}"
        for path in files
        if path.name != "theme.py"
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
        if literal.search(line)
    ]
    assert found == []
