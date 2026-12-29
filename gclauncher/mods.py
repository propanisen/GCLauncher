"""3DMigoto mods: browse GameBanana, and install, switch and remove mods in the Mods folder.

Mods need XXMI with GIMI (built on 3DMigoto). The launcher downloads and verifies both, or uses a
folder where the player has them already; mods are folders inside the "Mods" folder there.
3DMigoto skips every folder whose name starts with "DISABLED", so switching a mod off is a rename,
the same way Cultivation and the loaders' own tools do it.

GameBanana's public API (apiv11) needs no account, also for mods marked as mature: each entry
carries _sInitialVisibility ("show", "warn" or "hide") and the launcher filters on that itself.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import hashlib
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from . import archives, paths, updater

GAME_ID = 8552  # the game on GameBanana
API = "https://gamebanana.com/apiv11"
PER_PAGE = 30
DISABLED = "DISABLED_"
INFO_FILE = "modinfo.json"  # same name and fields Cultivation writes, so both read each other's mods

# Sort aliases GameBanana's Mod/Index accepts (checked against the API).
SORTS = {
    "newest": "Generic_Newest",
    "updated": "Generic_LatestUpdated",
    "liked": "Generic_MostLiked",
    "downloaded": "Generic_MostDownloaded",
    "viewed": "Generic_MostViewed",
}

ARCHIVE_SUFFIXES = (".zip", ".7z", ".rar")


class ModError(RuntimeError):
    pass


@dataclass
class OnlineMod:
    id: int
    name: str
    author: str
    url: str
    image: str  # small preview picture, may be empty
    likes: int
    views: int
    visibility: str  # show | warn | hide
    category: str = ""
    category_icon: str = ""
    added: int = 0  # unix time
    updated: int = 0  # unix time
    big_image: str = ""  # larger preview picture for the detail view, may be empty
    posts: int = 0
    subcategory: str = ""  # GameBanana's sub-section, for skins the character

    @property
    def mature(self) -> bool:
        return self.visibility != "show"


@dataclass
class Category:
    id: int
    name: str
    count: int
    icon: str


@dataclass
class ModFile:
    name: str
    size: int
    url: str
    contains_exe: bool
    analysis: str  # GameBanana's virus scan result, "ok" when clean


@dataclass
class InstalledMod:
    folder: Path
    name: str
    enabled: bool
    info: dict = field(default_factory=dict)

    @property
    def key(self) -> str:
        """The folder name without the DISABLED_ prefix."""
        n = self.folder.name
        return n[len(DISABLED):] if n.startswith(DISABLED) else n


# -- GameBanana --------------------------------------------------------------------------------
# GameBanana blocks clients that ask too often. The launcher only asks when the player opens the
# mods page, turns a page or searches; answers are kept for a while, preview pictures on disk for
# good, and requests are spaced out.

MIN_GAP = 1.0  # seconds between two API requests
IMAGE_GAP = 0.3  # seconds between two preview pictures (they come from GameBanana's image server)
ANSWER_MAX_AGE = 600  # seconds an API answer is reused
IMAGE_CACHE = paths.CACHE_DIR / "mod-previews"
_lock = threading.Lock()
_last: dict[str, float] = {}
_answers: dict[str, tuple[float, object]] = {}


def _request(url: str, timeout: float = 30, gap: float = MIN_GAP) -> bytes:
    lane = urllib.parse.urlsplit(url).hostname or ""
    with _lock:
        wait = _last.get(lane, 0.0) + gap - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        _last[lane] = time.monotonic()
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=updater.UA),
                                    timeout=timeout) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        if e.code == 429:
            raise ModError("GameBanana asks to slow down. Try again in a few minutes.") from e
        raise


def _get_json(url: str):
    hit = _answers.get(url)
    if hit and time.monotonic() - hit[0] < ANSWER_MAX_AGE:
        return hit[1]
    data = json.loads(_request(url).decode("utf-8"))
    if isinstance(data, dict) and data.get("_sErrorCode"):
        raise ModError(f"GameBanana: {data.get('_sErrorCode')}")
    _answers[url] = (time.monotonic(), data)
    return data


def _image(record: dict, big: bool = False) -> str:
    for img in (record.get("_aPreviewMedia") or {}).get("_aImages") or []:
        if big:
            name = img.get("_sFile530") or img.get("_sFile")
        else:
            name = img.get("_sFile220") or img.get("_sFile100") or img.get("_sFile")
        if img.get("_sBaseUrl") and name:
            return f"{img['_sBaseUrl']}/{name}"
    return ""


def _online(record: dict) -> OnlineMod | None:
    if record.get("_sModelName") != "Mod":
        return None
    return OnlineMod(
        id=int(record["_idRow"]),
        name=record.get("_sName", ""),
        author=(record.get("_aSubmitter") or {}).get("_sName", ""),
        url=record.get("_sProfileUrl", f"https://gamebanana.com/mods/{record['_idRow']}"),
        image=_image(record),
        likes=int(record.get("_nLikeCount") or 0),
        views=int(record.get("_nViewCount") or 0),
        visibility=record.get("_sInitialVisibility") or "show",
        category=(record.get("_aRootCategory") or {}).get("_sName", ""),
        category_icon=(record.get("_aRootCategory") or {}).get("_sIconUrl", ""),
        subcategory=(record.get("_aSubCategory") or {}).get("_sName", ""),
        added=int(record.get("_tsDateAdded") or 0),
        updated=int(record.get("_tsDateModified") or record.get("_tsDateAdded") or 0),
        big_image=_image(record, big=True),
    )


def categories() -> list[Category]:
    """The game's mod sections on GameBanana, the biggest first."""
    q = urllib.parse.urlencode({"_idGameRow": GAME_ID, "_sSort": "a_to_z", "_bShowEmpty": "true"})
    data = _get_json(f"{API}/Mod/Categories?{q}")
    found = [Category(id=int(c["_idRow"]), name=c.get("_sName", ""), count=int(c.get("_nItemCount") or 0),
                      icon=c.get("_sIconUrl", ""))
             for c in data if isinstance(c, dict) and c.get("_idRow") and not c.get("_bIsObsolete")]
    return sorted(found, key=lambda c: -c.count)


