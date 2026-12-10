"""The Guide page: the four presses per item, acted out on an animated stage, with live progress.

The page only shows things: it never sends keys to the game. Its animation is a UI effect that
runs while the page is visible; it has nothing to do with the hotkeys (GGG's third-party policy).
"""

from dataclasses import dataclass

from PyQt6.QtCore import (
    QAbstractAnimation,
    QEasingCurve,
    QPointF,
    QRectF,
    QSize,
    Qt,
    QVariantAnimation,
    pyqtSignal,
)
from PyQt6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QFontMetricsF,
    QHideEvent,
    QLinearGradient,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QPolygonF,
    QRadialGradient,
    QResizeEvent,
    QShowEvent,
)
from PyQt6.QtWidgets import QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget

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
    button,
    draw_chevron,
    draw_keycap,
    draw_orb,
)

STEPS = 4
SCENE_W = 600.0  # the stage is drawn on this canvas, then scaled to fit
SCENE_H = 300.0
LOOP_MS = 3600  # one run of a step's animation; it holds on the last frame before repeating
ITEM_NAME = "Hate Corona"
ITEM_BASE = "Ancestral Tiara"
GOLD = QColor("#d8b45a")  # rare item name and the hovered item's frame
SELECTION = QColor(96, 140, 255, 130)  # selected text in the price box
SHORT_LABELS = ("Hover", "Copy", "Open", "Reprice")


@dataclass(frozen=True)
class Example:
    """The price shown on the stage: the user's own settings and prices when known.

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
        title: Short name in the stepper.
        sub: Line under it.
        key: Key shown in the stepper ("" for none).
        heading: Heading under the stage.
        caption: What to do and what happens.

    """

    title: str
    sub: str
    key: str
    heading: str
    caption: str


# ----- timing helpers -----------------------------------------------------------------------------


def phase(t: float, start: float, end: float) -> float:
    """Return how far `t` is through [start, end], clamped to 0..1.

    Args:
        t (float): Animation time, 0..1.
        start (float): Phase start.
        end (float): Phase end.

    Returns:
        float: Progress through the phase.

    """
    if end <= start:
        return 1.0 if t >= end else 0.0
    return max(0.0, min(1.0, (t - start) / (end - start)))


def ease(x: float) -> float:
    """Ease out (cubic): fast start, soft landing.

    Args:
        x (float): Progress, 0..1.

    Returns:
        float: Eased progress.

    """
    return 1 - (1 - x) ** 3


def press(t: float, start: float, length: float = 0.16) -> float:
    """Return a key press curve: 0 → 1 (down) → 0 (up) over `length`.

    Args:
        t (float): Animation time.
        start (float): When the key goes down.
        length (float): How long the press lasts.

    Returns:
        float: Press depth, 0..1.

    """
    x = phase(t, start, start + length)
    return min(1.0, x * 3) if x < 0.5 else max(0.0, (1 - x) * 2)  # noqa: PLR2004


def faded(color: QColor, alpha: float) -> QColor:
    """Return `color` with its alpha scaled.

    Args:
        color (QColor): Colour.
        alpha (float): 0..1 multiplier.

    Returns:
        QColor: The faded colour.

    """
    c = QColor(color)
    c.setAlphaF(max(0.0, min(1.0, c.alphaF() * alpha)))
    return c


# ----- drawing helpers ----------------------------------------------------------------------------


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
    shadow = QPolygonF([QPointF(x + a * size + 1, y + b * size + 1.5) for a, b in pts])
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(0, 0, 0, 90))
    p.drawPolygon(shadow)
    poly = QPolygonF([QPointF(x + a * size, y + b * size) for a, b in pts])
    p.setPen(QPen(QColor(0, 0, 0, 230), 1.1, join=Qt.PenJoinStyle.RoundJoin))
    p.setBrush(color)
    p.drawPolygon(poly)


def key3d_width(label: str) -> float:
    """Return the width of a big key (see draw_key3d).

    Args:
        label (str): Key label.

    Returns:
        float: Width.

    """
    return max(56.0, QFontMetricsF(font(17, QFont.Weight.DemiBold, track=0)).horizontalAdvance(label) + 30)


def draw_backdrop(p: QPainter, cx: float, cy: float, width: float, alpha: float = 1.0) -> None:
    """Draw the dark tray that big keys sit on, so they read over the merchant tab.

    Args:
        p (QPainter): Painter.
        cx (float): Centre x of the keys.
        cy (float): Centre y of the keys.
        width (float): Width of what sits on it.
        alpha (float): Opacity.

    Returns:
        None

    """
    r = QRectF(cx - width / 2 - 14, cy - 24 - 13, width + 28, 48 + 9 + 26)
    p.save()
    p.setOpacity(alpha)
    theme.rrect(p, r.translated(0, 4), 16, QColor(0, 0, 0, 110))
    theme.rrect(p, r, 16, QColor(10, 10, 12, 236), QColor(255, 255, 255, 22))
    p.restore()


