"""Colours, fonts and small painting helpers shared by the UI.

The look is shadcn-like: dark (near-black surfaces, 1px translucent hairlines) or light (white and
#fafafa surfaces, black hairlines, soft shadows), with a mono or gold accent, and Inter for text.
Most surfaces are painted with QPainter (Qt style sheets have no shadows, gradients on borders or
letter-spacing), and real input widgets get a matching style sheet (`STYLE_SHEET`).

Colours are module-level QColor tokens (`INK`, `WIN`, `ACCENT`, ...) that other modules import by
name. `apply()` switches the theme by changing those objects in place, rebuilding the style sheet and
emitting `changes.changed`: painted widgets pick the new colours up on their next repaint, and widgets
that copy a colour into their own style sheet (e.g. `widgets.Label`) re-apply it on the signal.
"""

import logging
import sys
from pathlib import Path
from typing import Literal

from PyQt6.QtCore import QObject, QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QFontDatabase,
    QPainter,
    QPainterPath,
    QPen,
)
from PyQt6.QtWidgets import QApplication

logger = logging.getLogger(__name__)

Mode = Literal["dark", "light"]
Accent = Literal["mono", "gold"]
MODES: tuple[Mode, ...] = ("dark", "light")
ACCENTS: tuple[Accent, ...] = ("mono", "gold")

# A palette colour is "#rrggbb" or (red, green, blue, alpha).
Spec = str | tuple[int, int, int, int]

