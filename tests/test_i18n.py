"""Tests for the translations: `i18n.tr`/`trn` and the Spanish catalog.

The catalog tests read the source: every string literal passed to `tr`, `trn`, `tr_in` or `N_` under src/ must have a
Spanish entry with the same placeholders, and every entry must still be used somewhere.
"""

import ast
import string
from pathlib import Path

import pytest

from poemarcut import i18n
from poemarcut.locales import es

SRC = Path(__file__).resolve().parent.parent / "src"
FUNCTIONS = {"tr": (0,), "N_": (0,), "trn": (0, 1), "tr_in": (1,)}  # function name -> which arguments are English text


def _called_name(node: ast.Call) -> str | None:
    """Return the name of the function a call calls, for `tr(...)` and `i18n.tr(...)` alike.

    Args:
        node (ast.Call): The call.

    Returns:
        str | None: The function's name, or None for other kinds of call.

    """
    if isinstance(node.func, ast.Name):
        return node.func.id
    if isinstance(node.func, ast.Attribute):
        return node.func.attr
    return None


def source_strings() -> tuple[dict[str, list[str]], list[str]]:
    """Find the English texts passed to the translation functions under src/.

    Returns:
        tuple[dict[str, list[str]], list[str]]: Each literal text and where it is used, and the places that pass
        an f-string or a joined string instead of a literal (those can't be looked up).

    """
    found: dict[str, list[str]] = {}
    bad: list[str] = []
    for path in sorted(SRC.rglob("*.py")):
        if "locales" in path.parts:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            name = _called_name(node)
            if name not in FUNCTIONS:
                continue
            where = f"{path.relative_to(SRC)}:{node.lineno}"
            for arg in (node.args[i] for i in FUNCTIONS[name] if i < len(node.args)):
                if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                    found.setdefault(arg.value, []).append(where)
                elif isinstance(arg, (ast.JoinedStr, ast.BinOp)):
                    bad.append(where)
    return found, bad


def placeholders(text: str) -> set[str]:
    """Return the names of a text's ``{name}`` placeholders.

    Args:
        text (str): Text.

    Returns:
        set[str]: Placeholder names, with any format spec, e.g. {"n", "price"}.

    """
    return {f"{name}:{spec}" if spec else name for _lit, name, spec, _conv in string.Formatter().parse(text) if name is not None}


def test_tr_is_english_by_default() -> None:
    """Without a language set (tests start in English), `tr` returns the source text, formatted."""
    assert i18n.language() == "en"
    assert i18n.tr("Overview") == "Overview"
    assert i18n.tr("Saved {n} reprices to {file}.", n=3, file="a.csv") == "Saved 3 reprices to a.csv."


def test_tr_translates_after_set_language() -> None:
    """Spanish looks the text up, then fills in the placeholders."""
    assert i18n.set_language("es") == "es"
    assert i18n.tr("Overview") == "Resumen"
    assert i18n.tr("Saved {n} reprices to {file}.", n=3, file="a.csv") == es.CATALOG["Saved {n} reprices to {file}."].format(n=3, file="a.csv")


def test_unknown_text_and_language_fall_back_to_english() -> None:
    """A text without an entry shows in English; an unknown language code means English."""
    i18n.set_language("es")
    assert i18n.tr("No such text {x}", x=1) == "No such text 1"
    assert i18n.set_language("fr") == "en"
    assert i18n.tr("Overview") == "Overview"


def test_bad_translation_falls_back_to_english(monkeypatch: pytest.MonkeyPatch) -> None:
    """A translation with a wrong placeholder never raises (the hotkey worker calls tr): the English shows."""
    monkeypatch.setitem(i18n._state, "catalog", {"Hi {name}": "Hola {nombre}"})
    assert i18n.tr("Hi {name}", name="Ana") == "Hi Ana"


def test_trn_picks_the_form_by_count() -> None:
    """Exactly 1 is singular; 0 and more are plural, in both languages."""
    one, many = "{n} currency", "{n} currencies"
    assert i18n.trn(one, many, 1) == "1 currency"
    assert i18n.trn(one, many, 0) == "0 currencies"
    i18n.set_language("es")
    assert i18n.trn(one, many, 1) == es.CATALOG[one].format(n=1)
    assert i18n.trn(one, many, 2) == es.CATALOG[many].format(n=2)


def test_n_marks_without_translating() -> None:
    """`N_` returns its text unchanged, even in Spanish (it's translated later, where it's shown)."""
    i18n.set_language("es")
    assert i18n.N_("Overview") == "Overview"


def test_every_source_string_has_a_spanish_entry() -> None:
    """Each literal passed to tr/trn/N_ under src/ is in the Spanish catalog."""
    found, _bad = source_strings()
    missing = {text: where[0] for text, where in found.items() if text not in es.CATALOG}
    assert not missing, "Missing Spanish for:\n" + "\n".join(f"  {where}: {text!r}" for text, where in missing.items())


def test_no_f_strings_passed_to_tr() -> None:
    """tr/trn/N_ get the English text as a literal with placeholders, never an f-string (it couldn't be found)."""
    _found, bad = source_strings()
    assert not bad, "Pass a literal with {placeholders} instead of an f-string at: " + ", ".join(bad)


def test_placeholders_match() -> None:
    """Each Spanish text has exactly the placeholders of its English text."""
    wrong = {en: (placeholders(en), placeholders(text)) for en, text in es.CATALOG.items() if placeholders(en) != placeholders(text)}
    assert not wrong, "Placeholders differ:\n" + "\n".join(f"  {en!r}: {pair[0]} vs {pair[1]}" for en, pair in wrong.items())


def test_spanish_entries_are_filled_in() -> None:
    """No entry is left empty or with stray whitespace at the ends that the English doesn't have."""
    empty = [en for en, text in es.CATALOG.items() if not text.strip()]
    assert not empty
    edges = [en for en, text in es.CATALOG.items() if (en[:1].isspace(), en[-1:].isspace()) != (text[:1].isspace(), text[-1:].isspace())]
    assert not edges, f"Leading/trailing spaces differ: {edges}"


def test_no_stale_catalog_entries() -> None:
    """Every Spanish entry is still used somewhere in src/ (remove entries for strings that changed)."""
    found, _bad = source_strings()
    stale = sorted(set(es.CATALOG) - set(found))
    assert not stale, "Not used any more (remove or update):\n" + "\n".join(f"  {text!r}" for text in stale)


def test_tr_in_speaks_the_given_language() -> None:
    """`tr_in` translates into a chosen language without switching the app's language."""
    assert i18n.tr_in("es", "Restart now") == "Reiniciar ahora"
    assert i18n.tr_in("en", "Restart now") == "Restart now"
    assert i18n.language() == "en"


def test_ggg_policy_quotes_stay_english() -> None:
    """The quoted GGG rules (About page, developer-mode dialog) are never translated (CLAUDE.md)."""
    from poemarcut.ui import about_page, dev_mode  # noqa: PLC0415

    quotes = [quote for quote, _note in about_page.POLICY_QUOTES] + list(dev_mode.BROKEN_RULES)
    assert quotes
    assert not [quote for quote in quotes if quote in es.CATALOG]


def test_spanish_keeps_names_untranslated() -> None:
    """Product and site names stay as they are wherever the English uses them."""
    for name in ("PoEMarcut", "poe.ninja", "GitHub", "Path of Exile 2", "GPLv3"):
        changed = [en for en, text in es.CATALOG.items() if name in en and name not in text]
        assert not changed, f"{name} is missing from the Spanish of: {changed}"
