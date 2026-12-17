"""Run a Grasscutter server on this PC, next to the game.

For players without a server of their own: the launcher downloads the latest server release of
propanisen/Grasscutter (checksum-verified), the resource pack and MongoDB (see mongodb.py),
and Java 21 when the system has none (see java_runtime.py), starts MongoDB and the jar, and
stops both again. Nothing has to be installed by hand.
Works on Linux and Windows.
"""

from __future__ import annotations

import json
import re
import shutil
import socket
import subprocess
import time
import zipfile
from pathlib import Path

from . import archives, java_runtime, mongodb, paths, updater
from .i18n import tr

SERVER_REPO = "propanisen/Grasscutter"
RESOURCE_REPO = "https://github.com/propanisen/Grasscutter-Resource.git"
RESOURCE_ZIP = "https://github.com/propanisen/Grasscutter-Resource/archive/refs/heads/main.zip"
_ZIP_MARK = ".gclauncher-zip"  # resources/ came from the zip, so the launcher may replace it
SETUP_GUIDE = f"https://github.com/{SERVER_REPO}/blob/main/docs/setup.md"
DEFAULT_DIR = paths.DATA_DIR / "server"
INSTANCES = paths.DATA_DIR / "servers"  # further servers on this PC, sharing DEFAULT_DIR's files
LOG = paths.STATE_DIR / "local-server.log"  # console output; the server's own log is logs/latest.log
JAVA_OPTS = ["-Xms2g", "-Xmx6g"]  # the same as the release's start.sh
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
        out = subprocess.run([java, "-version"], capture_output=True, text=True, timeout=15,
                             **mongodb._quiet())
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


def resolve_java(setting: str) -> str:
    """The java to run: the configured one, else a system Java 21+, else the downloaded one."""
    if setting and setting != "java":
        return setting
    if (java_major("java") or 0) >= 21:
        return "java"
    own = java_runtime.java_path()
    return str(own) if own else "java"


def problems(folder: Path | None, java: str) -> list[str]:
    """What still keeps the server from starting, in the order to fix it."""
    java = resolve_java(java)
    out = []
    if not find_jar(folder):
        out.append(tr("no server yet: press “{button}”").format(button=tr("Download server")))
    elif not has_resources(folder):
        out.append(tr("no resource pack yet: press “{button}”").format(button=tr("Download resources")))
    major = java_major(java)
    if major is None:
        out.append(tr("no Java 21 yet: press “{button}”").format(button=tr("Download Java")))
    elif major < 21:
        out.append(tr("Java {major} found, the server needs 21 or newer: press “{button}”")
                   .format(major=major, button=tr("Download Java")))
    if not mongodb.answers() and not mongodb.mongod_path():
        out.append(tr("no MongoDB yet: press “{button}”").format(button=tr("Download MongoDB")))
    return out


# -- downloads -----------------------------------------------------------------------------------

def latest_release() -> dict:
    return updater.github_api(f"repos/{SERVER_REPO}/releases/latest")


def download_server(folder: Path, progress=None, tick=None) -> str:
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
    try:
        tmp = archives.download(assets[zip_name], want, zip_name, tick)
    except archives.ArchiveError as e:
        raise LocalServerError(str(e)) from e

    say("Unpacking the server…")
    if tick:
        tick(None, "Unpacking…")
    _unzip_stripped(tmp, folder)  # the zip's top folder is grasscutter-<version>-N/
    for script in folder.glob("*.sh"):
        script.chmod(0o755)
    tmp.unlink(missing_ok=True)
    return rel.get("tag_name", "")


def download_resources(folder: Path, progress=None, tick=None) -> None:
    """Get the resource pack into folder/resources: with git when installed (updates are small),
    else as a zip from GitHub (Windows usually has no git)."""
    say = progress or (lambda _m: None)
    res = folder / "resources"
    git = shutil.which("git")
    if (res / ".git").is_dir() and git:
        say("Updating the resource pack…")
        _run_git([git, "-C", str(res), "pull", "--ff-only", "--progress"], tick)
        return
    if res.exists() and any(res.iterdir()) and not (res / _ZIP_MARK).exists():
        raise LocalServerError(f"{res} already has files the launcher did not put there; "
                               "leaving it alone")
    folder.mkdir(parents=True, exist_ok=True)
    if git:
        say("Downloading the resource pack (about 500 MB, 3 GB on disk)…")
        shutil.rmtree(res, ignore_errors=True)
        _run_git([git, "clone", "--depth", "1", "--progress", RESOURCE_REPO, str(res)], tick)
        return
    say("Downloading the resource pack (about 500 MB, 3 GB on disk)…")
    paths.CACHE_DIR.mkdir(parents=True, exist_ok=True)
    tmp = paths.CACHE_DIR / "Grasscutter-Resource.zip"
    archives.fetch(RESOURCE_ZIP, tmp, tick)
    say("Unpacking the resource pack…")
    if tick:
        tick(None, "Unpacking…")
    staging = folder / "resources.new"
    shutil.rmtree(staging, ignore_errors=True)
    _unzip_stripped(tmp, staging)
    (staging / _ZIP_MARK).touch()
    tmp.unlink(missing_ok=True)
    shutil.rmtree(res, ignore_errors=True)
    staging.rename(res)


