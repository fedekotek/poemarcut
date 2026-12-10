"""Tests for separate settings per league: the Pricing settings and currency list are kept for each league."""

from pathlib import Path

import pytest
from yaml import SafeDumper, dump

from poemarcut import settings as settings_mod
from poemarcut.ui.window import MainWindow
from tests.test_ui import sm, window  # noqa: F401  (fixtures)


@pytest.fixture
def manager(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> settings_mod.SettingsManager:
    monkeypatch.setattr(settings_mod, "SETTINGS_FILE", tmp_path / "settings.yaml")
    m = settings_mod.SettingsManager()
    m.update("currency", leagues=["Dawn", "Standard"], active_league="Dawn")
    return m


def _pricing(m: settings_mod.SettingsManager) -> tuple[int, str, list[str]]:
    s = m.settings
    return s.logic.discount_percent, s.logic.price_endings, list(s.currency.currencies)


def _switch(m: settings_mod.SettingsManager, league: str) -> None:
    m.update("currency", active_league=league)


def test_off_by_default_and_switching_league_keeps_everything(manager: settings_mod.SettingsManager) -> None:
    applied: list[tuple[str, bool]] = []
    manager.league_profile_applied.connect(lambda lg, loaded: applied.append((lg, loaded)))
    assert manager.settings.currency.separate_league_settings is False
    manager.update("logic", discount_percent=20)
    manager.update("currency", currencies=["chaos", "exalted"])

    _switch(manager, "Standard")
    manager.update("logic", discount_percent=30)
    _switch(manager, "Dawn")

    assert _pricing(manager) == (30, "exact", ["chaos", "exalted"])
    assert manager.settings.currency.league_profiles == {}
    assert applied == []


def test_two_leagues_swap_pricing_and_currencies_both_ways(manager: settings_mod.SettingsManager) -> None:
    applied: list[tuple[str, bool]] = []
    manager.league_profile_applied.connect(lambda lg, loaded: applied.append((lg, loaded)))
    manager.update("currency", separate_league_settings=True)
    manager.update("logic", discount_percent=10, price_endings="charm")
    manager.update("currency", currencies=["divine", "chaos"])

    _switch(manager, "Standard")  # no saved settings yet: keeps the current ones
    assert _pricing(manager) == (10, "charm", ["divine", "chaos"])
    manager.update("logic", discount_percent=25, price_endings="round", max_actual_discount=60)
    manager.update("currency", currencies=["chaos", "exalted"])

    _switch(manager, "Dawn")
    assert _pricing(manager) == (10, "charm", ["divine", "chaos"])
    assert manager.settings.logic.max_actual_discount == 50

    _switch(manager, "Standard")
    assert _pricing(manager) == (25, "round", ["chaos", "exalted"])
    assert manager.settings.logic.max_actual_discount == 60
    assert applied == [("Standard", False), ("Dawn", True), ("Standard", True)]


def test_only_pricing_settings_are_per_league(manager: settings_mod.SettingsManager) -> None:
    manager.update("currency", separate_league_settings=True)
    _switch(manager, "Standard")
    manager.update("logic", enter_after_calcprice=False, price_delay=1.0, discount_percent=20)
    manager.update("keys", copyitem_key="f9")

    _switch(manager, "Dawn")

    s = manager.settings
    assert s.logic.discount_percent == 10  # Dawn's own
    assert (s.logic.enter_after_calcprice, s.logic.price_delay, s.logic.dev_mode) == (False, 1.0, False)
    assert s.keys.copyitem_key == "f9"


def test_switching_tells_the_pages_what_changed(manager: settings_mod.SettingsManager) -> None:
    manager.update("currency", separate_league_settings=True)
    _switch(manager, "Standard")
    manager.update("logic", discount_percent=20)
    changed: list[str] = []
    manager.settings_changed.connect(lambda field, _v: changed.append(field))

    _switch(manager, "Dawn")

    assert "logic.discount_percent" in changed
    assert "currency.active_league" in changed
    assert changed.index("logic.discount_percent") < changed.index("currency.active_league")  # prices reload after


def test_turning_it_on_saves_the_current_league_and_off_forgets(manager: settings_mod.SettingsManager) -> None:
    manager.update("logic", discount_percent=15)
    manager.update("currency", separate_league_settings=True)

    profiles = manager.settings.currency.league_profiles
    assert set(profiles) == {"Dawn"}
    assert profiles["Dawn"].pricing.discount_percent == 15

    _switch(manager, "Standard")
    manager.update("logic", discount_percent=30)
    manager.update("currency", separate_league_settings=False)
    assert manager.settings.currency.league_profiles == {}
    assert manager.settings.logic.discount_percent == 30  # the current league's settings stay for every league

    _switch(manager, "Dawn")
    assert manager.settings.logic.discount_percent == 30


def test_profiles_survive_a_restart(manager: settings_mod.SettingsManager) -> None:
    manager.update("currency", separate_league_settings=True)
    _switch(manager, "Standard")
    manager.update("logic", discount_percent=20)
    manager.update("currency", currencies=["chaos", "exalted"])
    _switch(manager, "Dawn")

    again = settings_mod.SettingsManager()  # reads the same file
    assert again.settings.currency.league_profiles["Standard"].pricing.discount_percent == 20
    again.update("currency", active_league="Standard")

    assert _pricing(again) == (20, "exact", ["chaos", "exalted"])


def test_old_settings_files_still_load(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "settings.yaml"
    monkeypatch.setattr(settings_mod, "SETTINGS_FILE", path)
    old = {
        "keys": {"copyitem_key": "f1", "rightclick_key": "f2", "calcprice_key": "f3", "enter_key": "f4", "stop_key": "f6"},
        "logic": {"discount_percent": 12, "enter_after_calcprice": True},
        "currency": {"active_league": "Dawn", "leagues": ["Dawn"], "currencies": ["divine", "chaos"]},
        "gui": {"show_toast": True},
    }
    path.write_text(dump(old, sort_keys=False, Dumper=SafeDumper), encoding="utf-8")

    s = settings_mod.SettingsManager().settings

    assert s.logic.discount_percent == 12
    assert s.currency.separate_league_settings is False
    assert s.currency.league_profiles == {}
    assert s.keys.show_window_key == ""


def test_broken_profiles_are_dropped_without_losing_the_rest(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "settings.yaml"
    monkeypatch.setattr(settings_mod, "SETTINGS_FILE", path)
    path.write_text(
        dump(
            {
                "currency": {
                    "active_league": "Dawn",
                    "currencies": ["chaos"],
                    "separate_league_settings": True,
                    "league_profiles": {"Standard": {"pricing": {"discount_percent": 500}, "currencies": ["chaos"]}},
                },
            },
            Dumper=SafeDumper,
        ),
        encoding="utf-8",
    )

    cur = settings_mod.SettingsManager().settings.currency

    assert (cur.active_league, cur.currencies, cur.separate_league_settings) == ("Dawn", ["chaos"], True)
    assert cur.league_profiles == {}


# ----- the Currencies page ---------------------------------------------------------------------------


def test_switch_on_the_currencies_page_and_the_pages_follow_a_league_change(window: MainWindow, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    monkeypatch.setattr(window.c, "refresh_prices", lambda **_k: None)  # no downloads
    page = window.currencies
    sm_ = window.sm
    assert page.per_league_row.label.text() == "Separate settings for each league"
    assert not page.per_league.isChecked()

    page.per_league.click()
    assert sm_.settings.currency.separate_league_settings is True

    window.c.choose_league("Dawn")  # new league: keeps the current settings
    assert window.snackbar.message == "Dawn starts with your current pricing and currencies."
    window.pricing.discount.setValue(20)
    sm_.update("currency", currencies=["chaos", "exalted"])

    window.c.choose_league("Standard")

    assert window.pricing.discount.value() == 10
    assert window.c.ladder() == ["divine", "chaos", "exalted"]
    assert window.snackbar.message == "Using your Standard pricing and currencies."

    window.c.choose_league("Dawn")

    assert window.pricing.discount.value() == 20
    assert window.c.ladder() == ["chaos", "exalted"]
