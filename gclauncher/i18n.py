"""Translations of the launcher's own texts.

The texts in the code are English. Each other language has a file locales/<code>.json that maps
an English text to its translation; a text that is missing there stays English. Texts with
{placeholders} are translated as a whole and filled in afterwards with str.format, so a
translation can move the placeholders around.

The languages are the 15 that the game itself offers. "auto" follows the system language.
"""

from __future__ import annotations

import json
import locale
import os
import re
from pathlib import Path

LOCALES = Path(__file__).parent / "locales"

# Code -> the language's own name, in the order the game lists them.
LANGUAGES = {
    "zh_CN": "简体中文",
    "zh_TW": "繁體中文",
    "en": "English",
    "ja": "日本語",
    "ko": "한국어",
    "es": "Español",
    "fr": "Français",
    "ru": "Русский",
    "th": "ภาษาไทย",
    "vi": "Tiếng Việt",
    "de": "Deutsch",
    "id": "Bahasa Indonesia",
    "pt": "Português",
    "tr": "Türkçe",
    "it": "Italiano",
}

_catalog: dict[str, str] = {}
_current = "en"


def tr(text: str) -> str:
    """The text in the current language (English if there is no translation)."""
    return _catalog.get(text, text)


def N_(text: str) -> str:  # noqa: N802 - the usual name for "translated later"
    """Marks a text for translation where it is defined (module constants); tr() it when shown."""
    return text


def system_language() -> str:
    """The closest of LANGUAGES to the system's language, else English."""
    name = ""
    for var in ("LC_ALL", "LC_MESSAGES", "LANG", "LANGUAGE"):
        if os.environ.get(var):
            name = os.environ[var].split(":")[0]
            break
    if not name:
        try:
            from PySide6.QtCore import QLocale  # Windows has no LANG
            name = QLocale.system().name()
        except Exception:  # noqa: BLE001
            name = locale.getlocale()[0] or ""
    name = name.split(".")[0].replace("-", "_")
    if name.startswith("zh"):
        return "zh_TW" if any(r in name for r in ("TW", "HK", "MO", "Hant")) else "zh_CN"
    short = name[:2].lower()
    return short if short in LANGUAGES else "en"


def set_language(code: str) -> str:
    """Load a language ("auto" = the system's); returns the code in use."""
    global _catalog, _current
    if code in ("", "auto") or code not in LANGUAGES:
        code = system_language()
    _catalog = {}
    if code != "en":
        try:
            _catalog = json.loads((LOCALES / f"{code}.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            _catalog = {}
    _current = code
    return code


def date(iso: str, year: bool = True) -> str:
    """2026-12-27 the way the launcher's language writes it, with or without the year."""
    from PySide6.QtCore import QDate, QLocale
    day = QDate.fromString(iso, "yyyy-MM-dd")
    if not day.isValid():
        return iso
    loc = QLocale(_current)
    form = loc.dateFormat(QLocale.ShortFormat)
    if year:
        form = re.sub("y+", "yyyy", form)
    else:
        form = re.sub(r"^y+\W*|\W*y+$", "", form) + ("." if _current == "de" else "")
    return loc.toString(day, form)


def current() -> str:
    return _current
