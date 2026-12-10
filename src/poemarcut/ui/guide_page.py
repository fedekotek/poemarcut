"""The Guide page: the four presses per item, with a painted illustration of each and live progress.

The page only shows things: it never sends keys to the game and runs no timers (GGG's third-party policy).
"""

from dataclasses import dataclass

from PyQt6.QtCore import QPointF, QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QLinearGradient,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QPolygonF,
    QResizeEvent,
)
from PyQt6.QtWidgets import QBoxLayout, QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget

from poemarcut.keyboard import HotkeyEvent, currency_name
from poemarcut.ui import theme
from poemarcut.ui.controller import Controller
from poemarcut.ui.fmt import MINUS, short_name
from poemarcut.ui.pages import Page
from poemarcut.ui.theme import (
    AMBER,
    FIELD,
    HAIR,
    HAIR2,
    INK,
    INK2,
    INK3,
    LIVE,
    font,
    hline,
)
from poemarcut.ui.widgets import (
    IconStore,
    Label,
    Panel,
    button,
    draw_chevron,
    draw_keycap,
    draw_orb,
)

STEPS = 4
LIST_W = 212  # width of the step list beside the illustration
NARROW_W = 600  # below this page width the step list goes under the illustration
SCENE_W = 360.0  # the illustrations are drawn on this canvas, then scaled to fit
SCENE_H = 226.0
ITEM_NAME = "Hate Corona"
GOLD = QColor("#d8b45a")  # the hovered item's frame
SELECTION = QColor(96, 140, 255, 120)  # selected text in the price box


@dataclass(frozen=True)
class Example:
    """The price shown in the illustrations: the user's own settings and prices when known.

    Attributes:
        item: Item name.
        price: Listed price.
        currency: Listed currency id.
        new_price: Price after the reprice key.
        new_currency: Currency after the reprice key.
        cut: Real value cut, in percent.

    """

    item: str
    price: int
    currency: str
    new_price: int
    new_currency: str
    cut: float


FALLBACK = Example(ITEM_NAME, 1, "chaos", 94, "exalted", 10.3)


@dataclass(frozen=True)
class Step:
    """Texts for one step.

    Attributes:
        title: Short name in the step list.
        sub: Line under it.
        key: Key shown on the right of the list row ("" for none).
        heading: Heading above the illustration.
        caption: What to do and what happens.

    """

    title: str
    sub: str
    key: str
    heading: str
    caption: str


def keycap_width(label: str) -> float:
    """Return the width draw_keycap gives a label.

    Args:
        label (str): Key label.

    Returns:
        float: Width in pixels.

    """
    return max(26.0, QFontMetricsF(font(11, QFont.Weight.Medium, track=0)).horizontalAdvance(label) + 14.0)


def draw_big_key(p: QPainter, cx: float, cy: float, label: str, scale: float = 1.7, *, pressed: bool = False) -> None:  # noqa: PLR0913
    """Draw an enlarged key cap centred at (cx, cy), with a soft ring when pressed.

    Args:
        p (QPainter): Painter.
        cx (float): Centre x.
        cy (float): Centre y.
        label (str): Key label.
        scale (float): Size relative to a normal key cap.
        pressed (bool): Draw the ring.

    Returns:
        None

    """
    w = keycap_width(label)
    p.save()
    p.translate(cx, cy)
    p.scale(scale, scale)
    if pressed:
        ring = QColor(LIVE)
        ring.setAlpha(34)
        theme.rrect(p, QRectF(-w / 2 - 4, -15, w + 8, 31), 9, None, ring)
    draw_keycap(p, -w / 2, -11, label)
    p.restore()


def draw_cursor(p: QPainter, x: float, y: float, color: QColor = INK, size: float = 1.0) -> None:
    """Draw a mouse pointer with its tip at (x, y).

    Args:
        p (QPainter): Painter.
        x (float): Tip x.
        y (float): Tip y.
        color (QColor): Fill.
        size (float): Scale (1 is 17 px tall).

    Returns:
        None

    """
    pts = [(0, 0), (0, 15), (3.8, 11.4), (6.4, 17), (8.8, 15.9), (6.3, 10.6), (11, 10.6)]
    poly = QPolygonF([QPointF(x + a * size, y + b * size) for a, b in pts])
    p.setPen(QPen(QColor(0, 0, 0, 230), 1.1, join=Qt.PenJoinStyle.RoundJoin))
    p.setBrush(color)
    p.drawPolygon(poly)


def draw_mouse(p: QPainter, cx: float, cy: float) -> None:
    """Draw a small mouse with its right button lit (right-click).

    Args:
        p (QPainter): Painter.
        cx (float): Centre x.
        cy (float): Centre y.

    Returns:
        None

    """
    body = QRectF(cx - 15, cy - 22, 30, 44)
    path = QPainterPath()
    path.addRoundedRect(body, 15, 15)
    right = QPainterPath()
    right.addRect(QRectF(cx, cy - 22, 15, 18))
    lit = QColor(LIVE)
    lit.setAlpha(70)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#1a1a1d"))
    p.drawPath(path)
    p.setBrush(lit)
    p.drawPath(path.intersected(right))
    p.setPen(QPen(QColor(255, 255, 255, 60), 1.2))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(path)
    p.drawLine(QPointF(cx - 15, cy - 4), QPointF(cx + 15, cy - 4))
    p.drawLine(QPointF(cx, cy - 22), QPointF(cx, cy - 4))


