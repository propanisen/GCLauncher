"""Release news for the main window.

The news box lists the latest releases of the server (Grasscutter), of the Android app and of
this launcher, taken from their GitHub releases. A project without releases shows its latest
commits instead. The last good answer is cached, so the box still shows something when GitHub
cannot be reached.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass

from . import paths, updater

SERVER_REPO = "propanisen/Grasscutter"
ANDROID_REPO = "propanisen/Grasscutter-Android"
SOURCES = (("Server", SERVER_REPO), ("Android", ANDROID_REPO), ("Launcher", updater.LAUNCHER_REPO))
CACHE = paths.CACHE_DIR / "news.json"
PER_SOURCE = 5
STORY_URL = f"https://raw.githubusercontent.com/{SERVER_REPO}/main/docs/story.md"
STATUS_PAGE = f"https://github.com/{SERVER_REPO}/blob/main/docs/status.md"
STORY_CACHE = paths.CACHE_DIR / "story.txt"
_STORY_LINE = re.compile(r"Main story works up to:\s*\*\*(.+?)\*\*")


@dataclass
class NewsItem:
    source: str   # "Server", "Android" or "Launcher"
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


# Commits that only touch docs or merge branches are not news.
_NOT_NEWS = ("Merge ", "README", "Docs", "docs:", "Readme")


def parse_commits(source: str, commits: list[dict]) -> list[NewsItem]:
    """Commits as news: the subject is the title, the body's bullet points the summary."""
    items = []
    for c in commits:
        message = (c.get("commit") or {}).get("message", "")
        subject, _, body = message.partition("\n")
        if not subject or subject.startswith(_NOT_NEWS):
            continue
        body = "\n".join(l for l in body.splitlines() if not l.startswith("Co-Authored-By:"))
        summary = summarize(body) or " ".join(body.split())[:120]
        items.append(NewsItem(
            source=source,
            title=subject.strip(),
            date=(((c.get("commit") or {}).get("committer") or {}).get("date") or "")[:10],
            url=c.get("html_url", ""),
            summary=summary,
        ))
    return items


def _fetch_source(source: str, repo: str) -> list[NewsItem]:
    api = f"https://api.github.com/repos/{repo}"
    releases = json.loads(updater._get(f"{api}/releases?per_page={PER_SOURCE}"))
    if releases:
        return parse_releases(source, releases, repo.split("/")[-1])
    commits = json.loads(updater._get(f"{api}/commits?per_page={PER_SOURCE * 4}"))
    return parse_commits(source, commits)[:PER_SOURCE]


def fetch() -> list[NewsItem]:
    """Newest first. Falls back to the cache, then to an empty list; never raises."""
    items: list[NewsItem] = []
    failed = False
    for source, repo in SOURCES:
        try:
            items += _fetch_source(source, repo)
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


def pick(items: list[NewsItem], count: int = 5) -> list[NewsItem]:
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


def parse_story(markdown: str) -> str:
    """The quest named in the "Main story works up to: **...**" line of docs/story.md."""
    m = _STORY_LINE.search(markdown or "")
    return m.group(1).strip().strip("\u201c\u201d\"") if m else ""


def fetch_story() -> str:
    """How far the main story is tested on the server; cached, "" if never known."""
    try:
        quest = parse_story(updater._get(STORY_URL, timeout=15).decode("utf-8", "replace"))
        if quest:
            STORY_CACHE.write_text(quest, encoding="utf-8")
            return quest
    except Exception:  # noqa: BLE001 - offline: use the last answer
        pass
    return cached_story()


def cached_story() -> str:
    try:
        return STORY_CACHE.read_text(encoding="utf-8").strip()
    except OSError:
        return ""
