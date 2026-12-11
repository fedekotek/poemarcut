"""Developer mode (one key that copied, opened and repriced) was removed in 0.8.1 because it broke GGG's rules.

These tests keep it gone: no setting turns it back on, the old key does nothing, and settings files that
still carry its fields load without them.
"""

from pathlib import Path

import pytest
from pynput.keyboard import Key
from yaml import SafeDumper, SafeLoader, dump, load

from poemarcut import keyboard, settings
from tests.test_keyboard_currency_switch import FakeGame, _item

GONE = ("dev_mode", "combo_key", "combo_open_delay")


def test_no_setting_can_merge_keys() -> None:
    fields = set(settings.KeySettings.model_fields) | set(settings.LogicSettings.model_fields)
    assert not fields & set(GONE)
    assert not hasattr(keyboard, "_handle_dev_combo")


def test_the_old_one_key_reprice_key_does_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    game = FakeGame(monkeypatch, item_text=_item("1 divine"), dialog_price="1")

    keyboard.on_release(key=Key.f5)

    assert game.hotkeys == []
    assert game.pasted == []
    assert game.presses == []
    assert game.clipboard_reads == 0
    assert not game.dialog_open
    assert game.events == []


def test_old_settings_files_load_without_the_removed_fields(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "settings.yaml"
    monkeypatch.setattr(settings, "SETTINGS_FILE", path)
    old = {
        "keys": {"copyitem_key": "f1", "combo_key": "f5"},
        "logic": {"discount_percent": 15, "dev_mode": True, "combo_open_delay": 0.5},
    }
    path.write_text(dump(old, sort_keys=False, Dumper=SafeDumper), encoding="utf-8")

    manager = settings.SettingsManager()
    manager.update("logic", discount_percent=20)  # saves the file again

    assert manager.settings.logic.discount_percent == 20
    assert manager.settings.keys.copyitem_key == "f1"
    saved = load(path.read_text(encoding="utf-8"), Loader=SafeLoader)
    assert not set(saved["keys"]) & set(GONE)
    assert not set(saved["logic"]) & set(GONE)
