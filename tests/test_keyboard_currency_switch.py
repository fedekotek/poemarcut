"""Tests for currency switching in the price dialog driven by `keyboard.on_release`.

A small fake of the game is used: ctrl+c copies the hovered item's text (or the selected
price text once the price dialog is open), right-click opens the dialog, and up/down
arrow presses move the currency dropdown.
"""

import time
from collections.abc import Iterator
from types import MappingProxyType, SimpleNamespace

import pytest
from pynput.keyboard import Key

from poemarcut import constants, currency, keyboard, settings

# Fake PoE2 exchange: 1 divine = 30 chaos, 1 chaos = 8 exalted.
_VALUE_IN_EXALTED = {"divine": 240.0, "chaos": 8.0, "exalted": 1.0}


def fake_prices(values: dict[str, float] | None = None) -> currency.PriceData:
    """Prices as the store would hold them, valued in exalted orbs."""
    values = _VALUE_IN_EXALTED if values is None else values
    infos = {cid: currency.CurrencyInfo(id=cid, name=cid, value=v) for cid, v in values.items()}
    return currency.PriceData(league="Standard", primary="exalted", currencies=MappingProxyType(infos), fetched_at=time.time())


class FakeGame:
    def __init__(self, monkeypatch: pytest.MonkeyPatch, item_text: str, dialog_price: str, *, require_copy: bool = False) -> None:
        """Patch the game-facing modules so key handling acts on this fake.

        "Only reprice copied items" is off here unless asked for, so tests can drive the reprice key on its own.
        """
        self.item_text = item_text
        self.dialog_price = dialog_price
        self.dialog_open = False
        self.clipboard = ""
        self.pasted: list[str] = []
        self.arrows: list[str] = []
        self.presses: list[str] = []  # every key pyautogui.press sent (tab, arrows, enter)
        self.hotkeys: list[tuple[str, ...]] = []
        self.clipboard_reads = 0

        monkeypatch.setattr(keyboard, "is_poe_game_window", lambda: True)
        monkeypatch.setattr(keyboard, "pydirectinput", None)
        monkeypatch.setattr(keyboard.time, "sleep", lambda _s: None)
        monkeypatch.setattr(keyboard.pyperclip, "copy", self._copy)
        monkeypatch.setattr(keyboard.pyperclip, "paste", self._paste)
        monkeypatch.setattr(keyboard.pyautogui, "hotkey", self._hotkey)
        monkeypatch.setattr(keyboard.pyautogui, "rightClick", self._right_click)
        monkeypatch.setattr(keyboard.pyautogui, "press", self._press)
        monkeypatch.setattr(keyboard.pyautogui, "write", lambda *_a, **_k: None)
        self.prices = fake_prices()
        self.price_snapshots = 0  # F3 takes one snapshot of the prices per press, and never downloads
        monkeypatch.setattr(keyboard.currency, "cached_prices", self._cached_prices)

        fake_settings = settings.PoEMSettings(
            keys=settings.KeySettings(),
            logic=settings.LogicSettings(discount_percent=10, max_actual_discount=50, switch_currency_above=50, require_copy=require_copy),
            currency=settings.CurrencySettings(currencies=["divine", "chaos", "exalted"]),
            gui=settings.GuiSettings(),
        )
        monkeypatch.setattr(settings, "settings_manager", SimpleNamespace(settings=fake_settings))
        keyboard._last_price, keyboard._last_type, keyboard._last_item_name, keyboard._last_item_text = None, None, None, None
        self.events: list[keyboard.HotkeyEvent] = []
        monkeypatch.setattr(keyboard, "_event_callback", self.events.append)

    def _copy(self, text: str) -> None:
        self.clipboard = text

    def _paste(self) -> str:
        self.clipboard_reads += 1
        return self.clipboard

    def _hotkey(self, *keys: str) -> None:
        self.hotkeys.append(keys)
        if keys == ("ctrl", "c"):
            self.clipboard = self.dialog_price if self.dialog_open else self.item_text
        elif keys == ("ctrl", "v"):
            self.pasted.append(self.clipboard)

    def _right_click(self) -> None:
        self.dialog_open = True

    def _press(self, key: str) -> None:
        self.presses.append(key)
        if key in {"up", "down"}:
            self.arrows.append(key)

    def _cached_prices(self, _league: str) -> currency.PriceData:
        self.price_snapshots += 1
        return self.prices


