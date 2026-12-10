"""The Hotkeys page: key bindings, the reprice key's options, PoEMarcut's own keys and developer mode."""

import logging

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QDoubleSpinBox, QHBoxLayout, QWidget

from poemarcut.ui.controller import Controller
from poemarcut.ui.dev_mode import DevModePanel
from poemarcut.ui.pages.base import Page
from poemarcut.ui.theme import DANGER, INK, INK3, font
from poemarcut.ui.widgets import (
    HotkeyField,
    Label,
    Panel,
    SettingRow,
    Toggle,
    button,
    guard_wheel,
    key_label,
)

logger = logging.getLogger(__name__)


HOTKEYS = (
    ("copyitem_key", "Copy item", "Reads the hovered item's price and currency."),
    ("rightclick_key", "Open price", "Right-clicks the item to open its price dialog."),
    ("calcprice_key", "Reprice", "Pastes the new price, switches currency if needed, and confirms."),
    ("enter_key", "Confirm", ""),  # hint set by HotkeysPage._update_confirm
    ("stop_key", "Pause hotkeys", "Turns the hotkeys off. Switch them back on at the bottom of the sidebar."),
)
APP_KEYS = frozenset({"stop_key"})  # PoEMarcut's own keys, shown apart from the ones that act in the game


HOTKEYS_SUBTITLE = (
    "Hover an item in your shop, then press them in order. Keys only work while Path of Exile 2 is the active window. "
    "Click a key to change it."
)


