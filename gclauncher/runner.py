"""Starting the game: through umu-launcher (Proton outside Steam) on Linux, directly on Windows."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import tarfile
import time
import urllib.request
from pathlib import Path

from . import paths
from .config import Config, Server

DWPROTON_API = "https://dawn.wine/api/v1/repos/dawn-winery/dwproton/releases?limit=1"
PROTON_INSTALL_DIR = Path.home() / ".local/share/Steam/compatibilitytools.d"

# Values understood by umu-launcher's PROTONPATH besides an absolute path.
PROTON_CHOICES = ("GE-Proton", "UMU-Proton")

# Environment needed for current game versions under Proton (docs: README, "How it works"):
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


class AdminRequired(RunnerError):
    """Windows: the game itself asks for admin rights, so this process cannot start it."""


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


def fullscreen(prefix: Path, exe: Path) -> bool:
    """Whether the game was last played in full screen (what it starts with when nothing was saved)."""
    name = "Screenmanager Is Fullscreen mode_h3981298716"
    game = "Genshin Impact" if exe.name == "GenshinImpact.exe" else "原神"
    if paths.WINDOWS:
        from . import windows_proxy
        value = windows_proxy._read("Software\\miHoYo\\" + game, name)
        return value is None or value[0] != 0
    from . import browser_proxy
    wine = "".join(c if c.isascii() else f"\\x{ord(c):04x}" for c in game)
    value = browser_proxy.prefix_value(prefix, "Software\\\\miHoYo\\\\" + wine, name)
    return value != "dword:00000000"


def launch(cfg: Config, server: Server, exe: Path, proton: str, via: list[str] | None = None,
           extra_env: dict[str, str] | None = None):
    """Start the game; returns a process object with poll() and returncode.

    via: a command that starts the game instead (XXMI with mods). Linux only: on Windows XXMI
    needs admin rights and goes through elevation.start_session.
    """
    cmd = via or [str(exe)]
    if WINDOWS:
        return _launch_windows(server, exe)
    umu = umu_run()
    if not umu:
        raise RunnerError("umu-run not found. Install umu-launcher (preinstalled on Bazzite).")
    cfg.prefix.mkdir(parents=True, exist_ok=True)
    paths.GAME_LOG.parent.mkdir(parents=True, exist_ok=True)
    log = paths.GAME_LOG.open("w", encoding="utf-8")
    return subprocess.Popen(
        [umu, *cmd],
        cwd=Path(cmd[0]).parent,
        env={**build_env(cfg, server, proton), **(extra_env or {})},
        stdout=log,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )


def running_process_names() -> set[str]:
    """Windows: lower-case file names of all running processes, admin ones included."""
    if not WINDOWS:
        return set()
    import ctypes
    from ctypes import wintypes

    class PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD),
                    ("th32ProcessID", wintypes.DWORD), ("th32DefaultHeapID", ctypes.c_size_t),
                    ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
                    ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", ctypes.c_long),
                    ("dwFlags", wintypes.DWORD), ("szExeFile", ctypes.c_wchar * 260)]

    k32 = ctypes.windll.kernel32
    k32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    k32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    k32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
    k32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    snap = k32.CreateToolhelp32Snapshot(0x2, 0)  # TH32CS_SNAPPROCESS
    if not snap or snap == ctypes.c_void_p(-1).value:
        return set()
    names = set()
    try:
        entry = PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        ok = k32.Process32FirstW(snap, ctypes.byref(entry))
        while ok:
            names.add(entry.szExeFile.lower())
            ok = k32.Process32NextW(snap, ctypes.byref(entry))
    finally:
        k32.CloseHandle(snap)
    return names


def game_process_running(exe_name: str) -> bool:
    """Windows: whether a process with this file name runs, including one with admin rights.

    The process the launcher starts is not always the one that plays: on Windows it can hand
    over to a second game process and exit, so the game is looked up by name as well.
    """
    try:
        return exe_name.lower() in running_process_names()
    except OSError:
        return False


def game_active(prefix: Path) -> bool:
    """Whether a game (or XXMI) runs, also one this launcher did not start."""
    if WINDOWS:
        return any(game_process_running(n) for n in ("GenshinImpact.exe", "YuanShen.exe", "XXMI Launcher.exe"))
    from . import browser_proxy

    return browser_proxy.wine_running(prefix)


def wait_for_game_exit(exe_name: str, interval: float = 2.0) -> None:
    """Block until no process with the game's file name is left (Windows)."""
    while game_process_running(exe_name):
        time.sleep(interval)


class FollowGame:
    """A started process that only counts as ended once no game process is left either."""

    def __init__(self, proc, exe_name: str, check_every: float = 2.0):
        self.proc = proc
        self.exe_name = exe_name
        self.check_every = check_every
        self.returncode: int | None = None
        self._checked = 0.0

    def poll(self) -> int | None:
        if self.returncode is not None:
            return self.returncode
        code = self.proc.poll()
        if code is None:
            return None
        now = time.monotonic()
        if self._checked and now - self._checked < self.check_every:
            return None
        self._checked = now
        if game_process_running(self.exe_name):
            return None
        self.returncode = code
        return code

    def wait(self, timeout: float | None = None) -> int:
        end = None if timeout is None else time.monotonic() + timeout
        while (code := self.poll()) is None:
            if end is not None and time.monotonic() >= end:
                raise subprocess.TimeoutExpired(self.exe_name, timeout)
            time.sleep(0.5)
        return code


def _launch_windows(server: Server, exe: Path):
    env = dict(os.environ)
    env.update(game_env(server))
    try:
        return subprocess.Popen([str(exe)], cwd=exe.parent, env=env,
                                creationflags=subprocess.CREATE_NEW_PROCESS_GROUP)
    except OSError as e:
        if getattr(e, "winerror", None) != 740:  # ERROR_ELEVATION_REQUIRED
            raise
        # Started through the UAC prompt it would lose its environment, and without
        # HK4E_PATCH_BLOCK_DISPATCH=0 the client can hang before the login.
        raise AdminRequired("the game needs admin rights") from e
