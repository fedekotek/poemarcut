"""Optional sound cues after a hotkey: a soft click for a copy or a reprice, a low double tone for a problem.

They only play on Windows (through ``winsound``, asynchronously); elsewhere `play` does nothing. Nothing here
talks to the game: the sounds are for the user, e.g. when the pop-up can't show over a fullscreen game.
"""

import logging
import sys
from collections.abc import Callable
from pathlib import Path

from poemarcut.ui.theme import assets_dir

logger = logging.getLogger(__name__)

IS_WINDOWS = sys.platform == "win32"
FOLDER = "sounds"
# Hotkey event kind -> sound file in assets/sounds.
FILES = {
    "copied": "tick.wav",
    "repriced": "tock.wav",
    "warning": "alert.wav",
    "error": "alert.wav",
}


def sound_file(kind: str) -> Path | None:
    """Return the sound for a hotkey event kind.

    Args:
        kind (str): "copied", "repriced", "warning" or "error".

    Returns:
        Path | None: The WAV file, or None for an unknown kind.

    """
    name = FILES.get(kind)
    return assets_dir() / FOLDER / name if name else None


def _player() -> Callable[[str], None] | None:
    """Return a function that starts playing a WAV file without waiting for it, or None off Windows.

    Returns:
        Callable[[str], None] | None: Player, called with the file's path.

    """
    if not IS_WINDOWS:
        return None
    import winsound  # noqa: PLC0415 - Windows only

    flags = winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT  # no default beep if the file is missing
    return lambda path: winsound.PlaySound(path, flags)


def play(kind: str) -> bool:
    """Play the sound for a hotkey event kind. Never raises: failures are logged and ignored.

    Args:
        kind (str): "copied", "repriced", "warning" or "error".

    Returns:
        bool: True if a sound was started.

    """
    path = sound_file(kind)
    if path is None:
        return False
    try:
        player = _player()
        if player is None:
            return False
        player(str(path))
    except Exception:  # a missing sound device or file must never break a hotkey
        logger.exception("Could not play the %s sound %s", kind, path)
        return False
    return True
