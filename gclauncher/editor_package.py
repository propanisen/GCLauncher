"""The Miliastra Sandbox, which the level editor of the game needs ("My Miliastra Wonderland").

It is not part of the game download. The server the player is about to play on may offer it, else
it comes from the official address. It contains programs, so it is only ever installed when it is
the known original, no matter who has sent it.
"""

from __future__ import annotations

import json
import shutil
import threading
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path

from . import archives, paths, updater

FOLDER = "BeyondAssets"
PROGRAM = Path("BeyondAssistEditor") / "BeyondEditor.exe"
MARK = "gclauncher-version.txt"
OFFER = ("https://sg-hyp-api.hoyoverse.com/hyp/hyp-connect/api/getWPFPackages"
         "?launcher_id=VYTpXlbWo8&game_ids%5B%5D=gopR6Cufr3")
# Programs that would only report crashes to the maker of the game. The editor runs without them.
LEFT_OUT = ("upload_crash.exe", "crashreport.exe", "Astrolabe.dll")


@dataclass(frozen=True)
class Package:
    version: str
    size: int
    checksum: str  # SHA-256, or the MD5 that the official address names
    url: str = ""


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


def official(game: str) -> Package | None:
    """What the official address offers for this version of the game."""
    try:
        offers = _json(OFFER)["data"]["wpf_packages"]
        for offer in offers:
            p = offer["wpf_package"]
            if p["version"].startswith(game + ".") and p["url"].startswith("https://"):
                return Package(p["version"], int(p["size"]), p["md5"].lower(), p["url"])
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    return None


def _offered(base_url: str, package: Package) -> bool:
    try:
        info = _json(base_url + "/editor/package.json")
        return info.get("version") == package.version and info.get("size") == package.size
    except (OSError, ValueError, AttributeError):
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


def install(game_dir: Path, game: str, base_url: str = "", tick=None,
            cancel: threading.Event | None = None) -> str:
    """Fetch and install the package; returns its version, "" when nobody offers one."""
    cancel = cancel or threading.Event()

    def step(fraction, detail):
        if cancel.is_set():
            raise Cancelled
        if tick:
            tick(fraction, detail)

    known, sources, offer = KNOWN.get(game), [], None
    if known and base_url and _offered(base_url, known):
        sources.append(Package(known.version, known.size, known.checksum, base_url + "/editor/package.zip"))
    failed: Exception | None = None
    while True:
        if not sources:
            if offer is not None:
                raise failed or archives.ArchiveError("no download")
            offer = official(game)
            if offer is None:
                if failed:
                    raise failed
                return ""
            if known and known.version == offer.version:
                offer = Package(known.version, known.size, known.checksum, offer.url)
            sources.append(offer)
        package = sources.pop()
        for place in (paths.CACHE_DIR, game_dir):
            place.mkdir(parents=True, exist_ok=True)
            if shutil.disk_usage(place).free < 3 * package.size:
                raise archives.ArchiveError(f"not enough space on the disk: {place}")
        try:
            archive = archives.download(package.url, package.checksum, "editor-package.zip", step)
            break
        except (OSError, archives.ArchiveError) as e:
            failed = e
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
