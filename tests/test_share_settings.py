"""Tests for sharing settings: Export writes a readable file a friend can import, Import checks it first."""

import json
from pathlib import Path

import pytest
from PyQt6.QtWidgets import QFileDialog
from yaml import SafeDumper, SafeLoader, dump, load

from poemarcut import settings as settings_mod
from poemarcut.ui.window import MainWindow
from tests.test_ui import sm, window  # noqa: F401  (fixtures)


@pytest.fixture
def manager(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> settings_mod.SettingsManager:
    monkeypatch.setattr(settings_mod, "SETTINGS_FILE", tmp_path / "settings.yaml")
    return settings_mod.SettingsManager()


def _make_mine(m: settings_mod.SettingsManager) -> None:
    """Give a manager settings that differ from the defaults everywhere, shared or not."""
    m.update(
        "logic",
        discount_percent=15,
        switch_currency_above=30,
        max_actual_discount=40,
        minimum_discount=2,
        minimum_discount_currency="exalted",
        price_floor=3,
        price_floor_currency="chaos",
        price_endings="charm",
        enter_after_calcprice=False,
        price_delay=1.5,
        dev_mode=True,
        combo_open_delay=1.0,
    )
    m.update("keys", copyitem_key="f9", show_window_key="f7")
    m.update("currency", currencies=["divine", "exalted", "vaal"], leagues=["Dawn", "Standard"], active_league="Dawn")
    m.update("currency", autoupdate=False, league_chosen=True, separate_league_settings=True)
    m.update(
        "gui",
        always_on_top=True,
        minimize_to_tray=True,
        show_toast=False,
        sounds=True,
        start_minimized=True,
        start_with_windows=True,
        guide_seen=True,
        position=settings_mod.WindowPosition(x=5, y=6),
        size=settings_mod.WindowSize(width=1000, height=700),
    )


def _write(path: Path, data: object) -> Path:
    path.write_text(dump(data, sort_keys=False, Dumper=SafeDumper), encoding="utf-8")
    return path


def test_round_trip_copies_every_shared_setting(manager: settings_mod.SettingsManager, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _make_mine(manager)
    shared = tmp_path / "mine.yaml"
    manager.export_shared(shared)

    friend_file = tmp_path / "friend" / "settings.yaml"
    friend_file.parent.mkdir()
    monkeypatch.setattr(settings_mod, "SETTINGS_FILE", friend_file)
    friend = settings_mod.SettingsManager()
    friend.import_shared(shared)

    for section, fields in settings_mod.SHARED_FIELDS.items():
        mine, theirs = getattr(manager.settings, section), getattr(friend.settings, section)
        for name in fields:
            assert getattr(theirs, name) == getattr(mine, name), f"{section}.{name}"
    assert friend.settings.logic.discount_percent == 15
    assert friend.settings.currency.currencies == ["divine", "exalted", "vaal"]
    assert friend.settings.keys.show_window_key == "f7"
    assert friend.settings.gui.sounds is True
    assert load(friend_file.read_text(encoding="utf-8"), Loader=SafeLoader)["logic"]["discount_percent"] == 15  # saved


def test_per_machine_settings_are_not_exported(manager: settings_mod.SettingsManager, tmp_path: Path) -> None:
    _make_mine(manager)
    shared = tmp_path / "mine.yaml"
    manager.export_shared(shared)
    data = load(shared.read_text(encoding="utf-8"), Loader=SafeLoader)

    assert set(data) == {"poemarcut_settings", "logic", "currency", "keys", "gui"}
    assert "dev_mode" not in data["logic"]
    assert "price_delay" not in data["logic"]
    assert "combo_open_delay" not in data["logic"]
    assert set(data["currency"]) == {"currencies"}
    assert set(data["gui"]) == {"always_on_top", "minimize_to_tray", "show_toast", "sounds"}


def test_import_leaves_per_machine_settings_alone(manager: settings_mod.SettingsManager, tmp_path: Path) -> None:
    _make_mine(manager)
    before = manager.settings.model_dump()
    friend = _write(
        tmp_path / "friend.yaml",
        {
            "logic": {"discount_percent": 20, "dev_mode": True, "price_delay": 4.0},
            "currency": {"currencies": ["chaos", "exalted"], "active_league": "Other", "autoupdate": True},
            "gui": {"show_toast": True, "start_with_windows": False, "guide_seen": False, "position": {"x": 0, "y": 0}},
            "keys": {"copyitem_key": "f1"},
        },
    )
    manager.update("logic", dev_mode=False)  # a file must never turn developer mode on

    manager.import_shared(friend)
    after = manager.settings

    assert (after.logic.discount_percent, after.currency.currencies, after.gui.show_toast, after.keys.copyitem_key) == (
        20,
        ["chaos", "exalted"],
        True,
        "f1",
    )
    assert after.logic.dev_mode is False
    assert after.logic.price_delay == before["logic"]["price_delay"]
    assert after.logic.combo_open_delay == before["logic"]["combo_open_delay"]
    dumped = after.model_dump()
    for name in ("leagues", "active_league", "league_chosen", "autoupdate", "separate_league_settings"):
        assert dumped["currency"][name] == before["currency"][name], name
    for name in ("position", "size", "start_with_windows", "start_minimized", "guide_seen"):
        assert dumped["gui"][name] == before["gui"][name], name


def test_exported_file_is_human_readable_yaml(manager: settings_mod.SettingsManager, tmp_path: Path) -> None:
    manager.update("logic", discount_percent=12)
    shared = tmp_path / "mine.yaml"
    manager.export_shared(shared)
    text = shared.read_text(encoding="utf-8")

    assert text.startswith("# PoEMarcut settings")
    assert "discount_percent: 12" in text
    assert "!!" not in text  # plain YAML, no Python tags
    assert text.index("logic:") < text.index("keys:")  # pricing first


def test_json_export_and_import(manager: settings_mod.SettingsManager, tmp_path: Path) -> None:
    manager.update("logic", discount_percent=12, price_endings="round")
    shared = tmp_path / "mine.json"
    manager.export_shared(shared)
    data = json.loads(shared.read_text(encoding="utf-8"))
    assert data["logic"]["price_endings"] == "round"

    manager.update("logic", discount_percent=10, price_endings="exact")
    manager.import_shared(shared)

    assert (manager.settings.logic.discount_percent, manager.settings.logic.price_endings) == (12, "round")


def test_a_full_settings_file_imports_only_the_shared_parts(manager: settings_mod.SettingsManager, tmp_path: Path) -> None:
    other = settings_mod.default_settings().model_dump()
    other["logic"]["discount_percent"] = 22
    other["currency"]["active_league"] = "Their league"
    other["gui"]["position"] = {"x": 3000, "y": 3000}
    full = _write(tmp_path / "settings.yaml", other)

    manager.import_shared(full)

    assert manager.settings.logic.discount_percent == 22
    assert manager.settings.currency.active_league == "Standard"
    assert manager.settings.gui.position == settings_mod.WindowPosition()


@pytest.mark.parametrize(
    ("content", "reason"),
    [
        ({"logic": {"discount_percent": 150}}, "discount_percent must be at most 99"),
        ({"logic": {"price_endings": "banana"}}, "price_endings"),
        ({"currency": {"currencies": ["nothing", "real"]}}, "at least one known merchant currency"),
        ({"keys": {"copyitem_key": "f3"}}, "F3 is set for two hotkeys"),
        ({"logic": {"discount_percent": 60}}, "above the largest cut"),
        ({"logic": "ten percent"}, "logic part"),
        ({"something": {"else": 1}}, "no PoEMarcut settings"),
        ("just some text", "isn't a settings file"),
        ("key: [unclosed", "isn't a settings file"),
    ],
)
def test_bad_files_are_refused_and_change_nothing(manager: settings_mod.SettingsManager, tmp_path: Path, content: object, reason: str) -> None:
    path = tmp_path / "bad.yaml"
    if isinstance(content, str):
        path.write_text(content, encoding="utf-8")
    else:
        _write(path, content)
    before = manager.settings.model_dump()
    on_disk = settings_mod.SETTINGS_FILE.read_text(encoding="utf-8")
    changed: list[str] = []
    manager.settings_changed.connect(lambda field, _v: changed.append(field))

    with pytest.raises(settings_mod.SharedSettingsError, match=reason):
        manager.import_shared(path)

    assert manager.settings.model_dump() == before
    assert settings_mod.SETTINGS_FILE.read_text(encoding="utf-8") == on_disk
    assert changed == []


def test_unreadable_files_are_refused(manager: settings_mod.SettingsManager, tmp_path: Path) -> None:
    binary = tmp_path / "picture.yaml"
    binary.write_bytes(b"\xff\xd8\xff\xe0\x00\x10JFIF\x00")

    with pytest.raises(settings_mod.SharedSettingsError, match="can't be read"):
        manager.import_shared(binary)
    with pytest.raises(settings_mod.SharedSettingsError, match="can't be read"):
        manager.import_shared(tmp_path / "missing.yaml")


def test_import_tells_the_pages_what_changed(manager: settings_mod.SettingsManager, tmp_path: Path) -> None:
    changed: list[str] = []
    manager.settings_changed.connect(lambda field, _v: changed.append(field))

    manager.import_shared(_write(tmp_path / "f.yaml", {"logic": {"discount_percent": 20}, "gui": {"sounds": True}}))

    assert changed == ["logic.discount_percent", "gui.sounds"]


# ----- the Window page's Settings file panel ------------------------------------------------------


def test_export_button_saves_a_file_and_says_so(window: MainWindow, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    target = tmp_path / "for-my-friend"  # no extension: .yaml is added
    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(lambda *_a, **_k: (str(target), "")))

    window.window_page.export_button.click()

    saved = target.with_suffix(".yaml")
    assert saved.exists()
    assert window.snackbar.message == "Settings saved to for-my-friend.yaml."
    assert window.snackbar.tone == "ok"


def test_import_button_applies_the_file_and_the_pages_follow(window: MainWindow, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    friend = _write(
        tmp_path / "friend.yaml",
        {
            "logic": {"discount_percent": 20, "switch_currency_above": 40, "max_actual_discount": 60, "price_floor": 4, "price_endings": "round"},
            "gui": {"always_on_top": True, "sounds": True},
            "keys": {"show_window_key": "f8"},
        },
    )
    monkeypatch.setattr(QFileDialog, "getOpenFileName", staticmethod(lambda *_a, **_k: (str(friend), "")))
    monkeypatch.setattr("poemarcut.ui.pages.general.sound.play", lambda _kind: True)

    window.window_page.import_button.click()

    pricing = window.pricing
    assert (pricing.discount.value(), pricing.switch_above.value(), pricing.max_cut.value()) == (20, 40, 60)
    assert pricing.floor_toggle.isChecked()
    assert pricing.floor_amount.value() == 4
    assert pricing.endings.value() == "round"
    assert window.window_page.on_top.isChecked()
    assert window.window_page.sounds.isChecked()
    assert window.hotkeys.fields["show_window_key"].text() == "F8"
    assert window.snackbar.message == "Settings imported from friend.yaml."


def test_import_button_refuses_a_bad_file(window: MainWindow, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    bad = _write(tmp_path / "bad.yaml", {"logic": {"discount_percent": 0}})
    monkeypatch.setattr(QFileDialog, "getOpenFileName", staticmethod(lambda *_a, **_k: (str(bad), "")))
    before = window.sm.settings.model_dump()

    window.window_page.import_button.click()

    assert window.sm.settings.model_dump() == before
    assert window.snackbar.tone == "warn"
    assert window.snackbar.message == "Couldn't import bad.yaml: discount_percent must be at least 1."
    assert window.pricing.discount.value() == 10


def test_cancelled_dialogs_do_nothing(window: MainWindow, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(lambda *_a, **_k: ("", "")))
    monkeypatch.setattr(QFileDialog, "getOpenFileName", staticmethod(lambda *_a, **_k: ("", "")))
    before = window.sm.settings.model_dump()

    window.window_page.export_button.click()
    window.window_page.import_button.click()

    assert window.sm.settings.model_dump() == before
    assert window.snackbar.isHidden()
