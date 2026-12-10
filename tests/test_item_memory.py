"""Tests for the F1 pop-up remembering items PoEMarcut lowered before ("lowered 3 times \u00b7 last 2 d ago")."""

import time
from pathlib import Path

from PyQt6.QtWidgets import QApplication

from poemarcut import settings
from poemarcut.history import STUCK_AFTER, Entry, History
from poemarcut.keyboard import HotkeyEvent
from poemarcut.ui.controller import Controller
from poemarcut.ui.theme import AMBER, INK3
from poemarcut.ui.toast import COPIED_NAME, Toast, memory_text, times_text
from poemarcut.ui.widgets import IconStore
from poemarcut.ui.window import MainWindow
from tests.test_ui import sm, window  # noqa: F401  (fixtures)

NOW = 1.8e9
HOUR = 3600
DAY = 86400


def _entry(name: str | None, at: float, league: str = "Standard") -> Entry:
    return Entry(at=at, item_name=name, old_price=10, old_currency="chaos", new_price=9, new_currency="chaos", cut_percent=10.0, league=league)


def test_history_knows_when_an_item_was_last_lowered_per_league(tmp_path: Path) -> None:
    history = History(tmp_path / "history.jsonl")
    for entry in (_entry("Hate Corona", NOW - 3 * DAY), _entry("Hate Corona", NOW - DAY), _entry("Other Ring", NOW), _entry("Hate Corona", NOW - HOUR, league="Runes of Aldur")):
        history.add(entry)

    assert history.last_lowered("Hate Corona", "Standard") == NOW - DAY
    assert history.last_lowered("Hate Corona") == NOW - HOUR
    assert history.last_lowered("Never Lowered", "Standard") is None
    assert history.last_lowered(None) is None


def test_times_text() -> None:
    assert times_text(1) == "once"
    assert times_text(2) == "twice"
    assert times_text(7) == "7 times"


def test_memory_text_wording() -> None:
    assert memory_text(0, None) == ""
    assert memory_text(1, NOW - 5 * HOUR, now=NOW) == "lowered once \u00b7 5 h ago"
    assert memory_text(2, NOW - 2 * DAY, now=NOW) == "lowered twice \u00b7 last 2 d ago"
    assert memory_text(3, NOW - 12 * 60, now=NOW) == "lowered 3 times \u00b7 last 12 min ago"
    assert memory_text(4, NOW - 20, now=NOW) == "lowered 4 times \u00b7 just now"
    assert memory_text(2, None) == "lowered twice"


def test_controller_item_memory_counts_the_current_league_only(qapp: QApplication, sm: settings.SettingsManager) -> None:  # noqa: ARG001, F811
    c = Controller(sm)
    c.history.add(_entry("Hate Corona", NOW - DAY))
    c.history.add(_entry("Hate Corona", NOW - HOUR))
    c.history.add(_entry("Hate Corona", NOW, league="Runes of Aldur"))

    assert c.item_memory(HotkeyEvent("copied", "", "Hate Corona", 9, "chaos")) == (2, NOW - HOUR)
    assert c.item_memory(HotkeyEvent("copied", "", "Doom Loop", 9, "chaos")) == (0, None)
    assert c.item_memory(HotkeyEvent("copied", "", None, 9, "chaos")) == (0, None)


def test_copy_pop_up_shows_nothing_extra_the_first_time(qapp: QApplication) -> None:  # noqa: ARG001
    toast = Toast(IconStore())
    toast.show_event(HotkeyEvent("copied", "", "Hate Corona", 9, "chaos"), times_lowered=0, last_lowered=None)
    assert all("lowered" not in text for text, *_ in toast._parts())
    assert len(toast._parts()) == COPIED_NAME + 1
    toast.hide()


def test_copy_pop_up_remembers_and_turns_amber(qapp: QApplication) -> None:  # noqa: ARG001
    toast = Toast(IconStore())
    event = HotkeyEvent("copied", "", "Hate Corona", 9, "chaos")

    toast.show_event(event, times_lowered=1, last_lowered=time.time() - 2 * DAY)
    assert toast._parts()[-1][0] == "lowered once \u00b7 2 d ago"
    assert toast._parts()[-1][3] == INK3

    toast.show_event(event, times_lowered=STUCK_AFTER, last_lowered=time.time() - 2 * DAY)
    assert toast._parts()[-1][0] == f"lowered {STUCK_AFTER} times \u00b7 last 2 d ago"
    assert toast._parts()[-1][3] == AMBER
    toast.hide()


def test_a_long_item_name_gives_way_to_the_memory_note(qapp: QApplication) -> None:  # noqa: ARG001
    toast = Toast(IconStore())
    toast.show_event(HotkeyEvent("copied", "", "Hate Corona " * 8, 1234, "exalted"), times_lowered=4, last_lowered=time.time() - HOUR)
    parts = toast._parts()

    assert toast._room_after(parts, COPIED_NAME) > 0  # the name is shortened to keep room for the note
    assert toast._room_after(parts, COPIED_NAME - 1) == 0
    toast.hide()


def test_window_passes_the_memory_for_copies_and_keeps_the_reprice_count(window: MainWindow) -> None:  # noqa: F811
    c = window.c
    for price in (3, 2):
        c._on_event(HotkeyEvent("repriced", "", "Hate Corona", price, "chaos", price - 1, "chaos", 30.0))
    assert window.toast.times_lowered == 2  # the reprice pop-up counts the reprice it shows
    last = c.history.entries[-1].at

    c._on_event(HotkeyEvent("copied", "", "Hate Corona", 1, "chaos"))
    assert (window.toast.times_lowered, window.toast.last_lowered) == (2, last)
    assert window.toast._parts()[-1][0].startswith("lowered twice")

    c._on_event(HotkeyEvent("copied", "", "Doom Loop", 5, "chaos"))
    assert (window.toast.times_lowered, window.toast.last_lowered) == (0, None)
