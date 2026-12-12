"""Starting the game: through umu-launcher (Proton outside Steam) on Linux, directly on Windows."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import tarfile
import urllib.request
from pathlib import Path

from . import paths
from .config import Config, Server

DWPROTON_API = "https://dawn.wine/api/v1/repos/dawn-winery/dwproton/releases?limit=1"
PROTON_INSTALL_DIR = Path.home() / ".local/share/Steam/compatibilitytools.d"

# Values understood by umu-launcher's PROTONPATH besides an absolute path.
PROTON_CHOICES = ("GE-Proton", "UMU-Proton")

# Environment needed for current game versions under Proton (see README):
# without the security config from the official dispatch the client tries to
# load its kernel anti-cheat driver, which cannot work under Wine.
GAME_ENV = {
    "GAMEID": "umu-genshin",            # umu protonfix for the game
    "UMU_USE_STEAM": "1",               # run inside the steam.exe environment
    "WINE_ENABLE_TIMEOUT_FIX": "1",     # dwproton: longer timeout for the security config
    "WINE_DISABLE_VULKAN_OPWR": "1",
    "PROTON_USE_XALIA": "0",
    "PROTON_NO_STEAMINPUT": "1",
    "HK4E_PATCH_BLOCK_DISPATCH": "0",   # let the security config request through
    "HK4E_PATCH_LOG": "1",              # patch log -> hk4e-patch.log next to the game exe
}


WINDOWS = os.name == "nt"

# What the patch reads on Windows too (the Proton-only variables above are left out there).
PATCH_ENV = ("HK4E_PATCH_BLOCK_DISPATCH", "HK4E_PATCH_LOG")


class RunnerError(RuntimeError):
    pass


def missing() -> str:
    """What is missing to start the game on this system; empty when nothing is."""
    if WINDOWS or umu_run():
        return ""
    return "umu-run not found — install umu-launcher"


def needs_proton() -> bool:
    return not WINDOWS


def game_env(server: Server) -> dict[str, str]:
    """The variables the game process gets on Windows, on top of the launcher's own."""
    env = {k: GAME_ENV[k] for k in PATCH_ENV}
    env["HK4E_PATCH_SERVER"] = server.address
    return env


def installed_dwproton() -> Path | None:
    dw = [p for p in installed_protons() if p.name.lower().startswith("dwproton")]
    return sorted(dw)[-1] if dw else None


def ensure_dwproton(progress=None) -> str:
    """Return a dwproton PROTONPATH, downloading the latest build if none is installed.

    progress: optional callback(message: str). Falls back to GE-Proton (which umu fetches
    itself) if the download fails.
    """
    existing = installed_dwproton()
    if existing:
        return str(existing)
    try:
        say = progress or (lambda _m: None)
        say("Fetching dwproton release info…")
        rel = json.loads(_http_get(DWPROTON_API))[0]
        assets = {a["name"]: a["browser_download_url"] for a in rel["assets"]}
        tar_name = next(n for n in assets if n.endswith(".tar.xz"))
        sums_name = next(n for n in assets if n.endswith(".sha512sum"))

        want = _http_get(assets[sums_name]).decode().split()[0]
        say(f"Downloading {tar_name} (~340 MB)…")
        data = _http_get(assets[tar_name], timeout=600)
        if hashlib.sha512(data).hexdigest() != want:
            raise RunnerError("dwproton checksum mismatch")

        paths.CACHE_DIR.mkdir(parents=True, exist_ok=True)
        tmp = paths.CACHE_DIR / tar_name
        tmp.write_bytes(data)
        say("Extracting dwproton…")
        PROTON_INSTALL_DIR.mkdir(parents=True, exist_ok=True)
        with tarfile.open(tmp) as tf:
            tf.extractall(PROTON_INSTALL_DIR, filter="data")
        tmp.unlink(missing_ok=True)
        newest = installed_dwproton()
        if newest:
            return str(newest)
    except Exception as e:  # noqa: BLE001
        if progress:
            progress(f"dwproton unavailable ({e}); using GE-Proton")
    return "GE-Proton"