def _children(parent: int) -> list[Category]:
    q = urllib.parse.urlencode({"_idCategoryRow": int(parent), "_sSort": "a_to_z", "_bShowEmpty": "true"})
    data = _get_json(f"{API}/Mod/Categories?{q}")
    return [Category(id=int(c["_idRow"]), name=c.get("_sName", ""), count=int(c.get("_nItemCount") or 0),
                     icon=c.get("_sIconUrl", ""))
            for c in data if isinstance(c, dict) and c.get("_idRow") and not c.get("_bIsObsolete")] \
        if isinstance(data, list) else []


def characters(skins: int) -> list[Category]:
    """The characters of the Skins section, A to Z. On GameBanana they sit one level deeper,
    in Skins > Characters; the other sub-sections (weapons, NPCs) come after them."""
    found: list[Category] = []
    rest: list[Category] = []
    for sub in _children(skins):
        if sub.name.lower() == "characters":
            found = [c for c in _children(sub.id) if c.count > 0]
        elif sub.count > 0:
            rest.append(sub)
    return sorted(found, key=lambda c: c.name.lower()) + rest


def browse(page: int = 1, sort: str = "newest", search: str = "",
           mature: bool = False, category: int = 0,
           sub: int = 0) -> tuple[list[OnlineMod], bool, int]:
    """One page of mods; returns (mods, more pages follow, mature mods left out).

    sub is a sub-section such as one character of the Skins section; it replaces category in
    the request. Inside a section or character, a search looks for the text in the mod names
    there; without one it uses GameBanana's full search."""
    text = search.strip()
    section = int(sub or category)
    if text and not section:
        q = urllib.parse.urlencode({"_nPage": page, "_sOrder": "best_match", "_idGameRow": GAME_ID,
                                    "_sSearchString": text, "_sModelName": "Mod"})
        data = _get_json(f"{API}/Util/Search/Results?{q}")
    else:
        params = {"_nPage": page, "_nPerpage": PER_PAGE, "_aFilters[Generic_Game]": GAME_ID,
                  "_sSort": SORTS.get(sort, SORTS["newest"])}
        if section:
            params["_aFilters[Generic_Category]"] = section
        if text:
            params["_aFilters[Generic_Name]"] = f"contains,{text}"
        data = _get_json(f"{API}/Mod/Index?{urllib.parse.urlencode(params)}")
    meta = data.get("_aMetadata") or {}
    mods = [m for m in (_online(r) for r in data.get("_aRecords") or []) if m]
    shown = mods if mature else [m for m in mods if not m.mature]
    return shown, not meta.get("_bIsComplete", True), len(mods) - len(shown)


def files(mod_id: int) -> list[ModFile]:
    data = _get_json(f"{API}/Mod/{int(mod_id)}/DownloadPage")
    if data.get("_bIsTrashed") or data.get("_bIsWithheld"):
        return []
    return [ModFile(name=f.get("_sFile", ""), size=int(f.get("_nFilesize") or 0),
                    url=f.get("_sDownloadUrl", ""), contains_exe=bool(f.get("_bContainsExe")),
                    analysis=f.get("_sAnalysisResult", ""))
            for f in data.get("_aFiles") or [] if f.get("_sDownloadUrl")]


