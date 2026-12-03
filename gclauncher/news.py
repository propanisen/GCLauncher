"""Release news for the main window.

The news box lists the latest releases of the server (Grasscutter) and of this launcher, taken
from their GitHub releases. The last good answer is cached, so the box still shows something
when GitHub cannot be reached.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass

from . import paths, updater

SERVER_REPO = "propanisen/Grasscutter"
SOURCES = (("Server", SERVER_REPO), ("Launcher", updater.LAUNCHER_REPO))
CACHE = paths.CACHE_DIR / "news.json"
PER_SOURCE = 5


@dataclass
class NewsItem:
    source: str   # "Server" or "Launcher"
    title: str
    date: str     # YYYY-MM-DD
    url: str
    summary: str  # a short plain-text excerpt of the release notes


def summarize(body: str, limit: int = 120) -> str:
    """The first bullet points of Markdown release notes as one plain line."""
    parts = []
    for line in (body or "").splitlines():
        line = line.strip()
        if not line.startswith(("- ", "* ")):
            continue
        text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", line[2:])
        text = text.replace("**", "").replace("`", "")
        # Keep the bold lead sentence of an entry when there is one.
        text = re.split(r"(?<=[.!?])\s", text, maxsplit=1)[0]
        parts.append(text)
        if sum(len(p) for p in parts) >= limit:
            break
    joined = " · ".join(parts)
    return joined if len(joined) <= limit else joined[: limit - 1].rstrip() + "…"


def parse_releases(source: str, releases: list[dict], product: str = "") -> list[NewsItem]:
    items = []
    for rel in releases:
        if rel.get("draft"):
            continue
        tag = rel.get("tag_name", "")
        name = rel.get("name") or tag
        if name == tag and product:
            name = f"{product} {tag}"
        items.append(NewsItem(
            source=source,
            title=name if tag in name else f"{tag} – {name}",
            date=(rel.get("published_at") or rel.get("created_at") or "")[:10],
            url=rel.get("html_url", ""),
            summary=summarize(rel.get("body", "")),
        ))
    return items


def fetch() -> list[NewsItem]:
    """Newest first. Falls back to the cache, then to an empty list; never raises."""
    items: list[NewsItem] = []
    failed = False
    for source, repo in SOURCES:
        try:
            raw = updater._get(f"https://api.github.com/repos/{repo}/releases?per_page={PER_SOURCE}")
            items += parse_releases(source, json.loads(raw), repo.split("/")[-1])
        except Exception:  # noqa: BLE001 - offline, rate limit, bad JSON
            failed = True
    if items and not failed:
        items.sort(key=lambda i: i.date, reverse=True)
        try:
            CACHE.write_text(json.dumps([asdict(i) for i in items]), encoding="utf-8")
        except OSError:
            pass
        return items
    cached = cached_news()
    return cached if cached else sorted(items, key=lambda i: i.date, reverse=True)


def cached_news() -> list[NewsItem]:
    try:
        return [NewsItem(**d) for d in json.loads(CACHE.read_text(encoding="utf-8"))]
    except (OSError, ValueError, TypeError):
        return []


def pick(items: list[NewsItem], count: int = 4) -> list[NewsItem]:
    """The newest items, but always the newest one of every source, newest first."""
    chosen: list[NewsItem] = []
    for source, _repo in SOURCES:
        first = next((i for i in items if i.source == source), None)
        if first:
            chosen.append(first)
    for i in items:
        if len(chosen) >= count:
            break
        if i not in chosen:
            chosen.append(i)
    return sorted(chosen[:count], key=lambda i: i.date, reverse=True)
