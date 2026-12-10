"""F3 and the window's preview ("Try a price", the ladder) must always agree: same settings, same prices."""

from collections.abc import Iterator

import pytest
from pynput.keyboard import Key
from PyQt6.QtWidgets import QApplication

from poemarcut import keyboard, logic, settings
from poemarcut.ui.controller import Controller
from tests.test_keyboard_currency_switch import FakeGame, _item
from tests.test_ui import sm  # noqa: F401  (fixture)


@pytest.fixture
def controller(qapp: QApplication, sm: settings.SettingsManager) -> Iterator[Controller]:  # noqa: ARG001, F811
    c = Controller(sm)
    c.start(network=False, hotkeys=False)  # shows the store's prices (tests.test_ui's OVERVIEW)
    yield c
    c.shutdown()
    keyboard._last_price, keyboard._last_type, keyboard._last_item_name = None, None, None


def _f3(game: FakeGame, price: int, cur: str) -> tuple[int, str] | str:
    """Copy, open and reprice one item; return (new price, currency) or the warning F3 showed."""
    game.item_text, game.dialog_price, game.dialog_open = _item(f"{price} {cur}"), str(price), False
    game.events.clear()
    keyboard.on_release(key=Key.f1)
    keyboard.on_release(key=Key.f2)
    keyboard.on_release(key=Key.f3)
    last = game.events[-1]
    if last.kind == "repriced":
        assert last.new_price is not None
        assert last.new_currency is not None
        return last.new_price, last.new_currency
    return last.kind


@pytest.mark.parametrize(
    "pricing",
    [
        {},
        {"price_endings": "charm", "switch_currency_above": 30},
        {"minimum_discount": 20, "minimum_discount_currency": "exalted", "price_endings": "round"},
        {"price_floor": 50, "price_floor_currency": "exalted", "max_actual_discount": 30},
    ],
)
def test_f3_does_what_the_preview_says(controller: Controller, monkeypatch: pytest.MonkeyPatch, pricing: dict[str, object]) -> None:
    manager = controller.settings_manager
    manager.update("currency", currencies=["divine", "chaos", "exalted"])
    if pricing:
        manager.update("logic", **pricing)
    game = FakeGame(monkeypatch, item_text="", dialog_price="1")
    monkeypatch.setattr(settings, "settings_manager", manager)  # F3 reads the same settings as the window
    game.prices = controller.prices  # and the same prices (both come from currency.store in the app)

    for cur in ("divine", "chaos", "exalted"):
        for price in (1, 2, 3, 7, 10, 52, 100, 101, 250):
            preview = controller.preview_outcome(price, cur)
            expected = (preview.price, preview.currency) if isinstance(preview, logic.Reprice) else "warning"
            assert _f3(game, price, cur) == expected, (price, cur)