def draw_arrow_down(p: QPainter, cx: float, y1: float, y2: float) -> None:
    """Draw a thin downward arrow.

    Args:
        p (QPainter): Painter.
        cx (float): x.
        y1 (float): Top.
        y2 (float): Tip.

    Returns:
        None

    """
    p.setPen(QPen(INK3, 1.2, cap=Qt.PenCapStyle.RoundCap, join=Qt.PenJoinStyle.RoundJoin))
    p.drawLine(QPointF(cx, y1), QPointF(cx, y2))
    p.drawPolyline([QPointF(cx - 3.5, y2 - 4), QPointF(cx, y2), QPointF(cx + 3.5, y2 - 4)])


# Items in the painted shop: column, row, width, height (in cells) and a tint.
SHOP_ITEMS = (
    (0, 0, 2, 3, QColor("#6c8cff")),
    (2, 0, 1, 1, QColor("#9a9aa0")),
    (3, 0, 1, 2, QColor("#9a9aa0")),
    (4, 0, 2, 2, QColor("#6c8cff")),
    (0, 3, 1, 1, QColor("#9a9aa0")),
    (0, 4, 2, 2, QColor("#d8b45a")),
    (4, 2, 2, 3, QColor("#9a9aa0")),
    (2, 4, 1, 2, QColor("#6c8cff")),
    (3, 5, 1, 1, QColor("#9a9aa0")),
    (5, 5, 1, 1, QColor("#6c8cff")),
)
HOVERED = (2, 2, 2, 2)  # the item the guide points at


def draw_shop(p: QPainter, x: float, y: float, *, dim: bool = False) -> QPointF:
    """Draw a stylized merchant tab with one hovered item and the pointer over it.

    Args:
        p (QPainter): Painter.
        x (float): Left.
        y (float): Top.
        dim (bool): Fade it (the action is elsewhere).

    Returns:
        QPointF: Centre of the hovered item.

    """
    cell = 24.0
    p.save()
    if dim:
        p.setOpacity(0.45)
    theme.rrect(p, QRectF(x, y, 172, 196), 9, QColor("#0d0d0f"), HAIR2)
    theme.text(p, x + 12, y + 19, "Shop", font(11, QFont.Weight.Medium), INK2)
    theme.text(p, x + 160, y + 19, "Merchant tab", font(10.5), INK3, "r")
    hline(p, x, x + 172, y + 28, HAIR)
    gx, gy = x + 14, y + 38
    p.setPen(QPen(QColor(255, 255, 255, 9), 1))
    for i in range(7):
        p.drawLine(QPointF(gx + i * cell, gy), QPointF(gx + i * cell, gy + 6 * cell))
        p.drawLine(QPointF(gx, gy + i * cell), QPointF(gx + 6 * cell, gy + i * cell))
    for col, row, w, h, tint in SHOP_ITEMS:
        r = QRectF(gx + col * cell, gy + row * cell, w * cell, h * cell).adjusted(2.5, 2.5, -2.5, -2.5)
        fill, edge = QColor(tint), QColor(tint)
        fill.setAlpha(26)
        edge.setAlpha(70)
        theme.rrect(p, r, 4, fill, edge)
    col, row, w, h = HOVERED
    r = QRectF(gx + col * cell, gy + row * cell, w * cell, h * cell).adjusted(2.5, 2.5, -2.5, -2.5)
    glow = QColor(GOLD)
    glow.setAlpha(40)
    theme.rrect(p, r.adjusted(-3, -3, 3, 3), 7, None, glow)
    g = QLinearGradient(r.topLeft(), r.bottomRight())
    top, bottom = QColor(GOLD), QColor(GOLD)
    top.setAlpha(70)
    bottom.setAlpha(26)
    g.setColorAt(0, top)
    g.setColorAt(1, bottom)
    theme.rrect(p, r, 4, g, GOLD)
    p.restore()
    centre = r.center()
    draw_cursor(p, centre.x() + 2, centre.y() + 1)
    return centre


