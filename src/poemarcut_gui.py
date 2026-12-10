"""PoEMarcut desktop app: starts the window, the tray icon and the hotkeys."""

import contextlib
import logging
import sys
from logging.handlers import RotatingFileHandler

from PyQt6.QtWidgets import QApplication

from poemarcut import (
    __version__,
    i18n,
    paths,
    restart,
    settings,
    single_instance,
    startup,
)
from poemarcut.ui import theme
from poemarcut.ui.controller import Controller
from poemarcut.ui.window import MainWindow, app_icon

logger = logging.getLogger(__name__)

LOG_FILE_NAME = "poemarcut.log"


def _close_pyinstaller_splash() -> None:
    """Close the PyInstaller splash screen if this app is frozen (safe to call otherwise).

    Returns:
        None

    """
    try:
        import pyi_splash  # pyright: ignore[reportMissingModuleSource] # noqa: PLC0415
    except ModuleNotFoundError:
        return
    with contextlib.suppress(Exception):
        pyi_splash.close()


def setup_logging() -> None:
    """Log warnings to the console and info to a rotating file in the app folder.

    Returns:
        None

    """
    console = logging.StreamHandler()
    console.setLevel(logging.WARNING)
    handlers: list[logging.Handler] = [console]
    try:
        file_handler = RotatingFileHandler(
            paths.app_dir() / LOG_FILE_NAME, mode="a", maxBytes=5 * 1024 * 1024, backupCount=1, encoding="utf-8"
        )
        file_handler.setLevel(logging.INFO)
        handlers.append(file_handler)
    except OSError:
        console.setLevel(logging.INFO)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
        handlers=handlers,
        force=True,
    )


def _show_running_copy(instance: single_instance.SingleInstance) -> None:
    """Ask the copy that is already running to show its window (this copy then exits).

    Args:
        instance (single_instance.SingleInstance): The lock this copy failed to take.

    Returns:
        None

    """
    logger.info("PoEMarcut is already running; asking it to show its window")
    if not instance.notify_running():
        logger.warning("The running copy of PoEMarcut didn't answer; exiting anyway so the hotkeys don't run twice")
    _close_pyinstaller_splash()


def main(argv: list[str] | None = None) -> int:
    """Run the app, or show the copy that is already running.

    Args:
        argv (list[str] | None): Command-line arguments (defaults to sys.argv).

    Returns:
        int: Exit code.

    """
    args = sys.argv if argv is None else argv
    setup_logging()  # first, so what loading the settings reports reaches the log
    logger.info("Starting PoEMarcut %s", __version__)
    app = QApplication(args)
    app.setApplicationName("PoEMarcut")
    # One copy only: a second one would add a second keyboard hook, and every hotkey would act twice.
    # After "Restart now" the old copy may take a moment to let go of the lock, so a restarted copy waits.
    restarted = restart.RESTARTED_ARG in args
    instance = single_instance.SingleInstance()
    if not instance.acquire(wait_ms=restart.LOCK_WAIT_MS if restarted else 0):
        _show_running_copy(instance)
        return 0
    app.aboutToQuit.connect(instance.release)

    sm = settings.get_settings_manager()
    i18n.set_language(sm.settings.gui.language)  # before any widget is made: texts are translated as they're built
    app.setWindowIcon(app_icon())
    app.setQuitOnLastWindowClosed(False)  # the window may hide in the tray
    theme.load_fonts()
    app.setFont(theme.font(13))
    theme.apply(sm.settings.gui.theme, sm.settings.gui.accent)  # colours and the style sheet, before any widget is built
    controller = Controller(sm)
    window = MainWindow(controller, instance=instance)
    instance.show_requested.connect(window.bring_to_front)
    gui = sm.settings.gui
    if gui.start_with_windows != startup.is_enabled() and startup.is_supported():
        sm.update("gui", start_with_windows=startup.is_enabled())
    minimized = not restarted and (startup.MINIMIZED_ARG in args or gui.start_minimized)  # a restart comes back to the window
    if minimized and window.tray is not None:
        logger.info("Starting hidden in the tray")
    else:
        window.show()
    _close_pyinstaller_splash()
    controller.start()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
