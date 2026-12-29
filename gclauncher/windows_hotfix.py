"""Share the official hotfix of the Windows game with the players of a server on this PC.

After a release the official servers hand out extra data on top of the installed game. A game that
only ever connects to a private server never gets it. This copies the data that the official game
downloaded once into the server's download folder ("mirror") and writes the region file that sends
Windows games there. Same result as the server's tools/windows-hotfix-mirror.py. The game folder is
only read.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import struct
from pathlib import Path

from . import paths

DEFAULT_MIRROR = paths.DATA_DIR / "download-mirror"
SUFFIX = "0000000000"
NEEDED = ("res_revision", "data_revision", "silence_revision", "ScriptVersion", "ChannelName",
          "res_versions_persist", "data_versions_persist", "silence_data_versions_persist")


class NoDownload(Exception):
    """The game folder holds no finished hotfix download."""


# XXH64 primes. The client checks the "hash" of every list entry: XXH64 (seed 0) of the file.
_P1, _P2, _P3 = 11400714785074694791, 14029467366897019727, 1609587929392839161
_P4, _P5, _M = 9650029242287828579, 2870177450012600261, (1 << 64) - 1


def _rotl(x, r):
    return ((x << r) | (x >> (64 - r))) & _M


def _round(acc, lane):
    return (_rotl((acc + lane * _P2) & _M, 31) * _P1) & _M


def xxh64(data):
    """XXH64 with seed 0, as the client checks it (the lists are small, so plain Python is enough)."""
    n, p = len(data), 0
    if n >= 32:
        v = [(_P1 + _P2) & _M, _P2, 0, (-_P1) & _M]
        while p + 32 <= n:
            for k in range(4):
                v[k] = _round(v[k], struct.unpack_from("<Q", data, p + 8 * k)[0])
            p += 32
        h = (_rotl(v[0], 1) + _rotl(v[1], 7) + _rotl(v[2], 12) + _rotl(v[3], 18)) & _M
        for x in v:
            h = ((h ^ _round(0, x)) * _P1 + _P4) & _M
    else:
        h = _P5
    h = (h + n) & _M
    while p + 8 <= n:
        h ^= _round(0, struct.unpack_from("<Q", data, p)[0])
        h = (_rotl(h, 27) * _P1 + _P4) & _M
        p += 8
    if p + 4 <= n:
        h ^= (struct.unpack_from("<I", data, p)[0] * _P1) & _M
        h = (_rotl(h, 23) * _P2 + _P3) & _M
        p += 4
    while p < n:
        h ^= (data[p] * _P5) & _M
        h = (_rotl(h, 11) * _P1) & _M
        p += 1
    h ^= h >> 33
    h = (h * _P2) & _M
    h ^= h >> 29
    h = (h * _P3) & _M
    return h ^ (h >> 32)


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8").strip()


def _blocks(list_file: Path) -> list[dict]:
    entries = [json.loads(line) for line in list_file.read_text(encoding="utf-8").splitlines() if line.strip()]
    return [e for e in entries if e["remoteName"].startswith("blocks/")]


def _copy(src: Path, dst: Path) -> None:
    if dst.is_file() and dst.stat().st_size == src.stat().st_size:
        return
    dst.parent.mkdir(parents=True, exist_ok=True)
    part = dst.with_name(dst.name + ".part")
    shutil.copyfile(src, part)
    os.replace(part, dst)


def _copy_list(src: Path, dst: Path) -> None:
    """The lists name the files; a changed list of the same size must not be kept."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dst)


def _copy_blocks(list_file: Path, sources: list[Path], target: Path) -> None:
    for entry in _blocks(list_file):
        src = next((d / entry["remoteName"] for d in sources if (d / entry["remoteName"]).is_file()), None)
        if src:
            _copy(src, target / entry["remoteName"])


def _all_present(list_file: Path, folders: list[Path]) -> bool:
    def there(entry):
        return any((d / entry["remoteName"]).is_file()
                   and (d / entry["remoteName"]).stat().st_size == entry["fileSize"] for d in folders)
    return all(there(e) for e in _blocks(list_file))


def _entry(remote_name: str, path: Path) -> str:
    data = path.read_bytes()
    return json.dumps({"remoteName": remote_name, "md5": hashlib.md5(data).hexdigest(),
                       "hash": "%016x" % xxh64(data), "fileSize": len(data)})


def _persistent(game_dir: Path) -> Path:
    return game_dir / "GenshinImpact_Data" / "Persistent"