def fetch_image(url: str) -> bytes:
    """A preview picture, from the disk cache when it was loaded before."""
    cached = IMAGE_CACHE / (hashlib.sha1(url.encode()).hexdigest() + Path(url).suffix[:5])
    try:
        return cached.read_bytes()
    except OSError:
        pass
    data = _request(url, timeout=20, gap=IMAGE_GAP)
    IMAGE_CACHE.mkdir(parents=True, exist_ok=True)
    cached.write_bytes(data)
    return data


# -- Mods folder -------------------------------------------------------------------------------

def _find_ini(base: Path, depth: int = 3) -> Path | None:
    """The folder holding d3dx.ini at or below base; the one for this game (GIMI) wins over others.

    XXMI keeps one 3DMigoto copy per game in its own subfolder, so pointing at XXMI's main
    folder is enough.
    """
    found: list[Path] = []
    level = [base]
    for _ in range(depth + 1):
        nxt = []
        for d in level:
            if (d / "d3dx.ini").is_file():
                found.append(d)
            try:
                nxt += [c for c in d.iterdir() if c.is_dir() and c.name.lower() != "mods"]
            except OSError:
                pass
        if found:
            break
        level = nxt
    if not found:
        return None
    return next((d for d in found if "gimi" in d.name.lower()), found[0])


def loader_root(loader_dir: str | Path) -> Path | None:
    """The 3DMigoto folder (with d3dx.ini) inside the folder the player chose, if there is one."""
    if not loader_dir:
        return None
    p = Path(loader_dir).expanduser()
    if p.name.lower() == "mods":
        p = p.parent
    return _find_ini(p) if p.is_dir() else None


def mods_dir(loader_dir: str | Path) -> Path | None:
    """The Mods folder for the chosen loader folder (XXMI's main folder works too)."""
    if not loader_dir:
        return None
    p = Path(loader_dir).expanduser()
    if p.name.lower() == "mods":
        return p
    root = loader_root(p) or p
    for name in ("Mods", "mods"):
        if (root / name).is_dir():
            return root / name
    return root / "Mods"


def ensure_mods_dir(loader_dir: str | Path) -> Path | None:
    """mods_dir, created when the loader has none yet."""
    m = mods_dir(loader_dir)
    if m and m.parent.is_dir():
        m.mkdir(exist_ok=True)
    return m


