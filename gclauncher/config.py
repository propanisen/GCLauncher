"""Launcher settings stored as an INI file (~/.config/gclauncher/config.ini).

Example:

    [launcher]
    game_dir = /games/Genshin Impact/7.2.0 Global
    active_server = Home
    proton = GE-Proton
    prefix = ~/.local/share/gclauncher/prefix
    patch_source = release
    patch_file =

    [server.Home]
    host = 192.168.178.30
    port = 8088

    [profile.Main]          # a saved set of the game settings (PROFILE_KEYS)
    game_dir = /games/Genshin Impact/7.2.0 Global
    ...
"""

from __future__ import annotations

import configparser
from dataclasses import dataclass
from pathlib import Path

from . import paths

SERVER_PREFIX = "server."
PROFILE_PREFIX = "profile."
DEFAULTS = {
    "game_dir": "",
    "active_server": "",
    "proton": "",  # empty = auto (dwproton if installed, else GE-Proton)
    "prefix": str(paths.DEFAULT_PREFIX),
    "patch_source": "release",  # release | file
    "patch_file": "",
    "background": "",  # own picture; empty = changing pictures (see wallpapers) or the bundled one
    "background_online": "1",  # a new picture from Konachan on every start
    "background_nsfw": "0",
    "browser_redirect": "1",  # in-game browser pages go to the server (see browser_proxy)
    "accent": "",  # colour of the launch button and highlights; empty = gold
    "active_profile": "",
    "local_server_dir": str(paths.DATA_DIR / "server"),
    "java": "java",
    "local_server_autostart": "0",  # start the local server with the launcher
    "android_mirror": "",  # folder with the Android game data the local server shares
    "setup_done": "0",
    "language": "auto",  # a code from i18n.LANGUAGES; auto = the system's language  # the first-run assistant was finished (or the setup predates it)
}

# The settings a profile switches; launcher-wide ones (background, accent, local server) stay.
PROFILE_KEYS = ("game_dir", "active_server", "proton", "prefix", "patch_source", "patch_file",
                "browser_redirect")


LOCAL_HOSTS = ("127.0.0.1", "localhost")


@dataclass
class Server:
    name: str
    host: str
    port: int = 8088
    # A server on this PC that the launcher runs: "main" for the one in local_server_dir, else
    # the folder name of a further one (see local_server.create_instance). Empty for others.
    local: str = ""

    @property
    def local_key(self) -> str:
        if self.local:
            return self.local
        # Entries made before there were several local servers: the one at 127.0.0.1:8088.
        return "main" if self.host in LOCAL_HOSTS and self.port == 8088 else ""

    @property
    def address(self) -> str:
        return f"{self.host}:{self.port}"

    @property
    def base_url(self) -> str:
        return f"http://{self.host}:{self.port}"


class Config:
    def __init__(self, path: Path = paths.CONFIG_FILE):
        self.path = path
        self._cp = configparser.ConfigParser(interpolation=None)
        self._cp.optionxform = str  # keep key case
        if path.exists():
            self._cp.read(path, encoding="utf-8")
        if not self._cp.has_section("launcher"):
            self._cp.add_section("launcher")
        for k, v in DEFAULTS.items():
            self._cp["launcher"].setdefault(k, v)

    # -- generic launcher settings -------------------------------------------
    def get(self, key: str) -> str:
        return self._cp["launcher"].get(key, DEFAULTS.get(key, ""))

    def set(self, key: str, value: str) -> None:
        self._cp["launcher"][key] = value

    @property
    def game_dir(self) -> Path | None:
        v = self.get("game_dir")
        return Path(v).expanduser() if v else None

    @property
    def prefix(self) -> Path:
        return Path(self.get("prefix") or paths.DEFAULT_PREFIX).expanduser()

    # -- servers ---------------------------------------------------------------
    def servers(self) -> list[Server]:
        out = []
        for sec in self._cp.sections():
            if sec.startswith(SERVER_PREFIX):
                s = self._cp[sec]
                try:
                    port = int(s.get("port", "8088"))
                except ValueError:
                    port = 8088
                out.append(Server(sec[len(SERVER_PREFIX):], s.get("host", "127.0.0.1"), port,
                                  s.get("local", "")))
        return out

    def server(self, name: str) -> Server | None:
        return next((s for s in self.servers() if s.name == name), None)

    def active_server(self) -> Server | None:
        return self.server(self.get("active_server")) or next(iter(self.servers()), None)

    def save_server(self, server: Server, old_name: str | None = None) -> None:
        if old_name and old_name != server.name:
            self._cp.remove_section(SERVER_PREFIX + old_name)
        sec = SERVER_PREFIX + server.name
        if not self._cp.has_section(sec):
            self._cp.add_section(sec)
        self._cp[sec]["host"] = server.host
        self._cp[sec]["port"] = str(server.port)
        if server.local:
            self._cp[sec]["local"] = server.local
        else:
            self._cp.remove_option(sec, "local")

    def remove_server(self, name: str) -> None:
        self._cp.remove_section(SERVER_PREFIX + name)
        if self.get("active_server") == name:
            self.set("active_server", "")

    # -- profiles ------------------------------------------------------------------
    # A profile is a saved copy of PROFILE_KEYS. The [launcher] section always holds the values
    # in use; save() copies them into the active profile, so it never goes stale.
    def profiles(self) -> list[str]:
        return [sec[len(PROFILE_PREFIX):] for sec in self._cp.sections()
                if sec.startswith(PROFILE_PREFIX)]

    def active_profile(self) -> str:
        name = self.get("active_profile")
        return name if name in self.profiles() else ""

    def save_profile(self, name: str) -> None:
        """Store the current settings as profile `name` and make it the active one."""
        sec = PROFILE_PREFIX + name
        if not self._cp.has_section(sec):
            self._cp.add_section(sec)
        for k in PROFILE_KEYS:
            self._cp[sec][k] = self.get(k)
        self.set("active_profile", name)

    def switch_profile(self, name: str) -> None:
        sec = PROFILE_PREFIX + name
        if not self._cp.has_section(sec):
            raise KeyError(name)
        current = self.active_profile()
        if current:
            self.save_profile(current)
        for k in PROFILE_KEYS:
            self.set(k, self._cp[sec].get(k, DEFAULTS.get(k, "")))
        self.set("active_profile", name)

    def rename_profile(self, old: str, new: str) -> None:
        if old == new or not self._cp.has_section(PROFILE_PREFIX + old):
            return
        values = dict(self._cp[PROFILE_PREFIX + old])
        self._cp.remove_section(PROFILE_PREFIX + old)
        self._cp[PROFILE_PREFIX + new] = values
        if self.get("active_profile") == old:
            self.set("active_profile", new)

    def remove_profile(self, name: str) -> None:
        self._cp.remove_section(PROFILE_PREFIX + name)
        if self.get("active_profile") == name:
            self.set("active_profile", "")

    # -- persistence -------------------------------------------------------------
    def save(self) -> None:
        if self.active_profile():
            self.save_profile(self.active_profile())
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        with tmp.open("w", encoding="utf-8") as f:
            self._cp.write(f)
        tmp.replace(self.path)
