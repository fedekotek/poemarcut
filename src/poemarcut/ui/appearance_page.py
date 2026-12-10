"""The Appearance page: dark or light colours and a mono or gold accent, applied as soon as they change, and the language."""

from PyQt6.QtCore import QPointF, QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QRadialGradient,
)
from PyQt6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from poemarcut import i18n
from poemarcut.i18n import N_, tr, tr_in
from poemarcut.ui import theme
from poemarcut.ui.controller import Controller
from poemarcut.ui.pages import Page
from poemarcut.ui.theme import font, hline, rrect
from poemarcut.ui.widgets import Label, Panel, Segmented, SettingRow, button, controls

THEMES = (("dark", N_("Dark")), ("light", N_("Light")))
ACCENTS = (("mono", N_("Mono")), ("gold", N_("Gold")))
# Each language in its own words, so it can be found whatever language the window is in.
LANGUAGES = tuple((code, i18n.LANGUAGE_NAMES[code]) for code in i18n.LANGUAGES)


class ThemePreview(QWidget):
    """A miniature of the window in the current colours: the sidebar, a panel with a switch, and buttons."""

    W = 248
    H = 132

    def __init__(self) -> None:
        """Create the preview.

        Returns:
            None

        """
        super().__init__()
        self.setFixedSize(self.W, self.H)

    def sizeHint(self) -> QSize:  # noqa: N802
        """Return the preview's size.

        Returns:
            QSize: Its fixed size.

        """
        return QSize(self.W, self.H)

    def paintEvent(self, _event: QPaintEvent | None) -> None:  # noqa: N802, PLR0915
        """Paint the miniature window.

        Args:
            _event (QPaintEvent | None): Paint event.

        Returns:
            None

        """
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(2, 1, -2, -3)
        rrect(p, r.translated(0, 2), 10, theme.shadow(60))
        shape = QPainterPath()
        shape.addRoundedRect(r, 10, 10)
        p.save()
        p.setClipPath(shape)
        p.fillRect(r, theme.WIN)
        glow = QRadialGradient(QPointF(r.center().x(), r.top() - 20), r.width() * 0.7)
        glow.setColorAt(0, theme.sheen(16))
        glow.setColorAt(1, theme.sheen(0))
        p.fillRect(r, QBrush(glow))
        title_h = 20.0
        side = QRectF(r.left(), r.top() + title_h, 66, r.height() - title_h)
        p.fillRect(side, theme.SHADE)
        p.restore()

        # Title bar: the mark and two window buttons.
        mark = QRectF(r.left() + 8, r.top() + 5.5, 9, 9)
        g = QLinearGradient(0, mark.top(), 0, mark.bottom())
        g.setColorAt(0, theme.MARK_TOP)
        g.setColorAt(1, theme.MARK_BOTTOM)
        rrect(p, mark, 2.5, QBrush(g))
        self._bar(p, r.left() + 22, r.top() + 10, 34, 3.2, theme.INK)
        for i in range(2):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(theme.INK3)
            p.drawEllipse(QPointF(r.right() - 10 - i * 10, r.top() + 10), 1.6, 1.6)
        hline(p, r.left(), r.right(), r.top() + title_h - 0.5)
        p.setPen(theme.HAIR)
        p.drawLine(QPointF(side.right() + 0.5, side.top()), QPointF(side.right() + 0.5, side.bottom()))

        # Sidebar: three pages, the second selected.
        for i, width in enumerate((30.0, 24.0, 34.0)):
            item = QRectF(side.left() + 5, side.top() + 7 + i * 17, side.width() - 10, 14)
            selected = i == 1
            if selected:
                rrect(p, item, 4, theme.tint(14), theme.HAIR)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(theme.ACCENT_TEXT if selected else theme.INK3)
            p.drawEllipse(QPointF(item.left() + 7, item.center().y()), 2.4, 2.4)
            self._bar(p, item.left() + 13, item.center().y(), width, 3, theme.INK if selected else theme.INK2)
        card = QRectF(side.left() + 5, side.bottom() - 21, side.width() - 10, 16)
        rrect(p, card, 4, theme.tint(8), theme.HAIR)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(theme.LIVE)
        p.drawEllipse(QPointF(card.left() + 7, card.center().y()), 2, 2)
        self._bar(p, card.left() + 13, card.center().y(), 28, 3, theme.INK2)

        # Content: a heading, a panel with a switch, and the two kinds of button.
        left = side.right() + 10
        right = r.right() - 10
        self._bar(p, left, r.top() + title_h + 12, 52, 4.5, theme.INK)
        self._bar(p, left, r.top() + title_h + 21, 78, 3, theme.INK3)
        box = QRectF(left, r.top() + title_h + 30, right - left, 40)
        theme.panel(p, box)
        self._bar(p, box.left() + 9, box.top() + 14, 44, 3.2, theme.INK)
        self._bar(p, box.left() + 9, box.top() + 23, 70, 3, theme.INK3)
        self._bar(p, box.left() + 9, box.top() + 30, 52, 3, theme.INK3)
        track = QRectF(box.right() - 30, box.center().y() - 6.5, 22, 13)
        rrect(p, track, 6.5, theme.ACCENT)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(theme.KNOB_ON)
        p.drawEllipse(QPointF(track.right() - 6.5, track.center().y()), 4.6, 4.6)
        f = font(9, QFont.Weight.Medium, track=0)
        y = box.bottom() + 8
        primary = QRectF(right - 50, y, 50, 18)
        rrect(p, primary, 5, theme.ACCENT)
        theme.text(p, primary.center().x(), primary.top() + 12.5, tr("Save"), f, theme.ON_ACCENT, "c")
        secondary = QRectF(primary.left() - 56, y, 50, 18)
        bg = QLinearGradient(0, secondary.top(), 0, secondary.bottom())
        bg.setColorAt(0, theme.BTN_TOP)
        bg.setColorAt(1, theme.BTN_BOTTOM)
        rrect(p, secondary, 5, QBrush(bg), theme.BTN_BORDER)
        theme.text(p, secondary.center().x(), secondary.top() + 12.5, tr("Cancel"), f, theme.INK, "c")

        rrect(p, r, 10, None, theme.HAIR2)
        p.end()

    @staticmethod
    def _bar(p: QPainter, x: float, cy: float, width: float, height: float, color: QColor) -> None:  # noqa: PLR0913, PLR0917
        """Paint a rounded bar that stands in for a line of text.

        Args:
            p (QPainter): Painter.
            x (float): Left edge.
            cy (float): Vertical centre.
            width (float): Length.
            height (float): Thickness.
            color (QColor): Colour.

        Returns:
            None

        """
        rrect(p, QRectF(x, cy - height / 2, width, height), height / 2, color)


