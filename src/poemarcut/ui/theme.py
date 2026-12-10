"""Colours, fonts and small painting helpers shared by the UI.

The look is monochrome and dark: near-black surfaces, 1px translucent hairlines, Inter for text.
Most surfaces are painted with QPainter (Qt style sheets have no shadows, gradients on borders or
letter-spacing), and real input widgets get a matching style sheet (`STYLE_SHEET`).
"""

import logging
import sys
from pathlib import Path

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QFontDatabase,
    QPainter,
    QPainterPath,
    QPen,
)

logger = logging.getLogger(__name__)

INK = QColor("#edf2f5")
INK2 = QColor("#a1a1a6")
INK3 = QColor("#6e6e73")
WIN = QColor("#0b0b0c")
GROUP = QColor("#111113")
FIELD = QColor("#09090a")
HAIR = QColor(255, 255, 255, 16)
HAIR2 = QColor(255, 255, 255, 26)
LIVE = QColor("#4ade80")
AMBER = QColor("#e8b04a")
DANGER = QColor("#f87171")

RADIUS = 10


def assets_dir() -> Path:
    """Return the bundled assets folder (also inside a PyInstaller bundle).

    Returns:
        Path: The assets folder.

    """
    base = getattr(sys, "_MEIPASS", None)
    if base is not None:
        return Path(base) / "assets"
    return Path(__file__).resolve().parents[3] / "assets"


def load_fonts() -> None:
    """Register the bundled Inter fonts with Qt (safe to call more than once).

    Returns:
        None

    """
    folder = assets_dir() / "fonts"
    for path in sorted(folder.glob("*.otf")):
        if QFontDatabase.addApplicationFont(str(path)) < 0:
            logger.warning("Could not load font %s", path)


def font(
    size: float,
    weight: QFont.Weight = QFont.Weight.Normal,
    *,
    display: bool = False,
    track: float = -0.01,
    tnum: bool = False,
) -> QFont:
    """Build an Inter font.

    Args:
        size (float): Pixel size.
        weight (QFont.Weight): Font weight.
        display (bool): Use Inter Display (for headings).
        track (float): Letter spacing as a fraction of the size (negative tightens).
        tnum (bool): Use tabular (fixed-width) digits, for numbers in columns.

    Returns:
        QFont: The font.

    """
    f = QFont("Inter Display" if display else "Inter")
    f.setPixelSize(round(size))
    f.setWeight(weight)
    f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, size * track)
    f.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    if tnum:
        f.setFeature(QFont.Tag("tnum"), 1)
    return f


def text(p: QPainter, x: float, y: float, s: str, f: QFont, c: QColor, align: str = "l") -> float:  # noqa: PLR0913, PLR0917
    """Draw a line of text with its baseline at `y`.

    Args:
        p (QPainter): Painter.
        x (float): Left edge (or right edge / centre, see `align`).
        y (float): Baseline.
        s (str): Text.
        f (QFont): Font.
        c (QColor): Colour.
        align (str): "l" (x is the left edge), "r" (right edge) or "c" (centre).

    Returns:
        float: The text's advance width.

    """
    p.setFont(f)
    p.setPen(c)
    adv = p.fontMetrics().horizontalAdvance(s)
    if align == "r":
        x -= adv
    elif align == "c":
        x -= adv / 2
    p.drawText(QPointF(x, y), s)
    return adv


def hline(p: QPainter, x1: float, x2: float, y: float, c: QColor = HAIR) -> None:
    """Draw a crisp 1px horizontal line.

    Args:
        p (QPainter): Painter.
        x1 (float): Start x.
        x2 (float): End x.
        y (float): Top of the line.
        c (QColor): Colour.

    Returns:
        None

    """
    p.setPen(QPen(c, 1))
    p.drawLine(QPointF(x1, y + 0.5), QPointF(x2, y + 0.5))


