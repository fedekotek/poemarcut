"""Update checking and one-click updating for PoEMarcut.

`check_for_update` asks GitHub for this fork's latest release. When it's newer and this is the
`poemarcut.exe` build on Windows, `download_update` fetches the release's `poemarcut.exe` next to the
running one, checks its size and SHA-256 against what GitHub lists, and saves it as `poemarcut.new.exe`.
`launch_installer` then starts a small hidden script that waits for the app to close, swaps the files
(the old exe is kept as `poemarcut.old.exe`) and starts the new version. Unverified bytes are never
installed: without a checksum there is no download, and a bad download is deleted.
"""

import contextlib
import hashlib
import hmac
import logging
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path, PurePath, PureWindowsPath
from typing import BinaryIO
from urllib.parse import urlsplit

import requests

from poemarcut import __version__
from poemarcut.currency import USER_AGENT

# This fork's releases (built by .github/workflows/build.yml). The original project is cdrg/poemarcut.
GITHUB_REPO = "fedekotek/poemarcut"
GITHUB_RELEASE_URL = f"https://github.com/{GITHUB_REPO}/releases/latest"
GITHUB_RELEASES_API_URL = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
GITHUB_REPO_URL = f"https://github.com/{GITHUB_REPO}"
UPSTREAM_REPO_URL = "https://github.com/cdrg/poemarcut"
LICENSE_URL = f"{GITHUB_REPO_URL}/blob/main/LICENSE"
GGG_POLICY_URL = "https://www.pathofexile.com/developer/docs#policy"

# One-click updates. These three names (and the temp script) are the only files an update touches.
EXE_NAME = "poemarcut.exe"
NEW_EXE_NAME = "poemarcut.new.exe"
OLD_EXE_NAME = "poemarcut.old.exe"
DOWNLOAD_HOST = "github.com"
DOWNLOAD_PATH_PREFIX = f"/{GITHUB_REPO}/releases/download/"
DOWNLOAD_URL_PREFIX = f"https://{DOWNLOAD_HOST}{DOWNLOAD_PATH_PREFIX}"
DOWNLOAD_TIMEOUT = (10, 30)  # seconds to connect, and to wait for each piece of the download
CHUNK_SIZE = 256 * 1024
MAX_EXE_BYTES = 400 * 1024 * 1024  # far above the real ~50 MB; refuses absurd sizes before downloading
INSTALL_WAIT_SECONDS = 120  # the script gives up (changing nothing) if the app hasn't closed by then
INSTALL_MOVE_TRIES = 10

# Windows process creation flags (spelled out so this module imports on any OS).
CREATE_NEW_PROCESS_GROUP = 0x00000200
CREATE_BREAKAWAY_FROM_JOB = 0x01000000
CREATE_NO_WINDOW = 0x08000000
# Not DETACHED_PROCESS: Windows ignores CREATE_NO_WINDOW alongside it, and a cmd.exe without any console
# opens a visible console window for every command it runs (tasklist, timeout, ...). CREATE_NO_WINDOW gives
# the script a hidden console its commands share; a child process isn't closed when its parent exits.
INSTALLER_CREATION_FLAGS = CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP

_SHA256_HEX = re.compile(r"[0-9a-f]{64}")

logger = logging.getLogger(__name__)


def version_str_to_tuple(version_str: str) -> tuple:
    """Convert a version string into a tuple of ints for comparison.

    Args:
        version_str (str): the version string to convert

    Returns:
        tuple: A tuple of integers representing the numeric parts of the version,
            or a tuple with the original string when numeric parsing fails.

    """
    if not version_str:
        return ()
    v = version_str.lstrip("vV")
    parts = [p for p in re.split(r"[^0-9]+", v) if p != ""]
    try:
        return tuple(int(p) for p in parts)
    except ValueError:
        # Fallback: compare lexicographically if non-numeric
        return (v,)


# What a check found.
LATEST = "latest"  # this is the newest release
AVAILABLE = "available"  # a newer release exists
NO_RELEASES = "no_releases"  # the repo has no releases yet
FAILED = "failed"  # GitHub couldn't be reached


