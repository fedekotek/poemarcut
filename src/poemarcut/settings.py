"""Get and save settings for PoEMarcut.

Settings are pydantic models persisted to ``settings.yaml`` in the app data folder
(see `poemarcut.paths`). Loading is forgiving: unknown keys are ignored and an invalid
section falls back to its defaults, so a hand-edited file never stops the app starting.
A file that can't be read as settings at all is copied to ``settings.yaml.bad-<time>`` first.

Nothing is read at import: the settings file and the shared `SettingsManager` are made the first time
they are used (`settings_path`, `get_settings_manager`), so the app can set up logging first and see
what loading reports. ``settings.SETTINGS_FILE`` and ``settings.settings_manager`` still work as module
attributes (and tests may monkeypatch them).
"""

import json
import logging
import shutil
import threading
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal, cast

from pydantic import BaseModel, Field, ValidationError, field_validator, model_validator
from PyQt6.QtCore import QLocale, QObject, pyqtSignal
from yaml import SafeDumper, SafeLoader, YAMLError, dump, load
from yaml.nodes import SequenceNode

from poemarcut import constants, paths
from poemarcut.i18n import tr

logger = logging.getLogger(__name__)


def _yaml_construct_set(loader: SafeLoader, node: SequenceNode) -> set:
    """Read the ``!!python/set`` tag older versions wrote for league lists.

    Args:
        loader (SafeLoader): The YAML loader.
        node (SequenceNode): The tagged sequence node.

    Returns:
        set: The node's items as a set.

    """
    return set(loader.construct_sequence(node))


SafeLoader.add_constructor("!!python/set", _yaml_construct_set)


if TYPE_CHECKING:
    # Made on first use by the module `__getattr__` below; inside this module use `settings_path()` and
    # `get_settings_manager()`, since a bare name lookup here doesn't go through `__getattr__`.
    SETTINGS_FILE: Path
    settings_manager: "SettingsManager"

_manager_lock = threading.Lock()


def settings_path() -> Path:
    """Return the settings file, working it out (and copying an old one over) the first time.

    ``SETTINGS_FILE`` keeps the answer, so a test can point it somewhere else with monkeypatch.

    Returns:
        Path: The settings file.

    """
    path = globals().get("SETTINGS_FILE")
    if path is None:
        path = paths.settings_file()
        globals()["SETTINGS_FILE"] = path
    return path


def get_settings_manager() -> "SettingsManager":
    """Return the shared settings manager, loading the settings the first time.

    It is kept as ``settings_manager``, so signals and state are shared by everything that uses it.

    Returns:
        SettingsManager: The shared instance.

    """
    with _manager_lock:  # the app makes it on the GUI thread before any hotkey thread starts; this is a backstop
        manager = globals().get("settings_manager")
        if manager is None:
            manager = SettingsManager()
            globals()["settings_manager"] = manager
        return manager


def __getattr__(name: str) -> object:
    """Make ``SETTINGS_FILE`` and ``settings_manager`` on first access (PEP 562).

    Args:
        name (str): Attribute that isn't set on the module yet.

    Returns:
        object: The settings file or the shared settings manager.

    Raises:
        AttributeError: For any other name.

    """
    if name == "SETTINGS_FILE":
        return settings_path()
    if name == "settings_manager":
        return get_settings_manager()
    msg = f"module {__name__!r} has no attribute {name!r}"
    raise AttributeError(msg)


def backup_bad_file(path: Path) -> Path | None:
    """Copy a settings file that can't be used to ``<name>.bad-<YYYYmmdd-HHMMSS>`` next to it.

    The defaults replace it soon after, so this keeps the user's (maybe hand-edited) file to fix by hand.

    Args:
        path (Path): The bad settings file.

    Returns:
        Path | None: The backup, or None if it couldn't be made.

    """
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")  # noqa: DTZ005 - local time is what the user expects
    backup = path.with_name(f"{path.name}.bad-{stamp}")
    n = 1
    while backup.exists():  # two bad files in the same second: keep both
        backup = path.with_name(f"{path.name}.bad-{stamp}-{n}")
        n += 1
    try:
        shutil.copy2(path, backup)
    except OSError:
        logger.exception("Could not back up the bad settings file %s", path)
        return None
    return backup


