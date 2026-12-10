"""Hotkey setting strings ("f3", "a", "page_up", "vk:65"): parsed for the listener and shown to the user one way.

The keyboard listener, the GUI and its messages all use this module, so a key reads the same everywhere
("Page Up", not "PAGE_UP" in one place and "Page Up" in another). It imports pynput only, no Qt.
"""

from typing import Any

from pynput.keyboard import Key


def key_label(binding: str) -> str:
    """Return how a hotkey setting is shown to the user.

    Args:
        binding (str): Setting value, e.g. "f3", "a", "page_up".

    Returns:
        str: Label such as "F3", "A" or "Page Up"; "" for an unset key.

    """
    return binding.upper() if len(binding) <= 3 else binding.replace("_", " ").title()  # noqa: PLR2004


def keyorkeycode_from_str(key_str: str) -> tuple[str, Any]:
    """Parse a hotkey setting into a binding the listener can match key events against.

    pynput has no single "from string" for both special keys and characters, hence this.

    Args:
        key_str (str): The setting, e.g. 'f3', 'a', 'vk:65' or 'scan:30'.

    Returns:
        tuple[str, Any]: ('special', Key), ('char', str), ('vk', int) or ('scan', int).

    Raises:
        ValueError: If the string isn't a key pynput knows.

    """
    key_str = key_str.strip()
    # Support vk:<int> and scan:<int> formats for layout-independent bindings
    if key_str.startswith("vk:"):
        try:
            return ("vk", int(key_str.split(":", 1)[1]))
        except (ValueError, TypeError) as e:
            msg = f"Invalid vk binding: {key_str}"
            raise ValueError(msg) from e
    if key_str.startswith("scan:"):
        try:
            return ("scan", int(key_str.split(":", 1)[1]))
        except (ValueError, TypeError) as e:
            msg = f"Invalid scan binding: {key_str}"
            raise ValueError(msg) from e

    # Check if it's a special key in the Key enum
    try:
        special_key = getattr(Key, key_str.lower(), None)
        if special_key is not None:
            return ("special", special_key)
    except AttributeError as e:
        msg = f"Invalid key string: {key_str}"
        raise ValueError(msg) from e

    # Otherwise, treat it as a regular character key
    if len(key_str) != 1:
        msg = f"Invalid key string: {key_str}"
        raise ValueError(msg)
    # store char bindings as ('char', <single-char>)
    return ("char", key_str)
