"""Back up and restore the local server's data: the MongoDB database and the server's config.json.

A backup is a zip with the stopped database's files (mongodb-data/), the server's config.json and
a manifest. Files are copied only while the launcher's own MongoDB is stopped, so the copy is
consistent. Restoring keeps the replaced data next to it (mongodb-data.before-restore-<time>).
Moving to another PC: back up there, install GCLauncher here, download the local server parts,
restore. Linux and Windows backups are interchangeable (same MongoDB major version).
"""

from __future__ import annotations

import json
import shutil
import time
import zipfile
from pathlib import Path

from . import __version__, mongodb

FORMAT = 1
MANIFEST = "gclauncher-backup.json"
DB_DIR = "mongodb-data"
CONFIG = "server/config.json"


class BackupError(RuntimeError):
    pass


def _check_stopped() -> None:
    if mongodb.answers():
        raise BackupError("MongoDB is running. Stop the local server first (☰ → Stop local "
                          "server); if another MongoDB runs on this PC, back that one up "
                          "with its own tools.")


def create(dest: Path, server_dir: Path | None) -> Path:
    """Write the backup zip to dest; returns it."""
    _check_stopped()
    data = mongodb.DATA
    if not data.is_dir() or not any(data.iterdir()):
        raise BackupError("there is no local database yet; start the local server once first")
    dest = dest if dest.suffix == ".zip" else dest.with_suffix(".zip")
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".part")
    manifest = {
        "format": FORMAT,
        "created": time.strftime("%Y-%m-%d %H:%M:%S"),
        "launcher": __version__,
        "mongodb": mongodb.installed_version() or "",
    }
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as z:
        z.writestr(MANIFEST, json.dumps(manifest, indent=2))
        for f in sorted(data.rglob("*")):
            if f.is_file() and f.name != "mongod.lock":
                z.write(f, f"{DB_DIR}/{f.relative_to(data).as_posix()}")
        cfg = server_dir / "config.json" if server_dir else None
        if cfg and cfg.is_file():
            z.write(cfg, CONFIG)
    tmp.replace(dest)
    return dest


def read_manifest(src: Path) -> dict:
    try:
        with zipfile.ZipFile(src) as z:
            manifest = json.loads(z.read(MANIFEST))
    except (OSError, KeyError, ValueError, zipfile.BadZipFile) as e:
        raise BackupError(f"{src.name} is not a GCLauncher backup") from e
    if manifest.get("format") != FORMAT:
        raise BackupError(f"{src.name} has an unknown backup format")
    return manifest


def restore(src: Path, server_dir: Path | None) -> dict:
    """Replace the local database (and config.json) with the backup; returns its manifest."""
    _check_stopped()
    manifest = read_manifest(src)
    data = mongodb.DATA
    stamp = time.strftime("%Y%m%d-%H%M%S")
    staging = data.with_name(data.name + ".restoring")
    shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True)
    with zipfile.ZipFile(src) as z:
        for info in z.infolist():
            name = Path(info.filename)
            if name.is_absolute() or ".." in name.parts or info.is_dir():
                continue
            if name.parts[0] == DB_DIR and len(name.parts) > 1:
                target = staging.joinpath(*name.parts[1:])
                target.parent.mkdir(parents=True, exist_ok=True)
                with z.open(info) as s, target.open("wb") as d:
                    shutil.copyfileobj(s, d)
            elif info.filename == CONFIG and server_dir:
                cfg = server_dir / "config.json"
                if cfg.is_file():
                    shutil.copy2(cfg, cfg.with_name(f"config.json.before-restore-{stamp}"))
                server_dir.mkdir(parents=True, exist_ok=True)
                with z.open(info) as s, cfg.open("wb") as d:
                    shutil.copyfileobj(s, d)
    if data.exists():
        data.rename(data.with_name(f"{data.name}.before-restore-{stamp}"))
    staging.rename(data)
    return manifest