def installed(loader_dir: str | Path) -> list[InstalledMod]:
    root = mods_dir(loader_dir)
    if not root or not root.is_dir():
        return []
    out = []
    for d in sorted(root.iterdir(), key=lambda p: p.name.lower().removeprefix(DISABLED.lower())):
        if not d.is_dir():
            continue
        info = {}
        try:
            info = json.loads((d / INFO_FILE).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
        enabled = not d.name.upper().startswith("DISABLED")
        name = info.get("name") or (d.name[len(DISABLED):] if d.name.startswith(DISABLED) else d.name)
        out.append(InstalledMod(folder=d, name=str(name), enabled=enabled, info=info))
    return out


IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp", ".gif")


def preview(mod: InstalledMod) -> bytes | None:
    """A picture for an installed mod: its GameBanana preview (cached on disk, so normally no
    request), or a picture the mod brings along in its folder."""
    for url in (mod.info.get("images") or [])[:1]:
        try:
            return fetch_image(str(url))
        except Exception:  # noqa: BLE001 - try the folder instead
            pass
    try:
        files = sorted((p for p in mod.folder.rglob("*") if p.suffix.lower() in IMAGE_SUFFIXES
                        and len(p.relative_to(mod.folder).parts) <= 2),
                       key=lambda p: ("preview" not in p.name.lower(), len(p.parts), p.name.lower()))
        return files[0].read_bytes() if files else None
    except OSError:
        return None


def set_enabled(mod: InstalledMod, enabled: bool) -> InstalledMod:
    if mod.enabled == enabled:
        return mod
    target = mod.folder.with_name(mod.key if enabled else DISABLED + mod.key)
    if target.exists():
        raise ModError(f"{target.name} already exists")
    mod.folder.rename(target)
    return InstalledMod(folder=target, name=mod.name, enabled=enabled, info=mod.info)


def remove(mod: InstalledMod) -> None:
    shutil.rmtree(mod.folder)


def _safe_name(name: str) -> str:
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", name).strip(" .")
    return name[:80] or "Mod"


def _free_folder(root: Path, name: str) -> Path:
    base = _safe_name(name)
    for i in range(1, 1000):
        candidate = base if i == 1 else f"{base} ({i})"
        if not (root / candidate).exists() and not (root / (DISABLED + candidate)).exists():
            return root / candidate
    raise ModError("no free folder name")


# -- XXMI ------------------------------------------------------------------------------------
# XXMI Launcher (GPL-3.0) is downloaded from its own GitHub releases, never shipped with the
# launcher. Its portable zip holds only the XXMI program; XXMI installs this game's part (GIMI,
# with d3dx.ini and the Mods folder) itself on its first start.

XXMI_REPO = "SpectrumQT/XXMI-Launcher"
XXMI_DIR = paths.DATA_DIR / "XXMI"
XXMI_EXE = Path("Resources") / "Bin" / "XXMI Launcher.exe"


@dataclass
class XxmiRelease:
    version: str
    url: str
    sha256: str
    size: int


def xxmi_release() -> XxmiRelease:
    """The newest portable XXMI build and the SHA-256 GitHub lists for it."""
    rel = updater.github_api(f"repos/{XXMI_REPO}/releases/latest")
    for a in rel.get("assets") or []:
        name = a.get("name", "")
        digest = a.get("digest") or ""
        if "portable" in name.lower() and name.lower().endswith(".zip"):
            if not digest.startswith("sha256:"):
                raise ModError(f"GitHub lists no SHA-256 for {name}")
            return XxmiRelease(rel.get("tag_name", ""), a["browser_download_url"],
                               digest.split(":", 1)[1], int(a.get("size") or 0))
    raise ModError("the newest XXMI release has no portable zip")


def xxmi_exe(loader_dir: str | Path) -> Path | None:
    """XXMI Launcher.exe in the chosen folder (XXMI's main folder), if it is there."""
    if not loader_dir:
        return None
    p = Path(loader_dir).expanduser()
    for base in (p, p.parent):
        if (base / XXMI_EXE).is_file():
            return base / XXMI_EXE
    return None


def xxmi_root(loader_dir: str | Path) -> Path | None:
    exe = xxmi_exe(loader_dir)
    return exe.parents[2] if exe else None


def xxmi_launch_ready(loader_dir: str | Path) -> bool:
    """XXMI is there and has installed GIMI, so the game can be started through it."""
    root = xxmi_root(loader_dir)
    return bool(root) and all(p.name in _record(root) for p in PACKAGES) and bool(loader_root(loader_dir))


def xxmi_command(loader_dir: str | Path) -> list[str]:
    """XXMI without its window: it starts the game, loads GIMI into it and quits."""
    return [str(xxmi_exe(loader_dir)), "--nogui", "--xxmi", "GIMI"]


def xxmi_errors(loader_dir: str | Path, lines: int = 12) -> str:
    """The end of XXMI's own log, without its event chatter."""
    root = xxmi_root(loader_dir)
    try:
        text = (root / "XXMI Launcher Log.txt").read_text(encoding="utf-8", errors="replace")
    except (OSError, TypeError):
        return ""
    kept = [ln for ln in text.splitlines() if ln.strip() and " DEBUG " not in ln]
    return "\n".join(kept[-lines:])


FPS_GAME = 60  # the highest limit in the game's own settings
FPS_MIN, FPS_DEFAULT, FPS_MAX = 61, 120, 360
FPS_CHOICES = (90, 120, 144, 165, 180, 240, 300, 360)


def configure_xxmi(loader_dir: str | Path, game_dir: Path, fps: int | None = None,
                   fullscreen: bool = False) -> bool:
    """Point XXMI's GIMI at the launcher's game folder and let it start the game directly.

    XXMI keeps its settings in "XXMI Launcher Config.json"; under Proton it sees Linux paths
    through Wine's Z: drive.

    fps: the limit for XXMI's FPS unlocker, 0 = off (the game's own 60), None = as set in XXMI.
    fullscreen: the unlocker starts the game with a window mode of its own (XXMI's default has no
    window frame), so it is told the one the player uses in the game.
    Returns whether the unlocker is on.
    """
    root = xxmi_root(loader_dir)
    if not root:
        raise ModError("XXMI was not found")
    data = _xxmi_config(root)
    importer = data.setdefault("Importers", {}).setdefault("GIMI", {}).setdefault("Importer", {})
    folder = str(game_dir) if paths.WINDOWS else "Z:" + str(game_dir).replace("/", "\\")
    wanted = {"game_folder": folder, "game_launch": "DIRECT"}
    if fps is not None:
        wanted["unlock_fps"] = fps > 0
        if not paths.WINDOWS:
            # XXMI's own choice (SHELL) looks for the game by name while the unlocker is still
            # creating it; Wine then answers "invalid handle" and XXMI gives up without the mods.
            wanted["start_method"] = "NATIVE" if fps > 0 else "SHELL"
        if fps > 0:
            wanted["unlock_fps_value"] = fps
            wanted["window_mode"] = "FULLSCREEN" if fullscreen else "WINDOWED"
    if any(importer.get(k) != v for k, v in wanted.items()):
        importer.update(wanted)
        _write_xxmi_config(root, data)
    return bool(importer.get("unlock_fps"))


def fps_setting(cfg) -> int | None:
    """The launcher's FPS setting in the form configure_xxmi takes."""
    if cfg.get("fps_unlock") not in ("0", "1"):
        return None
    if cfg.get("fps_unlock") == "0":
        return 0
    try:
        return min(max(int(cfg.get("fps_limit")), FPS_MIN), FPS_MAX)
    except ValueError:
        return FPS_DEFAULT


def fps_max(cfg) -> int:
    """The highest FPS the game runs with, 0 without XXMI and GIMI or with mods off."""
    loader = cfg.get("mods_loader_dir") if cfg.get("mods_enabled") == "1" else ""
    if not loader or not xxmi_launch_ready(loader):
        return 0
    root = xxmi_root(loader)
    fps = fps_setting(cfg)
    if fps is None:
        importer = _xxmi_config(root).get("Importers", {}).get("GIMI", {}).get("Importer", {})
        fps = importer.get("unlock_fps_value", FPS_DEFAULT) if importer.get("unlock_fps") else 0
    return fps or FPS_GAME


# Held while XXMI or its packages are replaced, so two installs or a game start never meet.
LOADER_LOCK = threading.RLock()


def install_xxmi(tick=None) -> Path:
    with LOADER_LOCK:
        return _install_xxmi(tick)


def _install_xxmi(tick=None) -> Path:
    """Download the portable XXMI into the launcher's data folder, then GIMI and the libraries
    it needs; returns the folder. An update keeps GIMI, the mods and XXMI's settings.

    tick may raise Cancelled. It is only called while downloading and before files are put in
    place, never in between, so a cancelled run leaves no half-copied folder."""
    rel = xxmi_release()
    archive = archives.download(rel.url, rel.sha256, tick=tick)
    staging = paths.CACHE_DIR / "xxmi-unpack"
    shutil.rmtree(staging, ignore_errors=True)
    try:
        if tick:
            tick(None, "Unpacking…")
        archives.unpack(archive, staging)
        XXMI_DIR.mkdir(parents=True, exist_ok=True)
        shutil.copytree(staging, XXMI_DIR, dirs_exist_ok=True)
    finally:
        archive.unlink(missing_ok=True)
        shutil.rmtree(staging, ignore_errors=True)
    _set_package_version(XXMI_DIR, "Launcher", rel.version.lstrip("v"))
    ensure_packages(XXMI_DIR, tick)
    return XXMI_DIR


# XXMI's own packages, installed the way XXMI installs them (see core/package_manager.py and
# core/packages/ in XXMI-Launcher), so XXMI finds them ready and never asks to install anything:
# the zip of each GitHub release is checked against the ECDSA signature in the release notes
# with the public key XXMI carries for that package.
SPECTRUM_KEY = ("MHYwEAYHKoZIzj0CAQYFK4EEACIDYgAEYac352uRGKZh6LOwK0fVDW/TpyECEfnRtUp+bP2PJPP63SWOkJ3a/d9pAnP"
                "fYezRVJ1hWjZtpRTT8HEAN/b4mWpJvqO43SAEV/1Q6vz9Rk/VvRV3jZ6B/tmqVnIeHKEb")
GIMI_KEY = ("MHYwEAYHKoZIzj0CAQYFK4EEACIDYgAET5SWORxEdlJ3RXWIFiuwMX6oyZedz+DgaxtsbpWyxNQJDgIDj4uKLLJlvhRN"
            "pnkFEuQntgJKzJs0SpASBEguPOTE7VSnmp+x5uyDmsQsWzsRSAZip++a02jqR/K2j18H")
SIGNATURE = re.compile(r"^## Signature[\r\n]+- ([A-Za-z0-9+/=]+)\r?$", re.MULTILINE)


@dataclass(frozen=True)
class XxmiPackage:
    name: str  # XXMI's package name
    repo: str
    asset_prefix: str  # asset name before the version
    key: str
    folder: str  # relative to the XXMI folder
    importer: bool = False  # a model importer (GIMI): merged into its folder, Mods kept


PACKAGES = (
    XxmiPackage("XXMI", "SpectrumQT/XXMI-Libs-Package", "XXMI-PACKAGE-v", SPECTRUM_KEY,
                "Resources/Packages/XXMI"),
    XxmiPackage("GI-FPS-Unlocker", "SpectrumQT/GI-FPS-Unlocker-Package",
                "GENSHIN-FPS-UNLOCK-PACKAGE-v", SPECTRUM_KEY, "Resources/Packages/GI-FPS-Unlocker"),
    XxmiPackage("GIMI", "SilentNightSound/GIMI-Package", "GIMI-PACKAGE-v", GIMI_KEY, "GIMI",
                importer=True),
)
PACKAGE_RECORD = "gclauncher-packages.json"


def _verify(key: str, signature: str, data: bytes) -> bool:
    import base64

    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    try:
        public = serialization.load_der_public_key(base64.b64decode(key))
        public.verify(base64.b64decode(signature), data, ec.ECDSA(hashes.SHA256()))
        return True
    except Exception:  # noqa: BLE001 - any failure means "not verified"
        return False


def _record(root: Path) -> dict:
    try:
        return json.loads((root / PACKAGE_RECORD).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _xxmi_config(root: Path) -> dict:
    try:
        return json.loads((root / "XXMI Launcher Config.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _write_xxmi_config(root: Path, data: dict) -> None:
    (root / "XXMI Launcher Config.json").write_text(json.dumps(data, indent=4), encoding="utf-8")


def _set_package_version(root: Path, name: str, version: str) -> None:
    """Tell XXMI a package is installed and current, so it neither installs nor offers it."""
    data = _xxmi_config(root)
    entry = data.setdefault("Packages", {}).setdefault("packages", {}).setdefault(name, {})
    entry.update(latest_version=version, deployed_version=version, skipped_version="",
                 update_check_time=int(time.time()))
    launcher = data.setdefault("Launcher", {})
    launcher["active_importer"] = "GIMI"
    enabled = launcher.get("enabled_importers")
    if isinstance(enabled, list) and "GIMI" not in enabled:
        enabled.append("GIMI")
    elif not isinstance(enabled, list):
        launcher["enabled_importers"] = ["GIMI"]
    _write_xxmi_config(root, data)


def _xcmd_deletes(importer: Path, xcmd: Path, section: str) -> None:
    """Run the "delete = ..." lines of one section of GIMI's Core/auto_update.xcmd."""
    try:
        lines = xcmd.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return
    current = ""
    for line in lines:
        line = line.strip()
        if line.startswith("["):
            current = line.strip("[]")
            continue
        if current != section or not line.lower().startswith("delete"):
            continue
        rel = line.split("=", 1)[1].strip().replace("\\", "/").strip("/")
        top = rel.split("/", 1)[0]
        # Like XXMI: only inside Core or ShaderFixes, never those folders themselves.
        if top not in ("Core", "ShaderFixes") or "/" not in rel or ".." in rel.split("/"):
            continue
        target = importer / rel
        if target.is_dir():
            shutil.rmtree(target, ignore_errors=True)
        elif target.exists():
            target.unlink()


def _install_package(root: Path, pkg: XxmiPackage, rel: dict, tick=None) -> str:
    version = str(rel.get("tag_name", "")).lstrip("v")
    asset_name = f"{pkg.asset_prefix}{version}.zip"
    asset = next((a for a in rel.get("assets") or [] if a.get("name") == asset_name), None)
    match = SIGNATURE.search(rel.get("body") or "")
    if not asset or not match:
        raise ModError(f"{pkg.name} {version}: no {asset_name} or no signature in the release")
    signature = match.group(1)
    digest = asset.get("digest") or ""
    archive = archives.fetch(asset["browser_download_url"], paths.CACHE_DIR / asset_name, tick,
                             digest.split(":", 1)[1] if digest.startswith("sha256:") else "")
    staging = paths.CACHE_DIR / f"xxmi-{pkg.name}"
    shutil.rmtree(staging, ignore_errors=True)
    try:
        data = archive.read_bytes()
        if not _verify(pkg.key, signature, data):
            raise ModError(f"{asset_name}: the signature does not match")
        manifest = None
        if pkg.name == "XXMI":
            # The libraries' release also carries a Manifest.json with a signature per DLL.
            m = next((a for a in rel.get("assets") or [] if a.get("name") == "Manifest.json"), None)
            if not m:
                raise ModError(f"{pkg.name} {version}: the release has no Manifest.json")
            manifest = _request(m["browser_download_url"])
            sigs = json.loads(manifest.decode("utf-8")).get("signatures") or {}
            with zipfile.ZipFile(archive) as z:
                for dll, sig in sigs.items():
                    if not _verify(pkg.key, sig, z.read(dll)):
                        raise ModError(f"{dll}: the signature does not match")
        if tick:
            tick(None, "Unpacking…")
        unpack(archive, staging)
        dest = root / pkg.folder
        if pkg.importer:
            xcmd = staging / "Core" / "auto_update.xcmd"
            _xcmd_deletes(dest, xcmd, "PreInstall")
            dest.mkdir(parents=True, exist_ok=True)
            shutil.copytree(staging, dest, dirs_exist_ok=True)
            _xcmd_deletes(dest, dest / "Core" / "auto_update.xcmd", "PostInstall")
            (dest / "Mods").mkdir(exist_ok=True)
            pkg_dir = root / "Resources" / "Packages" / pkg.name
            pkg_dir.mkdir(parents=True, exist_ok=True)
            (pkg_dir / "Manifest.json").write_text(json.dumps(
                {"version": version, "signatures": {asset_name: signature}}, indent=4), encoding="utf-8")
        else:
            shutil.rmtree(dest, ignore_errors=True)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(staging, dest)
            if manifest is not None:
                (dest / "Manifest.json").write_bytes(manifest)
    finally:
        archive.unlink(missing_ok=True)
        shutil.rmtree(staging, ignore_errors=True)
    return version


def managed_root(loader_dir: str | Path) -> Path | None:
    """The XXMI folder, if the launcher installed its packages (and so keeps them current)."""
    root = xxmi_root(loader_dir)
    return root if root and (root / PACKAGE_RECORD).is_file() else None


def launcher_version(root: Path) -> str:
    entry = (_xxmi_config(root).get("Packages") or {}).get("packages", {}).get("Launcher") or {}
    return str(entry.get("deployed_version") or "")


def update_packages(loader_dir: str | Path, tick=None) -> list[str]:
    """At launcher start: update an XXMI the launcher installed, and its packages. tick is only
    called once something is installed."""
    with LOADER_LOCK:
        return _update_packages(loader_dir, tick)


def _update_packages(loader_dir: str | Path, tick=None) -> list[str]:
    root = managed_root(loader_dir)
    if not root:
        return []
    # A game start waits for this: give up at the first request GitHub does not answer quickly.
    for repo in (XXMI_REPO, *(p.repo for p in PACKAGES)):
        updater.github_api(f"repos/{repo}/releases/latest", timeout=6, offline_ok=False)
    if root.resolve() == XXMI_DIR.resolve():
        latest = xxmi_release().version.lstrip("v")
        if latest and launcher_version(root) != latest:
            install_xxmi(tick)  # also brings the packages up to date
            return [f"XXMI {latest}"]
    return ensure_packages(root, tick)


@dataclass
class LoaderState:
    """What the main window shows about the mod loader."""
    root: Path | None = None  # the folder with d3dx.ini
    managed: bool = False  # XXMI with packages the launcher installed
    installed: dict = field(default_factory=dict)  # package -> version ("XXMI" = the launcher)
    updates: dict = field(default_factory=dict)  # package -> newer version on GitHub
    error: str = ""  # GitHub could not be asked


def loader_state(loader_dir: str | Path, online: bool = True) -> LoaderState:
    state = LoaderState(root=loader_root(loader_dir) if loader_dir else None)
    root = managed_root(loader_dir) if loader_dir else None
    if not root:
        return state
    state.managed = True
    record = _record(root)
    state.installed = {"XXMI": launcher_version(root), "GIMI": record.get("GIMI", "")}
    if not online:
        return state
    try:
        if root.resolve() == XXMI_DIR.resolve():
            latest = xxmi_release().version.lstrip("v")
            if latest and latest != state.installed["XXMI"]:
                state.updates["XXMI"] = latest
        for pkg in PACKAGES:
            rel = updater.github_api(f"repos/{pkg.repo}/releases/latest")
            latest = str(rel.get("tag_name", "")).lstrip("v")
            if latest and latest != record.get(pkg.name):
                state.updates[pkg.name] = latest
    except Exception as e:  # noqa: BLE001 - offline: show what is installed
        state.error = str(e)
    return state


def log(line: str) -> None:
    try:
        paths.STATE_DIR.mkdir(parents=True, exist_ok=True)
        with (paths.STATE_DIR / "mods.log").open("a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + line + "\n")
    except OSError:
        pass


def ensure_packages(root: Path, tick=None) -> list[str]:
    """Install or update GIMI and the libraries XXMI needs; returns what was installed."""
    record = _record(root)
    done = []
    for pkg in PACKAGES:
        rel = updater.github_api(f"repos/{pkg.repo}/releases/latest")
        version = str(rel.get("tag_name", "")).lstrip("v")
        if record.get(pkg.name) == version and (root / pkg.folder).is_dir():
            continue
        if tick:
            tick(None, f"{pkg.name} {version}…")
        record[pkg.name] = _install_package(root, pkg, rel, tick)
        log(f"installed {pkg.name} {version} into {root}")
        (root / PACKAGE_RECORD).write_text(json.dumps(record, indent=2), encoding="utf-8")
        _set_package_version(root, pkg.name, version)
        done.append(f"{pkg.name} {version}")
    return done


# -- Unpacking ---------------------------------------------------------------------------------

def _tool_commands(archive: Path, dest: Path) -> list[list[str]]:
    """External programs that unpack .7z and .rar, in the order they are tried."""
    cmds = []
    for exe in ("7zz", "7z", "7za"):
        if shutil.which(exe):
            cmds.append([exe, "x", "-y", f"-o{dest}", str(archive)])
    if archive.suffix.lower() == ".rar":
        for exe in ("unrar", "unar"):
            if shutil.which(exe):
                cmds.append([exe, "x", "-o+", str(archive), str(dest) + os.sep] if exe == "unrar"
                            else [exe, "-f", "-o", str(dest), str(archive)])
    # bsdtar (libarchive) reads zip, 7z and rar; Windows 10 and later ship it as tar.exe.
    for exe in ("bsdtar", "tar") if paths.WINDOWS else ("bsdtar",):
        if shutil.which(exe):
            cmds.append([exe, "-xf", str(archive), "-C", str(dest)])
    return cmds


def _check_inside(dest: Path) -> None:
    root = dest.resolve()
    for p in dest.rglob("*"):
        if p.is_symlink() or not p.resolve().is_relative_to(root):
            raise ModError(f"unsafe path in the archive: {p.relative_to(dest)}")


def unpack(archive: Path, dest: Path) -> None:
    """Unpack a .zip, .7z or .rar into dest. .7z and .rar need 7-Zip, unrar or bsdtar."""
    dest.mkdir(parents=True, exist_ok=True)
    if archive.suffix.lower() == ".zip":
        with zipfile.ZipFile(archive) as z:
            for member in z.namelist():
                if member.startswith(("/", "\\")) or ".." in Path(member.replace("\\", "/")).parts:
                    raise ModError(f"unsafe path in {archive.name}: {member}")
            z.extractall(dest)
        return
    cmds = _tool_commands(archive, dest)
    if not cmds:
        raise ModError(f"no program to unpack {archive.suffix} files was found (7-Zip, unrar or "
                       "bsdtar). Unpack the archive yourself and install the folder instead.")
    flags = subprocess.CREATE_NO_WINDOW if paths.WINDOWS else 0
    last = ""
    for cmd in cmds:
        r = subprocess.run(cmd, capture_output=True, text=True, creationflags=flags)
        if r.returncode == 0:
            _check_inside(dest)
            return
        last = (r.stderr or r.stdout).strip().splitlines()[-1:] or [""]
        last = last[0]
        for p in dest.iterdir():
            shutil.rmtree(p) if p.is_dir() else p.unlink()
    raise ModError(f"could not unpack {archive.name}: {last}")


def _mod_root(folder: Path) -> Path:
    """Step into folders that hold only one folder, so the mod lands one level below Mods."""
    while True:
        entries = [p for p in folder.iterdir() if p.name not in ("__MACOSX",)]
        if len(entries) == 1 and entries[0].is_dir():
            folder = entries[0]
        else:
            return folder


def install_folder(source: Path, loader_dir: str | Path, name: str = "",
                   info: dict | None = None, move: bool = False) -> Path:
    if not loader_dir:
        raise ModError("no mod loader folder is set")
    if Path(loader_dir).expanduser().name.lower() != "mods" and not loader_root(loader_dir):
        raise ModError("no d3dx.ini in the mod loader folder. With XXMI, start it once and let it "
                       "install GIMI first.")
    root = ensure_mods_dir(loader_dir)
    source = _mod_root(source)
    target = _free_folder(root, name or source.name)
    if move:
        shutil.move(str(source), str(target))
    else:
        shutil.copytree(source, target)
    if info:
        (target / INFO_FILE).write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")
    return target


def install_archive(archive: Path, loader_dir: str | Path, name: str = "",
                    info: dict | None = None) -> Path:
    staging = paths.CACHE_DIR / "mod-unpack"
    shutil.rmtree(staging, ignore_errors=True)
    try:
        unpack(archive, staging)
        if not any(staging.iterdir()):
            raise ModError(f"{archive.name} is empty")
        inner = _mod_root(staging)
        name = name or (inner.name if inner != staging else archive.stem)
        return install_folder(staging, loader_dir, name, info, move=True)
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def install_online(mod: OnlineMod, file: ModFile, loader_dir: str | Path, tick=None) -> Path:
    suffix = Path(file.name).suffix.lower()
    if suffix not in ARCHIVE_SUFFIXES:
        raise ModError(f"{file.name} is not a .zip, .7z or .rar archive")
    dest = paths.CACHE_DIR / "mods" / f"{mod.id}{suffix}"
    archives.fetch(file.url, dest, tick)
    info = {"id": mod.id, "name": mod.name, "submitter": {"name": mod.author}, "url": mod.url,
            "images": [mod.image] if mod.image else [], "file": file.name}
    try:
        return install_archive(dest, loader_dir, mod.name, info)
    finally:
        dest.unlink(missing_ok=True)
