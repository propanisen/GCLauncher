"""Client patch handling.

The patch (``ext.dll`` from hk4e-patch-universal) is loaded by the game in place
of its own ``<Exe>_Data/Plugins/Astrolabe.dll``. The launcher only swaps it in for the duration of a
session and restores the original afterwards, so the game folder stays untouched
between sessions.

Release binaries are downloaded from GitHub and verified against the
``SHA256SUMS`` file published with the same release.
"""

from __future__ import annotations

import hashlib
import os
import json
import re
import time
import shutil
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from . import PATCH_REPO, __version__, paths

TARGET_DLL = "Astrolabe.dll"
BACKUP_SUFFIX = ".gclauncher-original"
SERVER_FILE = "hk4e-patch-server.txt"
GAME_EXES = ("GenshinImpact.exe", "YuanShen.exe")
UA = {"User-Agent": f"GCLauncher/{__version__}"}


class PatchError(RuntimeError):
    pass


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for blk in iter(lambda: f.read(1 << 20), b""):
            h.update(blk)
    return h.hexdigest()


def find_game_exe(game_dir: Path | None) -> Path | None:
    if not game_dir:
        return None
    return next((game_dir / e for e in GAME_EXES if (game_dir / e).is_file()), None)


_SKIP_DIRS = {"proc", "sys", "dev", "node_modules", "__pycache__", "windows", "$recycle.bin",
              "system volume information", "programdata", "appdata", "streaming_assets",
              "genshinimpact_data", "yuanshen_data"}


def _search_roots() -> list[Path]:
    home = Path.home()
    if os.name == "nt":
        drives = [Path(f"{d}:/") for d in "CDEFGHIJ" if Path(f"{d}:/").exists()]
        return drives
    roots = [home, Path("/var/mnt"), Path("/mnt"), Path("/media"), Path("/run/media"),
             home / ".local/share/Steam/steamapps/compatdata"]
    return [r for r in roots if r.is_dir()]


_NETWORK_FS = {"cifs", "smb3", "smbfs", "nfs", "nfs4", "sshfs", "fuse.sshfs", "davfs", "fuse.rclone"}


def _network_mounts() -> list[str]:
    """Mount points of network shares; searching them is slow and not wanted."""
    try:
        lines = Path("/proc/mounts").read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    out = []
    for line in lines:
        parts = line.split()
        if len(parts) > 2 and parts[2] in _NETWORK_FS:
            out.append(parts[1].replace("\\040", " "))
    return out


def search_game_dirs(roots: list[Path] | None = None, max_depth: int = 8, limit: int = 8,
                     seconds: float = 15.0) -> list[Path]:
    """Folders with GenshinImpact.exe / YuanShen.exe, found breadth-first in the usual places
    (home, mounted drives, Wine prefixes; all drives on Windows). Network shares and hidden
    folders are skipped, except the Wine/Steam ones where games usually live."""
    deadline = time.monotonic() + seconds
    wanted = {e.lower() for e in GAME_EXES}
    skip = {os.path.realpath(m) for m in _network_mounts()}
    found: list[Path] = []
    seen: set[str] = set()
    level, visited = [], set()
    for r in roots or _search_roots():
        real = os.path.realpath(r)
        if real not in skip and real not in visited:  # /mnt may be a link to /var/mnt
            visited.add(real)
            level.append(r)
    for _depth in range(max_depth + 1):
        nxt: list[Path] = []
        for d in level:
            if len(found) >= limit or time.monotonic() > deadline:
                return found
            try:
                entries = list(os.scandir(d))
            except OSError:
                continue
            if any(e.name.lower() in wanted and e.is_file() for e in entries):
                key = os.path.realpath(d)
                if key not in seen:
                    seen.add(key)
                    found.append(d)
                continue
            for e in entries:
                name = e.name.lower()
                if (not e.is_dir(follow_symlinks=False) or name in _SKIP_DIRS
                        or os.path.realpath(e.path) in skip):
                    continue
                if name.startswith(".") and name not in (".wine", ".local", ".steam", ".var"):
                    continue
                nxt.append(Path(e.path))
        level = nxt
    return found


def game_version(game_dir: Path | None) -> str | None:
    """Read the client version (e.g. '7.2.0') from the game's globalgamemanagers."""
    exe = find_game_exe(game_dir)
    if not exe:
        return None
    ggm = exe.parent / f"{exe.stem}_Data" / "globalgamemanagers"
    try:
        m = re.search(rb"(\d+\.\d+\.\d+)_\d+_\d+", ggm.read_bytes())
    except OSError:
        return None
    return m.group(1).decode() if m else None


# ---------------------------------------------------------------------------
# Obtaining a verified patch DLL
# ---------------------------------------------------------------------------

@dataclass
class PatchInfo:
    path: Path
    sha256: str
    tag: str = ""          # release tag, empty for custom files
    url: str = ""          # release page
    source: str = "release"

    def short(self) -> str:
        label = self.tag or "custom file"
        return f"{label} · sha256 {self.sha256[:12]}…"


def _get(url: str, timeout: float = 30) -> bytes:
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