class HotkeysPage(Page):
    """Key bindings, plus how the reprice key confirms and pastes."""

    open_guide = pyqtSignal()

    def __init__(self, controller: Controller) -> None:
        """Create the page.

        Args:
            controller (Controller): App state.

        Returns:
            None

        """
        super().__init__("Hotkeys", HOTKEYS_SUBTITLE)
        self.guide_button = button("How to use", on_click=self.open_guide.emit)
        self.header.addWidget(self.guide_button, 0, Qt.AlignmentFlag.AlignTop)
        sm = controller.settings_manager
        lg = sm.settings.logic
        self.section("In the game")
        keys = Panel()
        app_keys = Panel()
        self.fields: dict[str, HotkeyField] = {}
        self.rows: dict[str, SettingRow] = {}
        for name, label, hint in HOTKEYS:
            field = HotkeyField(getattr(sm.settings.keys, name))
            field.captured.connect(lambda value, n=name: self._save(sm, n, value))
            self.rows[name] = (app_keys if name in APP_KEYS else keys).add_row(label, hint, field)
            self.fields[name] = field
            if name == "calcprice_key":
                self._add_reprice_options(keys, lg.enter_after_calcprice, lg.price_delay)
        self.add(keys)
        self._sm = sm

        def save(**changes: object) -> None:
            try:
                sm.update("logic", **changes)
            except ValueError:
                logger.warning("Invalid reprice setting: %s", changes)

        self.enter_toggle.toggled.connect(lambda v: save(enter_after_calcprice=v))
        self.delay.valueChanged.connect(lambda v: save(price_delay=round(v, 2)))
        self._update_confirm()
        note = Label(
            "Each key does one thing in the game, as GGG's third-party rules require, so copy, open and reprice stay separate.",
            size=12,
            color=INK3,
        )
        note.setWordWrap(True)
        note.setContentsMargins(4, 0, 4, 0)
        self.add(note)
        self.section("PoEMarcut")
        self._add_show_window_key(sm, app_keys)
        self.section("At your own risk")
        self.dev = DevModePanel(controller, lambda value: self._save(sm, "combo_key", value))
        self.fields["combo_key"] = self.dev.key_field  # clash checks and outside changes, like the other keys
        self.add(self.dev)
        self.finish()
        sm.settings_changed.connect(self._on_setting)

    def _add_show_window_key(self, sm: object, panel: Panel) -> None:
        """Add the show window key to the app keys: it doesn't touch the game, so it works anywhere.

        Args:
            sm (object): Settings manager.
            panel (Panel): The panel with PoEMarcut's own keys.

        Returns:
            None

        """
        field = HotkeyField(sm.settings.keys.show_window_key)  # type: ignore[attr-defined]
        field.captured.connect(lambda value: self._save(sm, "show_window_key", value))
        self.clear_show_window = button("Clear", on_click=lambda: self._save(sm, "show_window_key", ""))
        self.clear_show_window.setToolTip("Turn the show window key off")
        controls = QWidget()
        lay = QHBoxLayout(controls)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        lay.addWidget(self.clear_show_window)
        lay.addWidget(field)
        self.rows["show_window_key"] = panel.add_row(
            "Show PoEMarcut",
            "Brings this window to the front from any app, the game included. Leave it unset if you don't need it.",
            controls,
        )
        self.fields["show_window_key"] = field
        self.clear_show_window.setVisible(bool(sm.settings.keys.show_window_key))  # type: ignore[attr-defined]
        self.add(panel)

    def _add_reprice_options(self, panel: Panel, confirms: bool, delay: float) -> None:  # noqa: FBT001
        """Add the reprice key's own options under it: confirm with Enter, and the paste delay.

        Args:
            panel (Panel): The hotkeys panel.
            confirms (bool): Whether the reprice key also presses Enter.
            delay (float): Seconds to wait before pasting.

        Returns:
            None

        """
        self.enter_toggle = Toggle(checked=confirms)
        self.confirm_row = panel.add_row("Reprice also confirms", "Presses Enter after pasting, so you don't need the Confirm key.", self.enter_toggle)
        self.delay = QDoubleSpinBox()
        self.delay.setRange(0.1, 5.0)
        self.delay.setSingleStep(0.05)
        self.delay.setDecimals(2)
        self.delay.setSuffix(" s")
        self.delay.setValue(delay)
        self.delay.setButtonSymbols(QDoubleSpinBox.ButtonSymbols.NoButtons)
        self.delay.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.delay.setFont(font(13, tnum=True))
        self.delay.setFixedWidth(92)
        self.delay.setKeyboardTracking(False)
        guard_wheel(self.delay)
        self.delay_row = panel.add_row("Paste delay", "Wait before pasting. Raise it if prices sometimes don't paste.", self.delay)
        for row in (self.confirm_row, self.delay_row):
            lay = row.layout()
            if lay is not None:
                lay.setContentsMargins(36, 9, 16, 9)  # indented: options of the reprice key

    def _save(self, sm: object, name: str, value: str) -> None:
        """Save a new binding, refusing one that another hotkey already uses.

        Args:
            sm (object): Settings manager.
            name (str): Setting name.
            value (str): New key.

        Returns:
            None

        """
        keys = sm.settings.keys.model_dump()  # type: ignore[attr-defined]
        clash = next((n for n, v in keys.items() if v == value and n != name), None) if value else None
        if clash is not None:
            self.subtitle.setText(f"{value.upper()} is already used. Pick another key.")
            self.subtitle.set_color(DANGER)
            self.fields[name].set_key(keys[name])
            return
        self.subtitle.setText(HOTKEYS_SUBTITLE)
        self.subtitle.set_color(INK3)
        sm.update("keys", **{name: value})  # type: ignore[attr-defined]

    def _on_setting(self, field: str, value: object) -> None:
        """Show bindings changed elsewhere.

        Args:
            field (str): "section.field".
            value (object): New value.

        Returns:
            None

        """
        section, _, name = field.partition(".")
        if section == "keys" and name in self.fields:
            self.fields[name].set_key(str(value))
        if field == "keys.show_window_key":
            self.clear_show_window.setVisible(bool(value))
        if field == "logic.enter_after_calcprice":
            self.enter_toggle.set_checked_quietly(bool(value))
        if field in {"logic.enter_after_calcprice", "keys.calcprice_key"}:
            self._update_confirm()

    def _update_confirm(self) -> None:
        """Turn the Confirm key off while the reprice key already presses Enter.

        Returns:
            None

        """
        keys = self._sm.settings.keys
        f3_confirms = self._sm.settings.logic.enter_after_calcprice
        row = self.rows["enter_key"]
        field = self.fields["enter_key"]
        if f3_confirms:
            row.hint.setText(f"Not needed: {key_label(keys.calcprice_key)} already presses Enter (\u201cReprice also confirms\u201d is on).")
            field.setToolTip("Off while \u201cReprice also confirms\u201d is on.")
        else:
            row.hint.setText("Presses Enter in the price dialog to save the new price.")
            field.setToolTip("Click, then press the new key. Esc cancels.")
        row.hint.setVisible(True)
        field.setEnabled(not f3_confirms)
        row.label.set_color(INK3 if f3_confirms else INK)
        self.rows["calcprice_key"].hint.setText(
            "Pastes the new price, switches currency if needed, and confirms."
            if f3_confirms
            else "Pastes the new price and switches currency if needed."
        )


__all__ = ["APP_KEYS", "HOTKEYS", "HOTKEYS_SUBTITLE", "HotkeysPage"]