def draw_tooltip(p: QPainter, icons: IconStore | None, x: float, y: float, ex: Example) -> None:
    """Draw the hovered item's tooltip with its price note.

    Args:
        p (QPainter): Painter.
        icons (IconStore | None): Currency icons.
        x (float): Left.
        y (float): Top.
        ex (Example): Item and price.

    Returns:
        None

    """
    w = 164.0
    theme.rrect(p, QRectF(x, y + 2, w, 132), 10, QColor(0, 0, 0, 110))
    theme.rrect(p, QRectF(x, y, w, 132), 10, QColor("#141417"), HAIR2)
    theme.text(p, x + 12, y + 22, ex.item, font(12.5, QFont.Weight.Medium), GOLD)
    theme.text(p, x + 12, y + 37, "Rare helmet", font(11), INK3)
    hline(p, x + 1, x + w - 1, y + 46, HAIR)
    theme.text(p, x + 12, y + 63, "+62 to maximum Life", font(11), INK2)
    theme.text(p, x + 12, y + 79, "+28% to Fire Resistance", font(11), INK2)
    hline(p, x + 1, x + w - 1, y + 90, HAIR)
    band = QColor(GOLD)
    band.setAlpha(22)
    theme.rrect(p, QRectF(x + 6, y + 97, w - 12, 28), 6, band)
    draw_orb(p, icons, ex.currency, x + 21, y + 111, 18)
    adv = theme.text(p, x + 35, y + 115, "~price", font(11), INK3)
    f_price = font(11.5, QFont.Weight.Medium)
    price = f"{ex.price} {currency_name(ex.currency)}"
    if QFontMetricsF(f_price).horizontalAdvance(price) > w - 12 - 39 - adv - 4:
        price = f"{ex.price} {short_name(ex.currency)}"
    theme.text(p, x + 39 + adv, y + 115, price, f_price, INK)


def draw_chip(p: QPainter, icons: IconStore | None, cx: float, cy: float, label: str, amount: tuple[int, str]) -> float:  # noqa: PLR0913, PLR0917
    """Draw a green pill centred at (cx, cy): a dot, a label, a currency icon and an amount.

    Args:
        p (QPainter): Painter.
        icons (IconStore | None): Currency icons.
        cx (float): Centre x.
        cy (float): Centre y.
        label (str): e.g. "Copied".
        amount (tuple[int, str]): Price and currency id.

    Returns:
        float: The pill's width.

    """
    f_label, f_amount = font(11.5), font(11.5, QFont.Weight.Medium)
    text = f"{amount[0]} {short_name(amount[1])}"
    w = 14 + 6 + 7 + QFontMetricsF(f_label).horizontalAdvance(label) + 10 + 16 + 5 + QFontMetricsF(f_amount).horizontalAdvance(text) + 14
    left = cx - w / 2
    fill, edge = QColor(LIVE), QColor(LIVE)
    fill.setAlpha(22)
    edge.setAlpha(80)
    theme.rrect(p, QRectF(left, cy - 15, w, 30), 15, fill, edge)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(LIVE)
    p.drawEllipse(QPointF(left + 17, cy), 3, 3)
    x = left + 27
    x += theme.text(p, x, cy + 4, label, f_label, INK2) + 10
    draw_orb(p, icons, amount[1], x + 8, cy, 17)
    theme.text(p, x + 21, cy + 4, text, f_amount, INK)
    return w


def draw_dialog(  # noqa: PLR0913
    p: QPainter,
    icons: IconStore | None,
    r: QRectF,
    amount: tuple[int, str],
    *,
    selected: bool,
    changed: bool = False,
    confirm_lit: bool = False,
) -> None:
    """Draw a simple price dialog: a number box, a currency box and a confirm button.

    Args:
        p (QPainter): Painter.
        icons (IconStore | None): Currency icons.
        r (QRectF): Dialog rectangle.
        amount (tuple[int, str]): Price and currency id shown.
        selected (bool): The number is selected (as when the dialog opens).
        changed (bool): Tint the boxes green (just set by the reprice key).
        confirm_lit (bool): Light the confirm button (pressed).

    Returns:
        None

    """
    x, y, w = r.x(), r.y(), r.width()
    theme.rrect(p, r.translated(0, 3), 11, QColor(0, 0, 0, 120))
    theme.rrect(p, r, 11, QColor("#141417"), HAIR2)
    theme.text(p, x + 14, y + 23, "Set price", font(12, QFont.Weight.Medium), INK)
    hline(p, x + 1, x + w - 1, y + 35, HAIR)
    edge = QColor(LIVE) if changed else HAIR2
    if changed:
        edge.setAlpha(150)
    theme.text(p, x + 14, y + 54, "Price", font(10.5), INK3)
    theme.text(p, x + 78, y + 54, "Currency", font(10.5), INK3)
    box = QRectF(x + 14, y + 61, 56, 30)
    theme.rrect(p, box, 6, FIELD, edge)
    f_num = font(13.5, QFont.Weight.Medium, tnum=True)
    num = str(amount[0])
    adv = QFontMetricsF(f_num).horizontalAdvance(num)
    if selected:
        theme.rrect(p, QRectF(box.x() + 9, box.y() + 7, adv + 4, 16), 2, SELECTION)
    theme.text(p, box.x() + 11, box.y() + 20, num, f_num, INK)
    combo = QRectF(x + 78, y + 61, w - 92, 30)
    theme.rrect(p, combo, 6, FIELD, edge)
    draw_orb(p, icons, amount[1], combo.x() + 17, combo.center().y(), 18)
    name = currency_name(amount[1])
    f_name = font(11.5)
    room = combo.width() - 34 - 22
    if QFontMetricsF(f_name).horizontalAdvance(name) > room:
        name = short_name(amount[1])
    theme.text(p, combo.x() + 31, combo.center().y() + 4, name, f_name, INK)
    draw_chevron(p, combo.right() - 13, combo.center().y(), INK3, 3)
    btn = QRectF(x + w - 14 - 76, y + 106, 76, 26)
    if confirm_lit:
        theme.rrect(p, btn, 7, INK)
        theme.text(p, btn.center().x(), btn.y() + 17, "Confirm", font(11.5, QFont.Weight.Medium), QColor("#111"), "c")
    else:
        theme.rrect(p, btn, 7, QColor(255, 255, 255, 10), HAIR2)
        theme.text(p, btn.center().x(), btn.y() + 17, "Confirm", font(11.5, QFont.Weight.Medium), INK2, "c")