def _item(price: str) -> str:
    return f"Item Class: Helmets\nRarity: Rare\nHate Corona\nAncestral Tiara\n--------\nNote: ~price {price}\n"


def _expected_arrows(from_currency: str, to_currency: str) -> list[str]:
    order = list(constants.MERCHANT_CURRENCIES)
    diff = order.index(to_currency) - order.index(from_currency)
    return ["down"] * diff if diff > 0 else ["up"] * -diff


@pytest.fixture(autouse=True)
def _reset_state() -> Iterator[None]:
    yield
    keyboard._last_price, keyboard._last_type, keyboard._last_item_name = None, None, None


def test_f1_f2_f3_converts_divine_to_chaos(monkeypatch: pytest.MonkeyPatch) -> None:
    game = FakeGame(monkeypatch, item_text=_item("1 divine"), dialog_price="1")

    keyboard.on_release(key=Key.f1)
    keyboard.on_release(key=Key.f2)
    keyboard.on_release(key=Key.f3)

    assert game.pasted == ["27"]  # 1 divine = 30 chaos, minus 10%
    assert game.arrows == _expected_arrows("divine", "chaos")


def test_f1_f2_f3_converts_chaos_to_exalted(monkeypatch: pytest.MonkeyPatch) -> None:
    game = FakeGame(monkeypatch, item_text=_item("1 chaos"), dialog_price="1")

    keyboard.on_release(key=Key.f1)
    keyboard.on_release(key=Key.f2)
    keyboard.on_release(key=Key.f3)

    assert game.pasted == ["7"]  # 1 chaos = 8 exalted, minus at least 10%
    assert game.arrows == _expected_arrows("chaos", "exalted")


def test_f1_f2_f3_at_lowest_currency_changes_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    """Regression: 1 exalted used to become a 'divine to chaos' conversion and select Greater Exalted."""
    game = FakeGame(monkeypatch, item_text=_item("1 exalted"), dialog_price="1")

    keyboard.on_release(key=Key.f1)
    keyboard.on_release(key=Key.f2)
    keyboard.on_release(key=Key.f3)

    assert game.pasted == []
    assert game.arrows == []


def test_unknown_currency_never_switches_dropdown(monkeypatch: pytest.MonkeyPatch) -> None:
    """Regression: with an unknown currency the highest one was assumed, moving the dropdown wrongly."""
    game = FakeGame(monkeypatch, item_text="", dialog_price="1")
    game.dialog_open = True  # price dialog opened with the mouse, so the item was never copied

    keyboard.on_release(key=Key.f3)

    assert game.pasted == []
    assert game.arrows == []


def test_unknown_currency_still_discounts_within_currency(monkeypatch: pytest.MonkeyPatch) -> None:
    game = FakeGame(monkeypatch, item_text="", dialog_price="20")
    game.dialog_open = True

    keyboard.on_release(key=Key.f3)

    assert game.pasted == ["18"]
    assert game.arrows == []


def test_failed_item_copy_does_not_reuse_stale_clipboard(monkeypatch: pytest.MonkeyPatch) -> None:
    game = FakeGame(monkeypatch, item_text="", dialog_price="1")
    game.clipboard = _item("1 divine")  # left over from an earlier copy of another item

    keyboard.on_release(key=Key.f1)

    assert keyboard._last_price is None
    assert keyboard._last_type is None