def draw_key3d(p: QPainter, cx: float, cy: float, label: str, depth: float, *, alpha: float = 1.0) -> None:  # noqa: PLR0913
    """Draw a big keyboard key centred at (cx, cy) that sinks and glows as it is pressed.

    Args:
        p (QPainter): Painter.
        cx (float): Centre x.
        cy (float): Centre y.
        label (str): Key label, e.g. "F1".
        depth (float): Press depth, 0 (up) .. 1 (down).
        alpha (float): Opacity.

    Returns:
        None

    """
    f = font(17, QFont.Weight.DemiBold, track=0)
    w = key3d_width(label)
    h = 48.0
    p.save()
    p.setOpacity(alpha)
    base = QRectF(cx - w / 2, cy - h / 2, w, h)
    glow = QRadialGradient(QPointF(cx, cy + 4), w * 0.95)
    glow.setColorAt(0, faded(LIVE, 0.28 * depth))
    glow.setColorAt(1, faded(LIVE, 0))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(glow))
    p.drawEllipse(QPointF(cx, cy + 4), w * 0.95, w * 0.7)
    theme.rrect(p, base.translated(0, 9), 11, QColor(0, 0, 0, 120))  # shadow on the "desk"
    theme.rrect(p, base.translated(0, 5), 11, QColor("#0a0a0b"), QColor(255, 255, 255, 14))  # key wall
    top = base.translated(0, 4.0 * depth)
    g = QLinearGradient(0, top.top(), 0, top.bottom())
    g.setColorAt(0, QColor("#2c2c31"))
    g.setColorAt(1, QColor("#1b1b1f"))
    edge = QColor(LIVE) if depth > 0.05 else QColor(255, 255, 255, 34)  # noqa: PLR2004
    if depth > 0.05:  # noqa: PLR2004
        edge.setAlphaF(0.25 + 0.55 * depth)
    theme.rrect(p, top, 11, QBrush(g), edge)
    hline(p, top.left() + 10, top.right() - 10, top.top() + 1.5, QColor(255, 255, 255, 30))
    theme.text(p, cx, top.center().y() + 6, label, f, INK, "c")
    p.restore()


def draw_mouse(p: QPainter, cx: float, cy: float, lit: float) -> None:
    """Draw a small mouse whose right button lights up (right-click).

    Args:
        p (QPainter): Painter.
        cx (float): Centre x.
        cy (float): Centre y.
        lit (float): Right button glow, 0..1.

    Returns:
        None

    """
    body = QRectF(cx - 13, cy - 19, 26, 38)
    path = QPainterPath()
    path.addRoundedRect(body, 13, 13)
    right = QPainterPath()
    right.addRect(QRectF(cx, cy - 19, 13, 15))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#1a1a1d"))
    p.drawPath(path)
    p.setBrush(faded(LIVE, 0.15 + 0.55 * lit))
    p.drawPath(path.intersected(right))
    p.setPen(QPen(QColor(255, 255, 255, 60), 1.1))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(path)
    p.drawLine(QPointF(cx - 13, cy - 4), QPointF(cx + 13, cy - 4))
    p.drawLine(QPointF(cx, cy - 19), QPointF(cx, cy - 4))


def draw_mark(p: QPainter, x: float, y: float, s: float) -> None:
    """Draw PoEMarcut's mark (three descending steps on a light tile).

    Args:
        p (QPainter): Painter.
        x (float): Left.
        y (float): Top.
        s (float): Size.

    Returns:
        None

    """
    g = QLinearGradient(0, y, 0, y + s)
    g.setColorAt(0, QColor("#f4f6f8"))
    g.setColorAt(1, QColor("#c9ccd1"))
    theme.rrect(p, QRectF(x, y, s, s), s * 0.28, QBrush(g))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#0b0b0c"))
    for i in range(3):
        bw = s * 0.16
        bh = s * (0.52 - i * 0.14)
        bx = x + s * 0.24 + i * (bw + s * 0.06)
        p.drawRoundedRect(QRectF(bx, y + s * 0.76 - bh, bw, bh), 1, 1)


# The merchant tab: (column, row, width, height, kind). kind is "rare", "magic", "normal" or a currency id.
SHOP_COLS, SHOP_ROWS, CELL = 8, 7, 26.0
SHOP_ITEMS = (
    (0, 0, 2, 3, "magic"),
    (2, 0, 1, 1, "divine"),
    (3, 0, 1, 1, "exalted"),
    (4, 0, 2, 2, "normal"),
    (6, 0, 2, 3, "rare"),
    (2, 1, 1, 2, "normal"),
    (0, 3, 1, 1, "chaos"),
    (0, 4, 2, 2, "rare"),
    (4, 4, 1, 3, "magic"),
    (5, 4, 1, 1, "chaos"),
    (6, 4, 2, 2, "normal"),
    (2, 5, 2, 2, "magic"),
    (5, 5, 1, 1, "vaal"),
    (0, 6, 1, 1, "exalted"),
)
HOVERED = (3, 2, 2, 2)  # the item the guide points at
TINTS = {"rare": QColor("#d8b45a"), "magic": QColor("#7d93ff"), "normal": QColor("#a7a7ad")}
SHOP_RECT = QRectF(20, 26, 248, 252)
TIP_RECT = QRectF(312, 34, 252, 168)  # the item's tooltip, right of the merchant tab


def shop_grid_origin() -> QPointF:
    """Return the top-left of the merchant tab's grid on the canvas.

    Returns:
        QPointF: Grid origin.

    """
    gw = SHOP_COLS * CELL
    return QPointF(SHOP_RECT.x() + (SHOP_RECT.width() - gw) / 2, SHOP_RECT.y() + 48)


def hovered_rect() -> QRectF:
    """Return the hovered item's rectangle on the canvas.

    Returns:
        QRectF: Item rectangle.

    """
    o = shop_grid_origin()
    col, row, w, h = HOVERED
    return QRectF(o.x() + col * CELL, o.y() + row * CELL, w * CELL, h * CELL).adjusted(2, 2, -2, -2)