class GuideScene(QWidget):
    """The illustration of the current step, drawn on a fixed canvas and scaled to fit."""

    PAD = 14

    def __init__(self, page: "GuidePage") -> None:
        """Create the scene.

        Args:
            page (GuidePage): The guide (current step, keys and example).

        Returns:
            None

        """
        super().__init__()
        self.page = page
        self.max_scale = 1.3  # lower when stacked, so Back/Next stay in view
        policy = QSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)

    def hasHeightForWidth(self) -> bool:  # noqa: N802
        """Say the height follows the width (the canvas keeps its shape).

        Returns:
            bool: True.

        """
        return True

    def heightForWidth(self, width: int) -> int:  # noqa: N802
        """Return the height that shows the canvas at this width.

        Args:
            width (int): Width.

        Returns:
            int: Height.

        """
        return int(SCENE_H * min((width - 2 * self.PAD) / SCENE_W, self.max_scale) + 2 * self.PAD)

    def sizeHint(self) -> QSize:  # noqa: N802
        """Return the preferred size.

        Returns:
            QSize: Size.

        """
        return QSize(400, self.heightForWidth(400))

    def paintEvent(self, _event: QPaintEvent | None) -> None:  # noqa: N802
        """Paint the current step's illustration.

        Args:
            _event (QPaintEvent | None): Paint event.

        Returns:
            None

        """
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        stage = QRectF(self.rect())
        theme.rrect(p, stage, 10, QColor("#0c0c0e"), HAIR)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 9))
        step = 16
        for gx in range(step, int(stage.width()), step):  # faint dot grid
            for gy in range(step, int(stage.height()), step):
                p.drawEllipse(QPointF(gx, gy), 0.7, 0.7)
        pad = self.PAD
        s = min((self.width() - 2 * pad) / SCENE_W, (self.height() - 2 * pad) / SCENE_H, self.max_scale)
        p.translate((self.width() - SCENE_W * s) / 2, (self.height() - SCENE_H * s) / 2)
        p.scale(s, s)
        self.paint_step(p, self.page.current)
        p.end()

    def paint_step(self, p: QPainter, step: int) -> None:
        """Paint one step on the canvas.

        Args:
            p (QPainter): Painter, scaled to the canvas.
            step (int): Step index (0-3).

        Returns:
            None

        """
        page = self.page
        ex = page.example()
        icons = page.c.icons
        old = (ex.price, ex.currency)
        new = (ex.new_price, ex.new_currency)
        if step == 0:
            draw_shop(p, 4, 15)
            draw_tooltip(p, icons, 192, 40, ex)
        elif step == 1:
            draw_shop(p, 4, 15, dim=True)
            cx = 272.0
            draw_big_key(p, cx, 62, page.key_or("copyitem_key", "Copy"), pressed=True)
            draw_arrow_down(p, cx, 96, 116)
            draw_chip(p, icons, cx, 140, "Copied", old)
            theme.text(p, cx, 178, f"from {ex.item}", font(11), INK2, "c")
            theme.text(p, cx, 196, "Nothing changes in the game", font(11), INK3, "c")
        elif step == 2:  # noqa: PLR2004
            cx = 72.0
            draw_big_key(p, cx, 62, page.key_or("rightclick_key", "Open"), pressed=True)
            theme.text(p, cx, 112, "or right-click", font(11), INK3, "c")
            draw_mouse(p, cx, 154)
            draw_dialog(p, icons, QRectF(148, 44, 208, 142), old, selected=True)
        else:
            cx = 72.0
            draw_big_key(p, cx, 62, page.key_or("calcprice_key", "Reprice"), pressed=True)
            if page.confirms():
                theme.text(p, cx, 112, "sets the price", font(11), INK3, "c")
                theme.text(p, cx, 128, "and confirms", font(11), INK3, "c")
            else:
                theme.text(p, cx, 112, "then", font(11), INK3, "c")
                draw_big_key(p, cx, 140, page.key_or("enter_key", "Confirm"), 1.25)
                theme.text(p, cx, 176, "to confirm", font(11), INK3, "c")
            draw_dialog(p, icons, QRectF(148, 26, 208, 142), new, selected=False, changed=True, confirm_lit=True)
            self._paint_result(p, 252, 194, ex)

    def _paint_result(self, p: QPainter, cx: float, cy: float, ex: Example) -> None:
        """Paint "1 Chaos -> 94 Exalted  -10%" centred at (cx, cy).

        Args:
            p (QPainter): Painter.
            cx (float): Centre x.
            cy (float): Centre y.
            ex (Example): The reprice.

        Returns:
            None

        """
        icons = self.page.c.icons
        f, fb = font(11.5), font(11.5, QFont.Weight.Medium)
        old = f"{ex.price} {short_name(ex.currency)}"
        new = f"{ex.new_price} {short_name(ex.new_currency)}"
        cut = f"{MINUS}{ex.cut:.0f}%"
        fm, fmb = QFontMetricsF(f), QFontMetricsF(fb)
        f_tag = font(10.5, QFont.Weight.Medium, track=0)
        tag_w = QFontMetricsF(f_tag).horizontalAdvance(cut) + 12
        w = 20 + fm.horizontalAdvance(old) + 24 + 20 + fmb.horizontalAdvance(new) + 10 + tag_w
        x = cx - w / 2
        draw_orb(p, icons, ex.currency, x + 8, cy, 17)
        x += 20 + theme.text(p, x + 20, cy + 4, old, f, INK2)
        theme.text(p, x + 12, cy + 4, "→", f, INK3, "c")
        x += 24
        draw_orb(p, icons, ex.new_currency, x + 8, cy, 17)
        x += 20 + theme.text(p, x + 20, cy + 4, new, fb, INK)
        theme.tag(p, x + 10, cy, cut, LIVE)


