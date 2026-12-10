"""Tests for one-click updates: release parsing, verified download, the install script and the About page.

Nothing here touches the network or starts a process: requests and subprocess are replaced with fakes.
"""

import hashlib
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path, PureWindowsPath
from typing import Self

import pytest
import requests
from PyQt6.QtWidgets import QApplication

from poemarcut import currency, settings, update
from poemarcut.ui import about_page
from poemarcut.ui.controller import (
    UPDATE_DOWNLOAD_FAILED,
    UPDATE_INSTALL_FAILED,
    Controller,
)
from poemarcut.ui.window import MainWindow

EXE_URL = "https://github.com/fedekotek/poemarcut/releases/download/v9.9.9/poemarcut.exe"
PAYLOAD = b"MZ" + bytes(range(256)) * 400  # ~100 KB stand-in for poemarcut.exe
PAYLOAD_SHA = hashlib.sha256(PAYLOAD).hexdigest()
MB = 1024 * 1024


def release_json(**asset_changes: object) -> dict:
    """Build a GitHub "latest release" response with a poemarcut.exe asset.

    Args:
        **asset_changes (object): Fields to change on the exe asset (None removes the field).

    Returns:
        dict: Release JSON.

    """
    exe = {
        "name": "poemarcut.exe",
        "state": "uploaded",
        "size": len(PAYLOAD),
        "digest": f"sha256:{PAYLOAD_SHA}",
        "browser_download_url": EXE_URL,
    }
    for key, value in asset_changes.items():
        if value is None:
            exe.pop(key, None)
        else:
            exe[key] = value
    zip_asset = {
        "name": "poemarcut.zip",
        "size": 10,
        "browser_download_url": "https://github.com/fedekotek/poemarcut/releases/download/v9.9.9/poemarcut.zip",
    }
    return {"tag_name": "v9.9.9", "assets": [zip_asset, exe]}


def good_asset(**changes: object) -> update.ReleaseAsset:
    """Return the asset `release_json` describes, optionally changed.

    Args:
        **changes (object): ReleaseAsset fields to replace.

    Returns:
        update.ReleaseAsset: The asset.

    """
    fields: dict = {"url": EXE_URL, "size": len(PAYLOAD), "sha256": PAYLOAD_SHA, **changes}
    return update.ReleaseAsset(**fields)


class FakeStream:
    """A stand-in for a streaming requests.Response."""

    def __init__(self, body: bytes = PAYLOAD, status_code: int = 200, fail_after: int | None = None) -> None:
        """Store what to send.

        Args:
            body (bytes): Bytes to stream.
            status_code (int): HTTP status.
            fail_after (int | None): Raise a connection error after this many chunks.

        """
        self.body = body
        self.status_code = status_code
        self.fail_after = fail_after
        self.closed = False

    def __enter__(self) -> Self:
        """Use the response as a context manager, like requests.

        Returns:
            Self: This response.

        """
        return self

    def __exit__(self, *_exc: object) -> None:
        """Close the response.

        Args:
            *_exc (object): Exception info, if any.

        """
        self.closed = True

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise requests.HTTPError(str(self.status_code))

    def iter_content(self, chunk_size: int = 1) -> Iterator[bytes]:
        for n, start in enumerate(range(0, len(self.body), 8192)):
            if self.fail_after is not None and n >= self.fail_after:
                msg = "connection dropped"
                raise requests.ConnectionError(msg)
            assert chunk_size > 0
            yield self.body[start : start + 8192]


@pytest.fixture
def serve(monkeypatch: pytest.MonkeyPatch) -> Callable[[object], list[dict]]:
    """Replace requests.get in update.py; returns a function that sets the response and records calls."""
    calls: list[dict] = []

    def set_response(response: object) -> list[dict]:
        def fake_get(url: str, **kwargs: object) -> object:
            calls.append({"url": url, **kwargs})
            if isinstance(response, Exception):
                raise response
            return response

        monkeypatch.setattr(update.requests, "get", fake_get)
        return calls

    return set_response