# name: (dark, light). Translucent white in dark (hairlines, lifts) becomes translucent black in light.
PALETTE: dict[str, tuple[Spec, Spec]] = {
    # Text
    "INK": ("#edf2f5", "#18181b"),
    "INK2": ("#a1a1a6", "#52525b"),
    "INK3": ("#6e6e73", "#6b6b73"),
    # Surfaces and lines
    "WIN": ("#0b0b0c", "#fafafa"),
    "GROUP": ("#111113", "#ffffff"),
    "FIELD": ("#09090a", "#ffffff"),
    "RAISED": ("#141416", "#ffffff"),  # menus and dropdown lists
    "HAIR": ((255, 255, 255, 16), (0, 0, 0, 18)),
    "HAIR2": ((255, 255, 255, 26), (0, 0, 0, 28)),
    "FIELD_BORDER": ((255, 255, 255, 26), (0, 0, 0, 30)),
    "MENU_HOVER": ((255, 255, 255, 20), (0, 0, 0, 12)),
    "SEPARATOR": ((255, 255, 255, 26), (0, 0, 0, 22)),
    "SCROLL": ((255, 255, 255, 31), (0, 0, 0, 40)),
    # Status (light variants pass 4.5:1 on white)
    "LIVE": ("#4ade80", "#15803d"),
    "AMBER": ("#e8b04a", "#b45309"),
    "DANGER": ("#f87171", "#dc2626"),
    "ON_DANGER": ("#edf2f5", "#ffffff"),
    "CLOSE_HOVER": ((232, 72, 72, 200), (220, 38, 38, 230)),
    # Buttons
    "BTN_TOP": ("#1c1c1f", "#ffffff"),
    "BTN_BOTTOM": ("#161618", "#fafafa"),
    "BTN_HOVER": ("#202024", "#f4f4f5"),
    "BTN_PRESSED": ("#141416", "#ebebed"),
    "BTN_BORDER": ((255, 255, 255, 26), (0, 0, 0, 30)),
    "DANGER_BG": ("#3b1c1c", "#fef2f2"),
    "DANGER_BG_HOVER": ("#4a2121", "#fee2e2"),
    "DANGER_BG_PRESSED": ("#2e1616", "#fecaca"),
    "DANGER_FG": ("#fecaca", "#b91c1c"),
    "DANGER_BORDER": ((248, 113, 113, 115), (220, 38, 38, 90)),
    # Tooltips: a dark bubble in both themes (as shadcn does)
    "TOOLTIP": ("#161618", "#18181b"),
    "TOOLTIP_BORDER": ((255, 255, 255, 26), (24, 24, 27, 255)),
    "POINTER_TIP": ("#222226", "#18181b"),
    "POINTER_TIP_BORDER": ((255, 255, 255, 40), (24, 24, 27, 255)),
    "TIP_INK": ("#edf2f5", "#fafafa"),
    # Controls
    "KEY_TOP": ("#202023", "#ffffff"),
    "KEY_BOTTOM": ("#151517", "#f4f4f5"),
    "KEY_WALL": ((0, 0, 0, 200), (0, 0, 0, 38)),
    "SEG_TRACK": ("#09090a", "#f4f4f5"),
    "SEG_TOP": ("#26262a", "#ffffff"),
    "SEG_BOTTOM": ("#1d1d20", "#ffffff"),
    "KNOB_OFF": ("#d4d4d8", "#ffffff"),
    "TOGGLE_OFF": ((255, 255, 255, 24), (0, 0, 0, 34)),
    "LIFT": ((0, 0, 0, 0), (0, 0, 0, 40)),  # soft shadow under raised controls (light only)
    # Window chrome
    "SHADE": ((0, 0, 0, 70), (0, 0, 0, 7)),  # over the sidebar
    "RIM_TOP": ((255, 255, 255, 40), (0, 0, 0, 22)),
    "RIM_MID": ((255, 255, 255, 14), (0, 0, 0, 18)),
    "RIM_BOTTOM": ((255, 255, 255, 10), (0, 0, 0, 22)),
    "MARK_TOP": ("#f4f6f8", "#3f3f46"),  # the app mark: a light tile in dark, a dark tile in light
    "MARK_BOTTOM": ("#c9ccd1", "#18181b"),
    "MARK_INK": ("#0b0b0c", "#fafafa"),
    # Pop-ups and dialogs
    "TOAST": ((17, 17, 19, 245), (255, 255, 255, 250)),
    "TOAST_BORDER": ((255, 255, 255, 28), (0, 0, 0, 26)),
    "SNACK": ("#1b1b1e", "#ffffff"),
    "SNACK_BORDER": ((255, 255, 255, 30), (0, 0, 0, 30)),
    "CARD": ("#151517", "#ffffff"),
    "SCRIM": ((0, 0, 0, 160), (24, 24, 27, 90)),
    # The Guide's stage: a stylized merchant tab, keys, a mouse and dialogs
    "STAGE_TOP": ("#111113", "#ffffff"),
    "STAGE_BOTTOM": ("#0b0b0c", "#f6f6f7"),
    "SCENE_TOP": ("#151518", "#ffffff"),
    "SCENE_BOTTOM": ("#0e0e10", "#fbfbfc"),
    "SCENE_CARD": ("#131316", "#ffffff"),
    "SCENE_DIALOG": ("#141417", "#ffffff"),
    "SCENE_POPUP": ((19, 19, 22, 250), (255, 255, 255, 252)),
    "BACKDROP": ((10, 10, 12, 236), (244, 244, 246, 240)),
    "KEY3D_WALL": ("#0a0a0b", "#d4d4d8"),
    "KEY3D_TOP": ("#2c2c31", "#ffffff"),
    "KEY3D_BOTTOM": ("#1b1b1f", "#f1f1f3"),
    "MOUSE": ("#1a1a1d", "#ffffff"),
    "CURSOR": ("#edf2f5", "#ffffff"),
    "CURSOR_EDGE": ((0, 0, 0, 230), (0, 0, 0, 230)),
    "RARE": ("#d8b45a", "#8a671b"),  # item rarities, deepened in light to read on white
    "MAGIC": ("#7d93ff", "#4f67e8"),
    "MAGIC_TEXT": ("#8fa0ff", "#3b54d4"),
    "NORMAL": ("#a7a7ad", "#8e8e96"),
    "GEM": ("#ff6b6b", "#e5484d"),
    "TEXT_SELECT": ((96, 140, 255, 130), (59, 110, 246, 70)),
}

# name: {(mode, accent): colour}. Mono is white on dark and near-black on light. Gold is a PoE gold,
# deepened on light so that white text on it and gold text on white both pass WCAG AA (4.5:1).
ACCENT_PALETTE: dict[str, dict[tuple[Mode, Accent], Spec]] = {
    "ACCENT": {("dark", "mono"): "#edf2f5", ("dark", "gold"): "#d8b45a", ("light", "mono"): "#18181b", ("light", "gold"): "#94701f"},
    "ACCENT_HOVER": {("dark", "mono"): "#ffffff", ("dark", "gold"): "#e3c26e", ("light", "mono"): "#2e2e33", ("light", "gold"): "#a27b24"},
    "ON_ACCENT": {("dark", "mono"): "#111111", ("dark", "gold"): "#1a1408", ("light", "mono"): "#fafafa", ("light", "gold"): "#ffffff"},
    "ACCENT_TEXT": {("dark", "mono"): "#edf2f5", ("dark", "gold"): "#d8b45a", ("light", "mono"): "#18181b", ("light", "gold"): "#8a671b"},
    "KNOB_ON": {("dark", "mono"): "#0b0b0c", ("dark", "gold"): "#1a1408", ("light", "mono"): "#ffffff", ("light", "gold"): "#ffffff"},
    "FOCUS": {
        ("dark", "mono"): (255, 255, 255, 71),
        ("dark", "gold"): (216, 180, 90, 150),
        ("light", "mono"): (0, 0, 0, 90),
        ("light", "gold"): (148, 112, 31, 160),
    },
    "SELECTION": {
        ("dark", "mono"): "#3a3a40",
        ("dark", "gold"): (216, 180, 90, 80),
        ("light", "mono"): "#d4d4d8",
        ("light", "gold"): (168, 132, 44, 64),
    },
}

