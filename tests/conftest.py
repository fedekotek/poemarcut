"""Shared pytest fixtures for PoEMarcut tests."""

import os
import tempfile

# Keep settings, caches and icons out of the real per-user folder. This must run before
# `poemarcut.settings` is imported, because it picks the settings file at import time.
os.environ["POEMARCUT_HOME"] = tempfile.mkdtemp(prefix="poemarcut-tests-")

import pytest
from PyQt6.QtWidgets import QApplication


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
