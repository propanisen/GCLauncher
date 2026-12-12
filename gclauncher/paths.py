"""Where the launcher keeps its files.

Linux uses the XDG base directories (~/.config, ~/.local/share, ...). Windows uses %APPDATA% for
the settings and %LOCALAPPDATA% for everything else, so nothing needs admin rights.

The portable Windows exe keeps everything in a "GCLauncher-Data" folder next to itself instead
(for example on a USB stick). It counts as portable when its file name contains "portable" or
when that folder exists next to it.
"""

import os
import sys
from pathlib import Path

from . import APP_ID, APP_NAME

# Assets shipped inside the package (background, icon).
ASSETS = Path(__file__).resolve().parent / "assets"
BACKGROUND = ASSETS / "background.svg"
ICON = ASSETS / "icon.png"


def _xdg(var: str, default: str) -> Path:
    return Path(os.environ.get(var) or Path.home() / default) / APP_ID


def _windows(var: str, default: str) -> Path:
    return Path(os.environ.get(var) or Path.home() / default) / APP_NAME


WINDOWS = os.name == "nt"
PORTABLE_FOLDER = "GCLauncher-Data"


def _portable_root() -> Path | None:
    if not (WINDOWS and getattr(sys, "frozen", False)):
        return None
    exe = Path(sys.executable)
    root = exe.parent / PORTABLE_FOLDER
    if "portable" in exe.name.lower() or root.is_dir():
        return root
    return None


PORTABLE_ROOT = _portable_root()

if PORTABLE_ROOT:
    CONFIG_DIR = PORTABLE_ROOT / "config"
    DATA_DIR = PORTABLE_ROOT / "data"
    CACHE_DIR = PORTABLE_ROOT / "cache"
    STATE_DIR = PORTABLE_ROOT / "logs"
elif WINDOWS:
    CONFIG_DIR = _windows("APPDATA", "AppData/Roaming")
    DATA_DIR = _windows("LOCALAPPDATA", "AppData/Local")
    CACHE_DIR = DATA_DIR / "cache"
    STATE_DIR = DATA_DIR / "logs"
else:
    CONFIG_DIR = _xdg("XDG_CONFIG_HOME", ".config")
    DATA_DIR = _xdg("XDG_DATA_HOME", ".local/share")
    CACHE_DIR = _xdg("XDG_CACHE_HOME", ".cache")
    STATE_DIR = _xdg("XDG_STATE_HOME", ".local/state")

CONFIG_FILE = CONFIG_DIR / "config.ini"
PATCH_CACHE = CACHE_DIR / "patch"
DEFAULT_PREFIX = DATA_DIR / "prefix"
GAME_LOG = STATE_DIR / "game.log"


def ensure_dirs() -> None:
    for d in (CONFIG_DIR, DATA_DIR, CACHE_DIR, STATE_DIR, PATCH_CACHE):
        d.mkdir(parents=True, exist_ok=True)
