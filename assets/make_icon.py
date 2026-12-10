"""Draw PoEMarcut's icon (`icon.ico`) and the start-up splash (`splash.png`).

The mark is three falling price bars on a dark tile, the last one in PoE gold: the same price ladder
the window's logo shows. Small sizes are drawn on whole pixels so they stay sharp in the taskbar.

Run from the repo root: `poetry run python assets/make_icon.py`.
"""

import struct
import sys
from pathlib import Path

from PyQt6.QtCore import QBuffer, QByteArray, QIODevice, QPointF, QRectF, Qt
from PyQt6.QtGui import (
    QBrush,
    QColor,
    QGuiApplication,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
)

ASSETS = Path(__file__).resolve().parent
ICO_SIZES = (16, 20, 24, 32, 40, 48, 64, 96, 128, 256)

TILE_TOP = QColor("#2b2b30")
TILE_BOTTOM = QColor("#0c0c0e")
EDGE = QColor(255, 255, 255, 34)
BAR_TOP = QColor("#ffffff")
BAR_BOTTOM = QColor("#d4d4d8")
GOLD_TOP = QColor("#ecc977")
GOLD_BOTTOM = QColor("#c49a3e")


def _snap(v: float, size: int) -> float:
    """Round to whole pixels on small icons, where half pixels turn into blur.

    Args:
        v (float): A coordinate.
        size (int): Icon size in pixels.

    Returns:
        float: The coordinate, rounded when the icon is 48 px or smaller.

    """
    return float(round(v)) if size <= 48 else v  # noqa: PLR2004


def draw_icon(size: int) -> QImage:
    """Draw the icon at one size.

    Args:
        size (int): Width and height in pixels.

    Returns:
        QImage: The icon, transparent around the tile.

    """
    img = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)

    inset = 0.0 if size <= 24 else size * 0.04  # noqa: PLR2004 - tiny icons use every pixel
    tile = QRectF(inset, inset, size - 2 * inset, size - 2 * inset)
    radius = tile.width() * 0.24
    path = QPainterPath()
    path.addRoundedRect(tile, radius, radius)
    g = QLinearGradient(0, tile.top(), 0, tile.bottom())
    g.setColorAt(0, TILE_TOP)
    g.setColorAt(1, TILE_BOTTOM)
    p.fillPath(path, QBrush(g))
    if size >= 32:  # noqa: PLR2004 - a hairline edge only reads at larger sizes
        edge = QPainterPath()
        half = 0.5
        edge.addRoundedRect(tile.adjusted(half, half, -half, -half), radius - half, radius - half)
        p.setPen(QPen(EDGE, 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(edge)

    # Three falling bars, centred on the tile.
    w = tile.width()
    bar_w = w * 0.17
    gap = w * 0.075
    heights = (0.56, 0.38, 0.20)
    total = 3 * bar_w + 2 * gap
    left = tile.left() + (w - total) / 2
    base = tile.top() + w * 0.77
    p.setPen(Qt.PenStyle.NoPen)
    for i, h in enumerate(heights):
        x0 = _snap(left + i * (bar_w + gap), size)
        x1 = _snap(left + i * (bar_w + gap) + bar_w, size)
        y1 = _snap(base, size)
        y0 = _snap(base - w * h, size)
        rect = QRectF(x0, y0, max(1.0, x1 - x0), max(1.0, y1 - y0))
        top, bottom = (GOLD_TOP, GOLD_BOTTOM) if i == 2 else (BAR_TOP, BAR_BOTTOM)  # noqa: PLR2004
        bg = QLinearGradient(0, rect.top(), 0, rect.bottom())
        bg.setColorAt(0, top)
        bg.setColorAt(1, bottom)
        r = 0.0 if size <= 24 else rect.width() * 0.22  # noqa: PLR2004
        p.setBrush(QBrush(bg))
        p.drawRoundedRect(rect, r, r)
    p.end()
    return img


def draw_splash(size: int = 400) -> QImage:
    """Draw the splash shown while the exe unpacks: the icon with a soft shadow.

    Args:
        size (int): Width and height in pixels.

    Returns:
        QImage: The splash image.

    """
    img = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    icon_size = int(size * 0.8)
    off = (size - icon_size) / 2
    for i in range(12, 0, -1):  # soft shadow under the tile
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 7))
        grow = i * 1.6
        p.drawRoundedRect(
            QRectF(off - grow / 2, off + 6 - grow / 2, icon_size + grow, icon_size + grow),
            icon_size * 0.24,
            icon_size * 0.24,
        )
    p.drawImage(QPointF(off, off), draw_icon(icon_size))
    p.end()
    return img


def png_bytes(img: QImage) -> bytes:
    """Encode an image as PNG.

    Args:
        img (QImage): Image.

    Returns:
        bytes: PNG data.

    """
    data = QByteArray()
    buf = QBuffer(data)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "PNG")
    buf.close()
    return bytes(data)


def write_ico(path: Path, images: list[QImage]) -> None:
    """Write a multi-size .ico with PNG entries (Windows Vista and later).

    Args:
        path (Path): Output file.
        images (list[QImage]): One image per size.

    Returns:
        None

    """
    blobs = [png_bytes(im) for im in images]
    header = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + 16 * len(images)
    entries = b""
    for im, blob in zip(images, blobs, strict=True):
        side = im.width() if im.width() < 256 else 0  # noqa: PLR2004 - 0 means 256 in the ICO format
        entries += struct.pack("<BBBBHHII", side, side, 0, 0, 1, 32, len(blob), offset)
        offset += len(blob)
    path.write_bytes(header + entries + b"".join(blobs))


def main() -> int:
    """Write icon.ico and splash.png next to this script (and preview PNGs to a folder, if given).

    Returns:
        int: Exit code.

    """
    app = QGuiApplication(sys.argv[:1])  # noqa: F841 - QImage text and gradients need an app
    images = [draw_icon(s) for s in ICO_SIZES]
    write_ico(ASSETS / "icon.ico", images)
    draw_splash().save(str(ASSETS / "splash.png"))
    if len(sys.argv) > 1:
        out = Path(sys.argv[1])
        out.mkdir(parents=True, exist_ok=True)
        for s, im in zip(ICO_SIZES, images, strict=True):
            im.save(str(out / f"icon_{s}.png"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
