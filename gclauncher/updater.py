"""Self-update and desktop integration.

The launcher checks its own GitHub releases and, when it runs as an AppImage,
can replace itself with a newer, checksum-verified build. Outside an AppImage it
only reports that a new version exists.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from . import APP_NAME, __version__, paths

LAUNCHER_REPO = "propanisen/GCLauncher"
UA = {"User-Agent": f"{APP_NAME}/{__version__}"}


def _ver_tuple(v: str) -> tuple[int, ...]:
    nums = re.findall(r"\d+", v)
    return tuple(int(n) for n in nums) if nums else (0,)


def running_appimage() -> Path | None:
    p = os.environ.get("APPIMAGE")
    return Path(p) if p and Path(p).exists() else None


@dataclass
class Update:
    version: str
    url: str          # release page
    appimage_url: str  # download URL of the .AppImage asset
    sha256_url: str    # SHA256SUMS asset (may be empty)

    @property
    def newer(self) -> bool:
        return _ver_tuple(self.version) > _ver_tuple(__version__)


def _get(url: str, timeout: float = 20) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return r.read()


# GitHub allows 60 API requests an hour per internet connection without signing in, and every
# launcher start asks several things. Answers are kept on disk: reused for a while, then asked
# again with their ETag; a "not modified" answer does not count against the limit.
GITHUB_CACHE = paths.CACHE_DIR / "github"
GITHUB_MAX_AGE = 600  # seconds


class GitHubLimit(OSError):
    """The hourly GitHub limit is reached and there is no earlier answer to use."""


def github_api(path: str, max_age: float = GITHUB_MAX_AGE):
    """GET https://api.github.com/<path> as JSON, cached (see above). Raises on errors, except
    that an earlier answer is used when GitHub cannot be reached or the limit is reached."""
    url = f"https://api.github.com/{path.lstrip('/')}"
    cache = GITHUB_CACHE / (hashlib.sha1(url.encode()).hexdigest() + ".json")
    try:
        old = json.loads(cache.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        old = None
    if old and time.time() - old.get("time", 0) < max_age:
        return old["data"]
    headers = dict(UA, Accept="application/vnd.github+json")
    if old and old.get("etag"):
        headers["If-None-Match"] = old["etag"]
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=20) as r:
            data = json.loads(r.read())
            etag = r.headers.get("ETag", "")
    except urllib.error.HTTPError as e:
        if e.code == 304 and old:
            data, etag = old["data"], old.get("etag", "")
        elif old and (e.code in (403, 429) or e.code >= 500):
            return old["data"]
        elif e.code in (403, 429) and e.headers.get("X-RateLimit-Remaining") == "0":
            reset = e.headers.get("X-RateLimit-Reset", "")
            when = time.strftime("%H:%M", time.localtime(int(reset))) if reset.isdigit() else "an hour"
            raise GitHubLimit("GitHub allows 60 requests an hour without signing in and that is "
                              f"used up for now; try again after {when}") from e
        else:
            raise
    except OSError:
        if old:
            return old["data"]
        raise
    try:
        GITHUB_CACHE.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps({"time": time.time(), "etag": etag, "data": data}),
                         encoding="utf-8")
    except OSError:
        pass
    return data


def check() -> Update | None:
    """Return an Update if the latest release is newer, else None. Never raises for network errors."""
    try:
        rel = github_api(f"repos/{LAUNCHER_REPO}/releases/latest")
    except Exception:  # noqa: BLE001
        return None
    assets = {a["name"]: a["browser_download_url"] for a in rel.get("assets", [])}
    appimage = next((u for n, u in assets.items() if n.lower().endswith(".appimage")), "")
    up = Update(
        version=rel.get("tag_name", "").lstrip("v"),
        url=rel.get("html_url", f"https://github.com/{LAUNCHER_REPO}/releases"),
        appimage_url=appimage,
        sha256_url=assets.get("SHA256SUMS", ""),
    )
    return up if up.version and up.newer else None


def apply_appimage_update(up: Update) -> Path:
    """Download the new AppImage, verify it, and replace the running one. Returns its path."""
    import hashlib

    target = running_appimage()
    if not target:
        raise RuntimeError("not running as an AppImage")
    if not up.appimage_url:
        raise RuntimeError("release has no .AppImage asset")

    data = _get(up.appimage_url, timeout=300)
    if up.sha256_url:
        sums = _get(up.sha256_url).decode()
        want = next((ln.split()[0] for ln in sums.splitlines()
                     if ln.strip().lower().endswith(".appimage")), None)
        if want and hashlib.sha256(data).hexdigest() != want:
            raise RuntimeError("checksum mismatch for the downloaded AppImage")

    tmp = target.with_suffix(".new")
    tmp.write_bytes(data)
    tmp.chmod(tmp.stat().st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)
    tmp.replace(target)  # atomic on the same filesystem
    return target


# Set by the AppImage runtime and python-appimage's AppRun for the running copy only.
_APPIMAGE_ENV = ("APPDIR", "APPIMAGE", "ARGV0", "OWD", "PYTHONHOME", "PYTHONPATH")


def relaunch() -> None:
    """Start this launcher again as a new process (the AppImage, the exe or the Python module)."""
    import subprocess
    import sys

    app = running_appimage()
    if app:
        start_detached(app)
        return
    cmd = [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, "-m", "gclauncher"]
    subprocess.Popen(cmd, start_new_session=True, close_fds=True, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def start_detached(appimage: Path) -> None:
    """Start the (updated) AppImage as a new, independent process."""
    import subprocess

    env = {k: v for k, v in os.environ.items() if k not in _APPIMAGE_ENV}
    subprocess.Popen([str(appimage)], env=env, start_new_session=True, close_fds=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL)


# ---------------------------------------------------------------------------
# Desktop integration (menu entry + icon) for the AppImage
# ---------------------------------------------------------------------------

DESKTOP = Path.home() / ".local/share/applications/gclauncher.desktop"
ICON_DIR = Path.home() / ".local/share/icons/hicolor/256x256/apps"


def icon_name() -> str:
    """The icon's theme name, with a hash of the picture in it. Desktops such as KDE Plasma keep
    icons by name until the next login, so a new picture under the old name would not show."""
    try:
        digest = hashlib.sha256(paths.ICON.read_bytes()).hexdigest()[:8]
    except OSError:
        return "gclauncher"
    return f"gclauncher-{digest}"


def desktop_integrated() -> bool:
    """The menu entry exists and points at the current icon."""
    try:
        name = icon_name()
        return ((ICON_DIR / f"{name}.png").is_file()
                and f"Icon={name}\n" in DESKTOP.read_text(encoding="utf-8"))
    except OSError:
        return False


def integrate_desktop() -> None:
    """Create a menu entry and install the icon. For AppImage runs; harmless otherwise."""
    exe = running_appimage() or Path(os.sys.argv[0]).resolve()
    name = icon_name()
    ICON_DIR.mkdir(parents=True, exist_ok=True)
    if paths.ICON.is_file():
        (ICON_DIR / f"{name}.png").write_bytes(paths.ICON.read_bytes())
        for old in ICON_DIR.glob("gclauncher*.png"):  # earlier pictures, including plain "gclauncher"
            if old.name != f"{name}.png":
                old.unlink(missing_ok=True)
    DESKTOP.parent.mkdir(parents=True, exist_ok=True)
    DESKTOP.write_text(
        "[Desktop Entry]\n"
        "Type=Application\n"
        f"Name={APP_NAME}\n"
        "Comment=Grasscutter private server launcher\n"
        f"Exec={exe} %U\n"
        f"Icon={name}\n"
        "Terminal=false\n"
        "Categories=Game;\n",
        encoding="utf-8",
    )
    _refresh_menu_caches()


def _refresh_menu_caches() -> None:
    """Tell the desktop about the changed entry; every tool is optional."""
    for cmd in (["update-desktop-database", str(DESKTOP.parent)], ["kbuildsycoca6"], ["kbuildsycoca5"]):
        if shutil.which(cmd[0]):
            try:
                subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60)
            except (OSError, subprocess.SubprocessError):
                pass