@dataclass(frozen=True)
class ReleaseAsset:
    """The `poemarcut.exe` file of a release.

    Attributes:
        url: Download link, always on this fork's GitHub releases.
        size: Size in bytes, as GitHub lists it.
        sha256: Lowercase hex SHA-256 from GitHub's `digest` field, or None when GitHub gave none
            (then the file can't be verified and isn't downloaded).

    """

    url: str
    size: int
    sha256: str | None = None


@dataclass(frozen=True)
class UpdateResult:
    """The outcome of an update check.

    Attributes:
        state: LATEST, AVAILABLE, NO_RELEASES or FAILED.
        latest: The newest release's version, when known.
        checked_at: Unix time of the check.
        asset: The release's `poemarcut.exe`, when it has a usable one.

    """

    state: str
    latest: str | None = None
    checked_at: float = field(default_factory=time.time)
    asset: ReleaseAsset | None = None


class UpdateError(Exception):
    """Downloading or installing an update failed; the message says why, in plain words."""


class UpdateCancelledError(UpdateError):
    """The download was stopped (the app is closing)."""


def is_allowed_download_url(url: object) -> bool:
    """Return whether a link points at a file on this fork's GitHub releases.

    Args:
        url (object): Link from the release JSON.

    Returns:
        bool: True for https://github.com/fedekotek/poemarcut/releases/download/... and nothing else.

    """
    if not isinstance(url, str) or not url.startswith(DOWNLOAD_URL_PREFIX):
        return False
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.netloc != DOWNLOAD_HOST or parts.query or parts.fragment:
        return False
    if "\\" in parts.path or "%" in parts.path:
        return False
    return ".." not in parts.path.split("/")


def parse_digest(digest: object) -> str | None:
    """Read GitHub's asset digest ("sha256:<hex>").

    Args:
        digest (object): The asset's `digest` field.

    Returns:
        str | None: Lowercase hex SHA-256, or None if missing or not a SHA-256.

    """
    if not isinstance(digest, str):
        return None
    algorithm, _, value = digest.strip().partition(":")
    value = value.lower()
    if algorithm.lower() != "sha256" or not _SHA256_HEX.fullmatch(value):
        return None
    return value


def parse_exe_asset(release: object) -> ReleaseAsset | None:
    """Find `poemarcut.exe` in a release from the GitHub API.

    Args:
        release (object): Release JSON.

    Returns:
        ReleaseAsset | None: The file, or None if the release has none, or its link or size can't be trusted.

    """
    assets = release.get("assets") if isinstance(release, dict) else None
    if not isinstance(assets, list):
        return None
    for asset in assets:
        if not isinstance(asset, dict) or asset.get("name") != EXE_NAME:
            continue
        url, size = asset.get("browser_download_url"), asset.get("size")
        if asset.get("state", "uploaded") != "uploaded" or not is_allowed_download_url(url):
            logger.warning("Ignoring the release's %s: unexpected state or link", EXE_NAME)
            return None
        if not isinstance(size, int) or isinstance(size, bool) or not 0 < size <= MAX_EXE_BYTES:
            logger.warning("Ignoring the release's %s: unexpected size %r", EXE_NAME, size)
            return None
        sha256 = parse_digest(asset.get("digest"))
        if sha256 is None:
            logger.info("The release's %s has no SHA-256 digest, so it can't be installed from the app", EXE_NAME)
        return ReleaseAsset(url=str(url), size=size, sha256=sha256)
    return None


