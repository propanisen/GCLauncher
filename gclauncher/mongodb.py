"""A private MongoDB for the local server, on Linux and Windows.

The launcher downloads MongoDB Community Server straight from MongoDB (their machine-readable
download index, SHA-256 checked) into its data folder and runs `mongod` only while the local
server runs. Nothing is installed system-wide and no admin rights are needed. mongod listens on
127.0.0.1 only. If a MongoDB already answers on the port, that one is used instead.

The 8.0 series is used: it is what Grasscutter runs with on a real server.
"""

from __future__ import annotations

import json
import os
import platform
import signal
import subprocess
import time
from pathlib import Path

from . import archives, paths, updater

INDEX = "https://downloads.mongodb.org/full.json"
SERIES = "8.0."
HOME = paths.DATA_DIR / "mongodb"        # unpacked binaries
DATA = paths.DATA_DIR / "mongodb-data"   # the database; kept across updates
LOG = paths.STATE_DIR / "mongodb.log"
HOST, PORT = "127.0.0.1", 27017
WINDOWS = os.name == "nt"


class MongoError(RuntimeError):
    pass


# -- which build ---------------------------------------------------------------------------------

def _os_release() -> dict[str, str]:
    out = {}
    try:
        for line in Path("/etc/os-release").read_text(encoding="utf-8").splitlines():
            k, _, v = line.partition("=")
            out[k] = v.strip().strip('"')
    except OSError:
        pass
    return out


def target() -> str:
    """The download target in MongoDB's index for this system."""
    if WINDOWS:
        return "windows"
    rel = _os_release()
    ids = (rel.get("ID", "") + " " + rel.get("ID_LIKE", "")).lower().split()
    version = rel.get("VERSION_ID", "")
    if "ubuntu" in ids or "linuxmint" in ids or "pop" in ids:
        # Derivatives carry the Ubuntu base in UBUNTU_CODENAME; the version decides the build.
        base = rel.get("UBUNTU_CODENAME", "")
        if base in ("focal",) or version.startswith("20."):
            return "ubuntu2004"
        if base in ("jammy",) or version.startswith("22."):
            return "ubuntu2204"
        return "ubuntu2404"
    if "debian" in ids:
        return "debian12"
    if "suse" in ids or "opensuse" in ids:
        return "suse15"
    # Fedora, Bazzite, RHEL clones and everything else with a current glibc and OpenSSL 3.
    return "rhel93"


def find_release(index: dict, want_target: str) -> tuple[str, str, str]:
    """(version, url, sha256) of the newest 8.0 community build for the target."""
    def key(v):
        return tuple(int(x) for x in v["version"].split(".") if x.isdigit())
    versions = sorted((v for v in index.get("versions", [])
                       if v.get("version", "").startswith(SERIES) and v.get("production_release")),
                      key=key, reverse=True)
    for v in versions:
        for dl in v.get("downloads", []):
            if (dl.get("arch") == "x86_64" and dl.get("target") == want_target
                    and dl.get("edition") in ("targeted", "base")):
                a = dl.get("archive", {})
                if a.get("url") and a.get("sha256"):
                    return v["version"], a["url"], a["sha256"]
    raise MongoError(f"MongoDB has no {SERIES}x build for {want_target}")


# -- install -------------------------------------------------------------------------------------

def mongod_path() -> Path | None:
    exe = "mongod.exe" if WINDOWS else "mongod"
    found = sorted(HOME.glob(f"*/bin/{exe}"))
    return found[-1] if found else None


def installed_version() -> str | None:
    exe = mongod_path()
    return exe.parent.parent.name.rsplit("-", 1)[-1] if exe else None


