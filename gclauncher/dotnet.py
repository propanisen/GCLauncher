"""The .NET 8 desktop runtime for the FPS unlocker that comes with XXMI.

Unpacked into the launcher's data folder from Microsoft's own downloads and only named to the
game's start (DOTNET_ROOT), so nothing is installed in Windows or in the Wine prefix.
"""

from __future__ import annotations

import json
import shutil
import urllib.request
from pathlib import Path

from . import archives, paths, updater

RELEASES = "https://dotnetcli.blob.core.windows.net/dotnet/release-metadata/8.0/releases.json"
HOME = paths.DATA_DIR / "dotnet8"
# Both parts: the desktop runtime's zip does not hold the base runtime.
PARTS = (("runtime", "dotnet-runtime-win-x64.zip", "shared/Microsoft.NETCore.App"),
         ("windowsdesktop", "windowsdesktop-runtime-win-x64.zip", "shared/Microsoft.WindowsDesktop.App"))


def ready(home: Path | None = None) -> bool:
    home = home or HOME
    return (home / "host" / "fxr").is_dir() and all((home / folder).is_dir() for _k, _f, folder in PARTS)


def ensure(progress=None) -> Path:
    """Download the newest .NET 8 once; Microsoft lists a SHA-512 for every file."""
    if ready():
        return HOME
    if progress:
        progress("Downloading .NET 8…")
    with urllib.request.urlopen(urllib.request.Request(RELEASES, headers=updater.UA), timeout=30) as r:
        release = json.load(r)["releases"][0]
    staging = HOME.with_name(HOME.name + ".new")
    shutil.rmtree(staging, ignore_errors=True)
    try:
        for kind, name, _folder in PARTS:
            entry = next(f for f in release[kind]["files"] if f["name"] == name)
            archive = archives.download(entry["url"], entry["hash"])
            try:
                archives.unpack(archive, staging)
            finally:
                archive.unlink(missing_ok=True)
        if not ready(staging):
            raise archives.ArchiveError("the .NET 8 download is not complete")
        shutil.rmtree(HOME, ignore_errors=True)
        staging.rename(HOME)
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    return HOME


def env() -> dict[str, str]:
    """What tells the unlocker where .NET is; Wine sees Linux paths through its Z: drive."""
    home = str(HOME) if paths.WINDOWS else "Z:" + str(HOME).replace("/", "\\")
    return {"DOTNET_ROOT": home}
