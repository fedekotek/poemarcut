"""Small pop-ups: one near the cursor after a hotkey, and the session summary when quitting.

The hotkey pop-up never takes focus or receives clicks; the summary sits in the screen's corner and a click
closes it.
"""

import time

from PyQt6.QtCore import (
    QEasingCurve,
    QPoint,
    QPointF,
    QPropertyAnimation,
    QRect,
    QRectF,
    Qt,
    QTimer,
    pyqtSignal,
)
from PyQt6.QtGui import (
    QColor,
    QCursor,
    QFont,
    QFontMetricsF,
    QGuiApplication,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPen,
)
from PyQt6.QtWidgets import QWidget

from poemarcut.history import STUCK_AFTER, Stats
from poemarcut.i18n import N_, tr, trn
from poemarcut.keyboard import HotkeyEvent
from poemarcut.ui import theme
from poemarcut.ui.fmt import MINUS, fmt_age, short_name
from poemarcut.ui.stats import fmt_value
from poemarcut.ui.theme import AMBER, DANGER, INK, INK2, INK3, font
from poemarcut.ui.widgets import IconStore, draw_orb

SHOW_MS = 2400
SHOW_MS_MESSAGE = 4500  # warnings need time to read
FADE_MS = 350
MAX_TEXT_W = 420
PAD_X = 14
PAD_Y = 10
COPIED_NAME = 2  # index of the item name in a copy's pieces; it is shortened first when space runs out
SUMMARY_MARGIN = 16  # gap between the quit summary and the screen's corner (above the taskbar)


def times_text(times: int) -> str:
    """Say a count of times in words.

    Args:
        times (int): How many times.

    Returns:
        str: "once", "twice" or e.g. "3 times".

    """
    if times == 1:
        return tr("once")
    return tr("twice") if times == 2 else tr("{n} times", n=times)  # noqa: PLR2004


def lowered_text(times: int) -> str:
    """Say how many times an item has been lowered, for the reprice pop-up.

    Args:
        times (int): Reprices of the item, the current one included.

    Returns:
        str: e.g. "lowered twice", "lowered 3 times", or "" for the first time.

    """
    if times < 2:  # noqa: PLR2004
        return ""
    return tr("lowered {times}", times=times_text(times))


def memory_text(times: int, last_at: float | None, now: float | None = None) -> str:
    """Say what PoEMarcut did to a copied item before, for the copy pop-up.

    Args:
        times (int): Saved reprices of the item (before this copy).
        last_at (float | None): Unix time of the latest one, if known.
        now (float | None): Current Unix time; defaults to the clock.

    Returns:
        str: e.g. "lowered 3 times \u00b7 last 2 d ago", "lowered once \u00b7 5 h ago", or "" for an item never lowered.

    """
    if times < 1:
        return ""
    text = tr("lowered {times}", times=times_text(times))
    if last_at is None:
        return text
    seconds = max(0.0, (time.time() if now is None else now) - last_at)
    ago = fmt_age(seconds)
    if times > 1 and seconds >= 60:  # noqa: PLR2004 - "lowered once \u00b7 last 2 d ago" says "last" twice, "last just now" reads oddly
        ago = tr("last {age}", age=ago)
    return f"{text} \u00b7 {ago}"


def count_style(times: int) -> tuple[QFont, QColor]:
    """Return the font and colour of a "lowered N times" note.

    Amber from `STUCK_AFTER` times, like the History tab's "Repriced most" list: the item may not be selling.

    Args:
        times (int): The count the note shows.

    Returns:
        tuple[QFont, QColor]: Font and colour.

    """
    stuck = times >= STUCK_AFTER
    return font(12.5, QFont.Weight.Medium if stuck else QFont.Weight.Normal), AMBER if stuck else INK3