def draw_shop(p: QPainter, icons: IconStore | None, lit: float, *, dim: float = 0.0) -> None:
    """Draw a stylized merchant tab with one item that lights up when hovered.

    Args:
        p (QPainter): Painter.
        icons (IconStore | None): Currency icons for the currency stacks.
        lit (float): Hover highlight on the item, 0..1.
        dim (float): Fade the tab, 0..1 (when the action is elsewhere).

    Returns:
        None

    """
    p.save()
    p.setOpacity(1.0 - 0.5 * dim)
    r = SHOP_RECT
    theme.rrect(p, r.translated(0, 4), 14, QColor(0, 0, 0, 90))
    g = QLinearGradient(0, r.top(), 0, r.bottom())
    g.setColorAt(0, QColor("#151518"))
    g.setColorAt(1, QColor("#0e0e10"))
    theme.rrect(p, r, 14, QBrush(g), HAIR2)
    hline(p, r.left() + 12, r.right() - 12, r.top() + 0.5, QColor(255, 255, 255, 16))
    theme.text(p, r.left() + 16, r.top() + 23, "Merchant", font(12, QFont.Weight.Medium), INK)
    tab = QRectF(r.right() - 72, r.top() + 10, 58, 20)
    theme.rrect(p, tab, 6, QColor(255, 255, 255, 12), HAIR)
    theme.text(p, tab.center().x(), tab.top() + 14, "Shop 1", font(10.5, QFont.Weight.Medium), INK2, "c")
    hline(p, r.left(), r.right(), r.top() + 38, HAIR)
    o = shop_grid_origin()
    p.setPen(Qt.PenStyle.NoPen)
    for col in range(SHOP_COLS):
        for row in range(SHOP_ROWS):
            p.setBrush(QColor(255, 255, 255, 7))
            p.drawRoundedRect(QRectF(o.x() + col * CELL + 1, o.y() + row * CELL + 1, CELL - 2, CELL - 2), 3, 3)
    for col, row, w, h, kind in SHOP_ITEMS:
        cell = QRectF(o.x() + col * CELL, o.y() + row * CELL, w * CELL, h * CELL).adjusted(2, 2, -2, -2)
        if kind in TINTS:
            tint = TINTS[kind]
            ig = QLinearGradient(cell.topLeft(), cell.bottomRight())
            ig.setColorAt(0, faded(tint, 0.20))
            ig.setColorAt(1, faded(tint, 0.06))
            theme.rrect(p, cell, 4, QBrush(ig), faded(tint, 0.30))
            hline(p, cell.left() + 4, cell.right() - 4, cell.top() + 1, faded(tint, 0.35))
        else:
            draw_orb(p, icons, kind, cell.center().x(), cell.center().y(), CELL - 6)
    item = hovered_rect()
    p.setPen(Qt.PenStyle.NoPen)
    if lit > 0:
        glow = QRadialGradient(item.center(), item.width())
        glow.setColorAt(0, faded(GOLD, 0.30 * lit))
        glow.setColorAt(1, faded(GOLD, 0))
        p.setBrush(QBrush(glow))
        p.drawEllipse(item.center(), item.width(), item.height())
    ig = QLinearGradient(item.topLeft(), item.bottomRight())
    ig.setColorAt(0, faded(GOLD, 0.22 + 0.25 * lit))
    ig.setColorAt(1, faded(GOLD, 0.08 + 0.10 * lit))
    theme.rrect(p, item, 4, QBrush(ig), faded(GOLD, 0.35 + 0.6 * lit))
    draw_tiara(p, item.center() + QPointF(0, 2), faded(GOLD, 0.6 + 0.4 * lit))
    p.restore()


def draw_tiara(p: QPainter, c: QPointF, color: QColor) -> None:
    """Draw a small tiara centred on `c` (the hovered item, an Ancestral Tiara).

    Args:
        p (QPainter): Painter.
        c (QPointF): Centre.
        color (QColor): Stroke colour.

    Returns:
        None

    """
    x, y = c.x(), c.y()
    path = QPainterPath()
    path.moveTo(x - 15, y + 8)
    path.lineTo(x - 15, y - 1)
    path.lineTo(x - 9, y + 3)
    path.lineTo(x - 4.5, y - 9)
    path.lineTo(x, y + 1)
    path.lineTo(x + 4.5, y - 9)
    path.lineTo(x + 9, y + 3)
    path.lineTo(x + 15, y - 1)
    path.lineTo(x + 15, y + 8)
    path.closeSubpath()
    p.setPen(QPen(color, 1.4, join=Qt.PenJoinStyle.RoundJoin))
    p.setBrush(faded(color, 0.18))
    p.drawPath(path)
    p.drawLine(QPointF(x - 15, y + 4), QPointF(x + 15, y + 4))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#ff6b6b"))
    p.drawEllipse(QPointF(x, y - 13), 2.2, 2.2)
    p.setBrush(QColor("#7d93ff"))
    for dx in (-4.5, 4.5):
        p.drawEllipse(QPointF(x + dx, y - 12.5), 1.6, 1.6)


def cursor_point(t_in: float) -> QPointF:
    """Return the pointer tip as it glides onto the hovered item.

    Args:
        t_in (float): Glide progress, 0 (start) .. 1 (on the item).

    Returns:
        QPointF: Pointer tip.

    """
    end = hovered_rect().center() + QPointF(2, 2)
    start = QPointF(SHOP_RECT.left() + 46, SHOP_RECT.bottom() - 18)
    e = ease(t_in)
    return QPointF(start.x() + (end.x() - start.x()) * e, start.y() + (end.y() - start.y()) * e)