def _http_get(url: str, timeout: float = 30) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "GCLauncher"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def umu_run() -> str | None:
    return shutil.which("umu-run")


def installed_protons() -> list[Path]:
    """Proton builds found in the usual Steam / umu locations."""
    roots = [
        Path.home() / ".local/share/Steam/compatibilitytools.d",
        Path.home() / ".steam/root/compatibilitytools.d",
        Path.home() / ".local/share/umu/compatibilitytools",
        Path.home() / ".local/share/Steam/steamapps/common",
    ]
    found = []
    for root in roots:
        if root.is_dir():
            for d in sorted(root.iterdir()):
                if (d / "proton").is_file() and d not in found:
                    found.append(d)
    return found


def build_env(cfg: Config, server: Server, proton: str) -> dict[str, str]:
    env = dict(os.environ)
    env.update(GAME_ENV)
    env.update({
        "WINEPREFIX": str(cfg.prefix),
        "PROTONPATH": proton,
        "HK4E_PATCH_SERVER": server.address,
    })
    return env


def prefix_ready(cfg: Config) -> bool:
    return (cfg.prefix / "user.reg").is_file()


def prepare_prefix(cfg: Config, server: Server, proton: str, timeout: float = 600) -> None:
    """Create the Wine prefix before the first game start.

    Settings that are written into the prefix registry (the browser proxy for the
    account pages) need an existing prefix; without this they only work from the
    second start on. umu-run returns after the wineserver has shut down, so
    user.reg is complete when this returns.
    """
    if os.name == "nt" or prefix_ready(cfg):
        return
    umu = umu_run()
    if not umu:
        raise RunnerError("umu-run not found. Install umu-launcher (preinstalled on Bazzite).")
    cfg.prefix.mkdir(parents=True, exist_ok=True)
    paths.GAME_LOG.parent.mkdir(parents=True, exist_ok=True)
    with paths.GAME_LOG.open("w", encoding="utf-8") as log:
        try:
            subprocess.run([umu, "wineboot", "-u"], env=build_env(cfg, server, proton),
                           stdout=log, stderr=subprocess.STDOUT, timeout=timeout, check=False)
        except subprocess.TimeoutExpired:
            raise RunnerError("creating the Wine prefix took too long") from None
    if not prefix_ready(cfg):
        raise RunnerError(f"creating the Wine prefix failed (see {paths.GAME_LOG})")


def launch(cfg: Config, server: Server, exe: Path, proton: str):
    """Start the game; returns a process object with poll() and returncode."""
    if WINDOWS:
        return _launch_windows(server, exe)
    umu = umu_run()
    if not umu:
        raise RunnerError("umu-run not found. Install umu-launcher (preinstalled on Bazzite).")
    cfg.prefix.mkdir(parents=True, exist_ok=True)
    paths.GAME_LOG.parent.mkdir(parents=True, exist_ok=True)
    log = paths.GAME_LOG.open("w", encoding="utf-8")
    return subprocess.Popen(
        [umu, str(exe)],
        cwd=exe.parent,
        env=build_env(cfg, server, proton),
        stdout=log,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )


def _launch_windows(server: Server, exe: Path):
    env = dict(os.environ)
    env.update(game_env(server))
    try:
        return subprocess.Popen([str(exe)], cwd=exe.parent, env=env,
                                creationflags=subprocess.CREATE_NEW_PROCESS_GROUP)
    except OSError as e:
        if getattr(e, "winerror", None) != 740:  # ERROR_ELEVATION_REQUIRED
            raise
    # The game asks for admin rights itself. The elevated process cannot get its own
    # environment, so the server address reaches the patch through hk4e-patch-server.txt.
    from . import elevation

    os.environ.update(game_env(server))
    return elevation.run_as_admin([str(exe)], cwd=exe.parent)
