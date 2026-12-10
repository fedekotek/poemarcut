"""Keep one PoEMarcut running at a time.

Two copies would mean two global keyboard hooks, so every F3 would copy, paste and confirm twice, which
breaks GGG's one-action-per-key-press rule. The first copy takes a lock file in the app folder and listens
on a local socket (a named pipe on Windows); a second copy finds the lock taken, asks the first one to show
its window and exits.

The lock is a `QLockFile`: it holds the file open while the app runs (so no other copy can remove it), and a
lock left behind by a crash is noticed and taken over, because its process is gone.
"""

import ctypes
import hashlib
import logging
import os
import platform
import time
from pathlib import Path

from PyQt6.QtCore import QLockFile, QObject, pyqtSignal
from PyQt6.QtNetwork import QLocalServer, QLocalSocket

from poemarcut import paths

logger = logging.getLogger(__name__)

LOCK_FILE_NAME = "poemarcut.lock"
# A lock file older than this whose process can't be checked is treated as left over by a crash. A running
# copy keeps its lock file open, so it can't be removed under it however old it is.
STALE_LOCK_MS = 30_000
SHOW_MESSAGE = b"show"
MAX_MESSAGE_BYTES = 64  # anything longer isn't from PoEMarcut
CONNECT_TRIES = 10  # the first copy may have just taken the lock and not be listening yet
CONNECT_RETRY_SECONDS = 0.2
TIMEOUT_MS = 1000
READ_WAIT_MS = 500  # how long the first copy waits for a new client's message


def server_name(folder: Path) -> str:
    """Return the local socket name for an app folder.

    Each folder gets its own name, so tests (and portable copies) with their own ``POEMARCUT_HOME`` don't
    talk to the copy the user is running, and each Windows user has their own.

    Args:
        folder (Path): The app folder.

    Returns:
        str: A short name usable as a pipe or socket name.

    """
    key = os.path.normcase(str(folder.absolute()))
    return "poemarcut-" + hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]


def _allow_foreground(pid: int) -> None:
    """Let the running copy bring its window to the front (Windows only; a no-op elsewhere).

    Windows only lets the app that got the last input take the foreground. The user just started this
    copy, so it may pass that right on to the running one.

    Args:
        pid (int): Process id of the running copy (0 if unknown).

    Returns:
        None

    """
    if platform.system() != "Windows" or pid <= 0:
        return
    try:
        ctypes.windll.user32.AllowSetForegroundWindow(pid)  # type: ignore[attr-defined]
    except (AttributeError, OSError):
        logger.debug("AllowSetForegroundWindow failed", exc_info=True)


