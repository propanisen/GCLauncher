"""The Miliastra Sandbox, which the level editor of the game needs ("My Miliastra Wonderland").

It is not part of the game download. It comes from the server the player is about to play on, if
its owner offers it, and from nowhere else. A server that this launcher runs is told to load it. It contains programs, so it is only ever installed when
it is the known original, no matter who has sent it.
"""

from __future__ import annotations

import json
import shutil
import threading
import time
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path

from . import archives, paths, updater

FOLDER = "BeyondAssets"
PATIENCE = 30  # seconds a local server may take to begin with its download
PROGRAM = Path("BeyondAssistEditor") / "BeyondEditor.exe"
MARK = "gclauncher-version.txt"
# Programs that would only report crashes to the maker of the game. The editor runs without them.
LEFT_OUT = ("upload_crash.exe", "crashreport.exe", "Astrolabe.dll")


@dataclass(frozen=True)
class Package:
    version: str
    size: int
    sha256: str


KNOWN = {
    "7.3.0": Package("7.3.0.49816948", 548373321,
                     "9aad52579521c225070fe467e9bd32d294c412c276cc37630e9a1d0a151d18d8"),
}


class Cancelled(Exception):
    pass


def installed(game_dir: Path) -> str:
    """The version, "?" when somebody else has installed it, or "" when it is not there."""
    if not (game_dir / FOLDER / PROGRAM).is_file():
        return ""
    try:
        return (game_dir / FOLDER / MARK).read_text(encoding="utf-8").strip() or "?"
    except OSError:
        return "?"


def needed(game_dir: Path | None, game: str | None) -> bool:
    """A folder that another launcher has installed is left alone."""
    if not game_dir or not game or not game_dir.is_dir():
        return False
    have = installed(game_dir)
    return not have or have != "?" and not have.startswith(game + ".")


def _json(url: str) -> dict:
    with urllib.request.urlopen(urllib.request.Request(url, headers=updater.UA), timeout=15) as r:
        return json.loads(r.read(1 << 20))


def _offered(base_url: str, package: Package) -> bool:
    try:
        info = _json(base_url + "/editor/package.json")
        return info.get("version") == package.version and info.get("size") == package.size
    except (OSError, ValueError, AttributeError):
        return False


def _load_on(own, base_url: str, package: Package, step) -> bool:
    """Have the server on this PC load the package from the official address, as its owner would.
    False when it cannot: an older server, or the address does not offer this version any more."""
    command, data = own
    part = data / "editor" / "package.part"
    command("editor download")
    alive = time.monotonic()
    while time.monotonic() - alive < PATIENCE:
        try:
            step(part.stat().st_size / package.size, "")
            alive = time.monotonic()
        except OSError:  # not begun yet, or complete
            step(None, "")
            if _offered(base_url, package):
                return True
        time.sleep(1)
    return False


def _unpack(archive: Path, folder: Path, cancel: threading.Event) -> None:
    root = folder.resolve()
    with zipfile.ZipFile(archive) as z:
        for info in z.infolist():
            name = info.filename
            if info.is_dir() or not name.startswith(FOLDER + "/") or name.rsplit("/", 1)[-1] in LEFT_OUT:
                continue
            target = (root / name[len(FOLDER) + 1:]).resolve()
            if root not in target.parents:
                raise archives.ArchiveError(f"unsafe path in {archive.name}: {name}")
            if cancel.is_set():
                raise Cancelled
            target.parent.mkdir(parents=True, exist_ok=True)
            with z.open(info) as src, target.open("wb") as dst:
                shutil.copyfileobj(src, dst, 1 << 20)


def install(game_dir: Path, game: str, base_url: str, tick=None,
            cancel: threading.Event | None = None, own=None) -> str:
    """Fetch the package from the server and install it; returns its version, "" when the server
    does not offer it. `own` is the console and the data folder of a server on this PC."""
    cancel = cancel or threading.Event()

    def step(fraction, detail):
        if cancel.is_set():
            raise Cancelled
        if tick:
            tick(fraction, detail)

    package = KNOWN.get(game)
    if not package or not base_url:
        return ""
    if not _offered(base_url, package) and not (own and _load_on(own, base_url, package, step)):
        return ""
    for place in (paths.CACHE_DIR, game_dir):
        place.mkdir(parents=True, exist_ok=True)
        if shutil.disk_usage(place).free < 3 * package.size:
            raise archives.ArchiveError(f"not enough space on the disk: {place}")
    archive = archives.download(base_url + "/editor/package.zip", package.sha256, "editor-package.zip", step)
    staging, home = game_dir / (FOLDER + ".new"), game_dir / FOLDER
    try:
        step(None, "Unpacking…")
        shutil.rmtree(staging, ignore_errors=True)
        staging.mkdir()
        _unpack(archive, staging, cancel)
        if not (staging / PROGRAM).is_file():
            raise archives.ArchiveError("the editor is missing in the package")
        (staging / MARK).write_text(package.version + "\n", encoding="utf-8")
        if home.exists():
            shutil.rmtree(home)
        staging.rename(home)
    finally:
        archive.unlink(missing_ok=True)
        shutil.rmtree(staging, ignore_errors=True)
    return package.version
