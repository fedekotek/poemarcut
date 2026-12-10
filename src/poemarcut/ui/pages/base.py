"""The base of every page: a scrollable column with a title, a subtitle, an optional header control and panels."""

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import QHBoxLayout, QScrollArea, QVBoxLayout, QWidget

from poemarcut.ui.theme import INK3, font
from poemarcut.ui.widgets import Label


class Page(QScrollArea):
    """A scrollable page with a title, a subtitle, an optional header control and panels."""

    def __init__(self, title: str, subtitle: str = "") -> None:
        """Create the page.

        Args:
            title (str): Page title.
            subtitle (str): Line under the title.

        Returns:
            None

        """
        super().__init__()
        self.setWidgetResizable(True)
        self.setFrameShape(QScrollArea.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QWidget()
        body.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setWidget(body)
        self.body = QVBoxLayout(body)
        self.body.setContentsMargins(28, 22, 28, 16)
        self.body.setSpacing(12)
        header = QHBoxLayout()
        header.setSpacing(12)
        texts = QVBoxLayout()
        texts.setSpacing(3)
        self.title = Label(title, size=20, weight=QFont.Weight.Medium)
        self.title.setFont(font(20, QFont.Weight.Medium, display=True, track=-0.02))
        self.subtitle = Label(subtitle, size=12.5, color=INK3)
        self.subtitle.setWordWrap(True)
        texts.addWidget(self.title)
        texts.addWidget(self.subtitle)
        header.addLayout(texts, 1)
        self.header = header
        self.body.addLayout(header)
        self.body.addSpacing(4)

    def add(self, widget: QWidget, stretch: int = 0) -> QWidget:
        """Append a panel or other widget.

        Args:
            widget (QWidget): Widget to add.
            stretch (int): Layout stretch.

        Returns:
            QWidget: The same widget.

        """
        self.body.addWidget(widget, stretch)
        return widget

    def section(self, title: str) -> Label:
        """Add a small heading that starts a group of panels.

        Args:
            title (str): Heading text.

        Returns:
            Label: The heading.

        """
        if getattr(self, "_has_section", False):  # the first one sits right under the page title
            self.body.addSpacing(10)
        self._has_section = True
        label = Label(title, size=12, color=INK3, weight=QFont.Weight.Medium)
        label.setContentsMargins(4, 0, 4, 0)
        self.body.addWidget(label)
        return label

    def finish(self) -> None:
        """Push content to the top.

        Returns:
            None

        """
        self.body.addStretch(1)


__all__ = ["Page"]