# Light mode: overlays are black instead of white and a little weaker (black on white reads stronger
# than white on black at the same alpha); shadows are softer; white highlights are brighter.
LIGHT_TINT = 0.85
LIGHT_SHADOW = 0.25
LIGHT_SHEEN = 10


def _rgba(spec: Spec) -> tuple[int, int, int, int]:
    """Turn a palette entry into RGBA components.

    Args:
        spec (Spec): "#rrggbb" or (red, green, blue, alpha).

    Returns:
        tuple[int, int, int, int]: Red, green, blue and alpha, 0..255.

    """
    if isinstance(spec, str):
        c = QColor(spec)
        return c.red(), c.green(), c.blue(), 255
    return spec


def _token(name: str) -> QColor:
    """Create a colour token with its dark + mono value (the default theme).

    Args:
        name (str): Name in `PALETTE` or `ACCENT_PALETTE`.

    Returns:
        QColor: The colour.

    """
    spec = PALETTE[name][0] if name in PALETTE else ACCENT_PALETTE[name]["dark", "mono"]
    return QColor(*_rgba(spec))


INK = _token("INK")
INK2 = _token("INK2")
INK3 = _token("INK3")
WIN = _token("WIN")
GROUP = _token("GROUP")
FIELD = _token("FIELD")
RAISED = _token("RAISED")
HAIR = _token("HAIR")
HAIR2 = _token("HAIR2")
FIELD_BORDER = _token("FIELD_BORDER")
MENU_HOVER = _token("MENU_HOVER")
SEPARATOR = _token("SEPARATOR")
SCROLL = _token("SCROLL")
LIVE = _token("LIVE")
AMBER = _token("AMBER")
DANGER = _token("DANGER")
ON_DANGER = _token("ON_DANGER")
CLOSE_HOVER = _token("CLOSE_HOVER")
BTN_TOP = _token("BTN_TOP")
BTN_BOTTOM = _token("BTN_BOTTOM")
BTN_HOVER = _token("BTN_HOVER")
BTN_PRESSED = _token("BTN_PRESSED")
BTN_BORDER = _token("BTN_BORDER")
DANGER_BG = _token("DANGER_BG")
DANGER_BG_HOVER = _token("DANGER_BG_HOVER")
DANGER_BG_PRESSED = _token("DANGER_BG_PRESSED")
DANGER_FG = _token("DANGER_FG")
DANGER_BORDER = _token("DANGER_BORDER")
TOOLTIP = _token("TOOLTIP")
TOOLTIP_BORDER = _token("TOOLTIP_BORDER")
POINTER_TIP = _token("POINTER_TIP")
POINTER_TIP_BORDER = _token("POINTER_TIP_BORDER")
TIP_INK = _token("TIP_INK")
KEY_TOP = _token("KEY_TOP")
KEY_BOTTOM = _token("KEY_BOTTOM")
KEY_WALL = _token("KEY_WALL")
SEG_TRACK = _token("SEG_TRACK")
SEG_TOP = _token("SEG_TOP")
SEG_BOTTOM = _token("SEG_BOTTOM")
KNOB_OFF = _token("KNOB_OFF")
TOGGLE_OFF = _token("TOGGLE_OFF")
LIFT = _token("LIFT")
SHADE = _token("SHADE")
RIM_TOP = _token("RIM_TOP")
RIM_MID = _token("RIM_MID")
RIM_BOTTOM = _token("RIM_BOTTOM")
MARK_TOP = _token("MARK_TOP")
MARK_BOTTOM = _token("MARK_BOTTOM")
MARK_INK = _token("MARK_INK")
TOAST = _token("TOAST")
TOAST_BORDER = _token("TOAST_BORDER")
SNACK = _token("SNACK")
SNACK_BORDER = _token("SNACK_BORDER")
CARD = _token("CARD")
SCRIM = _token("SCRIM")
STAGE_TOP = _token("STAGE_TOP")
STAGE_BOTTOM = _token("STAGE_BOTTOM")
SCENE_TOP = _token("SCENE_TOP")
SCENE_BOTTOM = _token("SCENE_BOTTOM")
SCENE_CARD = _token("SCENE_CARD")
SCENE_DIALOG = _token("SCENE_DIALOG")
SCENE_POPUP = _token("SCENE_POPUP")
BACKDROP = _token("BACKDROP")
KEY3D_WALL = _token("KEY3D_WALL")
KEY3D_TOP = _token("KEY3D_TOP")
KEY3D_BOTTOM = _token("KEY3D_BOTTOM")
MOUSE = _token("MOUSE")
CURSOR = _token("CURSOR")
CURSOR_EDGE = _token("CURSOR_EDGE")
RARE = _token("RARE")
MAGIC = _token("MAGIC")
MAGIC_TEXT = _token("MAGIC_TEXT")
NORMAL = _token("NORMAL")
GEM = _token("GEM")
TEXT_SELECT = _token("TEXT_SELECT")
ACCENT = _token("ACCENT")
ACCENT_HOVER = _token("ACCENT_HOVER")
ON_ACCENT = _token("ON_ACCENT")
ACCENT_TEXT = _token("ACCENT_TEXT")
KNOB_ON = _token("KNOB_ON")
FOCUS = _token("FOCUS")
SELECTION = _token("SELECTION")