PriceEndings = Literal["exact", "charm", "round"]
Language = Literal["en", "es"]  # see poemarcut.i18n.LANGUAGES


class KeySettings(BaseModel):
    """Keyboard hotkey settings."""

    copyitem_key: str = Field(
        default="f1",
        description="Copies the hovered item's text in the stash/market tab, including its price and currency",
    )
    rightclick_key: str = Field(default="f2", description="Right-clicks to open the item's price dialog")
    calcprice_key: str = Field(
        default="f3",
        description="Copies the old price, works out the new one and pastes it into the dialog (and optionally presses Enter)",
    )
    enter_key: str = Field(default="f4", description="Presses Enter to confirm the new price in the dialog")
    stop_key: str = Field(default="f6", description="Stops listening for hotkeys until turned back on")
    combo_key: str = Field(
        default="f5",
        description="Developer mode only: copies the item, opens its price dialog and reprices it in one press",
    )
    show_window_key: str = Field(
        default="",
        description="Brings the PoEMarcut window to the front, from anywhere (not a game action). Off if empty",
    )

    @field_validator("copyitem_key", "rightclick_key", "calcprice_key", "enter_key", "stop_key")
    @classmethod
    def validate_keys(cls, key: str) -> str:
        """Validate that keys are not empty.

        Args:
            key (str): Candidate key string to validate.

        Returns:
            str: The validated key string.

        Raises:
            ValueError: If the key is empty.

        """
        if not key:
            msg = tr("Key cannot be empty")
            raise ValueError(msg)
        return key


class PricingSettings(BaseModel):
    """The Pricing page: how F3 works out the new price. Kept for each league with separate settings per league."""

    discount_percent: int = Field(
        default=10,
        ge=1,
        le=99,
        description="The cut to aim for, in percent (10% off a price of 100 gives 90)",
    )
    max_actual_discount: int = Field(
        default=50,
        ge=1,
        le=99,
        description="Largest cut allowed, in percent. The price is never cut by more than this, except to take off the minimum discount",
    )
    switch_currency_above: int = Field(
        default=25,
        ge=1,
        le=99,
        description="If the cut in the item's currency would be bigger than this percent, the price moves to the most valuable cheaper currency that can cut between half the discount percent and this",
    )
    minimum_discount: int | None = Field(
        default=None,
        ge=1,
        description="Optional minimum amount to take off, in the minimum discount currency. Off if empty",
    )
    minimum_discount_currency: str = Field(default="chaos", description="Currency of the minimum discount")
    price_floor: int | None = Field(
        default=None,
        ge=1,
        description="Optional lowest price, in the price floor currency. F3 never cuts below it and says so instead. Off if empty",
    )
    price_floor_currency: str = Field(default="exalted", description="Currency of the price floor")
    price_endings: PriceEndings = Field(
        default="exact",
        description="exact: the price closest to the cut. charm: prefer prices just below a round number (89, 199). round: prefer round numbers (90, 480)",
    )


class LogicSettings(PricingSettings):
    """How F3 works out the new price, and how the reprice keys behave."""

    enter_after_calcprice: bool = Field(
        default=True,
        description="Press Enter after pasting the new price, so F3 also confirms it",
    )
    require_copy: bool = Field(
        default=True,
        description="F3 does nothing until F1 has copied the item, so it can't lower an unknown item or currency",
    )
    price_delay: float = Field(
        default=0.2,
        ge=0.1,
        le=5.0,
        description="Delay in seconds between copying the old price and pasting the new one",
    )
    dev_mode: bool = Field(
        default=False,
        description=(
            "Developer mode: lets combo_key copy, open and reprice in one press. This breaks GGG's "
            "one-action-per-key-press rule and can get the account banned; off by default, use at your own risk"
        ),
    )
    combo_open_delay: float = Field(
        default=0.35,
        ge=0.1,
        le=3.0,
        description="Developer mode: seconds to wait for the price dialog to open before repricing",
    )


