"""Tests for safe saving: atomic writes, backing up a bad settings file, and loading settings lazily."""

import json
import logging
import os
import pathlib
import subprocess
import sys
from pathlib import Path

import pytest
from yaml import SafeLoader, load

import poemarcut_gui
from poemarcut import history, paths
from poemarcut import settings as settings_mod

# ----- paths.write_text_atomic --------------------------------------------------------------------


def _leftovers(folder: Path) -> list[str]:
    return sorted(p.name for p in folder.iterdir() if p.name.endswith(".tmp"))


def test_atomic_write_creates_and_replaces(tmp_path: Path) -> None:
    target = tmp_path / "file.txt"

    paths.write_text_atomic(target, "one\n")
    assert target.read_text(encoding="utf-8") == "one\n"
    paths.write_text_atomic(target, "two ✓\n")

    assert target.read_text(encoding="utf-8") == "two ✓\n"
    assert _leftovers(tmp_path) == []


def test_failed_write_keeps_the_old_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    target = tmp_path / "file.txt"
    target.write_text("old\n", encoding="utf-8")

    def broken_fsync(_fd: int) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(paths.os, "fsync", broken_fsync)
    with pytest.raises(OSError, match="No space"):
        paths.write_text_atomic(target, "new\n")

    assert target.read_text(encoding="utf-8") == "old\n"  # not truncated
    assert _leftovers(tmp_path) == []


