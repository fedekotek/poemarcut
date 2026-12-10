"""Tests for loading, migrating and saving settings.yaml."""

import logging
from pathlib import Path

import pytest
from yaml import SafeDumper, SafeLoader, dump, load

from poemarcut import settings as settings_mod


@pytest.fixture
def settings_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "settings.yaml"
    monkeypatch.setattr(settings_mod, "SETTINGS_FILE", path)
    return path


def _write(path: Path, data: object) -> None:
    path.write_text(dump(data, sort_keys=False, Dumper=SafeDumper), encoding="utf-8")


def _read(path: Path) -> dict:
    with path.open(encoding="utf-8") as f:
        return load(f, Loader=SafeLoader)


def test_missing_settings_creates_defaults(settings_file: Path) -> None:
    s = settings_mod.SettingsManager().settings

    assert settings_file.exists()
    assert s.logic.discount_percent == 10
    assert s.logic.price_endings == "exact"
    assert s.currency.currencies == ["divine", "chaos", "exalted"]
    assert s.gui.show_toast is True
    assert s.gui.minimize_to_tray is False


def test_malformed_fields_are_ignored(settings_file: Path, caplog: pytest.LogCaptureFixture) -> None:
    settings_file.write_text(
        """
logic:
  discount_percent: not_a_number
  price_endings: banana
  max_actual_discount: 40
keys:
  copyitem_key: f9
  unknown_key: foo
currency:
  currencies: [divine, notacurrency, chaos, chaos]
""",
        encoding="utf-8",
    )
    with caplog.at_level(logging.WARNING):
        s = settings_mod.SettingsManager().settings

    assert s.logic.discount_percent == 10  # invalid value keeps the default
    assert s.logic.price_endings == "exact"
    assert s.logic.max_actual_discount == 40  # valid neighbours still load
    assert s.keys.copyitem_key == "f9"
    assert s.currency.currencies == ["divine", "chaos"]  # unknown and duplicate ids dropped


def test_non_mapping_yaml_is_replaced_with_defaults(settings_file: Path) -> None:
    settings_file.write_text("[]\n", encoding="utf-8")

    settings_mod.SettingsManager()

    persisted = _read(settings_file)
    assert isinstance(persisted, dict)
    assert {"keys", "logic", "currency", "gui"} <= set(persisted)


def test_old_poe1_and_poe2_settings_are_migrated(settings_file: Path) -> None:
    _write(
        settings_file,
        {
            "logic": {"discount_percent": 15},
            "currency": {
                "active_game": 2,
                "active_league": "Runes of Aldur",
                "poe1leagues": ["Mirage"],
                "poe2leagues": ["Standard", "Runes of Aldur"],
                "poe1currencies": {"divine": 1, "chaos": 100},
                "poe2currencies": {"divine": 1, "chaos": 30, "exalted": 240, "annul": 10},
                "assume_highest_currency": True,
            },
        },
    )

    s = settings_mod.SettingsManager().settings

    assert s.logic.discount_percent == 15
    assert s.currency.active_league == "Runes of Aldur"
    assert set(s.currency.leagues) == {"Standard", "Runes of Aldur"}
    assert s.currency.currencies == ["divine", "chaos", "exalted", "annul"]
    saved = _read(settings_file)["currency"]
    assert not any(key.startswith(("poe1", "poe2", "active_game")) for key in saved)


def test_active_league_is_always_listed(settings_file: Path) -> None:
    _write(settings_file, {"currency": {"leagues": [], "active_league": "Runes of Aldur"}})

    s = settings_mod.SettingsManager().settings

    assert s.currency.active_league in s.currency.leagues


def test_update_saves_and_reports_each_changed_field(settings_file: Path) -> None:
    mgr = settings_mod.SettingsManager()
    seen: list[tuple[str, object]] = []
    mgr.settings_changed.connect(lambda name, value: seen.append((name, value)))

    mgr.update("logic", discount_percent=20, price_endings="charm")
    mgr.update("logic", discount_percent=20)  # no change, no signal

    assert seen == [("logic.discount_percent", 20), ("logic.price_endings", "charm")]
    assert _read(settings_file)["logic"]["price_endings"] == "charm"


def test_update_rejects_invalid_values(settings_file: Path) -> None:
    mgr = settings_mod.SettingsManager()

    with pytest.raises(ValueError, match="price_endings"):
        mgr.update("logic", price_endings="banana")
    with pytest.raises(ValueError, match="currencies"):
        mgr.update("currency", currencies=[])

    assert mgr.settings.logic.price_endings == "exact"
    assert _read(settings_file)["logic"]["price_endings"] == "exact"


def test_price_floor_loads_from_old_and_new_files(settings_file: Path) -> None:
    _write(settings_file, {"logic": {"discount_percent": 15, "minimum_discount": 3}})  # written before the floor existed
    s = settings_mod.SettingsManager().settings
    assert (s.logic.price_floor, s.logic.price_floor_currency) == (None, "exalted")

    _write(settings_file, {"logic": {"price_floor": 5, "price_floor_currency": "chaos"}})
    s = settings_mod.SettingsManager().settings
    assert (s.logic.price_floor, s.logic.price_floor_currency) == (5, "chaos")

    _write(settings_file, {"logic": {"price_floor": 0}})  # invalid: keeps the default (off)
    assert settings_mod.SettingsManager().settings.logic.price_floor is None