def downloaded_version(game_dir: Path | None) -> str:
    """Game version of the hotfix in the game folder, "" when there is no finished download."""
    if not game_dir or any(not (_persistent(game_dir) / n).is_file() for n in NEEDED):
        return ""
    try:
        return _read(_persistent(game_dir) / "ScriptVersion")
    except OSError:
        return ""


def region_file(data_dir: Path, version: str) -> Path:
    return data_dir / "version" / version / f"OSRELWin{version}.json"


def turn_off(data_dir: Path, version: str) -> None:
    file = region_file(data_dir, version)
    if file.is_file():
        os.replace(file, file.with_name(file.name + ".disabled"))


def turn_off_without_mirror(data_dir: Path, version: str, mirror: str) -> None:
    """The game stops with error -9107 when the region file names data nobody hands out."""
    file = region_file(data_dir, version)
    if not mirror and file.is_file() and "{mirror}" in file.read_text(encoding="utf-8", errors="replace"):
        turn_off(data_dir, version)


def share(game_dir: Path, mirror: Path, data_dir: Path) -> Path:
    """Fill `mirror` from the game folder and write the server's region file; returns that file."""
    if not downloaded_version(game_dir):
        raise NoDownload
    p = _persistent(game_dir)
    installed = game_dir / "GenshinImpact_Data" / "StreamingAssets"
    res, data, silence = (int(_read(p / n)) for n in ("res_revision", "data_revision", "silence_revision"))
    version, channel = _read(p / "ScriptVersion"), _read(p / "ChannelName")
    branch = ".".join(version.split(".")[:2]) + "_live"
    res_list, data_list = p / "res_versions_persist", p / "data_versions_persist"
    silence_list = p / "silence_data_versions_persist"
    both = [p / "AssetBundles", installed / "AssetBundles"]
    # The official download can name silence files it never stores (7.3.0: one). The game would stop
    # at it, so take the silence data the installation brings.
    if not _all_present(silence_list, both):
        silence_list = installed / "silence_versions_streaming"
        silence = int(_read(installed / "AssetBundles" / "silence_revision"))

    def folder(kind, revision, *rest):
        return mirror.joinpath(kind, branch, f"output_{revision}_{SUFFIX}", *rest)
    res_dir = folder("client_game_res", res, "client", "StandaloneWindows64")
    data_out = folder("client_design_data", data, "client", "General", "AssetBundles")
    silence_out = folder("client_design_data", silence, "client_silence", "General", "AssetBundles")
    names = ("res_versions_remote", "res_versions_external")
    for name in names:
        _copy_list(res_list, res_dir / name)
    _copy_list(data_list, data_out / "data_versions")
    _copy_list(silence_list, silence_out / "data_versions")
    # Only the downloaded part: every installed game has the rest.
    _copy_blocks(res_list, both[:1], res_dir / "AssetBundles")
    _copy_blocks(data_list, both[:1], data_out)
    _copy_blocks(silence_list, both, silence_out)

    region = {
        "RegionInfo": {
            "ResourceUrl": "{mirror}/client_game_res/" + branch,
            "NextResourceUrl": "{mirror}/client_game_res/" + branch,
            "ResourceUrlBak": branch,
            "ResourceUrlBackup": "",
            "DataUrl": "{mirror}/client_design_data/" + branch,
            "DataUrlBackup": "",
            "NextResVersionConfig": {"Branch": branch, "Md5": "0", "ReleaseTotalSize": "0",
                                     "Relogin": False, "Version": 0},
            "ResVersionConfig": {
                "Branch": branch, "VersionSuffix": SUFFIX, "Version": res,
                "ReleaseTotalSize": "0", "Relogin": False,
                "Md5": "\n".join(_entry(n, res_list) for n in names),
            },
            "GameBiz": "hk4e_global",
            "AreaType": "OVERSEAS",
            "ClientDataVersion": data,
            "ClientDataMd5": _entry("data_versions", data_list),
            "ClientSilenceDataVersion": silence,
            "ClientSilenceDataMd5": _entry("data_versions", silence_list),
            "ClientVersionSuffix": SUFFIX,
            "ClientSilenceVersionSuffix": SUFFIX,
            "UseGateserverDomainName": False,
            "GateserverIp": "127.0.0.1",
            "GateserverPort": 22102,
            "PrivacyPolicyUrl": "",
            "CdkeyUrl": "",
        },
        "Retcode": 0,
    }
    out = data_dir / "version" / version / f"{channel}{version}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(region, indent=4) + "\n", encoding="utf-8")
    return out