class WindowPosition(BaseModel):
    """Window position with explicit x/y coordinates."""

    x: int = Field(default=200, description="X position of the main window")
    y: int = Field(default=120, description="Y position of the main window")


class WindowSize(BaseModel):
    """Window size with explicit width/height."""

    width: int = Field(default=860, description="Width of the main window")
    height: int = Field(default=640, description="Height of the main window")


class GuiSettings(BaseModel):
    """Window behaviour."""

    position: WindowPosition = Field(default_factory=WindowPosition, description="Position of the main window")
    size: WindowSize = Field(default_factory=WindowSize, description="Size of the main window")
    always_on_top: bool = Field(default=False, description="Keep the window above other windows")
    minimize_to_tray: bool = Field(default=False, description="Minimize to the system tray instead of the taskbar")
    start_minimized: bool = Field(default=False, description="Start hidden in the system tray")
    start_with_windows: bool = Field(default=False, description="Start PoEMarcut when you sign in to Windows")
    show_toast: bool = Field(default=True, description="Show a short pop-up near the cursor after each reprice")
    sounds: bool = Field(default=False, description="Play a soft click after each copy and reprice, and a low tone when something goes wrong")
    guide_seen: bool = Field(default=False, description="The how-to guide was finished or left once; until then it opens at start")
    theme: Literal["dark", "light"] = Field(default="dark", description="Window colours: dark or light")
    accent: Literal["mono", "gold"] = Field(default="mono", description="Colour of buttons, switches and the selected page: mono or gold")
    # A file without this field keeps English (an existing user isn't surprised); a first run follows the
    # system language (see `system_language`). Applied at start-up, so a change needs a restart.
    language: Language = Field(default="en", description="Language of the window and pop-ups: en (English) or es (Spanish)")


def system_language(locale: QLocale | None = None) -> Language:
    """Return the UI language to start with on a first run: Spanish for a Spanish-speaking system, else English.

    Either the system's format locale or its first display language being Spanish counts: many players use
    an English Windows with their own region's formats, or the other way round.

    Args:
        locale (QLocale | None): Locale to check (defaults to the system's).

    Returns:
        str: "es" or "en".

    """
    loc = QLocale.system() if locale is None else locale
    ui_languages = loc.uiLanguages()
    first = ui_languages[0].lower() if ui_languages else ""
    if loc.language() == QLocale.Language.Spanish or first == "es" or first.startswith(("es-", "es_")):
        return "es"
    return "en"


def first_run_settings() -> "PoEMSettings":
    """Return the settings for a first run (no settings file yet): the defaults in the system's language.

    Returns:
        PoEMSettings: Default settings with `gui.language` from `system_language`.

    """
    fresh = default_settings()
    fresh.gui.language = system_language()
    return fresh


def known_currencies(value: list[str]) -> list[str]:
    """Keep known merchant currencies only, without duplicates.

    Args:
        value (list[str]): Currency ids from the settings file.

    Returns:
        list[str]: Known ids in their original order.

    Raises:
        ValueError: If no known currency remains.

    """
    known: list[str] = []
    for cur in value:
        cur_id = str(cur).lower()
        if cur_id not in constants.MERCHANT_CURRENCIES:
            logger.warning("Ignoring unknown currency %r in settings", cur)
            continue
        if cur_id not in known:
            known.append(cur_id)
    if not known:
        msg = tr("currencies must contain at least one known merchant currency")
        raise ValueError(msg)
    return known


class LeagueProfile(BaseModel):
    """The Pricing page and currency list saved for one league (with separate settings per league on)."""

    pricing: PricingSettings = Field(default_factory=PricingSettings, description="The Pricing page's settings for this league")
    currencies: list[str] = Field(
        default_factory=lambda: ["divine", "chaos", "exalted"],
        description="Currencies F3 may price in for this league",
    )

    @field_validator("currencies")
    @classmethod
    def validate_currencies(cls, value: list[str]) -> list[str]:
        """Keep known merchant currencies only, without duplicates.

        Args:
            value (list[str]): Currency ids from the settings file.

        Returns:
            list[str]: Known ids in their original order.

        """
        return known_currencies(value)


