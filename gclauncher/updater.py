"""Self-update and desktop integration.

The launcher checks its own GitHub releases and, when it runs as the AppImage
(Linux) or the exe (Windows), can replace itself with a newer, checksum-verified
build. Run from source it only reports that a new version exists.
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


def running_exe() -> Path | None:
    """The launcher's own exe on Windows (the PyInstaller build)."""
    import sys

    if os.name == "nt" and getattr(sys, "frozen", False):
        return Path(sys.executable)
    return None


def installed_exe() -> bool:
    """True when the exe was installed by GCLauncher-Setup (its uninstaller sits next to it)."""
    exe = running_exe()
    return bool(exe and (exe.parent / "unins000.exe").is_file())


def running_build() -> Path | None:
    """The file a self-update replaces: the AppImage or the exe; None when run from source."""
    return running_appimage() or running_exe()


def cleanup_old_exe() -> None:
    """Delete the exe an update on Windows renamed (it could not be deleted while it ran)."""
    exe = running_exe()
    if exe:
        exe.with_name(exe.name + ".old").unlink(missing_ok=True)


@dataclass
class Update:
    version: str
    url: str          # release page
    appimage_url: str  # download URL of the .AppImage asset
    sha256_url: str    # SHA256SUMS asset (may be empty)
    exe_url: str = ""    # download URL of the portable Windows exe
    setup_url: str = ""  # download URL of the Windows installer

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


def github_api(path: str, max_age: float = GITHUB_MAX_AGE, timeout: float = 20,
               offline_ok: bool = True):
    """GET https://api.github.com/<path> as JSON, cached (see above). Raises on errors, except
    that an earlier answer is used when GitHub cannot be reached (unless offline_ok is off) or
    the limit is reached."""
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
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=timeout) as r:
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
        if old and offline_ok:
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
    exe = next((u for n, u in assets.items() if n.lower().endswith("-portable.exe")), "")
    setup = next((u for n, u in assets.items() if "setup" in n.lower() and n.lower().endswith(".exe")), "")
    up = Update(
        version=rel.get("tag_name", "").lstrip("v"),
        url=rel.get("html_url", f"https://github.com/{LAUNCHER_REPO}/releases"),
        appimage_url=appimage,
        sha256_url=assets.get("SHA256SUMS", ""),
        exe_url=exe,
        setup_url=setup,
    )
    return up if up.version and up.newer else None


def _verified(up: Update, url: str) -> bytes:
    """Download an asset and check it against the release's SHA256SUMS."""
    name = url.rsplit("/", 1)[-1]
    data = _get(url, timeout=300)
    if not up.sha256_url:
        raise RuntimeError("release has no SHA256SUMS")
    sums = _get(up.sha256_url).decode()
    want = next((ln.split()[0] for ln in sums.splitlines() if ln.strip().endswith(name)), None)
    if not want or hashlib.sha256(data).hexdigest() != want:
        raise RuntimeError(f"checksum mismatch for the downloaded {name}")
    return data


def apply_update(up: Update) -> Path:
    """Download the new build, verify it, and put it in place. Returns what to start afterwards.

    The installed Windows version gets the new installer, which runs once the launcher has
    closed (see start_detached); the AppImage and the portable exe replace themselves.
    """
    exe = running_exe()
    if exe and installed_exe():
        if not up.setup_url:
            raise RuntimeError("release has no installer")
        setup = paths.CACHE_DIR / up.setup_url.rsplit("/", 1)[-1]
        setup.parent.mkdir(parents=True, exist_ok=True)
        setup.write_bytes(_verified(up, up.setup_url))
        return setup
    target = exe or running_appimage()
    if not target:
        raise RuntimeError("not running as an AppImage or exe")
    url = up.exe_url if exe else up.appimage_url
    if not url:
        raise RuntimeError("release has no " + ("portable exe" if exe else "AppImage"))
    data = _verified(up, url)

    tmp = target.with_name(target.name + ".new")
    tmp.write_bytes(data)
    if exe:
        # Windows keeps a running exe locked, but lets it be renamed.
        old = target.with_name(target.name + ".old")
        old.unlink(missing_ok=True)
        target.replace(old)
        tmp.replace(target)
    else:
        tmp.chmod(tmp.stat().st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)
        tmp.replace(target)  # atomic on the same filesystem
    return target


apply_appimage_update = apply_update  # older name


# Set by the AppImage runtime and python-appimage's AppRun for the running copy only.
_APPIMAGE_ENV = ("APPDIR", "APPIMAGE", "ARGV0", "OWD", "PYTHONHOME", "PYTHONPATH")


def relaunch() -> None:
    """Start this launcher again as a new process (the AppImage, the exe or the Python module)."""
    import subprocess
    import sys

    app = running_build()
    if app:
        start_detached(app)
        return
    cmd = [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, "-m", "gclauncher"]
    extra = ({"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt"
             else {"start_new_session": True})
    subprocess.Popen(cmd, env=_fresh_start_env(), close_fds=True, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **extra)


def _fresh_start_env() -> dict[str, str]:
    """The environment for a new, independent launcher.

    The one-file exe (PyInstaller) hands its temporary folder down to everything it starts. The
    updated exe would take itself for a child of the closing launcher and look for its Python in
    that folder, which is gone by then ("Failed to load Python DLL").
    """
    from .elevation import _clean_child_env

    env = _clean_child_env({k: v for k, v in os.environ.items() if k not in _APPIMAGE_ENV})
    if os.name == "nt":
        env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return env


def start_detached(build: Path) -> None:
    """Start the (updated) AppImage or exe as a new, independent process.

    For a downloaded installer: run it silently for this user; it waits for the launcher to
    close, installs, and starts the new version.
    """
    import subprocess

    env = _fresh_start_env()
    if os.name == "nt" and build.name.lower().endswith(".exe") and "setup" in build.name.lower():
        subprocess.Popen([str(build), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART",
                          "/CURRENTUSER", "/UPDATE=1"], env=env, close_fds=True,
                         creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP)
        return
    extra = ({"creationflags": subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP}
             if os.name == "nt" else {"start_new_session": True})
    subprocess.Popen([str(build)], env=env, close_fds=True, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **extra)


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
