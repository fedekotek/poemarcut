"""Tests for the main window, its pages and the controller (offscreen, no network, no hotkeys)."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from PyQt6.QtWidgets import QApplication

from poemarcut import currency, settings
from poemarcut.keyboard import HotkeyEvent
from poemarcut.ui.controller import Controller
from poemarcut.ui.window import SHADOW, MainWindow

OVERVIEW = {
    "core": {"primary": "divine", "items": [{"id": "divine", "name": "Divine Orb"}, {"id": "chaos", "name": "Chaos Orb"}]},
    "items": [{"id": "exalted", "name": "Exalted Orb"}, {"id": "vaal", "name": "Vaal Orb"}],
    "lines": [
        {"id": "divine", "primaryValue": 1},
        {"id": "chaos", "primaryValue": 0.1947},
        {"id": "exalted", "primaryValue": 0.001858},
        {"id": "vaal", "primaryValue": 0.01881, "volumePrimaryValue": 3},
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


def test_pages_switch_from_the_sidebar(window: MainWindow) -> None:
    for index in range(len(window.pages)):
        window.sidebar.page_selected.emit(index)
        assert window.stack.currentIndex() == index
        assert window.sidebar.current == index


def test_ladder_is_sorted_by_value_and_previews_f3(window: MainWindow) -> None:
    c = window.c
    c.settings_manager.update("currency", currencies=["exalted", "chaos", "divine"])

    assert c.ladder() == ["divine", "chaos", "exalted"]
    one_chaos = c.preview(1, "chaos")
    assert one_chaos is not None
    assert (one_chaos.price, one_chaos.currency) == (94, "exalted")
    assert c.preview(1, "exalted") is None  # nothing lower


def test_try_a_price_shows_what_f3_does(window: MainWindow) -> None:
    page = window.pages[0]
    page.try_currency.set_currencies(window.c.ladder(), "chaos")
    page.try_price.setValue(100)

    assert "90 Chaos" in page.try_row.hint.text()


def test_pricing_page_saves_settings(window: MainWindow) -> None:
    page = window.pages[1]
    page.discount.setValue(15)
    page.endings.set_value("charm")
    page.endings.changed.emit("charm")

    s = window.sm.settings.logic
    assert s.discount_percent == 15
    assert s.price_endings == "charm"
    assert "round number" in page.endings_row.hint.text()


def test_adding_and_removing_currencies(window: MainWindow) -> None:
    page = window.pages[2]
    page.add_combo.set_currencies(page._available(), "vaal")
    page._add()
    assert "vaal" in window.sm.settings.currency.currencies

    page._remove("vaal")
    assert "vaal" not in window.sm.settings.currency.currencies


def test_add_hint_explains_placement_and_low_volume(window: MainWindow) -> None:
    page = window.pages[2]
    page.add_combo.set_currencies(page._available(), "vaal")
    page._update_add_hint()

    hint = page.add_row.hint.text()
    assert "between Chaos and Exalted" in hint
    assert "Few trades" in hint


def test_duplicate_hotkey_is_refused(window: MainWindow) -> None:
    page = window.pages[3]
    page._save(window.sm, "calcprice_key", "f1")

    assert window.sm.settings.keys.calcprice_key == "f3"
    assert "already used" in page.subtitle.text()


def test_hotkey_events_fill_recent_and_toast(window: MainWindow) -> None:
    c = window.c
    c._on_event(HotkeyEvent("copied", "", "Hate Corona", 1, "chaos"))
    assert c.last_copied is not None

    c._on_event(HotkeyEvent("repriced", "", "Hate Corona", 1, "chaos", 94, "exalted", 10.3))
    assert c.last_copied is None
    assert c.recent[0].new_price == 94
    assert window.toast.isVisible()


def test_toast_can_be_turned_off(window: MainWindow) -> None:
    window.sm.update("gui", show_toast=False)

    window.c._on_event(HotkeyEvent("repriced", "", None, 1, "chaos", 94, "exalted", 10.3))

    assert not window.toast.isVisible()


def test_changing_league_reloads_prices(window: MainWindow, monkeypatch: pytest.MonkeyPatch) -> None:
    requested: list[bool] = []
    monkeypatch.setattr(window.c, "refresh_prices", lambda *, force=False: requested.append(force))

    window.sm.update("currency", leagues=["Standard", "Runes of Aldur"], active_league="Runes of Aldur")

    assert requested == [False]
    assert window.c.prices.league == "Runes of Aldur"


def test_geometry_is_saved_without_the_shadow_margin(window: MainWindow) -> None:
    window.show()
    window.setGeometry(100, 80, 900 + 2 * SHADOW, 700 + 2 * SHADOW)
    window._save_geometry()

    gui = window.sm.settings.gui
    assert (gui.position.x, gui.position.y) == (100 + SHADOW, 80 + SHADOW)
    assert (gui.size.width, gui.size.height) == (900, 700)
