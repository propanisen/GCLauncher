"""The saves (accounts, characters, world) of the servers on this PC: one MongoDB database each.

Lists, copies and deletes them with a few commands over MongoDB's own protocol (OP_MSG), so no
driver is needed. saves.json remembers what the database does not know: the name to show, the game
version that last wrote it and when it was last used. Every function that needs MongoDB starts it
if necessary and stops it again. Only databases named grasscutter* are ever touched.
"""

from __future__ import annotations

import json
import re
import socket
import struct
import threading
import time
from dataclasses import dataclass

from . import mongodb, paths, updater

RECORDS = paths.DATA_DIR / "saves.json"
PREFIX = "grasscutter"
_lock = threading.RLock()


class SaveError(RuntimeError):
    pass


@dataclass
class Save:
    database: str
    name: str
    version: str  # game version that last wrote it, "" if unknown
    accounts: int
    last: str  # date of the last start, "" if unknown


# -- records --------------------------------------------------------------------------------------

def records() -> dict[str, dict]:
    try:
        data = json.loads(RECORDS.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def note(database: str, **values: str) -> None:
    """Remember name, version or last for a save; other values stay."""
    with _lock:
        data = records()
        data.setdefault(database, {}).update(values)
        RECORDS.parent.mkdir(parents=True, exist_ok=True)
        tmp = RECORDS.with_suffix(".part")
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        tmp.replace(RECORDS)


def _forget(database: str) -> None:
    with _lock:
        data = records()
        if data.pop(database, None) is not None:
            RECORDS.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def newer(a: str, b: str) -> bool:
    """Whether game version a is newer than b (False if one is unknown)."""
    return bool(a and b) and updater._ver_tuple(a) > updater._ver_tuple(b)


# -- the protocol ---------------------------------------------------------------------------------

def _encode(doc: dict) -> bytes:
    out = b""
    for key, v in doc.items():
        k = key.encode() + b"\0"
        if isinstance(v, bool):
            out += b"\x08" + k + (b"\1" if v else b"\0")
        elif isinstance(v, int):
            out += b"\x10" + k + struct.pack("<i", v)
        elif isinstance(v, str):
            s = v.encode() + b"\0"
            out += b"\x02" + k + struct.pack("<i", len(s)) + s
        elif isinstance(v, dict):
            out += b"\x03" + k + _encode(v)
        elif isinstance(v, list):
            out += b"\x04" + k + _encode({str(i): x for i, x in enumerate(v)})
        else:
            raise TypeError(type(v))
    return struct.pack("<i", len(out) + 5) + out + b"\0"


_FIXED = {0x07: 12, 0x09: 8, 0x11: 8, 0x13: 16}  # ObjectId, date, timestamp, decimal: not needed


def _decode(b: bytes, i: int = 0, array: bool = False):
    end = i + struct.unpack_from("<i", b, i)[0] - 1
    i += 4
    out = {}
    while i < end:
        kind = b[i]
        z = b.index(0, i + 1)
        key, i = b[i + 1:z].decode(), z + 1
        v = None
        if kind == 0x01:
            v, i = struct.unpack_from("<d", b, i)[0], i + 8
        elif kind == 0x02:
            n = struct.unpack_from("<i", b, i)[0]
            v, i = b[i + 4:i + 3 + n].decode("utf-8", "replace"), i + 4 + n
        elif kind in (0x03, 0x04):
            v = _decode(b, i, kind == 0x04)
            i += struct.unpack_from("<i", b, i)[0]
        elif kind == 0x05:
            i += 5 + struct.unpack_from("<i", b, i)[0]
        elif kind == 0x08:
            v, i = bool(b[i]), i + 1
        elif kind == 0x10:
            v, i = struct.unpack_from("<i", b, i)[0], i + 4
        elif kind == 0x12:
            v, i = struct.unpack_from("<q", b, i)[0], i + 8
        elif kind in _FIXED:
            i += _FIXED[kind]
        elif kind != 0x0A:
            raise SaveError(f"unexpected answer from MongoDB (type {kind})")
        out[key] = v
    return list(out.values()) if array else out


class _Client:
    def __init__(self):
        self.sock = socket.create_connection((mongodb.HOST, mongodb.PORT), timeout=60)

    def close(self):
        self.sock.close()

    def _read(self, n: int) -> bytes:
        out = b""
        while len(out) < n:
            part = self.sock.recv(n - len(out))
            if not part:
                raise SaveError("MongoDB closed the connection")
            out += part
        return out

    def run(self, database: str, command: dict) -> dict:
        body = struct.pack("<iB", 0, 0) + _encode({**command, "$db": database})
        self.sock.sendall(struct.pack("<iiii", len(body) + 16, 1, 0, 2013) + body)
        size = struct.unpack("<i", self._read(4))[0]
        answer = _decode(self._read(size - 4), 12 + 4 + 1)
        if not answer.get("ok"):
            raise SaveError(str(answer.get("errmsg") or "MongoDB refused the command"))
        return answer

    def databases(self) -> list[str]:
        found = self.run("admin", {"listDatabases": 1, "nameOnly": True})["databases"]
        return [d["name"] for d in found if d["name"].startswith(PREFIX)]

    def collections(self, database: str) -> list[str]:
        cursor = self.run(database, {"listCollections": 1, "nameOnly": True, "cursor": {"batchSize": 10000}})
        return [c["name"] for c in cursor["cursor"]["firstBatch"]
                if c.get("type", "collection") == "collection" and not c["name"].startswith("system.")]

    def count(self, database: str, collection: str) -> int:
        return int(self.run(database, {"count": collection})["n"])


class _Session:
    """MongoDB for a moment: used as it is when it runs, else started and stopped again."""

    def __enter__(self) -> _Client:
        _lock.acquire()
        self.mongo = mongodb.Mongo()
        try:
            self.mongo.start()
            self.client = _Client()
        except (OSError, mongodb.MongoError) as e:
            self.mongo.stop()
            _lock.release()
            raise SaveError(str(e)) from e
        return self.client

    def __exit__(self, *_):
        try:
            self.client.close()
            self.mongo.stop()
        finally:
            _lock.release()


# -- what the launcher does with them -------------------------------------------------------------

def available() -> bool:
    """Whether there can be saves: MongoDB runs, or it is here with data."""
    return mongodb.answers() or bool(mongodb.mongod_path() and mongodb.DATA.is_dir()
                                     and any(mongodb.DATA.iterdir()))


def listing() -> list[Save]:
    """All saves on this PC, last used first."""
    if not available():
        return []
    known = records()
    with _Session() as c:
        out = []
        for db in c.databases():
            info = known.get(db, {})
            out.append(Save(db, info.get("name") or db, info.get("version", ""), c.count(db, "accounts"),
                            info.get("last", "")))
    return sorted(out, key=lambda s: (s.last, s.accounts), reverse=True)


def free_name(slug: str) -> str:
    """A database name no save uses, so a new server never picks up an old world."""
    base = f"{PREFIX}_{re.sub(r'[^a-z0-9]+', '_', slug.lower()).strip('_') or 'server'}"
    taken = set(records())
    if available():
        with _Session() as c:
            taken |= set(c.databases())
    name, n = base, 2
    while name in taken:
        name, n = f"{base}_{n}", n + 1
    return name


def copy(source: str, target: str, name: str) -> None:
    """Copy a whole save to a new database; the source is only read."""
    if not (source.startswith(PREFIX) and target.startswith(PREFIX)):
        raise SaveError("not a save of a Grasscutter server")
    with _Session() as c:
        if target in c.databases():
            raise SaveError(f"{target} exists already")
        try:
            for coll in c.collections(source):
                n = c.count(source, coll)
                if not n:
                    continue
                c.run(source, {"aggregate": coll, "pipeline": [{"$out": {"db": target, "coll": coll}}],
                               "cursor": {}})
                if c.count(target, coll) != n:
                    raise SaveError(f"the copy of {coll} is not complete")
        except (SaveError, OSError):
            c.run(target, {"dropDatabase": 1})
            raise
    old = records().get(source, {})
    note(target, name=name, version=old.get("version", ""), last=old.get("last", ""))


def delete(database: str) -> None:
    if not database.startswith(PREFIX):
        raise SaveError("not a save of a Grasscutter server")
    if available():
        with _Session() as c:
            c.run(database, {"dropDatabase": 1})
    _forget(database)


def started(database: str, name: str, version: str) -> None:
    note(database, name=name, last=time.strftime("%Y-%m-%d"), **({"version": version} if version else {}))
