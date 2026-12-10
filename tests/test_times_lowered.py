"""Tests for counting how many times an item was lowered, and showing it in the reprice pop-up."""

from pathlib import Path

from PyQt6.QtWidgets import QApplication

from poemarcut import settings
from poemarcut.history import STUCK_AFTER, Entry, History
from poemarcut.keyboard import HotkeyEvent
from poemarcut.ui.controller import Controller
from poemarcut.ui.theme import AMBER, INK3
from poemarcut.ui.toast import Toast, lowered_text
from poemarcut.ui.widgets import IconStore
from tests.test_ui import sm  # noqa: F401  (fixture)


def _entry(name: str | None, league: str = "Standard", at: float = 1.8e9) -> Entry:
    return Entry(at=at, item_name=name, old_price=1, old_currency="chaos", new_price=9, new_currency="vaal", cut_percent=13.0, league=league)


def test_history_counts_reprices_of_one_item_per_league(tmp_path: Path) -> None:
    history = History(tmp_path / "history.jsonl")
    for entry in (_entry("Hate Corona"), _entry("Hate Corona"), _entry("Other Ring"), _entry("Hate Corona", league="Runes of Aldur")):
        history.add(entry)

    assert history.times_lowered("Hate Corona", "Standard") == 2
    assert history.times_lowered("Hate Corona") == 3
    assert history.times_lowered(None, "Standard") == 0


def test_lowered_text() -> None:
    assert lowered_text(1) == ""
    assert lowered_text(2) == "lowered twice"
    assert lowered_text(5) == "lowered 5 times"


def test_controller_counts_the_event_it_just_saved(qapp: QApplication, sm: settings.SettingsManager) -> None:  # noqa: ARG001, F811
    c = Controller(sm)
    event = HotkeyEvent("repriced", "", "Hate Corona", 1, "chaos", 9, "vaal", 13.0)
    c._on_event(event)
    assert c.times_lowered(event) == 1
    c._on_event(HotkeyEvent("repriced", "", "Hate Corona", 9, "vaal", 8, "vaal", 11.0))
    assert c.times_lowered(event) == 2


def test_pop_up_says_how_many_times_and_turns_amber(qapp: QApplication) -> None:  # noqa: ARG001
    toast = Toast(IconStore())
    event = HotkeyEvent("repriced", "", "Hate Corona", 1, "chaos", 9, "vaal", 13.0)

    toast.show_event(event, times_lowered=1)
    assert all("lowered" not in text for text, *_ in toast._parts())

    toast.show_event(event, times_lowered=2)
    assert toast._parts()[-1][0] == "lowered twice"
    assert toast._parts()[-1][3] == INK3

    toast.show_event(event, times_lowered=STUCK_AFTER)
    assert toast._parts()[-1][0] == f"lowered {STUCK_AFTER} times"
    assert toast._parts()[-1][3] == AMBER
    toast.hide()
