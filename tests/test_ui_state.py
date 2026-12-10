"""Tests for controller state and the texts on the Overview, History and About pages (offscreen, no network)."""

import json
from collections.abc import Callable, Iterator
from pathlib import Path
from types import MappingProxyType

import pytest
from PyQt6.QtCore import QPointF
from PyQt6.QtGui import QImage, QPainter
from PyQt6.QtWidgets import QApplication, QWidget

from poemarcut import currency, history, settings
from poemarcut.currency import CurrencyInfo, PriceData
from poemarcut.history import Stats
from poemarcut.keyboard import HotkeyEvent
from poemarcut.ui import about_page, stats, theme
from poemarcut.ui.about_page import POLICY_QUOTES
from poemarcut.ui.controller import Controller, pick_current_league
from poemarcut.ui.history_page import StuckView
from poemarcut.ui.window import MainWindow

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
LEAGUES = ["Runes of Aldur", "HC Runes of Aldur", "SSF Runes of Aldur", "Standard", "Hardcore"]


@pytest.fixture
def sm(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> settings.SettingsManager:
    monkeypatch.setenv("POEMARCUT_HOME", str(tmp_path))
    monkeypatch.setattr(settings, "SETTINGS_FILE", tmp_path / "settings.yaml")
    monkeypatch.setattr(currency, "_current_leagues", set())  # no league list downloaded yet
    currency.store.clear()
    prices = currency.parse_overview("Standard", OVERVIEW, fetched_at=1e12)  # far future = fresh
    assert prices is not None
    currency.store._by_league["Standard"] = prices
    monkeypatch.setattr(currency.CurrencyStore, "_download", staticmethod(lambda _league: None))
    monkeypatch.setattr(currency, "icon_file", lambda *_a: None)
    return settings.SettingsManager()


@pytest.fixture
def make_window(qapp: QApplication, sm: settings.SettingsManager) -> Iterator[Callable[[], MainWindow]]:  # noqa: ARG001
    windows: list[MainWindow] = []

    def make() -> MainWindow:
        controller = Controller(sm)
        w = MainWindow(controller)
        controller.start(network=False, hotkeys=False)
        windows.append(w)
        return w

    yield make
    for w in windows:
        w.toast.hide()
        if w.tray is not None:
            w.tray.hide()
        w.hide()
        w.deleteLater()


@pytest.fixture
def window(make_window: Callable[[], MainWindow]) -> MainWindow:
    return make_window()


def texts_drawn(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Record every string the pages paint with theme.text."""
    drawn: list[str] = []
    real = theme.text

    def record(p: QPainter, x: float, y: float, s: str, *args: object, **kwargs: object) -> float:
        drawn.append(s)
        return real(p, x, y, s, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(theme, "text", record)
    return drawn


# ----- league ------------------------------------------------------------------------------------


def test_pick_current_league_skips_permanent_and_special_leagues() -> None:
    assert pick_current_league(LEAGUES) == "Runes of Aldur"
    assert pick_current_league(["Standard", "Hardcore", "Hardcore SSF", "Ruthless", "HC Ruthless Runes"]) is None
    assert pick_current_league([]) is None


def test_first_league_list_switches_from_standard_to_the_current_league(window: MainWindow, monkeypatch: pytest.MonkeyPatch) -> None:
    requested: list[bool] = []
    monkeypatch.setattr(window.c, "refresh_prices", lambda *, force=False: requested.append(force))

    window.c._on_leagues_loaded(LEAGUES)

    cur = window.sm.settings.currency
    assert cur.active_league == "Runes of Aldur"
    assert cur.league_chosen
    assert "Standard" in cur.leagues
    assert requested == [False]
    assert window.c.prices.league == "Runes of Aldur"
    assert "Runes of Aldur" in window.snackbar.message


def test_a_chosen_league_is_kept(window: MainWindow, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(window.c, "refresh_prices", lambda **_kw: None)
    window.c.choose_league("Standard")
    assert window.sm.settings.currency.league_chosen

    window.c._on_leagues_loaded(LEAGUES)

    assert window.sm.settings.currency.active_league == "Standard"


def test_choose_league_sets_the_league_and_reloads(window: MainWindow, monkeypatch: pytest.MonkeyPatch) -> None:
    requested: list[bool] = []
    monkeypatch.setattr(window.c, "refresh_prices", lambda *, force=False: requested.append(force))

    window.c.choose_league("Runes of Aldur")

    cur = window.sm.settings.currency
    assert (cur.active_league, cur.league_chosen) == ("Runes of Aldur", True)
    assert "Runes of Aldur" in cur.leagues
    assert requested == [False]


def test_changing_the_league_in_settings_counts_as_chosen(window: MainWindow, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(window.c, "refresh_prices", lambda **_kw: None)

    window.sm.update("currency", active_league="Runes of Aldur")
    window.sm.update("currency", active_league="Standard")
    window.c._on_leagues_loaded(LEAGUES)

    assert window.sm.settings.currency.active_league == "Standard"


def test_no_switch_when_only_permanent_leagues_are_listed(window: MainWindow) -> None:
    window.c._on_leagues_loaded(["Standard", "Hardcore"])

    cur = window.sm.settings.currency
    assert (cur.active_league, cur.league_chosen) == ("Standard", False)


def test_old_settings_without_league_chosen_still_load(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "settings.yaml"
    monkeypatch.setattr(settings, "SETTINGS_FILE", path)
    path.write_text("currency:\n  active_league: Runes of Aldur\n  leagues: [Runes of Aldur, Standard]\n", encoding="utf-8")

    cur = settings.SettingsManager().settings.currency

    assert (cur.active_league, cur.league_chosen) == ("Runes of Aldur", False)


# ----- copied item -------------------------------------------------------------------------------


@pytest.mark.parametrize("kind", ["warning", "error", "repriced"])
def test_any_other_event_forgets_the_copied_item(window: MainWindow, kind: str) -> None:
    c = window.c
    c._on_event(HotkeyEvent("copied", "", "Hate Corona", 1, "chaos"))
    assert c.last_copied is not None

    c._on_event(HotkeyEvent(kind, "Something", "Hate Corona", 1, "chaos", 94, "exalted", 10.3))  # type: ignore[arg-type]

    assert c.last_copied is None


def test_draw_reprice_uses_the_callers_copied_note(qapp: QApplication, monkeypatch: pytest.MonkeyPatch, window: MainWindow) -> None:  # noqa: ARG001
    drawn = texts_drawn(monkeypatch)
    image = QImage(400, 40, QImage.Format.Format_ARGB32)
    p = QPainter(image)
    ev = HotkeyEvent("copied", "", "Hate Corona", 1, "chaos")

    stats.draw_reprice(p, window.c.icons, 0, 20, 400, ev)
    stats.draw_reprice(p, window.c.icons, 0, 20, 400, ev, copied_note="copied \u00b7 now F2, then F3")
    p.end()

    assert "copied" in drawn
    assert "copied \u00b7 now F2, then F3" in drawn
    assert not any("waiting for" in s for s in drawn)


# ----- prices ------------------------------------------------------------------------------------


def test_manual_refresh_is_reported_even_if_an_automatic_one_finishes_first(window: MainWindow, monkeypatch: pytest.MonkeyPatch) -> None:
    c = window.c
    jobs: list[Callable[[], None]] = []
    monkeypatch.setattr(c._executor, "submit", jobs.append)

    c.refresh_prices()  # automatic, at startup
    c.refresh_prices(force=True)  # the Refresh button, while the first is still loading
    assert c.refreshing
    assert len(jobs) == 2

    c._on_prices_loaded(c.prices, False)  # noqa: FBT003
    assert c.refreshing
    assert window.snackbar.isHidden()

    c._on_prices_loaded(c.prices, True)  # noqa: FBT003
    assert not c.refreshing
    assert window.snackbar.message.startswith("Prices updated")


def test_worker_reports_whether_the_load_was_manual(window: MainWindow, monkeypatch: pytest.MonkeyPatch) -> None:
    c = window.c
    jobs: list[Callable[[], None]] = []
    loaded: list[tuple[str, bool]] = []
    monkeypatch.setattr(c._executor, "submit", jobs.append)
    monkeypatch.setattr(c, "_on_prices_loaded", lambda data, manual=False: loaded.append((data.league, manual)))
    c._prices_loaded.disconnect()
    c._prices_loaded.connect(c._on_prices_loaded)

    c.refresh_prices(force=True)
    jobs[0]()

    assert loaded == [("Standard", True)]


def test_history_values_are_in_divines_whatever_the_primary_currency(window: MainWindow) -> None:
    c = window.c
    c.prices = PriceData(
        league="Standard",
        primary="exalted",
        currencies=MappingProxyType(
            {
                "divine": CurrencyInfo("divine", "Divine Orb", 500.0),
                "chaos": CurrencyInfo("chaos", "Chaos Orb", 100.0),
                "exalted": CurrencyInfo("exalted", "Exalted Orb", 1.0),
            }
        ),
    )

    assert c._value(2, "chaos") == pytest.approx(0.4)
    assert c._value(500, "exalted") == pytest.approx(1.0)
    assert c._value(1, "vaal") is None
    assert c._value(None, "chaos") is None
    assert c._value(1, None) is None


# ----- stat tiles --------------------------------------------------------------------------------


def test_average_cut_tile_says_which_period(qapp: QApplication) -> None:  # noqa: ARG001
    session = stats.overview_tiles(Stats(session=5, avg_cut=12.4, avg_scope="session", switched=2), 0)
    all_time = stats.overview_tiles(Stats(all_time=9, avg_cut=20.0, avg_scope="all"), 0)
    empty = stats.overview_tiles(Stats(), 0)

    assert session[3].value == "\u221212%"
    assert "this session" in session[3].info
    assert "2 of 5 moved" in session[3].info
    assert "so this is all time" in all_time[3].info
    assert empty[3].value == "\u2013"
    assert "after your first one" in empty[3].info


def test_session_tile_says_when_the_app_opened(qapp: QApplication) -> None:  # noqa: ARG001
    start = 1_765_000_000.0
    tile = stats.overview_tiles(Stats(session=2), start)[0]

    assert tile.value == "2"
    assert tile.info.startswith("Reprices since you opened the app at ")


def test_history_shows_value_given_up_in_divines(qapp: QApplication) -> None:  # noqa: ARG001
    tile = stats.history_tiles(Stats(value_cut_today=0.2712), 0)[3]

    assert (tile.label, tile.value, tile.unit) == ("Given up today", "0.27", "Divine")
    assert stats.fmt_value(12.54) == "12.5 Divine"
    assert stats.fmt_value(0) == "0 Divine"
    assert stats.fmt_value(1284.4) == "1,284 Divine"


def test_tile_info_is_a_tooltip_on_the_info_icon(qapp: QApplication) -> None:  # noqa: ARG001
    host = QWidget()  # the tip is drawn inside the row's window
    host.resize(640, 300)
    row = stats.StatsRow(lambda: [stats.Tile("Today", "6", "Reprices today."), stats.Tile("All time", "71")])
    row.setParent(host)
    row.setGeometry(20, 20, 600, row.height())
    img = QImage(row.size(), QImage.Format.Format_ARGB32)
    row.render(img)  # paint once so the icon positions are known

    assert len(row._icons) == 1  # only tiles with info get an icon
    icon, centre, _text = row._icons[0]
    assert row.info_at(icon.center()) == "Reprices today."
    assert row.info_at(QPointF(5, 5)) == ""
    assert row.height() < 80  # no caption line any more

    host.show()
    row.show_tip(0)
    assert row.tip.isVisible()
    assert row.tip.parentWidget() is host
    assert not row.tip.isWindow()
    assert row.tip.text == "Reprices today."
    tip = row.tip.arrow_tip()
    target = row.mapToGlobal(centre.toPoint())
    assert abs(tip.x() - target.x()) <= 1  # the arrow points at the icon
    assert 0 < tip.y() - target.y() <= row.ICON_R + row.tip.GAP + 2  # just below it

    row.hide()
    assert not row.tip.isVisible()
    host.deleteLater()


# ----- hotkey names ------------------------------------------------------------------------------


def test_about_notes_name_the_bound_keys_and_keep_quotes_verbatim(window: MainWindow) -> None:
    about = window.about
    assert about.quotes[1].note.text().startswith("F1 always copies the item, F2 always opens the price dialog, F3")

    window.sm.update("keys", copyitem_key="f7", calcprice_key="f8")

    notes = [row.note.text() for row in about.quotes]
    assert notes[1].startswith("F7 always copies the item, F2 always opens the price dialog, F8")
    assert notes[3].startswith("F7 and F8 each read the clipboard once.")
    assert "F8 fills in and confirms" in notes[2]
    assert [row.quote.text() for row in about.quotes] == [f"\u201c{q}\u201d" for q, _n in POLICY_QUOTES]
    assert not any("{" in n for n in notes)


def test_policy_note_fills_every_placeholder(window: MainWindow) -> None:
    for _quote, note in POLICY_QUOTES:
        assert "{" not in about_page.policy_note(note, window.c)


def test_history_page_names_the_bound_reprice_key(window: MainWindow, monkeypatch: pytest.MonkeyPatch) -> None:
    page = window.history
    assert page.subtitle.text() == "Every price F3 lowered, saved on this PC."

    window.sm.update("keys", calcprice_key="f8")
    drawn = texts_drawn(monkeypatch)
    page.list.resize(600, page.list.height())
    page.list.grab()

    assert page.subtitle.text() == "Every price F8 lowered, saved on this PC."
    assert "No reprices yet. Every price F8 lowers is saved here." in drawn


# ----- repriced most -----------------------------------------------------------------------------


def _write_history(home: Path, entries: list[dict]) -> None:
    (home / history.FILE_NAME).write_text("\n".join(json.dumps(e) for e in entries), encoding="utf-8")


def test_repriced_most_never_opens_as_its_own_window(make_window: Callable[[], MainWindow], tmp_path: Path) -> None:
    now = history.time.time()
    line = {"item_name": "Hate Corona", "old_price": 1, "old_currency": "chaos", "new_price": 9, "new_currency": "vaal", "cut_percent": 13}
    _write_history(tmp_path, [{**line, "at": now - 60 * i} for i in range(3)])

    window = make_window()

    stuck = window.history.stuck
    assert stuck.items
    assert stuck.isVisibleTo(window.history)
    assert not stuck.isWindow()
    loose = StuckView(window.c)
    assert not loose.isVisible()
    loose.deleteLater()


def test_an_ended_league_is_never_picked(window: MainWindow, monkeypatch: pytest.MonkeyPatch) -> None:
    """Between leagues poe.ninja may list only Standard/Hardcore as running; old leagues must not be picked."""
    monkeypatch.setattr(currency, "_current_leagues", {"Standard", "Hardcore"})

    window.c._on_leagues_loaded(["Standard", "Hardcore", "Runes of Aldur"])  # Runes of Aldur has ended

    cur = window.sm.settings.currency
    assert (cur.active_league, cur.league_chosen) == ("Standard", False)
