"""Check a folder with the Android 7.2 game data (the server's download mirror).

The layout and version numbers are the ones of Grasscutter's tools/android-mirror-7.2.0
(versions.json and README): the resources under client_game_res, the game data and the silence
data under client_design_data. Each part has a list of its files (one JSON object per line with
remoteName and fileSize); a folder is complete when every listed file is there with that size.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

BRANCH = "7.2_live"
RES_DIR = f"client_game_res/{BRANCH}/output_49008628_644b3d946e/client/Android"
RES_LISTS = ("res_versions_external", "res_versions_medium", "res_versions_streaming")
DATA_DIR = f"client_design_data/{BRANCH}/output_49008628_0000000000/client/General/AssetBundles"
SILENCE_DIR = f"client_design_data/{BRANCH}/output_48722240_0000000000/client_silence/General/AssetBundles"
TOP_FOLDERS = ("client_game_res", "client_design_data")

# Parts of the mirror, as named in the launcher (English; translated where shown).
RESOURCES, GAME_DATA, SILENCE_DATA = "resources", "game data", "silence data"


@dataclass
class MirrorCheck:
    folder: Path
    is_mirror: bool = False                       # at least one part's list was found
    parent_hint: Path | None = None               # the user picked a sub-folder; this is the mirror
    missing_parts: list[str] = field(default_factory=list)
    listed: int = 0                               # files named in the lists that were found
    missing: int = 0                              # of these, not there or with another size
    size: int = 0                                 # bytes of all listed files

    @property
    def complete(self) -> bool:
        return self.is_mirror and not self.missing_parts and self.missing == 0


def _res_candidates(name: str) -> list[str]:
    """Folder of a listed resource file below client/Android (rules of mirror_res.py)."""
    if name.endswith(".pck"):
        return ["AudioAssets/" + name]
    if name.endswith(".usm") or name.endswith(".cuepoint"):
        return ["VideoAssets/" + name]
    if name.startswith("blocks/"):
        return ["AssetBundles/" + name]
    return [name, "AssetBundles/" + name]


def _entries(list_file: Path) -> list[dict]:
    out = []
    with list_file.open(encoding="utf-8") as f:
        for line in f:
            if line.strip():
                out.append(json.loads(line))
    return out


def _present(base: Path, rels: list[str], size: int) -> bool:
    for rel in rels:
        try:
            if (base / rel).stat().st_size == size:
                return True
        except OSError:
            continue
    return False


def check(folder: Path) -> MirrorCheck:
    """Look at `folder` and every file its lists name. Reads only file sizes, no contents."""
    result = MirrorCheck(folder)
    if folder.name in TOP_FOLDERS and any((folder.parent / t).is_dir() for t in TOP_FOLDERS):
        result.parent_hint = folder.parent
        return result

    parts = []  # (part name, base folder, list files, how to find a listed file)
    res = folder / RES_DIR
    parts.append((RESOURCES, res, [res / n for n in RES_LISTS], _res_candidates))
    parts.append((GAME_DATA, folder / DATA_DIR, [folder / DATA_DIR / "data_versions"],
                  lambda n: [n]))
    parts.append((SILENCE_DATA, folder / SILENCE_DIR, [folder / SILENCE_DIR / "data_versions"],
                  lambda n: [n]))

    for name, base, lists, where in parts:
        found = [p for p in lists if p.is_file()]
        if not found:
            result.missing_parts.append(name)
            continue
        result.is_mirror = True
        if len(found) < len(lists):
            result.missing_parts.append(name)
        seen = set()
        for list_file in found:
            try:
                entries = _entries(list_file)
            except (OSError, ValueError):
                result.missing_parts.append(name)
                continue
            for e in entries:
                remote, size = e.get("remoteName"), e.get("fileSize")
                if not remote or remote in seen or not isinstance(size, int):
                    continue
                seen.add(remote)
                result.listed += 1
                result.size += size
                if not _present(base, where(remote), size):
                    result.missing += 1
    return result
