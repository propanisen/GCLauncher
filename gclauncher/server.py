"""Server status probe using the Grasscutter `/status/server` endpoint."""

from __future__ import annotations

import json
import time
import urllib.request
from dataclasses import dataclass

from .i18n import tr
from .config import Server


@dataclass
class Status:
    online: bool
    latency_ms: int = 0
    version: str = ""
    players: int = 0
    max_players: int = -1
    error: str = ""

    def describe(self, game: str = "") -> str:
        """One line for the player; the server's game version is left out if it is the same as game."""
        if not self.online:
            return tr("offline ({error})").format(error=self.error) if self.error else tr("offline")
        if self.max_players >= 0:
            text = tr("Online · {players}/{cap} players · {ms} ms").format(
                players=self.players, cap=self.max_players, ms=self.latency_ms)
        elif self.players == 1:
            text = tr("Online · 1 player · {ms} ms").format(ms=self.latency_ms)
        else:
            text = tr("Online · {players} players · {ms} ms").format(players=self.players, ms=self.latency_ms)
        return text + (" · " + tr("game {version}").format(version=self.version) if self.version and self.version != game else "")


def probe(server: Server, timeout: float = 3.0) -> Status:
    url = server.base_url + "/status/server"
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            body = r.read()
        ms = int((time.perf_counter() - t0) * 1000)
    except Exception as e:  # noqa: BLE001 - any failure means offline
        reason = getattr(e, "reason", None) or e
        return Status(False, error=str(reason)[:60])
    try:
        st = json.loads(body).get("status", {})
    except ValueError:
        return Status(True, ms)
    return Status(True, ms, str(st.get("version", "")), int(st.get("playerCount", 0)),
                  int(st.get("maxPlayer", -1)))
