"""The About page: version and update check, where the code lives, and whether the tool is allowed by GGG's rules."""

from PyQt6.QtCore import QTimer, QUrl
from PyQt6.QtGui import QDesktopServices, QFont, QPainter, QPaintEvent, QPen
from PyQt6.QtWidgets import QApplication, QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from poemarcut import __version__, paths, update
from poemarcut.ui.controller import Controller
from poemarcut.ui.fmt import clock
from poemarcut.ui.pages import Page
from poemarcut.ui.theme import AMBER, HAIR2, INK, INK2, INK3, LIVE
from poemarcut.ui.widgets import Label, Panel, button

# Quoted word for word from GGG's developer docs ("API Policies and Third-Party Requirements"),
# each with how PoEMarcut follows it. Notes name the user's keys: {copy}, {open} and {price} are filled in.
POLICY_QUOTES: tuple[tuple[str, str], ...] = (
    (
        (
            "Macros must be invoked manually by the user (automated invocations such as but not limited to: timers, "
            "reacting to file changes, or from reading the screen are not allowed)."
        ),
        "You press every key. PoEMarcut has no timers or auto-repeat and never watches the screen.",
    ),
    (
        "Each macro invocation must have one set function (it cannot cycle between actions).",
        "{copy} always copies the item, {open} always opens the price dialog, {price} always sets the new price.",
    ),
    (
        (
            "The resulting function may only perform one action that interacts with the game "
            "(sending a single chat message or command counts as one action)."
        ),
        (
            "That's why copying, opening the dialog and repricing are three separate keys. {price} fills in and confirms "
            "one price for one item, the way one chat message is typed and sent."
        ),
    ),
    (
        "Reading from the screen or clipboard may only be performed once per manual key press.",
        "{copy} and {price} each read the clipboard once. Nothing reads the screen or the game's memory.",
    ),
    (
        (
            "Introducing features against these guidelines or our Terms of Use can result in account termination "
            "for you as well as your users."
        ),
        (
            "Out of the box every key does one action. Developer mode (on the Hotkeys page, off unless you turn it on) "
            "puts three into one key, against these rules, at your own risk. Nothing in PoEMarcut runs on its own."
        ),
    ),
)
GGG_NOTICE = "This product isn't affiliated with or endorsed by Grinding Gear Games in any way."
RESTART_DELAY_MS = 600  # long enough to read "Restarting…" before the window closes
MB = 1024 * 1024
BUSY_TEXTS = ("Update now", "Downloading…", "Restarting…")  # the update button is sized to fit each


def policy_note(note: str, controller: Controller) -> str:
    """Fill the user's hotkeys into a policy note.

    Args:
        note (str): Note from `POLICY_QUOTES`, with {copy}, {open} and {price} placeholders.
        controller (Controller): App state, for the bound keys.

    Returns:
        str: The note with key names, e.g. "F1 always copies the item, ...".

    """
    return note.format(
        copy=controller.key("copyitem_key"),
        open=controller.key("rightclick_key"),
        price=controller.key("calcprice_key"),
    )


def download_text(done: int, total: int) -> str:
    """Describe download progress in whole megabytes.

    Args:
        done (int): Bytes downloaded.
        total (int): Size of the file in bytes.

    Returns:
        str: E.g. "Downloading 12 of 47 MB".

    """
    total_mb = max(1, round(total / MB))
    return f"Downloading {min(total_mb, done // MB)} of {total_mb} MB"


def update_hint(  # noqa: PLR0911 - one sentence per state
    result: update.UpdateResult | None,
    *,
    checking: bool,
    download: tuple[int, int] | None = None,
    restarting: bool = False,
    install_failed: bool = False,
) -> tuple[str, str]:
    """Describe the update check (and a running update) for the version row.

    Args:
        result (update.UpdateResult | None): Last check, if any.
        checking (bool): A check is running.
        download (tuple[int, int] | None): (bytes downloaded, total) while "Update now" downloads.
        restarting (bool): The update is verified and the app is about to restart into it.
        install_failed (bool): "Update now" failed, so the release page was opened instead.

    Returns:
        tuple[str, str]: Text and tone ("ok", "warn", "new" or "muted").

    """
    if restarting:
        return "Restarting…", "new"
    if download is not None:
        return download_text(*download), "new"
    if checking:
        return "Checking GitHub for a newer version…", "muted"
    if result is None:
        return "Not checked yet.", "muted"
    at = clock(result.checked_at)
    if result.state == update.AVAILABLE:
        version = result.latest.lstrip("vV") if result.latest else "?"
        if install_failed:
            return f"Couldn't update from the app. Get version {version} from the release page.", "warn"
        return f"Version {version} is out. You have {__version__}.", "new"
    if result.state == update.LATEST:
        return f"You're on the latest version. Checked at {at}.", "ok"
    if result.state == update.NO_RELEASES:
        return f"No releases on GitHub yet, so there's nothing newer. Checked at {at}.", "muted"
    return f"Couldn't reach GitHub. Checked at {at}.", "warn"


