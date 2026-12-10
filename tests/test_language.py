"""Tests for the language setting: first-run default, the Appearance row, restarting into it, and a Spanish window."""

import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from PyQt6.QtCore import QLocale
from PyQt6.QtWidgets import QApplication
from yaml import SafeDumper, dump, safe_load

from poemarcut import currency, i18n, restart, settings, startup
from poemarcut.settings import system_language
from poemarcut.ui import appearance_page
from poemarcut.ui.controller import Controller
from poemarcut.ui.window import MainWindow

# `system_language` above is the real check, imported before conftest swaps settings.system_language for an
# English stub in every test (so a test's first-run settings file is English on any PC).
OVERVIEW = {
    "core": {"primary": "divine", "items": [{"id": "divine", "name": "Divine Orb"}, {"id": "chaos", "name": "Chaos Orb"}]},
    "items": [{"id": "exalted", "name": "Exalted Orb"}],
    "lines": [{"id": "divine", "primaryValue": 1}, {"id": "chaos", "primaryValue": 0.1947}, {"id": "exalted", "primaryValue": 0.001858}],
}


@pytest.fixture
def sm(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> settings.SettingsManager:
    monkeypatch.setenv("POEMARCUT_HOME", str(tmp_path))
    monkeypatch.setattr(settings, "SETTINGS_FILE", tmp_path / "settings.yaml")
    currency.store.clear()
    prices = currency.parse_overview("Standard", OVERVIEW, fetched_at=1e12)  # far future = fresh
    assert prices is not None
    currency.store._by_league["Standard"] = prices
    monkeypatch.setattr(currency.CurrencyStore, "_download", staticmethod(lambda _league: None))
    monkeypatch.setattr(currency, "icon_file", lambda *_a: None)
    return settings.SettingsManager()


def _window(sm: settings.SettingsManager) -> MainWindow:
    controller = Controller(sm)
    w = MainWindow(controller)
    controller.start(network=False, hotkeys=False)
    return w


def _close(w: MainWindow) -> None:
    w.toast.hide()
    if w.tray is not None:
        w.tray.hide()
    w.hide()
    w.deleteLater()


@pytest.fixture
def window(qapp: QApplication, sm: settings.SettingsManager) -> Iterator[MainWindow]:  # noqa: ARG001
    w = _window(sm)
    yield w
    _close(w)


# ----- the setting -----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("locale", "expected"),
    [
        (QLocale(QLocale.Language.Spanish, QLocale.Country.Mexico), "es"),
        (QLocale(QLocale.Language.Spanish, QLocale.Country.Argentina), "es"),
        (QLocale(QLocale.Language.Spanish, QLocale.Country.Spain), "es"),
        (QLocale(QLocale.Language.English, QLocale.Country.UnitedStates), "en"),
        (QLocale(QLocale.Language.Portuguese, QLocale.Country.Brazil), "en"),
        (QLocale.c(), "en"),
    ],
)
def test_system_language_is_spanish_only_for_spanish(locale: QLocale, expected: str) -> None:
    assert system_language(locale) == expected


