"""Foreground-window and process lookups for PoEMarcut.

OS API lookups to determine whether the currently focused window is a Path of Exile
game client window, and whether a game client is running at all.

"""

import ctypes
import functools
import logging
import platform
from ctypes import wintypes

from poemarcut.constants import POE_GAME_EXECUTABLES

logger = logging.getLogger(__name__)

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
TH32CS_SNAPPROCESS = 0x00000002
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value
MAX_PATH = 260


class PROCESSENTRY32W(ctypes.Structure):
    """One entry of a Toolhelp process snapshot (Win32 ``PROCESSENTRY32W``)."""

    _fields_ = (
        ("dwSize", wintypes.DWORD),
        ("cntUsage", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("th32DefaultHeapID", ctypes.c_size_t),  # ULONG_PTR
        ("th32ModuleID", wintypes.DWORD),
        ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD),
        ("pcPriClassBase", wintypes.LONG),
        ("dwFlags", wintypes.DWORD),
        ("szExeFile", wintypes.WCHAR * MAX_PATH),
    )


def _get_foreground_process_executable() -> str | None:
    """Return the basename of the foreground window's owning process executable.

    Returns:
        str | None: Lowercased executable basename (e.g. 'pathofexile_x64.exe'),
        or None if it could not be determined.

    """
    user32 = ctypes.windll.user32  # type: ignore[attr-defined]
    kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]

    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return None

    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if not pid.value:
        return None

    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)  # noqa: FBT003
    if not handle:
        return None

    try:
        buf = ctypes.create_unicode_buffer(260)
        size = wintypes.DWORD(len(buf))
        if not kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            return None
        image_path = buf.value
    finally:
        kernel32.CloseHandle(handle)

    if not image_path:
        return None

    return image_path.rsplit("\\", 1)[-1].lower()


def is_poe_game_window() -> bool:
    """Return whether the currently focused window is a known Path of Exile game client window.

    On Windows, this checks that the foreground window's owning process is one
    of the known set of Path of Exile 1 or 2 client executables. Any failure to
    determine the foreground process (no window, inaccessible process, lookup
    error) is treated as unauthorized.

    On non-Windows platforms, always returns True.

    Returns:
        bool: True if the currently focused window is a known Path of Exile game client window.

    """
    if platform.system() != "Windows":
        return True

    try:
        executable = _get_foreground_process_executable()
    except OSError:
        logger.exception("Failed to determine foreground window process.")
        return False

    if executable is None:
        return False

    return executable in POE_GAME_EXECUTABLES


@functools.cache
def _toolhelp() -> ctypes.CDLL:
    """Return kernel32 with the Toolhelp process functions typed (a private copy, so other users of kernel32 are unaffected).

    Returns:
        ctypes.CDLL: kernel32.

    """
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined]
    kernel32.CreateToolhelp32Snapshot.argtypes = (wintypes.DWORD, wintypes.DWORD)
    kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    entry_ptr = ctypes.POINTER(PROCESSENTRY32W)
    kernel32.Process32FirstW.argtypes = (wintypes.HANDLE, entry_ptr)
    kernel32.Process32FirstW.restype = wintypes.BOOL
    kernel32.Process32NextW.argtypes = (wintypes.HANDLE, entry_ptr)
    kernel32.Process32NextW.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    kernel32.CloseHandle.restype = wintypes.BOOL
    return kernel32


def _running_executables() -> set[str]:
    """Return the executable names of all running processes.

    Uses a Toolhelp process snapshot, which lists names only: no process is opened or read.

    Returns:
        set[str]: Lowercased executable basenames, e.g. {'explorer.exe', 'pathofexile_x64.exe'}.

    Raises:
        OSError: If the snapshot can't be taken.

    """
    kernel32 = _toolhelp()
    snapshot = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if snapshot is None or snapshot == INVALID_HANDLE_VALUE:
        raise ctypes.WinError(ctypes.get_last_error())  # type: ignore[attr-defined]
    try:
        entry = PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        names: set[str] = set()
        ok = kernel32.Process32FirstW(snapshot, ctypes.byref(entry))
        while ok:
            names.add(entry.szExeFile.lower())
            ok = kernel32.Process32NextW(snapshot, ctypes.byref(entry))
        return names
    finally:
        kernel32.CloseHandle(snapshot)


def is_poe_running() -> bool:
    """Return whether a Path of Exile game client is running (focused or not).

    Only looks at the names of running processes (`POE_GAME_EXECUTABLES`): it never opens the
    game's process, reads its memory, looks at the screen or touches its window. Cheap enough to
    call every few seconds. Used for the sidebar's "Waiting for PoE2"; the hotkeys are still
    gated by `is_poe_game_window`.

    On non-Windows platforms, and if the process list can't be read, returns True (the status
    then simply shows the hotkeys as on).

    Returns:
        bool: True if a known game client executable is running.

    """
    if platform.system() != "Windows":
        return True

    try:
        names = _running_executables()
    except OSError:
        logger.debug("Failed to list running processes.", exc_info=True)
        return True

    return not names.isdisjoint(POE_GAME_EXECUTABLES)


def bring_to_front(hwnd: int) -> bool:
    """Make one of PoEMarcut's own windows the foreground window, on Windows.

    Windows only lets the app that got the last input take the foreground, and a hotkey press goes to
    another app (often the game). So for a moment PoEMarcut's input is attached to that app's thread, the
    way Windows allows (Qt does the same for "always activate"). Nothing is sent to the other app.

    Args:
        hwnd (int): Native handle of the window to bring forward.

    Returns:
        bool: True if the window is in front now; always False off Windows.

    """
    if platform.system() != "Windows":
        return False
    try:
        user32 = ctypes.windll.user32  # type: ignore[attr-defined]
        kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
        window = wintypes.HWND(hwnd)
        foreground = user32.GetForegroundWindow()
        their_thread = user32.GetWindowThreadProcessId(foreground, None) if foreground else 0
        our_thread = kernel32.GetCurrentThreadId()
        attached = bool(their_thread and their_thread != our_thread and user32.AttachThreadInput(our_thread, their_thread, True))  # noqa: FBT003
        try:
            user32.BringWindowToTop(window)
            return bool(user32.SetForegroundWindow(window))
        finally:
            if attached:
                user32.AttachThreadInput(our_thread, their_thread, False)  # noqa: FBT003
    except (OSError, AttributeError, ctypes.ArgumentError):
        logger.exception("Could not bring the window to the front.")
        return False