def test_f2_only_right_clicks(monkeypatch: pytest.MonkeyPatch) -> None:
    """GGG macro rules: one game interaction per key press, so F2 must not also copy the item."""
    game = FakeGame(monkeypatch, item_text=_item("1 divine"), dialog_price="1")

    keyboard.on_release(key=Key.f2)

    assert game.dialog_open
    assert game.hotkeys == []
    assert game.clipboard_reads == 0


def test_f1_reads_clipboard_once(monkeypatch: pytest.MonkeyPatch) -> None:
    """GGG overlay rules: the clipboard may only be read once per manual key press."""
    game = FakeGame(monkeypatch, item_text="", dialog_price="1")

    keyboard.on_release(key=Key.f1)

    assert game.hotkeys == [("ctrl", "c")]
    assert game.clipboard_reads == 1


def test_reprice_reports_event_for_gui(monkeypatch: pytest.MonkeyPatch) -> None:
    game = FakeGame(monkeypatch, item_text=_item("1 divine"), dialog_price="1")

    keyboard.on_release(key=Key.f1)
    keyboard.on_release(key=Key.f2)
    keyboard.on_release(key=Key.f3)

    kinds = [e.kind for e in game.events]
    assert kinds == ["copied", "repriced"]
    copied, repriced = game.events
    assert (copied.item_name, copied.old_price, copied.old_currency) == ("Hate Corona", 1, "divine")
    assert (repriced.new_price, repriced.new_currency) == (27, "chaos")
    assert repriced.cut_percent == pytest.approx(10.0)


def test_failed_copy_reports_a_clear_warning(monkeypatch: pytest.MonkeyPatch) -> None:
    game = FakeGame(monkeypatch, item_text="", dialog_price="1")

    keyboard.on_release(key=Key.f1)

    assert [e.kind for e in game.events] == ["warning"]
    assert "hover" in game.events[0].message.lower()


def test_charm_endings_setting_reaches_f3(monkeypatch: pytest.MonkeyPatch) -> None:
    game = FakeGame(monkeypatch, item_text=_item("100 chaos"), dialog_price="100")
    settings.settings_manager.settings.logic.price_endings = "charm"

    keyboard.on_release(key=Key.f1)
    keyboard.on_release(key=Key.f2)
    keyboard.on_release(key=Key.f3)

    assert game.pasted == ["89"]
    assert game.arrows == []


def test_f3_without_price_dialog_pastes_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    """Regression: with the dialog closed, ctrl+c copied the item and its digits became a huge price."""
    game = FakeGame(monkeypatch, item_text=_item("4 chaos"), dialog_price="1")  # dialog never opened

    keyboard.on_release(key=Key.f3)

    assert game.pasted == []
    assert [e.kind for e in game.events] == ["warning"]
    assert "price dialog" in game.events[0].message


def test_f1_with_price_dialog_open_explains_the_order(monkeypatch: pytest.MonkeyPatch) -> None:
    game = FakeGame(monkeypatch, item_text=_item("276 divine"), dialog_price="276")
    game.dialog_open = True

    keyboard.on_release(key=Key.f1)

    assert keyboard._last_price is None
    assert "price box" in game.events[0].message


def test_unknown_currency_reprice_event_has_no_question_marks(monkeypatch: pytest.MonkeyPatch) -> None:
    game = FakeGame(monkeypatch, item_text="", dialog_price="4")
    game.dialog_open = True

    keyboard.on_release(key=Key.f3)

    assert game.pasted == ["3"]
    event = game.events[-1]
    assert event.kind == "repriced"
    assert event.old_currency is None
    assert "?" not in event.message


class _NothingHoveredGame(FakeGame):
    """A game where ctrl+c with no dialog and nothing hovered leaves the clipboard untouched."""

    def _hotkey(self, *keys: str) -> None:
        if keys == ("ctrl", "c") and not self.dialog_open and not self.item_text:
            self.hotkeys.append(keys)
            return
        super()._hotkey(*keys)