class StepList(QWidget):
    """The four steps: number, title, key; the current one highlighted, done ones ticked. Click to go to one."""

    ROW_H = 60
    PAD = 8

    def __init__(self, page: "GuidePage") -> None:
        """Create the list.

        Args:
            page (GuidePage): The guide.

        Returns:
            None

        """
        super().__init__()
        self.page = page
        self.setMouseTracking(True)
        self.setFixedHeight(2 * self.PAD + STEPS * self.ROW_H)
        self._hover: int | None = None

    def row_rect(self, index: int) -> QRectF:
        """Return a step's row rectangle.

        Args:
            index (int): Step index.

        Returns:
            QRectF: Row.

        """
        return QRectF(6, self.PAD + index * self.ROW_H, self.width() - 12, self.ROW_H)

    def _index_at(self, pos: QPointF) -> int | None:
        """Return the step under a point.

        Args:
            pos (QPointF): Point.

        Returns:
            int | None: Step index, or None.

        """
        return next((i for i in range(STEPS) if self.row_rect(i).contains(pos)), None)

    def mouseMoveEvent(self, event: QMouseEvent | None) -> None:  # noqa: N802
        """Track the hovered step.

        Args:
            event (QMouseEvent | None): Mouse event.

        Returns:
            None

        """
        if event is None:
            return
        hover = self._index_at(event.position())
        if hover != self._hover:
            self._hover = hover
            self.setCursor(Qt.CursorShape.PointingHandCursor if hover is not None else Qt.CursorShape.ArrowCursor)
            self.update()

    def leaveEvent(self, _event: object) -> None:  # noqa: N802
        """Clear the hover.

        Args:
            _event (object): Leave event.

        Returns:
            None

        """
        self._hover = None
        self.unsetCursor()
        self.update()

    def mousePressEvent(self, event: QMouseEvent | None) -> None:  # noqa: N802
        """Go to the clicked step.

        Args:
            event (QMouseEvent | None): Mouse event.

        Returns:
            None

        """
        if event is None or event.button() != Qt.MouseButton.LeftButton:
            return
        index = self._index_at(event.position())
        if index is not None:
            self.page.go(index)

    def paintEvent(self, _event: QPaintEvent | None) -> None:  # noqa: N802
        """Paint the steps.

        Args:
            _event (QPaintEvent | None): Paint event.

        Returns:
            None

        """
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        theme.panel(p, QRectF(self.rect()))
        steps = self.page.steps()
        current, done = self.page.current, self.page.done
        cx = 30.0
        for i in range(STEPS - 1):  # connectors between the numbers
            y1 = self.row_rect(i).center().y() + 14
            y2 = self.row_rect(i + 1).center().y() - 14
            color = QColor(LIVE) if i in done and i + 1 in done else QColor(HAIR2)
            if i in done and i + 1 in done:
                color.setAlpha(110)
            p.setPen(QPen(color, 1.2))
            p.drawLine(QPointF(cx, y1), QPointF(cx, y2))
        for i, step in enumerate(steps):
            r = self.row_rect(i)
            cy = r.center().y()
            if i == current:
                theme.rrect(p, r, 8, QColor(255, 255, 255, 13))
            elif i == self._hover:
                theme.rrect(p, r, 8, QColor(255, 255, 255, 6))
            self._paint_number(p, cx, cy, i, done=i in done, current=i == current)
            right = self.width() - 16
            if step.key:
                kw = keycap_width(step.key)
                draw_keycap(p, right - kw, cy - 11, step.key)
                right -= kw + 10
            else:
                draw_cursor(p, right - 17, cy - 7, INK3, 0.82)
                right -= 26
            f_title = font(13, QFont.Weight.Medium)
            theme.text(p, 52, cy - 2, step.title, f_title, INK if i == current else INK2)
            f_sub = font(11.5)
            sub = QFontMetricsF(f_sub).elidedText(step.sub, Qt.TextElideMode.ElideRight, right - 52)
            theme.text(p, 52, cy + 15, sub, f_sub, INK3)
        p.end()

    @staticmethod
    def _paint_number(p: QPainter, cx: float, cy: float, index: int, *, done: bool, current: bool) -> None:  # noqa: PLR0913
        """Paint a step's number disc: ticked when done, white when current.

        Args:
            p (QPainter): Painter.
            cx (float): Centre x.
            cy (float): Centre y.
            index (int): Step index.
            done (bool): Step done.
            current (bool): Step shown.

        Returns:
            None

        """
        if done:
            fill, edge = QColor(LIVE), QColor(LIVE)
            fill.setAlpha(36)
            edge.setAlpha(120)
            p.setPen(QPen(edge, 1))
            p.setBrush(fill)
            p.drawEllipse(QPointF(cx, cy), 11, 11)
            p.setPen(QPen(LIVE, 1.6, cap=Qt.PenCapStyle.RoundCap, join=Qt.PenJoinStyle.RoundJoin))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPolyline([QPointF(cx - 4.2, cy + 0.2), QPointF(cx - 1.2, cy + 3.2), QPointF(cx + 4.4, cy - 3)])
            return
        if current:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(INK)
            p.drawEllipse(QPointF(cx, cy), 11, 11)
            color = QColor("#111")
        else:
            p.setPen(QPen(HAIR2, 1))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(cx, cy), 10.5, 10.5)
            color = INK3
        theme.text(p, cx, cy + 4, str(index + 1), font(11.5, QFont.Weight.DemiBold, tnum=True), color, "c")