class Toast(QWidget):
    """Shows one hotkey event for a moment, then fades out."""

    def __init__(self, icons: IconStore) -> None:
        """Create the (hidden) pop-up.

        Args:
            icons (IconStore): Currency icons.

        Returns:
            None

        """
        super().__init__(
            None,
            Qt.WindowType.ToolTip
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowDoesNotAcceptFocus
            | Qt.WindowType.WindowTransparentForInput,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.icons = icons
        self.event: HotkeyEvent | None = None
        self.times_lowered = 0
        self.last_lowered: float | None = None
        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self._fade_out)
        self._fade = QPropertyAnimation(self, b"windowOpacity", self)
        self._fade.setDuration(FADE_MS)
        self._fade.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._fade.finished.connect(self._on_fade_done)

    def show_event(self, event: HotkeyEvent, times_lowered: int = 0, last_lowered: float | None = None) -> None:
        """Show an event near the mouse cursor.

        Args:
            event (HotkeyEvent): What happened.
            times_lowered (int): How many times PoEMarcut has lowered this item: for a reprice this one
                included, for a copy the ones before it.
            last_lowered (float | None): For a copy, when the item was last lowered (Unix time).

        Returns:
            None

        """
        self.event = event
        self.times_lowered = times_lowered
        self.last_lowered = last_lowered
        width, height = self._content_size()
        self.resize(width + 2 * PAD_X + 8, height + 2 * PAD_Y + 10)
        pos = QCursor.pos() + QPoint(18, 22)
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        if screen is not None:
            area = screen.availableGeometry()
            pos.setX(min(max(pos.x(), area.left() + 8), area.right() - self.width() - 8))
            pos.setY(min(max(pos.y(), area.top() + 8), area.bottom() - self.height() - 8))
        self.move(pos)
        self._fade.stop()
        self.setWindowOpacity(1.0)
        self.show()
        self.raise_()
        self.update()
        self._hide_timer.start(SHOW_MS if event.kind in {"repriced", "copied"} else SHOW_MS_MESSAGE)

    def _fade_out(self) -> None:
        """Start fading out.

        Returns:
            None

        """
        self._fade.setStartValue(self.windowOpacity())
        self._fade.setEndValue(0.0)
        self._fade.start()

    def _on_fade_done(self) -> None:
        """Hide once faded out.

        Returns:
            None

        """
        if self.windowOpacity() <= 0.01:  # noqa: PLR2004
            self.hide()

    @staticmethod
    def _amount(price: int | None, currency_id: str | None) -> str:
        """Format a price with its currency, or just the number when the currency is unknown.

        Args:
            price (int | None): Price.
            currency_id (str | None): Currency id.

        Returns:
            str: e.g. "9 Vaal" or "3".

        """
        return f"{price} {short_name(currency_id)}" if currency_id else f"{price}"

    def _parts(self) -> list[tuple[str, str | None, QFont, QColor]]:
        """Return the pieces of a one-line event: (text, currency icon, font, colour).

        Returns:
            list[tuple[str, str | None, QFont, QColor]]: Pieces, drawn left to right with an arrow
            between the first two for reprices.

        """
        ev = self.event
        if ev is None:
            return []
        if ev.kind == "repriced":
            cut = f"{MINUS}{ev.cut_percent:.0f}%" if ev.cut_percent is not None else ""
            if ev.old_currency is None:
                cut = f"{cut}  \u00b7  {tr('currency not copied')}" if cut else tr("currency not copied")
            parts = [
                (self._amount(ev.old_price, ev.old_currency), ev.old_currency, font(13.5, tnum=True), INK2),
                (self._amount(ev.new_price, ev.new_currency), ev.new_currency, font(13.5, QFont.Weight.Medium, tnum=True), INK),
                (cut, None, font(12.5, tnum=True), INK3),
            ]
            times = lowered_text(self.times_lowered)
            if times:
                parts.append((times, None, *count_style(self.times_lowered)))
            return parts
        if ev.kind == "copied":
            parts = [
                (tr("Copied"), None, font(13.5), INK2),
                (self._amount(ev.old_price, ev.old_currency), ev.old_currency, font(13.5, QFont.Weight.Medium, tnum=True), INK),
                (ev.item_name or "", None, font(12.5), INK3),
            ]
            memory = memory_text(self.times_lowered, self.last_lowered)
            if memory:
                parts.append((memory, None, *count_style(self.times_lowered)))
            return parts
        return []

    def _room_after(self, parts: list[tuple[str, str | None, QFont, QColor]], index: int) -> float:
        """Return the width to keep free after a piece, so a long item name gives way to the note after it.

        Args:
            parts (list[tuple[str, str | None, QFont, QColor]]): The pieces, from `_parts`.
            index (int): The piece about to be drawn.

        Returns:
            float: Width of the later pieces and their gaps for a copy's item name, otherwise 0.

        """
        if self.event is None or self.event.kind != "copied" or index != COPIED_NAME:
            return 0.0
        return sum(QFontMetricsF(f).horizontalAdvance(text) + 10 for text, _icon, f, _c in parts[index + 1 :] if text)

    def _content_size(self) -> tuple[int, int]:
        """Measure the content.

        Returns:
            tuple[int, int]: Width and height in pixels.

        """
        ev = self.event
        if ev is None:
            return 0, 0
        parts = self._parts()
        if parts:
            w = 0.0
            for i, (text, icon, f, _c) in enumerate(parts):
                if not text:
                    continue
                w += QFontMetricsF(f).horizontalAdvance(text) + (22 if icon else 0) + (10 if i else 0)
                if ev.kind == "repriced" and i == 0:
                    w += 24  # arrow
            return int(min(w + 4, MAX_TEXT_W + 40)), 26
        f = font(13, QFont.Weight.Medium)
        rect = QFontMetricsF(f).boundingRect(QRectF(0, 0, MAX_TEXT_W, 1000), int(Qt.TextFlag.TextWordWrap), ev.message)
        return int(rect.width()) + 18, max(26, int(rect.height()) + 4)

    def paintEvent(self, _event: QPaintEvent | None) -> None:  # noqa: N802
        """Paint the pop-up.

        Args:
            _event (QPaintEvent | None): Paint event.

        Returns:
            None

        """
        ev = self.event
        if ev is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(4, 4, -4, -6)
        for i in range(4, 0, -1):
            theme.rrect(p, r.adjusted(-i, -i + 2, i, i + 2), 12 + i, theme.shadow(18))
        theme.rrect(p, r, 12, theme.TOAST, theme.TOAST_BORDER)
        cy = r.center().y()
        x = r.left() + PAD_X
        parts = self._parts()
        if parts:
            right = r.right() - PAD_X
            for i, (text, icon, f, color) in enumerate(parts):
                if not text:
                    continue
                if i:
                    x += 10
                if icon:
                    draw_orb(p, self.icons, icon, x + 8, cy, 18)
                    x += 22
                shown = QFontMetricsF(f).elidedText(text, Qt.TextElideMode.ElideRight, max(0.0, right - x - self._room_after(parts, i)))
                x += theme.text(p, x, cy + 5, shown, f, color)
                if ev.kind == "repriced" and i == 0:
                    x += 10
                    p.setPen(QPen(theme.tint(70), 1.3, cap=Qt.PenCapStyle.RoundCap))
                    p.drawLine(QPointF(x, cy), QPointF(x + 14, cy))
                    p.drawLine(QPointF(x + 10, cy - 3.5), QPointF(x + 14, cy))
                    p.drawLine(QPointF(x + 10, cy + 3.5), QPointF(x + 14, cy))
                    x += 14
        else:
            color = DANGER if ev.kind == "error" else AMBER if ev.kind == "warning" else INK2
            text_rect = QRectF(x + 16, r.top() + PAD_Y, r.width() - 2 * PAD_X - 16, r.height() - 2 * PAD_Y)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(color)
            p.drawEllipse(QPointF(x + 4, text_rect.top() + 10), 3.5, 3.5)
            p.setFont(font(13, QFont.Weight.Medium))
            p.setPen(INK)
            p.drawText(text_rect, int(Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), ev.message)
        p.end()


