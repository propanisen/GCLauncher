"""Download a file with a known SHA-256 and unpack .zip / .tar.gz archives safely."""

from __future__ import annotations

import hashlib
import shutil
import tarfile
import urllib.request
import zipfile
from pathlib import Path

from . import paths, updater


class ArchiveError(RuntimeError):
    pass


def download(url: str, sha256: str, name: str | None = None) -> Path:
    """Download into the cache folder and check the checksum; returns the file."""
    paths.CACHE_DIR.mkdir(parents=True, exist_ok=True)
    tmp = paths.CACHE_DIR / (name or url.rsplit("/", 1)[-1])
    h = hashlib.sha256()
    with urllib.request.urlopen(urllib.request.Request(url, headers=updater.UA), timeout=60) as r, \
            tmp.open("wb") as f:
        while chunk := r.read(1 << 20):
            h.update(chunk)
            f.write(chunk)
    if h.hexdigest().lower() != sha256.lower():
        tmp.unlink(missing_ok=True)
        raise ArchiveError(f"checksum mismatch for {tmp.name}")
    return tmp


def unpack(archive: Path, dest: Path) -> None:
    """Unpack a .zip or .tar.gz into dest; paths leaving dest are refused."""
    dest.mkdir(parents=True, exist_ok=True)
    if archive.name.endswith(".zip"):
        with zipfile.ZipFile(archive) as z:
            for member in z.namelist():
                if member.startswith(("/", "\\")) or ".." in Path(member).parts:
                    raise ArchiveError(f"unsafe path in {archive.name}: {member}")
            z.extractall(dest)
    else:
        with tarfile.open(archive) as t:
            t.extractall(dest, filter="data")


def install(url: str, sha256: str, home: Path, progress=None, label: str = "") -> None:
    """Download, unpack next to `home`, then swap it in, so a failed update keeps the old copy."""
    say = progress or (lambda _m: None)
    say(f"Downloading {label}…")
    archive = download(url, sha256)
    say(f"Unpacking {label}…")
    staging = home.with_name(home.name + ".new")
    shutil.rmtree(staging, ignore_errors=True)
    try:
        unpack(archive, staging)
    finally:
        archive.unlink(missing_ok=True)
    shutil.rmtree(home, ignore_errors=True)
    staging.rename(home)
