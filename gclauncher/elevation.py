"""Game folders the launcher may not write to, and admin rights on Windows.

The patch has to replace ``<Exe>_Data/Plugins/Astrolabe.dll`` inside the game folder for every
session; the game loads it from nowhere else. A game under ``C:\\Program Files`` cannot be
changed without admin rights, so the launcher then runs one small elevated helper per session:
it swaps the patch in, starts the game, waits for it and puts the original back. Windows asks for
admin rights once per game start for that, and the launcher itself never runs as admin.

The user is told about this whenever a game folder is chosen, and can copy the game to a folder
of their own instead (:func:`copy_game`).
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

from . import paths

WINDOWS = os.name == "nt"
SESSION_ARG = "--elevated-session"
RESTORE_ARG = "--elevated-restore"


class ElevationError(RuntimeError):
    pass


# -- may the launcher write there? ----------------------------------------------------------------

def _can_write(folder: Path) -> bool:
    probe = folder / f".gclauncher-write-test-{uuid.uuid4().hex[:8]}"
    try:
        probe.write_bytes(b"")
    except OSError:
        return False
    try:
        probe.unlink()
    except OSError:
        pass
    return True


def needs_admin(game_dir: Path | None) -> bool:
    """True on Windows when the launcher cannot write the files a session changes.

    Those are the game folder itself (hk4e-patch-server.txt) and its ``*_Data/Plugins`` folder.
    On Linux a read-only folder is not something admin rights should fix, so this is always False
    there; the normal error message covers it.
    """
    if not WINDOWS or not game_dir:
        return False
    from . import patch

    plugins = patch.target_dll(game_dir).parent
    return not (_can_write(game_dir) and (not plugins.is_dir() or _can_write(plugins)))


# -- copying the game somewhere writable -----------------------------------------------------------

def folder_size(folder: Path) -> int:
    total = 0
    for root, _dirs, files in os.walk(folder):
        for name in files:
            try:
                total += (Path(root) / name).stat().st_size
            except OSError:
                pass
    return total


def copy_target(game_dir: Path, parent: Path) -> Path:
    """Where copy_game() puts the game when the user picks ``parent``."""
    return parent / game_dir.name


def copy_game(game_dir: Path, parent: Path, tick=None, cancelled=lambda: False) -> Path:
    """Copy the whole game folder into ``parent``; returns the new game folder.

    tick: optional callback(fraction 0..1, text). Raises ElevationError if there is not enough
    space, the target exists already with other content, or the copy was cancelled (a cancelled
    copy is removed again).
    """
    target = copy_target(game_dir, parent)
    if target.resolve() == game_dir.resolve():
        raise ElevationError("the game is in this folder already")
    if target.exists() and any(target.iterdir()):
        raise ElevationError(f"{target} exists already and is not empty")
    need = folder_size(game_dir)
    parent.mkdir(parents=True, exist_ok=True)
    free = shutil.disk_usage(parent).free
    if need > free:
        raise ElevationError(f"not enough space: the game needs {need / 2**30:.1f} GB, "
                             f"{free / 2**30:.1f} GB are free")
    done = 0
    try:
        for root, _dirs, files in os.walk(game_dir):
            rel = Path(root).relative_to(game_dir)
            (target / rel).mkdir(parents=True, exist_ok=True)
            for name in files:
                if cancelled():
                    raise ElevationError("copy cancelled")
                src = Path(root) / name
                with src.open("rb") as fi, (target / rel / name).open("wb") as fo:
                    while blk := fi.read(8 << 20):
                        fo.write(blk)
                        done += len(blk)
                        if tick:
                            tick(done / need if need else 1.0,
                                 f"{done / 2**30:.1f} / {need / 2**30:.1f} GB")
                        if cancelled():
                            raise ElevationError("copy cancelled")
                shutil.copystat(src, target / rel / name)
    except BaseException:
        shutil.rmtree(target, ignore_errors=True)
        raise
    return target


# -- starting things with admin rights ------------------------------------------------------------

def self_command() -> list[str]:
    """The command that starts this launcher: the exe, or Python with the package."""
    if getattr(sys, "frozen", False):
        return [sys.executable]
    return [sys.executable, "-m", "gclauncher"]


class ElevatedProcess:
    """A process started with "Run as administrator"; looks like enough of subprocess.Popen."""

    def __init__(self, handle: int):
        self._handle = handle
        self.returncode: int | None = None

    def poll(self) -> int | None:
        if self.returncode is None:
            import ctypes

            k32 = ctypes.windll.kernel32
            if k32.WaitForSingleObject(self._handle, 0) == 0:  # WAIT_OBJECT_0
                code = ctypes.c_ulong()
                k32.GetExitCodeProcess(self._handle, ctypes.byref(code))
                k32.CloseHandle(self._handle)
                self.returncode = code.value
        return self.returncode

    def wait(self, timeout: float | None = None) -> int:
        import ctypes

        ms = 0xFFFFFFFF if timeout is None else int(timeout * 1000)
        if ctypes.windll.kernel32.WaitForSingleObject(self._handle, ms) != 0:
            raise subprocess.TimeoutExpired("elevated process", timeout)
        return self.poll()


def run_as_admin(args: list[str], cwd: Path | None = None) -> ElevatedProcess:
    """Start args[0] with the given arguments through the UAC prompt."""
    if not WINDOWS:
        raise ElevationError("admin rights are only asked for on Windows")
    import ctypes
    from ctypes import wintypes

    class SHELLEXECUTEINFOW(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("fMask", ctypes.c_ulong),
                    ("hwnd", wintypes.HWND), ("lpVerb", wintypes.LPCWSTR),
                    ("lpFile", wintypes.LPCWSTR), ("lpParameters", wintypes.LPCWSTR),
                    ("lpDirectory", wintypes.LPCWSTR), ("nShow", ctypes.c_int),
                    ("hInstApp", wintypes.HINSTANCE), ("lpIDList", ctypes.c_void_p),
                    ("lpClass", wintypes.LPCWSTR), ("hkeyClass", wintypes.HKEY),
                    ("dwHotKey", wintypes.DWORD), ("hIconOrMonitor", wintypes.HANDLE),
                    ("hProcess", wintypes.HANDLE)]

    info = SHELLEXECUTEINFOW()
    info.cbSize = ctypes.sizeof(info)
    info.fMask = 0x00000040 | 0x00000400  # SEE_MASK_NOCLOSEPROCESS | SEE_MASK_FLAG_NO_UI
    info.lpVerb = "runas"
    info.lpFile = args[0]
    info.lpParameters = subprocess.list2cmdline(args[1:])
    info.lpDirectory = str(cwd) if cwd else None
    # SW_SHOWNORMAL: the helper has no window of its own, but a hidden start would be passed on
    # to the game it starts (its first window takes the "default" show state).
    info.nShow = 1
    if not ctypes.windll.shell32.ShellExecuteExW(ctypes.byref(info)) or not info.hProcess:
        err = ctypes.GetLastError()
        if err == 1223:  # ERROR_CANCELLED: the user said no in the UAC prompt
            raise ElevationError("admin rights were not given")
        raise ElevationError(f"could not start with admin rights (error {err})")
    return ElevatedProcess(info.hProcess)


def start_session(game_dir: Path, exe: Path, patch_path: Path, patch_sha256: str,
                  server_address: str, env: dict[str, str]) -> ElevatedProcess:
    """One game run through the elevated helper (see run_session)."""
    job = paths.CACHE_DIR / f"session-{uuid.uuid4().hex[:8]}.json"
    job.parent.mkdir(parents=True, exist_ok=True)
    job.write_text(json.dumps({
        "game_dir": str(game_dir), "exe": str(exe), "patch": str(patch_path),
        "sha256": patch_sha256, "server": server_address, "env": env,
    }), encoding="utf-8")
    return run_as_admin([*self_command(), SESSION_ARG, str(job)], cwd=game_dir)


def restore_as_admin(game_dir: Path) -> None:
    """Put the original DLL back in a protected folder (after a crashed session)."""
    proc = run_as_admin([*self_command(), RESTORE_ARG, str(game_dir)], cwd=game_dir)
    proc.wait(120)


def run_session(job_file: Path) -> int:
    """The elevated helper: swap the patch in, run the game, put the original back."""
    from . import patch

    job = json.loads(job_file.read_text(encoding="utf-8"))
    job_file.unlink(missing_ok=True)
    game_dir, exe = Path(job["game_dir"]), Path(job["exe"])
    info = patch.PatchInfo(Path(job["patch"]), job["sha256"])
    if patch.sha256(info.path) != info.sha256:
        return 3  # the patch file changed since the launcher checked it
    env = dict(os.environ)
    env.update(job["env"])
    patch.apply(game_dir, info, job["server"])
    try:
        code = subprocess.run([str(exe)], cwd=game_dir, env=env, check=False).returncode
        # The started process can hand over to a second game process; keep the patch until
        # the game is really gone.
        from .runner import wait_for_game_exit

        wait_for_game_exit(exe.name)
        return code
    finally:
        patch.restore(game_dir)


def helper_main(argv: list[str]) -> int | None:
    """Handle the helper arguments; None when argv is a normal launcher start."""
    if len(argv) >= 3 and argv[1] == SESSION_ARG:
        return run_session(Path(argv[2]))
    if len(argv) >= 3 and argv[1] == RESTORE_ARG:
        from . import patch

        patch.restore(Path(argv[2]))
        return 0
    return None