# Game versions that need an older patch release. The patterns of a release only match the game
# versions it was made for; versions not listed here get the latest release.
PATCH_TAGS = {"7.2.0": "v0.3.0"}


def release_tag_for(game_ver: str | None) -> str | None:
    """The patch release this game version needs, or None for the latest one."""
    return PATCH_TAGS.get(game_ver or "")


def cached_release(game_ver: str | None = None) -> PatchInfo | None:
    """Newest verified release already in the cache that fits the game version (works offline)."""
    pinned = release_tag_for(game_ver)
    best = None
    for meta in paths.PATCH_CACHE.glob("*/release.json"):
        info = json.loads(meta.read_text())
        if pinned and info.get("tag") != pinned:
            continue
        if not pinned and info.get("tag") in PATCH_TAGS.values():
            continue
        dll = meta.parent / "ext.dll"
        if dll.is_file() and sha256(dll) == info["sha256"]:
            cand = PatchInfo(dll, info["sha256"], info["tag"], info.get("url", ""))
            if best is None or meta.stat().st_mtime > best[0]:
                best = (meta.stat().st_mtime, cand)
    return best[1] if best else None


def fetch_latest_release(game_ver: str | None = None) -> PatchInfo:
    """Download the release DLL for the game version (the latest one unless PATCH_TAGS names
    another) and verify it against SHA256SUMS."""
    from . import updater
    pinned = release_tag_for(game_ver)
    endpoint = f"releases/tags/{pinned}" if pinned else "releases/latest"
    try:
        rel = updater.github_api(f"repos/{PATCH_REPO}/{endpoint}")
    except Exception as e:  # noqa: BLE001
        raise PatchError(f"cannot query releases of {PATCH_REPO}: {e}") from e
    assets = {a["name"]: a["browser_download_url"] for a in rel.get("assets", [])}
    if "ext.dll" not in assets or "SHA256SUMS" not in assets:
        raise PatchError(f"release {rel.get('tag_name')} has no ext.dll/SHA256SUMS")

    tag = rel["tag_name"]
    target = paths.PATCH_CACHE / tag
    target.mkdir(parents=True, exist_ok=True)
    dll = target / "ext.dll"
    meta = target / "release.json"
    if meta.is_file() and dll.is_file():
        info = json.loads(meta.read_text())
        if sha256(dll) == info["sha256"]:
            return PatchInfo(dll, info["sha256"], tag, info.get("url", ""))

    sums = _get(assets["SHA256SUMS"]).decode()
    expected = next((ln.split()[0] for ln in sums.splitlines() if ln.strip().endswith("ext.dll")), None)
    if not expected:
        raise PatchError("SHA256SUMS does not list ext.dll")
    data = _get(assets["ext.dll"], timeout=120)
    actual = hashlib.sha256(data).hexdigest()
    if actual != expected:
        raise PatchError(f"checksum mismatch: expected {expected[:12]}…, got {actual[:12]}…")
    tmp = dll.with_suffix(".part")
    tmp.write_bytes(data)
    tmp.replace(dll)
    meta.write_text(json.dumps({"tag": tag, "sha256": actual, "url": rel.get("html_url", "")}))
    return PatchInfo(dll, actual, tag, rel.get("html_url", ""))


def custom_patch(path: Path) -> PatchInfo:
    if not path.is_file():
        raise PatchError(f"patch file not found: {path}")
    return PatchInfo(path, sha256(path), source="file")


# ---------------------------------------------------------------------------
# Applying / restoring
# ---------------------------------------------------------------------------

def target_dll(game_dir: Path) -> Path:
    """The game loads Astrolabe.dll from <Exe>_Data/Plugins (e.g. GenshinImpact_Data/Plugins)."""
    exe = find_game_exe(game_dir)
    data = game_dir / f"{exe.stem}_Data" if exe else game_dir / "GenshinImpact_Data"
    return data / "Plugins" / TARGET_DLL


def backup_path(game_dir: Path) -> Path:
    t = target_dll(game_dir)
    return t.with_name(t.name + BACKUP_SUFFIX)


def is_applied(game_dir: Path) -> bool:
    return backup_path(game_dir).is_file()


def apply(game_dir: Path, patch: PatchInfo, server_address: str) -> None:
    """Swap the patch in. Idempotent if a previous session crashed."""
    target = target_dll(game_dir)
    backup = backup_path(game_dir)
    if not target.is_file() and not backup.is_file():
        raise PatchError(f"{target.relative_to(game_dir)} not found - is this the game folder?")
    if not backup.is_file():
        if sha256(target) == patch.sha256:
            raise PatchError(f"{TARGET_DLL} is already the patch, but no original backup exists. "
                             "Verify/repair the game files to get the original back.")
        shutil.copy2(target, backup)
    shutil.copyfile(patch.path, target)
    (game_dir / SERVER_FILE).write_text(server_address + "\n", encoding="utf-8")


def restore(game_dir: Path) -> bool:
    """Put the original DLL back. Returns True if something was restored."""
    backup = backup_path(game_dir)
    server_file = game_dir / SERVER_FILE
    if server_file.exists():
        server_file.unlink()
    if not backup.is_file():
        return False
    backup.replace(target_dll(game_dir))
    return True