# git's --progress lines, e.g. "Receiving objects:  45% (123/456), 120.50 MiB | 8.00 MiB/s"
_GIT_STAGES = {"Receiving objects": (0.0, 0.85, "Downloading"), "Resolving deltas": (0.85, 0.05, "Resolving"),
               "Updating files": (0.9, 0.1, "Writing files")}
_GIT_LINE = re.compile(r"(Receiving objects|Resolving deltas|Updating files):\s+(\d+)%[^,]*(?:,\s*(.*))?")


def git_progress(line: str) -> tuple[float, str] | None:
    """(overall fraction, detail) for one git progress line, or None."""
    m = _GIT_LINE.search(line)
    if not m:
        return None
    start, span, label = _GIT_STAGES[m.group(1)]
    pct = int(m.group(2))
    extra = (m.group(3) or "").replace("done.", "").replace("|", "·").strip(" ,")
    return start + span * pct / 100, f"{label} {pct}%" + (f" · {extra}" if extra else "")


def _run_git(cmd: list[str], tick=None) -> None:
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                            **mongodb._quiet())
    tail, buf, last = [], b"", 0.0
    while chunk := proc.stderr.read(256):
        buf += chunk
        *lines, buf = re.split(rb"[\r\n]", buf)
        for raw in lines:
            line = raw.decode(errors="replace").strip()
            if not line:
                continue
            tail = (tail + [line])[-5:]
            step = git_progress(line)
            now = time.monotonic()
            if step and tick and now - last > 0.25:
                last = now
                tick(*step)
    if proc.wait() != 0:
        text = [t for t in tail if not git_progress(t)] or tail
        raise LocalServerError(text[-1] if text else "git failed")


def _unzip_stripped(archive: Path, dest: Path) -> None:
    """Unpack a zip without its single top folder."""
    dest.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive) as z:
        for info in z.infolist():
            rel_path = Path(*Path(info.filename).parts[1:])
            if not rel_path.parts or ".." in rel_path.parts or rel_path.is_absolute():
                continue
            target = dest / rel_path
            if info.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with z.open(info) as src, target.open("wb") as dst:
                shutil.copyfileobj(src, dst)


# -- settings in the server's config.json ------------------------------------------------------

_ADDRESS_MARK = ".gclauncher-address"  # the LAN address the launcher wrote, to update it later


def lan_ip() -> str:
    """This PC's address in the local network ("" if there is none). Sends nothing."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))  # a documentation address; UDP connect only picks a route
            ip = s.getsockname()[0]
        return "" if ip.startswith("127.") else ip
    except OSError:
        return ""


def apply_android(folder: Path, mirror: str) -> str:
    """Point the server's Android download mirror at `mirror` ("" turns it off).

    Phones reach the server over the network, so with a mirror the server also announces this
    PC's LAN address instead of 127.0.0.1. Only addresses that are still 127.0.0.1 or that the
    launcher wrote before are changed. Before the first start there is no config.json yet; then
    only these keys are written and the server fills in the rest. Returns the address used.
    """
    cfg_file = folder / "config.json"
    if not mirror and not cfg_file.is_file():
        return ""
    try:
        data = json.loads(cfg_file.read_text(encoding="utf-8")) if cfg_file.is_file() else {}
    except (OSError, ValueError) as e:
        raise LocalServerError(f"cannot read {cfg_file}: {e}") from e
    srv = data.setdefault("server", {})
    http, game = srv.setdefault("http", {}), srv.setdefault("game", {})
    changed = http.get("mirrorPath", "") != mirror
    http["mirrorPath"] = mirror
    ip = ""
    if mirror:
        ip = lan_ip()
        mark = folder / _ADDRESS_MARK
        ours = mark.read_text().strip() if mark.is_file() else ""
        for part in (http, game):
            if ip and part.get("accessAddress", "127.0.0.1") in ("127.0.0.1", "localhost", ours) \
                    and part.get("accessAddress") != ip:
                part["accessAddress"] = ip
                changed = True
        if ip:
            mark.write_text(ip)
    if changed:
        folder.mkdir(parents=True, exist_ok=True)
        cfg_file.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return ip


# -- several servers on this PC ------------------------------------------------------------------
# The first local server lives in the base folder (local_server_dir) with the jar, data/,
# resources/ and cache/. Every further one is a small folder of its own: its config.json points
# at the base folder's data, resources and cache, and it keeps its accounts and world in a
# database of its own. Nothing is downloaded twice; only one of them runs at a time (port 8088).

def instance_folder(base: Path, key: str) -> Path:
    return base if key in ("", "main") else INSTANCES / key


def database_name(key: str) -> str:
    return "grasscutter" if key in ("", "main") else f"grasscutter_{key}"


def _slug(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:24] or "server"
    slug, n = s, 2
    while (INSTANCES / slug).exists() or slug == "main":
        slug, n = f"{s}-{n}", n + 1
    return slug


def create_instance(base: Path, name: str) -> str:
    """Make the folder of a further local server; returns its key."""
    key = _slug(name)
    folder = INSTANCES / key
    folder.mkdir(parents=True)
    base_cfg = base / "config.json"
    if base_cfg.is_file():  # start from the base server's settings (it has the right "version")
        shutil.copyfile(base_cfg, folder / "config.json")
    apply_instance(folder, base, key)
    # The GM Handbook (40 MB) is the same for all; share it where the system allows a link.
    handbook = base / "GM Handbook"
    if handbook.is_dir():
        try:
            (folder / "GM Handbook").symlink_to(handbook, target_is_directory=True)
        except OSError:
            pass  # e.g. Windows without the right to make links: the server writes its own
    return key


def apply_instance(folder: Path, base: Path, key: str) -> None:
    """Point a further server's config.json at the shared files and its own database."""
    if folder == base:
        return
    cfg_file = folder / "config.json"
    try:
        data = json.loads(cfg_file.read_text(encoding="utf-8")) if cfg_file.is_file() else {}
    except (OSError, ValueError) as e:
        raise LocalServerError(f"cannot read {cfg_file}: {e}") from e
    fs = data.setdefault("folderStructure", {})
    for name in ("resources", "data", "cache"):
        fs[name] = (base / name).as_posix() + "/"
    db = data.setdefault("databaseInfo", {})
    for part in ("server", "game"):
        db.setdefault(part, {})["collection"] = database_name(key)
    cfg_file.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def remove_instance(key: str) -> None:
    """Delete a further server's folder (its database stays in MongoDB)."""
    if key in ("", "main"):
        return
    shutil.rmtree(INSTANCES / key, ignore_errors=True)