RADIUS = 10


class _Changes(QObject):
    """Announces theme switches (see `apply`)."""

    changed = pyqtSignal()


changes = _Changes()
_current: dict[str, str] = {"mode": "dark", "accent": "mono"}


def current() -> tuple[Mode, Accent]:
    """Return the theme in use.

    Returns:
        tuple[Mode, Accent]: Mode ("dark" or "light") and accent ("mono" or "gold").

    """
    return _current["mode"], _current["accent"]  # type: ignore[return-value]


def is_light() -> bool:
    """Whether the light theme is in use.

    Returns:
        bool: True in light mode.

    """
    return _current["mode"] == "light"


def apply(mode: str = "dark", accent: str = "mono") -> None:
    """Switch the theme: recolour every token in place, restyle the app and repaint it.

    Unknown values fall back to dark and mono, so a hand-edited settings file can't break the UI.
    Without a running QApplication only the tokens and `STYLE_SHEET` change.

    Args:
        mode (str): "dark" or "light".
        accent (str): "mono" or "gold".

    Returns:
        None

    """
    m: Mode = "light" if mode == "light" else "dark"
    a: Accent = "gold" if accent == "gold" else "mono"
    tokens = globals()
    for name, specs in PALETTE.items():
        tokens[name].setRgb(*_rgba(specs[MODES.index(m)]))
    for name, by_theme in ACCENT_PALETTE.items():
        tokens[name].setRgb(*_rgba(by_theme[m, a]))
    _current["mode"], _current["accent"] = m, a
    global STYLE_SHEET  # noqa: PLW0603 - rebuilt from the tokens on every switch
    STYLE_SHEET = style_sheet()
    app = QApplication.instance()
    if isinstance(app, QApplication):
        app.setStyleSheet(STYLE_SHEET)
    changes.changed.emit()
    if isinstance(app, QApplication):
        for widget in app.allWidgets():
            widget.update()


def tint(alpha: int) -> QColor:
    """Return a translucent overlay that sets a surface apart: white in dark, black in light.

    Args:
        alpha (int): Strength as in dark mode, 0..255 (light mode scales it to look alike).

    Returns:
        QColor: The overlay colour.

    """
    if is_light():
        return QColor(0, 0, 0, min(255, round(alpha * LIGHT_TINT)))
    return QColor(255, 255, 255, alpha)


def sheen(alpha: int) -> QColor:
    """Return a white highlight (top light, glow); stronger in light mode, where it sits on white.

    Args:
        alpha (int): Strength as in dark mode, 0..255.

    Returns:
        QColor: Translucent white.

    """
    return QColor(255, 255, 255, min(255, alpha * LIGHT_SHEEN) if is_light() else alpha)


def shadow(alpha: int, light: float = LIGHT_SHADOW) -> QColor:
    """Return a shadow colour, softer in light mode.

    Args:
        alpha (int): Strength as in dark mode, 0..255.
        light (float): How much of it is left in light mode.

    Returns:
        QColor: Translucent black.

    """
    return QColor(0, 0, 0, round(alpha * light) if is_light() else alpha)


