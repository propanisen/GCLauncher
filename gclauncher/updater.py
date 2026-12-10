"""Self-update and desktop integration.

The launcher checks its own GitHub releases and, when it runs as an AppImage,
can replace itself with a newer, checksum-verified build. Outside an AppImage it
only reports that a new version exists.
"""

from __future__ import annotations

import json
import os
import re
import stat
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


def check() -> Update | None:
    """Return an Update if the latest release is newer, else None. Never raises for network errors."""
    try:
        rel = json.loads(_get(f"https://api.github.com/repos/{LAUNCHER_REPO}/releases/latest"))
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
ICON_DST = Path.home() / ".local/share/icons/hicolor/256x256/apps/gclauncher.png"


def desktop_integrated() -> bool:
    """The menu entry exists and shows the current icon (it changed in 0.7.0)."""
    try:
        return DESKTOP.is_file() and ICON_DST.read_bytes() == paths.ICON.read_bytes()
    except OSError:
        return False


def integrate_desktop() -> None:
    """Create a menu entry and install the icon. For AppImage runs; harmless otherwise."""
    exe = running_appimage() or Path(os.sys.argv[0]).resolve()
    ICON_DST.parent.mkdir(parents=True, exist_ok=True)
    if paths.ICON.is_file():
        ICON_DST.write_bytes(paths.ICON.read_bytes())
    DESKTOP.parent.mkdir(parents=True, exist_ok=True)
    DESKTOP.write_text(
        "[Desktop Entry]\n"
        "Type=Application\n"
        f"Name={APP_NAME}\n"
        "Comment=Grasscutter private server launcher\n"
        f"Exec={exe} %U\n"
        "Icon=gclauncher\n"
        "Terminal=false\n"
        "Categories=Game;\n",
        encoding="utf-8",
    )
