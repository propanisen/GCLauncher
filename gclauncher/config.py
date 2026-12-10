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
"""

from __future__ import annotations

import configparser
from dataclasses import dataclass
from pathlib import Path

from . import paths

SERVER_PREFIX = "server."
DEFAULTS = {
    "game_dir": "",
    "active_server": "",
    "proton": "",  # empty = auto (dwproton if installed, else GE-Proton)
    "prefix": str(paths.DEFAULT_PREFIX),
    "patch_source": "release",  # release | file
    "patch_file": "",
    "background": "",
    "browser_redirect": "1",  # in-game browser pages go to the server (see browser_proxy)
}


@dataclass
class Server:
    name: str
    host: str
    port: int = 8088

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
                out.append(Server(sec[len(SERVER_PREFIX):], s.get("host", "127.0.0.1"), port))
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

    def remove_server(self, name: str) -> None:
        self._cp.remove_section(SERVER_PREFIX + name)
        if self.get("active_server") == name:
            self.set("active_server", "")

    # -- persistence -------------------------------------------------------------
    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        with tmp.open("w", encoding="utf-8") as f:
            self._cp.write(f)
        tmp.replace(self.path)