class QuoteRow(QWidget):
    """A quoted rule with a bar on its left and how PoEMarcut follows it underneath."""

    def __init__(self, quote: str, note: str) -> None:
        """Create the row.

        Args:
            quote (str): GGG's words.
            note (str): How PoEMarcut follows them.

        Returns:
            None

        """
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(30, 12, 16, 12)
        lay.setSpacing(5)
        self.quote = Label(f"“{quote}”", size=12.5, color=INK)
        self.quote.setWordWrap(True)
        self.note = Label(note, size=12, color=INK3)
        self.note.setWordWrap(True)
        lay.addWidget(self.quote)
        lay.addWidget(self.note)

    def paintEvent(self, _event: QPaintEvent | None) -> None:  # noqa: N802
        """Paint the quote bar.

        Args:
            _event (QPaintEvent | None): Paint event.

        Returns:
            None

        """
        p = QPainter(self)
        p.setPen(QPen(HAIR2, 2))
        top = self.quote.geometry().top() + 2
        p.drawLine(17, top, 17, self.quote.geometry().bottom() - 1)
        p.end()


class TextRow(QWidget):
    """A row with a title and a wrapped paragraph."""

    def __init__(self, title: str, body: str, control: QWidget | None = None) -> None:
        """Create the row.

        Args:
            title (str): Heading.
            body (str): Paragraph.
            control (QWidget | None): Optional control on the right of the heading.

        Returns:
            None

        """
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(6)
        head = QHBoxLayout()
        head.setSpacing(12)
        self.title = Label(title, size=13, weight=QFont.Weight.Medium)
        head.addWidget(self.title, 1)
        if control is not None:
            head.addWidget(control)
        lay.addLayout(head)
        self.body = Label(body, size=12.5, color=INK2)
        self.body.setWordWrap(True)
        lay.addWidget(self.body)