@pytest.fixture
def frozen_exe(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Pretend to be poemarcut.exe on Windows, in a folder with spaces."""
    folder = tmp_path / "Poe Tools"
    folder.mkdir()
    exe = folder / "poemarcut.exe"
    exe.write_bytes(b"old version")
    monkeypatch.setattr(update, "running_exe", lambda: exe)
    return exe


# ----- release JSON ---------------------------------------------------------------------------------


def test_exe_asset_is_found_with_its_digest() -> None:
    asset = update.parse_exe_asset(release_json())

    assert asset == update.ReleaseAsset(url=EXE_URL, size=len(PAYLOAD), sha256=PAYLOAD_SHA)


def test_digest_is_read_case_insensitively() -> None:
    asset = update.parse_exe_asset(release_json(digest=f"SHA256:{PAYLOAD_SHA.upper()}"))

    assert asset is not None
    assert asset.sha256 == PAYLOAD_SHA


@pytest.mark.parametrize("release", [{"tag_name": "v9.9.9"}, {"assets": "x"}, {"assets": [{"name": "poemarcut.zip"}]}, ["x"], None])
def test_release_without_exe_has_no_asset(release: object) -> None:
    assert update.parse_exe_asset(release) is None


@pytest.mark.parametrize("digest", [None, "", "md5:abc", "sha256:xyz", f"sha512:{PAYLOAD_SHA}", f"sha256:{PAYLOAD_SHA[:-1]}"])
def test_missing_or_odd_digest_leaves_the_asset_unverifiable(digest: str | None) -> None:
    asset = update.parse_exe_asset(release_json(digest=digest))

    assert asset is not None
    assert asset.sha256 is None


@pytest.mark.parametrize(
    "changes",
    [
        {"browser_download_url": "https://evil.example.com/poemarcut.exe"},
        {"browser_download_url": "https://github.com/someone/poemarcut/releases/download/v9.9.9/poemarcut.exe"},
        {"size": 0},
        {"size": "123"},
        {"size": True},
        {"size": update.MAX_EXE_BYTES + 1},
        {"state": "starter"},
    ],
)
def test_untrusted_link_or_size_is_ignored(changes: dict) -> None:
    assert update.parse_exe_asset(release_json(**changes)) is None


def test_update_check_carries_the_exe(serve: Callable[[object], list[dict]], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(update, "__version__", "0.7.1")

    class Response:
        status_code = 200

        def raise_for_status(self) -> None:
            pass

        def json(self) -> dict:
            return release_json()

    calls = serve(Response())
    result = update.check_for_update()

    assert result.state == update.AVAILABLE
    assert result.asset == good_asset()
    assert calls[0]["headers"]["User-Agent"] == currency.USER_AGENT
    assert calls[0]["timeout"]


# ----- download link check --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("url", "allowed"),
    [
        (EXE_URL, True),
        ("http://github.com/fedekotek/poemarcut/releases/download/v9.9.9/poemarcut.exe", False),
        ("https://github.com.evil.com/fedekotek/poemarcut/releases/download/v9.9.9/poemarcut.exe", False),
        ("https://github.com@evil.com/fedekotek/poemarcut/releases/download/v9.9.9/poemarcut.exe", False),
        ("https://github.com:8443/fedekotek/poemarcut/releases/download/v9.9.9/poemarcut.exe", False),
        ("https://objects.githubusercontent.com/poemarcut.exe", False),
        ("https://github.com/fedekotek/poemarcut-evil/releases/download/v9.9.9/poemarcut.exe", False),
        ("https://github.com/fedekotek/poemarcut/releases/download/../../other/poemarcut.exe", False),
        ("https://github.com/fedekotek/poemarcut/releases/download/v9.9.9/poemarcut.exe?x=1", False),
        ("https://github.com/fedekotek/poemarcut/releases/download/v9.9.9/%2e%2e/poemarcut.exe", False),
        (None, False),
    ],
)
def test_only_this_forks_release_downloads_are_allowed(url: object, *, allowed: bool) -> None:
    assert update.is_allowed_download_url(url) is allowed


# ----- download and verify ----------------------------------------------------------------------------


def test_download_is_verified_and_saved_as_new_exe(tmp_path: Path, serve: Callable[[object], list[dict]]) -> None:
    calls = serve(FakeStream())
    progress: list[tuple[int, int]] = []

    path = update.download_update(good_asset(), folder=tmp_path, progress=lambda d, t: progress.append((d, t)))

    assert path == tmp_path / "poemarcut.new.exe"
    assert path.read_bytes() == PAYLOAD
    assert sorted(p.name for p in tmp_path.iterdir()) == ["poemarcut.new.exe"]  # no temp file left
    assert progress[-1] == (len(PAYLOAD), len(PAYLOAD))
    assert [d for d, _t in progress] == sorted(d for d, _t in progress)
    assert all(t == len(PAYLOAD) for _d, t in progress)
    assert calls[0]["url"] == EXE_URL
    assert calls[0]["stream"] is True
    assert calls[0]["timeout"]
    assert calls[0]["headers"]["User-Agent"] == currency.USER_AGENT


def test_download_replaces_a_leftover_new_exe(tmp_path: Path, serve: Callable[[object], list[dict]]) -> None:
    (tmp_path / "poemarcut.new.exe").write_bytes(b"stale")
    serve(FakeStream())

    update.download_update(good_asset(), folder=tmp_path)

    assert (tmp_path / "poemarcut.new.exe").read_bytes() == PAYLOAD


@pytest.mark.parametrize(
    ("asset", "response"),
    [
        (good_asset(sha256="0" * 64), FakeStream()),  # wrong checksum
        (good_asset(), FakeStream(PAYLOAD[:-1])),  # cut short
        (good_asset(), FakeStream(PAYLOAD + b"x")),  # bigger than listed
        (good_asset(), FakeStream(fail_after=3)),  # connection dropped mid-way
        (good_asset(), FakeStream(status_code=404)),
        (good_asset(), requests.Timeout("slow")),
    ],
)
def test_bad_download_fails_and_leaves_nothing(tmp_path: Path, serve: Callable[[object], list[dict]], asset: update.ReleaseAsset, response: object) -> None:
    (tmp_path / "poemarcut.exe").write_bytes(b"old version")
    serve(response)

    with pytest.raises(update.UpdateError):
        update.download_update(asset, folder=tmp_path)

    assert sorted(p.name for p in tmp_path.iterdir()) == ["poemarcut.exe"]
    assert (tmp_path / "poemarcut.exe").read_bytes() == b"old version"


@pytest.mark.parametrize("asset", [good_asset(sha256=None), good_asset(url="https://evil.example.com/poemarcut.exe")])
def test_unverifiable_download_is_never_requested(tmp_path: Path, serve: Callable[[object], list[dict]], asset: update.ReleaseAsset) -> None:
    calls = serve(FakeStream())

    with pytest.raises(update.UpdateError):
        update.download_update(asset, folder=tmp_path)

    assert calls == []
    assert list(tmp_path.iterdir()) == []


def test_download_can_be_cancelled(tmp_path: Path, serve: Callable[[object], list[dict]]) -> None:
    serve(FakeStream())
    cancel = threading.Event()

    def progress(done: int, _total: int) -> None:
        if done > 20000:
            cancel.set()

    with pytest.raises(update.UpdateCancelledError):
        update.download_update(good_asset(), folder=tmp_path, progress=progress, cancel=cancel)

    assert list(tmp_path.iterdir()) == []


def test_download_without_a_folder_needs_the_exe(serve: Callable[[object], list[dict]]) -> None:
    serve(FakeStream())

    with pytest.raises(update.UpdateError):
        update.download_update(good_asset())  # running from source: there's no poemarcut.exe to sit next to


def test_download_goes_next_to_the_running_exe(frozen_exe: Path, serve: Callable[[object], list[dict]]) -> None:
    serve(FakeStream())

    assert update.download_update(good_asset()) == frozen_exe.with_name("poemarcut.new.exe")


# ----- running as poemarcut.exe ----------------------------------------------------------------------


def test_running_from_source_cannot_self_update(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delattr(sys, "frozen", raising=False)

    assert update.running_exe() is None
    assert not update.can_self_update()
    assert not update.can_install(update.UpdateResult(update.AVAILABLE, "v9.9.9", asset=good_asset()))


@pytest.mark.parametrize(
    ("platform", "exe_name", "expected"),
    [("win32", "poemarcut.exe", True), ("win32", "PoEMarcut.EXE", True), ("win32", "marcut-old.exe", False), ("linux", "poemarcut.exe", False)],
)
def test_only_the_frozen_windows_exe_updates_itself(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, platform: str, exe_name: str, *, expected: bool) -> None:
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "platform", platform)
    monkeypatch.setattr(sys, "executable", str(tmp_path / exe_name))

    assert (update.running_exe() == tmp_path / exe_name) is expected
    assert update.can_self_update() is expected


@pytest.mark.usefixtures("frozen_exe")
def test_can_install_needs_a_newer_verifiable_exe() -> None:
    assert update.can_install(update.UpdateResult(update.AVAILABLE, "v9.9.9", asset=good_asset()))
    assert not update.can_install(update.UpdateResult(update.AVAILABLE, "v9.9.9", asset=good_asset(sha256=None)))
    assert not update.can_install(update.UpdateResult(update.AVAILABLE, "v9.9.9"))
    assert not update.can_install(update.UpdateResult(update.LATEST, "v9.9.9", asset=good_asset()))
    assert not update.can_install(None)


# ----- install script ----------------------------------------------------------------------------------


def test_install_script_waits_for_the_pid_then_swaps_and_restarts() -> None:
    exe = PureWindowsPath(r"C:\Users\Jo Doe\Poe Tools\poemarcut.exe")

    script = update.install_script(4321, exe)
    lines = script.splitlines()

    assert r'set "EXE=C:\Users\Jo Doe\Poe Tools\poemarcut.exe"' in lines
    assert r'set "NEW=C:\Users\Jo Doe\Poe Tools\poemarcut.new.exe"' in lines
    assert r'set "OLD=C:\Users\Jo Doe\Poe Tools\poemarcut.old.exe"' in lines
    assert r'set "DIR=C:\Users\Jo Doe\Poe Tools"' in lines
    wait = next(i for i, line in enumerate(lines) if 'tasklist.exe" /FI "PID eq 4321"' in line)
    assert '" 4321 "' in lines[wait]
    assert any("timeout.exe" in line and "/t 1" in line for line in lines)
    move_old = lines.index('move /y "%EXE%" "%OLD%" >nul 2>&1')
    move_new = lines.index('move /y "%NEW%" "%EXE%" >nul 2>&1')
    start = next(i for i, line in enumerate(lines) if 'start "" "%EXE%"' in line)
    assert wait < move_old < move_new < start
    assert lines[-1] == '(goto) 2>nul & del "%~f0"'  # deletes itself
    # Every use of a path variable is quoted, so spaces in paths are safe.
    for line in lines:
        for var in ("%EXE%", "%NEW%", "%OLD%", "%DIR%"):
            assert line.count(var) == line.count(f'"{var}"')


def test_install_script_only_touches_the_three_exe_names() -> None:
    script = update.install_script(1, PureWindowsPath(r"D:\Games\poemarcut.exe"))

    assert "del " not in script.replace('del "%~f0"', "")  # nothing is deleted but the script itself
    assert "rmdir" not in script
    assert "rd " not in script
    names = {name for name in ("poemarcut.exe", "poemarcut.new.exe", "poemarcut.old.exe") if name in script}
    assert names == {"poemarcut.exe", "poemarcut.new.exe", "poemarcut.old.exe"}


def test_install_script_escapes_percent_signs() -> None:
    script = update.install_script(7, PureWindowsPath(r"C:\100% Tools\poemarcut.exe"))

    assert r'set "EXE=C:\100%% Tools\poemarcut.exe"' in script.splitlines()


def test_installer_environment_starts_the_new_exe_fresh() -> None:
    bundle = r"C:\Users\Jo\AppData\Local\Temp\_MEI12345"
    environ = {
        "PATH": rf"{bundle};C:\Windows\System32;{bundle}\PyQt6\Qt6\bin",
        "SYSTEMROOT": r"C:\Windows",
        "_PYI_APPLICATION_HOME_DIR": bundle,
        "_PYI_PARENT_PROCESS_LEVEL": "1",
        "_MEIPASS2": bundle,
        "QT_PLUGIN_PATH": rf"{bundle}\PyQt6\Qt6\plugins",
        "TCL_LIBRARY": rf"{bundle.lower()}\tcl",
        "EMPTY": "",
    }

    env = update.installer_environment(environ, bundle)

    assert env == {"PATH": r"C:\Windows\System32", "SYSTEMROOT": r"C:\Windows", "EMPTY": "", "PYINSTALLER_RESET_ENVIRONMENT": "1"}


# ----- launching the script ------------------------------------------------------------------------------


@pytest.fixture
def popen(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> list[dict]:
    """Record subprocess.Popen calls instead of starting anything; scripts go to a scratch temp folder."""
    temp = tmp_path / "temp dir"
    temp.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(temp))
    calls: list[dict] = []

    def fake_popen(args: object, **kwargs: object) -> object:
        calls.append({"args": args, **kwargs})
        return object()

    monkeypatch.setattr(update.subprocess, "Popen", fake_popen)
    return calls


def test_launch_installer_writes_and_starts_a_hidden_script(frozen_exe: Path, popen: list[dict], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(update.os, "getpid", lambda: 4321)
    new = frozen_exe.with_name("poemarcut.new.exe")
    new.write_bytes(PAYLOAD)

    script = update.launch_installer(new)

    assert script.parent == Path(tempfile.tempdir or "")
    assert script.suffix == ".cmd"
    raw = script.read_bytes()
    assert b"\r\n" in raw
    assert raw.count(b"\n") == raw.count(b"\r\n")  # CRLF line endings throughout
    text = raw.decode("utf-8")
    assert '"PID eq 4321"' in text
    assert f'set "EXE={frozen_exe}"' in text
    (call,) = popen
    assert call["args"].endswith(f'/d /s /c ""{script}""')
    flags = call["creationflags"]
    assert flags & update.CREATE_NO_WINDOW
    assert not flags & 0x00000008  # not DETACHED_PROCESS: it would flash a console window per command
    assert call["env"]["PYINSTALLER_RESET_ENVIRONMENT"] == "1"
    assert frozen_exe.read_bytes() == b"old version"  # nothing is swapped until the app has quit


def test_launch_installer_retries_inside_the_job(frozen_exe: Path, popen: list[dict], monkeypatch: pytest.MonkeyPatch) -> None:
    new = frozen_exe.with_name("poemarcut.new.exe")
    new.write_bytes(PAYLOAD)
    record = update.subprocess.Popen

    def popen_refusing_breakaway(args: object, **kwargs: object) -> object:
        if kwargs["creationflags"] & update.CREATE_BREAKAWAY_FROM_JOB:
            msg = "access denied"
            raise PermissionError(msg)
        return record(args, **kwargs)

    monkeypatch.setattr(update.subprocess, "Popen", popen_refusing_breakaway)

    update.launch_installer(new)

    assert len(popen) == 1
    assert not popen[0]["creationflags"] & update.CREATE_BREAKAWAY_FROM_JOB


def test_launch_installer_cleans_up_if_it_cannot_start(frozen_exe: Path, popen: list[dict], monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: ARG001
    new = frozen_exe.with_name("poemarcut.new.exe")
    new.write_bytes(PAYLOAD)

    def broken_popen(*_a: object, **_k: object) -> object:
        msg = "no cmd.exe"
        raise OSError(msg)

    monkeypatch.setattr(update.subprocess, "Popen", broken_popen)

    with pytest.raises(OSError, match="no cmd"):
        update.launch_installer(new)

    assert list(Path(tempfile.tempdir or "").iterdir()) == []


def test_launch_installer_refuses_other_files(frozen_exe: Path, popen: list[dict], tmp_path: Path) -> None:
    elsewhere = tmp_path / "poemarcut.new.exe"
    elsewhere.write_bytes(PAYLOAD)

    with pytest.raises(update.UpdateError):
        update.launch_installer(elsewhere)  # not next to the running exe
    with pytest.raises(update.UpdateError):
        update.launch_installer(frozen_exe.with_name("poemarcut.new.exe"))  # not downloaded

    assert popen == []


def test_launch_installer_needs_the_frozen_exe(popen: list[dict], tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delattr(sys, "frozen", raising=False)

    with pytest.raises(update.UpdateError):
        update.launch_installer(tmp_path / "poemarcut.new.exe")

    assert popen == []


def test_leftovers_from_the_last_update_are_removed(frozen_exe: Path) -> None:
    folder = frozen_exe.parent
    for name in ("poemarcut.old.exe", "poemarcut.new.exe", "notes.txt", "poemarcut.old.exe.bak"):
        (folder / name).write_text("x")

    removed = update.remove_leftovers()

    assert sorted(p.name for p in removed) == ["poemarcut.new.exe", "poemarcut.old.exe"]
    assert sorted(p.name for p in folder.iterdir()) == ["notes.txt", "poemarcut.exe", "poemarcut.old.exe.bak"]
    assert update.remove_leftovers() == []


def test_leftovers_are_left_alone_from_source(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delattr(sys, "frozen", raising=False)
    monkeypatch.chdir(tmp_path)
    (tmp_path / "poemarcut.old.exe").write_text("x")

    assert update.remove_leftovers() == []
    assert (tmp_path / "poemarcut.old.exe").exists()


# ----- controller and About page ---------------------------------------------------------------------------


OVERVIEW = {
    "core": {"primary": "divine", "items": [{"id": "divine", "name": "Divine Orb"}, {"id": "chaos", "name": "Chaos Orb"}]},
    "items": [],
    "lines": [{"id": "divine", "primaryValue": 1}, {"id": "chaos", "primaryValue": 0.1947}],
}


@pytest.fixture
def sm(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> settings.SettingsManager:
    monkeypatch.setenv("POEMARCUT_HOME", str(tmp_path))
    monkeypatch.setattr(settings, "SETTINGS_FILE", tmp_path / "settings.yaml")
    currency.store.clear()
    prices = currency.parse_overview("Standard", OVERVIEW, fetched_at=1e12)  # far future = fresh
    assert prices is not None
    currency.store._by_league["Standard"] = prices
    monkeypatch.setattr(currency.CurrencyStore, "_download", staticmethod(lambda _league: None))
    monkeypatch.setattr(currency, "icon_file", lambda *_a: None)
    return settings.SettingsManager()


@pytest.fixture
def window(qapp: QApplication, sm: settings.SettingsManager) -> Iterator[MainWindow]:  # noqa: ARG001
    controller = Controller(sm)
    w = MainWindow(controller)
    controller.start(network=False, hotkeys=False)
    yield w
    controller.shutdown()
    w.toast.hide()
    if w.tray is not None:
        w.tray.hide()
    w.hide()
    w.deleteLater()


@pytest.fixture
def opened(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Record links the About page opens instead of starting a browser."""
    links: list[str] = []
    monkeypatch.setattr(about_page, "_open", links.append)
    return links


@pytest.fixture
def installable(monkeypatch: pytest.MonkeyPatch, window: MainWindow) -> MainWindow:
    """Give a window whose app is poemarcut.exe on Windows and has found a newer, verifiable release."""
    monkeypatch.setattr(update, "can_self_update", lambda: True)
    window.c._on_update_checked(update.UpdateResult(update.AVAILABLE, "v9.9.9", asset=good_asset()))
    return window


def wait_until(condition: Callable[[], bool], timeout: float = 5.0) -> None:
    """Process Qt events until `condition` holds.

    Args:
        condition (Callable[[], bool]): What to wait for.
        timeout (float): Seconds before failing.

    Returns:
        None

    """
    deadline = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < deadline, "timed out"
        QApplication.processEvents()
        time.sleep(0.01)


def test_download_text_rounds_to_megabytes() -> None:
    assert about_page.download_text(int(12.6 * MB), int(47.3 * MB)) == "Downloading 12 of 47 MB"
    assert about_page.download_text(0, 100_000) == "Downloading 0 of 1 MB"
    assert about_page.download_text(48 * MB, int(47.6 * MB)) == "Downloading 48 of 48 MB"


def test_available_update_offers_update_now(installable: MainWindow, opened: list[str]) -> None:
    about = installable.about

    assert about.download_button.isVisibleTo(about)
    assert about.download_button.text() == "Update now"
    assert about.download_button.isEnabled()
    assert about.download_button.property("primary") == "true"
    assert about.whats_new_button.isVisibleTo(about)
    assert not about.check_button.isVisibleTo(about)
    assert "9.9.9 is out" in about.version_row.hint.text()

    about.whats_new_button.click()
    assert opened == [update.GITHUB_RELEASE_URL]


def test_from_source_the_button_opens_the_release_page(window: MainWindow, opened: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delattr(sys, "frozen", raising=False)
    started: list[object] = []
    monkeypatch.setattr(update, "download_update", lambda *a, **_k: started.append(a))
    about = window.about
    window.c._on_update_checked(update.UpdateResult(update.AVAILABLE, "v9.9.9", asset=good_asset()))

    assert about.download_button.text() == "Open release page"
    assert not about.whats_new_button.isVisibleTo(about)

    about.download_button.click()
    assert opened == [update.GITHUB_RELEASE_URL]
    assert started == []
    assert not window.c.downloading_update


def test_release_without_digest_opens_the_release_page(window: MainWindow, opened: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(update, "can_self_update", lambda: True)
    window.c._on_update_checked(update.UpdateResult(update.AVAILABLE, "v9.9.9", asset=good_asset(sha256=None)))

    assert window.about.download_button.text() == "Open release page"
    window.about.download_button.click()
    assert opened == [update.GITHUB_RELEASE_URL]


def test_downloading_shows_progress_and_disables_the_button(installable: MainWindow, monkeypatch: pytest.MonkeyPatch) -> None:
    release = threading.Event()
    started: list[bool] = []

    def slow_download(asset: update.ReleaseAsset, *, progress: Callable[[int, int], None], cancel: threading.Event) -> Path:
        started.append(True)
        progress(12 * MB + 5, asset.size)
        release.wait(5)
        assert cancel.is_set()  # the test ends with shutdown(), like quitting mid-download
        raise update.UpdateCancelledError

    monkeypatch.setattr(update, "download_update", slow_download)
    c, about = installable.c, installable.about
    c.update_result = update.UpdateResult(update.AVAILABLE, "v9.9.9", asset=good_asset(size=47 * MB))

    about.download_button.click()
    try:
        assert c.downloading_update
        assert not about.download_button.isEnabled()
        assert about.download_button.text() == "Downloading…"
        assert about.download_button.property("primary") == "false"  # greyed out while busy
        wait_until(lambda: c.update_download_bytes[0] > 0)
        assert about.version_row.hint.text() == "Downloading 12 of 47 MB"
        assert about.download_button.text() == "Downloading…"
        assert c.install_update()  # already running: a second click doesn't start another download
        assert started == [True]
    finally:
        c.shutdown()
        release.set()
        assert c._update_executor is not None
        c._update_executor.shutdown(wait=True)
        QApplication.processEvents()
    assert c.downloading_update  # cancelled on quit: nothing reported, the app is closing


def test_verified_download_restarts_through_the_window(installable: MainWindow, monkeypatch: pytest.MonkeyPatch) -> None:
    downloaded = Path("C:/x/poemarcut.new.exe")
    launched: list[Path] = []
    quits: list[bool] = []
    monkeypatch.setattr(update, "download_update", lambda *_a, **_k: downloaded)
    monkeypatch.setattr(update, "launch_installer", launched.append)
    monkeypatch.setattr(about_page, "RESTART_DELAY_MS", 0)
    monkeypatch.setattr(installable, "quit", lambda *, summary=True: quits.append(summary))  # the window's normal quit path
    c, about = installable.c, installable.about

    assert c.install_update()
    wait_until(lambda: bool(quits))

    assert quits == [False]  # no session summary while restarting
    assert launched == [downloaded]
    assert c.restarting_for_update
    assert about.version_row.hint.text() == "Restarting…"
    assert about.download_button.text() == "Restarting…"
    assert not about.download_button.isEnabled()


def test_failed_download_opens_the_release_page(installable: MainWindow, opened: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    def bad_download(*_a: object, **_k: object) -> Path:
        msg = "The download doesn't match the release's checksum."
        raise update.UpdateError(msg)

    monkeypatch.setattr(update, "download_update", bad_download)
    launched: list[Path] = []
    monkeypatch.setattr(update, "launch_installer", launched.append)
    c, about = installable.c, installable.about
    failures: list[str] = []
    c.update_download_failed.connect(failures.append)

    about.download_button.click()
    wait_until(lambda: bool(failures))

    assert failures == [UPDATE_DOWNLOAD_FAILED]
    assert installable.snackbar.message == "Couldn't download the update. Opening the release page instead."
    assert opened == [update.GITHUB_RELEASE_URL]
    assert launched == []
    assert not c.downloading_update
    assert about.download_button.isEnabled()
    assert about.download_button.text() == "Update now"
    assert "Couldn't update from the app" in about.version_row.hint.text()


def test_installer_that_cannot_start_falls_back_too(installable: MainWindow, opened: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(_path: Path) -> Path:
        msg = "no cmd.exe"
        raise OSError(msg)

    monkeypatch.setattr(update, "launch_installer", broken)
    quits: list[bool] = []
    monkeypatch.setattr(installable, "quit", lambda *, summary=True: quits.append(summary))
    c = installable.c
    c.downloading_update = True

    c._on_download_finished("C:/x/poemarcut.new.exe")

    assert installable.snackbar.message == UPDATE_INSTALL_FAILED
    assert opened == [update.GITHUB_RELEASE_URL]
    assert not c.restarting_for_update
    QApplication.processEvents()
    assert quits == []


def test_cancelled_download_reports_nothing(installable: MainWindow, opened: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    def cancelled(*_a: object, **_k: object) -> Path:
        raise update.UpdateCancelledError

    monkeypatch.setattr(update, "download_update", cancelled)
    c = installable.c
    failures: list[str] = []
    c.update_download_failed.connect(failures.append)

    c.install_update()
    assert c._update_executor is not None
    c._update_executor.shutdown(wait=True)
    QApplication.processEvents()

    assert failures == []
    assert opened == []


def test_shutdown_cancels_a_running_download(installable: MainWindow) -> None:
    c = installable.c

    c.shutdown()

    assert c._download_cancel.is_set()