MIN_SHOWN_VALUE = 0.01  # Divine; less than this isn't worth a mention in the quit summary
STRESS = "\x00"  # stands in for the stressed number while a translated sentence is split around it


def stressed(sentence: str, **number: str) -> list[tuple[str, bool]]:
    """Split a translated sentence around its number, so the number can be drawn stressed wherever the language puts it.

    Args:
        sentence (str): The translated sentence, with `STRESS` where the number goes.
        **number (str): The one number to put there, by its placeholder name.

    Returns:
        list[tuple[str, bool]]: Segments and whether each is the number, e.g. [("42", True), (" items lowered", False)].

    """
    (value,) = number.values()
    before, _sep, after = sentence.partition(STRESS)
    return [(text, i == 1) for i, text in enumerate((before, value, after)) if text]


def summary_segments(stats: Stats) -> list[list[tuple[str, bool]]]:
    """Return the pieces of the quit summary, each as text segments and whether to stress them.

    Args:
        stats (Stats): History stats; only the session's numbers are used.

    Returns:
        list[list[tuple[str, bool]]]: e.g. ``[[("42", True), (" items lowered", False)],
        [("1.30 Divine", True), (" given up", False)], [("average cut ", False), ("12%", True)]]``.

    """
    count = stats.session
    pieces = [stressed(trn("{count} item lowered", "{count} items lowered", count, count=STRESS), count=f"{count:,}")]
    if stats.value_cut_session >= MIN_SHOWN_VALUE:
        pieces.append(stressed(tr("{value} given up", value=STRESS), value=fmt_value(stats.value_cut_session)))
    if stats.avg_scope == "session" and stats.avg_cut is not None:
        pieces.append(stressed(tr("average cut {percent}", percent=STRESS), percent=f"{stats.avg_cut:.0f}%"))
    return pieces


