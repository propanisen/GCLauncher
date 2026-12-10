"""XDG base directories used by the launcher."""

import os
from pathlib import Path

from . import APP_ID

# Assets shipped inside the package (background, icon).
ASSETS = Path(__file__).resolve().parent / "assets"
BACKGROUND = ASSETS / "background.svg"
ICON = ASSETS / "icon.png"


def _xdg(var: str, default: str) -> Path:
    return Path(os.environ.get(var) or Path.home() / default) / APP_ID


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
