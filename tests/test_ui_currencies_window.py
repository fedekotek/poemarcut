"""Tests for the Currencies and Window pages (offscreen, no network, no hotkeys)."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from PyQt6.QtWidgets import QApplication

from poemarcut import currency, settings
from poemarcut.ui import pages, theme
from poemarcut.ui.controller import Controller
from poemarcut.ui.window import MainWindow

OVERVIEW = {
    "core": {"primary": "divine", "items": [{"id": "divine", "name": "Divine Orb"}, {"id": "chaos", "name": "Chaos Orb"}]},
    "items": [{"id": "exalted", "name": "Exalted Orb"}],
    "lines": [
        {"id": "divine", "primaryValue": 1},
        {"id": "chaos", "primaryValue": 0.1947},
        {"id": "exalted", "primaryValue": 0.001858},
    ],
}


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


def currencies_page(window: MainWindow) -> pages.CurrenciesPage:
    page = next(p for p in window.pages if isinstance(p, pages.CurrenciesPage))
    assert isinstance(page, pages.CurrenciesPage)
    return page


def test_league_panel_comes_before_the_currency_list(window: MainWindow) -> None:
    page = currencies_page(window)

    assert page.body.indexOf(page.league_panel) < page.body.indexOf(page.list_view)


def test_currency_list_has_no_row_numbers(window: MainWindow, monkeypatch: pytest.MonkeyPatch) -> None:
    page = currencies_page(window)
    drawn: list[str] = []
    real_text = theme.text

    def spy(painter: object, x: float, y: float, text: str, *args: object, **kwargs: object) -> float:
        drawn.append(text)
        return real_text(painter, x, y, text, *args, **kwargs)

    monkeypatch.setattr(theme, "text", spy)
    page.list_view.resize(600, page.list_view.height())
    page.list_view.grab()

    assert "Divine Orb" in drawn
    assert not [t for t in drawn if t.isdigit()]


def test_currencies_subtitle_says_f3_stays_on_the_list(window: MainWindow) -> None:
    text = currencies_page(window).subtitle.text()

    assert "only switches between the currencies on this list" in text
    assert "own currency" in text


def test_league_picker_still_saves(window: MainWindow) -> None:
    page = currencies_page(window)
    window.sm.update("currency", leagues=["Standard", "Runes of Aldur"])
    page._fill_leagues()
    page.league_combo.setCurrentText("Runes of Aldur")

    assert window.sm.settings.currency.active_league == "Runes of Aldur"


def test_window_hints_match_behaviour(window: MainWindow, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(pages.general.startup, "is_supported", lambda: True)
    page = pages.WindowPage(window.c)

    assert "\u00d7 still quits" in page.rows["minimize_to_tray"].hint.text()
    assert "tray" in page.rows["start_with_windows"].hint.text()
    assert page.autostart.isEnabled()
    toast = page.rows["show_toast"]
    assert toast.label.text() == "Pop-ups"
    assert "Problems pop up even with this off" in toast.hint.text()


def test_start_with_windows_is_off_elsewhere(window: MainWindow, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(pages.general.startup, "is_supported", lambda: False)
    page = pages.WindowPage(window.c)

    assert not page.autostart.isEnabled()
    assert page.rows["start_with_windows"].hint.text() == "Only available on Windows."