class CurrencySettings(BaseModel):
    """Which league's prices to use and which currencies F3 may convert into."""

    autoupdate: bool = Field(default=True, description="Download fresh prices from poe.ninja when they are over an hour old")
    leagues: list[str] = Field(default_factory=lambda: ["Standard"], description="Known PoE2 trade leagues")
    active_league: str = Field(default="Standard", description="League whose prices are used")
    league_chosen: bool = Field(
        default=False,
        description="The user picked the league; until then the current league is picked for them when the list loads",
    )
    currencies: list[str] = Field(
        default_factory=lambda: ["divine", "chaos", "exalted"],
        description="Currencies F3 may price in. Order doesn't matter: they're sorted by live value",
    )
    separate_league_settings: bool = Field(
        default=False,
        description="Remember the Pricing settings and the currency list for each league; switching league loads that league's",
    )
    league_profiles: dict[str, LeagueProfile] = Field(
        default_factory=dict,
        description="Pricing settings and currencies saved per league while separate_league_settings is on",
    )

    @field_validator("currencies")
    @classmethod
    def validate_currencies(cls, value: list[str]) -> list[str]:
        """Keep known merchant currencies only, without duplicates.

        Args:
            value (list[str]): Currency ids from the settings file.

        Returns:
            list[str]: Known ids in their original order.

        """
        return known_currencies(value)

    @model_validator(mode="after")
    def ensure_active_league_listed(self) -> "CurrencySettings":
        """Make sure the active league is in the list of leagues.

        Returns:
            CurrencySettings: Self, with the active league added if it was missing.

        """
        leagues = [lg for lg in dict.fromkeys(str(lg) for lg in self.leagues) if lg]
        if self.active_league and self.active_league not in leagues:
            leagues.insert(0, self.active_league)
        self.leagues = leagues or ["Standard"]
        return self


class PoEMSettings(BaseModel):
    """Settings for PoEMarcut."""

    keys: KeySettings
    logic: LogicSettings
    gui: GuiSettings
    currency: CurrencySettings


_SECTIONS: dict[str, type[BaseModel]] = {
    "keys": KeySettings,
    "logic": LogicSettings,
    "gui": GuiSettings,
    "currency": CurrencySettings,
}


def default_settings() -> PoEMSettings:
    """Return a fresh settings object with every default.

    Returns:
        PoEMSettings: Default settings.

    """
    return PoEMSettings(keys=KeySettings(), logic=LogicSettings(), gui=GuiSettings(), currency=CurrencySettings())


def migrate_legacy(raw: dict[str, Any]) -> dict[str, Any]:
    """Convert settings written by older (PoE1 + PoE2) versions to the current layout.

    ``poe2currencies`` (currency -> units) becomes the ``currencies`` list and ``poe2leagues``
    becomes ``leagues``. PoE1 settings and ``active_game`` are dropped.

    Args:
        raw (dict[str, Any]): The parsed settings file.

    Returns:
        dict[str, Any]: The same mapping with the currency section converted.

    """
    section = raw.get("currency")
    if not isinstance(section, dict):
        return raw
    section = dict(section)
    old_currencies = section.pop("poe2currencies", None)
    if "currencies" not in section and isinstance(old_currencies, dict):
        section["currencies"] = list(old_currencies)
    old_leagues = section.pop("poe2leagues", None)
    if "leagues" not in section and isinstance(old_leagues, (set, list, tuple)):
        section["leagues"] = sorted(str(lg) for lg in old_leagues)
    for legacy_key in ("poe1currencies", "poe1leagues", "active_game"):
        section.pop(legacy_key, None)
    return {**raw, "currency": section}


def _load_section(name: str, model: type[BaseModel], raw_section: object) -> BaseModel:
    """Validate one settings section, keeping every valid field and defaulting the rest.

    Args:
        name (str): Section name, for log messages.
        model (type[BaseModel]): The section's model class.
        raw_section (object): The section as read from the file.

    Returns:
        BaseModel: The validated section.

    """
    if not isinstance(raw_section, dict):
        if raw_section is not None:
            logger.warning("Settings.%s is not a mapping; using defaults", name)
        return model()
    current = model().model_dump()
    for field_name, value in raw_section.items():
        if field_name not in current:
            logger.debug("Unknown setting %s.%s - ignoring", name, field_name)
            continue
        trial = {**current, field_name: value}
        try:
            current = model(**trial).model_dump()
        except (ValidationError, TypeError, ValueError):
            logger.warning("Invalid value for %s.%s: %r; using the default", name, field_name, value)
    return model(**current)