class AboutPage(Page):
    """Version, update check, links and the GGG policy."""

    def __init__(self, controller: Controller) -> None:
        """Create the page.

        Args:
            controller (Controller): App state.

        Returns:
            None

        """
        super().__init__("About", "PoEMarcut for Path of Exile 2.")
        self.c = controller

        app = Panel()
        controls = QWidget()
        lay = QHBoxLayout(controls)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        self.check_button = button("Check for updates", on_click=controller.check_update)
        self.whats_new_button = button("What's new", on_click=lambda: _open(update.GITHUB_RELEASE_URL))
        self.whats_new_button.setVisible(False)
        # "Update now" when this copy can replace itself (poemarcut.exe on Windows), else "Open release page".
        self.download_button = button("Update now", primary=True, on_click=self._update_now)
        self.download_button.setVisible(False)
        widths = []
        for text in BUSY_TEXTS:  # keep the button from jumping as its text changes
            self.download_button.setText(text)
            widths.append(self.download_button.sizeHint().width())
        self.download_button.setMinimumWidth(max(widths))
        lay.addWidget(self.check_button)
        lay.addWidget(self.whats_new_button)
        lay.addWidget(self.download_button)
        self.version_row = app.add_row(f"Version {__version__}", "", controls)
        app.add_row(
            "Source code",
            "github.com/fedekotek/poemarcut. This fork is Path of Exile 2 only.",
            button("Open on GitHub", on_click=lambda: _open(update.GITHUB_REPO_URL)),
        )
        app.add_row(
            "Original project",
            "A fork of PoEMarcut by cdrg (github.com/cdrg/poemarcut). Thanks for the groundwork.",
            button("View original", on_click=lambda: _open(update.UPSTREAM_REPO_URL)),
        )
        app.add_row(
            "License",
            "Free software under GPLv3, like the original. Modified by fedekotek, 2026.",
            button("View license", on_click=lambda: _open(update.LICENSE_URL)),
        )
        folder = button("Open folder", on_click=lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(paths.app_dir()))))
        app.add_row("Settings, history and log", str(paths.app_dir()), folder)
        self.add(app)

        policy = Panel()
        policy.add(
            TextRow(
                "Is this allowed?",
                "PoEMarcut is built to follow the rules Grinding Gear Games sets for third-party tools. GGG hasn't "
                "reviewed or approved it, so this is our reading of their policy, quoted word for word below. "
                "Use it at your own risk.",
            )
        )
        self.dev_row = policy.add_row("Developer mode is on", "", button("Turn off", on_click=self._turn_off_dev_mode))
        self.dev_row.label.set_color(AMBER)
        self.quotes = [policy.add(QuoteRow(q, policy_note(n, controller))) for q, n in POLICY_QUOTES]
        policy.add_row(
            "Source",
            "GGG developer docs, “API Policies and Third-Party Requirements”.",
            button("Read GGG's policy", on_click=lambda: _open(update.GGG_POLICY_URL)),
        )
        self.notice = Label(GGG_NOTICE, size=12, color=INK3)
        notice_row = QWidget()
        nl = QVBoxLayout(notice_row)
        nl.setContentsMargins(16, 12, 16, 12)
        nl.addWidget(self.notice)
        policy.add(notice_row)
        self.add(policy)
        self.finish()

        controller.update_status.connect(lambda _r: self._show_update())
        controller.checking_update_changed.connect(lambda _b: self._show_update())
        controller.update_download_progress.connect(lambda _done, _total: self._show_update())
        controller.update_download_finished.connect(self._on_update_ready)
        controller.update_download_failed.connect(self._on_update_failed)
        controller.settings_manager.settings_changed.connect(self._on_setting_changed)
        self._show_update()
        self._show_dev_mode()

    def _on_setting_changed(self, field: str, _value: object) -> None:
        """Rename the keys in the policy notes when a hotkey changes.

        Args:
            field (str): "section.field" that changed.
            _value (object): New value.

        Returns:
            None

        """
        if field in {"logic.dev_mode", "keys.combo_key"}:
            self._show_dev_mode()
        if not field.startswith("keys."):
            return
        for row, (_quote, note) in zip(self.quotes, POLICY_QUOTES, strict=True):
            row.note.setText(policy_note(note, self.c))

    def _show_dev_mode(self) -> None:
        """Warn, above the rules, while developer mode breaks them.

        Returns:
            None

        """
        settings = self.c.settings_manager.settings
        on = bool(settings.logic.dev_mode)
        self.dev_row.setVisible(on)
        if on:
            self.dev_row.hint.setText(
                f"{str(settings.keys.combo_key).upper()} copies, opens and reprices in one press, which breaks the "
                "third and fourth rules below. Your account can be banned for it."
            )
            self.dev_row.hint.setVisible(True)

    def _turn_off_dev_mode(self) -> None:
        """Turn developer mode off.

        Returns:
            None

        """
        self.c.settings_manager.update("logic", dev_mode=False)

    def _show_update(self) -> None:
        """Show the latest update check, or how far "Update now" has got.

        Returns:
            None

        """
        c = self.c
        text, tone = update_hint(
            c.update_result,
            checking=c.checking_update,
            download=c.update_download_bytes if c.downloading_update else None,
            restarting=c.restarting_for_update,
            install_failed=c.update_install_failed,
        )
        color = {"ok": LIVE, "warn": AMBER, "new": INK}.get(tone, INK3)
        self.version_row.hint.setText(text)
        self.version_row.hint.set_color(color)
        self.version_row.hint.setVisible(True)
        result = c.update_result
        available = result is not None and result.state == update.AVAILABLE
        installable = c.can_install_update()
        busy = c.downloading_update or c.restarting_for_update
        self.check_button.setVisible(not available)  # a newer version is already known; updating is the action now
        self.check_button.setEnabled(not c.checking_update)
        self.check_button.setText("Checking…" if c.checking_update else "Check for updates")
        self.whats_new_button.setVisible(available and installable)
        self.download_button.setVisible(available)
        self.download_button.setEnabled(not busy)
        _set_primary(self.download_button, primary=not busy)  # the theme has no disabled look for primary buttons
        if c.restarting_for_update:
            self.download_button.setText("Restarting…")
        elif c.downloading_update:
            self.download_button.setText("Downloading…")
        else:
            self.download_button.setText("Update now" if installable else "Open release page")

    def _update_now(self) -> None:
        """Start the update, or open the release page when this copy can't update itself.

        Returns:
            None

        """
        if not self.c.install_update():
            _open(update.GITHUB_RELEASE_URL)
        self._show_update()

    def _on_update_ready(self, _path: str) -> None:
        """Show "Restarting…", then quit so the install script can swap in the new version.

        Args:
            _path (str): The verified new exe.

        Returns:
            None

        """
        self._show_update()
        QTimer.singleShot(RESTART_DELAY_MS, self._quit_app)

    def _on_update_failed(self, _message: str) -> None:
        """Open the release page after "Update now" failed (the snackbar says why).

        Args:
            _message (str): What the user was told.

        Returns:
            None

        """
        _open(update.GITHUB_RELEASE_URL)
        self._show_update()

    def _quit_app(self) -> None:
        """Quit through the window's normal quit path (saves, stops the hotkeys, hides the tray icon), without the session summary.

        Returns:
            None

        """
        quit_window = getattr(self.window(), "quit", None)
        if callable(quit_window):
            try:
                quit_window(summary=False)
            except TypeError:  # a window whose quit() takes no arguments
                quit_window()
            return
        app = QApplication.instance()
        if app is not None:
            app.quit()


def _set_primary(b: QPushButton, *, primary: bool) -> None:
    """Switch a button between the primary and the normal style.

    Args:
        b (QPushButton): Button.
        primary (bool): Use the primary style.

    Returns:
        None

    """
    value = "true" if primary else "false"
    if b.property("primary") == value:
        return
    b.setProperty("primary", value)
    style = b.style()
    if style is not None:
        style.unpolish(b)
        style.polish(b)


def _open(url: str) -> None:
    """Open a link in the browser.

    Args:
        url (str): Link.

    Returns:
        None

    """
    QDesktopServices.openUrl(QUrl(url))


__all__ = ["AboutPage"]