def newer_version() -> str:
    """A newer 8.0 release than the downloaded one, or "". Never raises."""
    have = installed_version()
    if not have:
        return ""
    seen = paths.CACHE_DIR / "mongodb-newest.txt"  # the index is several MB: ask once a day
    try:
        if seen.is_file() and 0 <= time.time() - seen.stat().st_mtime < 86400:
            version = seen.read_text(encoding="ascii").strip()
        else:
            version = find_release(json.loads(updater._get(INDEX, timeout=30)), target())[0]
            seen.parent.mkdir(parents=True, exist_ok=True)
            seen.write_text(version, encoding="ascii")
    except Exception:  # noqa: BLE001 - offline: nothing to offer
        return ""
    return version if updater._ver_tuple(version) > updater._ver_tuple(have) else ""


def download(progress=None, tick=None) -> str:
    """Download and unpack MongoDB into HOME; returns the version. Old versions are removed."""
    say = progress or (lambda _m: None)
    if platform.machine().lower() not in ("x86_64", "amd64"):
        raise MongoError(f"no MongoDB download for {platform.machine()}; install MongoDB yourself")
    index = json.loads(updater._get(INDEX, timeout=60))
    version, url, want = find_release(index, target())
    if installed_version() == version:
        return version
    archives.install(url, want, HOME, say, f"MongoDB {version}", tick)
    exe = mongod_path()
    if not exe:
        raise MongoError("the MongoDB download contains no mongod")
    if not WINDOWS:
        exe.chmod(0o755)
    check = subprocess.run([str(exe), "--version"], capture_output=True, text=True,
                           **_quiet())
    if check.returncode != 0:
        out = (check.stderr or check.stdout).strip()
        raise MongoError("mongod does not run on this system: "
                         + (out.splitlines()[-1] if out else f"exit code {check.returncode}"))
    return version


# -- run -----------------------------------------------------------------------------------------

def _quiet() -> dict:
    """Popen options: no console window on Windows."""
    return {"creationflags": subprocess.CREATE_NO_WINDOW} if WINDOWS else {}


def _own_group() -> dict:
    """Popen options so the child can be stopped on its own, without the launcher."""
    if WINDOWS:
        return {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW}
    return {"start_new_session": True}


def answers(timeout: float = 0.5) -> bool:
    import socket
    try:
        with socket.create_connection((HOST, PORT), timeout=timeout):
            return True
    except OSError:
        return False


class Mongo:
    """mongod started by the launcher (None while another MongoDB is used)."""

    def __init__(self):
        self.proc: subprocess.Popen | None = None

    def running(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def start(self, wait: float = 30) -> None:
        if self.running() or answers():
            return
        exe = mongod_path()
        if not exe:
            raise MongoError("MongoDB is not downloaded yet")
        DATA.mkdir(parents=True, exist_ok=True)
        LOG.parent.mkdir(parents=True, exist_ok=True)
        self.proc = subprocess.Popen(
            [str(exe), "--dbpath", str(DATA), "--bind_ip", HOST, "--port", str(PORT),
             "--logpath", str(LOG), "--logappend",
             # No diagnostic data capture (FTDC): nobody reads it for a private database, and on
             # Windows it needs the performance counters; where they are broken or missing
             # (Wine, some "tuned" Windows installs) mongod crashes a second after starting.
             "--setParameter", "diagnosticDataCollectionEnabled=false"],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            **_own_group())
        end = time.monotonic() + wait
        while time.monotonic() < end:
            if answers():
                return
            if self.proc.poll() is not None:
                raise MongoError(f"mongod ended at once (code {self.proc.returncode}); see {LOG}")
            time.sleep(0.3)
        raise MongoError(f"mongod did not answer within {wait:.0f} s; see {LOG}")

    def stop(self, timeout: float = 30) -> None:
        """Clean shutdown: SIGTERM on Linux, Ctrl+Break on Windows; both make mongod flush."""
        proc, self.proc = self.proc, None
        if not proc or proc.poll() is not None:
            return
        try:
            if WINDOWS:
                os.kill(proc.pid, signal.CTRL_BREAK_EVENT)
            else:
                proc.terminate()
            proc.wait(timeout)
        except (OSError, subprocess.TimeoutExpired):
            proc.kill()
            proc.wait(10)