def _fetch_latest_release() -> tuple[str, str | None, dict | None]:
    """Ask GitHub for the latest release.

    Returns:
        tuple[str, str | None, dict | None]: ("ok", version, release JSON), (NO_RELEASES, None, None)
            or (FAILED, None, None).

    """
    try:
        response = requests.get(
            GITHUB_RELEASES_API_URL,
            headers={"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"},
            timeout=5,
        )
        if response.status_code == 404:  # noqa: PLR2004 - no releases published yet
            logger.info("No GitHub releases published yet")
            return NO_RELEASES, None, None
        response.raise_for_status()
    except requests.RequestException:
        logger.exception("Error fetching current GitHub version number")
        return FAILED, None, None

    try:
        data = response.json()
    except (ValueError, requests.exceptions.JSONDecodeError):
        logger.exception("Error: No JSON in response while fetching GitHub version number")
        return FAILED, None, None

    remote_ver = (data.get("tag_name") or data.get("name")) if isinstance(data, dict) else None
    if not remote_ver or not isinstance(data, dict):
        return FAILED, None, None
    return "ok", str(remote_ver), data


def get_github_version() -> str | None:
    """Get the version of the latest GitHub release.

    Returns:
        str | None: the version string of the latest release, or None on error

    """
    status, version, _release = _fetch_latest_release()
    return version if status == "ok" else None


def is_newer(remote: str, local: str = __version__) -> bool:
    """Return whether a release version is newer than this one.

    Args:
        remote (str): Release version, e.g. "v0.7.2".
        local (str): This version.

    Returns:
        bool: True if `remote` is newer.

    """
    remote_vt: tuple = version_str_to_tuple(str(remote))
    local_vt: tuple = version_str_to_tuple(str(local))
    try:
        return bool(remote_vt and local_vt and remote_vt > local_vt)
    except TypeError:  # one side didn't parse as numbers
        return False


def check_for_update() -> UpdateResult:
    """Check GitHub for a newer release of this fork.

    Returns:
        UpdateResult: What was found (with the release's `poemarcut.exe` when one is available).

    """
    logger.info("Checking for updates on GitHub...")
    status, version, release = _fetch_latest_release()
    if status != "ok" or version is None:
        return UpdateResult(status)
    if is_newer(version):
        logger.info("GitHub update available: %s", version)
        return UpdateResult(AVAILABLE, version, asset=parse_exe_asset(release))
    logger.info("Checked for update, none available.")
    return UpdateResult(LATEST, version)


def is_github_update_available() -> tuple[bool, str | None]:
    """Check the latest GitHub release for a newer version.

    Returns:
        tuple[bool, str | None]: Whether an update is available, and the latest version (None if unknown).

    """
    result = check_for_update()
    return result.state == AVAILABLE, result.latest


# ----- one-click update ----------------------------------------------------------------------------


def running_exe() -> Path | None:
    """Return the running `poemarcut.exe`, when this is the PyInstaller build on Windows.

    Returns:
        Path | None: The exe's path, or None when running from source, on another OS, or under another
            file name (an update only ever replaces a file named poemarcut.exe).

    """
    if sys.platform != "win32" or not getattr(sys, "frozen", False):
        return None
    exe = Path(sys.executable).absolute()
    return exe if exe.name.lower() == EXE_NAME else None


def can_self_update() -> bool:
    """Return whether this copy can download and install updates itself.

    Returns:
        bool: True for poemarcut.exe on Windows; from source the About page opens the release page instead.

    """
    return running_exe() is not None


def can_install(result: UpdateResult | None) -> bool:
    """Return whether "Update now" can install this check's release from the app.

    Args:
        result (UpdateResult | None): Last update check.

    Returns:
        bool: True when a newer release has a verifiable poemarcut.exe and this copy can replace itself.

    """
    return (
        result is not None
        and result.state == AVAILABLE
        and result.asset is not None
        and result.asset.sha256 is not None
        and can_self_update()
    )


def _download_folder(folder: Path | None) -> Path:
    """Return where to save the download.

    Args:
        folder (Path | None): Folder asked for, or None for the running exe's folder.

    Returns:
        Path: The folder.

    Raises:
        UpdateError: No folder was given and this isn't poemarcut.exe on Windows.

    """
    if folder is not None:
        return folder
    exe = running_exe()
    if exe is None:
        msg = "Updating from the app only works in poemarcut.exe on Windows."
        raise UpdateError(msg)
    return exe.parent


