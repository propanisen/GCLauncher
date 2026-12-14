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
import time
import traceback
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
                  server_address: str, env: dict[str, str],
                  via: list[str] | None = None) -> ElevatedProcess:
    """One game run through the elevated helper (see run_session).

    via: a command that starts the game instead (XXMI with mods).
    """
    job = paths.CACHE_DIR / f"session-{uuid.uuid4().hex[:8]}.json"
    job.parent.mkdir(parents=True, exist_ok=True)
    job.write_text(json.dumps({
        "game_dir": str(game_dir), "exe": str(exe), "patch": str(patch_path),
        "sha256": patch_sha256, "server": server_address, "env": env,
        "via": via,
    }), encoding="utf-8")
    try:
        SESSION_LOG.unlink(missing_ok=True)
    except OSError:
        pass
    _session_log("asking for admin rights")
    return run_as_admin([*self_command(), SESSION_ARG, str(job)], cwd=game_dir)


def restore_as_admin(game_dir: Path) -> None:
    """Put the original DLL back in a protected folder (after a crashed session)."""
    proc = run_as_admin([*self_command(), RESTORE_ARG, str(game_dir)], cwd=game_dir)
    proc.wait(120)


SESSION_LOG = paths.STATE_DIR / "session.log"
HELPER_STARTED = "helper started"
# Exit codes of the helper's own; otherwise it passes on the one of the game.
PATCH_CHANGED, HELPER_FAILED, GAME_NOT_STARTED = 7203, 7204, 7205
START_GRACE = 20  # seconds the game may take to show up after XXMI quit


def session_error(code: int) -> str | None:
    """The log of the last session if the helper could not run the game, else None."""
    try:
        log = SESSION_LOG.read_text(encoding="utf-8")
    except OSError:
        log = ""
    if code in (PATCH_CHANGED, HELPER_FAILED, GAME_NOT_STARTED) or HELPER_STARTED not in log:
        return f"{log}exit code {code}"
    return None


def _session_log(line: str) -> None:
    try:
        SESSION_LOG.parent.mkdir(parents=True, exist_ok=True)
        with SESSION_LOG.open("a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + line + "\n")
    except OSError:
        pass


def _clean_child_env(env: dict[str, str]) -> dict[str, str]:
    """Undo what the one-file exe (PyInstaller) sets up for itself.

    Programs it starts would otherwise look for their DLLs and Qt plugins in its temporary
    folder; XXMI brings its own Python and libraries with the same file names.
    """
    if not (WINDOWS and getattr(sys, "frozen", False)):
        return env
    import ctypes

    ctypes.windll.kernel32.SetDllDirectoryW(None)
    own = os.path.normcase(getattr(sys, "_MEIPASS", ""))
    env = {k: v for k, v in env.items()
           if not k.upper().startswith(("_PYI_", "_MEI", "QT_PLUGIN", "QML"))}
    for k in [k for k in env if k.upper() == "PATH"]:
        env[k] = os.pathsep.join(p for p in env[k].split(os.pathsep)
                                 if not (own and os.path.normcase(p).startswith(own)))
    return env


def run_session(job_file: Path) -> int:
    """The elevated helper (see _run_session); what it does and what goes wrong is logged."""
    _session_log(HELPER_STARTED)
    try:
        return _run_session(job_file)
    except Exception:  # noqa: BLE001 - it has no window; the launcher shows the log
        _session_log("failed:\n" + traceback.format_exc())
        return HELPER_FAILED


def _run_session(job_file: Path) -> int:
    """Swap the patch in, run the game, put the original back."""
    from . import patch
    from .runner import game_process_running, wait_for_game_exit

    job = json.loads(job_file.read_text(encoding="utf-8"))
    job_file.unlink(missing_ok=True)
    game_dir, exe = Path(job["game_dir"]), Path(job["exe"])
    info = patch.PatchInfo(Path(job["patch"]), job["sha256"])
    if patch.sha256(info.path) != info.sha256:
        _session_log("the patch file changed since the launcher checked it")
        return PATCH_CHANGED
    env = dict(os.environ)
    env.update(job["env"])
    env = _clean_child_env(env)
    patch.apply(game_dir, info, job["server"])
    _session_log(f"patch in place in {game_dir}, server {job['server']}")
    try:
        cmd = job.get("via") or [str(exe)]
        _session_log(f"starting {cmd}")
        code = subprocess.run(cmd, cwd=Path(cmd[0]).parent, env=env, check=False).returncode
        _session_log(f"it ended with code {code}")
        # XXMI quits once the game runs, and the game can hand over to a second process; keep
        # the patch until the game is really gone.
        if job.get("via"):
            deadline = time.monotonic() + START_GRACE
            while not game_process_running(exe.name):
                if time.monotonic() > deadline:
                    _session_log(f"{exe.name} is not running, so it was not started")
                    return GAME_NOT_STARTED
                time.sleep(0.5)
            _session_log(f"{exe.name} is running")
        wait_for_game_exit(exe.name)
        _session_log("the game ended")
        return code
    finally:
        patch.restore(game_dir)
        _session_log("original file restored")


def helper_main(argv: list[str]) -> int | None:
    """Handle the helper arguments; None when argv is a normal launcher start."""
    if len(argv) >= 3 and argv[1] == SESSION_ARG:
        return run_session(Path(argv[2]))
    if len(argv) >= 3 and argv[1] == RESTORE_ARG:
        from . import patch

        patch.restore(Path(argv[2]))
        return 0
    return None