class Dots(QWidget):
    """Step dots: the current step is a wider pill."""

    def __init__(self, page: "GuidePage") -> None:
        """Create the dots.

        Args:
            page (GuidePage): The guide.

        Returns:
            None

        """
        super().__init__()
        self.page = page
        self.setFixedSize(16 * STEPS + 8, 12)

    def paintEvent(self, _event: QPaintEvent | None) -> None:  # noqa: N802
        """Paint the dots.

        Args:
            _event (QPaintEvent | None): Paint event.

        Returns:
            None

        """
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        x = 0.0
        for i in range(STEPS):
            if i == self.page.current:
                p.setBrush(INK)
                p.drawRoundedRect(QRectF(x, 3, 18, 6), 3, 3)
                x += 26
            else:
                p.setBrush(QColor(LIVE) if i in self.page.done else HAIR2)
                p.drawEllipse(QRectF(x, 3, 6, 6))
                x += 14
        p.end()


class GuideCard(QWidget):
    """The panel holding the heading, the illustration, live progress and Back/Next."""

    def paintEvent(self, _event: QPaintEvent | None) -> None:  # noqa: N802
        """Paint the panel.

        Args:
            _event (QPaintEvent | None): Paint event.

        Returns:
            None

        """
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        theme.panel(p, QRectF(self.rect()))
        p.end()