def _read_settings_file(path: Path) -> tuple[dict[str, Any] | None, str | None]:
    """Read the settings file as a mapping.

    Args:
        path (Path): The settings file.

    Returns:
        tuple[dict[str, Any] | None, str | None]: (mapping, None) for settings, (None, None) for an empty
        file, or (None, what is wrong) for a file that isn't settings (not UTF-8, not YAML, not a mapping).

    Raises:
        OSError: If the file can't be read (FileNotFoundError if it's missing).

    """
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return None, "isn't UTF-8 text"
    try:
        raw = load(text, Loader=SafeLoader)
    except YAMLError as e:
        return None, f"isn't valid YAML ({' '.join(str(e).split())})"
    if isinstance(raw, dict):
        return raw, None
    return None, ("did not contain a mapping" if text.strip() else None)


# The Pricing page's settings; with separate settings per league they are kept for each league with the currency list.
PRICING_FIELDS: tuple[str, ...] = tuple(PricingSettings.model_fields)


def current_profile(current: PoEMSettings) -> LeagueProfile:
    """Return the pricing settings and currency list in use, as a league profile.

    Args:
        current (PoEMSettings): Settings.

    Returns:
        LeagueProfile: Copy of the Pricing page's settings and the currency list.

    """
    pricing = PricingSettings(**{name: getattr(current.logic, name) for name in PRICING_FIELDS})
    return LeagueProfile(pricing=pricing, currencies=list(current.currency.currencies))


def with_league_profiles(old: PoEMSettings, new: PoEMSettings) -> tuple[PoEMSettings, bool | None]:
    """Keep the Pricing settings and currency list per league while separate settings per league is on.

    Turning it on saves the current ones for the current league; turning it off forgets the saved ones
    and keeps the current ones for every league. Switching league saves the current ones under the old
    league, then loads the new league's, or keeps the current ones (and saves them for it) if it has none.

    Args:
        old (PoEMSettings): Settings before the change.
        new (PoEMSettings): Validated settings after the change.

    Returns:
        tuple[PoEMSettings, bool | None]: The settings to use, and for a league switch whether the new
        league's saved settings were loaded (True) or the current ones kept (False); None for no switch.

    """
    cur = new.currency
    if not cur.separate_league_settings:
        if not cur.league_profiles:
            return new, None
        return new.model_copy(update={"currency": cur.model_copy(update={"league_profiles": {}})}), None
    profiles = dict(cur.league_profiles)
    current = current_profile(new)
    was_on = old.currency.separate_league_settings
    if was_on and old.currency.active_league == cur.active_league:
        return new, None
    if not was_on:  # just turned on
        profiles[cur.active_league] = current
        return new.model_copy(update={"currency": cur.model_copy(update={"league_profiles": profiles})}), None
    profiles[old.currency.active_league] = current
    saved = profiles.setdefault(cur.active_league, current)
    logic = new.logic.model_copy(update=saved.pricing.model_dump())
    currency = cur.model_copy(update={"currencies": list(saved.currencies), "league_profiles": profiles})
    return new.model_copy(update={"logic": logic, "currency": currency}), saved is not current