class AppearancePage(Page):
    """Dark or light, mono or gold, saved and applied to the whole app at once; and the language, after a restart."""

    restart_requested = pyqtSignal()  # "Restart now" after a language change; MainWindow restarts the app

    def __init__(self, controller: Controller) -> None:
        """Create the page.

        Args:
            controller (Controller): App state.

        Returns:
            None

        """
        super().__init__(tr("Appearance"), tr("How PoEMarcut looks. Colours change right away."))
        self._sm = controller.settings_manager
        g = self._sm.settings.gui
        panel = Panel()
        self.theme = Segmented([(value, tr(label)) for value, label in THEMES], g.theme)
        self.accent = Segmented([(value, tr(label)) for value, label in ACCENTS], g.accent)
        self.rows: dict[str, SettingRow] = {}
        self.rows["theme"] = panel.add_row(
            tr("Theme"),
            tr("Dark is easy on the eyes next to the game. Light reads better in a bright room."),
            self.theme,
        )
        self.rows["accent"] = panel.add_row(
            tr("Accent"),
            tr("Mono keeps everything black and white. Gold marks buttons, switches and the page you're on."),
            self.accent,
        )
        self.preview = ThemePreview()
        panel.add(self._preview_row(self.preview))
        self.add(panel)
        self._add_language_row()
        self.finish()
        self.theme.changed.connect(lambda v: self._sm.update("gui", theme=v))
        self.accent.changed.connect(lambda v: self._sm.update("gui", accent=v))
        self._sm.settings_changed.connect(self._on_setting)

    def _add_language_row(self) -> None:
        """Add the language switch, with a "Restart now" button that shows once the language differs from the one in use.

        Returns:
            None

        """
        panel = Panel()
        self.language = Segmented(LANGUAGES, self._sm.settings.gui.language)
        self.restart_button = button(tr("Restart now"), primary=True, on_click=self.restart_requested.emit)
        self.rows["language"] = panel.add_row(tr("Language"), "", controls(self.restart_button, self.language))
        self.rows["language"].hint.setVisible(True)
        self.add(panel)
        self.language.changed.connect(lambda v: self._sm.update("gui", language=v))
        self._show_language()

    def _show_language(self) -> None:
        """Show the saved language, and offer a restart while it isn't the one the window is in.

        The restart hint and button speak the chosen language: that's the one the user just said they read.

        Returns:
            None

        """
        chosen = self._sm.settings.gui.language
        self.language.set_value(chosen)
        pending = chosen != i18n.language()
        hint = self.rows["language"].hint
        if pending:
            hint.setText(tr_in(chosen, "Restart PoEMarcut to switch the language."))
            self.restart_button.setText(tr_in(chosen, "Restart now"))
        else:
            hint.setText(tr("For the window, pop-ups and messages. Takes effect after a restart."))
        self.restart_button.setVisible(pending)

    @staticmethod
    def _preview_row(preview: ThemePreview) -> QWidget:
        """Build the row that shows the preview, its label and hint centred beside it.

        Args:
            preview (ThemePreview): The preview.

        Returns:
            QWidget: The row.

        """
        row = QWidget()
        lay = QHBoxLayout(row)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(24)
        texts = QVBoxLayout()
        texts.setSpacing(2)
        texts.addStretch(1)
        texts.addWidget(Label(tr("Preview"), size=13, weight=QFont.Weight.Medium))
        hint = Label(
            tr("The accent colours primary buttons, switches, the selected page, focus rings and the Guide's current step."),
            size=12,
            color=theme.INK3,
        )
        hint.setWordWrap(True)
        texts.addWidget(hint)
        texts.addStretch(1)
        lay.addLayout(texts, 1)
        lay.addWidget(preview, 0, Qt.AlignmentFlag.AlignVCenter)
        return row

    def _on_setting(self, field: str, _value: object) -> None:
        """Apply a new theme or accent, wherever it was changed from, and show a language change.

        Args:
            field (str): "section.field".
            _value (object): New value.

        Returns:
            None

        """
        if field == "gui.language":
            self._show_language()
            return
        if field not in {"gui.theme", "gui.accent"}:
            return
        g = self._sm.settings.gui
        self.theme.set_value(g.theme)
        self.accent.set_value(g.accent)
        theme.apply(g.theme, g.accent)


__all__ = ["AppearancePage", "ThemePreview"]
