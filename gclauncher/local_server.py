"""Run a Grasscutter server on this PC, next to the game.

For players without a server of their own: the launcher downloads the latest server release of
propanisen/Grasscutter (checksum-verified) and the resource pack, starts the jar with Java and
stops it again. The server still needs Java 21 and a MongoDB on localhost:27017; the launcher
only checks for them and says what is missing.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import socket
import subprocess
import time
import zipfile
from pathlib import Path

from . import paths, updater

SERVER_REPO = "propanisen/Grasscutter"
RESOURCE_REPO = "https://github.com/propanisen/Grasscutter-Resource.git"
SETUP_GUIDE = f"https://github.com/{SERVER_REPO}/blob/main/docs/setup.md"
DEFAULT_DIR = paths.DATA_DIR / "server"
LOG = paths.STATE_DIR / "local-server.log"  # console output; the server's own log is logs/latest.log
JAVA_OPTS = ["-Xms2g", "-Xmx6g"]  # the same as the release's start.sh
MONGO = ("127.0.0.1", 27017)
DISPATCH_PORT = 8088


class LocalServerError(RuntimeError):
    pass


# -- checks ------------------------------------------------------------------------------------

def find_jar(folder: Path | None) -> Path | None:
    if not folder or not folder.is_dir():
        return None
    jars = sorted(folder.glob("grasscutter*.jar"))
    return jars[-1] if jars else None


def java_major(java: str) -> int | None:
    """The Java major version, or None if `java` does not run."""
    try:
        out = subprocess.run([java, "-version"], capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.SubprocessError):
        return None
    m = re.search(r'version "(\d+)(?:\.(\d+))?', out.stderr + out.stdout)
    if not m:
        return None
    major = int(m.group(1))
    return int(m.group(2)) if major == 1 and m.group(2) else major  # "1.8" -> 8


def port_open(host: str, port: int, timeout: float = 0.5) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def log_file(folder: Path | None) -> Path:
    """The server's own log if it has written one, else the launcher's console capture."""
    own = folder / "logs" / "latest.log" if folder else None
    return own if own and own.is_file() else LOG


def has_resources(folder: Path | None) -> bool:
    res = folder / "resources" if folder else None
    return bool(res and res.is_dir() and any(res.iterdir()))


def problems(folder: Path | None, java: str) -> list[str]:
    """What still keeps the server from starting, in the order to fix it."""
    out = []
    if not find_jar(folder):
        out.append("no server yet: press “Download server”")
    elif not has_resources(folder):
        out.append("no resource pack yet: press “Download resources”")
    major = java_major(java)
    if major is None:
        out.append(f"Java not found (“{java}”): install Java 21")
    elif major < 21:
        out.append(f"Java {major} found, the server needs Java 21 or newer")
    if not port_open(*MONGO):
        out.append("MongoDB does not answer on localhost:27017: install and start it")
    return out


# -- downloads -----------------------------------------------------------------------------------

def latest_release() -> dict:
    return json.loads(updater._get(f"https://api.github.com/repos/{SERVER_REPO}/releases/latest"))


def download_server(folder: Path, progress=None) -> str:
    """Download the latest server zip, check its SHA-256 and unpack it into `folder`.

    Files the server writes itself (config.json, resources/, logs) are not in the zip and stay.
    Returns the release tag.
    """
    say = progress or (lambda _m: None)
    rel = latest_release()
    assets = {a["name"]: a["browser_download_url"] for a in rel.get("assets", [])}
    zip_name = next((n for n in assets if n.startswith("grasscutter-") and n.endswith(".zip")), None)
    if not zip_name or "SHA256SUMS" not in assets:
        raise LocalServerError(f"release {rel.get('tag_name')} has no server zip with checksums")
    sums = updater._get(assets["SHA256SUMS"]).decode()
    want = next((line.split()[0] for line in sums.splitlines()
                 if line.strip().endswith(zip_name)), None)
    if not want:
        raise LocalServerError(f"{zip_name} is not listed in SHA256SUMS")

    say(f"Downloading {zip_name}…")
    paths.CACHE_DIR.mkdir(parents=True, exist_ok=True)
    tmp = paths.CACHE_DIR / zip_name
    with updater.urllib.request.urlopen(
            updater.urllib.request.Request(assets[zip_name], headers=updater.UA), timeout=60) as r, \
            tmp.open("wb") as f:
        shutil.copyfileobj(r, f, 1 << 20)
    h = hashlib.sha256()
    with tmp.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    if h.hexdigest() != want:
        tmp.unlink(missing_ok=True)
        raise LocalServerError(f"checksum mismatch for {zip_name}")

    say("Unpacking the server…")
    folder.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(tmp) as z:
        for info in z.infolist():
            # Strip the zip's top folder (grasscutter-7.2.0-N/).
            rel_path = Path(*Path(info.filename).parts[1:])
            if not rel_path.parts or ".." in rel_path.parts:
                continue
            target = folder / rel_path
            if info.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with z.open(info) as src, target.open("wb") as dst:
                shutil.copyfileobj(src, dst)
            if rel_path.suffix == ".sh":
                target.chmod(0o755)
    tmp.unlink(missing_ok=True)
    return rel.get("tag_name", "")


def download_resources(folder: Path, progress=None) -> None:
    """Clone the resource pack into folder/resources, or update an existing clone."""
    say = progress or (lambda _m: None)
    git = shutil.which("git")
    if not git:
        raise LocalServerError("git is not installed; it is needed to download the resource pack")
    res = folder / "resources"
    if (res / ".git").is_dir():
        say("Updating the resource pack…")
        cmd = [git, "-C", str(res), "pull", "--ff-only"]
    elif res.exists() and any(res.iterdir()):
        raise LocalServerError(f"{res} already exists and is not a git clone; leaving it alone")
    else:
        say("Downloading the resource pack (about 500 MB, 3 GB on disk)…")
        folder.mkdir(parents=True, exist_ok=True)
        cmd = [git, "clone", "--depth", "1", RESOURCE_REPO, str(res)]
    out = subprocess.run(cmd, capture_output=True, text=True)
    if out.returncode != 0:
        raise LocalServerError((out.stderr or out.stdout).strip().splitlines()[-1]
                               if (out.stderr or out.stdout).strip() else "git failed")


# -- the running server ----------------------------------------------------------------------

class LocalServer:
    """The server process; its console output goes to LOG."""

    def __init__(self):
        self.proc: subprocess.Popen | None = None

    def running(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def crashed(self) -> bool:
        """True if the server ended by itself (not through stop()) with an error."""
        return self.proc is not None and self.proc.poll() not in (None, 0)

    def start(self, folder: Path, java: str) -> None:
        if self.running():
            return
        jar = find_jar(folder)
        if not jar:
            raise LocalServerError("no server jar in " + str(folder))
        if port_open("127.0.0.1", DISPATCH_PORT):
            raise LocalServerError(f"port {DISPATCH_PORT} is already in use; is a server running?")
        LOG.parent.mkdir(parents=True, exist_ok=True)
        log = LOG.open("ab")
        log.write(f"\n=== {time.strftime('%Y-%m-%d %H:%M:%S')} starting {jar.name} ===\n".encode())
        log.flush()
        try:
            self.proc = subprocess.Popen(
                [java, *JAVA_OPTS, "-jar", jar.name], cwd=folder,
                stdin=subprocess.PIPE, stdout=log, stderr=subprocess.STDOUT,
                start_new_session=True)
        finally:
            log.close()

    def stop(self, timeout: float = 25) -> None:
        """Ask the server to save and stop (console command "stop"), then make sure it ends."""
        proc, self.proc = self.proc, None
        if not proc or proc.poll() is not None:
            return
        try:
            proc.stdin.write(b"stop\n")
            proc.stdin.flush()
        except (OSError, ValueError):
            pass
        try:
            proc.wait(timeout)
        except subprocess.TimeoutExpired:
            proc.terminate()
            try:
                proc.wait(10)
            except subprocess.TimeoutExpired:
                proc.kill()
