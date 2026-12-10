"""Read the icon out of the user's own game executable (a Windows PE file).

The launcher shows it on the server tiles. It is read at run time from the game the user has
installed and cached next to the launcher's other cache files; nothing of it ships with the
launcher. Pure Python, so it works the same on Linux and Windows.
"""

from __future__ import annotations

import struct
from pathlib import Path

from . import paths

RT_ICON, RT_GROUP_ICON = 3, 14
CACHE = paths.CACHE_DIR / "game-icon.png"


class _PE:
    def __init__(self, data: bytes):
        self.d = data
        pe = struct.unpack_from("<I", data, 0x3C)[0]
        if data[pe:pe + 4] != b"PE\0\0":
            raise ValueError("not a PE file")
        sections, opt_size = struct.unpack_from("<H", data, pe + 6)[0], struct.unpack_from("<H", data, pe + 20)[0]
        opt = pe + 24
        magic = struct.unpack_from("<H", data, opt)[0]
        dirs = opt + (96 if magic == 0x10B else 112)
        self.res_rva = struct.unpack_from("<I", data, dirs + 2 * 8)[0]
        self.sections = []
        for i in range(sections):
            s = opt + opt_size + 40 * i
            vsize, va, raw_size, raw = struct.unpack_from("<IIII", data, s + 8)
            self.sections.append((va, max(vsize, raw_size), raw))
        if not self.res_rva:
            raise ValueError("no resources")
        self.res = self.offset(self.res_rva)

    def offset(self, rva: int) -> int:
        for va, size, raw in self.sections:
            if va <= rva < va + size:
                return raw + rva - va
        raise ValueError("address outside the file")

    def entries(self, at: int) -> list[tuple[int, int]]:
        """(id, offset) of a resource directory; named entries get id -1."""
        named, ids = struct.unpack_from("<HH", self.d, self.res + at + 12)
        out = []
        for i in range(named + ids):
            name, off = struct.unpack_from("<II", self.d, self.res + at + 16 + 8 * i)
            out.append((-1 if name & 0x80000000 else name, off))
        return out

    def first_leaf(self, off: int) -> bytes:
        """Follow the first entry down to the data."""
        while off & 0x80000000:
            off = self.entries(off & 0x7FFFFFFF)[0][1]
        rva, size = struct.unpack_from("<II", self.d, self.res + off)
        start = self.offset(rva)
        return self.d[start:start + size]

    def type_dir(self, rtype: int) -> int | None:
        return next((off for rid, off in self.entries(0) if rid == rtype), None)


def icon_bytes(exe: Path) -> bytes:
    """The largest icon as PNG bytes or as a one-image .ico file."""
    pe = _PE(exe.read_bytes())
    group_dir, icon_dir = pe.type_dir(RT_GROUP_ICON), pe.type_dir(RT_ICON)
    if group_dir is None or icon_dir is None:
        raise ValueError("the program has no icon")
    group = pe.first_leaf(group_dir)
    count = struct.unpack_from("<H", group, 4)[0]
    best = None
    for i in range(count):
        w, h, colors, _r, planes, bits, size, icon_id = struct.unpack_from("<BBBBHHIH", group, 6 + 14 * i)
        key = ((w or 256) * (h or 256), bits)
        if best is None or key > best[0]:
            best = (key, (w, h, colors, planes, bits, icon_id))
    if best is None:
        raise ValueError("empty icon group")
    w, h, colors, planes, bits, icon_id = best[1]
    leaf = next((off for rid, off in pe.entries(icon_dir & 0x7FFFFFFF) if rid == icon_id), None)
    if leaf is None:
        raise ValueError("icon image missing")
    data = pe.first_leaf(leaf)
    if data.startswith(b"\x89PNG"):
        return data
    head = struct.pack("<HHH", 0, 1, 1) + struct.pack("<BBBBHHII", w, h, colors, 0, planes, bits, len(data), 22)
    return head + data


def cached_icon(exe: Path | None) -> Path | None:
    """The game's icon as a PNG file in the cache, extracted once per game exe."""
    if not exe or not exe.is_file():
        return None
    stamp = CACHE.with_suffix(".src")
    key = f"{exe}|{exe.stat().st_size}|{int(exe.stat().st_mtime)}"
    if CACHE.is_file() and stamp.is_file() and stamp.read_text(encoding="utf-8") == key:
        return CACHE
    try:
        data = icon_bytes(exe)
    except (OSError, ValueError, struct.error):
        return None
    from PySide6.QtGui import QImage  # only the image conversion needs Qt
    img = QImage.fromData(data)
    if img.isNull():
        return None
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    img.save(str(CACHE), "PNG")
    stamp.write_text(key, encoding="utf-8")
    return CACHE
