"""Tests for the in-app guide: first run, the user's keys, live progress and navigation."""

from collections.abc import Iterator
from pathlib import Path

import pytest
import yaml
from PyQt6.QtWidgets import QApplication

from poemarcut import currency, settings
from poemarcut.keyboard import HotkeyEvent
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


def _open(sm: settings.SettingsManager) -> MainWindow:
    controller = Controller(sm)
    w = MainWindow(controller)
    controller.start(network=False, hotkeys=False)
    return w


def _close(w: MainWindow) -> None:
    w.toast.hide()
    if w.tray is not None:
        w.tray.hide()
    w.hide()
    w.deleteLater()


@pytest.fixture
def window(qapp: QApplication, sm: settings.SettingsManager) -> Iterator[MainWindow]:  # noqa: ARG001
    w = _open(sm)
    yield w
    _close(w)


def test_guide_opens_on_first_run_and_not_after(qapp: QApplication, sm: settings.SettingsManager) -> None:  # noqa: ARG001
    first = _open(sm)
    assert first.stack.currentWidget() is first.guide
    assert first.sidebar.current == first.pages.index(first.guide)
    first.sidebar.page_selected.emit(first.pages.index(first.overview))  # leaving the guide counts as seen
    assert sm.settings.gui.guide_seen
    _close(first)

    second = _open(settings.SettingsManager())  # reads the saved file again
    assert second.stack.currentWidget() is second.overview
    _close(second)


def test_steps_name_the_bound_keys(window: MainWindow) -> None:
    window.sm.update("keys", copyitem_key="f7", rightclick_key="f8", calcprice_key="f9")
    steps = window.guide.steps()

    assert [s.key for s in steps] == ["", "F7", "F8", "F9"]
    assert "F7" in steps[1].heading
    assert "F9" in window.guide.tips.text()


def test_confirm_setting_changes_the_last_step(window: MainWindow) -> None:
    window.sm.update("logic", enter_after_calcprice=False)
    assert "F4" in window.guide.steps()[3].caption

    window.sm.update("logic", enter_after_calcprice=True)
    assert "confirms" in window.guide.steps()[3].caption


def test_copied_event_ticks_copy_and_moves_to_open(window: MainWindow) -> None:
    guide = window.guide
    window.c._on_event(HotkeyEvent("copied", "", "Hate Corona", 1, "chaos"))

    assert guide.current == 2
    assert {0, 1} <= guide.done
    assert guide.status_text() == "Got it: 1 Chaos copied from Hate Corona."
    ex = guide.example()
    assert (ex.item, ex.price, ex.currency) == ("Hate Corona", 1, "chaos")


def test_repriced_event_ticks_every_step(window: MainWindow) -> None:
    guide = window.guide
    window.c._on_event(HotkeyEvent("repriced", "", "Hate Corona", 1, "chaos", 94, "exalted", 10.3))

    assert guide.current == 3
    assert guide.done == {0, 1, 2, 3}
    assert guide.status_text() == "Done: 1 Chaos → 94 Exalted."
    assert guide.next.text() == "Done"


def test_warning_shows_on_the_current_step(window: MainWindow) -> None:
    guide = window.guide
    guide.go(1)
    window.c._on_event(HotkeyEvent("warning", "Couldn't read a price. Hover an item first."))

    assert guide.current == 1
    assert "Couldn't read a price" in guide.status_text()
    guide.go(2)
    assert guide.status_text() == ""


def test_back_next_and_done(window: MainWindow) -> None:
    guide = window.guide
    assert guide.current == 0
    assert not guide.back.isEnabled()
    for expected in (1, 2, 3):
        guide.next.click()
        assert guide.current == expected
    assert guide.next.text() == "Done"
    guide.back.click()
    assert guide.current == 2
    guide.next.click()
    guide.next.click()  # Done

    assert window.stack.currentWidget() is window.overview
    assert window.sm.settings.gui.guide_seen


def test_example_uses_the_users_currencies(window: MainWindow) -> None:
    ex = window.guide.example()

    assert ex.currency == "chaos"  # the second most valuable of divine, chaos, exalted
    r = window.c.preview(1, "chaos")
    assert r is not None
    assert (ex.new_price, ex.new_currency) == (r.price, r.currency)


def test_guide_links_open_the_guide(window: MainWindow) -> None:
    window.show_page(window.pages.index(window.hotkeys))
    window.hotkeys.guide_button.click()
    assert window.stack.currentWidget() is window.guide

    window.show_page(0)
    window.overview.recent.open_guide.emit()
    assert window.stack.currentWidget() is window.guide


def test_old_settings_without_guide_seen_load(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "settings.yaml"
    monkeypatch.setenv("POEMARCUT_HOME", str(tmp_path))
    monkeypatch.setattr(settings, "SETTINGS_FILE", path)
    path.write_text(yaml.safe_dump({"gui": {"always_on_top": True, "show_toast": False}}), encoding="utf-8")

    sm = settings.SettingsManager()

    assert sm.settings.gui.always_on_top
    assert sm.settings.gui.guide_seen is False
