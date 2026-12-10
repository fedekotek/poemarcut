"""Tests that hotkey handling runs off the pynput listener (keyboard hook) thread."""

import threading
import time
from typing import ClassVar

import pytest
from pynput.keyboard import Key

from poemarcut import keyboard


class FakeListener:
    """Stands in for `pynput.keyboard.Listener` and exposes the registered callback."""

    instances: ClassVar[list["FakeListener"]] = []

    def __init__(self, on_release: object) -> None:
        """Store the release callback the manager registers."""
        self.on_release = on_release
        self.stopped = False
        FakeListener.instances.append(self)

    def start(self) -> None:
        pass

    def stop(self) -> None:
        self.stopped = True

    def join(self, timeout: float | None = None) -> None:
        pass


@pytest.fixture
def manager(monkeypatch: pytest.MonkeyPatch) -> keyboard.KeyboardListenerManager:
    FakeListener.instances.clear()
    monkeypatch.setattr(keyboard, "Listener", FakeListener)
    mgr = keyboard.KeyboardListenerManager()
    yield mgr
    mgr.stop()


def test_callback_returns_before_slow_handler_finishes(
    monkeypatch: pytest.MonkeyPatch, manager: keyboard.KeyboardListenerManager
) -> None:
    release_handler = threading.Event()
    handler_started = threading.Event()
    handler_threads: list[str] = []

    def slow_on_release(key: object) -> bool:  # noqa: ARG001 - called as on_release(key=...)
        handler_threads.append(threading.current_thread().name)
        handler_started.set()
        release_handler.wait(timeout=5)
        return True

    monkeypatch.setattr(keyboard, "on_release", slow_on_release)
    manager.start(blocking=False)
    callback = FakeListener.instances[-1].on_release

    start = time.monotonic()
    assert callback(Key.f3) is True
    assert time.monotonic() - start < 0.1  # the hook thread is not held up by the handler

    assert handler_started.wait(timeout=5)
    assert handler_threads[0] != threading.current_thread().name
    release_handler.set()


def test_stop_key_stops_listener_and_notifies(
    monkeypatch: pytest.MonkeyPatch, manager: keyboard.KeyboardListenerManager
) -> None:
    stopped = threading.Event()
    monkeypatch.setattr(keyboard, "on_release", lambda key: False)  # noqa: ARG005
    manager.start(blocking=False, on_stop=stopped.set)
    listener = FakeListener.instances[-1]

    assert listener.on_release(Key.f6) is True

    assert stopped.wait(timeout=5)
    assert listener.stopped
