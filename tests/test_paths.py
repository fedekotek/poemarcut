"""Tests for where settings and caches are stored."""

from pathlib import Path

import pytest

from poemarcut import paths


def test_home_override_is_used(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("POEMARCUT_HOME", str(tmp_path / "home"))

    assert paths.app_dir() == tmp_path / "home"
    assert paths.cache_dir() == tmp_path / "home" / "cache"
    assert paths.cache_dir().is_dir()


def test_old_settings_file_is_copied_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app = tmp_path / "appdata"
    old = tmp_path / "old"
    old.mkdir()
    (old / "settings.yaml").write_text("logic: {discount_percent: 15}\n", encoding="utf-8")
    monkeypatch.delenv("POEMARCUT_HOME", raising=False)
    monkeypatch.setattr(paths, "app_dir", lambda: app)
    app.mkdir()
    monkeypatch.chdir(old)

    target = paths.settings_file()
    assert target == app / "settings.yaml"
    assert target.read_text(encoding="utf-8") == "logic: {discount_percent: 15}\n"

    target.write_text("logic: {discount_percent: 20}\n", encoding="utf-8")
    paths.settings_file()
    assert target.read_text(encoding="utf-8") == "logic: {discount_percent: 20}\n"  # never overwritten
    assert (old / "settings.yaml").exists()  # the original stays


def test_override_never_picks_up_stray_settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "settings.yaml").write_text("logic: {}\n", encoding="utf-8")
    monkeypatch.setenv("POEMARCUT_HOME", str(tmp_path / "home"))
    monkeypatch.chdir(tmp_path)

    assert not paths.settings_file().exists()