def with_alpha(color: QColor, alpha: int) -> QColor:
    """Return a copy of a colour with another alpha (the token itself is left alone).

    Args:
        color (QColor): Colour.
        alpha (int): New alpha, 0..255.

    Returns:
        QColor: The copy.

    """
    c = QColor(color)
    c.setAlpha(alpha)
    return c


def grain_opacity() -> float:
    """Return how strongly the window's film grain shows.

    Returns:
        float: Opacity, 0..1.

    """
    return 0.02 if is_light() else 0.03


def css(color: QColor) -> str:
    """Write a colour for a Qt style sheet.

    Args:
        color (QColor): Colour.

    Returns:
        str: "#rrggbb", or "#aarrggbb" when translucent.

    """
    return color.name(QColor.NameFormat.HexArgb if color.alpha() < 255 else QColor.NameFormat.HexRgb)  # noqa: PLR2004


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
    """Paint a grouped-content panel: fill, hairline border and a faint top highlight.

    In light mode the panel stands on a 1px soft shadow instead (inside `r`, so it isn't clipped).

    Args:
        p (QPainter): Painter.
        r (QRectF): Panel rectangle.

    Returns:
        None

    """
    if is_light():
        rrect(p, r.adjusted(0, 1, 0, 0), RADIUS, shadow(40))
        r = r.adjusted(0, 0, 0, -1)
    rrect(p, r, RADIUS, GROUP, HAIR)
    hline(p, r.left() + 10, r.right() - 10, r.top(), sheen(10))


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


def style_sheet() -> str:
    """Build the app style sheet from the current tokens.

    Returns:
        str: The style sheet.

    """
    return f"""
* {{ outline: none; }}
QWidget {{ color: {css(INK)}; }}
QToolTip {{
    background: {css(TOOLTIP)}; color: {css(TIP_INK)}; border: 1px solid {css(TOOLTIP_BORDER)};
    border-radius: 6px; padding: 5px 8px;
}}
QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
QScrollBar:vertical {{ background: transparent; width: 8px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {css(SCROLL)}; border-radius: 3px; min-height: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ height: 0; background: none; }}
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {{
    background: {css(FIELD)}; border: 1px solid {css(FIELD_BORDER)}; border-radius: 7px;
    padding: 0 10px; min-height: 30px; max-height: 30px; selection-background-color: {css(SELECTION)};
    selection-color: {css(INK)};
}}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus, QComboBox:on {{
    border: 1px solid {css(FOCUS)};
}}
QSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{
    width: 0; border: none;
}}
QComboBox::drop-down {{ border: none; width: 24px; }}
QComboBox::down-arrow {{ image: none; width: 0; }}
QComboBox QAbstractItemView {{
    background: {css(RAISED)}; border: 1px solid {css(FIELD_BORDER)}; border-radius: 8px; padding: 4px;
    selection-background-color: {css(MENU_HOVER)}; selection-color: {css(INK)};
}}
QMenu {{
    background: {css(RAISED)}; border: 1px solid {css(FIELD_BORDER)}; border-radius: 8px; padding: 4px;
}}
QMenu::item {{ padding: 6px 14px; border-radius: 5px; }}
QMenu::item:selected {{ background: {css(MENU_HOVER)}; }}
QMenu::separator {{ height: 1px; background: {css(SEPARATOR)}; margin: 4px 8px; }}
QPushButton {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {css(BTN_TOP)}, stop:1 {css(BTN_BOTTOM)});
    border: 1px solid {css(BTN_BORDER)}; border-radius: 7px; padding: 0 12px;
    min-height: 28px; max-height: 28px; font-weight: 500;
}}
QPushButton:hover {{ background: {css(BTN_HOVER)}; }}
QPushButton:pressed {{ background: {css(BTN_PRESSED)}; }}
QPushButton:disabled {{ color: {css(INK3)}; }}
QPushButton[primary="true"] {{ background: {css(ACCENT)}; color: {css(ON_ACCENT)}; border: none; }}
QPushButton[primary="true"]:hover {{ background: {css(ACCENT_HOVER)}; }}
"""


def danger_button_style() -> str:
    """Build the style sheet of a destructive button (e.g. "Turn on anyway").

    Returns:
        str: A per-widget style sheet.

    """
    return (
        f"QPushButton {{ background: {css(DANGER_BG)}; color: {css(DANGER_FG)}; border: 1px solid {css(DANGER_BORDER)}; }}"
        f"QPushButton:hover {{ background: {css(DANGER_BG_HOVER)}; }}"
        f"QPushButton:pressed {{ background: {css(DANGER_BG_PRESSED)}; }}"
    )


STYLE_SHEET = style_sheet()
