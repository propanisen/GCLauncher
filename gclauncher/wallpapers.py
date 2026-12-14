"""Changing backgrounds from Konachan.

Every launcher start shows the next saved picture and fetches one new random picture tagged
genshin_impact. At most KEEP pictures are kept; a new one replaces the oldest. Without internet
the saved ones keep rotating, and with none saved the bundled background is shown.

Safe mode (the default) asks konachan.net, which has only pictures rated safe, asks for
rating:safe and also skips pictures tagged as revealing (SUGGESTIVE). With NSFW allowed in the settings, konachan.com is used without a rating filter.
"""

from __future__ import annotations

import json
import threading
import time
import urllib.parse
from dataclasses import asdict, dataclass
from pathlib import Path

from . import archives, paths, updater

DIR = paths.CACHE_DIR / "backgrounds"
INDEX = DIR / "index.json"
KEEP = 10
TAG = "genshin_impact"
MIN_WIDTH = 1920
# 2: pictures in full size. Version 1 kept Konachan's ~1500 px samples, which look blurry on
# large or HiDPI screens; those are dropped once.
VERSION = 2
# Konachan's "safe" still allows revealing pictures; in safe mode these tags are skipped too.
SUGGESTIVE = {
    "ass", "bikini", "bottomless", "bra", "breasts", "cameltoe", "cleavage", "erect_nipples",
    "lingerie", "naked", "nipples", "nude", "pantsu", "panties", "pantyhose", "see_through",
    "skirt_lift", "swimsuit", "thighhighs", "topless", "underboob", "underwear", "bathing", "bed",
    "barefoot", "feet", "garter_belt", "wet", "towel", "loli", "shota", "bondage", "leotard",
    "bare_back", "backless", "no_bra", "sideboob", "undressing", "lying",
}


@dataclass
class Picture:
    id: int
    file: str        # file name inside DIR
    page: str        # the picture's page on Konachan
    rating: str      # s, q or e
    fetched: float   # time.time() when saved


def _load() -> dict:
    try:
        data = json.loads(INDEX.read_text(encoding="utf-8"))
        data["pictures"] = [Picture(**p) for p in data.get("pictures", [])]
    except (OSError, ValueError, TypeError):
        return {"pictures": [], "shown": -1, "version": VERSION}
    if data.get("version") != VERSION:
        for p in data["pictures"]:
            (DIR / p.file).unlink(missing_ok=True)
        data = {"pictures": [], "shown": -1, "version": VERSION}
        _save(data)
    return data


def _save(data: dict) -> None:
    DIR.mkdir(parents=True, exist_ok=True)
    out = dict(data, pictures=[asdict(p) for p in data["pictures"]], version=VERSION)
    INDEX.write_text(json.dumps(out, indent=1), encoding="utf-8")


def saved(nsfw: bool) -> list[Picture]:
    """Pictures on disk that fit the current setting, oldest first."""
    return [p for p in _load()["pictures"]
            if (DIR / p.file).is_file() and (nsfw or p.rating == "s")]


def next_saved(nsfw: bool) -> Picture | None:
    """The saved picture after the one shown last time (and remember it)."""
    data = _load()
    pics = saved(nsfw)
    if not pics:
        return None
    ids = [p.id for p in pics]
    last = data.get("shown", -1)
    pick = pics[(ids.index(last) + 1) % len(pics)] if last in ids else pics[-1]
    data["shown"] = pick.id
    _save(data)
    return pick


def mark_shown(pic: Picture) -> None:
    data = _load()
    data["shown"] = pic.id
    _save(data)


def _api(nsfw: bool) -> str:
    host = "konachan.com" if nsfw else "konachan.net"
    tags = f"{TAG} order:random" + ("" if nsfw else " rating:safe")
    return f"https://{host}/post.json?limit=40&tags={urllib.parse.quote(tags)}"


def _image_url(post: dict) -> str:
    # The full-size JPEG: the ~1500 px sample looks blurry on large or HiDPI screens.
    return post.get("jpeg_url") or post.get("file_url") or ""


_fetching = threading.Lock()


def fetch_new(nsfw: bool, only_first: bool = False) -> Picture | None:
    """Download one new landscape picture; drops the oldest beyond KEEP. None if nothing new.

    One download at a time. only_first: a saved picture will do, such as the one the setup
    assistant's download has just finished.
    """
    with _fetching:
        if only_first and (have := saved(nsfw)):
            return have[-1]
        return _fetch_new(nsfw)


def _fetch_new(nsfw: bool) -> Picture | None:
    posts = json.loads(updater._get(_api(nsfw), timeout=20))
    data = _load()
    have = {p.id for p in data["pictures"]}
    host = "konachan.com" if nsfw else "konachan.net"
    for post in posts:
        w, h = post.get("width") or 0, post.get("height") or 0
        if post.get("id") in have or w < MIN_WIDTH or w < h * 1.3:
            continue
        if not nsfw and (post.get("rating") != "s"
                         or SUGGESTIVE & set((post.get("tags") or "").split())):
            continue
        url = _image_url(post)
        if not url:
            continue
        ext = Path(urllib.parse.urlparse(url).path).suffix.lower() or ".jpg"
        name = f"{post['id']}{ext if ext in ('.jpg', '.jpeg', '.png', '.webp') else '.jpg'}"
        part = DIR / (name + ".part")
        archives.fetch(url, part)
        part.replace(DIR / name)
        pic = Picture(post["id"], name, f"https://{host}/post/show/{post['id']}",
                      post.get("rating", "s"), time.time())
        data["pictures"].append(pic)
        data["pictures"].sort(key=lambda p: p.fetched)
        while len(data["pictures"]) > KEEP:
            old = data["pictures"].pop(0)
            (DIR / old.file).unlink(missing_ok=True)
        _save(data)
        return pic
    return None


def clear() -> None:
    """Remove every saved picture (e.g. after turning NSFW off)."""
    for p in _load()["pictures"]:
        (DIR / p.file).unlink(missing_ok=True)
    _save({"pictures": [], "shown": -1, "version": VERSION})


def path(pic: Picture) -> Path:
    return DIR / pic.file