class GuidePage(Page):
    """How to use PoEMarcut: hover, copy, open, reprice. Ticks steps off as the real keys are pressed."""

    finished = pyqtSignal()

    def __init__(self, controller: Controller) -> None:
        """Create the page.

        Args:
            controller (Controller): App state.

        Returns:
            None

        """
        super().__init__("How to use", "Four presses per item, in Path of Exile 2's merchant tab.")
        self.c = controller
        self.sm = controller.settings_manager
        self.current = 0
        self.done: set[int] = set()
        self._status: tuple[int, str, QColor] | None = None  # step, text, colour
        self._seen: HotkeyEvent | None = None  # last copy or reprice, used as the example

        self.left = self._build_left()
        self.card = self._build_card()

        self.columns = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self.columns.setSpacing(12)
        self.columns.addWidget(self.left, 0)
        self.columns.addWidget(self.card, 1)
        self.body.addLayout(self.columns)
        self.tips = Label("", size=12, color=INK3)
        self.tips.setWordWrap(True)
        self.body.addSpacing(2)
        self.add(self.tips)
        self.finish()
        self._narrow: bool | None = None
        self._set_narrow(narrow=False)

        controller.event_received.connect(self.on_event)
        controller.prices_changed.connect(self.refresh)
        controller.hotkeys_changed.connect(lambda _on: self.refresh())
        controller.icons.icon_ready.connect(lambda _id: self.scene.update())
        self.sm.settings_changed.connect(lambda _field, _value: self.refresh())
        self.refresh()

    def _build_left(self) -> QWidget:
        """Create the step list and the "Try it in game" note under it.

        Returns:
            QWidget: The column.

        """
        self.step_list = StepList(self)
        self.practice = Panel()
        self.practice_row = self.practice.add_row("Try it in game", "", None)
        left = QWidget()
        left_lay = QVBoxLayout(left)
        left_lay.setContentsMargins(0, 0, 0, 0)
        left_lay.setSpacing(12)
        left_lay.addWidget(self.step_list)
        left_lay.addWidget(self.practice)
        left_lay.addStretch(1)
        return left

    def _build_card(self) -> GuideCard:
        """Create the panel with the heading, the illustration, live progress and Back/Next.

        Returns:
            GuideCard: The panel.

        """
        panel = GuideCard()
        card = QVBoxLayout(panel)
        card.setContentsMargins(20, 16, 20, 16)
        card.setSpacing(0)
        self.step_label = Label("", size=11.5, color=INK3, weight=QFont.Weight.Medium)
        self.heading = Label("", size=15, weight=QFont.Weight.Medium)
        self.heading.setFont(font(15, QFont.Weight.Medium, display=True, track=-0.01))
        self.caption = Label("", size=12.5, color=INK2)
        self.caption.setWordWrap(True)
        self.scene = GuideScene(self)
        self.status = Label("", size=12.5, weight=QFont.Weight.Medium)
        self.status.setWordWrap(True)
        self.dots = Dots(self)
        self.back = button("Back", on_click=lambda: self.go(self.current - 1))
        self.next = button("Next", primary=True, on_click=self._next)
        card.addWidget(self.step_label)
        card.addSpacing(5)
        card.addWidget(self.heading)
        card.addSpacing(4)
        card.addWidget(self.caption)
        card.addSpacing(10)
        card.addWidget(self.scene)
        card.addSpacing(10)
        card.addWidget(self.status)
        card.addSpacing(12)
        foot = QHBoxLayout()
        foot.setSpacing(8)
        foot.addWidget(self.dots, 0, Qt.AlignmentFlag.AlignVCenter)
        foot.addStretch(1)
        foot.addWidget(self.back)
        foot.addWidget(self.next)
        card.addLayout(foot)
        return panel

    # ----- texts ---------------------------------------------------------------------------------

    def key_or(self, name: str, fallback: str) -> str:
        """Return a bound key's label, or a word when the key is unset.

        Args:
            name (str): KeySettings field name.
            fallback (str): Text to show for an unset key.

        Returns:
            str: e.g. "F1".

        """
        return self.c.key(name) or fallback

    def confirms(self) -> bool:
        """Return whether the reprice key also confirms.

        Returns:
            bool: The "Reprice also confirms" setting.

        """
        return bool(self.sm.settings.logic.enter_after_calcprice)

    def steps(self) -> list[Step]:
        """Return the four steps' texts with the user's keys.

        Returns:
            list[Step]: Hover, copy, open, reprice.

        """
        copy = self.c.key("copyitem_key")
        open_key = self.c.key("rightclick_key")
        reprice = self.c.key("calcprice_key")
        confirm = self.c.key("enter_key")
        copy_s, open_s, reprice_s = copy or "the copy key", open_key or "the open key", reprice or "the reprice key"
        if self.confirms():
            sub4 = "and confirms"
            caption4 = "It types the new price, switches the currency if needed, and confirms."
        else:
            sub4 = f"then {confirm}" if confirm else "then confirm"
            confirm_s = confirm or "the confirm key"
            caption4 = f"It types the new price and switches the currency if needed. Then press {confirm_s} to confirm."
        return [
            Step(
                "Hover an item",
                "in your shop",
                "",
                "Hover an item in your shop",
                "Open your merchant tab in Path of Exile 2 and put the mouse over the item you want to sell for less.",
            ),
            Step(
                "Copy it",
                "reads the price",
                copy,
                f"Press {copy_s} to copy it",
                "PoEMarcut reads the item's price and currency from the copied text. Nothing visible happens in the game.",
            ),
            Step(
                "Open the price",
                "or right-click it",
                open_key,
                f"Press {open_s} to open the price",
                "Or right-click the item. Its price dialog opens with the price selected, ready for the next key.",
            ),
            Step("Reprice", sub4, reprice, f"Press {reprice_s} to reprice", caption4),
        ]

    def example(self) -> Example:
        """Return the price the illustrations show: the last real copy or reprice, else the user's own currencies.

        Returns:
            Example: Item, price and what the reprice key makes of it.

        """
        ev = self._seen
        if ev is not None and ev.old_price is not None and ev.old_currency is not None:
            item = ev.item_name or ITEM_NAME
            if ev.kind == "repriced" and ev.new_price is not None and ev.new_currency is not None:
                return Example(item, ev.old_price, ev.old_currency, ev.new_price, ev.new_currency, ev.cut_percent or 0.0)
            r = self.c.preview(ev.old_price, ev.old_currency)
            if r is not None and r.currency is not None:
                return Example(item, ev.old_price, ev.old_currency, r.price, r.currency, r.cut_percent)
        priced = [cid for cid in self.c.ladder() if cid in self.c.prices.currencies]
        order = priced[1:] + priced[:1]  # the second most valuable first: 1 Divine is a less typical listing
        if "chaos" in order:
            order.insert(0, order.pop(order.index("chaos")))  # the most common listing currency
        for cid in order:
            r = self.c.preview(1, cid)
            if r is not None and r.currency is not None:
                return Example(ITEM_NAME, 1, cid, r.price, r.currency, r.cut_percent)
        return FALLBACK

    # ----- navigation and progress ---------------------------------------------------------------

    def go(self, index: int) -> None:
        """Show a step.

        Args:
            index (int): Step index; clamped to 0-3.

        Returns:
            None

        """
        self.current = max(0, min(STEPS - 1, index))
        self.refresh()

    def _next(self) -> None:
        """Go to the next step, or finish on the last.

        Returns:
            None

        """
        if self.current >= STEPS - 1:
            self.mark_seen()
            self.finished.emit()
        else:
            self.go(self.current + 1)

    def mark_seen(self) -> None:
        """Remember the guide was seen, so it no longer opens at start.

        Returns:
            None

        """
        if not self.sm.settings.gui.guide_seen:
            self.sm.update("gui", guide_seen=True)

    def on_event(self, event: HotkeyEvent) -> None:
        """Tick steps off as the real keys are pressed, and show warnings on the current step.

        Args:
            event (HotkeyEvent): What a hotkey did.

        Returns:
            None

        """
        if event.kind == "copied":
            self._seen = event
            self.done.update({0, 1})
            what = self._amount(event.old_price, event.old_currency)
            source = f" from {event.item_name}" if event.item_name else ""
            self._status = (2, f"Got it: {what} copied{source}.", LIVE)
            self.go(2)
        elif event.kind == "repriced":
            self._seen = event
            self.done.update(range(STEPS))
            old = self._amount(event.old_price, event.old_currency)
            new = self._amount(event.new_price, event.new_currency)
            self._status = (3, f"Done: {old} → {new}.", LIVE)
            self.go(3)
        elif event.message:
            self._status = (self.current, event.message, AMBER)
            self.refresh()

    @staticmethod
    def _amount(price: int | None, currency_id: str | None) -> str:
        """Format "1 Chaos".

        Args:
            price (int | None): Amount.
            currency_id (str | None): Currency id.

        Returns:
            str: Amount and short currency name, as far as known.

        """
        parts = [str(price) if price is not None else "", short_name(currency_id) if currency_id else ""]
        return " ".join(s for s in parts if s) or "the price"

    def status_text(self) -> str:
        """Return the live progress line shown on the current step ("" for none).

        Returns:
            str: Text.

        """
        if self._status is None or self._status[0] != self.current:
            return ""
        return self._status[1]

    def refresh(self) -> None:
        """Update texts, buttons and the illustration.

        Returns:
            None

        """
        steps = self.steps()
        step = steps[self.current]
        self.step_label.setText(f"Step {self.current + 1} of {STEPS}")
        self.heading.setText(step.heading)
        self.caption.setText(step.caption)
        text = self.status_text()
        self.status.setVisible(bool(text))
        if text and self._status is not None:
            self.status.setText(f"\u2022  {text}")
            self.status.set_color(self._status[2])
        self.back.setEnabled(self.current > 0)
        self.next.setText("Done" if self.current == STEPS - 1 else "Next")
        on = self.c.hotkeys_enabled
        stop = self.c.key("stop_key")
        if on:
            hint = "Steps tick off as you press the keys in game. Hotkeys are on."
        else:
            hint = "Hotkeys are paused: switch them on at the bottom of the sidebar first."
        self.practice_row.hint.setText(hint)
        self.practice_row.hint.setVisible(True)
        keys = ", ".join(k for k in (self.c.key("copyitem_key"), self.c.key("rightclick_key"), self.c.key("calcprice_key")) if k)
        pause = f"{stop} pauses the hotkeys. " if stop else ""
        self.tips.setText(
            f"Tips: {pause}Not selling? Press {keys} on it again later for another cut. "
            "Keys only work while Path of Exile 2 is the active window."
        )
        self.step_list.update()
        self.dots.update()
        self.scene.update()

    # ----- layout --------------------------------------------------------------------------------

    def _set_narrow(self, *, narrow: bool) -> None:
        """Put the step list beside the illustration, or under it on a narrow page.

        Args:
            narrow (bool): Stack them.

        Returns:
            None

        """
        if narrow == self._narrow:
            return
        self._narrow = narrow
        if narrow:
            self.columns.setDirection(QBoxLayout.Direction.BottomToTop)  # the illustration first, the step list under it
            self.left.setMinimumWidth(0)
            self.left.setMaximumWidth(16777215)
            self.scene.max_scale = 1.0
        else:
            self.columns.setDirection(QBoxLayout.Direction.LeftToRight)
            self.left.setFixedWidth(LIST_W)
            self.scene.max_scale = 1.3
        self.scene.updateGeometry()

    def resizeEvent(self, event: QResizeEvent | None) -> None:  # noqa: N802
        """Switch between side by side and stacked.

        Args:
            event (QResizeEvent | None): Resize event.

        Returns:
            None

        """
        super().resizeEvent(event)
        self._set_narrow(narrow=self.viewport().width() - 56 < NARROW_W)