def draw_tooltip(p: QPainter, icons: IconStore | None, r: QRectF, ex: Example, note_lit: float) -> QRectF:
    """Draw the hovered item's tooltip, with its price note.

    Args:
        p (QPainter): Painter.
        icons (IconStore | None): Currency icons.
        r (QRectF): Tooltip rectangle (its height is fixed by the content).
        ex (Example): Item and price.
        note_lit (float): Highlight on the price note, 0..1.

    Returns:
        QRectF: The price note's rectangle.

    """
    x, y, w = r.x(), r.y(), r.width()
    theme.rrect(p, QRectF(x, y + 5, w, 168), 12, QColor(0, 0, 0, 120))
    theme.rrect(p, QRectF(x, y, w, 168), 12, QColor("#131316"), HAIR2)
    head = QRectF(x + 1, y + 1, w - 2, 48)
    hg = QLinearGradient(0, head.top(), 0, head.bottom())
    hg.setColorAt(0, faded(GOLD, 0.16))
    hg.setColorAt(1, faded(GOLD, 0.02))
    path = QPainterPath()
    path.addRoundedRect(head, 11, 11)
    clip = QPainterPath()
    clip.addRect(QRectF(head.x(), head.y(), head.width(), head.height()))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(hg))
    p.drawPath(path.intersected(clip))
    theme.text(p, x + w / 2, y + 22, ex.item, font(13, QFont.Weight.DemiBold), GOLD, "c")
    theme.text(p, x + w / 2, y + 39, ITEM_BASE, font(11.5), INK2, "c")
    hline(p, x + 14, x + w - 14, y + 50, HAIR2)
    for i, line in enumerate(("+62 to maximum Life", "+28% to Fire Resistance", "+14% to Cold Resistance")):
        theme.text(p, x + w / 2, y + 70 + i * 17, line, font(11.5), QColor("#8fa0ff"), "c")
    hline(p, x + 14, x + w - 14, y + 118, HAIR2)
    note = QRectF(x + 10, y + 127, w - 20, 32)
    theme.rrect(p, note, 8, faded(GOLD, 0.08 + 0.14 * note_lit), faded(GOLD, 0.12 + 0.6 * note_lit))
    f_l, f_p = font(11.5), font(12, QFont.Weight.DemiBold)
    label = "Note: ~price"
    price = f"{ex.price} {currency_name(ex.currency)}"
    lw = QFontMetricsF(f_l).horizontalAdvance(label)
    pw = QFontMetricsF(f_p).horizontalAdvance(price)
    if lw + pw + 30 > note.width() - 16:
        price = f"{ex.price} {short_name(ex.currency)}"
        pw = QFontMetricsF(f_p).horizontalAdvance(price)
    left = note.center().x() - (lw + 8 + 20 + pw) / 2
    theme.text(p, left, note.center().y() + 4.5, label, f_l, INK2)
    draw_orb(p, icons, ex.currency, left + lw + 8 + 9, note.center().y(), 18)
    theme.text(p, left + lw + 8 + 22, note.center().y() + 4.5, price, f_p, INK)
    return note


