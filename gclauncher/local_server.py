"""Run a Grasscutter server on this PC, next to the game.

For players without a server of their own: the launcher downloads the latest server release of
propanisen/Grasscutter (checksum-verified), the resource pack and MongoDB (see mongodb.py),
and Java 21 when the system has none (see java_runtime.py), starts MongoDB and the jar, and
stops both again. Nothing has to be installed by hand.
Works on Linux and Windows.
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
from dataclasses import dataclass
from pathlib import Path

from . import archives, java_runtime, mongodb, paths, saves, updater, windows_hotfix
from .i18n import tr

SERVER_REPO = "propanisen/Grasscutter"
RESOURCE_REPO = "https://github.com/propanisen/Grasscutter-Resource.git"
RESOURCE_ZIP = "https://github.com/propanisen/Grasscutter-Resource/archive/{}.zip"
# The pack's main branch follows the newest game version. Servers for an older one get the last
# commit made for it: later ones replace entries with data the older client does not have.
RESOURCE_COMMITS = {"7.2.0": "01a4b285fa619b2b3d5f434b3f2f03345e881692"}
_GIT_BRANCH = "gclauncher"  # the launcher's own branch, once it had to leave main
_ZIP_MARK = ".gclauncher-zip"  # resources/ came from the zip, so the launcher may replace it
SETUP_GUIDE = f"https://github.com/{SERVER_REPO}/blob/main/docs/setup.md"
DEFAULT_DIR = paths.DATA_DIR / "server"
INSTANCES = paths.DATA_DIR / "servers"  # the servers on this PC: settings, logs (see Instance)
VERSIONS = paths.DATA_DIR / "versions"  # server files of further game versions
LOG = paths.STATE_DIR / "local-server.log"  # console output; the server's own log is logs/latest.log
JAVA_OPTS = ["-Xms2g", "-Xmx6g"]  # the same as the release's start.sh
DISPATCH_PORT = 8088


class LocalServerError(RuntimeError):
    pass


# -- checks ------------------------------------------------------------------------------------

def find_jar(folder: Path | None) -> Path | None:
    if not folder or not folder.is_dir():
        return None
    jars = sorted(folder.glob("grasscutter*.jar"), key=lambda j: (updater._ver_tuple(j.name), j.name))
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


def server_name(folder: Path | None) -> str:
    """The installed server as shown to the user: jar and, if known, release."""
    jar, tag = find_jar(folder), installed_release(folder)
    return (jar.name + (f" · {tag}" if tag else "")) if jar else ""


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
        out.append(tr("no resource pack yet: press “{button}”").format(button=tr("Download server")))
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

# The release's own ServerUpdate scripts use the same two files, so both ways of updating mix.
_TAG_FILE = Path(".update", "release-tag")   # the installed release, e.g. v7.3.0-8
_DATA_FILE = Path(".update", "data.sha256")  # data/ as shipped, to tell the user's own changes


_refs: dict[str, tuple[float, dict[str, str]]] = {}


def _git_refs(repo: str) -> dict[str, str]:
    """Branches and tags of a GitHub repository (ref -> commit), asked the way git does. Unlike
    api.github.com this has no limit of 60 questions an hour. Kept for ten minutes."""
    asked, refs = _refs.get(repo, (0.0, {}))
    if refs and time.monotonic() - asked < updater.GITHUB_MAX_AGE:
        return refs
    text = updater._get(f"https://github.com/{repo}.git/info/refs?service=git-upload-pack").decode("utf-8", "replace")
    refs = {ref: sha for sha, ref in re.findall(r"([0-9a-f]{40}) (refs/[^\s\0]+)", text)}
    _refs[repo] = (time.monotonic(), refs)
    return refs


def pick_release(game: str | None = None) -> dict:
    """The newest server release for client version `game` (tags are v<client version>-<N>), or the
    newest of all when the version is unknown or has no release."""
    try:
        rels = [r for r in updater.github_api(f"repos/{SERVER_REPO}/releases?per_page=100")
                if not r.get("draft") and not r.get("prerelease")]
    except Exception:  # noqa: BLE001 - e.g. the hourly limit: the tags say the same
        rels = []
        for ref in _git_refs(SERVER_REPO):
            tag = ref.removeprefix("refs/tags/")
            if re.fullmatch(r"v\d+\.\d+\.\d+-[\d.]+", tag):
                url = f"https://github.com/{SERVER_REPO}/releases/download/{tag}/"
                names = (f"grasscutter-{tag[1:]}.zip", "SHA256SUMS")
                rels.append({"tag_name": tag, "assets": [{"name": n, "browser_download_url": url + n} for n in names]})
    if not rels:
        raise LocalServerError("no server release found")
    fitting = [r for r in rels if game and r.get("tag_name", "").startswith(f"v{game}-")]
    return max(fitting or rels, key=lambda r: updater._ver_tuple(r.get("tag_name", "")))


def installed_release(folder: Path | None) -> str:
    """The tag of the installed release, or "" if unknown (installed by an older launcher)."""
    try:
        return (folder / _TAG_FILE).read_text(encoding="ascii", errors="ignore").strip() if folder else ""
    except OSError:
        return ""


def server_version(folder: Path | None) -> str:
    """The client version the installed server is for, e.g. "7.3.0", from the jar's name."""
    jar = find_jar(folder)
    m = re.search(r"\d+\.\d+\.\d+", jar.name) if jar else None
    return m.group() if m else ""