# What Export settings writes and Import settings reads: how you price and use the keys, nothing tied to one PC.
# Left out on purpose, and kept as they are when a file is imported:
# - logic.dev_mode: a file must never turn on the one-key reprice that breaks GGG's rules; it needs its warning.
# - logic.price_delay, logic.combo_open_delay: tuned to how fast this PC and its game respond.
# - currency.leagues, active_league, league_chosen: the league list is a cache and a friend may play another league;
#   autoupdate, separate_league_settings and league_profiles belong to how this PC keeps prices and settings.
# - gui.position, size, start_with_windows, start_minimized, guide_seen: this PC's screen and start-up.
# - gui.theme, accent, language: how this person likes the window to look and read.
SHARED_FIELDS: dict[str, tuple[str, ...]] = {
    "logic": (*PRICING_FIELDS, "enter_after_calcprice", "require_copy"),
    "currency": ("currencies",),
    "keys": tuple(KeySettings.model_fields),
    "gui": ("always_on_top", "minimize_to_tray", "show_toast", "sounds"),
}
SHARED_MARKER = "poemarcut_settings"  # format version key at the top of an exported file
SHARED_VERSION = 1
SHARED_HEADER = "# PoEMarcut settings to share. To load them: General, Share with a friend, Import.\n"


class SharedSettingsError(ValueError):
    """A settings file that can't be imported; the message says why, for the user."""


def shared_settings(current: PoEMSettings) -> dict[str, Any]:
    """Return the settings an export shares (see `SHARED_FIELDS`).

    Args:
        current (PoEMSettings): Settings to share.

    Returns:
        dict[str, Any]: A format marker, then the shared fields of each section.

    """
    data: dict[str, Any] = {SHARED_MARKER: SHARED_VERSION}
    for section, fields in SHARED_FIELDS.items():
        dumped = getattr(current, section).model_dump()
        data[section] = {name: dumped[name] for name in fields}
    return data


def write_shared(path: Path, current: PoEMSettings) -> None:
    """Save the shared settings to a file: JSON for a .json name, YAML otherwise.

    Args:
        path (Path): Target file.
        current (PoEMSettings): Settings to share.

    Returns:
        None

    """
    data = shared_settings(current)
    if path.suffix.lower() == ".json":
        text = json.dumps(data, indent=2) + "\n"
    else:
        text = SHARED_HEADER + dump(data, sort_keys=False, Dumper=SafeDumper, allow_unicode=True)
    paths.write_text_atomic(path, text)


def _error_reason(section: str, error: ValidationError) -> str:
    """Turn a validation error into a short reason for the user.

    Args:
        section (str): Settings section that failed.
        error (ValidationError): The error.

    Returns:
        str: e.g. "discount_percent must be at most 99".

    """
    first = error.errors()[0]
    name = ".".join(str(part) for part in first["loc"]) or section
    ctx = first.get("ctx") or {}
    kind = first["type"]
    if kind in {"less_than_equal", "less_than"}:
        return tr("{name} must be at most {limit}", name=name, limit=ctx.get("le", ctx.get("lt")))
    if kind in {"greater_than_equal", "greater_than"}:
        return tr("{name} must be at least {limit}", name=name, limit=ctx.get("ge", ctx.get("gt")))
    if kind == "value_error":
        return str(ctx.get("error", first["msg"]))
    msg = str(first["msg"])
    return f"{name}: {msg[:1].lower()}{msg[1:]}"


def _check_shared(merged: dict[str, BaseModel]) -> None:
    """Refuse settings that are valid one field at a time but don't work together.

    Args:
        merged (dict[str, BaseModel]): Every section, with the imported fields applied.

    Returns:
        None

    Raises:
        SharedSettingsError: If two hotkeys share a key, or the discount is above the largest cut or switch point.

    """
    bound = [str(v) for v in merged["keys"].model_dump().values() if v]
    clash = next((v for v in bound if bound.count(v) > 1), None)
    if clash is not None:
        msg = tr("{key} is set for two hotkeys", key=clash.upper())
        raise SharedSettingsError(msg)
    logic = cast("LogicSettings", merged["logic"])
    if logic.discount_percent > min(logic.max_actual_discount, logic.switch_currency_above):
        msg = tr("the discount is above the largest cut or the switch point")
        raise SharedSettingsError(msg)