def _stream(
    asset: ReleaseAsset,
    out: BinaryIO,
    progress: Callable[[int, int], None] | None,
    cancel: threading.Event | None,
) -> tuple[int, str]:
    """Download `asset` into an open file, hashing as it goes.

    Args:
        asset (ReleaseAsset): The file to download.
        out (BinaryIO): Where to write it.
        progress (Callable[[int, int], None] | None): Called with (bytes so far, total bytes).
        cancel (threading.Event | None): Set it to stop.

    Returns:
        tuple[int, str]: Bytes received and their SHA-256 (lowercase hex).

    Raises:
        UpdateError: The download was cancelled (UpdateCancelledError) or is bigger than the release says.

    """
    digest = hashlib.sha256()
    received = 0
    with requests.get(asset.url, headers={"User-Agent": USER_AGENT}, stream=True, timeout=DOWNLOAD_TIMEOUT) as response:
        response.raise_for_status()
        for chunk in response.iter_content(chunk_size=CHUNK_SIZE):
            if cancel is not None and cancel.is_set():
                msg = "The download was cancelled."
                raise UpdateCancelledError(msg)
            if not chunk:
                continue
            received += len(chunk)
            if received > asset.size:
                msg = "The download is bigger than the release says."
                raise UpdateError(msg)
            out.write(chunk)
            digest.update(chunk)
            if progress is not None:
                progress(received, asset.size)
    return received, digest.hexdigest()


def _verify(asset: ReleaseAsset, received: int, sha256: str) -> None:
    """Check a finished download against the size and checksum GitHub lists.

    Args:
        asset (ReleaseAsset): What was downloaded.
        received (int): Bytes received.
        sha256 (str): SHA-256 of those bytes (lowercase hex).

    Returns:
        None

    Raises:
        UpdateError: The size or the checksum doesn't match.

    """
    if received != asset.size:
        msg = f"The download stopped early ({received} of {asset.size} bytes)."
        raise UpdateError(msg)
    if not asset.sha256 or not hmac.compare_digest(sha256, asset.sha256):
        msg = "The download doesn't match the release's checksum."
        raise UpdateError(msg)


def download_update(
    asset: ReleaseAsset,
    *,
    folder: Path | None = None,
    progress: Callable[[int, int], None] | None = None,
    cancel: threading.Event | None = None,
) -> Path:
    """Download a release's poemarcut.exe, verify it and save it as poemarcut.new.exe.

    The file is streamed to a new temporary file next to the running exe, checked against the size and
    SHA-256 GitHub lists, and only then renamed. On any failure the partial file is deleted.

    Args:
        asset (ReleaseAsset): The file to download.
        folder (Path | None): Where to save it (defaults to the running exe's folder).
        progress (Callable[[int, int], None] | None): Called with (bytes so far, total bytes) as it downloads.
        cancel (threading.Event | None): Set it to stop the download.

    Returns:
        Path: The verified poemarcut.new.exe.

    Raises:
        UpdateError: The download failed, was cancelled (UpdateCancelledError) or didn't match.

    """
    if not asset.sha256:
        msg = "The release doesn't list a checksum, so the download can't be verified."
        raise UpdateError(msg)
    if not is_allowed_download_url(asset.url):
        msg = "The download link isn't on PoEMarcut's GitHub releases."
        raise UpdateError(msg)
    folder = _download_folder(folder)
    try:
        fd, tmp_name = tempfile.mkstemp(prefix="poemarcut.", suffix=".download", dir=folder)
    except OSError as e:
        msg = f"Couldn't save files in {folder}."
        raise UpdateError(msg) from e
    tmp = Path(tmp_name)
    target = folder / NEW_EXE_NAME
    saved = False
    try:
        with os.fdopen(fd, "wb") as out:
            received, sha256 = _stream(asset, out, progress, cancel)
            out.flush()
            os.fsync(out.fileno())
        _verify(asset, received, sha256)
        tmp.replace(target)
        saved = True
    except requests.RequestException as e:  # before OSError: requests' errors are OSErrors too
        msg = "Couldn't download the update from GitHub."
        raise UpdateError(msg) from e
    except OSError as e:
        msg = f"Couldn't save the update in {folder}."
        raise UpdateError(msg) from e
    finally:
        if not saved:
            with contextlib.suppress(OSError):
                tmp.unlink(missing_ok=True)
    logger.info("Downloaded and verified %s (%d bytes, sha256 %s)", target, received, sha256)
    return target