class SingleInstance(QObject):
    """The app's lock file and the local server that hears from copies started later."""

    # emitted when another copy asks this one to show its window
    show_requested = pyqtSignal()

    def __init__(self, folder: Path | None = None, parent: QObject | None = None) -> None:
        """Prepare the lock (call `acquire` to take it). Needs a QApplication for the server's signals.

        Args:
            folder (Path | None): Folder for the lock file and the socket name; defaults to the app folder.
            parent (QObject | None): Qt parent.

        Returns:
            None

        """
        super().__init__(parent)
        self.folder = folder if folder is not None else paths.app_dir()
        self.name = server_name(self.folder)
        self._lock = QLockFile(str(self.folder / LOCK_FILE_NAME))
        self._lock.setStaleLockTime(STALE_LOCK_MS)
        self._server: QLocalServer | None = None

    @property
    def listening(self) -> bool:
        """Whether this copy holds the lock and is listening for other copies.

        Returns:
            bool: True once `acquire` has started the server.

        """
        return self._server is not None and self._server.isListening()

    def acquire(self, wait_ms: int = 0) -> bool:
        """Take the lock and start listening for copies started later.

        Args:
            wait_ms (int): How long to wait for another copy to release the lock (a restart's new copy waits
                for the old one); 0 to give up at once.

        Returns:
            bool: True if this is the only copy; False if another copy holds the lock.

        """
        if self._lock.isLocked():
            return True
        if not self._lock.tryLock(max(0, wait_ms)):
            if self._lock.error() != QLockFile.LockError.LockFailedError:
                # can't create the lock file at all (permissions, read-only folder): run rather than not start
                logger.warning("Could not create the lock file in %s (%s); not checking for other copies", self.folder, self._lock.error())
                return True
            return False
        self._listen()
        return True

    def _listen(self) -> None:
        """Start the local server (called with the lock held).

        Returns:
            None

        """
        server = QLocalServer(self)
        QLocalServer.removeServer(self.name)  # a socket file left by a crash (Unix); safe, as we hold the lock
        if not server.listen(self.name):
            logger.warning("Could not listen for other copies on %s: %s", self.name, server.errorString())
            server.deleteLater()
            return
        server.newConnection.connect(self._on_new_connection)
        self._server = server

    def _on_new_connection(self) -> None:
        """Read the message of each new client.

        Returns:
            None

        """
        server = self._server
        while server is not None and server.hasPendingConnections():
            sock = server.nextPendingConnection()
            if sock is None:
                break
            sock.readyRead.connect(lambda s=sock: self._read(s))
            sock.disconnected.connect(lambda s=sock: self._on_disconnected(s))
            if not sock.canReadLine():
                # On Windows the pipe's data often isn't buffered yet, and a client that already hung up
                # would never send readyRead. A second copy only connects at its start, so a short wait is fine.
                sock.waitForReadyRead(READ_WAIT_MS)
            self._read(sock)

    def _on_disconnected(self, sock: QLocalSocket) -> None:
        """Read whatever a client sent before hanging up, then free its socket.

        Args:
            sock (QLocalSocket): The client.

        Returns:
            None

        """
        if sock.bytesAvailable():
            self._read(sock)
        sock.deleteLater()

    def _read(self, sock: QLocalSocket) -> None:
        """Handle a client's message once its line is complete: "show" emits `show_requested`.

        Args:
            sock (QLocalSocket): The client.

        Returns:
            None

        """
        if not sock.canReadLine():
            if sock.bytesAvailable() > MAX_MESSAGE_BYTES:
                sock.abort()
            return
        if sock.property("handled"):
            return
        sock.setProperty("handled", True)  # noqa: FBT003
        message = bytes(sock.readLine(MAX_MESSAGE_BYTES + 1)).strip()
        sock.disconnectFromServer()
        if message == SHOW_MESSAGE:
            logger.info("Another copy of PoEMarcut was started; showing this one")
            self.show_requested.emit()
        else:
            logger.warning("Ignoring an unknown message on %s", self.name)

    def notify_running(self) -> bool:
        """Ask the copy that holds the lock to show its window.

        Returns:
            bool: True if the message was sent; False if no running copy answered.

        """
        _ok, pid, _host, _app = self._lock.getLockInfo()
        _allow_foreground(int(pid or 0))
        message = SHOW_MESSAGE + b"\n"
        for attempt in range(CONNECT_TRIES):
            if attempt:
                time.sleep(CONNECT_RETRY_SECONDS)
            sock = QLocalSocket()
            sock.connectToServer(self.name)
            if not sock.waitForConnected(TIMEOUT_MS):
                continue
            # Connected: send once and don't retry, so the window isn't asked to show twice.
            sent = sock.write(message) == len(message)
            sock.waitForBytesWritten(TIMEOUT_MS)
            sock.disconnectFromServer()  # waits for anything still unwritten
            if sock.state() != QLocalSocket.LocalSocketState.UnconnectedState:
                sock.waitForDisconnected(TIMEOUT_MS)
            return sent
        return False

    def release(self) -> None:
        """Stop listening and release the lock (on quit). Safe to call more than once.

        Returns:
            None

        """
        if self._server is not None:
            self._server.close()
            self._server = None
        if self._lock.isLocked():
            self._lock.unlock()
