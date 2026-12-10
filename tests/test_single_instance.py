"""Tests for keeping one PoEMarcut running: the lock file, the local server and the second copy's message."""

import os
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path

import pytest
from PyQt6.QtNetwork import QLocalSocket
from PyQt6.QtWidgets import QApplication

import poemarcut_gui
from poemarcut import settings, single_instance
from poemarcut.single_instance import LOCK_FILE_NAME, SingleInstance, server_name


def _wait_for(app: QApplication, done: Callable[[], object], seconds: float = 5.0) -> None:
    """Process Qt events until `done()` is true or the time runs out."""
    deadline = time.monotonic() + seconds
    while not done() and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.01)


def _src_path() -> str:
    """PYTHONPATH for a child process: the src folder, then whatever was set already."""
    parts = [str(Path(poemarcut_gui.__file__).parent), *os.environ.get("PYTHONPATH", "").split(os.pathsep)]
    return os.pathsep.join(p for p in parts if p)


@pytest.fixture
def first(qapp: QApplication, tmp_path: Path):  # noqa: ANN201, ARG001
    inst = SingleInstance(tmp_path)
    assert inst.acquire()
    yield inst
    inst.release()


def test_server_name_is_per_folder(tmp_path: Path) -> None:
    assert server_name(tmp_path / "a") == server_name(tmp_path / "a")
    assert server_name(tmp_path / "a") != server_name(tmp_path / "b")
    assert server_name(tmp_path / "a").startswith("poemarcut-")


# On Windows a named-pipe write blocks until the other end reads, so both ends can't live in one thread.
# test_a_running_copy_in_another_process_is_shown covers the real case (two processes) there.
SAME_THREAD_PIPES = sys.platform != "win32"


@pytest.mark.skipif(not SAME_THREAD_PIPES, reason="client and server in one thread can't talk over a Windows pipe")
def test_second_copy_is_refused_and_shows_the_first(qapp: QApplication, tmp_path: Path, first: SingleInstance) -> None:
    shown: list[bool] = []
    first.show_requested.connect(lambda: shown.append(True))
    assert first.listening
    assert (tmp_path / LOCK_FILE_NAME).exists()

    second = SingleInstance(tmp_path)
    assert not second.acquire()
    assert second.notify_running()
    _wait_for(qapp, lambda: shown)

    assert shown == [True]  # asked once, shown once
    assert not second.listening


def test_released_lock_lets_the_next_copy_start(qapp: QApplication, tmp_path: Path) -> None:  # noqa: ARG001
    one = SingleInstance(tmp_path)
    assert one.acquire()
    one.release()
    one.release()  # safe twice (aboutToQuit and the window can both end the app)

    two = SingleInstance(tmp_path)
    assert two.acquire()
    assert two.listening
    two.release()


def test_other_folders_dont_clash(qapp: QApplication, tmp_path: Path) -> None:  # noqa: ARG001
    a = SingleInstance(tmp_path / "a")
    b = SingleInstance(tmp_path / "b")
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    try:
        assert a.acquire()
        assert b.acquire()
    finally:
        a.release()
        b.release()


def test_lock_left_by_a_crashed_copy_is_taken_over(qapp: QApplication, tmp_path: Path) -> None:  # noqa: ARG001
    lock = tmp_path / LOCK_FILE_NAME
    crash = "import os, sys; from PyQt6.QtCore import QLockFile; lf = QLockFile(sys.argv[1]); assert lf.tryLock(0); os._exit(0)"
    subprocess.run([sys.executable, "-c", crash, str(lock)], check=True, timeout=60)  # noqa: S603
    assert lock.exists()  # never unlocked: the process died holding it

    inst = SingleInstance(tmp_path)
    try:
        assert inst.acquire()
        assert inst.listening
    finally:
        inst.release()