def test_first_run_starts_in_the_system_language(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "settings.yaml"
    monkeypatch.setattr(settings, "SETTINGS_FILE", path)
    monkeypatch.setattr(settings, "system_language", lambda _locale=None: "es")
    assert settings.SettingsManager().settings.gui.language == "es"
    assert safe_load(path.read_text(encoding="utf-8"))["gui"]["language"] == "es"  # saved, so it sticks
    assert settings.SettingsManager().settings.gui.language == "es"


def test_existing_settings_without_a_language_stay_english(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Someone who used PoEMarcut before the language setting existed keeps English, even on a Spanish PC."""
    path = tmp_path / "settings.yaml"
    old = settings.default_settings().model_dump(mode="json")
    del old["gui"]["language"]
    path.write_text(dump(old, sort_keys=False, Dumper=SafeDumper), encoding="utf-8")
    monkeypatch.setattr(settings, "SETTINGS_FILE", path)
    monkeypatch.setattr(settings, "system_language", lambda _locale=None: "es")
    assert settings.SettingsManager().settings.gui.language == "en"


def test_unknown_language_in_the_file_falls_back(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "settings.yaml"
    data = settings.default_settings().model_dump(mode="json")
    data["gui"]["language"] = "fr"
    data["gui"]["theme"] = "light"
    path.write_text(dump(data, sort_keys=False, Dumper=SafeDumper), encoding="utf-8")
    monkeypatch.setattr(settings, "SETTINGS_FILE", path)
    loaded = settings.SettingsManager().settings
    assert loaded.gui.language == "en"
    assert loaded.gui.theme == "light"  # the rest of the section still loads


def test_language_is_not_shared_with_friends(tmp_path: Path) -> None:
    """The language is personal: an export leaves it out and an import ignores it."""
    assert "language" not in settings.SHARED_FIELDS["gui"]
    mine = settings.default_settings()
    mine.gui.language = "es"
    assert "language" not in settings.shared_settings(mine)["gui"]
    friend = tmp_path / "friend.yaml"
    friend.write_text(dump({settings.SHARED_MARKER: 1, "gui": {"language": "en", "sounds": True}}, Dumper=SafeDumper), encoding="utf-8")
    assert settings.read_shared(friend, mine) == {"gui": {"sounds": True}}


# ----- restarting ------------------------------------------------------------------------------


def test_restart_command_from_source(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delattr(sys, "frozen", raising=False)
    monkeypatch.setattr(sys, "executable", "/usr/bin/python3")
    program, args = restart.restart_command(["poemarcut_gui.py", startup.MINIMIZED_ARG, "--other"])
    assert program == "/usr/bin/python3"
    assert args == [str(restart.GUI_SCRIPT), "--other", restart.RESTARTED_ARG]
    assert restart.GUI_SCRIPT.name == "poemarcut_gui.py"
    assert restart.GUI_SCRIPT.is_file()


def test_restart_command_from_the_exe(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", r"C:\Games\poemarcut.exe")
    program, args = restart.restart_command([r"C:\Games\poemarcut.exe", restart.RESTARTED_ARG])
    assert program == r"C:\Games\poemarcut.exe"
    assert args == [restart.RESTARTED_ARG]  # not twice after a second restart


class FakeInstance:
    """Stands in for `SingleInstance`, logging calls into a shared list."""

    def __init__(self, log: list[str]) -> None:
        """Log into `log`."""
        self.log = log

    def release(self) -> None:
        self.log.append("release")

    def acquire(self, wait_ms: int = 0) -> bool:  # noqa: ARG002
        self.log.append("acquire")
        return True


def _fake_process(log: list[str], *, started: bool) -> type:
    class FakeProcess:
        """Stands in for `QProcess`: records what would be started instead of starting it."""

        def setProgram(self, program: str) -> None:  # noqa: N802
            log.append(f"program {program}")

        def setArguments(self, args: list[str]) -> None:  # noqa: N802
            log.append(f"args {' '.join(args)}")

        def setProcessEnvironment(self, _env: object) -> None:  # noqa: N802
            log.append("environment")

        def startDetached(self) -> tuple[bool, int]:  # noqa: N802
            log.append("startDetached")
            return started, 4242

        def errorString(self) -> str:  # noqa: N802
            return "nope"

    return FakeProcess


def test_start_new_copy_releases_the_lock_before_starting(monkeypatch: pytest.MonkeyPatch) -> None:
    log: list[str] = []
    monkeypatch.setattr(restart, "QProcess", _fake_process(log, started=True))
    monkeypatch.setattr(restart, "restart_command", lambda: ("python", ["gui.py", restart.RESTARTED_ARG]))
    monkeypatch.delattr(sys, "frozen", raising=False)
    assert restart.start_new_copy(FakeInstance(log)) is True
    assert log == ["release", "program python", f"args gui.py {restart.RESTARTED_ARG}", "startDetached"]


def test_start_new_copy_gives_the_exe_a_clean_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    log: list[str] = []
    monkeypatch.setattr(restart, "QProcess", _fake_process(log, started=True))
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", "poemarcut.exe")
    monkeypatch.setenv("_PYI_APPLICATION_HOME_DIR", "somewhere")
    assert restart.start_new_copy(FakeInstance(log)) is True
    assert "environment" in log
    env = restart._environment()
    assert env is not None
    assert not env.contains("_PYI_APPLICATION_HOME_DIR")


def test_start_new_copy_takes_the_lock_back_when_it_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    log: list[str] = []
    monkeypatch.setattr(restart, "QProcess", _fake_process(log, started=False))
    monkeypatch.delattr(sys, "frozen", raising=False)
    assert restart.start_new_copy(FakeInstance(log)) is False
    assert log[0] == "release"
    assert log[-2:] == ["startDetached", "acquire"]


def test_window_restart_stops_the_hotkeys_then_quits_without_summary(window: MainWindow, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[object] = []
    window.c.hotkeys_enabled = True
    monkeypatch.setattr(window.c, "set_hotkeys", lambda *, enabled: calls.append(("hotkeys", enabled)))
    monkeypatch.setattr(restart, "start_new_copy", lambda instance: calls.append(("start", instance)) or True)
    monkeypatch.setattr(window, "quit", lambda *, summary=True: calls.append(("quit", summary)))
    assert window.restart() is True
    assert calls == [("hotkeys", False), ("start", window.instance), ("quit", False)]


def test_window_restart_carries_on_when_the_new_copy_cant_start(window: MainWindow, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[object] = []
    window.c.hotkeys_enabled = True
    monkeypatch.setattr(window.c, "set_hotkeys", lambda *, enabled: calls.append(("hotkeys", enabled)))
    monkeypatch.setattr(restart, "start_new_copy", lambda _instance: False)
    monkeypatch.setattr(window, "quit", lambda *, summary=True: calls.append(("quit", summary)))
    assert window.restart() is False
    assert calls == [("hotkeys", False), ("hotkeys", True)]
    assert window.snackbar.message == "Couldn't restart. Close PoEMarcut and open it again."
    assert window.snackbar.tone == "warn"


def test_restarted_copy_waits_for_the_lock_and_shows_its_window() -> None:
    """The flag the new copy gets is what main() looks for to wait for the lock and skip the tray."""
    source = (Path(restart.__file__).resolve().parent.parent / "poemarcut_gui.py").read_text(encoding="utf-8")
    assert "restart.RESTARTED_ARG in args" in source
    assert "wait_ms=restart.LOCK_WAIT_MS if restarted else 0" in source
    assert "minimized = not restarted and" in source


# ----- the Appearance row ----------------------------------------------------------------------


def test_language_row_offers_a_restart_in_the_chosen_language(window: MainWindow) -> None:
    page = window.appearance
    row = page.rows["language"]
    assert page.language.value() == "en"
    assert page.restart_button.isHidden()
    assert row.hint.text() == "For the window, pop-ups and messages. Takes effect after a restart."
    page.language.changed.emit("es")  # what a click on "Español" sends
    assert window.sm.settings.gui.language == "es"
    assert not page.restart_button.isHidden()
    assert page.restart_button.text() == "Reiniciar ahora"
    assert row.hint.text() == "Reinicia PoEMarcut para cambiar el idioma."
    page.language.changed.emit("en")  # changed their mind: nothing to restart for
    assert page.restart_button.isHidden()
    assert row.hint.text() == "For the window, pop-ups and messages. Takes effect after a restart."


def test_language_names_are_in_their_own_language() -> None:
    assert appearance_page.LANGUAGES == (("en", "English"), ("es", "Español"))


def test_restart_button_restarts_the_window(window: MainWindow, monkeypatch: pytest.MonkeyPatch) -> None:
    clicked: list[bool] = []
    monkeypatch.setattr(restart, "start_new_copy", lambda _instance: clicked.append(True) or False)
    window.appearance.language.changed.emit("es")
    window.appearance.restart_button.click()
    assert clicked == [True]


# ----- the window in Spanish -------------------------------------------------------------------


def test_window_in_spanish(qapp: QApplication, sm: settings.SettingsManager) -> None:  # noqa: ARG001
    sm.update("gui", language="es")
    i18n.set_language("es")
    w = _window(sm)
    try:
        assert w.sidebar.labels() == ["Resumen", "Historial", "Precios", "Monedas", "Teclas", "General", "Apariencia", "Guía", "Acerca de"]
        assert w.overview.title.text() == "Resumen"
        assert w.appearance.rows["language"].label.text() == "Idioma"
        assert w.appearance.restart_button.isHidden()  # Spanish is already the language in use
        assert w.sidebar.status_text()[0] == "Teclas en pausa"
        about = w.about
        assert about.notice.text() == "This product isn't affiliated with or endorsed by Grinding Gear Games in any way."
        assert about.notice_translation.text() == "Este producto no está afiliado ni respaldado por Grinding Gear Games de ninguna forma."
        assert about.quotes[0].quote.text().startswith("“Macros must be invoked manually")  # quotes stay English
    finally:
        _close(w)


def test_english_window_has_no_notice_translation(window: MainWindow) -> None:
    assert window.sidebar.labels()[0] == "Overview"
    assert getattr(window.about, "notice_translation", None) is None
