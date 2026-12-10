"""Tests for the optional sound cues (no sound is played: the player is replaced)."""

import wave
from pathlib import Path

import pytest

from poemarcut import settings, sound
from poemarcut.keyboard import HotkeyEvent
from poemarcut.ui.window import MainWindow
from tests.test_ui import sm, window  # noqa: F401  (fixtures)


@pytest.fixture
def played(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    paths: list[str] = []
    monkeypatch.setattr(sound, "_player", lambda: paths.append)
    return paths


def test_sounds_are_off_by_default() -> None:
    assert settings.GuiSettings().sounds is False


@pytest.mark.parametrize(("kind", "name"), [("copied", "tick.wav"), ("repriced", "tock.wav"), ("warning", "alert.wav"), ("error", "alert.wav")])
def test_each_event_kind_has_a_short_soft_wav(kind: str, name: str) -> None:
    path = sound.sound_file(kind)
    assert path is not None
    assert path.name == name
    with wave.open(str(path)) as f:
        assert (f.getnchannels(), f.getsampwidth(), f.getframerate()) == (1, 2, 44100)
        assert f.getnframes() / f.getframerate() < 0.5  # seconds
    assert path.stat().st_size < 32 * 1024


def test_unknown_kind_plays_nothing(played: list[str]) -> None:
    assert sound.sound_file("nonsense") is None
    assert sound.play("nonsense") is False
    assert played == []


def test_play_hands_the_file_to_the_player(played: list[str]) -> None:
    assert sound.play("repriced") is True
    assert [Path(p).name for p in played] == ["tock.wav"]


def test_play_is_a_no_op_off_windows(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sound, "IS_WINDOWS", False)
    assert sound._player() is None
    assert sound.play("copied") is False


def test_play_never_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(_path: str) -> None:
        msg = "no sound device"
        raise RuntimeError(msg)

    monkeypatch.setattr(sound, "_player", lambda: broken)
    assert sound.play("error") is False

    def no_backend() -> None:
        msg = "no winsound"
        raise ImportError(msg)

    monkeypatch.setattr(sound, "_player", no_backend)
    assert sound.play("warning") is False


def test_window_plays_nothing_while_sounds_are_off(window: MainWindow, played: list[str]) -> None:  # noqa: F811
    window.c._on_event(HotkeyEvent("copied", "", "Hate Corona", 1, "chaos"))
    window.c._on_event(HotkeyEvent("warning", "Open the price dialog first."))
    assert played == []


def test_window_plays_a_sound_per_event_even_without_pop_ups(window: MainWindow, played: list[str]) -> None:  # noqa: F811
    window.sm.update("gui", sounds=True, show_toast=False)
    c = window.c
    c._on_event(HotkeyEvent("copied", "", "Hate Corona", 1, "chaos"))
    c._on_event(HotkeyEvent("repriced", "", "Hate Corona", 1, "chaos", 94, "exalted", 10.3))
    c._on_event(HotkeyEvent("warning", "Open the price dialog first."))
    c._on_event(HotkeyEvent("error", "Something went wrong."))
    assert [Path(p).name for p in played] == ["tick.wav", "tock.wav", "alert.wav", "alert.wav"]


def test_window_page_sounds_switch_saves_and_plays_a_preview(window: MainWindow, played: list[str]) -> None:  # noqa: F811
    page = window.window_page
    assert not page.sounds.isChecked()
    assert "low tone" in page.rows["sounds"].hint.text()

    page.sounds.click()
    assert window.sm.settings.gui.sounds is True
    assert [Path(p).name for p in played] == ["tick.wav"]

    page.sounds.click()
    assert window.sm.settings.gui.sounds is False
    assert len(played) == 1  # no sound when turning it off