def server_update(folder: Path, game: str | None = None) -> str:
    """The tag of a newer server release for this game version, or "". Never raises."""
    jar = find_jar(folder)
    if not jar:
        return ""
    try:
        rel = pick_release(game)
    except Exception:  # noqa: BLE001 - offline: nothing to offer
        return ""
    tag = rel.get("tag_name", "")
    have = installed_release(folder)
    if have:
        return tag if updater._ver_tuple(tag) > updater._ver_tuple(have) else ""
    # No tag: the jar's name only has the client version. Never offer an older one.
    new, old = updater._ver_tuple(tag)[:3], updater._ver_tuple(server_version(folder))
    return tag if new >= old else ""


def upgrade_version(folder: Path) -> str:
    """The newest game version a server exists for if this one is older, e.g. "7.3.0", or "".
    Never raises."""
    have = server_version(folder)
    try:
        newest = pick_release().get("tag_name", "").lstrip("v").split("-")[0]
    except Exception:  # noqa: BLE001 - offline: nothing to offer
        return ""
    return newest if have and updater._ver_tuple(newest) > updater._ver_tuple(have) else ""


def resources_update(folder: Path, version: str = "") -> bool:
    """True if this is not the resource pack for server `version` (default: the installed one), or
    GitHub has a newer one. Never raises."""
    version = version or server_version(folder)
    res = folder / "resources"
    git = shutil.which("git")
    try:
        if (res / ".git").is_dir():
            if not git:
                return False
            if version in RESOURCE_COMMITS:
                return _git_out(git, res, "rev-parse", "HEAD") != RESOURCE_COMMITS[version]
            head = _resources_head()
            # Present (also below local commits) = nothing to get.
            return subprocess.run([git, "-C", str(res), "merge-base", "--is-ancestor", head, "HEAD"],
                                  capture_output=True, timeout=15, **mongodb._quiet()).returncode != 0
        mark = res / _ZIP_MARK
        return mark.is_file() and mark.read_text(encoding="ascii").strip() != _resources_head(version)
    except Exception:  # noqa: BLE001
        return False


def _git_out(git: str, res: Path, *args: str) -> str:
    return subprocess.run([git, "-C", str(res), *args], capture_output=True, text=True, timeout=15,
                          **mongodb._quiet()).stdout.strip()


def _resources_head(version: str = "") -> str:
    """The resource pack commit that belongs to a server for `version`."""
    if version in RESOURCE_COMMITS:
        return RESOURCE_COMMITS[version]
    return _git_refs("propanisen/Grasscutter-Resource")["refs/heads/main"]


def resources_date(folder: Path, version: str | None = None) -> str:
    """The date (2026-12-20) of the installed resource pack or, with `version` (may be ""), of the
    newest one for such a server. "" if unknown; never raises."""
    res = folder / "resources"
    try:
        if version is not None:
            sha = _resources_head(version)
        elif (res / ".git").is_dir():
            return _git_out(shutil.which("git") or "git", res, "log", "-1", "--format=%cs")
        else:
            sha = (res / _ZIP_MARK).read_text(encoding="ascii").strip()
        if not sha:
            return ""
        rel = updater.github_api(f"repos/propanisen/Grasscutter-Resource/commits/{sha}", max_age=86400)
        return rel["commit"]["committer"]["date"][:10]
    except Exception:  # noqa: BLE001
        return ""


def changed_data(folder: Path) -> int:
    """How many files in data/ the user changed since the last update (0 if not known yet)."""
    count = 0
    try:
        for line in (folder / _DATA_FILE).read_text(encoding="utf-8").splitlines():
            file = folder / "data" / line[66:].replace("\\", "/")
            count += file.is_file() and _sha256(file) != line[:64].lower()
    except OSError:
        pass
    return count