# -- the running server ----------------------------------------------------------------------

# Start-up phases, read from the console output. The markers are lines Grasscutter itself logs
# while starting ("Loading resources...", "Finished loading resources.", "Dispatch server
# started", "Done! For help").
BOOTING, LOADING, LAUNCHING, READY = "booting", "loading", "launching", "ready"


def startup_phase() -> str:
    """How far the last start of the local server got, from the tail of LOG."""
    try:
        with LOG.open("rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - 65536))
            tail = f.read().decode("utf-8", "replace")
    except OSError:
        return BOOTING
    tail = tail.rsplit("\n=== ", 1)[-1]  # only the output of the newest start
    if "Done! For help" in tail or "Dispatch server started" in tail:
        return READY
    if "Finished loading resources" in tail:
        return LAUNCHING
    if "Loading resources" in tail:
        return LOADING
    return BOOTING


class LocalServer:
    """The server process; its console output goes to LOG."""

    def __init__(self):
        self.proc: subprocess.Popen | None = None
        self.mongo = mongodb.Mongo()
        self.key = ""  # which local server runs ("main" or an instance key)

    def running(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def crashed(self) -> bool:
        """True if the server ended by itself (not through stop()) with an error."""
        return self.proc is not None and self.proc.poll() not in (None, 0)

    def start(self, base: Path, java: str, mirror: str | None = None, key: str = "main") -> None:
        """Start MongoDB and local server `key` (the files are in `base`); `mirror` (if given) is
        applied first, see apply_android."""
        if self.running():
            return
        java = resolve_java(java)
        jar = find_jar(base)
        if not jar:
            raise LocalServerError("no server jar in " + str(base))
        folder = instance_folder(base, key)
        if not folder.is_dir():
            raise LocalServerError(f"the folder of this server is missing: {folder}")
        apply_instance(folder, base, key)
        if port_open("127.0.0.1", DISPATCH_PORT):
            raise LocalServerError(f"port {DISPATCH_PORT} is already in use; is a server running?")
        if mirror is not None:
            apply_android(folder, mirror)
        try:
            self.mongo.start()  # no-op when another MongoDB already answers
        except mongodb.MongoError as e:
            raise LocalServerError(str(e)) from e
        LOG.parent.mkdir(parents=True, exist_ok=True)
        log = LOG.open("ab")
        log.write(f"\n=== {time.strftime('%Y-%m-%d %H:%M:%S')} starting {jar.name} ===\n".encode())
        log.flush()
        try:
            self.proc = subprocess.Popen(
                [java, *JAVA_OPTS, "-jar", str(jar.resolve())], cwd=folder,
                stdin=subprocess.PIPE, stdout=log, stderr=subprocess.STDOUT,
                **mongodb._own_group())
        except OSError as e:
            self.mongo.stop()
            raise LocalServerError(f"could not start Java: {e}") from e
        finally:
            log.close()
        self.key = key

    def stop(self, timeout: float = 25) -> None:
        """Ask the server to save and stop (console command "stop"), then make sure it ends."""
        proc, self.proc = self.proc, None
        if not proc or proc.poll() is not None:
            self.mongo.stop()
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
        self.mongo.stop()  # after the server, so it can save first
