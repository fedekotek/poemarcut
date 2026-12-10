"""Tests for history rows: item text kept with a reprice, its tooltip, and removing a row (offscreen)."""

import time
from pathlib import Path

from PyQt6.QtCore import QPointF
from PyQt6.QtWidgets import QApplication

from poemarcut import settings
from poemarcut.history import Entry, History
from poemarcut.item import TIP_MAX_LINES, tooltip_parts
from poemarcut.keyboard import HotkeyEvent
from poemarcut.ui.controller import Controller
from poemarcut.ui.history_page import HistoryList
from poemarcut.ui.pages.overview import RecentView
from poemarcut.ui.stats import row_name_rect, row_remove_rect
from tests.test_ui import sm  # noqa: F401  (fixture)

ITEM = (
    "Item Class: Rings\n"
    "Rarity: Rare\n"
    "Ventor's Gamble\n"
    "Gold Ring\n"
    "--------\n"
    "Requirements:\n"
    "Level: 45\n"
    "--------\n"
    "Item Level: 70\n"
    "--------\n"
    "+12% to all Elemental Resistances\n"
    "+31 to maximum Life\n"
    "--------\n"
    "Note: ~price 13 chaos\n"
)


def _entry(at: float, name: str | None = "Ventor's Gamble", text: str | None = ITEM) -> Entry:
    return Entry(at=at, item_name=name, old_price=13, old_currency="chaos", new_price=12, new_currency="chaos", cut_percent=8.0, item_text=text)


def test_tooltip_shows_name_and_base_then_the_item_without_its_price() -> None:
    title, body = tooltip_parts(ITEM)

    assert title == "Ventor's Gamble\nGold Ring"
    assert body == "Requirements:\nLevel: 45\n\nItem Level: 70\n\n+12% to all Elemental Resistances\n+31 to maximum Life"


def test_tooltip_handles_no_text_and_caps_long_items() -> None:
    assert tooltip_parts(None) == (None, "")
    long_text = "Rarity: Rare\nBig\n--------\n" + "\n".join(f"line {i}" for i in range(100))
    _title, body = tooltip_parts(long_text)
    assert len(body.split("\n")) == TIP_MAX_LINES
    assert body.endswith("…")


def test_item_text_is_saved_and_read_back(tmp_path: Path) -> None:
    h = History(tmp_path / "history.jsonl")
    h.add(_entry(time.time()))

    again = History(tmp_path / "history.jsonl")
    again.load()

    assert again.entries[0].item_text == ITEM


def test_remove_deletes_one_entry_from_the_file(tmp_path: Path) -> None:
    h = History(tmp_path / "history.jsonl")
    t = time.time()
    first, broken, last = _entry(t - 30), _entry(t - 20, name=None, text=None), _entry(t - 10)
    for e in (first, broken, last):
        h.add(e)

    assert h.remove(broken) is True
    assert h.remove(broken) is False

    again = History(tmp_path / "history.jsonl")
    again.load()
    assert again.entries == [first, last]


def test_recent_row_removes_with_its_button(qapp: QApplication, sm: settings.SettingsManager) -> None:  # noqa: ARG001, F811
    controller = Controller(sm)
    t = time.time()
    keep, bad = _entry(t - 60), _entry(t - 30, name=None, text=None)
    controller.history.add(keep)
    controller.history.add(bad)
    view = RecentView(controller)
    view.resize(640, view.height())

    hit = view._row_at(QPointF(100, view.HEAD_H + 4 + view.ROW_H / 2))  # first row: the newest, the broken one
    assert hit is not None
    rect, ev, removable = hit
    assert ev is bad
    assert removable is True
    button = row_remove_rect(640, rect.top(), rect.height()).center()

    assert view.rows.press(button) is True
    assert controller.history.entries == [keep]


def test_a_pending_copy_row_has_no_remove_button(qapp: QApplication, sm: settings.SettingsManager) -> None:  # noqa: ARG001, F811
    controller = Controller(sm)
    controller.last_copied = HotkeyEvent(kind="copied", message="", item_name="Hate Corona", old_price=1, old_currency="chaos")
    view = RecentView(controller)
    view.resize(640, view.height())

    hit = view._row_at(QPointF(100, view.HEAD_H + 4 + view.ROW_H / 2))

    assert hit is not None
    assert hit[2] is False


def test_hovering_the_name_shows_the_item(qapp: QApplication, sm: settings.SettingsManager) -> None:  # noqa: ARG001, F811
    controller = Controller(sm)
    controller.history.add(_entry(time.time()))
    view = HistoryList(controller)
    view.resize(640, view.height())
    view.show()
    row = next(r for r in view.rows if r.entry is not None)
    name = row_name_rect(640, row.top, row.height, row.entry).center()

    view.hover.move(name)
    assert view.hover.part == "name"
    view.hover._show_tip()

    assert view.hover.tip.isVisible()
    assert view.hover.tip.title == "Ventor's Gamble\nGold Ring"
    assert "Note:" not in view.hover.tip.text
    view.hover.leave()
    assert not view.hover.tip.isVisible()
    view.hide()