def _check_stopped() -> None:
    if (_active and _active.running()) or port_open("127.0.0.1", DISPATCH_PORT):
        raise LocalServerError(tr("Stop the local server first, then update."))


def _sha256(file: Path) -> str:
    h = hashlib.sha256()
    with file.open("rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def _install_release(new: Path, folder: Path, tag: str) -> None:
    """Put the unpacked release `new` into `folder`, the way ServerUpdate.sh does: replaced files
    go to backups/, files in data/ the user changed stay (the new one is saved as <name>.new)."""
    backup = folder / "backups" / f"{time.strftime('%Y-%m-%d_%H%M%S')}-before-{tag}"

    def keep(file: Path, rel: Path):
        (backup / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(file, backup / rel)

    shipped = {}
    try:
        for line in (folder / _DATA_FILE).read_text(encoding="utf-8").splitlines():
            shipped[line[66:].replace("\\", "/")] = line[:64].lower()
    except OSError:
        pass
    # data/ first: the jar and the tag come last, so an update that breaks off is offered again.
    manifest = []
    for src in sorted(p for p in (new / "data").rglob("*") if p.is_file()):
        rel = src.relative_to(new / "data")
        dest, want = folder / "data" / rel, _sha256(src)
        manifest.append(f"{want}  {rel.as_posix()}\n")
        if dest.is_file():
            have = _sha256(dest)
            if have == want:
                continue
            if shipped.get(rel.as_posix(), have) != have:
                shutil.copy2(src, dest.with_name(dest.name + ".new"))
                continue
            keep(dest, "data" / rel)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest)
    old_jars = list(folder.glob("grasscutter-*.jar"))
    for src in (p for p in new.iterdir() if p.is_file()):
        dest = folder / src.name
        if dest.is_file() and _sha256(dest) != _sha256(src):
            keep(dest, Path(src.name))
        part = folder / (src.name + ".part")
        shutil.copy2(src, part)
        part.replace(dest)
    for jar in old_jars:
        if not (new / jar.name).exists():
            keep(jar, Path(jar.name))
            jar.unlink()
    (folder / ".update").mkdir(exist_ok=True)
    (folder / _DATA_FILE).write_text("".join(manifest), encoding="utf-8", newline="\n")
    (folder / _TAG_FILE).write_text(tag + "\n", encoding="ascii", newline="\n")


def download_server(folder: Path, progress=None, tick=None, game: str | None = None) -> str:
    """Download the newest server zip for client version `game`, check its SHA-256 and install or
    update the server in `folder`.

    Files the server writes itself (config.json, resources/, logs) are not in the zip and stay.
    Returns the release tag.
    """
    say = progress or (lambda _m: None)
    if find_jar(folder):
        _check_stopped()
    rel = pick_release(game)
    tag = rel.get("tag_name", "")
    if updater._ver_tuple(installed_release(folder) or server_version(folder) or "0")[:3] > updater._ver_tuple(tag)[:3]:
        # An older server cannot be trusted with accounts a newer one has written.
        raise LocalServerError(tr("⚠ The game is version {game}, this server is for {server}.")
                               .format(game=game or "?", server=server_version(folder)))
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
    staging = folder / ".update" / "new"
    shutil.rmtree(staging, ignore_errors=True)
    try:
        _unzip_stripped(tmp, staging)  # the zip's top folder is grasscutter-<version>-N/
        if not find_jar(staging):
            raise LocalServerError(f"{zip_name} has no server jar")
        if find_jar(folder):
            _check_stopped()  # it may have been started during the download
        _install_release(staging, folder, tag)
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    for script in folder.glob("*.sh"):
        script.chmod(0o755)
    tmp.unlink(missing_ok=True)
    return tag


def download_resources(folder: Path, progress=None, tick=None) -> None:
    """Get the resource pack for the installed server into folder/resources: with git when installed (updates are small),
    else as a zip from GitHub (Windows usually has no git)."""
    say = progress or (lambda _m: None)
    res = folder / "resources"
    git = shutil.which("git")
    if has_resources(folder):
        _check_stopped()
    pinned = RESOURCE_COMMITS.get(server_version(folder))
    if (res / ".git").is_dir() and git:
        say("Updating the resource pack…")
        if pinned or _git_out(git, res, "branch", "--show-current") == _GIT_BRANCH:
            _git_switch(git, res, pinned or "main", tick)
        else:
            _run_git([git, "-C", str(res), "pull", "--ff-only", "--progress"], tick)
        return
    if res.exists() and any(res.iterdir()) and not (res / _ZIP_MARK).exists():
        raise LocalServerError(f"{res} already has files the launcher did not put there; "
                               "leaving it alone")
    folder.mkdir(parents=True, exist_ok=True)
    if git:
        say("Downloading the resource pack (about 500 MB, 3 GB on disk)…")
        shutil.rmtree(res, ignore_errors=True)
        if pinned:
            _run_git([git, "init", "-q", str(res)])
            _run_git([git, "-C", str(res), "remote", "add", "origin", RESOURCE_REPO])
            _git_switch(git, res, pinned, tick)
            return
        _run_git([git, "clone", "--depth", "1", "--progress", RESOURCE_REPO, str(res)], tick)
        return
    say("Downloading the resource pack (about 500 MB, 3 GB on disk)…")
    paths.CACHE_DIR.mkdir(parents=True, exist_ok=True)
    try:
        head = _resources_head(server_version(folder))
    except Exception:  # noqa: BLE001 - only the note for later is missing
        head = ""
    tmp = paths.CACHE_DIR / "Grasscutter-Resource.zip"
    archives.fetch(RESOURCE_ZIP.format(head or "main"), tmp, tick)
    say("Unpacking the resource pack…")
    if tick:
        tick(None, "Unpacking…")
    staging = folder / "resources.new"
    shutil.rmtree(staging, ignore_errors=True)
    _unzip_stripped(tmp, staging)
    (staging / _ZIP_MARK).write_text(head, encoding="ascii")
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


def _git_switch(git: str, res: Path, ref: str, tick=None) -> None:
    """Put the clone on `ref` (a commit or "main") in the launcher's own branch. Other branches
    stay, and git refuses when files changed by the user would be overwritten."""
    _run_git([git, "-C", str(res), "fetch", "--depth", "1", "--progress", "origin", ref], tick)
    _run_git([git, "-C", str(res), "checkout", "--progress", "-B", _GIT_BRANCH, "FETCH_HEAD"], tick)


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

_MIRROR_MARK = ".gclauncher-mirror"  # the mirror folder the launcher wrote, to take only that one out again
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


def mirror_path(folder: Path) -> str:
    """The download folder in the server's config.json, "" if there is none."""
    try:
        data = json.loads((folder / "config.json").read_text(encoding="utf-8"))
        return str(data["server"]["http"].get("mirrorPath") or "").strip()
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return ""


def apply_android(folder: Path, mirror: str) -> str:
    """Point the server's download mirror at `mirror`. "" turns it off again, but only a folder the
    launcher wrote itself: one that was put into config.json by hand stays.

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
    mirror_mark = folder / _MIRROR_MARK
    current = http.get("mirrorPath", "")
    if not mirror and current:
        ours = mirror_mark.read_text(encoding="utf-8").strip() if mirror_mark.is_file() else ""
        if current != ours:
            return ""
    changed = current != mirror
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
    if mirror:
        folder.mkdir(parents=True, exist_ok=True)
        mirror_mark.write_text(mirror, encoding="utf-8")
    else:
        mirror_mark.unlink(missing_ok=True)
    return ip


# -- several servers on this PC ------------------------------------------------------------------
# A server on this PC is a small folder with its settings and logs, a game version and a save (a
# database of its own). The server files (jar, data, resources, cache) exist once per game version
# and are shared by all servers of that version: in the base folder (local_server_dir) or in
# VERSIONS/<version>. Only one server runs at a time (port 8088).
# Servers made before launcher 0.11.3 have no _META file: "main" lives in the base folder itself,
# further ones follow the version of the base folder.

_META = ".gclauncher-server.json"


@dataclass
class Instance:
    key: str
    folder: Path   # config.json and logs
    files: Path    # jar, data, resources, cache
    version: str   # game version, "" if the jar's name does not say
    database: str


def instance_folder(base: Path, key: str) -> Path:
    return base if key in ("", "main") else INSTANCES / key


def _meta(folder: Path) -> dict:
    try:
        data = json.loads((folder / _META).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def instance(base: Path, key: str) -> Instance:
    folder = instance_folder(base, key)
    meta = _meta(folder)
    version = meta.get("version") or server_version(base)
    database = meta.get("database") or ("grasscutter" if key in ("", "main") else f"grasscutter_{key}")
    return Instance(key or "main", folder, files_dir(base, version) if version else base, version, database)


def files_dir(base: Path, version: str) -> Path:
    """Where the server files for this game version are, or are to be downloaded to."""
    dirs = [base, *(sorted(VERSIONS.iterdir()) if VERSIONS.is_dir() else [])]
    for d in dirs:
        if server_version(d) == version:
            return d
    if not find_jar(base):
        return base
    d, n = VERSIONS / version, 2
    while find_jar(d):  # the folder was upgraded to another version
        d, n = VERSIONS / f"{version}-{n}", n + 1
    return d


def _slug(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:24] or "server"
    slug, n = s, 2
    while (INSTANCES / slug).exists() or slug == "main":
        slug, n = f"{s}-{n}", n + 1
    return slug


def create_instance(base: Path, name: str, version: str, database: str) -> str:
    """Make the folder of a new local server; returns its key."""
    key = _slug(name)
    folder = INSTANCES / key
    folder.mkdir(parents=True)
    for file in ("config.json", _ADDRESS_MARK):  # start from the settings of the first server
        if (base / file).is_file():
            shutil.copyfile(base / file, folder / file)
    set_instance(base, key, version, database)
    inst = instance(base, key)
    apply_instance(inst)
    # The GM Handbook (40 MB) is the same for all; share it where the system allows a link.
    handbook = inst.files / "GM Handbook"
    if handbook.is_dir():
        try:
            (folder / "GM Handbook").symlink_to(handbook, target_is_directory=True)
        except OSError:
            pass  # e.g. Windows without the right to make links: the server writes its own
    return key


def set_instance(base: Path, key: str, version: str, database: str) -> None:
    folder = instance_folder(base, key)
    (folder / _META).write_text(json.dumps({"version": version, "database": database}, indent=2) + "\n",
                                encoding="utf-8")


def apply_instance(inst: Instance) -> None:
    """Point the server's config.json at its files and its save."""
    cfg_file = inst.folder / "config.json"
    own_files = inst.folder == inst.files
    if own_files and not _meta(inst.folder):
        return  # the first server of an older launcher: its config.json is right as it is
    try:
        data = json.loads(cfg_file.read_text(encoding="utf-8")) if cfg_file.is_file() else {}
    except (OSError, ValueError) as e:
        raise LocalServerError(f"cannot read {cfg_file}: {e}") from e
    fs = data.setdefault("folderStructure", {})
    for name in ("resources", "data", "cache"):
        if not own_files:
            fs[name] = (inst.files / name).as_posix() + "/"
        elif Path(fs.get(name, "")).is_absolute() and VERSIONS in Path(fs[name]).parents:
            fs[name] = f"./{name}/"
    db = data.setdefault("databaseInfo", {})
    for part in ("server", "game"):
        db.setdefault(part, {})["collection"] = inst.database
    cfg_file.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def remove_instance(key: str) -> None:
    """Delete a server's folder with its settings (its save stays, see saves.delete)."""
    if key in ("", "main"):
        return
    folder = INSTANCES / key
    handbook = folder / "GM Handbook"
    if handbook.is_symlink():
        handbook.unlink()
    shutil.rmtree(folder, ignore_errors=True)


def remove_files(files: Path) -> None:
    """Delete server files no server uses any more; only folders the launcher made in VERSIONS."""
    if files.parent == VERSIONS:
        shutil.rmtree(files, ignore_errors=True)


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


_active: "LocalServer | None" = None  # the one that was started last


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

    def start(self, base: Path, java: str, mirror: str | None = None, key: str = "main",
              name: str = "") -> None:
        """Start MongoDB and local server `key`; `mirror` (if given) is applied first, see
        apply_android."""
        if self.running():
            return
        java = resolve_java(java)
        inst = instance(base, key)
        jar = find_jar(inst.files)
        if not jar:
            raise LocalServerError("no server jar in " + str(inst.files))
        written = saves.records().get(inst.database, {}).get("version", "")
        if saves.newer(written, inst.version):
            raise LocalServerError(tr("this save was last used with {new}; a server for {old} cannot open it")
                                   .format(new=written, old=inst.version))
        folder = inst.folder
        if not folder.is_dir():
            raise LocalServerError(f"the folder of this server is missing: {folder}")
        apply_instance(inst)
        if port_open("127.0.0.1", DISPATCH_PORT):
            raise LocalServerError(f"port {DISPATCH_PORT} is already in use; is a server running?")
        if mirror is not None:
            apply_android(folder, mirror)
            try:
                windows_hotfix.turn_off_without_mirror(inst.files / "data", inst.version, mirror_path(folder))
            except OSError:
                pass  # only a safety net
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
        global _active
        _active = self
        saves.started(inst.database, name or key, inst.version)

    def command(self, text: str) -> None:
        """Type a command into the server console."""
        proc = self.proc
        if proc is None or proc.poll() is not None:
            return
        try:
            proc.stdin.write(text.encode() + b"\n")
            proc.stdin.flush()
        except (OSError, ValueError):
            pass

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