def test_locked_target_falls_back_to_writing_in_place(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    target = tmp_path / "file.txt"
    target.write_text("old\n", encoding="utf-8")

    def locked(_self: Path, _target: Path) -> None:
        raise PermissionError(13, "Access is denied")  # e.g. an antivirus scanning the file

    monkeypatch.setattr(pathlib.Path, "replace", locked)
    with caplog.at_level(logging.WARNING):
        paths.write_text_atomic(target, "new\n")

    assert target.read_text(encoding="utf-8") == "new\n"
    assert _leftovers(tmp_path) == []
    assert "in place" in caplog.text


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX permissions")
def test_atomic_write_keeps_the_file_permissions(tmp_path: Path) -> None:
    target = tmp_path / "file.txt"
    target.write_text("old\n", encoding="utf-8")
    target.chmod(0o640)

    paths.write_text_atomic(target, "new\n")

    assert target.stat().st_mode & 0o777 == 0o640


# ----- settings, history and export use it ---------------------------------------------------------


@pytest.fixture
def settings_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "settings.yaml"
    monkeypatch.setattr(settings_mod, "SETTINGS_FILE", path)
    return path


def test_settings_save_that_fails_keeps_the_old_file(settings_file: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    sm = settings_mod.SettingsManager()
    sm.update("logic", discount_percent=15)
    saved = settings_file.read_text(encoding="utf-8")

    def broken_fsync(_fd: int) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(paths.os, "fsync", broken_fsync)
    sm.update("logic", discount_percent=20)  # logged, not raised

    assert sm.settings.logic.discount_percent == 20
    assert settings_file.read_text(encoding="utf-8") == saved
    assert load(saved, Loader=SafeLoader)["logic"]["discount_percent"] == 15
    assert _leftovers(settings_file.parent) == []


def test_history_compaction_that_fails_keeps_the_old_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "history.jsonl"
    h = history.History(path)
    for i in range(3):
        h.add(history.Entry(at=1.7e9 + i, item_name=f"item {i}", old_price=10, old_currency="chaos", new_price=9, new_currency="chaos", cut_percent=10.0))
    before = path.read_text(encoding="utf-8")

    def broken_fsync(_fd: int) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(paths.os, "fsync", broken_fsync)
    h.entries = h.entries[-1:]
    h._rewrite()  # logged, not raised

    assert path.read_text(encoding="utf-8") == before
    monkeypatch.undo()
    h._rewrite()
    assert [json.loads(line)["item_name"] for line in path.read_text(encoding="utf-8").splitlines()] == ["item 2"]


@pytest.mark.usefixtures("settings_file")
def test_export_writes_atomically(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    written: list[Path] = []
    real = paths.write_text_atomic

    def spy(path: Path, text: str, encoding: str = "utf-8") -> None:
        written.append(path)
        real(path, text, encoding)

    sm = settings_mod.SettingsManager()
    monkeypatch.setattr(paths, "write_text_atomic", spy)
    out = tmp_path / "share.json"
    sm.export_shared(out)

    assert written == [out]
    assert json.loads(out.read_text(encoding="utf-8"))[settings_mod.SHARED_MARKER] == settings_mod.SHARED_VERSION


# ----- a settings file that can't be used is backed up first ---------------------------------------


def _backups(settings_file: Path) -> list[Path]:
    return sorted(settings_file.parent.glob(settings_file.name + ".bad-*"))


@pytest.mark.parametrize(
    ("content", "reason"),
    [
        (b"logic: [discount_percent: 15\n", "isn't valid YAML"),
        (b"[]\n", "did not contain a mapping"),
        (b"just some words\n", "did not contain a mapping"),
        (b"logic:\n  discount_percent: 15\n\xff\xfe\n", "isn't UTF-8"),
    ],
)
def test_bad_settings_file_is_backed_up_before_defaults(
    settings_file: Path, caplog: pytest.LogCaptureFixture, content: bytes, reason: str
) -> None:
    settings_file.write_bytes(content)

    with caplog.at_level(logging.WARNING):
        s = settings_mod.SettingsManager().settings

    assert s.logic.discount_percent == 10  # defaults
    backups = _backups(settings_file)
    assert len(backups) == 1
    assert backups[0].read_bytes() == content  # the user's file, untouched
    assert backups[0].name.startswith("settings.yaml.bad-")
    assert isinstance(load(settings_file.read_text(encoding="utf-8"), Loader=SafeLoader), dict)  # replaced by defaults
    assert reason in caplog.text
    assert backups[0].name in caplog.text


def test_two_bad_files_in_a_row_keep_both_backups(settings_file: Path) -> None:
    settings_file.write_text("[1]\n", encoding="utf-8")
    settings_mod.SettingsManager()
    settings_file.write_text("[2]\n", encoding="utf-8")
    settings_mod.SettingsManager()

    assert sorted(p.read_text(encoding="utf-8") for p in _backups(settings_file)) == ["[1]\n", "[2]\n"]


def test_bad_file_that_cant_be_backed_up_is_left_alone(settings_file: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    settings_file.write_text("[mine]\n", encoding="utf-8")

    def no_copy(*_args: object, **_kwargs: object) -> None:
        raise OSError(13, "Access is denied")

    monkeypatch.setattr(settings_mod.shutil, "copy2", no_copy)
    s = settings_mod.SettingsManager().settings

    assert s.logic.discount_percent == 10
    assert settings_file.read_text(encoding="utf-8") == "[mine]\n"  # not saved over at start
    assert _backups(settings_file) == []


@pytest.mark.parametrize("content", ["", "\n  \n"])
def test_empty_settings_file_is_replaced_without_backup(settings_file: Path, content: str) -> None:
    settings_file.write_text(content, encoding="utf-8")

    settings_mod.SettingsManager()

    assert _backups(settings_file) == []
    assert isinstance(load(settings_file.read_text(encoding="utf-8"), Loader=SafeLoader), dict)


def test_good_settings_file_is_not_backed_up(settings_file: Path) -> None:
    settings_file.write_text("logic:\n  discount_percent: 15\n", encoding="utf-8")

    assert settings_mod.SettingsManager().settings.logic.discount_percent == 15
    assert _backups(settings_file) == []


# ----- the settings file and the shared manager are made on first use ------------------------------


def test_manager_and_path_are_made_on_first_use(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    target = tmp_path / "lazy.yaml"
    monkeypatch.delattr(settings_mod, "settings_manager")
    monkeypatch.delattr(settings_mod, "SETTINGS_FILE")
    monkeypatch.setattr(settings_mod.paths, "settings_file", lambda: target)
    assert "settings_manager" not in vars(settings_mod)
    assert not target.exists()

    manager = settings_mod.settings_manager

    assert isinstance(manager, settings_mod.SettingsManager)
    assert settings_mod.get_settings_manager() is manager  # one shared instance
    assert target == settings_mod.SETTINGS_FILE
    assert target.exists()  # created with defaults on first load


def test_patched_manager_is_what_get_settings_manager_returns(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = object()
    monkeypatch.setattr(settings_mod, "settings_manager", fake)

    assert settings_mod.get_settings_manager() is fake


def test_unknown_module_attribute_still_raises() -> None:
    with pytest.raises(AttributeError):
        _ = settings_mod.no_such_setting


def test_importing_the_app_loads_no_settings(tmp_path: Path) -> None:
    code = (
        "import sys, poemarcut_gui, poemarcut.settings as s; "
        "assert 'settings_manager' not in vars(s) and 'SETTINGS_FILE' not in vars(s), sorted(vars(s)); "
        "import pathlib; assert not (pathlib.Path(sys.argv[1]) / 'settings.yaml').exists()"
    )
    parts = [str(Path(poemarcut_gui.__file__).parent), *os.environ.get("PYTHONPATH", "").split(os.pathsep)]
    env = {**os.environ, "POEMARCUT_HOME": str(tmp_path), "PYTHONPATH": os.pathsep.join(p for p in parts if p)}
    result = subprocess.run([sys.executable, "-c", code, str(tmp_path)], capture_output=True, text=True, env=env, timeout=120, check=False)  # noqa: S603

    assert result.returncode == 0, result.stderr
