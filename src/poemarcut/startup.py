r"""Start PoEMarcut when the user signs in to Windows (a value under HKCU\...\CurrentVersion\Run)."""

import contextlib
import logging
import platform
import sys
from pathlib import Path

logger = logging.getLogger(__name__)

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME = "PoEMarcut"
MINIMIZED_ARG = "--minimized"


def is_supported() -> bool:
    """Whether start-with-Windows can be set on this system.

    Returns:
        bool: True on Windows.

    """
    return platform.system() == "Windows"


def launch_command() -> str:
    """Return the command Windows should run at sign-in.

    Returns:
        str: The quoted exe path (or python and script when not frozen), plus `--minimized`.

    """
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" {MINIMIZED_ARG}'
    script = Path(sys.argv[0]).resolve()
    return f'"{sys.executable}" "{script}" {MINIMIZED_ARG}'


def is_enabled() -> bool:
    """Whether PoEMarcut is registered to start with Windows.

    Returns:
        bool: True if the Run value exists.

    """
    if not is_supported():
        return False
    import winreg  # noqa: PLC0415

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.QueryValueEx(key, VALUE_NAME)
    except OSError:
        return False
    return True


def set_start_with_windows(*, enabled: bool) -> bool:
    """Register or unregister PoEMarcut to start with Windows.

    Args:
        enabled (bool): Desired state.

    Returns:
        bool: True if the change was made (always False off Windows).

    """
    if not is_supported():
        return False
    import winreg  # noqa: PLC0415

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            if enabled:
                winreg.SetValueEx(key, VALUE_NAME, 0, winreg.REG_SZ, launch_command())
            else:
                with contextlib.suppress(FileNotFoundError):
                    winreg.DeleteValue(key, VALUE_NAME)
    except OSError:
        logger.exception("Couldn't change start with Windows")
        return False
    return True