def rrect(p: QPainter, r: QRectF, radius: float, fill: QColor | QBrush | None, border: QColor | None = None) -> None:
    """Fill and/or stroke a rounded rectangle on whole-pixel edges.

    Args:
        p (QPainter): Painter.
        r (QRectF): Rectangle.
        radius (float): Corner radius.
        fill (QColor | QBrush | None): Fill, or None.
        border (QColor | None): 1px border colour, or None.

    Returns:
        None

    """
    path = QPainterPath()
    path.addRoundedRect(r.adjusted(0.5, 0.5, -0.5, -0.5), radius, radius)
    p.setPen(QPen(border, 1) if border is not None else Qt.PenStyle.NoPen)
    p.setBrush(fill if fill is not None else Qt.BrushStyle.NoBrush)
    p.drawPath(path)


def panel(p: QPainter, r: QRectF) -> None:
    """Paint a grouped-content panel: dark fill, hairline border and a faint top highlight.

    Args:
        p (QPainter): Painter.
        r (QRectF): Panel rectangle.

    Returns:
        None

    """
    rrect(p, r, RADIUS, GROUP, HAIR)
    hline(p, r.left() + 10, r.right() - 10, r.top(), QColor(255, 255, 255, 10))


def tag(p: QPainter, x: float, cy: float, label: str, color: QColor) -> float:
    """Paint a small pill label (e.g. "Low volume").

    Args:
        p (QPainter): Painter.
        x (float): Left edge.
        cy (float): Vertical centre.
        label (str): Text.
        color (QColor): Text colour; the fill is a faint version of it.

    Returns:
        float: The pill's width.

    """
    f = font(10.5, QFont.Weight.Medium, track=0)
    p.setFont(f)
    w = p.fontMetrics().horizontalAdvance(label) + 12
    fill = QColor(color)
    fill.setAlpha(28)
    rrect(p, QRectF(x, cy - 9, w, 18), 5, fill)
    text(p, x + 6, cy + 4, label, f, color)
    return w


STYLE_SHEET = f"""
* {{ outline: none; }}
QWidget {{ color: {INK.name()}; }}
QToolTip {{
    background: #161618; color: {INK.name()}; border: 1px solid rgba(255,255,255,0.10);
    border-radius: 6px; padding: 5px 8px;
}}
QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
QScrollBar:vertical {{ background: transparent; width: 8px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: rgba(255,255,255,0.12); border-radius: 3px; min-height: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ height: 0; background: none; }}
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {{
    background: {FIELD.name()}; border: 1px solid rgba(255,255,255,0.10); border-radius: 7px;
    padding: 0 10px; min-height: 30px; max-height: 30px; selection-background-color: #3a3a40;
}}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus, QComboBox:on {{
    border: 1px solid rgba(255,255,255,0.28);
}}
QSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{
    width: 0; border: none;
}}
QComboBox::drop-down {{ border: none; width: 24px; }}
QComboBox::down-arrow {{ image: none; width: 0; }}
QComboBox QAbstractItemView {{
    background: #141416; border: 1px solid rgba(255,255,255,0.10); border-radius: 8px; padding: 4px;
    selection-background-color: rgba(255,255,255,0.08); selection-color: {INK.name()};
}}
QMenu {{
    background: #141416; border: 1px solid rgba(255,255,255,0.10); border-radius: 8px; padding: 4px;
}}
QMenu::item {{ padding: 6px 14px; border-radius: 5px; }}
QMenu::item:selected {{ background: rgba(255,255,255,0.08); }}
QPushButton {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #1c1c1f, stop:1 #161618);
    border: 1px solid rgba(255,255,255,0.10); border-radius: 7px; padding: 0 12px;
    min-height: 28px; max-height: 28px; font-weight: 500;
}}
QPushButton:hover {{ background: #202024; }}
QPushButton:pressed {{ background: #141416; }}
QPushButton:disabled {{ color: {INK3.name()}; }}
QPushButton[primary="true"] {{ background: {INK.name()}; color: #111; border: none; }}
QPushButton[primary="true"]:hover {{ background: #ffffff; }}
"""