def _batch_quote(path: PurePath) -> str:
    """Quote a path for a `set "NAME=..."` line in a .cmd file.

    Args:
        path (PurePath): Windows path (it can't contain double quotes).

    Returns:
        str: The path with % doubled, so cmd doesn't expand it as a variable.

    """
    return str(path).replace("%", "%%")


def install_script(pid: int, exe: PurePath) -> str:
    """Write the .cmd that swaps in poemarcut.new.exe once the app has closed, then starts it.

    It waits (up to INSTALL_WAIT_SECONDS, then gives up changing nothing) until process `pid` has exited,
    renames poemarcut.exe to poemarcut.old.exe, moves poemarcut.new.exe into place (putting the old one back
    if that fails), starts poemarcut.exe and deletes itself.

    Args:
        pid (int): Process id of the running app.
        exe (PurePath): The running poemarcut.exe (Windows path).

    Returns:
        str: The script, one command per line (write it with CRLF line endings).

    """
    pid = int(pid)
    folder, new, old = exe.parent, exe.with_name(NEW_EXE_NAME), exe.with_name(OLD_EXE_NAME)
    sleep = r'"%SYS%\timeout.exe" /t 1 /nobreak >nul 2>&1 || "%SYS%\ping.exe" -n 2 127.0.0.1 >nul'
    lines = [
        "@echo off",
        f"rem PoEMarcut update: once PoEMarcut (PID {pid}) has closed, swap in the new version and start it.",
        "chcp 65001 >nul",
        "setlocal",
        r'set "SYS=%SystemRoot%\System32"',
        f'set "DIR={_batch_quote(folder)}"',
        f'set "EXE={_batch_quote(exe)}"',
        f'set "NEW={_batch_quote(new)}"',
        f'set "OLD={_batch_quote(old)}"',
        "set /a tries=0",
        ":wait",
        rf'"%SYS%\tasklist.exe" /FI "PID eq {pid}" /NH 2>nul | "%SYS%\find.exe" " {pid} " >nul',
        "if errorlevel 1 goto swap",
        "set /a tries+=1",
        f"if %tries% geq {INSTALL_WAIT_SECONDS} goto done",
        sleep,
        "goto wait",
        ":swap",
        'if not exist "%NEW%" goto start',
        "set /a tries=0",
        ":move_old",
        'move /y "%EXE%" "%OLD%" >nul 2>&1',
        'if not exist "%EXE%" goto move_new',
        "set /a tries+=1",
        f"if %tries% geq {INSTALL_MOVE_TRIES} goto start",
        sleep,
        "goto move_old",
        ":move_new",
        'move /y "%NEW%" "%EXE%" >nul 2>&1',
        'if not exist "%EXE%" move /y "%OLD%" "%EXE%" >nul 2>&1',
        ":start",
        # One line: cmd expands %DIR% and %EXE% before endlocal runs, so the app doesn't inherit these variables.
        'endlocal & cd /d "%DIR%" & start "" "%EXE%"',
        ":done",
        '(goto) 2>nul & del "%~f0"',
    ]
    return "\n".join(lines) + "\n"


