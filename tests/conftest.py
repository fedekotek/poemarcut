"""Shared pytest fixtures for PoEMarcut tests."""

import os
import tempfile

# Keep settings, caches and icons out of the real per-user folder. This must run before any
# settings, cache or icon path is first worked out.
os.environ["POEMARCUT_HOME"] = tempfile.mkdtemp(prefix="poemarcut-tests-")

import sys
from collections.abc import Iterator

import pytest
from PyQt6.QtWidgets import QApplication


@pytest.fixture(autouse=True, scope="session")
def _shared_settings_manager() -> None:
    """Load the shared settings manager once, from the test folder, before the first test.

    It's made on first use; making it here keeps it the same for every test whichever test would
    touch it first (some point ``settings.SETTINGS_FILE`` at their own file for a while).

    Returns:
        None

    """
    from poemarcut import settings  # noqa: PLC0415

    # A first run picks Spanish on a Spanish system; tests expect English whatever the machine's locale.
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(settings, "system_language", lambda _locale=None: "en")
        settings.get_settings_manager()


@pytest.fixture(autouse=True)
def _english(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Run every test in English, and switch back to it afterwards.

    Tests assert the English texts; a test that switches to Spanish can't leak it into the next one. A
    settings file made by a test is a first run, which would pick Spanish on a Spanish PC, so the system
    language reads as English too (tests/test_language.py imports the real check to test it).

    Args:
        monkeypatch (pytest.MonkeyPatch): Patcher.

    Yields:
        None

    """
    from poemarcut import i18n, settings  # noqa: PLC0415

    monkeypatch.setattr(settings, "system_language", lambda _locale=None: i18n.ENGLISH)
    i18n.set_language(i18n.ENGLISH)
    yield
    i18n.set_language(i18n.ENGLISH)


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
