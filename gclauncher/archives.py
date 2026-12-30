"""Download a file with a known SHA-256 and unpack .zip / .tar.gz archives safely.

Long downloads report their progress through a `tick(fraction, detail)` callback: fraction is
0..1 (or None while the size is unknown, e.g. while unpacking) and detail is a short line such
as "63 of 110 MB · 8.4 MB/s · 6 s left".
"""

from __future__ import annotations

import hashlib
import http.client
import shutil
import tarfile
import time
import urllib.request
import zipfile
from pathlib import Path

from . import paths, updater


class ArchiveError(RuntimeError):
    pass


def _mb(n: float) -> str:
    return f"{n / 1e6:.0f}" if n >= 10e6 else f"{n / 1e6:.1f}"


class Meter:
    """Turns byte counts into tick() calls, at most a few per second."""

    def __init__(self, tick=None, total: int = 0):
        self.tick = tick
        self.total = total
        self.done = 0
        self.start = time.monotonic()
        self._last = 0.0

    def add(self, n: int) -> None:
        self.done += n
        now = time.monotonic()
        if not self.tick or (now - self._last < 0.25 and self.done < self.total):
            return
        self._last = now
        speed = self.done / max(now - self.start, 1e-3)
        if self.total:
            left = (self.total - self.done) / speed if speed > 0 else 0
            eta = f" · {left:.0f} s left" if left < 120 else f" · {left / 60:.0f} min left"
            self.tick(min(self.done / self.total, 1.0),
                      f"{_mb(self.done)} of {_mb(self.total)} MB · {speed / 1e6:.1f} MB/s{eta}")
        else:
            self.tick(None, f"{_mb(self.done)} MB · {speed / 1e6:.1f} MB/s")


def fetch(url: str, dest: Path, tick=None, sha256: str = "", retries: int = 5) -> Path:
    """Download url to dest, optionally checking the SHA-256 (or a SHA-512 or MD5, told by its length);
    reports through tick.

    A connection that ends before Content-Length is reached is picked up again where it stopped
    (HTTP Range), up to `retries` times; a download that stays short is an error, never a silently
    cut file."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    algorithm = {128: "sha512", 32: "md5"}.get(len(sha256), "sha256")
    h = hashlib.new(algorithm)
    got, total, meter = 0, 0, None
    try:
        with dest.open("wb") as f:
            for attempt in range(retries + 1):
                headers = dict(updater.UA)
                if got:
                    headers["Range"] = f"bytes={got}-"
                try:
                    with urllib.request.urlopen(urllib.request.Request(url, headers=headers),
                                                timeout=60) as r:
                        if got and r.status != 206:  # the server ignored Range: start over
                            f.seek(0)
                            f.truncate()
                            h, got = hashlib.new(algorithm), 0
                        if not total:
                            total = int(r.headers.get("Content-Length") or 0)
                            meter = Meter(tick, total)
                        while chunk := r.read(1 << 16):
                            h.update(chunk)
                            f.write(chunk)
                            got += len(chunk)
                            meter.add(len(chunk))
                except (OSError, http.client.HTTPException):
                    if attempt == retries:
                        raise
                if not total or got >= total:
                    break
                time.sleep(min(2 * (attempt + 1), 10))
        if total and got < total:
            raise ArchiveError(f"download of {dest.name} stopped at {got} of {total} bytes")
    except BaseException:  # also a cancelled download: tick() raises then
        dest.unlink(missing_ok=True)
        raise
    if sha256 and h.hexdigest().lower() != sha256.lower():
        dest.unlink(missing_ok=True)
        raise ArchiveError(f"checksum mismatch for {dest.name}")
    return dest


def download(url: str, sha256: str, name: str | None = None, tick=None) -> Path:
    """Download into the cache folder and check the checksum; returns the file."""
    return fetch(url, paths.CACHE_DIR / (name or url.rsplit("/", 1)[-1]), tick, sha256)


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


def install(url: str, sha256: str, home: Path, progress=None, label: str = "", tick=None) -> None:
    """Download, unpack next to `home`, then swap it in, so a failed update keeps the old copy."""
    say = progress or (lambda _m: None)
    say(f"Downloading {label}…")
    archive = download(url, sha256, tick=tick)
    say(f"Unpacking {label}…")
    if tick:
        tick(None, "Unpacking…")
    staging = home.with_name(home.name + ".new")
    shutil.rmtree(staging, ignore_errors=True)
    try:
        unpack(archive, staging)
    finally:
        archive.unlink(missing_ok=True)
    shutil.rmtree(home, ignore_errors=True)
    staging.rename(home)