def installer_environment(environ: Mapping[str, str], bundle_dir: str | None) -> dict[str, str]:
    """Build the environment for the install script and the app it starts.

    A PyInstaller onefile app runs from a temporary folder (`sys._MEIPASS`) that is deleted when it exits,
    and its bootloader passes `_PYI_*` variables to its own child process. Left in place, the new exe would
    take itself for that child (and fail), so those are dropped, paths into the old folder are removed and
    PYINSTALLER_RESET_ENVIRONMENT tells the new bootloader to start fresh.

    Args:
        environ (Mapping[str, str]): The current environment.
        bundle_dir (str | None): `sys._MEIPASS` of the running app, if any.

    Returns:
        dict[str, str]: Environment for the script.

    """
    stale = bundle_dir.rstrip("\\/").lower() if bundle_dir else None

    def is_stale(entry: str) -> bool:
        entry = entry.rstrip("\\/").lower()
        return stale is not None and (entry == stale or entry.startswith((stale + "\\", stale + "/")))

    env: dict[str, str] = {}
    for key, value in environ.items():
        if key.upper().startswith("_PYI_") or key.upper() == "_MEIPASS2":
            continue
        kept = [entry for entry in value.split(";") if not is_stale(entry)]
        if value and not any(kept):
            continue  # pointed only into the old app's temporary folder
        env[key] = ";".join(kept)
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return env


def _cmd_exe() -> str:
    """Return the path of cmd.exe.

    Returns:
        str: %ComSpec%, or cmd.exe in System32.

    """
    system_root = os.environ.get("SYSTEMROOT", r"C:\Windows")  # os.environ is case-insensitive on Windows
    return os.environ.get("COMSPEC") or str(PureWindowsPath(system_root, "System32", "cmd.exe"))


def launch_installer(new_exe: Path) -> Path:
    """Start the hidden script that swaps in `new_exe` once the app has quit, then restarts it.

    The caller must quit the app right after this returns; the script waits for this process to exit.

    Args:
        new_exe (Path): The verified poemarcut.new.exe from `download_update`.

    Returns:
        Path: The script in %TEMP% (it deletes itself when done).

    Raises:
        UpdateError: This isn't poemarcut.exe on Windows, or `new_exe` isn't the downloaded file next to it.
        OSError: The script couldn't be written or started.

    """
    exe = running_exe()
    if exe is None:
        msg = "Updating from the app only works in poemarcut.exe on Windows."
        raise UpdateError(msg)
    if new_exe.name != NEW_EXE_NAME or new_exe.parent != exe.parent or not new_exe.is_file():
        msg = "The downloaded update is missing."
        raise UpdateError(msg)
    fd, name = tempfile.mkstemp(prefix="poemarcut-update-", suffix=".cmd")
    script = Path(name)
    with os.fdopen(fd, "w", encoding="utf-8", newline="\r\n") as f:
        f.write(install_script(os.getpid(), exe))
    # /s with doubled quotes: cmd strips the outer pair and runs the quoted path as is, spaces included.
    command = f'"{_cmd_exe()}" /d /s /c ""{script}""'
    env = installer_environment(os.environ, getattr(sys, "_MEIPASS", None))
    try:
        try:
            subprocess.Popen(  # noqa: S603 - fixed cmd.exe running our own script
                command, creationflags=INSTALLER_CREATION_FLAGS | CREATE_BREAKAWAY_FROM_JOB, env=env, cwd=script.parent, close_fds=True
            )
        except OSError:
            # The app's job object doesn't allow leaving it; start the script inside it instead.
            subprocess.Popen(command, creationflags=INSTALLER_CREATION_FLAGS, env=env, cwd=script.parent, close_fds=True)  # noqa: S603
    except OSError:
        with contextlib.suppress(OSError):
            script.unlink()
        raise
    logger.info("Started the update script %s; quitting so it can install %s", script, new_exe)
    return script


def remove_leftovers() -> list[Path]:
    """Delete poemarcut.old.exe (and an unused poemarcut.new.exe) left by an earlier update.

    Only runs in poemarcut.exe on Windows. A file that's still in use stays until a later start.

    Returns:
        list[Path]: Files that were deleted.

    """
    exe = running_exe()
    if exe is None:
        return []
    removed: list[Path] = []
    for name in (OLD_EXE_NAME, NEW_EXE_NAME):
        path = exe.with_name(name)
        try:
            path.unlink()
        except FileNotFoundError:
            continue
        except OSError:
            logger.info("Couldn't delete %s yet; will try again next start", path)
            continue
        logger.info("Deleted %s from an earlier update", path)
        removed.append(path)
    return removed
