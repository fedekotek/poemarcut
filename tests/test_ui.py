"""Tests for the main window, its pages and the controller (offscreen, no network, no hotkeys)."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from PyQt6.QtWidgets import QApplication

from poemarcut import currency, logic, settings, update
from poemarcut.history import History
from poemarcut.keyboard import HotkeyEvent
from poemarcut.ui.controller import Controller, refresh_message
from poemarcut.ui.pages import LadderView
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
    page = window.overview
    page.try_currency.set_currencies(window.c.ladder(), "chaos")
    page.try_price.setValue(100)

    assert page.try_result.text().startswith("90 Chaos")


def test_pricing_page_saves_settings(window: MainWindow) -> None:
    page = window.pricing
    page.discount.setValue(15)
    page.endings.set_value("charm")
    page.endings.changed.emit("charm")

    s = window.sm.settings.logic
    assert s.discount_percent == 15
    assert s.price_endings == "charm"
    assert "round number" in page.endings_row.hint.text()


def test_adding_and_removing_currencies(window: MainWindow) -> None:
    page = window.currencies
    page.add_combo.set_currencies(page._available(), "vaal")
    page._add()
    assert "vaal" in window.sm.settings.currency.currencies

    page._remove("vaal")
    assert "vaal" not in window.sm.settings.currency.currencies


def test_add_hint_explains_placement_and_low_volume(window: MainWindow) -> None:
    page = window.currencies
    page.add_combo.set_currencies(page._available(), "vaal")
    page._update_add_hint()

    hint = page.add_row.hint.text()
    assert "between Chaos and Exalted" in hint
    assert "barely trades" in hint


def test_duplicate_hotkey_is_refused(window: MainWindow) -> None:
    page = window.hotkeys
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


def test_reprices_are_saved_and_listed_in_history(window: MainWindow) -> None:
    c = window.c
    c._on_event(HotkeyEvent("repriced", "", "Hate Corona", 1, "chaos", 94, "exalted", 10.3))
    c._on_event(HotkeyEvent("repriced", "", "Bone Ring", 5, "exalted", 4, "exalted", 20.0))
    page = window.history

    assert page.list.shown == 2
    assert page.count.text() == "2 reprices"
    assert window.overview.stats.tiles()[0].value == "2"

    page.search.setText("bone")
    assert page.list.shown == 1
    assert page.count.text() == "1 of 2"

    page.search.setText("exalted 94")
    assert page.list.shown == 1

    saved = History()
    saved.load()
    assert [e.item_name for e in saved.entries] == ["Hate Corona", "Bone Ring"]


def test_view_all_opens_the_history_page(window: MainWindow) -> None:
    window.overview.recent.view_all.emit()

    assert window.stack.currentWidget() is window.history
    assert window.sidebar.current == window.pages.index(window.history)


def test_clear_history_needs_two_clicks(window: MainWindow) -> None:
    c = window.c
    c._on_event(HotkeyEvent("repriced", "", "Hate Corona", 1, "chaos", 94, "exalted", 10.3))
    page = window.history

    page.clear_button.click()
    assert c.history.entries
    assert "again" in page.clear_button.text()

    page.clear_button.click()
    assert not c.history.entries
    assert page.clear_button.text() == "Clear history"
    assert not window.snackbar.isHidden()
    assert window.snackbar.message == "History cleared."


def test_refresh_button_result_shows_in_a_snackbar(window: MainWindow) -> None:
    c = window.c
    c._on_prices_loaded(c.prices, manual=True)

    assert not window.snackbar.isHidden()
    assert window.snackbar.message.startswith("Prices updated")
    assert "4 currencies" in window.snackbar.message


def test_automatic_refresh_stays_quiet(window: MainWindow) -> None:
    window.c._on_prices_loaded(window.c.prices)

    assert window.snackbar.isHidden()


def test_refresh_message_explains_failures() -> None:
    msg, tone = refresh_message(currency.PriceData(league="Standard", fetch_failed=True))
    assert tone == "warn"
    assert "Couldn't reach poe.ninja" in msg


def test_overview_shows_when_prices_were_updated(window: MainWindow) -> None:
    label = window.overview.updated
    assert label.text().startswith("Updated")

    window.c.refreshing = True
    assert label.text() == "Updating…"


def test_about_page_shows_the_update_check(window: MainWindow) -> None:
    c = window.c
    about = window.about

    c._on_update_checked(update.UpdateResult(update.AVAILABLE, "v9.9.9"))
    assert about.download_button.isVisibleTo(about)
    assert "9.9.9 is out" in about.version_row.hint.text()
    assert window.sidebar.update_ready

    c._on_update_checked(update.UpdateResult(update.LATEST, "v0.0.1"))
    assert not about.download_button.isVisibleTo(about)
    assert "latest version" in about.version_row.hint.text()

    c._on_update_checked(update.UpdateResult(update.NO_RELEASES))
    assert "No releases" in about.version_row.hint.text()

    c._on_update_checked(update.UpdateResult(update.FAILED))
    assert "Couldn't reach GitHub" in about.version_row.hint.text()


def test_about_page_quotes_ggg_word_for_word(window: MainWindow) -> None:
    quotes = [q.quote.text() for q in window.about.quotes]

    assert any("may only perform one action that interacts with the game" in q for q in quotes)
    assert any("Reading from the screen or clipboard may only be performed once per manual key press." in q for q in quotes)
    assert window.about.notice.text() == "This product isn't affiliated with or endorsed by Grinding Gear Games in any way."


def test_confirm_key_is_off_while_f3_confirms(window: MainWindow) -> None:
    field = window.hotkeys.fields["enter_key"]
    hint = window.hotkeys.rows["enter_key"].hint

    window.sm.update("logic", enter_after_calcprice=True)
    assert not field.isEnabled()
    assert "Not needed" in hint.text()

    window.sm.update("logic", enter_after_calcprice=False)
    assert field.isEnabled()
    assert "Presses Enter" in hint.text()


def test_reprice_options_live_under_the_reprice_key(window: MainWindow) -> None:
    page = window.hotkeys
    assert not hasattr(window.pricing, "enter_toggle")

    page.enter_toggle.setChecked(False)
    assert window.sm.settings.logic.enter_after_calcprice is False
    assert page.fields["enter_key"].isEnabled()

    page.enter_toggle.setChecked(True)
    assert window.sm.settings.logic.enter_after_calcprice is True
    assert not page.fields["enter_key"].isEnabled()

    page.delay.setValue(0.5)
    assert window.sm.settings.logic.price_delay == 0.5


def test_discount_cannot_exceed_switch_point_or_largest_cut(window: MainWindow) -> None:
    page = window.pricing
    page.max_cut.setValue(30)
    page.switch_above.setValue(25)
    page.discount.setValue(40)  # clamped

    assert page.discount.value() == 25
    assert window.sm.settings.logic.discount_percent == 25
    page.max_cut.setValue(10)  # can't go below the discount
    assert page.max_cut.value() == 25


def test_endings_hint_uses_the_current_discount(window: MainWindow) -> None:
    page = window.pricing
    page.discount.setValue(10)
    page.endings.set_value("charm")
    page.endings.changed.emit("charm")
    assert "100 \u2192 89" in page.endings_row.hint.text()

    page.endings.set_value("exact")
    page.endings.changed.emit("exact")
    assert "100 \u2192 90" in page.endings_row.hint.text()


def test_try_a_price_explains_the_cheapest_currency(window: MainWindow) -> None:
    page = window.overview
    window.sm.update("currency", currencies=["divine", "chaos", "exalted"])
    page.try_currency.set_currencies(window.c.ladder(), "exalted")
    page.try_price.setValue(1)
    page._update_try()

    assert "cheapest currency" in page.try_result.text()


def test_texts_follow_the_bound_keys(window: MainWindow) -> None:
    window.sm.update("keys", calcprice_key="f7")

    assert "F7" in window.overview.try_hint.text()
    assert "F7" in window.pricing.discount_row.hint.text()
    assert window.pricing.floor_row.hint.text().startswith("F7 stops at")


def test_minimum_discount_is_a_switch(window: MainWindow) -> None:
    page = window.pricing
    assert window.sm.settings.logic.minimum_discount is None
    assert not page.min_row.isVisibleTo(page)

    page.min_toggle.setChecked(True)
    assert page.min_row.isVisibleTo(page)
    assert window.sm.settings.logic.minimum_discount == 1

    page.min_amount.setValue(3)
    assert window.sm.settings.logic.minimum_discount == 3
    assert "at least the value of 3" in page.min_row.hint.text()

    page.min_toggle.setChecked(False)
    assert window.sm.settings.logic.minimum_discount is None
    assert not page.min_row.isVisibleTo(page)


def test_pricing_hints_use_the_current_numbers(window: MainWindow) -> None:
    page = window.pricing
    window.sm.update("currency", currencies=["divine", "chaos", "exalted"])
    page.discount.setValue(15)

    assert "At 15%, 100 becomes 85" in page.discount_row.hint.text()
    assert "more than 25%" in page.switch_row.hint.text()
    assert "becomes" in page.switch_row.hint.text()  # a live example
    assert "more than 50%" in page.max_row.hint.text()


def test_price_floor_is_a_switch(window: MainWindow) -> None:
    page = window.pricing
    assert window.sm.settings.logic.price_floor is None
    assert not page.floor_row.isVisibleTo(page)

    page.floor_toggle.setChecked(True)
    assert page.floor_row.isVisibleTo(page)
    assert window.sm.settings.logic.price_floor == 5
    assert window.sm.settings.logic.price_floor_currency == "exalted"
    assert page.floor_row.hint.text() == "F3 stops at 5 Exalted and tells you instead of cutting further."

    page.floor_amount.setValue(7)
    page.floor_currency.setCurrentIndex(page.floor_currency.findData("chaos"))
    assert window.sm.settings.logic.price_floor == 7
    assert window.sm.settings.logic.price_floor_currency == "chaos"
    assert "stops at 7 Chaos" in page.floor_row.hint.text()

    page.floor_toggle.setChecked(False)
    assert window.sm.settings.logic.price_floor is None
    assert window.sm.settings.logic.price_floor_currency == "chaos"  # kept for next time
    assert not page.floor_row.isVisibleTo(page)


def test_try_a_price_explains_the_floor(window: MainWindow) -> None:
    page = window.overview
    window.sm.update("currency", currencies=["divine", "chaos", "exalted"])
    window.sm.update("logic", price_floor=5, price_floor_currency="chaos")
    page.try_currency.set_currencies(window.c.ladder(), "chaos")

    page.try_price.setValue(5)
    assert page.try_result.text() == "Can't go lower: your floor is 5 Chaos"

    page.try_price.setValue(100)
    assert page.try_result.text().startswith("90 Chaos")


def test_ladder_says_when_the_floor_stops_f3(window: MainWindow) -> None:
    c = window.c
    window.sm.update("currency", currencies=["divine", "chaos", "exalted"])
    window.sm.update("logic", price_floor=5, price_floor_currency="chaos")

    stop = c.preview_outcome(1, "exalted")
    assert stop == logic.FloorStop(5, "chaos")
    assert LadderView.reason(stop, is_lowest=True) == "At your floor"
    assert LadderView.reason(None, is_lowest=True) == "Lowest currency"
    assert LadderView.reason(None, is_lowest=False) == "Over your largest cut"
    assert c.preview(1, "chaos") is None  # preview() keeps its old answer for callers that don't need the reason

    one_divine = c.preview(1, "divine")  # 1 divine = 5.14 chaos: 4 chaos would be under the floor
    assert one_divine is not None
    assert (one_divine.price, one_divine.currency) == (5, "chaos")

    ladder = window.overview.ladder
    ladder.resize(640, ladder.height())
    assert not ladder.grab().isNull()  # paints the floor rows without errors