def _load_mapping(path: Path) -> dict[str, Any]:
    """Read a YAML (or JSON) file that should hold a mapping.

    Args:
        path (Path): File to read.

    Returns:
        dict[str, Any]: The parsed mapping.

    Raises:
        SharedSettingsError: If the file can't be read or isn't a mapping.

    """
    try:
        raw = load(path.read_text(encoding="utf-8"), Loader=SafeLoader)
    except (OSError, UnicodeDecodeError) as e:
        msg = tr("the file can't be read")
        raise SharedSettingsError(msg) from e
    except YAMLError as e:
        msg = tr("it isn't a settings file")
        raise SharedSettingsError(msg) from e
    if not isinstance(raw, dict):
        msg = tr("it isn't a settings file")
        raise SharedSettingsError(msg)
    return raw


def read_shared(path: Path, current: PoEMSettings) -> dict[str, dict[str, Any]]:
    """Read and check a settings file to import. Only the shared fields are taken (see `SHARED_FIELDS`).

    A full ``settings.yaml`` works too: its machine-specific parts are skipped.

    Args:
        path (Path): File to read.
        current (PoEMSettings): Settings in use, which the file's fields are checked against.

    Returns:
        dict[str, dict[str, Any]]: The fields to change, per section.

    Raises:
        SharedSettingsError: If the file can't be read, isn't settings, or has an invalid value.

    """
    raw = migrate_legacy(_load_mapping(path))
    changes: dict[str, dict[str, Any]] = {}
    for section, fields in SHARED_FIELDS.items():
        given = raw.get(section)
        if given is None:
            continue
        if not isinstance(given, dict):
            msg = tr("its {section} part isn't a list of settings", section=section)
            raise SharedSettingsError(msg)
        picked = {name: given[name] for name in fields if name in given}
        if picked:
            changes[section] = picked
    if not changes:
        msg = tr("it has no PoEMarcut settings in it")
        raise SharedSettingsError(msg)
    merged: dict[str, BaseModel] = {}
    for section, model in _SECTIONS.items():
        try:
            merged[section] = model(**{**getattr(current, section).model_dump(), **changes.get(section, {})})
        except ValidationError as e:
            raise SharedSettingsError(_error_reason(section, e)) from e
    _check_shared(merged)
    return changes