def summary_text(stats: Stats) -> str:
    """Sum up the session in one line.

    Args:
        stats (Stats): History stats.

    Returns:
        str: e.g. "This session: 42 items lowered \u00b7 1.30 Divine given up \u00b7 average cut 12%".

    """
    line = " \u00b7 ".join("".join(text for text, _ in piece) for piece in summary_segments(stats))
    return tr("This session: {summary}", summary=line)


class SessionSummary(QWidget):
    """What this session did, shown in the screen's corner for a moment while the app quits. A click closes it."""

    clicked = pyqtSignal()

    TITLE = N_("This session")
    HINT = N_("PoEMarcut is closing \u00b7 click to skip")
    LINE_GAP = 22  # from the title's baseline to the numbers' baseline

    def __init__(self) -> None:
        """Create the (hidden) pop-up.

        Returns:
            None

        """
        super().__init__(
            None,
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowDoesNotAcceptFocus,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.pieces: list[list[tuple[str, bool]]] = []

    @staticmethod
    def _fonts() -> tuple[QFont, QFont, QFont]:
        """Return the title, number and word fonts.

        Returns:
            tuple[QFont, QFont, QFont]: Fonts.

        """
        return font(11.5, QFont.Weight.Medium), font(13.5, QFont.Weight.Medium, tnum=True), font(13.5)

    def _line_width(self) -> float:
        """Measure the line of numbers.

        Returns:
            float: Width in pixels.

        """
        _title, strong, plain = self._fonts()
        sep = QFontMetricsF(plain).horizontalAdvance(" \u00b7 ")
        width = sum(QFontMetricsF(strong if stressed else plain).horizontalAdvance(text) for piece in self.pieces for text, stressed in piece)
        return width + sep * max(0, len(self.pieces) - 1)

    def show_stats(self, stats: Stats, area: QRect) -> None:
        """Show the session's numbers in the bottom-right corner of a screen area.

        Args:
            stats (Stats): History stats.
            area (QRect): Available screen area (without the taskbar), e.g. the one holding the tray.

        Returns:
            None

        """
        self.pieces = summary_segments(stats)
        title, _strong, _plain = self._fonts()
        header = QFontMetricsF(title).horizontalAdvance(tr(self.TITLE)) + 24 + QFontMetricsF(font(11.5)).horizontalAdvance(tr(self.HINT))
        width = int(max(self._line_width(), header)) + 2 * PAD_X + 12
        height = 2 * PAD_Y + self.LINE_GAP + 22
        self.resize(width, height)
        self.move(area.right() + 1 - width - SUMMARY_MARGIN, area.bottom() + 1 - height - SUMMARY_MARGIN)
        self.show()
        self.raise_()
        self.update()

    def mousePressEvent(self, event: QMouseEvent | None) -> None:  # noqa: N802
        """Close now when clicked.

        Args:
            event (QMouseEvent | None): Mouse event.

        Returns:
            None

        """
        if event is not None and event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()

    def paintEvent(self, _event: QPaintEvent | None) -> None:  # noqa: N802
        """Paint the pop-up like the hotkey pop-up: a title line, then the numbers.

        Args:
            _event (QPaintEvent | None): Paint event.

        Returns:
            None

        """
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(4, 4, -4, -6)
        for i in range(4, 0, -1):
            theme.rrect(p, r.adjusted(-i, -i + 2, i, i + 2), 12 + i, theme.shadow(18))
        theme.rrect(p, r, 12, theme.TOAST, theme.TOAST_BORDER)
        title, strong, plain = self._fonts()
        x = r.left() + PAD_X
        top = r.top() + PAD_Y + 12
        theme.text(p, x, top, tr(self.TITLE), title, INK2)
        theme.text(p, r.right() - PAD_X, top, tr(self.HINT), font(11.5), INK3, align="r")
        y = top + self.LINE_GAP
        for i, piece in enumerate(self.pieces):
            if i:
                x += theme.text(p, x, y, " \u00b7 ", plain, INK3)
            for text, stressed in piece:
                x += theme.text(p, x, y, text, strong if stressed else plain, INK if stressed else INK2)
        p.end()
