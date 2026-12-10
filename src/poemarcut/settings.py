"""Get and save settings for PoEMarcut.

Settings are pydantic models persisted to ``settings.yaml`` in the app data folder
(see `poemarcut.paths`). Loading is forgiving: unknown keys are ignored and an invalid
section falls back to its defaults, so a hand-edited file never stops the app starting.
"""

import logging
from typing import Any, Literal, cast

from pydantic import BaseModel, Field, ValidationError, field_validator, model_validator
from PyQt6.QtCore import QObject, pyqtSignal
from yaml import SafeDumper, SafeLoader, YAMLError, dump, load
from yaml.nodes import SequenceNode

from poemarcut import constants, paths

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


SETTINGS_FILE = paths.settings_file()

PriceEndings = Literal["exact", "charm", "round"]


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
            msg = "Key cannot be empty"
            raise ValueError(msg)
        return key


class LogicSettings(BaseModel):
    """How F3 works out the new price."""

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
    enter_after_calcprice: bool = Field(
        default=True,
        description="Press Enter after pasting the new price, so F3 also confirms it",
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

    @field_validator("currencies")
    @classmethod
    def validate_currencies(cls, value: list[str]) -> list[str]:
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
            msg = "currencies must contain at least one known merchant currency"
            raise ValueError(msg)
        return known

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


class SettingsManager(QObject):
    """Loads, saves and shares the application settings."""

    # emits ("section.field", new_value) when a setting changes
    settings_changed = pyqtSignal(str, object)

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

    def reload_settings(self) -> PoEMSettings:
        """Reload settings from disk and return them.

        Returns:
            PoEMSettings: The reloaded settings object.

        """
        self._settings = self._load_settings()
        return self._settings

    def _load_settings(self) -> PoEMSettings:
        """Read the settings file, or return defaults if it is missing or invalid.

        Returns:
            PoEMSettings: Loaded or default settings.

        """
        try:
            with SETTINGS_FILE.open(encoding="utf-8") as f:
                raw = load(f, Loader=SafeLoader)
        except FileNotFoundError:
            logger.info("Settings file not found, creating %s with defaults", SETTINGS_FILE)
            self._persist_quietly(default_settings())
            return default_settings()
        except (OSError, YAMLError):
            logger.exception("Error reading settings file; using defaults")
            return default_settings()

        if not isinstance(raw, dict):
            logger.warning("Settings file did not contain a mapping; using defaults")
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
            logger.exception("Could not write settings file %s", SETTINGS_FILE)

    @staticmethod
    def _write(new_settings: PoEMSettings) -> None:
        """Write settings to the settings file.

        Args:
            new_settings (PoEMSettings): Settings to write.

        Returns:
            None

        """
        SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
        with SETTINGS_FILE.open("w", encoding="utf-8") as f:
            dump(new_settings.model_dump(), f, sort_keys=False, Dumper=SafeDumper)

    def set_settings(self, new_settings: PoEMSettings) -> None:
        """Validate, save and apply new settings, emitting `settings_changed` for each changed field.

        Args:
            new_settings (PoEMSettings): The new settings.

        Returns:
            None

        """
        old_dump = self._settings.model_dump()
        self._settings = PoEMSettings(
            **{name: model(**getattr(new_settings, name).model_dump()) for name, model in _SECTIONS.items()},
        )
        self._persist_quietly(self._settings)
        new_dump = self._settings.model_dump()
        for category, fields in new_dump.items():
            old_fields = old_dump.get(category) or {}
            for field_name, new_val in fields.items():
                if old_fields.get(field_name) != new_val:
                    self.settings_changed.emit(f"{category}.{field_name}", new_val)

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


# Module-level shared SettingsManager instance, so signals and state are centralized.
settings_manager = SettingsManager()
