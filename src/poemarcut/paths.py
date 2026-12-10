r"""Where PoEMarcut keeps its files.

Settings and caches live in one per-user folder (``%APPDATA%\PoEMarcut`` on Windows,
``~/.config/poemarcut`` elsewhere) so they don't depend on the folder the app is started from.
Set ``POEMARCUT_HOME`` to use another folder (tests do this).
"""

import contextlib
import logging
import os
import platform
import shutil
import stat
import tempfile
from pathlib import Path

logger = logging.getLogger(__name__)

APP_DIR_ENV = "POEMARCUT_HOME"


def app_dir() -> Path:
    """Return the per-user folder for settings and caches, creating it if needed.

    Returns:
        Path: The app data folder.

    """
    override = os.environ.get(APP_DIR_ENV)
    if override:
        path = Path(override)
    elif platform.system() == "Windows":
        path = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming") / "PoEMarcut"
    else:
        path = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "poemarcut"
    path.mkdir(parents=True, exist_ok=True)
    return path


def cache_dir() -> Path:
    """Return the folder for downloaded prices and icons, creating it if needed.

    Returns:
        Path: The cache folder inside the app data folder.

    """
    path = app_dir() / "cache"
    path.mkdir(parents=True, exist_ok=True)
    return path


def settings_file() -> Path:
    """Return the settings file path, copying an old ``settings.yaml`` from the working folder once.

    Older versions saved ``settings.yaml`` in the folder the app was started from. If the app data
    folder has no settings yet and that file exists, it is copied over (the original is left alone).
    Nothing is copied when ``POEMARCUT_HOME`` is set.

    Returns:
        Path: The settings file inside the app data folder.

    """
    target = app_dir() / "settings.yaml"
    legacy = Path.cwd() / "settings.yaml"
    if os.environ.get(APP_DIR_ENV):
        return target  # an explicit folder (tests, portable use) never picks up stray files
    if not target.exists() and legacy.is_file() and legacy.resolve() != target.resolve():
        try:
            shutil.copy2(legacy, target)
            logger.info("Copied settings from %s to %s", legacy, target)
        except OSError:
            logger.exception("Could not copy old settings from %s", legacy)
    return target


def write_text_atomic(path: Path, text: str, encoding: str = "utf-8") -> None:
    """Write a text file so a crash or power cut never leaves it half written.

    The text goes to a temporary file in the same folder, which is flushed to disk and then renamed over
    the target in one step. On Windows an antivirus or the search indexer can hold the target open for a
    moment, so the rename fails with PermissionError; the file is then written in place instead (the old,
    non-atomic way) rather than not at all. The target's folder must exist.

    Args:
        path (Path): File to write.
        text (str): Its new contents (newlines are written the platform's way, as `Path.write_text` does).
        encoding (str): Text encoding.

    Returns:
        None

    Raises:
        OSError: If the file can't be written at all.

    """
    path = Path(path)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding=encoding) as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        with contextlib.suppress(OSError):  # mkstemp makes it owner-only; keep the target's permissions
            tmp.chmod(stat.S_IMODE(path.stat().st_mode) if path.exists() else 0o644)
        try:
            tmp.replace(path)
        except PermissionError:
            logger.warning("Could not replace %s in one step (in use?); writing it in place", path)
            path.write_text(text, encoding=encoding)
    finally:
        tmp.unlink(missing_ok=True)  # gone already after a successful rename