class SettingsManager(QObject):
    """Loads, saves and shares the application settings."""

    # emits ("section.field", new_value) when a setting changes
    settings_changed = pyqtSignal(str, object)
    # emits (league, loaded) after a league switch with separate settings per league on: loaded is True when the
    # league's saved pricing and currencies replaced the current ones, False when it keeps the current ones
    league_profile_applied = pyqtSignal(str, bool)

    def __init__(self) -> None:
        """Load settings from the settings file (creating it with defaults if missing).

        Returns:
            None

        """
        super().__init__()
        self._settings = default_settings()
        self._settings = self._load_settings()

    @property
    def settings(self) -> PoEMSettings:
        """Get the current settings.

        Returns:
            PoEMSettings: The current settings object.

        """
        return self._settings

    def _load_settings(self) -> PoEMSettings:
        """Read the settings file, or return defaults if it is missing or invalid.

        A file that isn't YAML (or UTF-8), or doesn't hold a mapping, is backed up before the defaults
        replace it (see `backup_bad_file`); an empty one is just replaced.

        Returns:
            PoEMSettings: Loaded or default settings.

        """
        path = settings_path()
        try:
            raw, problem = _read_settings_file(path)
        except FileNotFoundError:
            logger.info("Settings file not found, creating %s with defaults", path)
            fresh = first_run_settings()
            logger.info("First run: language %s", fresh.gui.language)
            self._persist_quietly(fresh)
            return fresh
        except OSError:
            logger.exception("Error reading settings file; using defaults")
            return default_settings()

        if raw is None:
            if problem is not None:
                return self._replace_bad_file(path, problem)
            logger.warning("Settings file %s is empty; using defaults", path)
            self._persist_quietly(default_settings())
            return default_settings()

        migrated = migrate_legacy(raw)
        sections = {name: _load_section(name, model, migrated.get(name)) for name, model in _SECTIONS.items()}
        loaded = PoEMSettings(
            keys=cast("KeySettings", sections["keys"]),
            logic=cast("LogicSettings", sections["logic"]),
            gui=cast("GuiSettings", sections["gui"]),
            currency=cast("CurrencySettings", sections["currency"]),
        )
        if migrated != raw:
            logger.info("Converted settings from an older version")
            self._persist_quietly(loaded)
        return loaded

    def _replace_bad_file(self, path: Path, reason: str) -> PoEMSettings:
        """Back up a settings file that can't be used, then save and return the defaults.

        If the backup can't be made, the file is left alone for now (the next settings change saves over it).

        Args:
            path (Path): The settings file.
            reason (str): What is wrong with it, for the log.

        Returns:
            PoEMSettings: Default settings.

        """
        backup = backup_bad_file(path)
        if backup is None:
            logger.warning("Settings file %s %s; using defaults", path, reason)
        else:
            logger.warning("Settings file %s %s; saved a copy as %s and using defaults", path, reason, backup)
            self._persist_quietly(default_settings())
        return default_settings()

    def _persist_quietly(self, new_settings: PoEMSettings) -> None:
        """Write settings to disk, logging instead of raising on failure.

        Args:
            new_settings (PoEMSettings): Settings to write.

        Returns:
            None

        """
        try:
            self._write(new_settings)
        except (OSError, YAMLError):
            logger.exception("Could not write settings file %s", settings_path())

    @staticmethod
    def _write(new_settings: PoEMSettings) -> None:
        """Write settings to the settings file (atomically, see `paths.write_text_atomic`).

        Args:
            new_settings (PoEMSettings): Settings to write.

        Returns:
            None

        """
        path = settings_path()
        text = dump(new_settings.model_dump(), sort_keys=False, Dumper=SafeDumper)
        path.parent.mkdir(parents=True, exist_ok=True)
        paths.write_text_atomic(path, text)

    def set_settings(self, new_settings: PoEMSettings) -> None:
        """Validate, save and apply new settings, emitting `settings_changed` for each changed field.

        Args:
            new_settings (PoEMSettings): The new settings.

        Returns:
            None

        """
        old_dump = self._settings.model_dump()
        validated = PoEMSettings(
            **{name: model(**getattr(new_settings, name).model_dump()) for name, model in _SECTIONS.items()},
        )
        self._settings, loaded = with_league_profiles(self._settings, validated)
        self._persist_quietly(self._settings)
        new_dump = self._settings.model_dump()
        for category, fields in new_dump.items():
            old_fields = old_dump.get(category) or {}
            for field_name, new_val in fields.items():
                if old_fields.get(field_name) != new_val:
                    self.settings_changed.emit(f"{category}.{field_name}", new_val)
        if loaded is not None:
            self.league_profile_applied.emit(self._settings.currency.active_league, loaded)

    def update(self, section: str, **changes: object) -> None:
        """Change some fields of one section and save.

        Invalid values raise and leave the settings unchanged.

        Args:
            section (str): Section name: keys, logic, gui or currency.
            **changes (object): Field names and their new values.

        Returns:
            None

        Raises:
            KeyError: If `section` is not a settings section.

        """
        if section not in _SECTIONS:
            raise KeyError(section)
        current = self._settings
        updated_section = _SECTIONS[section](**{**getattr(current, section).model_dump(), **changes})
        parts = {name: getattr(current, name) for name in _SECTIONS}
        parts[section] = updated_section
        self.set_settings(PoEMSettings(**parts))

    def export_shared(self, path: Path) -> None:
        """Save the settings a friend can import (see `SHARED_FIELDS`) to a file.

        Args:
            path (Path): Target file (.yaml, or .json for JSON).

        Returns:
            None

        """
        write_shared(path, self._settings)

    def import_shared(self, path: Path) -> None:
        """Apply the shared settings in a file. A bad file raises `SharedSettingsError` and changes nothing.

        Args:
            path (Path): File to import.

        Returns:
            None

        """
        changes = read_shared(path, self._settings)
        parts = {name: getattr(self._settings, name) for name in _SECTIONS}
        for section, fields in changes.items():
            parts[section] = _SECTIONS[section](**{**parts[section].model_dump(), **fields})
        self.set_settings(PoEMSettings(**parts))
        logger.info("Imported settings from %s: %s", path, {section: sorted(fields) for section, fields in changes.items()})