def test_f3_ignores_old_number_left_on_clipboard(monkeypatch: pytest.MonkeyPatch) -> None:
    """Regression: a number left on the clipboard (e.g. the last F3's paste) was repriced again."""
    game = _NothingHoveredGame(monkeypatch, item_text="", dialog_price="1")
    game.clipboard = "90"  # left by the previous F3, or copied from another app

    keyboard.on_release(key=Key.f3)

    assert game.pasted == []
    assert [e.kind for e in game.events] == ["warning"]


def test_f3_at_price_floor_pastes_nothing_and_says_so(monkeypatch: pytest.MonkeyPatch) -> None:
    game = FakeGame(monkeypatch, item_text=_item("5 exalted"), dialog_price="5")
    settings.settings_manager.settings.logic.price_floor = 5  # in the default floor currency, Exalted

    keyboard.on_release(key=Key.f1)
    keyboard.on_release(key=Key.f2)
    reads, hotkeys = game.clipboard_reads, len(game.hotkeys)
    keyboard.on_release(key=Key.f3)

    assert game.pasted == []
    assert game.arrows == []
    assert game.hotkeys[hotkeys:] == [("ctrl", "c")]  # one game action: copying the price
    assert game.clipboard_reads - reads == 1  # GGG: the clipboard is read once per key press
    assert [e.kind for e in game.events] == ["copied", "warning"]
    assert game.events[-1].message == "Hate Corona is at your floor (5 Exalted Orb). Vendor it or keep the price."
    assert keyboard._last_price is None  # the copied item is used up, like after a reprice


def test_f3_clamps_to_the_price_floor(monkeypatch: pytest.MonkeyPatch) -> None:
    game = FakeGame(monkeypatch, item_text=_item("100 exalted"), dialog_price="100")
    settings.settings_manager.settings.logic.price_floor = 95  # 100 - 10% = 90 would be under it

    keyboard.on_release(key=Key.f1)
    keyboard.on_release(key=Key.f2)
    keyboard.on_release(key=Key.f3)

    assert game.pasted == ["95"]
    assert game.arrows == []
    repriced = game.events[-1]
    assert (repriced.kind, repriced.new_price, repriced.new_currency) == ("repriced", 95, "exalted")


def test_require_copy_is_on_by_default() -> None:
    assert settings.LogicSettings().require_copy is True


def test_with_require_copy_f3_does_nothing_until_f1(monkeypatch: pytest.MonkeyPatch) -> None:
    """The 150 -> 135 row with no item or currency: F3 must not touch the game without a copy."""
    game = FakeGame(monkeypatch, item_text="", dialog_price="150", require_copy=True)
    game.dialog_open = True

    keyboard.on_release(key=Key.f3)

    assert (game.hotkeys, game.pasted, game.presses, game.clipboard_reads) == ([], [], [], 0)
    assert [e.kind for e in game.events] == ["warning"]
    assert game.events[0].message == "Press F1 on the item first, so F3 knows what it's lowering."


def test_with_require_copy_f1_then_f3_reprices_and_keeps_the_item_text(monkeypatch: pytest.MonkeyPatch) -> None:
    text = _item("100 chaos")
    game = FakeGame(monkeypatch, item_text=text, dialog_price="100", require_copy=True)

    keyboard.on_release(key=Key.f1)
    game.dialog_open = True
    keyboard.on_release(key=Key.f3)

    assert game.pasted == ["90"]
    copied, repriced = game.events[0], game.events[-1]
    assert copied.kind == "copied"
    assert repriced.kind == "repriced"
    assert copied.item_text == repriced.item_text == text.strip()


def test_a_second_f3_needs_a_new_copy(monkeypatch: pytest.MonkeyPatch) -> None:
    game = FakeGame(monkeypatch, item_text=_item("100 chaos"), dialog_price="100", require_copy=True)
    keyboard.on_release(key=Key.f1)
    game.dialog_open = True
    keyboard.on_release(key=Key.f3)
    keyboard._last_reprice_done = None  # past the double-press guard

    keyboard.on_release(key=Key.f3)

    assert game.pasted == ["90"]
    assert game.events[-1].kind == "warning"
