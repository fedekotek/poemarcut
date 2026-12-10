"""Tests for the Windows foreground-window authorization boundary."""

import ctypes
import platform

import pytest

from poemarcut import focus


def test_non_windows_always_authorized(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(platform, "system", lambda: "Linux")
    assert focus.is_poe_game_window() is True


def test_windows_allowed_executable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(platform, "system", lambda: "Windows")
    monkeypatch.setattr(focus, "_get_foreground_process_executable", lambda: "pathofexile_x64.exe")
    assert focus.is_poe_game_window() is True


def test_windows_allowed_executable_case_insensitive(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(platform, "system", lambda: "Windows")
    monkeypatch.setattr(focus, "_get_foreground_process_executable", lambda: "PathOfExile2Steam.EXE".lower())
    assert focus.is_poe_game_window() is True


def test_windows_unrelated_process_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(platform, "system", lambda: "Windows")
    monkeypatch.setattr(focus, "_get_foreground_process_executable", lambda: "notepad.exe")
    assert focus.is_poe_game_window() is False


def test_windows_launcher_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(platform, "system", lambda: "Windows")
    monkeypatch.setattr(focus, "_get_foreground_process_executable", lambda: "pathofexilelauncher.exe")
    assert focus.is_poe_game_window() is False


def test_windows_no_foreground_process_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(platform, "system", lambda: "Windows")
    monkeypatch.setattr(focus, "_get_foreground_process_executable", lambda: None)
    assert focus.is_poe_game_window() is False


def test_windows_lookup_error_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(platform, "system", lambda: "Windows")

    def _raise() -> str | None:
        raise OSError

    monkeypatch.setattr(focus, "_get_foreground_process_executable", _raise)
    assert focus.is_poe_game_window() is False


# ----- is the game running at all ---------------------------------------------------------------


def test_running_check_is_always_true_off_windows(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(platform, "system", lambda: "Linux")

    def _never() -> set[str]:
        raise AssertionError  # no process listing off Windows

    monkeypatch.setattr(focus, "_running_executables", _never)
    assert focus.is_poe_running() is True


def test_windows_game_running(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(platform, "system", lambda: "Windows")
    monkeypatch.setattr(focus, "_running_executables", lambda: {"explorer.exe", "pathofexile2_x64steam.exe"})
    assert focus.is_poe_running() is True


def test_windows_game_not_running(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(platform, "system", lambda: "Windows")
    monkeypatch.setattr(focus, "_running_executables", lambda: {"explorer.exe", "pathofexilelauncher.exe"})
    assert focus.is_poe_running() is False


def test_windows_process_list_error_counts_as_running(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(platform, "system", lambda: "Windows")

    def _raise() -> set[str]:
        raise OSError

    monkeypatch.setattr(focus, "_running_executables", _raise)
    assert focus.is_poe_running() is True  # only a status label depends on it: don't claim the game is closed


@pytest.mark.skipif(platform.system() != "Windows", reason="Win32 type sizes (DWORD, WCHAR) differ elsewhere")
def test_process_entry_matches_the_win32_layout() -> None:
    expected = 568 if ctypes.sizeof(ctypes.c_void_p) == 8 else 556  # sizeof(PROCESSENTRY32W)
    assert ctypes.sizeof(focus.PROCESSENTRY32W) == expected