def test_a_running_copy_in_another_process_is_shown(qapp: QApplication, tmp_path: Path) -> None:  # noqa: ARG001
    script = """
import sys
from pathlib import Path
from PyQt6.QtCore import QCoreApplication, QTimer
from poemarcut.single_instance import SingleInstance
app = QCoreApplication([])
inst = SingleInstance(Path(sys.argv[1]))
assert inst.acquire()
inst.show_requested.connect(lambda: (print("shown", flush=True), app.quit()))
print("ready", flush=True)
QTimer.singleShot(20000, app.quit)
app.exec()
inst.release()
"""
    env = {**os.environ, "PYTHONPATH": _src_path()}
    proc = subprocess.Popen([sys.executable, "-c", script, str(tmp_path)], stdout=subprocess.PIPE, text=True, env=env)  # noqa: S603
    try:
        assert proc.stdout is not None
        assert proc.stdout.readline().strip() == "ready"

        second = SingleInstance(tmp_path)
        assert not second.acquire()
        assert second.notify_running()

        assert proc.stdout.readline().strip() == "shown"
        assert proc.wait(timeout=20) == 0
    finally:
        proc.kill()
        proc.wait(timeout=20)

    third = SingleInstance(tmp_path)  # the first copy quit and released its lock
    assert third.acquire()
    third.release()


def test_unknown_messages_are_ignored(qapp: QApplication, first: SingleInstance) -> None:
    shown: list[bool] = []
    first.show_requested.connect(lambda: shown.append(True))

    for message in (b"hello\n", b"x" * 500):
        sock = QLocalSocket()
        sock.connectToServer(first.name)
        assert sock.waitForConnected(1000)
        sock.write(message)
        sock.waitForBytesWritten(1000)
        _wait_for(qapp, lambda s=sock: s.state() == QLocalSocket.LocalSocketState.UnconnectedState, 2.0)
        sock.abort()

    assert shown == []


def test_notify_without_a_server_gives_up(qapp: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: ARG001
    monkeypatch.setattr(single_instance, "CONNECT_TRIES", 2)
    monkeypatch.setattr(single_instance, "CONNECT_RETRY_SECONDS", 0.01)
    holder = SingleInstance(tmp_path)
    assert holder._lock.tryLock(0)  # locked, but not listening (e.g. still starting, or hung)
    try:
        second = SingleInstance(tmp_path)
        assert not second.acquire()
        assert not second.notify_running()
    finally:
        holder.release()


def test_lock_that_cant_be_created_doesnt_stop_the_app(qapp: QApplication, tmp_path: Path) -> None:  # noqa: ARG001
    inst = SingleInstance(tmp_path / "missing")  # the folder doesn't exist, so the lock file can't be made

    assert inst.acquire()
    assert not inst.listening
    inst.release()


# ----- poemarcut_gui.main ------------------------------------------------------------------------


class _Stop(Exception):  # noqa: N818
    """Ends main() early in a test."""


@pytest.fixture
def main_env(qapp: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Run main() against the test QApplication and a scratch app folder, recording logging and settings."""
    calls: list[str] = []
    monkeypatch.setenv("POEMARCUT_HOME", str(tmp_path))
    monkeypatch.setattr(poemarcut_gui, "QApplication", lambda _args: qapp)
    monkeypatch.setattr(poemarcut_gui, "setup_logging", lambda: calls.append("logging"))

    def fake_manager() -> None:
        calls.append("settings")
        raise _Stop

    monkeypatch.setattr(settings, "get_settings_manager", fake_manager)
    return calls


def test_main_second_copy_shows_the_first_and_exits(qapp: QApplication, tmp_path: Path, main_env: list[str]) -> None:
    running = SingleInstance(tmp_path)
    assert running.acquire()
    shown: list[bool] = []
    running.show_requested.connect(lambda: shown.append(True))
    try:
        assert poemarcut_gui.main(["poemarcut"]) == 0
        _wait_for(qapp, lambda: shown, seconds=5.0 if SAME_THREAD_PIPES else 0.2)
    finally:
        running.release()

    if SAME_THREAD_PIPES:  # see SAME_THREAD_PIPES; the exit and the settings check below hold everywhere
        assert shown == [True]
    assert main_env == ["logging"]  # the second copy never loads (or saves) settings


def test_main_sets_up_logging_before_loading_settings(main_env: list[str]) -> None:
    with pytest.raises(_Stop):
        poemarcut_gui.main(["poemarcut"])

    assert main_env == ["logging", "settings"]
