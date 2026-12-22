"""Java 21 for the local server, on Linux and Windows.

Downloads the Eclipse Temurin 21 JRE from Adoptium's API (SHA-256 checked) into the launcher's
data folder. Nothing is installed system-wide. The server uses it whenever the Java setting is
left at the default "java" and no system Java 21 is found.
"""

from __future__ import annotations

import json
import os
import platform
from pathlib import Path

from . import archives, paths, updater

FEATURE = 21
API = ("https://api.adoptium.net/v3/assets/latest/{feature}/hotspot"
       "?architecture={arch}&image_type=jre&os={os}&vendor=eclipse")
HOME = paths.DATA_DIR / "java"
WINDOWS = os.name == "nt"


class JavaError(RuntimeError):
    pass


def java_path() -> Path | None:
    """The downloaded java executable, if any."""
    exe = "java.exe" if WINDOWS else "java"
    found = sorted(HOME.glob(f"*/bin/{exe}"))
    return found[-1] if found else None


def installed_version() -> str | None:
    exe = java_path()
    return exe.parent.parent.name if exe else None  # e.g. jdk-21.0.13.1+2-jre


def newer_version() -> str:
    """A newer Java 21 than the downloaded one, or "". Never raises."""
    have = installed_version()
    if not have:
        return ""
    try:
        name = _latest()["release_name"]
    except Exception:  # noqa: BLE001 - offline: nothing to offer
        return ""
    return name if updater._ver_tuple(name) > updater._ver_tuple(have) else ""


def _latest() -> dict:
    """Adoptium's newest Java 21 build for this system."""
    arch = {"x86_64": "x64", "amd64": "x64", "aarch64": "aarch64", "arm64": "aarch64"}.get(
        platform.machine().lower())
    if not arch:
        raise JavaError(f"no Java download for {platform.machine()}; install Java 21 yourself")
    url = API.format(feature=FEATURE, arch=arch, os="windows" if WINDOWS else "linux")
    assets = json.loads(updater._get(url, timeout=30))
    if not assets:
        raise JavaError("Adoptium lists no Java 21 build for this system")
    return assets[0]


def download(progress=None, tick=None) -> str:
    """Download and unpack the latest Temurin 21 JRE; returns its version."""
    a = _latest()
    pkg = a["binary"]["package"]
    version = a.get("release_name") or a["version"]["semver"]
    if installed_version() and installed_version().startswith(version):
        return version
    archives.install(pkg["link"], pkg["checksum"], HOME, progress, f"Java {a['version']['semver']}",
                     tick)
    exe = java_path()
    if not exe:
        raise JavaError("the Java download contains no java executable")
    if not WINDOWS:
        exe.chmod(0o755)
    return version
