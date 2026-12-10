"""Restart PoEMarcut: start a new copy, then let this one quit (to switch the language).

Only one copy may run (see `single_instance`), so the lock is released before the new copy starts; the
new copy gets `RESTARTED_ARG`, which makes it wait a moment for the lock in case this one still holds
it, and show its window even when it would normally start in the tray. The caller turns the hotkeys
off first, so there is never a moment with two keyboard hooks.
"""

import logging
import os
import sys
from pathlib import Path

from PyQt6.QtCore import QProcess, QProcessEnvironment

from poemarcut import startup, update
from poemarcut.single_instance import SingleInstance

logger = logging.getLogger(__name__)

RESTARTED_ARG = "--restarted"
LOCK_WAIT_MS = 10_000  # how long a restarted copy waits for the old one to let go of the lock
GUI_SCRIPT = Path(__file__).resolve().parent.parent / "poemarcut_gui.py"  # the entry point, when running from source


def is_frozen() -> bool:
    """Whether this is the PyInstaller build (poemarcut.exe) rather than Python running the source.

    Returns:
        bool: True in the exe.

    """
    return bool(getattr(sys, "frozen", False))


def restart_command(argv: list[str] | None = None) -> tuple[str, list[str]]:
    """Return the program and arguments that start a new copy of this app.

    Args:
        argv (list[str] | None): This copy's command line (defaults to sys.argv).

    Returns:
        tuple[str, list[str]]: The exe and its arguments when frozen, else Python and the GUI script; the
        arguments keep this copy's own, minus `--minimized` (the user is looking at the window), plus
        `RESTARTED_ARG`.

    """
    given = sys.argv if argv is None else argv
    args = [arg for arg in given[1:] if arg not in {startup.MINIMIZED_ARG, RESTARTED_ARG}]
    args.append(RESTARTED_ARG)
    if is_frozen():
        return sys.executable, args
    return sys.executable, [str(GUI_SCRIPT), *args]


def _environment() -> QProcessEnvironment | None:
    """Return a clean environment for the new exe, or None to inherit this one (running from source).

    A PyInstaller onefile app passes `_PYI_*` variables to its children, and the new exe would take itself
    for one of them; `update.installer_environment` drops those, as for the one-click update.

    Returns:
        QProcessEnvironment | None: The environment.

    """
    if not is_frozen():
        return None
    env = QProcessEnvironment()
    for key, value in update.installer_environment(os.environ, getattr(sys, "_MEIPASS", None)).items():
        env.insert(key, value)
    return env


def start_new_copy(instance: SingleInstance | None) -> bool:
    """Release the single-instance lock and start a new copy of the app, detached from this one.

    The caller quits right after a True; after a False the lock is taken again and this copy keeps running.

    Args:
        instance (SingleInstance | None): This copy's lock (None when there is none, e.g. in tests).

    Returns:
        bool: True if the new copy was started.

    """
    program, args = restart_command()
    if instance is not None:
        instance.release()  # first, or the new copy would find the lock taken and just exit
    process = QProcess()
    process.setProgram(program)
    process.setArguments(args)
    env = _environment()
    if env is not None:
        process.setProcessEnvironment(env)
    started, pid = process.startDetached()
    if not started:
        logger.warning("Couldn't start a new copy of PoEMarcut (%s %s): %s", program, args, process.errorString())
        if instance is not None:
            instance.acquire()
        return False
    logger.info("Started a new copy of PoEMarcut (PID %s); quitting this one", pid)
    return True
