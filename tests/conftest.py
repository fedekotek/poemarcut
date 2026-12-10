"""Shared pytest fixtures for PoEMarcut tests."""

import os
import tempfile

# Keep settings, caches and icons out of the real per-user folder. This must run before
# `poemarcut.settings` is imported, because it picks the settings file at import time.
os.environ["POEMARCUT_HOME"] = tempfile.mkdtemp(prefix="poemarcut-tests-")

import sys

import pytest
from PyQt6.QtWidgets import QApplication


@pytest.fixture(autouse=True)
def _game_running(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    """Pretend Path of Exile 2 is running, so the sidebar doesn't say "Waiting for PoE2" on a Windows test machine.

    tests/test_focus.py tests the real check, so it's left alone there.

    Args:
        request (pytest.FixtureRequest): The running test.
        monkeypatch (pytest.MonkeyPatch): Patcher.

    Returns:
        None

    """
    if request.module.__name__.endswith("test_focus"):
        return
    from poemarcut import focus  # noqa: PLC0415

    monkeypatch.setattr(focus, "is_poe_running", lambda: True)


@pytest.fixture(autouse=True)
def _reset_reprice_guard() -> None:
    """Forget the last reprice before each test, so the double-press guard can't ignore a test's first F3.

    Returns:
        None

    """
    keyboard = sys.modules.get("poemarcut.keyboard")  # nothing to reset until a test imports it
    if keyboard is not None:
        keyboard.reset_repeat_guard()


@pytest.fixture(scope="session")
def qapp() -> QApplication:
    """Provide a single `QApplication` instance for tests that construct Qt widgets.

    PyQt6 aborts the process if a widget is constructed before a `QApplication`
    exists, so any test that instantiates the main window or other widgets must
    depend on this fixture.

    Returns:
        QApplication: The shared application instance for the test session.

    """
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app
