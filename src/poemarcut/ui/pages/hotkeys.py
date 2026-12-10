"""The Hotkeys page: key bindings, the reprice key's options, PoEMarcut's own keys and developer mode."""

import logging

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QDoubleSpinBox

from poemarcut.i18n import N_, tr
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
    controls,
    guard_wheel,
    indent,
    key_label,
)

logger = logging.getLogger(__name__)


# (setting, label, hint); the texts are English, marked with N_ and shown through tr.
HOTKEYS = (
    ("copyitem_key", N_("Copy item"), N_("Reads the hovered item's price and currency.")),
    ("rightclick_key", N_("Open price"), N_("Right-clicks the item to open its price dialog.")),
    ("calcprice_key", N_("Reprice"), N_("Pastes the new price, switches currency if needed, and confirms.")),
    ("enter_key", N_("Confirm"), ""),  # hint set by HotkeysPage._update_confirm
    ("stop_key", N_("Pause hotkeys"), N_("Turns the hotkeys off. Switch them back on at the bottom of the sidebar.")),
)
APP_KEYS = frozenset({"stop_key"})  # PoEMarcut's own keys, shown apart from the ones that act in the game


HOTKEYS_SUBTITLE = N_(
    "Hover an item in your shop, then press them in order. Keys only work while Path of Exile 2 is the active window. Click a key to change it."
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
        super().__init__(tr("Hotkeys"), tr(HOTKEYS_SUBTITLE))
        self.guide_button = button(tr("How to use"), on_click=self.open_guide.emit)
        self.header.addWidget(self.guide_button, 0, Qt.AlignmentFlag.AlignTop)
        sm = controller.settings_manager
        lg = sm.settings.logic
        self._sm = sm
        self.section(tr("In the game"))
        keys = Panel()
        app_keys = Panel()
        self.fields: dict[str, HotkeyField] = {}
        self.rows: dict[str, SettingRow] = {}
        for name, label, hint in HOTKEYS:
            field = HotkeyField(getattr(sm.settings.keys, name))
            field.captured.connect(lambda value, n=name: self._save(sm, n, value))
            self.rows[name] = (app_keys if name in APP_KEYS else keys).add_row(tr(label), tr(hint) if hint else "", field)
            self.fields[name] = field
            if name == "calcprice_key":
                self._add_reprice_options(keys, lg.enter_after_calcprice, lg.price_delay, requires_copy=lg.require_copy)
        self.add(keys)
        self._sm = sm

        def save(**changes: object) -> None:
            try:
                sm.update("logic", **changes)
            except ValueError:
                logger.warning("Invalid reprice setting: %s", changes)

        self.enter_toggle.toggled.connect(lambda v: save(enter_after_calcprice=v))
        self.copy_first_toggle.toggled.connect(lambda v: save(require_copy=v))
        self.delay.valueChanged.connect(lambda v: save(price_delay=round(v, 2)))
        self._update_confirm()
        note = Label(
            tr("Each key does one thing in the game, as GGG's third-party rules require, so copy, open and reprice stay separate."),
            size=12,
            color=INK3,
        )
        note.setWordWrap(True)
        note.setContentsMargins(4, 0, 4, 0)
        self.add(note)
        self.section("PoEMarcut")
        self._add_show_window_key(sm, app_keys)
        self.section(tr("At your own risk"))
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
        self.clear_show_window = button(tr("Clear"), on_click=lambda: self._save(sm, "show_window_key", ""))
        self.clear_show_window.setToolTip(tr("Turn the show window key off"))
        self.rows["show_window_key"] = panel.add_row(
            tr("Show PoEMarcut"),
            tr("Brings this window to the front from any app, the game included. Leave it unset if you don't need it."),
            controls(self.clear_show_window, field),
        )
        self.fields["show_window_key"] = field
        self.clear_show_window.setVisible(bool(sm.settings.keys.show_window_key))  # type: ignore[attr-defined]
        self.add(panel)

    def _add_reprice_options(self, panel: Panel, confirms: bool, delay: float, *, requires_copy: bool) -> None:  # noqa: FBT001
        """Add the reprice key's own options under it: copy first, confirm with Enter, and the paste delay.

        Args:
            panel (Panel): The hotkeys panel.
            confirms (bool): Whether the reprice key also presses Enter.
            delay (float): Seconds to wait before pasting.
            requires_copy (bool): Whether the reprice key waits for the copy key.

        Returns:
            None

        """
        keys = self._sm.settings.keys
        self.copy_first_toggle = Toggle(checked=requires_copy)
        # These rows are indented: options of the reprice key.
        self.copy_first_row = indent(
            panel.add_row(
                tr("Only reprice copied items"),
                tr(
                    "{reprice_key} does nothing until {copy_key} has read the item, so it can't lower the wrong item or skip its currency.",
                    reprice_key=key_label(keys.calcprice_key),
                    copy_key=key_label(keys.copyitem_key),
                ),
                self.copy_first_toggle,
            )
        )
        self.enter_toggle = Toggle(checked=confirms)
        self.confirm_row = indent(panel.add_row(tr("Reprice also confirms"), tr("Presses Enter after pasting, so you don't need the Confirm key."), self.enter_toggle))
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
        self.delay_row = indent(panel.add_row(tr("Paste delay"), tr("Wait before pasting. Raise it if prices sometimes don't paste."), self.delay))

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
            self.subtitle.setText(tr("{key} is already used. Pick another key.", key=value.upper()))
            self.subtitle.set_color(DANGER)
            self.fields[name].set_key(keys[name])
            return
        self.subtitle.setText(tr(HOTKEYS_SUBTITLE))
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
        if field == "logic.require_copy":
            self.copy_first_toggle.set_checked_quietly(bool(value))
        if field in {"keys.calcprice_key", "keys.copyitem_key"}:
            keys = self._sm.settings.keys
            self.copy_first_row.hint.setText(
                tr(
                    "{reprice_key} does nothing until {copy_key} has read the item, so it can't lower the wrong item or skip its currency.",
                    reprice_key=key_label(keys.calcprice_key),
                    copy_key=key_label(keys.copyitem_key),
                )
            )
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
            row.hint.setText(tr("Not needed: {key} already presses Enter (\u201cReprice also confirms\u201d is on).", key=key_label(keys.calcprice_key)))
            field.setToolTip(tr("Off while \u201cReprice also confirms\u201d is on."))
        else:
            row.hint.setText(tr("Presses Enter in the price dialog to save the new price."))
            field.setToolTip(tr("Click, then press the new key. Esc cancels."))
        row.hint.setVisible(True)
        field.setEnabled(not f3_confirms)
        row.label.set_color(INK3 if f3_confirms else INK)
        self.rows["calcprice_key"].hint.setText(
            tr("Pastes the new price, switches currency if needed, and confirms.")
            if f3_confirms
            else tr("Pastes the new price and switches currency if needed.")
        )


__all__ = ["APP_KEYS", "HOTKEYS", "HOTKEYS_SUBTITLE", "HotkeysPage"]
