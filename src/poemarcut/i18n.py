"""The UI's language: English source strings, looked up in a catalog for other languages. No Qt.

Every user-facing string goes through `tr` as its English text, with ``{name}`` placeholders for what
changes, so the English sentence itself is the key:

    tr("Saved {n} reprices to {file}.", n=12, file="history.csv")

`trn` picks the singular or plural sentence by a count, and `N_` marks a string kept in a module-level
constant (made before the language is set) that is passed through `tr` where it is shown. The catalogs
are plain dicts in `poemarcut.locales` (``{english: translation}``); a missing entry shows the English.
``tests/test_i18n.py`` checks every literal passed to `tr`, `trn` and `N_` has a Spanish entry with the
same placeholders.

The language is set once at start-up (`set_language`, before any widget is made); a change takes effect
after a restart. A lookup is a dict read, so the hotkey worker thread can call `tr` too.
"""

import logging
from collections.abc import Mapping

logger = logging.getLogger(__name__)

ENGLISH = "en"
SPANISH = "es"
LANGUAGES = (ENGLISH, SPANISH)
# Each language's name in itself, for the language switch (shown the same in every language).
LANGUAGE_NAMES = {ENGLISH: "English", SPANISH: "Español"}

_EMPTY: Mapping[str, str] = {}
_state: dict[str, object] = {"language": ENGLISH, "catalog": _EMPTY}


def catalog(code: str) -> Mapping[str, str]:
    """Return a language's catalog (empty for English, whose strings are the source).

    Args:
        code (str): Language code, e.g. "es".

    Returns:
        Mapping[str, str]: English text to translated text.

    """
    if code == SPANISH:
        # A plain import (not importlib), so PyInstaller sees the catalog and bundles it.
        from poemarcut.locales import es  # noqa: PLC0415

        return es.CATALOG
    return _EMPTY


def set_language(code: str) -> str:
    """Use a language for every string looked up from now on.

    Args:
        code (str): Language code ("en" or "es"); anything else means English.

    Returns:
        str: The language now in use.

    """
    if code not in LANGUAGES:
        logger.warning("Unknown language %r; using English", code)
        code = ENGLISH
    # One assignment each, so a lookup on another thread sees either the old catalog or the new one.
    _state["catalog"] = catalog(code)
    _state["language"] = code
    return code


def language() -> str:
    """Return the language in use.

    Returns:
        str: Language code, e.g. "en".

    """
    return str(_state["language"])


def tr(text: str, /, **values: object) -> str:
    """Translate an English string and fill in its placeholders.

    Args:
        text (str): The English text, with ``{name}`` placeholders.
        **values (object): Values for the placeholders.

    Returns:
        str: The text in the language in use (English if it has no entry), formatted with `values`.

    """
    table: Mapping[str, str] = _state["catalog"]  # type: ignore[assignment]
    return _lookup(table, text, values)


def tr_in(code: str, text: str, /, **values: object) -> str:
    """Translate a string into a given language, whatever language is in use.

    For the few words shown in a language the user just picked, before the restart that applies it.

    Args:
        code (str): Language code, e.g. "es".
        text (str): The English text, with ``{name}`` placeholders.
        **values (object): Values for the placeholders.

    Returns:
        str: The text in that language (English if it has no entry), formatted with `values`.

    """
    return _lookup(catalog(code), text, values)


def _lookup(table: Mapping[str, str], text: str, values: dict[str, object]) -> str:
    """Look a text up in a catalog and fill in its placeholders.

    Args:
        table (Mapping[str, str]): The catalog.
        text (str): The English text.
        values (dict[str, object]): Values for the placeholders.

    Returns:
        str: The translated, formatted text (the English one if the translation's placeholders are wrong).

    """
    translated = table.get(text, text)
    if not values:
        return translated
    try:
        return translated.format(**values)
    except (KeyError, IndexError, ValueError):
        # A broken translation must never stop a hotkey or a page: show the English instead.
        logger.warning("Bad translation for %r: %r", text, translated)
        return text.format(**values)


def trn(singular: str, plural: str, n: int, /, **values: object) -> str:
    """Translate the singular or the plural form of a string by a count.

    English and Spanish both use the singular for exactly 1 and the plural otherwise (0 included), so
    each form is its own catalog entry.

    Args:
        singular (str): English text for n == 1.
        plural (str): English text for any other n.
        n (int): The count; available to both texts as ``{n}`` unless `values` gives another ``n``.
        **values (object): Values for the placeholders.

    Returns:
        str: The translated, formatted text.

    """
    values.setdefault("n", n)
    return tr(singular if n == 1 else plural, **values)


def N_(text: str, /) -> str:  # noqa: N802 - the usual gettext name for "translate later"
    """Mark a string for translation without translating it yet (pass it through `tr` where it's shown).

    For module-level constants, which are made at import, before the language is set.

    Args:
        text (str): The English text.

    Returns:
        str: The same text.

    """
    return text


__all__ = ["ENGLISH", "LANGUAGES", "LANGUAGE_NAMES", "N_", "SPANISH", "catalog", "language", "set_language", "tr", "tr_in", "trn"]
