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

    def describe(self) -> str:
        if not self.online:
            return tr("offline ({error})").format(error=self.error) if self.error else tr("offline")
        parts = [tr("online · {ms} ms").format(ms=self.latency_ms)]
        if self.version:
            parts.append(tr("game {version}").format(version=self.version))
        cap = "∞" if self.max_players < 0 else str(self.max_players)
        parts.append(tr("{players}/{cap} players").format(players=self.players, cap=cap))
        return " · ".join(parts)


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