def draw_popup(p: QPainter, icons: IconStore | None, cx: float, cy: float, parts: list[tuple[str, str | None, bool]], alpha: float) -> None:  # noqa: PLR0913, PLR0917
    """Draw PoEMarcut's pop-up (as shown near the cursor in game): the mark, then texts and icons.

    Args:
        p (QPainter): Painter.
        icons (IconStore | None): Currency icons.
        cx (float): Centre x.
        cy (float): Centre y.
        parts (list[tuple[str, str | None, bool]]): (text, currency icon or None, strong) pieces; "→" draws an arrow.
        alpha (float): Opacity.

    Returns:
        None

    """
    if alpha <= 0:
        return
    f, fb = font(12.5, tnum=True), font(12.5, QFont.Weight.Medium, tnum=True)
    widths = []
    for text, icon, strong in parts:
        tw = 18.0 if text == "→" else QFontMetricsF(fb if strong else f).horizontalAdvance(text)
        widths.append(tw + (21 if icon else 0))
    w = 16 + 20 + 10 + sum(widths) + 9 * (len(parts) - 1) + 16
    r = QRectF(cx - w / 2, cy - 19, w, 38)
    p.save()
    p.setOpacity(alpha)
    theme.rrect(p, r.translated(0, 4), 12, QColor(0, 0, 0, 120))
    theme.rrect(p, r, 12, QColor(19, 19, 22, 250), QColor(255, 255, 255, 30))
    draw_mark(p, r.left() + 14, cy - 10, 20)
    x = r.left() + 14 + 20 + 10
    for (text, icon, strong), width in zip(parts, widths, strict=True):
        tw = width
        if icon:
            draw_orb(p, icons, icon, x + 8, cy, 17)
            x += 21
            tw -= 21
        if text == "→":
            p.setPen(QPen(QColor(255, 255, 255, 90), 1.3, cap=Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(x + 2, cy), QPointF(x + 15, cy))
            p.drawLine(QPointF(x + 11, cy - 3.5), QPointF(x + 15, cy))
            p.drawLine(QPointF(x + 11, cy + 3.5), QPointF(x + 15, cy))
        else:
            color = INK if strong else INK2
            if text.startswith(MINUS):
                color = LIVE
            theme.text(p, x, cy + 4.5, text, fb if strong else f, color)
        x += tw + 9
    p.restore()


def draw_dialog(  # noqa: PLR0913
    p: QPainter,
    icons: IconStore | None,
    r: QRectF,
    amount: tuple[str, str],
    *,
    selected: float = 0.0,
    changed: float = 0.0,
    confirm: float = 0.0,
    menu: float = 0.0,
) -> None:
    """Draw the price dialog: a number box, a currency box and a confirm button.

    Args:
        p (QPainter): Painter.
        icons (IconStore | None): Currency icons.
        r (QRectF): Dialog rectangle.
        amount (tuple[str, str]): Number text and currency id shown.
        selected (float): The number is selected (as when the dialog opens), 0..1.
        changed (float): Tint the boxes green (just set by the reprice key), 0..1.
        confirm (float): Light the confirm button (pressed), 0..1.
        menu (float): Flash the currency box (the dropdown changing), 0..1.

    Returns:
        None

    """
    x, y, w = r.x(), r.y(), r.width()
    theme.rrect(p, r.translated(0, 6), 14, QColor(0, 0, 0, 130))
    theme.rrect(p, r, 14, QColor("#141417"), HAIR2)
    hline(p, x + 12, x + w - 12, y + 0.5, QColor(255, 255, 255, 18))
    theme.text(p, x + 18, y + 27, "Set price", font(13, QFont.Weight.DemiBold), INK)
    hline(p, x + 1, x + w - 1, y + 42, HAIR)
    edge = QColor(HAIR2)
    if changed > 0:
        edge = faded(LIVE, 0.25 + 0.55 * changed)
    theme.text(p, x + 18, y + 64, "Price", font(11), INK3)
    theme.text(p, x + 100, y + 64, "Currency", font(11), INK3)
    box = QRectF(x + 18, y + 72, 70, 36)
    theme.rrect(p, box, 8, FIELD, edge)
    f_num = font(15, QFont.Weight.DemiBold, tnum=True)
    num = amount[0]
    adv = QFontMetricsF(f_num).horizontalAdvance(num) if num else 0
    if selected > 0 and num:
        theme.rrect(p, QRectF(box.x() + 10, box.y() + 8, adv + 6, 20), 3, faded(SELECTION, selected))
    theme.text(p, box.x() + 13, box.y() + 24, num, f_num, INK)
    combo = QRectF(x + 100, y + 72, w - 118, 36)
    theme.rrect(p, combo, 8, faded(LIVE, 0.10 * menu) if menu > 0 else FIELD, edge)
    draw_orb(p, icons, amount[1], combo.x() + 19, combo.center().y(), 20)
    name = currency_name(amount[1])
    f_name = font(12.5)
    if QFontMetricsF(f_name).horizontalAdvance(name) > combo.width() - 36 - 24:
        name = short_name(amount[1])
    theme.text(p, combo.x() + 35, combo.center().y() + 4.5, name, f_name, INK)
    draw_chevron(p, combo.right() - 14, combo.center().y(), INK3, 3.5)
    btn = QRectF(x + w - 18 - 92, y + 124, 92, 32)
    if confirm > 0:
        theme.rrect(p, btn, 8, faded(INK, 0.15 + 0.85 * confirm), faded(INK, confirm))
        theme.text(p, btn.center().x(), btn.y() + 21, "Confirm", font(12.5, QFont.Weight.Medium), INK if confirm < 0.5 else QColor("#111"), "c")  # noqa: PLR2004
    else:
        theme.rrect(p, btn, 8, QColor(255, 255, 255, 10), HAIR2)
        theme.text(p, btn.center().x(), btn.y() + 21, "Confirm", font(12.5, QFont.Weight.Medium), INK2, "c")


# ----- widgets --------------------------------------------------------------------------------------


class GuideStage(QWidget):
    """The stage: the merchant tab, the key being pressed and what it does, acted out on a loop."""

    PAD = 18

    def __init__(self, page: "GuidePage") -> None:
        """Create the stage.

        Args:
            page (GuidePage): The guide (current step, keys and example).

        Returns:
            None

        """
        super().__init__()
        self.page = page
        self.t = 1.0  # animation time; the last frame until the animation runs
        self.setMinimumHeight(230)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.anim = QVariantAnimation(self, startValue=0.0, endValue=1.0, duration=LOOP_MS)
        self.anim.setEasingCurve(QEasingCurve.Type.Linear)
        self.anim.setLoopCount(-1)
        self.anim.valueChanged.connect(self._tick)

    def sizeHint(self) -> QSize:  # noqa: N802
        """Return the preferred size.

        Returns:
            QSize: Size.

        """
        return QSize(600, 330)

    def resizeEvent(self, event: QResizeEvent | None) -> None:  # noqa: N802
        """Grow no taller than the scene needs at this width, so spare height goes under the page.

        Args:
            event (QResizeEvent | None): Resize event.

        Returns:
            None

        """
        super().resizeEvent(event)
        scale = min((self.width() - 2 * self.PAD) / SCENE_W, 1.6)
        self.setMaximumHeight(max(self.minimumHeight(), int(SCENE_H * scale + 30 + self.PAD + 12)))

    def _tick(self, value: object) -> None:
        """Advance the animation.

        Args:
            value (object): Time, 0..1 (the last ~20% holds the final frame).

        Returns:
            None

        """
        self.t = min(1.0, float(value) / 0.8)  # type: ignore[arg-type]
        self.update()

    def restart(self) -> None:
        """Play the current step from the start (only while the page is visible).

        Returns:
            None

        """
        if self.isVisible():
            self.anim.stop()
            self.anim.start()
        else:
            self.t = 1.0
            self.update()

    def showEvent(self, event: QShowEvent | None) -> None:  # noqa: N802
        """Start the animation.

        Args:
            event (QShowEvent | None): Show event.

        Returns:
            None

        """
        super().showEvent(event)
        if self.anim.state() != QAbstractAnimation.State.Running:
            self.anim.start()

    def hideEvent(self, event: QHideEvent | None) -> None:  # noqa: N802
        """Stop the animation while hidden.

        Args:
            event (QHideEvent | None): Hide event.

        Returns:
            None

        """
        super().hideEvent(event)
        self.anim.stop()
        self.t = 1.0

    def paintEvent(self, _event: QPaintEvent | None) -> None:  # noqa: N802
        """Paint the stage.

        Args:
            _event (QPaintEvent | None): Paint event.

        Returns:
            None

        """
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        stage = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        bg = QLinearGradient(0, 0, 0, stage.height())
        bg.setColorAt(0, QColor("#111113"))
        bg.setColorAt(1, QColor("#0b0b0c"))
        theme.rrect(p, stage, 14, QBrush(bg), HAIR)
        spot = QRadialGradient(QPointF(stage.width() * 0.5, stage.height() * 0.42), stage.width() * 0.55)
        spot.setColorAt(0, QColor(255, 255, 255, 12))
        spot.setColorAt(1, QColor(255, 255, 255, 0))
        clip = QPainterPath()
        clip.addRoundedRect(stage, 14, 14)
        p.setClipPath(clip)
        p.fillRect(stage, QBrush(spot))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 8))
        step = 18
        for gx in range(step, int(stage.width()), step):  # faint dot grid
            for gy in range(step, int(stage.height()), step):
                p.drawEllipse(QPointF(gx, gy), 0.7, 0.7)
        p.setClipping(False)
        self._paint_live_pill(p)
        pad = self.PAD
        top = 30.0  # room for the pill
        s = min((self.width() - 2 * pad) / SCENE_W, (self.height() - pad - top) / SCENE_H, 1.6)
        p.translate((self.width() - SCENE_W * s) / 2, top + (self.height() - top - pad - SCENE_H * s) / 2)
        p.scale(s, s)
        self.paint_step(p, self.page.current, self.t)
        p.end()

    def _paint_live_pill(self, p: QPainter) -> None:
        """Paint the corner note: try it in game (hotkeys on) or hotkeys paused.

        Args:
            p (QPainter): Painter (widget coordinates).

        Returns:
            None

        """
        page = self.page
        if all(i in page.done for i in range(STEPS)):
            color, text = LIVE, "Done in game"
        elif page.c.hotkeys_enabled:
            color, text = LIVE, "Live: try it in game"
        else:
            color, text = AMBER, "Hotkeys paused"
        f = font(11.5, QFont.Weight.Medium)
        w = QFontMetricsF(f).horizontalAdvance(text) + 30
        r = QRectF(14, 14, w, 24)
        theme.rrect(p, r, 12, faded(color, 0.10), faded(color, 0.30))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        p.drawEllipse(QPointF(r.left() + 12, r.center().y()), 3, 3)
        theme.text(p, r.left() + 21, r.center().y() + 4, text, f, color)

    def paint_step(self, p: QPainter, step: int, t: float) -> None:
        """Paint one step on the canvas at animation time `t`.

        Args:
            p (QPainter): Painter, scaled to the canvas.
            step (int): Step index (0-3).
            t (float): Animation time, 0..1 (1 is the finished frame).

        Returns:
            None

        """
        ex = self.page.example()
        icons = self.page.c.icons
        if step == 0:
            self._paint_hover(p, icons, ex, t)
            return
        draw_shop(p, icons, 1.0, dim=0.35)
        pt = cursor_point(1.0)
        key_pos = QPointF(hovered_rect().center().x(), pt.y() + 70)
        if step == 1:
            self._paint_copy(p, icons, ex, key_pos, t)
        elif step == 2:  # noqa: PLR2004
            self._paint_open(p, icons, ex, key_pos, t)
        else:
            self._paint_reprice(p, icons, ex, key_pos, t)
        draw_cursor(p, pt.x(), pt.y())

    def _paint_hover(self, p: QPainter, icons: IconStore | None, ex: Example, t: float) -> None:
        """Paint the hover step: the pointer glides onto the item and its tooltip opens.

        Args:
            p (QPainter): Painter, scaled to the canvas.
            icons (IconStore | None): Currency icons.
            ex (Example): The item and price.
            t (float): Animation time.

        Returns:
            None

        """
        draw_shop(p, icons, ease(phase(t, 0.28, 0.42)))
        show = ease(phase(t, 0.38, 0.56))
        if show > 0:
            p.save()
            p.setOpacity(show)
            p.translate(12 * (1 - show), 0)
            note = draw_tooltip(p, icons, TIP_RECT, ex, ease(phase(t, 0.62, 0.8)))
            p.restore()
            callout = ease(phase(t, 0.72, 0.9))
            if callout > 0:
                self._paint_callout(p, note, "The price PoEMarcut lowers", callout)
        pt = cursor_point(phase(t, 0.0, 0.32))
        draw_cursor(p, pt.x(), pt.y())

    def _paint_copy(self, p: QPainter, icons: IconStore | None, ex: Example, key_pos: QPointF, t: float) -> None:
        """Paint the copy step: the key, then the "Copied" pop-up rising from the price note.

        Args:
            p (QPainter): Painter, scaled to the canvas.
            icons (IconStore | None): Currency icons.
            ex (Example): The item and price.
            key_pos (QPointF): Where the key is drawn.
            t (float): Animation time.

        Returns:
            None

        """
        tip = TIP_RECT
        draw_tooltip(p, icons, tip, ex, 1.0 - 0.6 * ease(phase(t, 0.3, 0.6)))
        label = self.page.key_or("copyitem_key", "Copy")
        draw_backdrop(p, key_pos.x(), key_pos.y(), key3d_width(label))
        draw_key3d(p, key_pos.x(), key_pos.y(), label, press(t, 0.12))
        fly = ease(phase(t, 0.3, 0.62))
        if fly > 0:
            start = QPointF(tip.center().x(), tip.top() + 143)
            cy = start.y() + (246 - start.y()) * fly
            parts: list[tuple[str, str | None, bool]] = [("Copied", None, False), (f"{ex.price} {short_name(ex.currency)}", ex.currency, True)]
            draw_popup(p, icons, start.x(), cy, parts, min(1.0, fly * 1.6))
        sub = ease(phase(t, 0.64, 0.82))
        if sub > 0:
            theme.text(p, tip.center().x(), 284, "Nothing changes in the game", font(11.5), faded(INK3, sub), "c")

    def _paint_open(self, p: QPainter, icons: IconStore | None, ex: Example, key_pos: QPointF, t: float) -> None:
        """Paint the open step: the key or a right-click, then the price dialog growing out of the item.

        Args:
            p (QPainter): Painter, scaled to the canvas.
            icons (IconStore | None): Currency icons.
            ex (Example): The item and price.
            key_pos (QPointF): Where the key is drawn.
            t (float): Animation time.

        Returns:
            None

        """
        depth = press(t, 0.1)
        label = self.page.key_or("rightclick_key", "Open")
        kw = key3d_width(label)
        total = kw + 12 + 14 + 12 + 26
        left = key_pos.x() - total / 2
        draw_backdrop(p, key_pos.x(), key_pos.y(), total)
        draw_key3d(p, left + kw / 2, key_pos.y(), label, depth)
        theme.text(p, left + kw + 12 + 7, key_pos.y() + 6, "or", font(12), INK3, "c")
        draw_mouse(p, left + total - 13, key_pos.y() + 2, depth)
        grow = ease(phase(t, 0.24, 0.5))
        if grow <= 0:
            return
        final = QRectF(318, 58, 262, 170)
        item = hovered_rect()
        r = QRectF(
            item.x() + (final.x() - item.x()) * grow,
            item.y() + (final.y() - item.y()) * grow,
            item.width() + (final.width() - item.width()) * grow,
            item.height() + (final.height() - item.height()) * grow,
        )
        p.save()
        p.setOpacity(min(1.0, grow * 1.4))
        if grow < 1:
            p.translate(r.x(), r.y())
            p.scale(r.width() / final.width(), r.height() / final.height())
            p.translate(-final.x(), -final.y())
        draw_dialog(p, icons, final, (str(ex.price), ex.currency), selected=ease(phase(t, 0.55, 0.66)))
        p.restore()
        note = ease(phase(t, 0.7, 0.86))
        if note > 0:
            theme.text(p, final.center().x(), final.bottom() + 30, "The price is selected, ready for the next key", font(11.5), faded(INK3, note), "c")

    def _paint_reprice(self, p: QPainter, icons: IconStore | None, ex: Example, key_pos: QPointF, t: float) -> None:
        """Paint the reprice step: the key, the dialog changing, then the result pop-up.

        Args:
            p (QPainter): Painter, scaled to the canvas.
            icons (IconStore | None): Currency icons.
            ex (Example): The reprice.
            key_pos (QPointF): Where the key is drawn.
            t (float): Animation time.

        Returns:
            None

        """
        page = self.page
        confirms = page.confirms()
        depth = press(t, 0.08)
        label = page.key_or("calcprice_key", "Reprice")
        kw = key3d_width(label)
        enter_label = page.key_or("enter_key", "Enter")
        ew = key3d_width(enter_label)
        appear = 0.0 if confirms else ease(phase(t, 0.56, 0.64))
        total = kw + (12 + ew) * appear
        left = key_pos.x() - total / 2
        draw_backdrop(p, key_pos.x(), key_pos.y(), total)
        draw_key3d(p, left + kw / 2, key_pos.y(), label, depth)
        typed = phase(t, 0.22, 0.38)
        old_num, new_num = str(ex.price), str(ex.new_price)
        if typed <= 0:
            num, sel = old_num, 1.0
        elif typed < 1:
            num, sel = new_num[: max(1, round(len(new_num) * typed))], 0.0
        else:
            num, sel = new_num, 0.0
        switched = ex.new_currency != ex.currency
        roll = phase(t, 0.4, 0.56) if switched else 0.0
        cid = ex.new_currency if roll >= 0.5 or not switched else ex.currency  # noqa: PLR2004
        menu = (1 - abs(roll * 2 - 1)) if switched and 0 < roll < 1 else 0.0
        if confirms:
            confirm = press(t, 0.6, 0.14)
        else:
            confirm = 0.0
            enter = press(t, 0.62, 0.16)
            draw_key3d(p, left + kw + 12 + ew / 2, key_pos.y(), enter_label, enter, alpha=appear)
        changed = ease(phase(t, 0.22, 0.3))
        dialog = QRectF(318, 40, 262, 170)
        draw_dialog(p, icons, dialog, (num, cid), selected=sel, changed=changed, confirm=confirm, menu=menu)
        result = ease(phase(t, 0.74, 0.9))
        if result > 0:
            parts: list[tuple[str, str | None, bool]] = [
                (f"{ex.price} {short_name(ex.currency)}", ex.currency, False),
                ("→", None, False),
                (f"{ex.new_price} {short_name(ex.new_currency)}", ex.new_currency, True),
                (f"{MINUS}{ex.cut:.0f}%", None, False),
            ]
            draw_popup(p, icons, dialog.center().x(), dialog.bottom() + 40 - 8 * (1 - result), parts, result)

    @staticmethod
    def _paint_callout(p: QPainter, target: QRectF, text: str, alpha: float) -> None:
        """Paint a small label under `target` with a short line pointing up at it.

        Args:
            p (QPainter): Painter.
            target (QRectF): What it points at.
            text (str): Label.
            alpha (float): Opacity.

        Returns:
            None

        """
        x = target.center().x()
        y = target.bottom() + 6
        p.setPen(QPen(faded(GOLD, 0.7 * alpha), 1.2, cap=Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(x, y), QPointF(x, y + 18))
        theme.text(p, x, y + 36, text, font(11.5, QFont.Weight.Medium), faded(GOLD, alpha), "c")


class Stepper(QWidget):
    """The four steps across the top: a progress bar each, the key and the step's name. Click to go to one."""

    H = 62
    GAP = 10

    def __init__(self, page: "GuidePage") -> None:
        """Create the stepper.

        Args:
            page (GuidePage): The guide.

        Returns:
            None

        """
        super().__init__()
        self.page = page
        self.setMouseTracking(True)
        self.setFixedHeight(self.H)
        self._hover: int | None = None

    def segment(self, index: int) -> QRectF:
        """Return a step's rectangle.

        Args:
            index (int): Step index.

        Returns:
            QRectF: Segment.

        """
        w = (self.width() - self.GAP * (STEPS - 1)) / STEPS
        return QRectF(index * (w + self.GAP), 0, w, self.H)

    def _index_at(self, pos: QPointF) -> int | None:
        """Return the step under a point.

        Args:
            pos (QPointF): Point.

        Returns:
            int | None: Step index, or None.

        """
        return next((i for i in range(STEPS) if self.segment(i).contains(pos)), None)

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
        steps = self.page.steps()
        current, done = self.page.current, self.page.done
        for i, step in enumerate(steps):
            r = self.segment(i)
            is_done, is_current = i in done, i == current
            bar = QRectF(r.left(), 0, r.width(), 3)
            bar_color = faded(LIVE, 0.85) if is_done else INK if is_current else QColor(255, 255, 255, 22)
            theme.rrect(p, bar, 1.5, bar_color)
            if i == self._hover and not is_current:
                theme.rrect(p, QRectF(r.left(), 8, r.width(), r.height() - 8), 8, QColor(255, 255, 255, 6))
            x = r.left() + 2
            label_color = INK if is_current else INK2 if is_done else INK3
            if step.key:
                kw = draw_keycap(p, x, 18, step.key)
                x += kw + 10
            else:
                draw_cursor(p, x + 6, 21, INK2 if (is_current or is_done) else INK3, 0.85)
                x += 26
            f_title = font(13, QFont.Weight.Medium)
            tw = theme.text(p, x, 34, SHORT_LABELS[i], f_title, label_color)
            if is_done:
                cx, cy = x + tw + 12, 29.5
                p.setPen(QPen(LIVE, 1.6, cap=Qt.PenCapStyle.RoundCap, join=Qt.PenJoinStyle.RoundJoin))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawPolyline([QPointF(cx - 4, cy), QPointF(cx - 1.2, cy + 2.8), QPointF(cx + 4, cy - 2.6)])
            f_sub = font(11.5)
            sub = QFontMetricsF(f_sub).elidedText(step.sub, Qt.TextElideMode.ElideRight, max(0.0, r.right() - r.left() - 4))
            theme.text(p, r.left() + 2, 55, sub, f_sub, INK3)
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
        super().__init__("How to use", "Four presses per item in your merchant tab.")
        self.c = controller
        self.sm = controller.settings_manager
        self.current = 0
        self.done: set[int] = set()
        self._status: tuple[int, str, QColor] | None = None  # step, text, colour
        self._seen: HotkeyEvent | None = None  # last copy or reprice, used as the example

        self.skip = button("Skip guide", on_click=self._skip)
        self.header.addWidget(self.skip, 0, Qt.AlignmentFlag.AlignTop)
        self.stepper = Stepper(self)
        self.stage = GuideStage(self)
        self.scene = self.stage  # older name
        self.body.addWidget(self.stepper)
        self.body.addSpacing(2)
        self.body.addWidget(self.stage, 1)
        self.body.addSpacing(6)
        self.body.addLayout(self._build_footer())
        self.body.addStretch(0)

        controller.event_received.connect(self.on_event)
        controller.prices_changed.connect(self.refresh)
        controller.hotkeys_changed.connect(lambda _on: self.refresh())
        controller.icons.icon_ready.connect(lambda _id: self.stage.update())
        self.sm.settings_changed.connect(lambda _field, _value: self.refresh())
        self.refresh()

    def _build_footer(self) -> QHBoxLayout:
        """Create the row under the stage: heading, caption and live progress, then Back/Next.

        Returns:
            QHBoxLayout: The row.

        """
        texts = QVBoxLayout()
        texts.setSpacing(4)
        self.heading = Label("", size=17, weight=QFont.Weight.Medium)
        self.heading.setFont(font(17, QFont.Weight.Medium, display=True, track=-0.015))
        self.caption = Label("", size=12.5, color=INK2)
        self.caption.setWordWrap(True)
        self.status = Label("", size=12.5, weight=QFont.Weight.Medium)
        self.status.setWordWrap(True)
        self.tips = Label("", size=12, color=INK3)
        self.tips.setWordWrap(True)
        texts.addWidget(self.heading)
        texts.addWidget(self.caption)
        texts.addWidget(self.status)
        texts.addWidget(self.tips)
        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        self.back = button("Back", on_click=lambda: self.go(self.current - 1))
        self.next = button("Next", primary=True, on_click=self._next)
        buttons.addWidget(self.back)
        buttons.addWidget(self.next)
        row = QHBoxLayout()
        row.setSpacing(24)
        row.setContentsMargins(2, 0, 0, 0)
        row.addLayout(texts, 1)
        row.addLayout(buttons, 0)
        row.setAlignment(buttons, Qt.AlignmentFlag.AlignTop)
        return row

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
            sub4 = "types it and confirms"
            caption4 = "PoEMarcut types the new price, switches the currency if it needs to, and confirms. That's one item done."
        else:
            sub4 = f"types it, then {confirm}" if confirm else "types it, then confirm"
            confirm_s = confirm or "the confirm key"
            caption4 = f"PoEMarcut types the new price and switches the currency if it needs to. Then press {confirm_s} to confirm."
        return [
            Step(
                "Hover an item",
                "in your merchant tab",
                "",
                "Hover an item in your merchant tab",
                "Open your shop in Path of Exile 2 and point at the item you want to sell for less. Its tooltip shows the price.",
            ),
            Step(
                "Copy it",
                "reads the price",
                copy,
                f"Press {copy_s} to copy it",
                "PoEMarcut copies the item's text and reads its price and currency.",
            ),
            Step(
                "Open the price",
                "or right-click it",
                open_key,
                f"Press {open_s} to open the price",
                "Or right-click the item. The price dialog opens with the price selected, ready for the next key.",
            ),
            Step("Reprice", sub4, reprice, f"Press {reprice_s} to reprice", caption4),
        ]

    def example(self) -> Example:
        """Return the price the stage shows: the last real copy or reprice, else the user's own currencies.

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
        """Show a step and play its animation.

        Args:
            index (int): Step index; clamped to 0-3.

        Returns:
            None

        """
        index = max(0, min(STEPS - 1, index))
        changed = index != self.current
        self.current = index
        self.refresh()
        if changed:
            self.stage.restart()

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

    def _skip(self) -> None:
        """Leave the guide for good.

        Returns:
            None

        """
        self.mark_seen()
        self.finished.emit()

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
            self.stage.restart()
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
        """Update texts, buttons and the stage.

        Returns:
            None

        """
        steps = self.steps()
        step = steps[self.current]
        self.heading.setText(step.heading)
        self.caption.setText(step.caption)
        text = self.status_text()
        self.status.setVisible(bool(text))
        if text and self._status is not None:
            self.status.setText(f"•  {text}")
            self.status.set_color(self._status[2])
        self.back.setEnabled(self.current > 0)
        last = self.current == STEPS - 1
        self.next.setText("Done" if last else "Next")
        keys = ", ".join(k for k in (self.c.key("copyitem_key"), self.c.key("rightclick_key"), self.c.key("calcprice_key")) if k)
        stop = self.c.key("stop_key")
        pause = f" {stop} pauses the hotkeys." if stop else ""
        self.tips.setText(f"Not selling? Repeat {keys} later for another cut.{pause}")
        self.tips.setVisible(last)
        if self.c.hotkeys_enabled:
            self.subtitle.setText("Four presses per item in your merchant tab. Try them in game: each step ticks off.")
        else:
            self.subtitle.setText("Four presses per item in your merchant tab. Switch the hotkeys on to try them.")
        self.stepper.update()
        self.stage.update()
