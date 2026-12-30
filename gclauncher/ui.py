"""Qt user interface.

Layout follows the usual game-launcher pattern: a full-window background picture, a rail on the
left with the saved servers and the settings button, a headline with the game version and how
far the story works, a news card with tabs, links to the projects on the right, a status card
and a large Start Game button with a quick-actions menu. Settings and the setup assistant open
as dark panels over the dimmed window.
"""

from __future__ import annotations

import configparser
import html
import os
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PySide6.QtCore import QByteArray, QLibraryInfo, QObject, QPointF, QRectF, QSize, Qt, QTimer, QTranslator, QUrl, Signal, Slot
from PySide6.QtGui import (QColor, QCursor, QDesktopServices, QFont, QFontMetrics, QIcon, QLinearGradient,
                           QPainter, QPainterPath, QPalette, QPen, QPixmap, QTextLayout)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QCheckBox, QColorDialog, QComboBox, QDialog, QFileDialog, QFormLayout,
    QFrame, QGridLayout, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QMainWindow, QMenu, QMessageBox, QPlainTextEdit, QProgressBar, QPushButton, QScrollArea, QSpinBox,
    QProgressDialog, QStackedWidget, QToolButton, QVBoxLayout, QWidget,
)
from shiboken6 import isValid

from . import (APP_NAME, PATCH_REPO, __version__, android_mirror, backup, browser_proxy, dotnet, editor_package, elevation, exe_icon,
               java_runtime, local_server, mods, mongodb, news, paths, patch, runner, saves, server, updater, wallpapers,
               windows_hotfix)
from .config import Config, Server, split_address
from . import i18n
from .i18n import N_, tr

REPO_URL = f"https://github.com/{updater.LAUNCHER_REPO}"
ANDROID_MIRROR_GUIDE = f"https://github.com/{news.ANDROID_REPO}/blob/main/server-mirror/README.md"

# Colours of the dark panels (settings, setup assistant, small dialogs).
PANEL = "#161a36"
PANEL_NAV = "#1f2550"
INK = "#eef0fa"          # text and icons on the panels
MUTED = "#9aa0bb"
FIELD = "#0e1129"
FIELD_LINE = "#39407a"

# Accent colours to pick from (Settings -> General); any other #rrggbb works through config.ini.
ACCENTS = {
    N_("Gold"): "#ffcb4d", N_("Sky"): "#6cc4ff", N_("Mint"): "#5fd6a4", N_("Rose"): "#ff8fb1",
    N_("Lavender"): "#b49cff", N_("Coral"): "#ff9a6b",
}
DEFAULT_ACCENT = ACCENTS["Gold"]

# The projects linked on the right side of the main window: (icon, tooltip, url).
PROJECT_LINKS = (
    ("github", N_("Grasscutter: the server"), f"https://github.com/{news.SERVER_REPO}"),
    ("rocket", N_("GCLauncher: this launcher"), REPO_URL),
    ("phone", N_("Grasscutter-Android: the app for phones"), f"https://github.com/{news.ANDROID_REPO}"),
    ("layers", N_("Grasscutter-Resource: the resource pack"), "https://github.com/propanisen/Grasscutter-Resource"),
    ("patch", N_("hk4e-patch-universal: the client patch"), f"https://github.com/{PATCH_REPO}"),
    ("alert", N_("Report a problem"), f"https://github.com/{news.SERVER_REPO}/issues"),
)


def accent_colors(accent: str) -> tuple[str, str, str, str]:
    """(accent, darker end of the gradient, hover, text on the accent) for a #rrggbb colour."""
    c = QColor(accent or DEFAULT_ACCENT)
    if not c.isValid():
        c = QColor(DEFAULT_ACCENT)
    lum = (0.299 * c.red() + 0.587 * c.green() + 0.114 * c.blue()) / 255
    text = c.darker(420).name() if lum > 0.55 else "#ffffff"
    return c.name(), c.darker(112).name(), c.lighter(110).name(), text


def _rgba(color: str, alpha: float) -> str:
    c = QColor(color)
    return f"rgba({c.red()},{c.green()},{c.blue()},{alpha})"


def build_style(accent: str = "") -> str:
    ACCENT, ACCENT_2, ACCENT_HOVER, ON_ACCENT = accent_colors(accent)  # noqa: N806
    SOFT = _rgba(ACCENT, 0.16)  # noqa: N806
    LIGHT = QColor(ACCENT).lighter(125).name()  # noqa: N806
    return f"""
/* ---------- main window (dark, over the background picture) ---------- */
#root {{ background: #0c0f24; }}
#root QLabel {{ color: #f2f4f8; }}
#rail {{ background: rgba(10, 12, 30, 190); border-right: 1px solid rgba(255,255,255,16); }}
#rail QScrollArea, #rail QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
QLabel#raillabel {{ color: rgba(255,255,255,150); font-size: 7.5pt; font-weight: 700; }}
QLabel#railcount, QLabel#railver {{ color: rgba(255,255,255,130); font-size: 8pt; }}
QToolButton#tile {{
    border: 2px solid transparent; border-radius: 16px; background: transparent; padding: 4px 2px 3px 2px;
    color: #dfe3f5; font-size: 8pt; font-weight: 600;
}}
QToolButton#tile:hover {{ background: rgba(255,255,255,22); }}
QToolButton#tile:checked {{ border-color: {ACCENT}; background: rgba(255,255,255,26); color: #ffffff; }}
QToolButton#addtile {{
    border: 1.5px dashed rgba(255,255,255,90); border-radius: 12px; background: transparent;
}}
QToolButton#addtile:hover {{ border-color: {ACCENT}; background: rgba(255,255,255,18); }}
QToolButton#cog {{ background: rgba(255,255,255,22); border: none; border-radius: 23px; }}
QToolButton#cog:hover {{ background: rgba(255,255,255,40); }}
QLabel#kicker {{ font-size: 10.5pt; font-weight: 800; color: #ffffff; }}
QLabel#pill {{
    color: {LIGHT}; background: {SOFT}; border: 1px solid {_rgba(ACCENT, 0.55)};
    border-radius: 10px; padding: 1px 10px; font-size: 8.5pt; font-weight: 700;
}}
QLabel#headline {{ font-size: 21pt; font-weight: 800; color: #ffffff; }}
QLabel#headsub {{ font-size: 11pt; color: {LIGHT}; }}
QLabel#headsub2 {{ font-size: 9pt; color: rgba(255,255,255,170); }}
QPushButton#ghost {{
    background: rgba(0,0,0,60); color: #ffffff; border: 1.5px solid rgba(255,255,255,200);
    border-radius: 8px; padding: 6px 16px; font-weight: 700;
}}
QPushButton#ghost:hover {{ border-color: {ACCENT}; background: rgba(0,0,0,110); }}
QPushButton#rowbtn {{
    background: rgba(255,255,255,22); color: #ffffff; border: 1px solid rgba(255,255,255,120);
    border-radius: 7px; padding: 2px 12px; font-size: 8.5pt; font-weight: 700;
}}
QPushButton#rowbtn[update="true"] {{ background: {ACCENT}; color: #1b1b2b; border-color: {ACCENT}; }}
QPushButton#rowbtn:hover {{ border-color: {ACCENT}; background: rgba(255,255,255,40); }}
QPushButton#rowbtn:disabled {{ color: rgba(255,255,255,110); border-color: rgba(255,255,255,50); }}
QToolButton#round, QToolButton#link {{
    background: rgba(10,12,30,150); border: 1px solid rgba(255,255,255,55); border-radius: 18px;
}}
QToolButton#link {{ border-radius: 20px; }}
QToolButton#round:hover, QToolButton#link:hover {{ border-color: {ACCENT}; background: rgba(10,12,30,210); }}
QPushButton#update {{
    background: rgba(91,224,160,0.22); border: 1px solid rgba(91,224,160,0.6);
    color: #d6fbe8; border-radius: 17px; padding: 7px 16px; font-weight: 600;
}}
QPushButton#update:hover {{ background: rgba(91,224,160,0.36); }}
#newscard, #card {{
    background: rgba(10, 12, 30, 175); border: 1px solid rgba(255,255,255,24); border-radius: 14px;
}}
QPushButton#tab {{
    background: transparent; border: none; border-bottom: 3px solid transparent; color: rgba(255,255,255,120);
    font-weight: 700; font-size: 10.5pt; padding: 2px 1px 5px 1px; margin-right: 16px;
}}
QPushButton#tab:hover {{ color: #ffffff; }}
QPushButton#tab:checked {{ color: #ffffff; border-bottom-color: {ACCENT}; }}
#newsrow {{ background: transparent; border-radius: 7px; }}
#newsrow:hover {{ background: rgba(255,255,255,20); }}
QLabel#newssrc {{ color: #7fc8ff; font-size: 7.5pt; font-weight: 800; }}
QLabel#newsrowtitle {{ color: #e8eaf6; font-size: 9.5pt; }}
QLabel#newsdate {{ color: rgba(255,255,255,120); font-size: 8.5pt; }}
QLabel#newsempty {{ color: rgba(255,255,255,150); font-size: 9pt; }}
#card QLabel#key {{ color: rgba(255,255,255,140); font-size: 9pt; font-weight: 600; }}
#card QLabel#val {{ color: rgba(255,255,255,228); font-size: 9pt; }}
QLabel#hint {{ color: rgba(255,255,255,200); font-size: 9pt; }}
QLabel#credit {{ color: rgba(255,255,255,140); font-size: 8pt; }}
QPushButton#launch {{
    font-size: 16pt; font-weight: 800; color: {ON_ACCENT}; border: none; text-align: center;
    border-radius: 32px; padding: 0 34px; min-height: 64px;
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {ACCENT_HOVER}, stop:1 {ACCENT_2});
}}
QPushButton#launch:hover {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {QColor(ACCENT_HOVER).lighter(106).name()}, stop:1 {ACCENT});
}}
QPushButton#launch:pressed {{ background: {ACCENT_2}; }}
QPushButton#launch:disabled {{ background: rgba(140,140,160,150); color: rgba(30,30,40,200); }}
QToolButton#menubtn {{
    border: 1px solid rgba(255,255,255,90); border-radius: 28px; min-height: 56px; min-width: 56px;
    background: rgba(220,222,240,60);
}}
QToolButton#menubtn:hover {{ background: rgba(220,222,240,95); border-color: {ACCENT}; }}
QToolButton#menubtn::menu-indicator {{ image: none; }}
QProgressBar#busy {{ background: rgba(255,255,255,40); border: none; border-radius: 2px; max-height: 4px; }}
QProgressBar#busy::chunk {{ background: {ACCENT}; border-radius: 2px; }}
#dimmer {{ background: rgba(0, 0, 0, 150); }}
QMenu {{ background: #1d2246; color: #f2f4f8; border: 1px solid rgba(255,255,255,40); padding: 6px; }}
QMenu::item {{ padding: 7px 22px 7px 14px; border-radius: 6px; }}
QMenu::item:selected {{ background: #3a4380; }}
QMenu::item:disabled {{ color: #7d8194; }}
QMenu::separator {{ height: 1px; background: rgba(255,255,255,30); margin: 5px 8px; }}
QToolTip {{ background: #1d2246; color: #f2f4f8; border: 1px solid rgba(255,255,255,50); padding: 4px 8px; }}

/* ---------- dark panels: settings, setup assistant, small dialogs ---------- */
#panel, QDialog#light {{ background: {PANEL}; }}
#panel {{ border-radius: 16px; border: 1px solid rgba(255,255,255,30); }}
#panel QLabel, QDialog#light QLabel {{ color: {INK}; }}
#panel QLabel#paneltitle {{ font-size: 15pt; font-weight: 800; }}
#panel QLabel#pagetitle {{ font-size: 13pt; font-weight: 800; padding-bottom: 4px; }}
#panel QLabel#muted, QDialog#light QLabel#muted {{ color: {MUTED}; }}
#panel QLabel#section {{ color: {ACCENT}; font-weight: 700; padding-top: 8px; }}
#panel QLabel#warn {{ color: #ffcb8a; }}
#nav, #steps {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #26306e, stop:1 #121633);
    border: none; border-top-left-radius: 16px; border-bottom-left-radius: 16px;
}}
#nav {{ padding: 14px 10px; outline: none; }}
#nav::item {{ color: #c4c8e0; padding-left: 16px; border-radius: 9px; }}
#nav::item:hover {{ background: rgba(255,255,255,18); }}
#nav::item:selected {{ background: {SOFT}; color: #ffffff; font-weight: 700; }}
#steps QLabel {{ color: {MUTED}; font-size: 10.5pt; }}
#steps QLabel#brand {{ color: #ffffff; font-size: 12.5pt; font-weight: 800; }}
#panel QLineEdit, #panel QComboBox, #panel QSpinBox, #panel QListWidget#serverlist,
QDialog#light QLineEdit, QDialog#light QSpinBox, QDialog#light QPlainTextEdit {{
    background: {FIELD}; color: {INK}; border: 1px solid {FIELD_LINE}; border-radius: 8px;
    padding: 6px 9px; min-height: 20px; selection-background-color: #3a4380;
}}
#panel QLineEdit:focus, #panel QComboBox:focus, QDialog#light QLineEdit:focus {{ border-color: {ACCENT}; }}
#panel QLineEdit:disabled {{ color: #6d7290; }}
#panel QComboBox QAbstractItemView {{ background: {FIELD}; color: {INK}; selection-background-color: #3a4380; }}
#panel QListWidget#serverlist::item {{ padding-left: 6px; color: {INK}; border-radius: 6px; }}
#panel QListWidget#serverlist::item:selected {{ background: {SOFT}; border: 1px solid {ACCENT}; }}
#panel QPushButton, QDialog#light QPushButton {{
    background: rgba(255,255,255,18); color: {INK}; border: 1px solid rgba(255,255,255,45);
    border-radius: 16px; padding: 6px 18px; min-height: 20px;
}}
#panel QPushButton:hover, QDialog#light QPushButton:hover {{ border-color: {ACCENT}; background: rgba(255,255,255,30); }}
#panel QPushButton:disabled, QDialog#light QPushButton:disabled {{ color: #6d7290; border-color: rgba(255,255,255,20); }}
#panel QPushButton#primary, QDialog#light QPushButton#primary {{
    border: none; font-weight: 800; padding: 9px 34px; color: {ON_ACCENT};
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {ACCENT_HOVER}, stop:1 {ACCENT_2});
}}
#panel QPushButton#primary:hover, QDialog#light QPushButton#primary:hover {{ background: {ACCENT_HOVER}; }}
#panel QPushButton#primary:disabled, QDialog#light QPushButton#primary:disabled {{
    background: #3a3f60; color: #7d82a0;
}}
#panel QCheckBox, #panel QRadioButton {{ color: {INK}; spacing: 8px; }}
#panel QRadioButton#choice {{
    border: 1.5px solid {FIELD_LINE}; border-radius: 12px; padding: 12px 14px; font-weight: 600;
}}
#panel QRadioButton#choice:hover {{ border-color: {_rgba(ACCENT, 0.6)}; }}
#panel QRadioButton#choice:checked {{ border-color: {ACCENT}; background: {SOFT}; }}
#panel QCheckBox::indicator, #panel QRadioButton::indicator {{
    width: 15px; height: 15px; border: 1.5px solid #6a71a8; background: {FIELD};
}}
#panel QCheckBox::indicator {{ border-radius: 4px; }}
#panel QRadioButton::indicator {{ border-radius: 9px; }}
#panel QCheckBox::indicator:checked, #panel QRadioButton::indicator:checked {{
    background: {ACCENT}; border-color: {ACCENT};
}}
#panel QSpinBox {{ max-width: 120px; }}
#panel QListWidget#modlist {{
    background: {FIELD}; border: 1px solid {FIELD_LINE}; border-radius: 10px; color: {INK}; padding: 6px;
}}
#panel QListWidget#modlist::item {{ border-radius: 8px; padding: 4px; }}
#panel QListWidget#modlist::item:selected {{ background: {SOFT}; color: #ffffff; }}
#panel QListWidget#modlist::item:hover {{ background: rgba(255,255,255,14); }}
#panel QListWidget#modgrid, #panel QListWidget#sections {{ background: transparent; border: none; outline: 0; }}
#panel QListWidget#modgrid::item, #panel QListWidget#sections::item {{ background: transparent; border: none; }}
#panel QPushButton#chip {{
    border: 1px solid rgba(255,255,255,28); border-radius: 14px; padding: 4px 14px; background: rgba(255,255,255,8);
    color: {MUTED}; font-weight: 600;
}}
#panel QPushButton#chip:hover {{ color: #ffffff; border-color: {_rgba(ACCENT, 0.6)}; }}
#panel QPushButton#chip:checked {{ color: {ON_ACCENT}; background: {ACCENT}; border-color: {ACCENT}; }}
#panel #loaderbox, #panel #detail {{
    background: rgba(255,255,255,10); border: 1px solid rgba(255,255,255,22); border-radius: 12px;
}}
#panel QPushButton#tab {{
    background: transparent; border: none; border-bottom: 3px solid transparent; border-radius: 0;
    color: {MUTED}; font-weight: 700; font-size: 11pt; padding: 4px 2px 6px 2px; margin-right: 14px;
}}
#panel QPushButton#tab:hover {{ color: #ffffff; background: transparent; }}
#panel QPushButton#tab:checked {{ color: #ffffff; border-bottom-color: {ACCENT}; }}
#panel QLabel#detailpic {{ background: rgba(255,255,255,8); border-radius: 8px; }}
#panel QToolButton#close {{ border: none; border-radius: 16px; background: transparent; }}
#panel QToolButton#close:hover {{ background: rgba(255,255,255,25); }}
#dlrow {{ background: rgba(255,255,255,12); border: 1px solid rgba(255,255,255,20); border-radius: 12px; }}
#dlrow QLabel#dlname {{ font-weight: 700; }}
#dlrow QLabel#dldetail {{ color: {MUTED}; font-size: 9pt; }}
QProgressBar#dl {{ background: rgba(255,255,255,26); border: none; border-radius: 3px; max-height: 7px; }}
QProgressBar#dl::chunk {{
    border-radius: 3px; background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {ACCENT_2}, stop:1 {ACCENT_HOVER});
}}
"""


# ---------------------------------------------------------------------------
# Icons (original line icons drawn as inline SVG)
# ---------------------------------------------------------------------------

_SVG = {
    "folder": '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
    "log": '<path d="M6 3h8l4 4v14H6z"/><path d="M14 3v4h4M9 12h6M9 16h6"/>',
    "gear": None,  # built by _cog() below
    "link": '<path d="M14 4h6v6M20 4l-9 9"/><path d="M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/>',
    "close": '<path d="M6 6l12 12M18 6L6 18"/>',
    "check": '<circle cx="12" cy="12" r="9"/><path d="M8 12.3l2.8 2.8L16 9.5"/>',
    "down": '<path d="M6 9.5l6 6 6-6"/>',
    "up": '<path d="M6 14.5l6-6 6 6"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "edit": '<path d="M4 20h4L19 9l-4-4L4 16z"/><path d="M13.5 6.5l4 4"/>',
    "menu": '<path d="M4 7h16M4 12h16M4 17h16"/>',
    "refresh": '<path d="M20 11a8 8 0 1 0-2.3 5.7"/><path d="M20 4v7h-7"/>',
    "user": '<circle cx="12" cy="8" r="4"/><path d="M4 21c0-4 3.6-6.5 8-6.5s8 2.5 8 6.5"/>',
    "server": '<rect x="4" y="4" width="16" height="7" rx="1.5"/><rect x="4" y="13" width="16" height="7" rx="1.5"/>'
              '<path d="M8 7.5h.01M8 16.5h.01"/>',
    "rocket": '<path d="M12 3c3 2 5 5.5 5 9.5L14.5 15h-5L7 12.5C7 8.5 9 5 12 3z"/><circle cx="12" cy="9.5" r="1.6"/>'
              '<path d="M9.5 15l-1.5 4 2.5-1.2M14.5 15l1.5 4-2.5-1.2"/>',
    "phone": '<rect x="7" y="2.5" width="10" height="19" rx="2"/><path d="M11 18h2"/>',
    "layers": '<path d="M3 7.5l9-4 9 4-9 4-9-4z"/><path d="M3 12l9 4 9-4M3 16.5l9 4 9-4"/>',
    "patch": '<path d="M14 2.5H6.5a2 2 0 0 0-2 2v15a2 2 0 0 0 2 2h11a2 2 0 0 0 2-2V8z"/><path d="M14 2.5V8h5.5M9 15l2 2 4-4"/>',
    "alert": '<circle cx="12" cy="12" r="9"/><path d="M12 7.5v5.5M12 16.5h.01"/>',
    "puzzle": '<path d="M9 4.5a2 2 0 0 1 4 0V6h4v4h1.5a2 2 0 0 1 0 4H17v5H5v-5h1.5a2 2 0 0 0 0-4H5V6h4z"/>',
    "image": '<rect x="3" y="4.5" width="18" height="15" rx="2"/><circle cx="8.5" cy="9.5" r="1.6"/><path d="M21 16l-5.5-5.5L6 20"/>',
}
# Filled shapes (drawn with fill instead of stroke).
_SVG_FILLED = {
    "github": '<path d="M12 1.8C6.4 1.8 1.8 6.4 1.8 12c0 4.5 2.9 8.3 7 9.7.5.1.7-.2.7-.5v-1.8c-2.8.6-3.4-1.3-3.4-1.3'
              '-.5-1.2-1.1-1.5-1.1-1.5-.9-.6.1-.6.1-.6 1 .1 1.5 1 1.5 1 .9 1.6 2.4 1.1 3 .9.1-.7.4-1.1.6-1.4'
              '-2.3-.3-4.6-1.1-4.6-5 0-1.1.4-2 1-2.7-.1-.3-.4-1.3.1-2.7 0 0 .9-.3 2.8 1 .8-.2 1.7-.3 2.6-.3'
              's1.8.1 2.6.3c1.9-1.3 2.8-1 2.8-1 .6 1.4.2 2.4.1 2.7.6.7 1 1.6 1 2.7 0 3.9-2.4 4.7-4.6 5'
              '.4.3.7.9.7 1.9v2.8c0 .3.2.6.7.5 4.1-1.4 7-5.2 7-9.7C22.2 6.4 17.6 1.8 12 1.8z"/>',
}


def _cog(teeth: int = 8, outer: float = 9.5, inner: float = 7.2, hole: float = 3.0) -> str:
    """A cog outline: a ring with square teeth, so it reads as "settings" at a glance."""
    import math
    pts = []
    step = 2 * math.pi / teeth
    for i in range(teeth):
        a = i * step - math.pi / 2
        for da, r in ((-0.30, inner), (-0.18, outer), (0.18, outer), (0.30, inner)):
            pts.append((12 + r * math.cos(a + da * step * 1.6), 12 + r * math.sin(a + da * step * 1.6)))
    d = "M" + " L".join(f"{x:.2f} {y:.2f}" for x, y in pts) + "Z"
    return f'<path d="{d}"/><circle cx="12" cy="12" r="{hole}"/>'


_SVG["gear"] = _cog()


def _render_svg(svg: str, size: int) -> QPixmap:
    renderer = QSvgRenderer(QByteArray(svg.encode()))
    pix = QPixmap(size, size)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    renderer.render(p, QRectF(0, 0, size, size))
    p.end()
    return pix


def svg_icon(name: str, color: str = "#ffffff", size: int = 48) -> QIcon:
    if name in _SVG_FILLED:
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="{color}">'
               f'{_SVG_FILLED[name]}</svg>')
    else:
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" '
               f'stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">{_SVG[name]}</svg>')
    return QIcon(_render_svg(svg, size))


def play_badge(accent: str, size: int = 64) -> QIcon:
    """The round play mark on the Start Game button."""
    _a, _a2, _hover, on_accent = accent_colors(accent)
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><circle cx="12" cy="12" r="11" '
           f'fill="{on_accent}"/><path d="M9.6 7.2l7.4 4.8-7.4 4.8z" fill="{_a}"/></svg>')
    return QIcon(_render_svg(svg, size))


def svg_pixmap(path: Path, width: int, height: int) -> QPixmap:
    """Render an SVG file so that it covers width x height (cropped like a background)."""
    renderer = QSvgRenderer(str(path))
    vb = renderer.viewBoxF()
    scale = max(width / vb.width(), height / vb.height()) if vb.width() and vb.height() else 1
    w, h = vb.width() * scale, vb.height() * scale
    pix = QPixmap(width, height)
    pix.fill(QColor("#141a46"))
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    renderer.render(p, QRectF((width - w) / 2, (height - h) / 2, w, h))
    p.end()
    return pix


def load_picture(path: str | Path | None) -> QPixmap | None:
    """A background picture from a file; SVG is rendered. None if it cannot be read."""
    if not path:
        return None
    path = Path(path)
    if path.suffix.lower() == ".svg":
        return svg_pixmap(path, 3840, 2160) if path.is_file() else None
    pix = QPixmap(str(path))
    return None if pix.isNull() else pix


OFFLINE_HINT = N_("The server does not answer. Start Game turns on again once it is back.")


# ---------------------------------------------------------------------------
# Background work helper
# ---------------------------------------------------------------------------


class _Bridge(QObject):
    """Lives in the GUI thread; worker threads hand callbacks back through it."""

    call = Signal(object)

    def __init__(self):
        super().__init__()
        self.call.connect(lambda fn: fn(), Qt.QueuedConnection)


_pool = ThreadPoolExecutor(max_workers=6, thread_name_prefix="gclauncher")
_bridge: _Bridge | None = None


def run_bg(fn, on_done=None, on_fail=None, owner: QObject | None = None) -> None:
    """Run fn in a worker thread, then call on_done(result) / on_fail(msg) in the GUI thread.

    If owner is given, the callbacks are skipped once that widget has been destroyed.
    """
    global _bridge
    if _bridge is None:
        _bridge = _Bridge()
    bridge = _bridge

    def deliver(cb):
        if owner is None or isValid(owner):
            cb()

    def work():
        try:
            res = fn()
        except Exception as e:  # noqa: BLE001
            if on_fail:
                msg = str(e)
                bridge.call.emit(lambda: deliver(lambda: on_fail(msg)))
            return
        if on_done:
            bridge.call.emit(lambda: deliver(lambda: on_done(res)))

    _pool.submit(work)


def on_gui(fn) -> None:
    """Call fn in the GUI thread (from any thread)."""
    global _bridge
    if _bridge is None:
        _bridge = _Bridge()
    _bridge.call.emit(fn)


def open_path(p: Path | str) -> None:
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(p)))


def open_url(url: str) -> None:
    QDesktopServices.openUrl(QUrl(url))


MIRROR_PARTS = {android_mirror.RESOURCES: N_("resources"), android_mirror.GAME_DATA: N_("game data"),
                android_mirror.SILENCE_DATA: N_("silence data")}


def android_mirror_text(result: "android_mirror.MirrorCheck") -> str:
    """Rich text that says whether a folder holds the Android game data, and what is missing."""
    if result.parent_hint:
        return tr('<span style="color:#ef6b6b">✘ This is a sub-folder of the Android data.</span> '
                  'Choose the folder above it: {folder}').format(folder=html.escape(str(result.parent_hint)))
    url = f"http://{local_server.lan_ip() or '127.0.0.1'}:{local_server.DISPATCH_PORT}/mirror"
    windows = tr('<span style="color:#7ee2a0">✔ Hotfix of the Windows game</span>'
                 ' · Windows PCs download it from {url}').format(url=url) if result.windows else ""
    if windows and not result.is_mirror:
        return windows
    if not result.is_mirror:
        return tr('<span style="color:#ef6b6b">✘ No Android game data in this folder.</span> It must contain '
                  'the folders client_game_res and client_design_data (see the mirror guide).')
    if result.complete:
        android = tr('<span style="color:#7ee2a0">✔ Android {version} game data complete ({count} files, {size} GB)</span>'
                     ' · phones download it from {url}').format(version=result.version, count=result.listed,
                                                                size=round(result.size / 2**30), url=url)
        return "<br>".join(filter(None, (android, windows)))
    lines = [windows] if windows else []
    parts = ", ".join(tr(MIRROR_PARTS[p]) for p in dict.fromkeys(result.missing_parts))
    if parts:
        lines.append(tr('<span style="color:#f5b83d">⚠ Missing: {parts}</span>').format(parts=parts))
    if result.missing:
        lines.append(tr('<span style="color:#f5b83d">⚠ {missing} of {count} files are missing or have the '
                        'wrong size</span>').format(missing=result.missing, count=result.listed))
    lines.append(tr("Phones can only download what is there. Complete the folder with the mirror guide."))
    return "<br>".join(lines)


LOCAL_PHASES = {local_server.BOOTING: N_("Java is starting"), local_server.LOADING: N_("loading game data"),
                local_server.LAUNCHING: N_("starting login and game server"),
                local_server.READY: N_("almost ready")}


def ask(parent: QWidget | None, title: str, text: str) -> bool:
    """Yes/no question with buttons in the launcher's language (Qt has no Thai, Vietnamese or
    Indonesian translation of its own buttons)."""
    box = QMessageBox(QMessageBox.Question, title, text, parent=parent)
    yes = box.addButton(tr("Yes"), QMessageBox.YesRole)
    box.setDefaultButton(yes)
    box.addButton(tr("No"), QMessageBox.NoRole)
    box.exec()
    return box.clickedButton() is yes


def check_game_folder(parent: QWidget, game_dir: Path) -> Path | None:
    """Warn when the launcher may not write to a chosen game folder (Windows, e.g. Program Files).

    Returns the folder to use (the chosen one, or the copy the user made), or None to go back.
    """
    if not elevation.needs_admin(game_dir):
        return game_dir
    box = QMessageBox(QMessageBox.Warning, APP_NAME, tr(
        "The launcher may not change files in this folder:\n{folder}\n\n"
        "The patch has to be put into the game folder for every game start, so Windows will ask "
        "for administrator rights every time you start the game.\n\n"
        "Recommended: copy the game to a folder of your own (for example D:\\Games). Then no "
        "administrator rights are needed.").format(folder=game_dir), parent=parent)
    copy = box.addButton(tr("Copy game…"), QMessageBox.AcceptRole)
    keep = box.addButton(tr("Keep this folder"), QMessageBox.DestructiveRole)
    box.addButton(tr("Back"), QMessageBox.RejectRole)
    box.setDefaultButton(copy)
    box.exec()
    if box.clickedButton() is keep:
        return game_dir
    if box.clickedButton() is not copy:
        return None
    target_parent = QFileDialog.getExistingDirectory(parent, tr("Copy the game into this folder"))
    if not target_parent:
        return None
    return _copy_game(parent, game_dir, Path(target_parent))


def _copy_game(parent: QWidget, game_dir: Path, target_parent: Path) -> Path | None:
    """Copy with a progress dialog; returns the new game folder or None (failed or cancelled)."""
    dlg = QProgressDialog(tr("Copying the game…"), tr("Cancel"), 0, 1000, parent)
    dlg.setWindowTitle(APP_NAME)
    dlg.setWindowModality(Qt.WindowModal)
    dlg.setMinimumDuration(0)
    dlg.setAutoClose(False)
    dlg.setAutoReset(False)
    state = {"fraction": 0.0, "text": "", "done": False, "result": None, "error": ""}

    def tick(fraction, text):
        state["fraction"], state["text"] = fraction, text

    def work():
        try:
            state["result"] = elevation.copy_game(game_dir, target_parent, tick,
                                                  cancelled=dlg.wasCanceled)
        except Exception as e:  # noqa: BLE001
            state["error"] = str(e)
        finally:
            state["done"] = True

    _pool.submit(work)
    while not state["done"]:
        dlg.setValue(int(state["fraction"] * 1000))
        if state["text"]:
            dlg.setLabelText(tr("Copying the game…") + "\n" + state["text"])
        QApplication.processEvents()
        time.sleep(0.05)
    dlg.close()
    if state["result"] is None:
        if not dlg.wasCanceled():
            QMessageBox.critical(parent, APP_NAME, tr("Copying the game failed: {e}").format(e=state["error"]))
        return None
    QMessageBox.information(parent, APP_NAME, tr(
        "The game was copied to {folder}. The launcher uses this copy from now on; you can delete "
        "the old folder if you do not need it any more.").format(folder=state["result"]))
    return state["result"]


def install_qt_translation(app: QApplication, code: str) -> None:
    """Qt's own texts (context menus, file dialogs) in the launcher's language, where Qt has them."""
    name = {"pt": "pt_BR"}.get(code, code)
    old = app.property("qt_translator")
    if old is not None:
        app.removeTranslator(old)
    translator = QTranslator(app)
    if code != "en" and translator.load(f"qtbase_{name}", QLibraryInfo.path(QLibraryInfo.TranslationsPath)):
        app.installTranslator(translator)
        app.setProperty("qt_translator", translator)


VSYNC_NOTE = N_("Above 60 FPS: turn V-Sync off in the game")


def game_state_text(game_dir: Path | None, server_version: str = "", fps: int = 0) -> str:
    """One-line description of the game folder (rich text), with fps a link to the FPS setting."""
    exe = patch.find_game_exe(game_dir)
    if exe:
        ver = patch.game_version(game_dir)
        text = f"✔ {exe.name}" + (tr(' · version {ver}').format(ver=ver) if ver else "")
        if fps:
            text += ' · <a href="fps">' + tr("max. {fps} FPS").format(fps=fps) + "</a>"
        if ver and server_version and server_version != ver:
            text += (tr('  <span style="color:#f5b83d">⚠ server runs {server_version}; versions must match</span>').format(server_version=server_version))
        return text
    if game_dir:
        return tr('<span style="color:#ef6b6b">✘ no GenshinImpact.exe / YuanShen.exe in this folder</span>')
    return tr("No game folder set")


class ProgressRow(QFrame):
    """A download with a name, a detail line and a progress bar (setup assistant, settings)."""

    def __init__(self, name: str, detail: str = ""):
        super().__init__(objectName="dlrow")
        self.setAttribute(Qt.WA_StyledBackground, True)
        v = QVBoxLayout(self)
        v.setContentsMargins(14, 9, 14, 10)
        v.setSpacing(6)
        top = QHBoxLayout()
        self.name = QLabel(name, objectName="dlname")
        top.addWidget(self.name)
        top.addStretch()
        self.detail = QLabel(detail, objectName="dldetail")
        self.detail.setTextFormat(Qt.RichText)
        top.addWidget(self.detail)
        v.addLayout(top)
        self.bar = QProgressBar(objectName="dl")
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(7)
        self.bar.setRange(0, 1000)
        self.bar.setValue(0)
        v.addWidget(self.bar)

    def tick(self, fraction, detail: str) -> None:
        if fraction is None:
            self.bar.setRange(0, 0)  # busy
        else:
            self.bar.setRange(0, 1000)
            self.bar.setValue(int(fraction * 1000))
        self.detail.setText(detail)

    def done(self, detail: str = "done") -> None:
        self.bar.setRange(0, 1000)
        self.bar.setValue(1000)
        self.detail.setText(f'<span style="color:#7ee2a0">✔ {detail}</span>')

    def waiting(self, detail: str) -> None:
        self.bar.setRange(0, 1000)
        self.bar.setValue(0)
        self.detail.setText(detail)

    def outdated(self, detail: str) -> None:
        self.bar.setRange(0, 1000)
        self.bar.setValue(1000)
        self.detail.setText(f'<span style="color:#f5b83d">⬆ {detail}</span>')

    def failed(self, msg: str) -> None:
        self.bar.setRange(0, 1000)
        self.bar.setValue(0)
        self.detail.setText(f'<span style="color:#ef6b6b">✘ {msg}</span>')


# ---------------------------------------------------------------------------
# Small dialogs
# ---------------------------------------------------------------------------

HTTPS_PATCH = (0, 3, 0)  # first client patch that understands https:// addresses


def link_address_fields(host: QLineEdit, port: QSpinBox, https: QCheckBox) -> None:
    """A pasted URL or host:port fills the port and HTTPS fields; the address keeps the host."""
    https.setToolTip(tr("Only for servers with a certificate the game trusts, for example behind "
                        "a reverse proxy with Let's Encrypt."))

    def split():
        h, p, sec = split_address(host.text())
        if h != host.text():
            host.setText(h)
        if sec is not None:
            https.setChecked(sec)
        if p is not None:
            port.setValue(p)

    def toggled(on: bool):
        if on and port.value() == 8088:
            port.setValue(443)
        elif not on and port.value() == 443:
            port.setValue(8088)

    host.editingFinished.connect(split)
    https.toggled.connect(toggled)


def address_value(host: QLineEdit, port: QSpinBox, https: QCheckBox) -> tuple[str, int, bool]:
    h, p, sec = split_address(host.text())
    return h, p if p is not None else port.value(), https.isChecked() if sec is None else sec


def patch_supports_https(info: patch.PatchInfo | None) -> bool:
    """Release patches before v0.3.0 only know http; a custom file is taken as it is."""
    if not info or not info.tag:
        return True
    try:
        return tuple(int(x) for x in info.tag.lstrip("v").split(".")[:3]) >= HTTPS_PATCH
    except ValueError:
        return True


class ServerDialog(QDialog):
    def __init__(self, parent, srv: Server | None = None):
        super().__init__(parent)
        self.setObjectName("light")
        self.setWindowTitle(tr("Edit server") if srv else tr("Add server"))
        self.setMinimumWidth(420)
        self.name = QLineEdit(srv.name if srv else "")
        self.name.setPlaceholderText(tr("e.g. Home"))
        self.host = QLineEdit(srv.host if srv else "")
        self.host.setPlaceholderText(tr("e.g. 192.168.1.30 or https://gc.example.org"))
        self.port = QSpinBox()
        self.port.setRange(1, 65535)
        self.port.setValue(srv.port if srv else 8088)
        self.https = QCheckBox(tr("Use HTTPS"))
        self.https.setChecked(bool(srv and srv.secure))
        link_address_fields(self.host, self.port, self.https)
        self._local = srv.local if srv else ""
        if srv and srv.local_key:  # a server on this PC: the launcher owns its address
            self.host.setEnabled(False)
            self.port.setEnabled(False)
            self.https.setEnabled(False)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 20, 22, 18)
        form = QFormLayout()
        form.setVerticalSpacing(10)
        form.addRow(tr("Name"), self.name)
        form.addRow(tr("Address"), self.host)
        form.addRow(tr("Dispatch port"), self.port)
        form.addRow("", self.https)
        lay.addLayout(form)
        lay.addSpacing(10)
        lay.addLayout(button_row(self, self._ok, self.reject, ok_text=tr("Save")))

    def _ok(self):
        if not self.name.text().strip() or not self.host.text().strip():
            QMessageBox.warning(self, tr("Server"), tr("Name and host are required."))
            return
        self.accept()

    def value(self) -> Server:
        host, port, secure = address_value(self.host, self.port, self.https)
        return Server(self.name.text().strip(), host, port, self._local, secure and not self._local)


class ConfigEditor(QDialog):
    """Raw editor for config.ini, for users who want full control."""

    def __init__(self, parent, path):
        super().__init__(parent)
        self.setObjectName("light")
        self.path = path
        self.setWindowTitle(tr("config.ini"))
        self.resize(660, 500)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.addWidget(QLabel(str(path), objectName="muted"))
        self.edit = QPlainTextEdit(path.read_text(encoding="utf-8") if path.exists() else "")
        self.edit.setStyleSheet("font-family: monospace;")
        lay.addWidget(self.edit)
        lay.addLayout(button_row(self, self._save, self.reject, ok_text=tr("Save")))

    def _save(self):
        text = self.edit.toPlainText()
        cp = configparser.ConfigParser(interpolation=None)
        try:
            cp.read_string(text)
        except configparser.Error as e:
            QMessageBox.warning(self, tr("config.ini"), tr('Not valid INI:\n{e}').format(e=e))
            return
        self.path.write_text(text, encoding="utf-8")
        self.accept()


def button_row(parent, on_ok, on_cancel, ok_text=N_("Confirm"), cancel_text=N_("Cancel")) -> QHBoxLayout:
    row = QHBoxLayout()
    row.addStretch()
    cancel = QPushButton(tr(cancel_text), parent)
    cancel.clicked.connect(on_cancel)
    ok = QPushButton(tr(ok_text), parent, objectName="primary")
    ok.setDefault(True)
    ok.clicked.connect(on_ok)
    row.addWidget(cancel)
    row.addWidget(ok)
    return row


# ---------------------------------------------------------------------------
# Settings panel
# ---------------------------------------------------------------------------

AUTO_PROTON = N_("Automatic (dwproton, downloaded if missing)")


class SettingsDialog(QDialog):
    """Categorized settings shown as a frameless panel over the dimmed main window.

    Works on its own copy of the config; nothing is written unless the user confirms.
    """

    PAGES = (N_("General"), N_("Game"), N_("Profiles"), N_("Servers"), N_("Local server"), N_("Compatibility"), N_("Patch"),
             N_("About"))
    progress = Signal(str)  # status text from download threads
    tick = Signal(object, str)  # download progress: fraction (or None) and a detail line

    def __init__(self, parent: MainWindow, cfg: Config, page: str = "General"):
        super().__init__(parent)
        self.main = parent
        self.work = Config(cfg.path)
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setModal(True)
        self.resize(920, 580)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        panel = QFrame(objectName="panel")
        outer.addWidget(panel)
        h = QHBoxLayout(panel)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)

        self.nav = QListWidget(objectName="nav")
        self.nav.setFixedWidth(200)
        self.nav.setFocusPolicy(Qt.NoFocus)
        self.nav.setSpacing(2)
        for name in self.PAGES:
            item = QListWidgetItem(tr(name))
            item.setSizeHint(QSize(0, 42))
            self.nav.addItem(item)
        h.addWidget(self.nav)

        right = QVBoxLayout()
        right.setContentsMargins(30, 18, 18, 22)
        top = QHBoxLayout()
        top.addWidget(QLabel(tr("Settings"), objectName="paneltitle"))
        top.addStretch()
        close = QToolButton(objectName="close")
        close.setIcon(svg_icon("close", INK))
        close.setIconSize(QSize(20, 20))
        close.setFixedSize(32, 32)
        close.clicked.connect(self.reject)
        top.addWidget(close)
        right.addLayout(top)
        right.addSpacing(8)

        self.stack = QStackedWidget()
        for build in (self._page_general, self._page_game, self._page_profiles, self._page_servers,
                      self._page_local, self._page_compat, self._page_patch, self._page_about):
            self.stack.addWidget(self._scrolled(build()))
        right.addWidget(self.stack, 1)
        buttons = button_row(self, self.accept, self.reject)
        right.addLayout(buttons)
        self._leave = [self.nav, close, buttons.itemAt(1).widget(), buttons.itemAt(2).widget()]
        h.addLayout(right, 1)

        # Windows starts the game directly: no Proton, so no Compatibility page.
        self.nav.setRowHidden(self.PAGES.index(N_("Compatibility")), not runner.needs_proton())
        self.nav.currentRowChanged.connect(self.stack.setCurrentIndex)
        self.nav.setCurrentRow(self.PAGES.index(page) if page in self.PAGES else 0)
        self._load()

    # -- page helpers -------------------------------------------------------------
    @staticmethod
    def _scrolled(page: QWidget) -> QScrollArea:
        # Word-wrapped labels get squeezed in a scroll area unless the page asks for its height.
        page.setMinimumHeight(page.layout().heightForWidth(640))
        area = QScrollArea()
        area.setWidget(page)
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.NoFrame)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        area.setStyleSheet("QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }")
        return area

    @staticmethod
    def _page(title: str) -> tuple[QWidget, QVBoxLayout]:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 8, 0)
        v.setSpacing(8)
        v.addWidget(QLabel(tr(title), objectName="pagetitle"))
        return w, v

    @staticmethod
    def _section(v: QVBoxLayout, text: str) -> None:
        v.addWidget(QLabel(text, objectName="section"))

    def _with_browse(self, edit: QLineEdit, folder: bool, on_pick=None) -> QHBoxLayout:
        row = QHBoxLayout()
        row.addWidget(edit, 1)
        b = QPushButton(tr("Browse"))

        def pick():
            p = (QFileDialog.getExistingDirectory(self, tr("Select folder"), edit.text()) if folder
                 else QFileDialog.getOpenFileName(self, tr("Select file"), edit.text())[0])
            if p:
                edit.setText(p)
                if on_pick:
                    on_pick()
        b.clicked.connect(pick)
        row.addWidget(b)
        return row

    def _check_android(self):
        text = self.android_mirror.text().strip()
        if not text:
            self.android_state.setText("")
            return
        folder = Path(text).expanduser()
        if not folder.is_dir():
            self.android_state.setText(tr('<span style="color:#ef6b6b">✘ this folder does not exist</span>'))
            return
        self.android_state.setText(tr("Checking…"))

        def show(result):
            if self.android_mirror.text().strip() == text:
                self.android_state.setText(android_mirror_text(result))
        run_bg(lambda: android_mirror.check(folder), show, owner=self)

    # -- pages ---------------------------------------------------------------------
    def _page_general(self) -> QWidget:
        w, v = self._page("General")
        self._section(v, tr("Language"))
        self.language = QComboBox()
        self.language.addItem(tr("Automatic (system language)"), "auto")
        for code, name in i18n.LANGUAGES.items():
            self.language.addItem(name, code)
        v.addWidget(self.language)
        self._section(v, tr("Background"))
        self.bg_online = QCheckBox(tr("A new picture on every start (from Konachan)"))
        v.addWidget(self.bg_online)
        self.bg_nsfw = QCheckBox(tr("Allow NSFW pictures"))
        v.addWidget(self.bg_nsfw)
        note = QLabel(tr("The launcher keeps the last 10 pictures and shows them in turn, also without "
                      "internet. Safe pictures come from konachan.net; pictures tagged as revealing "
                      "are skipped. With NSFW allowed, konachan.com is used without a filter."),
                      objectName="muted", wordWrap=True)
        v.addWidget(note)
        self.background = QLineEdit()
        self.background.setPlaceholderText(tr("Own picture (optional, used instead)"))
        own = self._with_browse(self.background, folder=False)
        forget = QPushButton(tr("Remove saved pictures"))
        forget.clicked.connect(self._forget_pictures)
        own.addWidget(forget)
        v.addLayout(own)

        self._section(v, tr("Accent colour"))
        self.accent = QComboBox()
        for name, color in ACCENTS.items():
            self.accent.addItem(self._swatch(color), tr(name), color)
        self.accent.addItem(tr("Custom…"), "custom")
        self.accent.activated.connect(self._accent_picked)
        v.addWidget(self.accent, alignment=Qt.AlignLeft)
        v.addWidget(QLabel(tr("Colours the Start Game button and highlights."),
                           objectName="muted"))

        self._section(v, tr("Configuration"))
        row = QHBoxLayout()
        edit_ini = QPushButton(tr("Edit config.ini…"))
        edit_ini.clicked.connect(self._edit_ini)
        row.addWidget(edit_ini)
        open_dir = QPushButton(tr("Open config folder"))
        open_dir.clicked.connect(lambda: open_path(self.work.path.parent))
        row.addWidget(open_dir)
        open_log = QPushButton(tr("Open game log"))
        open_log.clicked.connect(lambda: open_path(paths.GAME_LOG))
        row.addWidget(open_log)
        row.addStretch()
        v.addLayout(row)
        v.addWidget(QLabel(str(self.work.path), objectName="muted"))

        self._section(v, tr("Setup assistant"))
        wiz = QPushButton(tr("Run the setup assistant again…"))
        wiz.clicked.connect(self._run_wizard)
        v.addWidget(wiz, alignment=Qt.AlignLeft)
        v.addStretch()
        return w

    def _page_game(self) -> QWidget:
        w, v = self._page("Game")
        self._section(v, tr("Game install folder"))
        self.game_dir = QLineEdit()
        self.game_dir.setPlaceholderText(tr("Folder that contains GenshinImpact.exe"))
        self.game_dir.textChanged.connect(self._update_game_state)
        v.addLayout(self._with_browse(self.game_dir, folder=True))
        self.game_state = QLabel("", objectName="muted")
        self.game_state.setTextFormat(Qt.RichText)
        v.addWidget(self.game_state)
        open_game = QPushButton(tr("Open game folder"))
        open_game.clicked.connect(lambda: self.game_dir.text().strip() and open_path(self.game_dir.text().strip()))
        v.addWidget(open_game, alignment=Qt.AlignLeft)

        prefix_box = QWidget()
        pv = QVBoxLayout(prefix_box)
        pv.setContentsMargins(0, 0, 0, 0)
        self._section(pv, tr("Wine prefix"))
        self.prefix = QLineEdit()
        pv.addLayout(self._with_browse(self.prefix, folder=True))
        pv.addWidget(QLabel(tr("Where Proton keeps its Windows environment for the game."), objectName="muted"))
        prefix_box.setVisible(runner.needs_proton())
        v.addWidget(prefix_box)

        self.minimize = QCheckBox(tr("Minimize the launcher while the game runs"))
        v.addWidget(self.minimize)

        self._section(v, tr("Level editor"))
        self.editor_package = QCheckBox(tr("Fetch the program for the level editor while the game runs"))
        v.addWidget(self.editor_package)
        v.addWidget(QLabel(tr("“My Miliastra Wonderland” needs the official Miliastra Sandbox (about 550 MB). "
                              "It comes from the server you play on, if its owner offers it, and it is only "
                              "installed if it is the original."),
                           objectName="muted", wordWrap=True))

        self._section(v, tr("Account pages"))
        self.browser_redirect = QCheckBox(tr("Open “Register now” and “Forgot password” on the server"))
        v.addWidget(self.browser_redirect)
        note = QLabel(tr("While the game runs, the in-game browser is routed through the launcher, so these "
                      "links show the server's account page instead of HoYoverse's. Needs no admin "
                      "rights; everything is set up only inside the Wine prefix and removed when the "
                      "game closes.") if runner.needs_proton() else
                      tr("While the game runs, the in-game browser is routed through the launcher, so these "
                         "links show the server's account page instead of HoYoverse's. Needs no admin "
                         "rights. Your proxy setting is changed only while the game runs and put back "
                         "afterwards. On the first start Windows asks you to trust the launcher's "
                         "certificate; it is valid for HoYoverse addresses only."), objectName="muted")
        note.setWordWrap(True)
        v.addWidget(note)
        clear = QPushButton(tr("Clear in-game browser cache"))
        clear.setToolTip(tr("Use this if a page in the game still looks old. Logins and settings stay."))
        clear.clicked.connect(self._clear_browser_cache)
        v.addWidget(clear, alignment=Qt.AlignLeft)

        self._section(v, tr("Mods"))
        self.mods_enabled = QCheckBox(tr("Use mods (shows the Mods button on the left)"))
        v.addWidget(self.mods_enabled)
        self.mods_loader = QLineEdit()
        self.mods_loader.setPlaceholderText(tr("Where XXMI or GIMI is installed; the Mods folder is found or made"))
        v.addLayout(self._with_browse(self.mods_loader, folder=True))
        note = QLabel(tr("Mods need a 3DMigoto mod loader such as XXMI or GIMI. Download XXMI here or "
                         "choose where yours is installed. Turning mods off only hides the button; "
                         "installed mods stay in their folder."), objectName="muted")
        note.setWordWrap(True)
        v.addWidget(note)
        from .mods_ui import XxmiRow  # imports this module, so not at the top
        self.xxmi_row = XxmiRow(self.work, lambda: self.mods_loader.text().strip())
        self.xxmi_row.folder_ready.connect(self.mods_loader.setText)
        self.xxmi_row.busy_changed.connect(self._xxmi_busy)
        self.mods_loader.textChanged.connect(lambda _t: self.xxmi_row.refresh())
        v.addWidget(self.xxmi_row)
        row = QHBoxLayout()
        self.fps_unlock = QCheckBox(tr("More than 60 FPS, up to"))
        self.fps_limit = QComboBox()
        for limit in mods.FPS_CHOICES:
            self.fps_limit.addItem(f"{limit} FPS", limit)
        row.addWidget(self.fps_unlock)
        row.addWidget(self.fps_limit)
        row.addStretch()
        v.addLayout(row)
        self.fps_note = QLabel(tr("Uses the FPS unlocker of XXMI, so it only works with mods on. Turn V-Sync "
                                  "off in the game's graphics settings. The first start downloads .NET 8 "
                                  "from Microsoft (70 MB)."), objectName="muted")
        self.fps_note.setWordWrap(True)
        v.addWidget(self.fps_note)
        self.fps_unlock.toggled.connect(lambda _on: self._update_fps_enabled())
        self.mods_enabled.toggled.connect(lambda _on: self._update_fps_enabled())
        self.mods_enabled.toggled.connect(self.mods_loader.setEnabled)
        self.mods_enabled.toggled.connect(self.xxmi_row.setEnabled)
        v.addStretch()
        return w

    def _page_profiles(self) -> QWidget:
        w, v = self._page("Profiles")
        note = QLabel(tr("A profile is a saved set of the game settings: game folder, Wine prefix, "
                      "Proton, patch, selected server and account pages. Use one per game copy or "
                      "per setup and switch with ☰ → Profile. Changes always go into the active "
                      "profile."), objectName="muted")
        note.setWordWrap(True)
        v.addWidget(note)
        self.profile_list = QListWidget(objectName="serverlist")
        self.profile_list.itemDoubleClicked.connect(lambda _i: self._switch_profile())
        v.addWidget(self.profile_list, 1)
        row = QHBoxLayout()
        for text, slot in ((tr("Save current as new…"), self._new_profile), (tr("Switch to"), self._switch_profile),
                           (tr("Rename…"), self._rename_profile), (tr("Remove"), self._remove_profile)):
            b = QPushButton(text)
            b.clicked.connect(slot)
            row.addWidget(b)
        row.addStretch()
        v.addLayout(row)
        return w

    def _page_local(self) -> QWidget:
        w, v = self._page("Local server")
        note = QLabel(tr("Run a Grasscutter server on this PC, for playing without a server of your own. "
                      "Press the download buttons below; nothing has to be installed by hand. "
                      "The check below says what is still missing."), objectName="muted")
        note.setWordWrap(True)
        v.addWidget(note)

        self._section(v, tr("Server folder"))
        self.local_dir = QLineEdit()
        self.local_dir.textChanged.connect(lambda _t: self._check_local())
        v.addLayout(self._with_browse(self.local_dir, folder=True))
        row = QHBoxLayout()
        self.dl_server = QPushButton(tr("Download server"))
        self.dl_server.setToolTip(tr("The server and its resource pack: choose the game version, or update the "
                                     "server that is selected."))
        self.dl_server.clicked.connect(self._server_window)
        row.addWidget(self.dl_server)
        self.dl_mongo = QPushButton(tr("Download MongoDB"))
        self.dl_mongo.setToolTip(tr("MongoDB 8.0 from mongodb.com (about 100 MB), checksum-verified. It "
                                 "runs only while the local server runs, on this PC only."))
        self.dl_mongo.clicked.connect(self._download_mongo)
        row.addWidget(self.dl_mongo)
        row.addStretch()
        v.addLayout(row)
        row = QHBoxLayout()
        open_dir = QPushButton(tr("Open folder"))
        open_dir.clicked.connect(lambda: self.local_dir.text().strip() and open_path(self.local_dir.text().strip()))
        row.addWidget(open_dir)
        open_log = QPushButton(tr("Open server log"))
        open_log.clicked.connect(lambda: open_path(local_server.log_file(self._local_instance().folder)))
        row.addWidget(open_log)
        row.addStretch()
        v.addLayout(row)
        self.dl_row = ProgressRow(tr("Download"))
        self.dl_row.hide()
        self.tick.connect(self.dl_row.tick)
        v.addWidget(self.dl_row)

        self._section(v, tr("Java"))
        self.java = QLineEdit()
        self.java.setPlaceholderText(tr("java"))
        self.java.setToolTip(tr("Leave at “java”: the launcher uses a system Java 21, else the one "
                             "it downloaded. Or pick a java executable."))
        self.java.editingFinished.connect(self._check_local)
        java_row = self._with_browse(self.java, folder=False, on_pick=self._check_local)
        self.dl_java = QPushButton(tr("Download Java"))
        self.dl_java.setToolTip(tr("Java 21 (Eclipse Temurin JRE, about 50 MB) from adoptium.net, "
                                "checksum-verified, only for the launcher."))
        self.dl_java.clicked.connect(self._download_java)
        java_row.addWidget(self.dl_java)
        v.addLayout(java_row)

        self._section(v, tr("Android data (optional)"))
        self.android_mirror = QLineEdit()
        self.android_mirror.setPlaceholderText(tr("Folder with the Android game data; empty = phones "
                                               "download from the official server"))
        v.addLayout(self._with_browse(self.android_mirror, folder=True))
        self.android_state = QLabel("", objectName="muted", wordWrap=True)
        self.android_state.setTextFormat(Qt.RichText)
        v.addWidget(self.android_state)
        self._android_timer = QTimer(self, singleShot=True, interval=400)
        self._android_timer.timeout.connect(self._check_android)
        self.android_mirror.textChanged.connect(lambda _t: self._android_timer.start())
        v.addWidget(QLabel(tr('Phones then download the game data (about 78 GB) from this PC. How to fill the folder: <a href="{ANDROID_MIRROR_GUIDE}">mirror guide</a>. Phones need to reach this PC: open TCP 8088 and UDP 22101 in the firewall. Takes effect when the local server starts.').format(ANDROID_MIRROR_GUIDE=ANDROID_MIRROR_GUIDE), objectName="muted",
                           wordWrap=True, openExternalLinks=True))

        self._section(v, tr("Windows hotfix (optional)"))
        v.addWidget(QLabel(tr("Extra data the official servers hand out after a release (about 750 MB). The server runs without it, and so far it fixed no known bug. To get it, as long as the official servers run this game version: start the game once without the patch and mods, log in to the official server and wait for the download. Close the game, then click the button: other players get the data from this PC."), objectName="muted", wordWrap=True))
        row = QHBoxLayout()
        self.hotfix_on = QPushButton(tr("Share the hotfix"))
        self.hotfix_on.clicked.connect(self._share_hotfix)
        row.addWidget(self.hotfix_on)
        self.hotfix_off = QPushButton(tr("Turn off"))
        self.hotfix_off.clicked.connect(self._hotfix_turn_off)
        row.addWidget(self.hotfix_off)
        row.addStretch()
        v.addLayout(row)
        self.hotfix_state = QLabel("", objectName="muted", wordWrap=True)
        v.addWidget(self.hotfix_state)

        self._section(v, tr("Backup"))
        row = QHBoxLayout()
        save = QPushButton(tr("Back up database…"))
        save.setToolTip(tr("Accounts, characters and the server's config.json as one zip file."))
        save.clicked.connect(self._backup)
        row.addWidget(save)
        load = QPushButton(tr("Restore backup…"))
        load.setToolTip(tr("Replaces the local database; the current one is kept next to it."))
        load.clicked.connect(self._restore)
        row.addWidget(load)
        row.addStretch()
        v.addLayout(row)

        self._section(v, tr("Check"))
        self.local_state = QLabel("", objectName="muted")
        self.local_state.setWordWrap(True)
        self.local_state.setTextFormat(Qt.RichText)
        self.local_state.setOpenExternalLinks(True)
        v.addWidget(self.local_state)
        self.progress.connect(lambda m: self.local_state.setText(m))
        v.addStretch()
        return w

    def _page_servers(self) -> QWidget:
        w, v = self._page("Servers")
        v.addWidget(QLabel(tr("Private servers you can connect to. The selected one is used on launch."),
                           objectName="muted"))
        self.server_list = QListWidget(objectName="serverlist")
        self.server_list.itemDoubleClicked.connect(lambda _i: self._edit_server())
        v.addWidget(self.server_list, 1)
        row = QHBoxLayout()
        for text, slot in ((tr("Add"), self._add_server), (tr("Edit"), self._edit_server),
                           (tr("Remove"), self._remove_server)):
            b = QPushButton(text)
            b.clicked.connect(slot)
            row.addWidget(b)
        row.addStretch()
        v.addLayout(row)
        return w

    def _page_compat(self) -> QWidget:
        w, v = self._page("Compatibility")
        self._section(v, tr("Proton"))
        self.proton = QComboBox()
        self.proton.setEditable(True)
        self.proton.addItem(tr(AUTO_PROTON))
        self.proton.addItems(list(runner.PROTON_CHOICES) + [str(p) for p in runner.installed_protons()])
        row = QHBoxLayout()
        row.addWidget(self.proton, 1)
        self.dl_proton = QPushButton(tr("Download dwproton"))
        self.dl_proton.clicked.connect(self._download_proton)
        row.addWidget(self.dl_proton)
        v.addLayout(row)
        installed = runner.installed_dwproton()
        self.proton_status = QLabel(tr('Installed: {name}').format(name=installed.name) if installed else tr("dwproton not installed yet"),
                                    objectName="muted")
        v.addWidget(self.proton_status)
        v.addWidget(QLabel(tr("Automatic uses dwproton, which current game versions need on Linux. "
                           "You can also pick a Proton name umu knows or a path to a Proton folder."),
                           objectName="muted", wordWrap=True))
        umu = runner.umu_run()
        self._section(v, tr("umu-launcher"))
        v.addWidget(QLabel(f"✔ {umu}" if umu else
                           tr('<span style="color:#c94f4f">✘ umu-run not found — install umu-launcher</span>'),
                           objectName="muted"))
        v.addStretch()
        return w

    def _page_patch(self) -> QWidget:
        w, v = self._page("Patch")
        self._section(v, tr("Patch source"))
        self.patch_source = QComboBox()
        self.patch_source.addItem(tr("Verified release (download from GitHub)"), "release")
        self.patch_source.addItem(tr("Local file (own ext.dll)"), "file")
        self.patch_source.currentIndexChanged.connect(self._update_patch_file_enabled)
        v.addWidget(self.patch_source)
        self.patch_file = QLineEdit()
        self.patch_file.setPlaceholderText(tr("Path to your own ext.dll"))
        v.addLayout(self._with_browse(self.patch_file, folder=False))

        self._section(v, tr("Current patch"))
        info = self.main.patch_info
        kind = tr("verified release") if info and info.source == "release" else tr("unverified custom file")
        text = (f"{info.short()} · {kind}"
                if info else tr("No patch loaded"))
        v.addWidget(QLabel(text, objectName="muted", wordWrap=True))
        src = QPushButton(tr("Patch source code"))
        src.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(f"https://github.com/{PATCH_REPO}")))
        v.addWidget(src, alignment=Qt.AlignLeft)
        v.addWidget(QLabel(tr("The patch is copied into the game only while it runs; the original "
                           "Astrolabe.dll is restored afterwards."), objectName="muted", wordWrap=True))
        v.addStretch()
        return w

    def _page_about(self) -> QWidget:
        w, v = self._page("About")
        head = QHBoxLayout()
        if paths.ICON.is_file():
            ic = QLabel()
            ic.setPixmap(QPixmap(str(paths.ICON)).scaled(56, 56, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            head.addWidget(ic)
        col = QVBoxLayout()
        col.addWidget(QLabel(f"<b>{APP_NAME}</b> {__version__}"))
        col.addWidget(QLabel(tr("Grasscutter private server launcher for Linux"), objectName="muted"))
        head.addLayout(col)
        head.addStretch()
        v.addLayout(head)

        row = QHBoxLayout()
        self.check_btn = QPushButton(tr("Check for updates"))
        self.check_btn.clicked.connect(self._check_updates)
        row.addWidget(self.check_btn)
        gh = QPushButton(tr("GitHub"))
        gh.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(REPO_URL)))
        row.addWidget(gh)
        row.addStretch()
        v.addLayout(row)
        self.update_status = QLabel("", objectName="muted")
        v.addWidget(self.update_status)
        v.addSpacing(10)
        v.addWidget(QLabel(tr("Unofficial fan-made tool for private servers you run yourself. Never "
                           "use your official account credentials with a private server."), objectName="muted", wordWrap=True))
        v.addWidget(QLabel(tr("License: GPL-3.0-or-later"), objectName="muted"))
        v.addStretch()
        return w

    # -- load / save -------------------------------------------------------------
    def _load(self) -> None:
        c = self.work
        self.language.setCurrentIndex(max(self.language.findData(c.get("language") or "auto"), 0))
        self.background.setText(c.get("background"))
        self.bg_online.setChecked(c.get("background_online") != "0")
        self.bg_nsfw.setChecked(c.get("background_nsfw") == "1")
        self.android_mirror.setText(c.get("android_mirror"))
        self._set_accent(c.get("accent"))
        self.local_dir.setText(c.get("local_server_dir"))
        self.java.setText(c.get("java"))
        self._reload_profiles()
        self.game_dir.setText(c.get("game_dir"))
        self.prefix.setText(str(c.prefix))
        self.browser_redirect.setChecked(c.get("browser_redirect") != "0")
        self.minimize.setChecked(self.work.get("minimize_while_playing") == "1")
        self.editor_package.setChecked(c.get("editor_package") != "0")
        self.mods_enabled.setChecked(c.get("mods_enabled") == "1")
        self.mods_loader.setText(c.get("mods_loader_dir"))
        self.mods_loader.setEnabled(self.mods_enabled.isChecked())
        self.xxmi_row.setEnabled(self.mods_enabled.isChecked())
        self.fps_unlock.setChecked(bool(mods.fps_setting(c)))
        limit = int(c.get("fps_limit")) if c.get("fps_limit").isdigit() else mods.FPS_DEFAULT
        if self.fps_limit.findData(limit) < 0:  # another number, set by hand in the config file
            self.fps_limit.addItem(f"{limit} FPS", limit)
        self.fps_limit.setCurrentIndex(self.fps_limit.findData(limit))
        self._update_fps_enabled()
        self.proton.setCurrentText(c.get("proton") or tr(AUTO_PROTON))
        idx = self.patch_source.findData(c.get("patch_source"))
        self.patch_source.setCurrentIndex(max(idx, 0))
        self.patch_file.setText(c.get("patch_file"))
        self._update_patch_file_enabled()
        self._update_game_state()
        self._reload_servers()

    def show_fps(self) -> None:
        """Scroll the Game page to the FPS setting."""
        area = self.stack.currentWidget()
        area.ensureWidgetVisible(self.fps_note)
        area.ensureWidgetVisible(self.fps_unlock)
        (self.fps_limit if self.fps_limit.isEnabled() else self.fps_unlock).setFocus()

    def _update_fps_enabled(self) -> None:
        on = self.mods_enabled.isChecked()
        self.fps_unlock.setEnabled(on)
        self.fps_limit.setEnabled(on and self.fps_unlock.isChecked())

    def _xxmi_busy(self, busy: bool) -> None:
        # The dialog stays open until XXMI is in place or its download was cancelled.
        for w in (*self._leave, self.mods_enabled):
            w.setEnabled(not busy)
        self.mods_loader.setEnabled(not busy and self.mods_enabled.isChecked())

    def reject(self) -> None:
        if not self.xxmi_row.busy:
            super().reject()

    def accept(self) -> None:
        if self.xxmi_row.busy:
            return
        text = self.game_dir.text().strip()
        if text and text != self.work.get("game_dir"):
            checked = check_game_folder(self, Path(text).expanduser())
            if checked is None:
                self.nav.setCurrentRow(self.PAGES.index(N_("Game")))
                return
            self.game_dir.setText(str(checked))
        super().accept()

    def apply(self) -> None:
        self._collect()
        self.work.save()

    def _collect(self) -> None:
        """Copy the fields into the working config (not saved yet)."""
        c = self.work
        accent = self.accent.currentData()
        c.set("accent", "" if accent == DEFAULT_ACCENT else (accent if accent != "custom" else c.get("accent")))
        c.set("local_server_dir", self.local_dir.text().strip())
        c.set("java", self.java.text().strip() or "java")
        proton = self.proton.currentText().strip()
        c.set("proton", "" if proton == tr(AUTO_PROTON) else proton)  # empty = automatic
        c.set("prefix", self.prefix.text().strip())
        c.set("minimize_while_playing", "1" if self.minimize.isChecked() else "0")
        c.set("editor_package", "1" if self.editor_package.isChecked() else "0")
        c.set("browser_redirect", "1" if self.browser_redirect.isChecked() else "0")
        c.set("game_dir", self.game_dir.text().strip())
        c.set("patch_source", self.patch_source.currentData())
        c.set("patch_file", self.patch_file.text().strip())
        c.set("background", self.background.text().strip())
        c.set("background_online", "1" if self.bg_online.isChecked() else "0")
        c.set("language", self.language.currentData() or "auto")
        nsfw = "1" if self.bg_nsfw.isChecked() else "0"
        if nsfw != c.get("background_nsfw"):
            wallpapers.clear()  # pictures saved under the other setting go
        c.set("background_nsfw", nsfw)
        c.set("android_mirror", self.android_mirror.text().strip())
        c.set("mods_enabled", "1" if self.mods_enabled.isChecked() else "0")
        c.set("mods_loader_dir", self.mods_loader.text().strip())
        # Never touched here, XXMI keeps what is set in XXMI itself.
        if self.fps_unlock.isChecked() or c.get("fps_unlock"):
            c.set("fps_unlock", "1" if self.fps_unlock.isChecked() else "0")
        c.set("fps_limit", str(self.fps_limit.currentData()))

    # -- behaviour -----------------------------------------------------------------
    @staticmethod
    def _swatch(color: str) -> QIcon:
        pix = QPixmap(16, 16)
        pix.fill(QColor(color))
        return QIcon(pix)

    def _set_accent(self, color: str) -> None:
        color = QColor(color or DEFAULT_ACCENT).name() if QColor(color or DEFAULT_ACCENT).isValid() \
            else DEFAULT_ACCENT
        idx = self.accent.findData(color)
        if idx < 0:
            idx = self.accent.count() - 1  # "Custom…" entry, shown with the colour
            self.accent.insertItem(idx, self._swatch(color), tr('Custom {color}').format(color=color), color)
        self.accent.setCurrentIndex(idx)

    def _accent_picked(self, idx: int) -> None:
        if self.accent.itemData(idx) != "custom":
            return
        c = QColorDialog.getColor(QColor(self.work.get("accent") or DEFAULT_ACCENT), self, tr("Accent colour"))
        self._set_accent(c.name() if c.isValid() else (self.work.get("accent") or DEFAULT_ACCENT))

    # profiles
    def _reload_profiles(self, select: str | None = None):
        self.profile_list.clear()
        active = self.work.active_profile()
        for name in self.work.profiles():
            item = QListWidgetItem(name + (tr("    —    active") if name == active else ""))
            item.setSizeHint(QSize(0, 36))
            item.setData(Qt.UserRole, name)
            self.profile_list.addItem(item)
            if name == (select or active):
                self.profile_list.setCurrentItem(item)

    def _selected_profile(self) -> str | None:
        item = self.profile_list.currentItem()
        return item.data(Qt.UserRole) if item else None

    def _ask_profile_name(self, title: str, text: str = "") -> str | None:
        name, ok = QInputDialog.getText(self, title, tr("Profile name:"), text=text)
        name = name.strip().replace("[", "").replace("]", "")
        if not ok or not name:
            return None
        if name in self.work.profiles() and name != text:
            QMessageBox.warning(self, APP_NAME, tr("A profile named '{name}' already exists.").format(name=name))
            return None
        return name

    def _new_profile(self):
        name = self._ask_profile_name(tr("New profile"))
        if name:
            self._collect()
            self.work.save_profile(name)
            self._reload_profiles(select=name)

    def _switch_profile(self):
        name = self._selected_profile()
        if name and name != self.work.active_profile():
            self._collect()
            self.work.switch_profile(name)
            self._load()

    def _rename_profile(self):
        old = self._selected_profile()
        new = old and self._ask_profile_name(tr("Rename profile"), old)
        if new:
            self.work.rename_profile(old, new)
            self._reload_profiles(select=new)

    def _remove_profile(self):
        name = self._selected_profile()
        if name and ask(self, tr("Remove profile"), tr("Remove profile '{name}'? The settings in use stay as they are.").format(name=name)):
            self.work.remove_profile(name)
            self._reload_profiles()

    # local server
    def _local_folder(self) -> Path:
        return Path(self.local_dir.text().strip() or local_server.DEFAULT_DIR).expanduser()

    def _show_hotfix(self):
        """Whether the selected server hands out the Windows hotfix."""
        inst = self._local_instance()
        on = windows_hotfix.region_file(inst.files / "data", inst.version).is_file()
        self.hotfix_off.setVisible(on)
        self.hotfix_state.setText(tr("✔ On: players get the hotfix for {version} from this PC once the local server has been started again.").format(version=inst.version) if on else tr("Off"))

    def _share_hotfix(self):
        inst = self._local_instance()
        game = Path(self.game_dir.text().strip()).expanduser() if self.game_dir.text().strip() else None
        have = windows_hotfix.downloaded_version(game)
        problem = ""
        if game is None:
            problem = tr("Set the game folder first.")
        elif self.main.local.running():
            problem = tr("Stop this server first (☰ → Stop local server).")
        elif not have:
            problem = tr("The game folder holds no finished hotfix download. Follow the steps above first.")
        elif have != inst.version:
            problem = tr("The hotfix is for game version {game}, the local server for {server}.").format(game=have, server=inst.version or "?")
        if problem:
            self.hotfix_state.setText(problem)
            return
        # The folder chosen above comes first, then one from config.json, else a new one.
        text = self.android_mirror.text().strip()
        own = "" if text else local_server.mirror_path(inst.folder)
        mirror = Path(text or own or windows_hotfix.DEFAULT_MIRROR).expanduser()
        self.hotfix_on.setEnabled(False)
        self.hotfix_state.setText(tr("Copying…"))

        def done(_file):
            self.hotfix_on.setEnabled(True)
            if not text and not own:
                self.android_mirror.setText(str(mirror))
            self._check_android()
            self._show_hotfix()

        def failed(msg):
            self.hotfix_on.setEnabled(True)
            self.hotfix_state.setText("✘ " + msg)
        run_bg(lambda: windows_hotfix.share(game, mirror, inst.files / "data"), done, failed, owner=self)

    def _hotfix_turn_off(self):
        inst = self._local_instance()
        try:
            windows_hotfix.turn_off(inst.files / "data", inst.version)
        except OSError as e:
            self.hotfix_state.setText(f"✘ {e}")
            return
        self._show_hotfix()

    def _check_local(self):
        self._show_hotfix()
        inst, java = self._local_instance(), self.java.text().strip() or "java"
        folder = inst.files
        installed = self._has_local()
        self.local_state.setText(tr("Checking…"))

        def show(found):
            name, issues, new_server, new_resources = found
            self.dl_server.setText(tr("Update server") if installed else tr("Download server"))
            head = tr('Server: {name}').format(name=name) if name else tr("Server: not downloaded yet")
            mongo = mongodb.installed_version()
            head += tr(' · MongoDB: {mongo}').format(mongo=mongo) if mongo else ""
            own_java = java_runtime.installed_version()
            head += tr(' · Java: {own_java}').format(own_java=own_java) if own_java else ""
            if issues:
                body = "<br>".join("✘ " + i for i in issues)
                body += (tr('<br>Help: <a href="{SETUP_GUIDE}">server setup guide</a>').format(SETUP_GUIDE=local_server.SETUP_GUIDE))
            else:
                body = tr("✔ Ready. Start it with ☰ → Start local server.")
            news = ([tr("Grasscutter server") + ": " + tr("update available: {version}").format(version=new_server)]
                    if new_server else [])
            news += [tr("Resource pack") + ": " + tr("update available")] if new_resources else []
            body += "".join(f'<br><span style="color:#f5b83d">⬆ {n}</span>' for n in news)
            self.local_state.setText(f"{head}<br>{body}")
        run_bg(lambda: (local_server.server_name(folder), local_server.problems(folder, java),
                        local_server.server_update(folder, inst.version),
                        local_server.resources_update(folder, inst.version)),
               show, owner=self)

    def _local_instance(self) -> local_server.Instance:
        """The server on this PC the settings show: the one the main window acts on."""
        return local_server.instance(self._local_folder(), self.main._local_key())

    def _has_local(self) -> bool:
        return any(s.local_key for s in self.work.servers())

    def _run_download(self, work, done_text: str, name: str = N_("Download")):
        buttons = (self.dl_server, self.dl_mongo, self.dl_java)
        for b in buttons:
            b.setEnabled(False)
        self.dl_row.name.setText(tr(name))
        self.dl_row.tick(None, tr("Starting…"))
        self.dl_row.show()

        def finish(result):
            for b in buttons:
                b.setEnabled(True)
            self.dl_row.done()
            QMessageBox.information(self, APP_NAME, done_text.format(result=result))
            self._check_local()

        def fail(msg):
            for b in buttons:
                b.setEnabled(True)
            self.dl_row.failed(msg)
            self.local_state.setText(f"✘ {msg}")
        run_bg(work, finish, fail, owner=self)

    def _forget_pictures(self):
        wallpapers.clear()
        QMessageBox.information(self, APP_NAME, tr("Saved background pictures removed."))

    def _run_wizard(self):
        self.reject()
        QTimer.singleShot(0, self.main.open_wizard)

    def _backup_blocked(self) -> bool:
        if self.main.local.running():
            QMessageBox.information(self, APP_NAME, tr("Stop the local server first (☰ → Stop local "
                                    "server), so the database files are complete."))
            return True
        return False

    def _backup(self):
        if self._backup_blocked():
            return
        import time as _time
        name = f"gclauncher-backup-{_time.strftime('%Y-%m-%d')}.zip"
        dest = QFileDialog.getSaveFileName(self, tr("Back up database"), str(Path.home() / name),
                                           tr("Backup (*.zip)"))[0]
        if not dest:
            return
        folder = self._local_instance().folder
        self.local_state.setText(tr("Writing the backup…"))
        run_bg(lambda: backup.create(Path(dest), folder),
               lambda p: (self.local_state.setText(tr('✔ Backup saved: {p}').format(p=p)),
                          QMessageBox.information(self, APP_NAME, tr('Backup saved:\n{p}').format(p=p))),
               lambda m: self.local_state.setText(f"✘ {m}"), owner=self)

    def _restore(self):
        if self._backup_blocked():
            return
        src = QFileDialog.getOpenFileName(self, tr("Restore backup"), str(Path.home()),
                                          tr("Backup (*.zip)"))[0]
        if not src:
            return
        try:
            info = backup.read_manifest(Path(src))
        except backup.BackupError as e:
            QMessageBox.warning(self, APP_NAME, str(e))
            return
        if not ask(self, APP_NAME, tr("Restore the backup from {get}?\n\nIt replaces the local server's accounts and characters. The current database is kept next to it as a copy.").format(get=info.get('created'))):
            return
        folder = self._local_instance().folder
        self.local_state.setText(tr("Restoring…"))
        run_bg(lambda: backup.restore(Path(src), folder),
               lambda _m: self.local_state.setText(tr("✔ Backup restored. Start the local server to use it.")),
               lambda m: self.local_state.setText(f"✘ {m}"), owner=self)

    def _download_java(self):
        self._run_download(lambda: java_runtime.download(self.progress.emit, self.tick.emit),
                           tr("Java {result} is ready."), tr("Java 21"))

    def _download_mongo(self):
        self._run_download(lambda: mongodb.download(self.progress.emit, self.tick.emit),
                           tr("MongoDB {result} is ready."), tr("MongoDB 8.0"))

    def _server_window(self):
        """The window that makes the first server on this PC, or updates the selected one."""
        if not self._has_local():
            self.reject()
            QTimer.singleShot(0, self.main.new_local_server)
            return
        for key, field in (("local_server_dir", self.local_dir), ("java", self.java),
                           ("game_dir", self.game_dir), ("android_mirror", self.android_mirror)):
            self.work.set(key, field.text().strip())
        from .wizard import UpdateLocalServer
        dlg = UpdateLocalServer(self.main, self.work, self.main._local_key())
        dlg.exec()
        dlg.deleteLater()
        self._check_local()

    def _clear_browser_cache(self):
        text = self.game_dir.text().strip()
        if not text:
            QMessageBox.information(self, APP_NAME, tr("Set the game folder first."))
            return
        browser_proxy.clear_browser_cache(Path(text).expanduser())
        QMessageBox.information(self, APP_NAME, tr("In-game browser cache cleared."))

    def _update_game_state(self):
        text = self.game_dir.text().strip()
        self.game_state.setText(game_state_text(Path(text).expanduser() if text else None))

    def _update_patch_file_enabled(self):
        self.patch_file.setEnabled(self.patch_source.currentData() == "file")

    def _reload_servers(self, select: str | None = None):
        self.server_list.clear()
        active = select or self.work.get("active_server")
        for s in self.work.servers():
            item = QListWidgetItem(f"{s.name}    —    {s.address}")
            item.setSizeHint(QSize(0, 36))
            item.setData(Qt.UserRole, s.name)
            self.server_list.addItem(item)
            if s.name == active:
                self.server_list.setCurrentItem(item)

    def _selected_server(self) -> Server | None:
        item = self.server_list.currentItem()
        return self.work.server(item.data(Qt.UserRole)) if item else None

    def _add_server(self):
        dlg = ServerDialog(self)
        if dlg.exec():
            srv = dlg.value()
            self.work.save_server(srv)
            self._reload_servers(select=srv.name)

    def _edit_server(self):
        srv = self._selected_server()
        if not srv:
            return self._add_server()
        dlg = ServerDialog(self, srv)
        if dlg.exec():
            new = dlg.value()
            self.work.save_server(new, old_name=srv.name)
            if self.work.get("active_server") == srv.name:
                self.work.set("active_server", new.name)
            self._reload_servers(select=new.name)

    def _remove_server(self):
        srv = self._selected_server()
        if srv and ask(self, tr("Remove server"), tr("Remove '{name}'?").format(name=srv.name)):
            self.work.remove_server(srv.name)
            self._reload_servers()

    def _download_proton(self):
        self.dl_proton.setEnabled(False)
        self.proton_status.setText(tr("Downloading dwproton…"))
        run_bg(
            lambda: runner.ensure_dwproton(progress=lambda m: None),
            self._proton_downloaded,
            lambda e: (self.dl_proton.setEnabled(True), self.proton_status.setText(tr('Failed: {e}').format(e=e))),
            owner=self,
        )

    def _proton_downloaded(self, path):
        self.dl_proton.setEnabled(True)
        self.proton_status.setText(tr('Installed: {name}').format(name=Path(path).name))

    def _check_updates(self):
        self.check_btn.setEnabled(False)
        self.update_status.setText(tr("Checking…"))

        def done(up):
            self.check_btn.setEnabled(True)
            if up:
                self.update_status.setText(tr('Version {version} is available — use the update button above the links on the right.').format(version=up.version))
                self.main._on_update_check(up)
            else:
                self.update_status.setText(tr("You are on the latest version (or GitHub is unreachable)."))
        run_bg(updater.check, done, owner=self)

    def _edit_ini(self):
        self.apply()  # the file should reflect what is on screen before raw editing
        if ConfigEditor(self, self.work.path).exec():
            self.work = Config(self.work.path)
            self._load()

    # -- placement -----------------------------------------------------------------
    def showEvent(self, e):  # noqa: N802
        p = self.parentWidget()
        if p:
            geo = p.geometry()
            self.resize(min(920, geo.width() - 60), min(580, geo.height() - 60))
            self.move(geo.center() - self.rect().center())
        super().showEvent(e)


# ---------------------------------------------------------------------------
# Main window
# ---------------------------------------------------------------------------

class Background(QWidget):
    """The picture behind everything: scaled to cover the window, darkened left and at the bottom
    so the text on top stays readable."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._src: QPixmap | None = None
        self._scaled: QPixmap | None = None

    def set_pixmap(self, pix: QPixmap | None) -> None:
        self._src = pix
        self._scaled = None
        self.update()

    def resizeEvent(self, e):  # noqa: N802
        self._scaled = None
        super().resizeEvent(e)

    def paintEvent(self, _e):  # noqa: N802
        p = QPainter(self)
        r = self.rect()
        if self._src and not self._src.isNull():
            # Scale in device pixels: with display scaling (125 %, 150 %, …) a logical-size
            # pixmap would be stretched up again and look blurry.
            dpr = self.devicePixelRatioF()
            want = r.size() * dpr
            if self._scaled is None or self._scaled.size() != want:
                big = self._src.scaled(want, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
                x = (big.width() - want.width()) // 2
                y = (big.height() - want.height()) // 3
                self._scaled = big.copy(x, y, want.width(), want.height())
                self._scaled.setDevicePixelRatio(dpr)
            p.drawPixmap(0, 0, self._scaled)
        else:
            p.fillRect(r, QColor("#141a46"))
        left = QLinearGradient(0, 0, r.width(), 0)
        left.setColorAt(0.0, QColor(8, 10, 25, 215))
        left.setColorAt(0.42, QColor(8, 10, 25, 120))
        left.setColorAt(0.68, QColor(8, 10, 25, 0))
        p.fillRect(r, left)
        bottom = QLinearGradient(0, r.height(), 0, 0)
        bottom.setColorAt(0.0, QColor(8, 10, 25, 200))
        bottom.setColorAt(0.35, QColor(8, 10, 25, 0))
        p.fillRect(r, bottom)
        p.end()


class ServerTile(QToolButton):
    """One saved server on the rail: the game's icon, its name and an online dot."""

    def __init__(self, srv: Server, icon: QPixmap | None):
        super().__init__(objectName="tile")
        self.srv = srv
        self._icon = icon
        self.online: bool | None = None
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
        self.setIconSize(QSize(50, 50))
        self.setFixedSize(72, 80)
        fm = QFontMetrics(self.font())
        self.setText(fm.elidedText(srv.name, Qt.ElideRight, 62))
        self.setToolTip(self._where())
        self._paint()

    def _where(self) -> str:
        return f"{self.srv.name} · " + (tr("server on this PC") if self.srv.local_key else self.srv.address)

    def set_online(self, online: bool | None, detail: str = "") -> None:
        self.online = online
        self.setToolTip(self._where() + (f"\n{detail}" if detail else ""))
        self._paint()

    def _paint(self) -> None:
        size = 100
        pix = QPixmap(size, size)
        pix.fill(Qt.transparent)
        p = QPainter(pix)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(4, 4, 88, 88), 22, 22)
        p.setClipPath(clip)
        if self._icon and not self._icon.isNull():
            p.drawPixmap(4, 4, 88, 88, self._icon)
        else:
            p.fillRect(QRectF(4, 4, 88, 88), QColor("#26306e"))
            if paths.ICON.is_file():
                p.drawPixmap(14, 14, 68, 68, QPixmap(str(paths.ICON)))
        p.setClipping(False)
        color = {True: "#5ad08a", False: "#ef6b6b"}.get(self.online, "#8a8fa8")
        p.setPen(QPen(QColor("#14162a"), 5))
        p.setBrush(QColor(color))
        p.drawEllipse(QPointF(84, 84), 12, 12)
        p.end()
        self.setIcon(QIcon(pix))


def two_lines(text: str, font: QFont, width: float) -> list[str]:
    """The text broken into at most two lines, the second one shortened if it is still too long."""
    layout = QTextLayout(text, font)
    layout.beginLayout()
    line = layout.createLine()
    line.setLineWidth(width)
    layout.endLayout()
    rest = text[line.textLength():].strip()
    first = text[:line.textLength()].rstrip()
    return [first, QFontMetrics(font).elidedText(rest, Qt.ElideRight, int(width))] if rest else [first]


class NewsBanner(QWidget):
    """The big card on top of the news: the newest entries in turn, with their first points."""

    POINTS = 3  # of up to two lines each
    LINE = 18

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(200)
        self.setCursor(Qt.PointingHandCursor)
        self.items: list[news.NewsItem] = []
        self.index = 0
        self.timer = QTimer(self, interval=9000, timeout=self.advance)
        self.timer.start()

    def set_items(self, items: list[news.NewsItem]) -> None:
        self.items = items[:3]
        self.index = 0
        self.update()

    def advance(self) -> None:
        if len(self.items) > 1:
            self.index = (self.index + 1) % len(self.items)
            self.update()

    def _dots_x(self) -> float:
        return self.width() - 20 - 22 * len(self.items)

    def mouseReleaseEvent(self, e):  # noqa: N802
        if e.button() != Qt.LeftButton or not self.items:
            return
        # The dots at the top right switch the entry; anywhere else opens it.
        x, y = e.position().x(), e.position().y()
        if y < 34 and x > self._dots_x():
            slot = int((x - self._dots_x()) // 22)
            self.index = max(0, min(slot, len(self.items) - 1))
            self.timer.start()
            self.update()
            return
        open_url(self.items[self.index].url)

    def paintEvent(self, _e):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect())
        accent = QColor(accent_colors(QApplication.instance().property("accent") or "")[0])
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 255, 255, 14))
        p.drawRoundedRect(r, 10, 10)
        p.setBrush(accent)
        p.drawRoundedRect(QRectF(0, 14, 4, r.height() - 28), 2, 2)
        if not self.items:
            p.end()
            return
        item = self.items[self.index]
        left, width = 18.0, r.width() - 36
        f = QFont(self.font())
        f.setPointSizeF(8.5)
        f.setBold(True)
        p.setFont(f)
        p.setPen(accent)
        p.drawText(QRectF(left, 12, width, 18), Qt.AlignLeft | Qt.AlignVCenter,
                   f"{tr(item.source).upper()} · {i18n.date(item.date)}")
        for i in range(len(self.items)):
            p.setPen(Qt.NoPen)
            p.setBrush(accent if i == self.index else QColor(255, 255, 255, 90))
            w = 18 if i == self.index else 8
            p.drawRoundedRect(QRectF(self._dots_x() + 4 + i * 22, 17, w, 8), 4, 4)
        f.setPointSizeF(14)
        f.setWeight(QFont.ExtraBold)
        p.setFont(f)
        p.setPen(QColor("#ffffff"))
        p.drawText(QRectF(left, 32, width, 28), Qt.AlignLeft | Qt.AlignVCenter,
                   QFontMetrics(f).elidedText(item.title, Qt.ElideRight, int(width)))
        f.setPointSizeF(9.5)
        f.setWeight(QFont.Normal)
        p.setFont(f)
        points = item.points[: self.POINTS] or ([item.summary] if item.summary else [])
        y = 66.0
        for point in points:
            p.setPen(Qt.NoPen)
            p.setBrush(accent)
            p.drawEllipse(QRectF(left + 1, y + 7, 5, 5))
            p.setPen(QColor(222, 226, 242))
            for line in two_lines(point, f, width - 14):
                p.drawText(QRectF(left + 14, y, width - 14, self.LINE), Qt.AlignLeft | Qt.AlignVCenter, line)
                y += self.LINE
            y += 6
        p.end()


class NewsRow(QFrame):
    """One line in the news list: source, title, date; a click opens it."""

    def __init__(self, item: news.NewsItem):
        super().__init__(objectName="newsrow")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.url = item.url
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(f"{item.title}\n{item.summary}" if item.summary else item.title)
        h = QHBoxLayout(self)
        h.setContentsMargins(6, 4, 6, 4)
        h.setSpacing(8)
        src = QLabel(tr(item.source).upper(), objectName="newssrc")
        src.setFixedWidth(64)
        h.addWidget(src)
        title = QLabel(objectName="newsrowtitle")
        title.setText(QFontMetrics(title.font()).elidedText(item.title, Qt.ElideRight, 380))
        h.addWidget(title, 1)
        h.addWidget(QLabel(i18n.date(item.date, year=False), objectName="newsdate"))

    def mouseReleaseEvent(self, e):  # noqa: N802
        if e.button() == Qt.LeftButton and self.rect().contains(e.position().toPoint()):
            open_url(self.url)
        super().mouseReleaseEvent(e)


def _styled(w: QWidget) -> QWidget:
    w.setAttribute(Qt.WA_StyledBackground, True)
    return w


SLOW_PROBE = 10.0  # seconds for the second try: a server far away or behind a VPN
MINIMIZE_AFTER = 5000  # ms after the game was started


class MainWindow(QMainWindow):
    progress = Signal(str)  # status text from worker threads (e.g. dwproton download)
    editor_tick = Signal(object)  # the level editor's program being installed: fraction or None
    loader_tick = Signal(object, str)  # XXMI / GIMI being installed: fraction (or None), detail

    def __init__(self, cfg: Config):
        super().__init__()
        self.cfg = cfg
        self.proc: subprocess.Popen | None = None
        self.patch_retry = QTimer(self, interval=30_000, singleShot=True)
        self.patch_retry.timeout.connect(lambda: self.patch_info or self.load_patch(online=True))
        self._launching = False  # from the click on Start Game until self.proc is set
        self._minimized_for_game = False
        self.browser_session: browser_proxy.Session | None = None
        self.local = local_server.LocalServer()
        self.patch_info: patch.PatchInfo | None = None
        self.server_version = ""
        self.server_online: bool | None = None  # None until the first status check answers
        self.statuses: dict[str, server.Status] = {}
        self.active_name = ""
        self.tiles: dict[str, ServerTile] = {}
        self.news_items: list[news.NewsItem] = []
        self.story = news.cached_story()
        self.session_via: bool | None = None  # an admin helper runs the game (with XXMI?)
        self.picture: wallpapers.Picture | None = None
        self.update_info: updater.Update | None = None
        self._restart_path: Path | None = None  # updated AppImage waiting for a restart
        self._launch_action = None
        self.setWindowTitle(f"{APP_NAME} {__version__}")
        self.resize(1280, 720)
        self.setMinimumSize(1060, 640)

        root = _styled(QWidget(objectName="root"))
        self.setCentralWidget(root)
        self.bg = Background(root)
        self.dimmer = _styled(QWidget(root, objectName="dimmer"))
        self.dimmer.hide()

        h = QHBoxLayout(root)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        h.addWidget(self._build_rail())
        body = QHBoxLayout()
        body.setContentsMargins(40, 34, 24, 18)
        body.setSpacing(20)
        left = QVBoxLayout()
        left.setSpacing(0)
        left.addLayout(self._build_header())
        left.addStretch(1)
        left.addWidget(self._build_news(), alignment=Qt.AlignLeft)
        body.addLayout(left, 1)
        body.addLayout(self._build_right())
        h.addLayout(body, 1)
        self.progress.connect(lambda m: self.play_hint.setText(m))

        self.apply_background(startup=True)
        self.refresh_news()
        run_bg(news.fetch_story, self._story_loaded, owner=self)
        self.reload_servers()
        self.refresh_game_state()
        self.recover_crashed_session()
        self.load_patch(online=True)

        run_bg(updater.check, self._on_update_check)
        if updater.running_appimage() and not updater.desktop_integrated():
            run_bg(lambda: (updater.integrate_desktop(), None)[1])

        self.status_timer = QTimer(self, interval=10_000, timeout=self.refresh_status)
        self.status_timer.start()
        self.refresh_local_state()
        self.check_local_update()
        self.update_mod_loader()
        self.refresh_profile_state()
        QTimer.singleShot(400, self._first_run)
        self.proc_timer = QTimer(self, interval=1_000, timeout=self.poll_game)

    # -- construction ------------------------------------------------------------
    def _build_rail(self) -> QWidget:
        rail = _styled(QFrame(objectName="rail"))
        rail.setFixedWidth(92)
        v = QVBoxLayout(rail)
        v.setContentsMargins(10, 16, 10, 14)
        v.setSpacing(8)
        if paths.ICON.is_file():
            logo = QLabel()
            logo.setPixmap(QPixmap(str(paths.ICON)).scaled(50, 50, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            logo.setToolTip(f"{APP_NAME} {__version__}")
            v.addWidget(logo, alignment=Qt.AlignHCenter)
        v.addSpacing(6)
        v.addWidget(QLabel(tr("SERVERS"), objectName="raillabel"), alignment=Qt.AlignHCenter)
        holder = QWidget()
        self.tile_box = QVBoxLayout(holder)
        self.tile_box.setContentsMargins(0, 0, 0, 0)
        self.tile_box.setSpacing(6)
        self.tile_box.setAlignment(Qt.AlignTop | Qt.AlignHCenter)
        scroll = QScrollArea()
        scroll.setWidget(holder)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        scroll.setStyleSheet("QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }"
                             "QScrollBar:vertical { width: 4px; background: transparent; }"
                             "QScrollBar::handle:vertical { background: rgba(255,255,255,60); border-radius: 2px; }")
        v.addWidget(scroll, 1)
        add = QToolButton(objectName="addtile")
        add.setIcon(svg_icon("plus"))
        add.setIconSize(QSize(20, 20))
        add.setFixedSize(60, 38)
        add.setToolTip(tr("Add a server, or make a new one on this PC"))
        add.setCursor(Qt.PointingHandCursor)
        add.setPopupMode(QToolButton.InstantPopup)
        add_menu = QMenu(add)
        add_menu.addAction(svg_icon("link"), tr("Add a server by its address…"), self.add_server)
        add_menu.addAction(svg_icon("server"), tr("New server on this PC…"), self.new_local_server)
        add.setMenu(add_menu)
        add.setStyleSheet("QToolButton::menu-indicator { image: none; }")
        v.addWidget(add, alignment=Qt.AlignHCenter)
        self.server_count = QLabel("", objectName="railcount")
        v.addWidget(self.server_count, alignment=Qt.AlignHCenter)
        v.addSpacing(10)
        self.mods_btn = mods_btn = QToolButton(objectName="cog")
        mods_btn.setIcon(svg_icon("puzzle"))
        mods_btn.setIconSize(QSize(24, 24))
        mods_btn.setFixedSize(46, 46)
        mods_btn.setToolTip(tr("Mods"))
        mods_btn.setCursor(Qt.PointingHandCursor)
        mods_btn.clicked.connect(self.open_mods)
        v.addWidget(mods_btn, alignment=Qt.AlignHCenter)
        mods_btn.setVisible(self.cfg.get("mods_enabled") == "1")
        cog = QToolButton(objectName="cog")
        cog.setIcon(svg_icon("gear"))
        cog.setIconSize(QSize(24, 24))
        cog.setFixedSize(46, 46)
        cog.setToolTip(tr("Settings"))
        cog.setCursor(Qt.PointingHandCursor)
        cog.clicked.connect(lambda: self.open_settings())
        v.addWidget(cog, alignment=Qt.AlignHCenter)
        ver = QLabel(f"{APP_NAME}\nv{__version__}", objectName="railver")
        ver.setAlignment(Qt.AlignHCenter)
        v.addWidget(ver, alignment=Qt.AlignHCenter)
        return rail

    def _build_header(self) -> QVBoxLayout:
        v = QVBoxLayout()
        v.setSpacing(6)
        kick = QHBoxLayout()
        kick.setSpacing(10)
        self.kicker = QLabel(tr("◆  GAME"), objectName="kicker")
        kick.addWidget(self.kicker)
        self.pill = QLabel("", objectName="pill")
        self.pill.hide()
        kick.addWidget(self.pill)
        kick.addStretch()
        v.addLayout(kick)
        self.headline = QLabel("", objectName="headline")
        self.headline.setWordWrap(True)
        self.headline.setMaximumWidth(680)
        v.addWidget(self.headline)
        self.headsub = QLabel("", objectName="headsub")
        self.headsub.setTextFormat(Qt.RichText)
        v.addWidget(self.headsub)
        self.headsub2 = QLabel("", objectName="headsub2")
        v.addWidget(self.headsub2)
        v.addSpacing(8)
        row = QHBoxLayout()
        row.setSpacing(10)
        works = QPushButton(tr("What works"), objectName="ghost")
        works.setCursor(Qt.PointingHandCursor)
        works.setToolTip(tr("What works on the server and what does not"))
        works.clicked.connect(lambda: open_url(news.STATUS_PAGE))
        row.addWidget(works)
        self.next_bg = self._round_button("image", tr("Next background"), self.next_background, "round", 36)
        row.addWidget(self.next_bg)
        row.addStretch()
        v.addLayout(row)
        return v

    def _round_button(self, icon: str, tip: str, slot, name: str = "round", size: int = 36) -> QToolButton:
        b = QToolButton(objectName=name)
        b.setIcon(svg_icon(icon))
        b.setIconSize(QSize(size // 2, size // 2))
        b.setFixedSize(size, size)
        b.setToolTip(tip)
        b.setCursor(Qt.PointingHandCursor)
        b.clicked.connect(slot)
        return b

    def _build_news(self) -> QWidget:
        card = _styled(QFrame(objectName="newscard"))
        card.setFixedWidth(600)
        v = QVBoxLayout(card)
        v.setContentsMargins(14, 14, 14, 10)
        v.setSpacing(6)
        self.banner = NewsBanner()
        v.addWidget(self.banner)
        tabs = QHBoxLayout()
        tabs.setContentsMargins(4, 6, 0, 0)
        tabs.setSpacing(0)
        self.news_tabs = QButtonGroup(card)
        for name in (N_("All"), N_("Server"), N_("Launcher"), N_("Android")):
            b = QPushButton(tr(name), objectName="tab")
            b.setProperty("source", name)
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setChecked(name == "All")
            b.clicked.connect(self._show_news_list)
            self.news_tabs.addButton(b)
            tabs.addWidget(b)
        tabs.addStretch()
        tabs.addWidget(self._round_button("refresh", tr("Reload news"), self.refresh_news, "round", 28))
        v.addLayout(tabs)
        self.news_list = QVBoxLayout()
        self.news_list.setSpacing(0)
        v.addLayout(self.news_list)
        self.news_empty = QLabel(tr("Loading…"), objectName="newsempty")
        v.addWidget(self.news_empty)
        return card

    def _build_status_card(self) -> QWidget:
        card = _styled(QFrame(objectName="card"))
        g = QGridLayout(card)
        g.setContentsMargins(16, 10, 16, 10)
        g.setHorizontalSpacing(14)
        g.setVerticalSpacing(4)

        def row(r: int, key: str) -> QLabel:
            label = QLabel(key, objectName="key")
            g.addWidget(label, r, 0, Qt.AlignTop)
            val = QLabel("…", objectName="val")
            val.key_label = label
            val.setTextFormat(Qt.RichText)
            val.setWordWrap(True)
            g.addWidget(val, r, 1)
            return val

        self.game_state = row(0, tr("Game"))
        self.game_state.linkActivated.connect(lambda _l: self._fps_menu().exec(QCursor.pos()))
        self.patch_label = row(1, tr("Patch"))
        self.proton_label = row(2, tr("Proton"))
        if not runner.needs_proton():
            self.proton_label.hide()
            self.proton_label.key_label.hide()
        self.mods_label = row(3, tr("Mods"))
        self.mods_label.linkActivated.connect(self._mods_link)
        self.profile_label = row(4, tr("Profile"))
        self.local_label = row(5, tr("This PC"))
        # The state and its start / stop button share the value column, so other rows keep their width.
        g.removeWidget(self.local_label)
        # In a widget of its own: a hidden widget leaves the grid alone, an empty layout does not.
        self.local_row = QWidget()
        local_box = QHBoxLayout(self.local_row)
        local_box.setContentsMargins(0, 0, 0, 0)
        local_box.setSpacing(8)
        local_box.addWidget(self.local_label, 1)
        self.local_label.linkActivated.connect(
            lambda _l: open_path(local_server.log_file(self._local_folder())))
        self.local_up = QPushButton(tr("Update"), objectName="rowbtn")
        self.local_up.setProperty("update", "true")
        self.local_up.setCursor(Qt.PointingHandCursor)
        self.local_up.clicked.connect(self.update_local_server)
        self.local_up.hide()
        local_box.addWidget(self.local_up, 0, Qt.AlignVCenter)
        self._loader_updating = False
        self.loader_tick.connect(self._on_loader_tick)
        self.editor_tick.connect(self._on_editor_tick)
        self._editor_cancel: threading.Event | None = None  # set while it is being fetched
        # Start / stop of the server on this PC, in plain sight next to its state.
        self.local_btn = QPushButton(objectName="rowbtn")
        self.local_btn.setCursor(Qt.PointingHandCursor)
        self.local_btn.clicked.connect(self.toggle_local_server)
        local_box.addWidget(self.local_btn, 0, Qt.AlignVCenter)
        g.addWidget(self.local_row, 5, 1)
        self._local_since: float | None = None  # set while the local server starts up
        self.editor_label = row(6, tr("Level editor"))  # only shown while something happens
        self._show_editor("")
        self._local_stopping = False
        self.local_watch = QTimer(self, interval=1_000, timeout=self._watch_local)
        # State and player count of a server elsewhere (the one on this PC has its own row).
        self._row_keys = {lbl: g.itemAtPosition(r, 0).widget() for r, lbl in
                          ((4, self.profile_label), (5, self.local_label))}
        g.setColumnStretch(1, 1)
        from .mods_ui import job  # imports this module, so not at the top
        job().changed.connect(lambda: self.refresh_mods_state(online=False))
        QTimer.singleShot(0, self.refresh_mods_state)
        return card

    def _build_right(self) -> QVBoxLayout:
        v = QVBoxLayout()
        v.setSpacing(10)
        top = QHBoxLayout()
        top.addStretch()
        self.update_btn = QPushButton(objectName="update")
        self.update_btn.hide()
        self.update_btn.clicked.connect(self.on_update_clicked)
        top.addWidget(self.update_btn, alignment=Qt.AlignTop)
        links = QVBoxLayout()
        links.setSpacing(10)
        for icon, tip, url in PROJECT_LINKS:
            links.addWidget(self._round_button(icon, tr(tip), lambda _=False, u=url: open_url(u), "link", 40))
        links.addWidget(self._round_button("user", tr("Account page: create an account or change the "
                                           "password"), self.open_account_page, "link", 40))
        top.addLayout(links)
        v.addLayout(top)
        v.addStretch(1)
        status = self._build_status_card()
        status.setFixedWidth(430)
        v.addWidget(status, alignment=Qt.AlignRight)
        self.busy = QProgressBar(objectName="busy")
        self.busy.setRange(0, 0)
        self.busy.setTextVisible(False)
        self.busy.setFixedHeight(4)
        self.busy.hide()
        v.addWidget(self.busy)
        launch_row = QHBoxLayout()
        launch_row.setSpacing(12)
        launch_row.addStretch()
        self.play = QPushButton(tr("Start Game"), objectName="launch")
        self.play.setCursor(Qt.PointingHandCursor)
        self.play.setMinimumWidth(320)
        self.play.setIcon(play_badge(self.cfg.get("accent")))
        self.play.setIconSize(QSize(34, 34))
        self.play.clicked.connect(self.on_launch_clicked)
        launch_row.addWidget(self.play)
        self.menu_btn = QToolButton(objectName="menubtn")
        self.menu_btn.setIcon(svg_icon("menu"))
        self.menu_btn.setIconSize(QSize(24, 24))
        self.menu_btn.setToolTip(tr("Quick actions"))
        self.menu_btn.setCursor(Qt.PointingHandCursor)
        self.menu_btn.setPopupMode(QToolButton.InstantPopup)
        self.menu_btn.setMenu(self._build_quick_menu())
        launch_row.addWidget(self.menu_btn)
        v.addLayout(launch_row)
        self.play_hint = QLabel("", objectName="hint")
        self.play_hint.setAlignment(Qt.AlignRight)
        self.play_hint.setWordWrap(True)
        self.play_hint.setFixedWidth(430)
        v.addWidget(self.play_hint, alignment=Qt.AlignRight)
        self.credit = QLabel("", objectName="credit")
        self.credit.setTextFormat(Qt.RichText)
        self.credit.setOpenExternalLinks(True)
        v.addWidget(self.credit, alignment=Qt.AlignRight)
        return v

    def _build_quick_menu(self) -> QMenu:
        """Actions only; every setting stays behind the gear."""
        m = QMenu(self)
        self.act_patch = m.addAction(tr("Update patch now"), lambda: self.load_patch(online=True))
        self.act_restore = m.addAction(tr("Restore original game files"), self.restore_game_files)
        self.act_proton = m.addAction(tr("Download / update dwproton"), self.download_proton)
        self.act_webcache = m.addAction(tr("Clear in-game browser cache"), self.clear_browser_cache)
        m.addSeparator()
        m.addAction(tr("Add server…"), self.add_server)
        m.addAction(tr("New server on this PC…"), self.new_local_server)
        self.act_edit_server = m.addAction(tr("Edit this server…"), self.edit_server)
        self.act_remove_server = m.addAction(tr("Remove this server"), self.remove_server)
        self.profile_menu = m.addMenu(tr("Profile"))
        m.addAction(tr("Open account page"), self.open_account_page)
        self.act_local = m.addAction(tr("Start local server"), self.toggle_local_server)
        self.act_local_up = m.addAction(tr("Update local server…"), self.update_local_server)
        m.addAction(tr("Open local server log"), lambda: open_path(local_server.log_file(self._local_folder())))
        m.addSeparator()
        m.addAction(tr("Open game folder"), self.open_game_folder)
        m.addAction(tr("Open game log"), lambda: open_path(paths.GAME_LOG))
        act_prefix = m.addAction(tr("Open Wine prefix"), lambda: open_path(self.cfg.prefix))
        act_prefix.setVisible(runner.needs_proton())
        self.act_proton.setVisible(runner.needs_proton())
        m.addAction(tr("Open config folder"), lambda: open_path(paths.CONFIG_DIR))
        m.addSeparator()
        m.addAction(tr("Settings…"), lambda: self.open_settings())
        m.aboutToShow.connect(self._update_quick_menu)
        return m

    def _update_quick_menu(self):
        idle = self.proc is None and not self._launching
        for act in (self.act_patch, self.act_restore, self.act_proton, self.act_webcache,
                    self.act_edit_server, self.act_remove_server):
            act.setEnabled(idle)
        has_server = self.current_server() is not None
        self.act_edit_server.setEnabled(idle and has_server)
        self.act_remove_server.setEnabled(idle and has_server)
        gd = self.cfg.game_dir
        self.act_restore.setEnabled(idle and bool(gd) and patch.is_applied(gd))
        self.act_local_up.setEnabled(idle and any(s.local_key for s in self.cfg.servers()))
        self.act_local.setText(tr("Stop local server") if self.local.running() else tr("Start local server"))
        self.profile_menu.clear()
        active = self.cfg.active_profile()
        for name in self.cfg.profiles():
            act = self.profile_menu.addAction(name, lambda n=name: self.switch_profile(n))
            act.setCheckable(True)
            act.setChecked(name == active)
            act.setEnabled(idle)
        if self.cfg.profiles():
            self.profile_menu.addSeparator()
        self.profile_menu.addAction(tr("Manage profiles…"), lambda: self.open_settings("Profiles"))

    # -- self update -------------------------------------------------------------
    def _on_update_check(self, up):
        if self._restart_path:
            return  # an update is already installed and waits for the restart
        self.update_info = up
        if up:
            self.update_btn.setText(tr('⬆  Update to v{version}').format(version=up.version))
            self.update_btn.show()

    def on_update_clicked(self):
        up = self.update_info
        if not up:
            return
        if not updater.running_build():
            open_url(up.url)
            return
        if self._restart_path:
            self.restart_launcher()
            return
        if not ask(self, APP_NAME, tr('Download and install GCLauncher v{version}?\nWhen it is done, a restart button appears here.').format(version=up.version)):
            return
        self.update_btn.setEnabled(False)
        self.update_btn.setText(tr("Downloading update…"))
        run_bg(lambda: updater.apply_update(up), self._update_done, self._update_failed)

    def _update_done(self, path):
        self._restart_path = path
        self.update_btn.setEnabled(True)
        self.update_btn.setText(tr('↻  Restart to v{version}').format(version=self.update_info.version))
        self.update_btn.setToolTip(tr("The update is installed. Restart the launcher to use it."))

    def restart_launcher(self):
        """Start the updated AppImage or exe and close this instance."""
        if self.proc and self.proc.poll() is None:
            QMessageBox.information(self, APP_NAME, tr("The game is still running. Close the game "
                                    "first, then restart the launcher."))
            return
        try:
            updater.start_detached(self._restart_path)
        except OSError as exc:
            QMessageBox.warning(self, APP_NAME, tr('Could not restart: {exc}\nPlease start GCLauncher again yourself.').format(exc=exc))
            return
        QApplication.quit()

    def _update_failed(self, msg):
        self.update_btn.setEnabled(True)
        self.update_btn.setText(tr("⬆  Update"))
        QMessageBox.warning(self, APP_NAME, tr('Update failed: {msg}').format(msg=msg))

    # -- layout ----------------------------------------------------------------
    def resizeEvent(self, e):  # noqa: N802
        r = self.centralWidget().rect()
        self.bg.setGeometry(r)
        self.bg.lower()
        self.dimmer.setGeometry(r)
        super().resizeEvent(e)

    # -- background ------------------------------------------------------------
    def _nsfw(self) -> bool:
        return self.cfg.get("background_nsfw") == "1"

    def apply_background(self, startup: bool = False):
        """Own picture if set; else the saved pictures in turn (fetching a new one for the next
        start); else the bundled picture."""
        own = self.cfg.get("background")
        if own:
            pix = load_picture(own)
            if pix:
                self.bg.set_pixmap(pix)
                self.credit.setText(tr("Background: your own picture"))
                return
        if self.cfg.get("background_online") == "0":
            self._show_bundled()
            return
        nsfw = self._nsfw()
        pic = wallpapers.next_saved(nsfw) if startup else None
        if pic:
            self._show_picture(pic)
        elif startup:
            self._show_bundled()
        if startup:
            # One new picture per start. It is shown right away only when none was saved yet;
            # otherwise it waits for the next start or the "next background" button.
            had = bool(pic)
            run_bg(lambda: wallpapers.fetch_new(nsfw, only_first=not had),
                   lambda new: (new and not had) and self._show_picture(new), owner=self)

    def _show_bundled(self):
        self.picture = None
        self.bg.set_pixmap(load_picture(paths.BACKGROUND))
        self.credit.setText(tr("Background: GCLauncher"))

    def _show_picture(self, pic: wallpapers.Picture):
        pix = load_picture(wallpapers.path(pic))
        if not pix:
            return
        self.picture = pic
        wallpapers.mark_shown(pic)
        self.bg.set_pixmap(pix)
        self.credit.setText(tr('Background: <a style="color:rgba(255,255,255,170)" href="{page}">Konachan #{id}</a>').format(page=pic.page, id=pic.id))

    def next_background(self):
        if self.cfg.get("background") or self.cfg.get("background_online") == "0":
            self.play_hint.setText(tr("Changing pictures are off: Settings → General → Background."))
            return
        nsfw = self._nsfw()
        pics = wallpapers.saved(nsfw)
        if len(pics) > 1:
            self._show_picture(wallpapers.next_saved(nsfw))
            return
        self.next_bg.setEnabled(False)

        def done(new):
            self.next_bg.setEnabled(True)
            if new:
                self._show_picture(new)

        def failed(msg):
            self.next_bg.setEnabled(True)
            self.play_hint.setText(tr('No new picture: {msg}').format(msg=msg))
        run_bg(lambda: wallpapers.fetch_new(nsfw), done, failed, owner=self)

    # -- header ----------------------------------------------------------------
    def _story_loaded(self, story: news.Story):
        self.story = story
        self.refresh_header()

    def refresh_header(self):
        ver = patch.game_version(self.cfg.game_dir) if self.cfg.game_dir else ""
        self.kicker.setText(tr('◆  GAME {ver}').format(ver=ver) if ver else tr("◆  GAME"))
        release = next((i.title for i in self.news_items if i.source == "Server"), "")
        self.pill.setText(release)
        self.pill.setVisible(bool(release))
        self.pill.setToolTip(tr("Newest server release"))
        srv = self.current_server()
        if self.story.quest:
            self.headline.setText(tr('Story playable up to\n“{quest}”').format(quest=self.story.quest))
            where = tr('Main story · {chapter}').format(chapter=self.story.chapter) if self.story.chapter else tr("Main story")
            self.headsub2.setText(tr('{where} · tested in the game').format(where=where))
        else:
            self.headline.setText(srv.name if srv else APP_NAME)
            self.headsub2.setText("")
        if not srv:
            self.headsub.setText(tr("No server yet — add one with ＋ on the left."))
            return
        st = self.statuses.get(srv.name)
        if st is None:
            self.headsub.setText(tr('{name} · checking…').format(name=srv.name))
            return
        color = "#5fd38d" if st.online else "#ef6b6b"
        state = st.describe(ver) if st.online else (tr("server on this PC, not started") if srv.local_key
                                                  else tr("offline"))
        self.headsub.setText(f'<span style="color:{color}">●</span> {srv.name} · {state}')
        self.headsub.setToolTip("" if st.online else st.describe())

    # -- servers -----------------------------------------------------------------
    def _game_icon(self) -> QPixmap | None:
        icon = exe_icon.cached_icon(patch.find_game_exe(self.cfg.game_dir))
        return QPixmap(str(icon)) if icon else None

    def reload_servers(self, select: str | None = None):
        while self.tile_box.count():
            w = self.tile_box.takeAt(0).widget()
            if w:
                w.deleteLater()
        self.tiles = {}
        icon = self._game_icon()
        servers = self.cfg.servers()
        active = select or (self.cfg.active_server().name if self.cfg.active_server() else "")
        if servers and not any(s.name == active for s in servers):
            active = servers[0].name
        for s in servers:
            tile = ServerTile(s, icon)
            st = self.statuses.get(s.name)
            if st:
                tile.set_online(st.online, st.describe())
            tile.setChecked(s.name == active)
            tile.clicked.connect(lambda _=False, n=s.name: self.select_server(n))
            tile.setContextMenuPolicy(Qt.CustomContextMenu)
            tile.customContextMenuRequested.connect(lambda _pos, n=s.name: self._tile_menu(n))
            self.tile_box.addWidget(tile, alignment=Qt.AlignHCenter)
            self.tiles[s.name] = tile
        n = len(servers)
        self.server_count.setText(tr('{n} saved').format(n=n) if n else tr("none yet"))
        self.select_server(active, save=bool(active) and active != self.cfg.get("active_server"))

    def _tile_menu(self, name: str):
        self.select_server(name)
        m = QMenu(self)
        m.addAction(tr("Edit…"), self.edit_server).setEnabled(self.proc is None)
        m.addAction(tr("Remove"), self.remove_server).setEnabled(self.proc is None)
        m.addAction(tr("Open account page"), self.open_account_page)
        m.exec(self.cursor().pos())

    def select_server(self, name: str, save: bool = True):
        if (self.proc or self._launching) and name != self.active_name:
            # The running game stays on its server.
            if name in self.tiles:
                self.tiles[name].setChecked(False)
            if self.active_name in self.tiles:
                self.tiles[self.active_name].setChecked(True)
            return
        self.active_name = name
        for n, tile in self.tiles.items():
            tile.setChecked(n == name)
        if name and save:
            self.cfg.set("active_server", name)
            self.cfg.save()
        st = self.statuses.get(name)
        self.server_version = st.version if st and st.online else ""
        self.server_online = st.online if st else None
        self.refresh_header()
        self.refresh_game_state()
        self.refresh_local_state()
        self.check_local_update()
        if name and st is None:
            self.refresh_status()

    def add_server(self):
        dlg = ServerDialog(self)
        if dlg.exec():
            srv = dlg.value()
            self.cfg.save_server(srv)
            self.cfg.set("active_server", srv.name)
            self.cfg.save()
            self.reload_servers(select=srv.name)
            self.refresh_status()

    def edit_server(self):
        srv = self.current_server()
        if not srv:
            return self.add_server()
        dlg = ServerDialog(self, srv)
        if dlg.exec():
            new = dlg.value()
            self.cfg.save_server(new, old_name=srv.name)
            self.cfg.set("active_server", new.name)
            self.cfg.save()
            self.statuses.pop(srv.name, None)
            self.reload_servers(select=new.name)
            self.refresh_status()

    def remove_server(self):
        srv = self.current_server()
        if not srv:
            return
        if srv.local_key:
            self._remove_local(srv)
        elif ask(self, tr("Remove server"), tr("Remove '{name}'?").format(name=srv.name)):
            self._forget_server(srv)

    def _forget_server(self, srv: Server):
        self.cfg.remove_server(srv.name)
        self.cfg.save()
        self.statuses.pop(srv.name, None)
        self.reload_servers()

    def _remove_local(self, srv: Server):
        """A server on this PC: from the list only, or with its accounts and world."""
        if self.local.running() and self.local.key == srv.local_key:
            QMessageBox.information(self, APP_NAME, tr("Stop this server first (☰ → Stop local server)."))
            return
        base = self._local_base()
        inst = local_server.instance(base, srv.local_key)
        others = [local_server.instance(base, s.local_key) for s in self.cfg.servers()
                  if s.local_key and s.name != srv.name]
        shared = any(o.database == inst.database for o in others)
        box = QMessageBox(QMessageBox.Question, tr("Remove server"), tr("Remove '{name}'?").format(name=srv.name),
                          parent=self)
        box.setInformativeText(
            tr("Another server on this PC uses the same accounts and world, so they stay.") if shared else
            tr("“Keep the save”: accounts and world stay on this PC and can be chosen for a new server.\n\n"
               "“Delete everything”: accounts and world are deleted for good."))
        keep = box.addButton(tr("Remove") if shared else tr("Keep the save"), QMessageBox.AcceptRole)
        wipe = None if shared else box.addButton(tr("Delete everything"), QMessageBox.DestructiveRole)
        cancel = box.addButton(tr("Cancel"), QMessageBox.RejectRole)
        box.setDefaultButton(keep)
        box.setEscapeButton(cancel)
        box.exec()
        clicked = box.clickedButton()
        if clicked is not keep and (wipe is None or clicked is not wipe):
            return
        if clicked is keep:
            if not saves.records().get(inst.database, {}).get("version"):
                saves.note(inst.database, name=srv.name, version=inst.version)
            local_server.remove_instance(srv.local_key)
            self._forget_server(srv)
            return

        def work():
            saves.delete(inst.database)
            local_server.remove_instance(srv.local_key)
            if all(o.files != inst.files for o in others):
                local_server.remove_files(inst.files)
        self.play_hint.setText(tr("Deleting {name}…").format(name=srv.name))
        run_bg(work, lambda _r: (self._forget_server(srv),
                                 self.play_hint.setText(tr("{name} was deleted.").format(name=srv.name))),
               lambda m: self.play_hint.setText(f"✘ {m}"), owner=self)

    def current_server(self) -> Server | None:
        return self.cfg.server(self.active_name) if self.active_name else None

    @Slot()
    def refresh_status(self):
        self.refresh_local_state()
        if not self.cfg.servers():
            self.refresh_header()
            return
        for srv in self.cfg.servers():
            key = srv.local_key
            if key and not (self.local.running() and self.local.key == key):
                # Every server on this PC answers on 127.0.0.1:8088; only the running one is up.
                self._show_status(srv.name, server.Status(False, error="stopped"))
                continue
            # Asked twice before it counts as offline: one lost answer must not block Start Game.
            run_bg(lambda s=srv: st if (st := server.probe(s)).online else server.probe(s, SLOW_PROBE), lambda st, n=srv.name: self._show_status(n, st),
                   owner=self)

    def _show_status(self, name: str, st: server.Status):
        self.statuses[name] = st
        srv = self.cfg.server(name)
        if (st.online and self._local_since is not None and srv and srv.local_key
                and srv.local_key == self.local.key):
            self._local_done_starting()
            self.play_hint.setText(tr("✔ {name} is ready.").format(name=name))
        if name in self.tiles:
            self.tiles[name].set_online(st.online, st.describe())
        if name != self.active_name:
            return
        self.server_version = st.version if st.online else ""
        self.server_online = st.online
        self.refresh_header()
        self.refresh_game_state()

    # -- game folder -------------------------------------------------------------
    def open_game_folder(self):
        if self.cfg.game_dir:
            open_path(self.cfg.game_dir)
        else:
            self.open_settings("Game")

    def refresh_game_state(self):
        self.game_state.setText(game_state_text(self.cfg.game_dir, self.server_version, mods.fps_max(self.cfg)))
        self.refresh_proton_state()
        self.update_play_state()

    def _fps_menu(self) -> QMenu:
        """The FPS limits to choose from, opened from the Game row."""
        m = QMenu(self)
        m.setAttribute(Qt.WA_DeleteOnClose)
        now = mods.fps_max(self.cfg)
        for fps in sorted({mods.FPS_GAME, *mods.FPS_CHOICES, now}):
            act = m.addAction(f"{fps} FPS", lambda f=fps: self._set_fps(f))
            act.setCheckable(True)
            act.setChecked(fps == now)
            act.setEnabled(self.proc is None and not self._launching)
        m.addSeparator()
        m.addAction(tr(VSYNC_NOTE)).setEnabled(False)
        m.addAction(tr("Settings…"), lambda: self.open_settings("Game", "fps"))
        return m

    def _set_fps(self, fps: int):
        self.cfg.set("fps_unlock", "1" if fps > mods.FPS_GAME else "0")
        if fps > mods.FPS_GAME:
            self.cfg.set("fps_limit", str(fps))
        self.cfg.save()
        self.refresh_game_state()
        text = tr("max. {fps} FPS").format(fps=fps)
        self.play_hint.setText(f"{text} · {tr(VSYNC_NOTE)}" if fps > mods.FPS_GAME else text)

    def refresh_proton_state(self):
        if not runner.needs_proton():
            return
        chosen = self.cfg.get("proton")
        if chosen:
            self.proton_label.setText(chosen)
        elif (installed := runner.installed_dwproton()):
            self.proton_label.setText(tr('✔ {name} (automatic)').format(name=installed.name))
        else:
            self.proton_label.setText(tr("dwproton is downloaded on first launch"))

    def refresh_mods_state(self, online: bool = True):
        """The Mods row: a mod being installed, or the mod loader and whether it is current."""
        on = self.cfg.get("mods_enabled") == "1"
        self.mods_label.setVisible(on)
        self.mods_label.key_label.setVisible(on)
        if not on:
            return
        from .mods_ui import job
        j = job()
        if j.running:
            percent = f" · {j.fraction:.0%}" if j.fraction is not None else ""
            cancel = tr(' · <a href="cancel">Cancel</a>') if j.cancellable else ""
            self.mods_label.setText(tr("⬇ installing {name}{percent}").format(
                name=html.escape(j.name), percent=percent) + cancel)
            return
        loader = self.cfg.get("mods_loader_dir")
        if not loader:
            self.mods_label.setText(tr('no mod loader chosen · <a href="settings">Settings</a>'))
            return
        run_bg(lambda: mods.loader_state(loader, online), self._show_mods_state, owner=self)

    def update_mod_loader(self):
        """At launcher start: bring XXMI and GIMI up to date in the background."""
        loader = self.cfg.get("mods_loader_dir") if self.cfg.get("mods_enabled") == "1" else ""
        if not loader or self.proc or self._loader_updating:
            return
        self._loader_updating = True
        prefix = self.cfg.prefix

        def work():
            if runner.game_active(prefix):
                return []  # left running by an earlier launcher: its files are in use
            return mods.update_packages(loader, self.loader_tick.emit)

        def done(_result):
            self._loader_updating = False
            self.refresh_mods_state()

        def failed(msg):
            mods.log(f"package update skipped: {msg}")  # the installed copy still works
            done(None)
        run_bg(work, done, failed, owner=self)

    def _on_loader_tick(self, fraction, _detail):
        percent = f" · {fraction:.0%}" if fraction is not None else ""
        self.mods_label.setText(tr("⬇ installing {name}{percent}").format(name="GIMI / XXMI", percent=percent))

    def _show_mods_state(self, st):
        self.refresh_game_state()  # its FPS limit depends on XXMI and GIMI
        if self.cfg.get("mods_enabled") != "1" or self._loader_updating and st.updates:
            return
        from .mods_ui import job
        if job().running:
            return
        if not st.root:
            self.mods_label.setText(tr('<span style="color:#ef6b6b">✘ no d3dx.ini in the mod loader '
                                       'folder</span> · <a href="settings">Settings</a>'))
        elif not st.managed:
            self.mods_label.setText(tr("✔ own mod loader in {path}").format(path=html.escape(str(st.root))))
        else:
            text = tr("✔ GIMI {gimi} · XXMI {xxmi}").format(gimi=st.installed.get("GIMI") or "?",
                                                         xxmi=st.installed.get("XXMI") or "?")
            if st.updates:
                text += tr(" · ⬆ {updates} (installed on the next start)").format(
                    updates=", ".join(f"{k} {v}" for k, v in st.updates.items()))
            self.mods_label.setText(text)

    def _mods_link(self, href: str):
        if href == "cancel":
            from .mods_ui import job
            job().cancel()
        elif href == "settings":
            self.open_settings("Game")

    def _restore(self, gd: Path) -> bool:
        """patch.restore(), with admin rights when the game folder needs them (Windows)."""
        if elevation.needs_admin(gd):
            if not patch.is_applied(gd):
                return False
            elevation.restore_as_admin(gd)
            return not patch.is_applied(gd)
        return patch.restore(gd)

    def restore_game_files(self):
        gd = self.cfg.game_dir
        try:
            restored = bool(gd) and self._restore(gd)
        except elevation.ElevationError as e:
            self.play_hint.setText(str(e))
            return
        self.play_hint.setText(tr("Original game files restored.") if restored
                               else tr("Nothing to restore — the game files are original."))

    def download_proton(self):
        self._set_busy(True)
        self.play_hint.setText(tr("Downloading dwproton…"))

        def done(path):
            self._set_busy(False)
            self.play_hint.setText(tr('dwproton ready: {name}').format(name=Path(path).name))
            self.refresh_proton_state()

        def failed(msg):
            self._set_busy(False)
            self.play_hint.setText(tr('dwproton download failed: {msg}').format(msg=msg))
        run_bg(lambda: runner.ensure_dwproton(progress=self.progress.emit), done, failed, owner=self)

    # -- news --------------------------------------------------------------------
    def refresh_news(self):
        cached = news.cached_news()
        if cached:
            self._show_news(cached)
        run_bg(news.fetch, self._show_news, owner=self)

    def _show_news(self, items: list[news.NewsItem]):
        self.news_items = items
        self.banner.set_items(news.pick(items, 3))
        self._show_news_list()
        self.refresh_header()

    def _show_news_list(self):
        while self.news_list.count():
            w = self.news_list.takeAt(0).widget()
            if w:
                w.deleteLater()
        checked = self.news_tabs.checkedButton()
        tab = checked.property("source") if checked else "All"
        shown = [i for i in self.news_items if tab == "All" or i.source == tab]
        if tab == "All":
            banner = {id(i) for i in self.banner.items}
            shown = [i for i in shown if id(i) not in banner] or shown
        self.news_empty.setVisible(not shown)
        self.news_empty.setText(tr("No news — GitHub could not be reached.") if not self.news_items
                                else tr("Nothing here yet."))
        for item in shown[:4]:
            self.news_list.addWidget(NewsRow(item))

    # -- setup assistant -------------------------------------------------------------------
    def _first_run(self):
        if setup_needed(self.cfg):
            self.open_wizard()

    def open_wizard(self):
        if self.proc or self._launching:
            return
        from .wizard import SetupWizard
        dlg = SetupWizard(self, Config())
        self.dimmer.raise_()
        self.dimmer.show()
        try:
            done = dlg.exec()
        finally:
            self.dimmer.hide()
            dlg.deleteLater()
        if not done:
            return
        self.cfg = Config()
        self._reload_all()

    # -- account page, profiles, local server --------------------------------------------
    def open_account_page(self):
        srv = self.current_server()
        if not srv:
            self.play_hint.setText(tr("Add a server first."))
            return
        # The page picks the browser's language otherwise, not the one set here.
        open_url(f"{srv.base_url}/account?lang={i18n.current()}")

    def switch_profile(self, name: str):
        if self.proc or self._launching:
            return
        self.cfg.switch_profile(name)
        self.cfg.save()
        self.play_hint.setText(tr('Profile: {name}').format(name=name))
        self._reload_all()

    def refresh_profile_state(self):
        name = self.cfg.active_profile()
        self.profile_label.setText(name)
        for w in (self.profile_label, self._row_keys[self.profile_label]):
            w.setVisible(bool(name))

    def _local_base(self) -> Path:
        return Path(self.cfg.get("local_server_dir") or local_server.DEFAULT_DIR).expanduser()

    def _local_key(self) -> str:
        """The local server the menu acts on: the running one, else the selected, else the first."""
        if self.local.running():
            return self.local.key
        srv = self.current_server()
        if srv and srv.local_key:
            return srv.local_key
        return next((s.local_key for s in self.cfg.servers() if s.local_key), "main")

    def _local_folder(self) -> Path:
        return local_server.instance_folder(self._local_base(), self._local_key())

    def _local_instance(self) -> local_server.Instance:
        return local_server.instance(self._local_base(), self._local_key())

    def _local_name(self, key: str) -> str:
        return next((s.name for s in self.cfg.servers() if s.local_key == key), "local server")

    def refresh_local_state(self):
        running = self.local.running()
        cur = self.current_server()
        # Only for a server on this PC; with a server elsewhere selected the line shows up only
        # while one here still runs, so it can be stopped.
        show = running or bool(cur and cur.local_key)
        for w in (self.local_row, self._row_keys[self.local_label]):
            w.setVisible(show)
        key = self.local.key if running else self._local_key()
        version = local_server.instance(self._local_base(), key).version
        name = html.escape(self._local_name(key) + (f" · {version}" if version else ""))
        self.local_btn.setEnabled(not self._local_stopping)
        if self._local_stopping:
            self.local_label.setText(tr('<span style="color:#f5b83d">●</span> {name} is stopping…').format(name=name))
            self.local_btn.setText(tr("Stopping…"))
        elif running and self._local_since is not None:
            secs = int(time.monotonic() - self._local_since)
            phase = tr(LOCAL_PHASES[local_server.startup_phase()])
            self.local_label.setText(tr('<span style="color:#f5b83d">●</span> {name} is starting · {phase} · {time}')
                                     .format(name=name, phase=phase, time=f"{secs // 60}:{secs % 60:02d}"))
            self.local_btn.setText(tr("Stop"))
        elif running:
            self.local_label.setText(tr('<span style="color:#5fd38d">●</span> {local_name} running').format(local_name=name))
            self.local_btn.setText(tr("Stop"))
        elif self.local.crashed():
            if self.local.mongo.running():  # the server is gone; its database can go too
                run_bg(self.local.mongo.stop)
            self.local_label.setText(tr('<span style="color:#ef6b6b">●</span> {name} stopped with an error · '
                                     '<a href="log" style="color:#ef6b6b">open log</a>').format(name=name))
            self.local_btn.setText(tr("Start"))
        else:
            self.local_label.setText(tr('<span style="color:#9aa0b0">●</span> {name} stopped').format(name=name))
            self.local_btn.setText(tr("Start"))

    def check_local_update(self):
        """Look for a newer server release or resource pack for the server on this PC."""
        if not any(s.local_key for s in self.cfg.servers()):
            self.local_up.hide()
            return
        inst = self._local_instance()

        def show(found):
            if inst.key != self._local_key():
                return  # another server was selected meanwhile
            tag, resources, upgrade = found
            self.local_up.setVisible(bool(tag or resources or upgrade))
            self.local_up.setText(tr("Update") if tag or resources else tr("Upgrade"))
            # An upgrade is only a note (it needs a new game first), so it has the plain look.
            self.local_up.setProperty("update", "true" if tag or resources else "false")
            self.local_up.style().unpolish(self.local_up)
            self.local_up.style().polish(self.local_up)
            self.local_up.setToolTip("\n".join(
                ([tr("Grasscutter server") + ": " + tag] if tag else [])
                + ([tr("Resource pack") + ": " + tr("update available")] if resources else [])
                + ([tr("Upgrade to game version {version} available").format(version=upgrade)] if upgrade else [])))
        run_bg(lambda: (local_server.server_update(inst.files, inst.version),
                        local_server.resources_update(inst.files, inst.version),
                        local_server.upgrade_version(inst.files)), show, owner=self)

    def update_local_server(self):
        if self.proc or self._launching:
            QMessageBox.information(self, APP_NAME, tr("Close the game first."))
            return
        if self._local_since is not None or self._local_stopping:
            return  # wait until it has started or stopped
        from .wizard import UpdateLocalServer
        dlg = UpdateLocalServer(self, self.cfg, self._local_key())
        self.dimmer.raise_()
        self.dimmer.show()
        try:
            dlg.exec()
        finally:
            self.dimmer.hide()
            dlg.deleteLater()
        self.refresh_local_state()
        self.check_local_update()

    def _watch_local(self):
        """Every second while the local server starts: show its progress, and ask it as soon as
        it could answer, so Start Game turns on right away instead of at the next 10 s check."""
        if not self.local.running():
            self._local_done_starting()
            if self.local.crashed():
                self.play_hint.setText(tr("The local server stopped while starting. The log says why."))
            self.update_play_state()
            return
        self.refresh_local_state()
        ticks = getattr(self, "_watch_ticks", 0) + 1
        self._watch_ticks = ticks
        if local_server.startup_phase() == local_server.READY or ticks % 3 == 0:
            srv = next((s for s in self.cfg.servers() if s.local_key == self.local.key), None)
            if srv:
                run_bg(lambda: server.probe(srv), lambda st, n=srv.name: self._local_answered(n, st), owner=self)

    def _local_answered(self, name: str, st: server.Status):
        if self._local_since is not None:
            self._show_status(name, st)

    def _local_done_starting(self):
        self._local_since = None
        self.local_watch.stop()
        self._set_busy(False)
        self.refresh_local_state()

    def toggle_local_server(self):
        if self.local.running():
            self.stop_local_server()
        else:
            self.start_local_server()

    def start_local_server(self, key: str = "", quiet: bool = False):
        if self.proc or self._launching:
            QMessageBox.information(self, APP_NAME, tr("Close the game first."))
            return
        if not any(s.local_key for s in self.cfg.servers()):
            self.new_local_server()  # nothing to start: never bring back a removed one by itself
            return
        key = key or self._local_key()
        if self.local.running():
            if self.local.key == key:
                return
            # Only one server on this PC runs at a time: stop the other one first.
            other = self._local_name(self.local.key)
            self.play_hint.setText(tr('Stopping {other}…').format(other=other))
            self.play.setEnabled(False)
            run_bg(self.local.stop, lambda _r: self.start_local_server(key, quiet), owner=self)
            return
        folder = self._local_base()
        files = local_server.instance(folder, key).files
        java = self.cfg.get("java") or "java"
        mirror = self.cfg.get("android_mirror")

        def checked(issues):
            if issues:
                if quiet:
                    self.play_hint.setText(tr("Local server not started: ") + issues[0])
                    return
                box = QMessageBox(QMessageBox.Warning, APP_NAME,
                                  tr("The local server cannot start yet:\n\n• ") + "\n• ".join(issues),
                                  parent=self)
                settings = box.addButton(tr("Open settings"), QMessageBox.AcceptRole)
                box.addButton(tr("Close"), QMessageBox.RejectRole)
                box.exec()
                if box.clickedButton() is settings:
                    self.open_settings("Local server")
                return
            try:
                self.local.start(folder, java, mirror, key, self._local_name(key))
            except local_server.LocalServerError as e:
                self.play_hint.setText(tr('Local server: {e}').format(e=e))
                return
            self._local_since = time.monotonic()
            self._watch_ticks = 0
            self.local_watch.start()
            self._set_busy(True)
            self._use_local_server(key)
            self.play_hint.setText(tr("Local server starting… the first start takes a minute. "
                                   "Start Game turns on once it answers."))
            self.refresh_local_state()
            self.update_play_state()
        run_bg(lambda: local_server.problems(files, java), checked, owner=self)

    def _use_local_server(self, key: str = "main"):
        """Select the entry of local server `key`, adding it the first time."""
        local = next((s for s in self.cfg.servers() if s.local_key == key), None)
        if not local:
            name, n = tr("This PC"), 2
            while self.cfg.server(name):
                name, n = tr('This PC {n}').format(n=n), n + 1
            local = Server(name, "127.0.0.1", local_server.DISPATCH_PORT, key)
            self.cfg.save_server(local)
        self.cfg.set("active_server", local.name)
        self.cfg.save()
        self.reload_servers(select=local.name)
        self.refresh_status()

    def new_local_server(self):
        if self.proc or self._launching:
            return
        from .wizard import NewLocalServer
        dlg = NewLocalServer(self, self.cfg, {s.name for s in self.cfg.servers()})
        self.dimmer.raise_()
        self.dimmer.show()
        try:
            ok = dlg.exec()
        finally:
            self.dimmer.hide()
            dlg.deleteLater()
        self.check_local_update()  # the dialog may have installed one, also when cancelled
        if not ok:
            return
        name, key = dlg.value(), dlg.key
        self.cfg.save_server(Server(name, "127.0.0.1", local_server.DISPATCH_PORT, key))
        self.cfg.set("active_server", name)
        self.cfg.save()
        self.reload_servers(select=name)
        self.refresh_status()
        self.play_hint.setText(tr('{name} is ready. Press Start server to run it.').format(name=name))

    def stop_local_server(self):
        if self.proc or self._launching:
            QMessageBox.information(self, APP_NAME, tr("Close the game before stopping the local server."))
            return
        self.play_hint.setText(tr("Stopping the local server…"))
        local = self.local
        self._local_done_starting()
        self._local_stopping = True
        self.refresh_local_state()

        def done(_):
            self._local_stopping = False
            self.play_hint.setText(tr("Local server stopped."))
            self.refresh_local_state()
            self.refresh_status()
            self.update_play_state()
        run_bg(local.stop, done, owner=self)

    def clear_browser_cache(self):
        gd = self.cfg.game_dir
        if not gd:
            self.play_hint.setText(tr("Set the game folder first."))
            return
        browser_proxy.clear_browser_cache(gd)
        self.play_hint.setText(tr("In-game browser cache cleared. Pages load fresh on the next start."))

    def recover_crashed_session(self):
        gd = self.cfg.game_dir
        if gd and patch.is_applied(gd):
            try:
                if self._restore(gd):
                    self.play_hint.setText(tr("Restored original files from an interrupted session."))
            except elevation.ElevationError as e:
                self.play_hint.setText(str(e))
        # A crash can leave the in-game browser pointed at a proxy that no longer runs.
        try:
            browser_proxy.cleanup(self.cfg.prefix)
        except Exception as e:  # noqa: BLE001 - never block the launcher on this
            browser_proxy.log(f"cleanup at start failed: {e}")

    # -- patch -------------------------------------------------------------------
    def load_patch(self, online: bool):
        self.patch_label.setText(tr("checking…"))
        if self.cfg.get("patch_source") == "file":
            try:
                self._patch_ready(patch.custom_patch(Path(self.cfg.get("patch_file")).expanduser()))
            except patch.PatchError as e:
                self._patch_failed(str(e))
            return

        ver = patch.game_version(self.cfg.game_dir) if self.cfg.game_dir else None

        def work():
            try:
                return patch.fetch_latest_release(ver) if online else patch.cached_release(ver)
            except patch.PatchError:
                cached = patch.cached_release(ver)
                if cached:
                    return cached
                raise
        run_bg(work, self._patch_ready, self._patch_failed)

    def _patch_ready(self, info: patch.PatchInfo | None):
        self.patch_info = info
        if info:
            check = tr("✔ verified") if info.source == "release" else tr("⚠ unverified custom file")
            self.patch_label.setText(f"{info.tag} · {check}" if info.tag else check)
            self.patch_label.setToolTip(f"sha256 {info.sha256}")
        else:
            self.patch_label.setText(tr("none available"))
        self.update_play_state()

    def _patch_failed(self, msg: str):
        self.patch_info = None
        hint = tr(" — build ext.dll (docs/build-patch.md) and set it under Settings → Patch")
        release = self.cfg.get("patch_source") == "release"
        self.patch_label.setText(f"✘ {msg}{hint if release else ''}")
        self.update_play_state()
        if release:  # e.g. no internet yet: without a patch Start Game stays off, so try again
            self.patch_retry.start()

    # -- launch ------------------------------------------------------------------
    def update_play_state(self):
        """Pick what the big button does: start the game, or lead the user to what is missing."""
        if self.proc or self._launching:
            return
        self._launch_action = None
        if not self.current_server():
            self.play.setText(tr("Add server"))
            self._launch_action = self.add_server
            self.play.setEnabled(True)
        elif not patch.find_game_exe(self.cfg.game_dir):
            self.play.setText(tr("Set game folder"))
            self._launch_action = lambda: self.open_settings("Game")
            self.play.setEnabled(True)
        elif self.current_server().local_key and not (
                self.local.running() and self.local.key == self.current_server().local_key):
            self.play.setText(tr("Start server"))
            self._launch_action = lambda: self.start_local_server(self.current_server().local_key)
            self.play.setEnabled(True)
            if self.play_hint.text() == tr(OFFLINE_HINT):
                self.play_hint.setText("")
        elif self.current_server().local_key and self._local_since is not None:
            self.play.setText(tr("Server is starting…"))
            self.play.setEnabled(False)
        elif self.server_online is False:
            # The game would only end at a connection error; the status check runs every 10 s
            # and turns the button back on once the server answers.
            self.play.setText(tr("Server offline"))
            self.play.setEnabled(False)
            self.play_hint.setText(tr(OFFLINE_HINT))
        else:
            self.play.setText(tr("Start Game"))
            missing = runner.missing()
            ok = bool(self.patch_info) and not missing
            self.play.setEnabled(ok)
            if missing:
                self.play_hint.setText(tr(missing))
            elif not self.patch_info:
                self.play_hint.setText(tr("Waiting for the client patch…"))
            elif self.play_hint.text() in (tr("Waiting for the client patch…"), tr(OFFLINE_HINT),
                                           tr("umu-run not found — install umu-launcher")):
                self.play_hint.setText("")

    def on_launch_clicked(self):
        if self._launch_action:
            self._launch_action()
        else:
            self.start_game()

    def _set_busy(self, busy: bool):
        self.busy.setVisible(busy)

    def start_game(self):
        if self.proc or self._launching:
            return
        srv, gd = self.current_server(), self.cfg.game_dir
        exe = patch.find_game_exe(gd)
        if not (srv and gd and exe and self.patch_info) or self.server_online is False:
            return
        if srv.secure and not patch_supports_https(self.patch_info):
            QMessageBox.information(self, APP_NAME, tr(
                "{name} uses HTTPS, which needs client patch v0.3.0 or newer. Update it with "
                "☰ → Update patch now.").format(name=srv.name))
            return
        # The server check every 10 s must not turn the button back on until the game runs.
        self._launching = True
        self.play.setEnabled(False)
        self.play.setText(tr("Starting…"))
        self._set_busy(True)
        # Resolve Proton (may download dwproton on first run) off the GUI thread.
        chosen = self.cfg.get("proton")
        cfg = self.cfg

        mods_loader = cfg.get("mods_loader_dir") if cfg.get("mods_enabled") == "1" else ""

        def prepare():
            if mods_loader:
                with mods.LOADER_LOCK:  # an update begun at launcher start finishes first
                    pass
                if mods.xxmi_launch_ready(mods_loader) and mods.configure_xxmi(
                        mods_loader, gd, mods.fps_setting(cfg), runner.fullscreen(cfg.prefix, exe)):
                    dotnet.ensure(progress=lambda text: self.progress.emit(tr(text)))
            if not runner.needs_proton():
                return ""
            proton = chosen or runner.ensure_dwproton(progress=self.progress.emit)
            if not runner.prefix_ready(cfg) and os.name != "nt":
                # The account-page redirect is written into the prefix registry,
                # so the prefix has to exist before the game starts.
                self.progress.emit(tr("Preparing Wine (first start only)…"))
                runner.prepare_prefix(cfg, srv, proton)
            return proton

        run_bg(
            prepare,
            lambda proton: self._do_launch(srv, gd, exe, proton),
            self._launch_failed,
        )

    def _start_browser_redirect(self, srv) -> str:
        """Route the in-game browser to the server; returns a note for the hint line."""
        if self.cfg.get("browser_redirect") == "0":
            return ""
        try:
            self.browser_session = browser_proxy.Session(self.cfg.prefix, srv.base_url, srv.host,
                                                         self.cfg.game_dir)
            return ""
        except browser_proxy.ProxyError as e:
            browser_proxy.log(f"not started: {e}")
            return tr(' · account pages: {e}').format(e=e)
        except Exception as e:  # noqa: BLE001 - the game still runs without it
            browser_proxy.log(f"not started: {e!r}")
            return tr(" · account pages not redirected (see browser-proxy.log)")

    def _stop_browser_redirect(self):
        session, self.browser_session = self.browser_session, None
        if session:
            run_bg(lambda: session.close())

    def _do_launch(self, srv, gd, exe, proton):
        self._launching = False  # nothing else runs in this thread until self.proc is set
        note = ""
        elevated = elevation.needs_admin(gd)
        via = None
        extra: dict[str, str] = {}
        self.session_via = None
        try:
            loader = self.cfg.get("mods_loader_dir")
            if self.cfg.get("mods_enabled") == "1" and mods.xxmi_launch_ready(loader):
                # XXMI starts the game itself and loads GIMI into it, then quits. On Windows it
                # always asks for admin rights. Started directly it would lose the variables the
                # patch needs (HK4E_PATCH_BLOCK_DISPATCH), so the helper below starts it.
                if mods.configure_xxmi(loader, gd, mods.fps_setting(self.cfg),
                                       runner.fullscreen(self.cfg.prefix, exe)):
                    extra = dotnet.env()
                via = mods.xxmi_command(loader)
                elevated = elevated or os.name == "nt"
            if elevated:
                # Protected game folder or mods (Windows): one helper with admin rights swaps the
                # patch in, runs the game and puts the original back.
                note = self._start_browser_redirect(srv)
                self.session_via = bool(via)
                self.proc = elevation.start_session(gd, exe, self.patch_info.path, self.patch_info.sha256,
                                                    srv.address, {**runner.game_env(srv), **extra}, via)
            else:
                patch.apply(gd, self.patch_info, srv.address)
                note = self._start_browser_redirect(srv)
                try:
                    self.proc = runner.launch(self.cfg, srv, exe, proton, via, extra)
                except runner.AdminRequired:
                    # The helper hands the patch its settings; a plain elevated start loses them.
                    elevated = True
                    self.session_via = False
                    self.proc = elevation.start_session(gd, exe, self.patch_info.path,
                                                        self.patch_info.sha256, srv.address,
                                                        runner.game_env(srv))
            if via:
                note += tr(" · mods on (XXMI)")
                self.refresh_mods_state(online=False)
            if os.name == "nt":
                # The started process may hand over to a second game process and exit.
                self.proc = runner.FollowGame(self.proc, exe.name)
        except Exception as e:  # noqa: BLE001
            if self.proc:  # the game runs; only something around it failed
                browser_proxy.log(f"after the game start: {e!r}")
                self._game_started(srv, note)
                return
            if not elevation.needs_admin(gd):
                patch.restore(gd)
            self._stop_browser_redirect()
            self._launch_failed(str(e))
            return
        self._game_started(srv, note)

    def _game_started(self, srv, note: str):
        self._set_busy(False)
        self.play.setEnabled(False)
        self.play.setText(tr("Running"))
        self.play_hint.setText(tr('Connected to {name} · log: {GAME_LOG}{note}').format(name=srv.name, GAME_LOG=paths.GAME_LOG, note=note))
        self.proc_timer.start()
        self._fetch_editor(srv)
        if self.cfg.get("minimize_while_playing") == "1":
            QTimer.singleShot(MINIMIZE_AFTER, self, lambda proc=self.proc: self._minimize_for_game(proc))

    def _show_editor(self, text: str) -> None:
        self.editor_label.setText(text)
        for label in (self.editor_label, self.editor_label.key_label):
            label.setVisible(bool(text))

    def _on_editor_tick(self, fraction) -> None:
        percent = f" · {fraction:.0%}" if fraction is not None else ""
        self._show_editor(tr("⬇ installing {name}{percent}").format(name="Miliastra Sandbox", percent=percent))

    def _fetch_editor(self, srv) -> None:
        """What the level editor of the game needs, without the player having to do anything."""
        gd = self.cfg.game_dir
        game = patch.game_version(gd)
        if (self._editor_cancel or self.cfg.get("editor_package") == "0"
                or not editor_package.needed(gd, game)):
            return
        if elevation.needs_admin(gd):
            self._show_editor(tr("The game folder is protected. Run the launcher as administrator "
                                 "once, then start the game."))
            return
        cancel = self._editor_cancel = threading.Event()

        def done(version):
            self._editor_cancel = None
            self._show_editor(tr("✔ Miliastra Sandbox {version} installed").format(version=version)
                              if version else "")

        def failed(msg):
            self._editor_cancel = None
            self._show_editor("" if cancel.is_set() else
                              html.escape(tr("could not be loaded: {msg}").format(msg=msg)))

        own = None
        if self.local.running() and srv.local_key == self.local.key:
            files = local_server.instance(self._local_base(), srv.local_key).files
            own = (self.local.command, files / "data")
        run_bg(lambda: editor_package.install(gd, game, srv.base_url,
                                              lambda part, _detail: self.editor_tick.emit(part), cancel, own),
               done, failed, owner=self)

    def _minimize_for_game(self, proc):
        """A few seconds after the start, so a start that fails at once stays in view."""
        if self.proc is proc and proc.poll() is None and QApplication.activeModalWidget() is None:
            self._minimized_for_game = True
            self.showMinimized()

    def _show_after_game(self):
        if not self._minimized_for_game:
            return
        self._minimized_for_game = False
        if self.isActiveWindow():
            return  # the user brought it back already
        if QApplication.platformName().startswith("wayland"):
            self.hide()  # Wayland cannot undo minimizing; a newly shown window does appear
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def _launch_failed(self, msg: str):
        self._launching = False
        self._set_busy(False)
        self.update_play_state()
        QMessageBox.critical(self, APP_NAME, msg)

    def poll_game(self):
        if self.proc and self.proc.poll() is not None:
            code = self.proc.returncode
            self.proc = None
            self.proc_timer.stop()
            self._set_busy(False)
            self._show_after_game()
            try:
                restored = self._restore(self.cfg.game_dir) if self.cfg.game_dir else False
            except (elevation.ElevationError, OSError):
                restored = False
            self._stop_browser_redirect()
            if os.name == "nt" and self.session_via is not None:
                self._session_ended(code)
            self.play_hint.setText(tr("Game closed") if code == 0 else tr('Game exited (code {code})').format(code=code)
                                   + (tr(" · original files restored") if restored else ""))
            self.update_play_state()

    def _session_ended(self, code: int):
        """Windows: the admin helper has no window, so its errors are shown here."""
        via, self.session_via = self.session_via, None
        details = elevation.session_error(code)
        if details is None:
            return
        if via:
            details += "\n--- XXMI ---\n" + mods.xxmi_errors(self.cfg.get("mods_loader_dir"))
        box = QMessageBox(QMessageBox.Warning, APP_NAME, tr("The game could not be started."), parent=self)
        box.setInformativeText(str(elevation.SESSION_LOG))
        box.setDetailedText(details)
        box.exec()

    # -- settings ------------------------------------------------------------------
    def open_mods(self):
        from .mods_ui import ModsDialog  # imports this module, so not at the top
        dlg = ModsDialog(self, self.cfg)
        self.dimmer.raise_()
        self.dimmer.show()
        try:
            dlg.exec()
        finally:
            self.dimmer.hide()
            dlg.deleteLater()

    def open_settings(self, page: str = "General", part: str = ""):
        if self.proc or self._launching:
            QMessageBox.information(self, APP_NAME, tr("Close the game before changing settings."))
            return
        dlg = SettingsDialog(self, self.cfg, page)
        if part == "fps":
            QTimer.singleShot(0, dlg, dlg.show_fps)  # once it is open and has its size
        self.dimmer.raise_()
        self.dimmer.show()
        try:
            if dlg.exec():
                dlg.apply()
        finally:
            self.dimmer.hide()
            dlg.deleteLater()
        # Reload from disk so raw config.ini edits take effect, then refresh the UI.
        old_bg = (self.cfg.get("background"), self.cfg.get("background_online"), self.cfg.get("background_nsfw"))
        old_language = self.cfg.get("language")
        self.cfg = Config()
        if self.cfg.get("language") != old_language:
            self._language_changed()
        new_bg = (self.cfg.get("background"), self.cfg.get("background_online"), self.cfg.get("background_nsfw"))
        self._reload_all(background=old_bg != new_bg)

    def _language_changed(self):
        """A new language needs a new window: offer to restart the launcher now."""
        before = i18n.current()
        lang = i18n.set_language(self.cfg.get("language"))  # so the question is in it already
        name = i18n.LANGUAGES.get(lang, lang)
        note = tr("The server on this PC stops; start it again afterwards.") if self.local.running() else ""
        if not ask(self, APP_NAME, tr("Restart the launcher now to switch to {language}?")
                   .format(language=name) + (f"\n\n{note}" if note else "")):
            i18n.set_language(before)  # this window stays in one language
            self.play_hint.setText(tr("The new language is used from the next start."))
            return
        # main() starts the new launcher once this one has closed (and stopped the local server).
        self.relaunch_after_quit = True
        self.close()

    def _reload_all(self, background: bool = True):
        self.mods_btn.setVisible(self.cfg.get("mods_enabled") == "1")
        self.refresh_mods_state()
        self.update_mod_loader()  # mods may just have been turned on
        accent = self.cfg.get("accent")
        app = QApplication.instance()
        app.setProperty("accent", accent)
        app.setStyleSheet(build_style(accent))
        self.play.setIcon(play_badge(accent))
        self.banner.update()
        if background:
            self.apply_background(startup=True)
        self.reload_servers()
        self.load_patch(online=True)  # the game folder, and with it the patch release, may have changed
        self.refresh_profile_state()
        self.refresh_local_state()
        self.check_local_update()
        self.refresh_header()

    def closeEvent(self, e):  # noqa: N802
        from .mods_ui import job
        if job().running and QMessageBox.question(
                self, APP_NAME, tr("A mod is still being installed. Quit anyway?")) != QMessageBox.Yes:
            e.ignore()
            return
        if self.proc and self.proc.poll() is None:
            QMessageBox.information(self, APP_NAME, tr("The game is still running. Close the game first, "
                                    "so the launcher can restore the original files."))
            e.ignore()
            return
        if self._editor_cancel:
            self._editor_cancel.set()  # half a download is thrown away, the next start begins anew
        if self.local.running():
            self.play_hint.setText(tr("Stopping the local server…"))
            QApplication.setOverrideCursor(Qt.WaitCursor)
            QApplication.processEvents()
            try:
                self.local.stop()
            finally:
                QApplication.restoreOverrideCursor()
        super().closeEvent(e)


class LanguageDialog(QDialog):
    """First start: pick the launcher's language; the system's language is selected already."""

    def __init__(self, preselect: str):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        panel = QFrame(objectName="panel")
        outer.addWidget(panel)
        v = QVBoxLayout(panel)
        v.setContentsMargins(28, 22, 28, 22)
        v.setSpacing(12)
        top = QHBoxLayout()
        if paths.ICON.is_file():
            logo = QLabel()
            logo.setPixmap(QIcon(str(paths.ICON)).pixmap(40, 40))
            top.addWidget(logo)
        self.title = QLabel(objectName="paneltitle")
        top.addWidget(self.title, 1)
        v.addLayout(top)
        self.list = QListWidget(objectName="serverlist")
        for code, name in i18n.LANGUAGES.items():
            item = QListWidgetItem(name)
            item.setData(Qt.UserRole, code)
            item.setSizeHint(QSize(0, 34))
            self.list.addItem(item)
            if code == preselect:
                self.list.setCurrentItem(item)
        self.list.currentItemChanged.connect(lambda *_: self._retitle())
        self.list.itemDoubleClicked.connect(lambda _i: self.accept())
        v.addWidget(self.list, 1)
        row = QHBoxLayout()
        row.addStretch()
        self.ok = QPushButton(objectName="primary")
        self.ok.setDefault(True)
        self.ok.clicked.connect(self.accept)
        row.addWidget(self.ok)
        v.addLayout(row)
        self.resize(420, 640)
        self._retitle()

    def mousePressEvent(self, e):  # noqa: N802
        if e.button() == Qt.LeftButton and self.windowHandle():
            self.windowHandle().startSystemMove()
        super().mousePressEvent(e)

    def code(self) -> str:
        item = self.list.currentItem()
        return item.data(Qt.UserRole) if item else "en"

    def _retitle(self):
        # Shown in the highlighted language, so everyone finds their own.
        i18n.set_language(self.code())
        self.title.setText(tr("Language"))
        self.ok.setText(tr("Confirm"))


def _dark_palette() -> QPalette:
    """Palette for message boxes, menus and file dialogs that the stylesheet does not cover."""
    pal = QPalette()
    for role, color in (
        (QPalette.Window, "#1d2246"), (QPalette.WindowText, "#f2f4f8"),
        (QPalette.Base, "#121633"), (QPalette.AlternateBase, "#1d2246"),
        (QPalette.Text, "#f2f4f8"), (QPalette.Button, "#2a3060"),
        (QPalette.ButtonText, "#f2f4f8"), (QPalette.Highlight, "#c99a2e"),
        (QPalette.HighlightedText, "#1b1406"), (QPalette.ToolTipBase, "#1d2246"),
        (QPalette.ToolTipText, "#f2f4f8"), (QPalette.PlaceholderText, "#8a8fa8"),
        (QPalette.Link, "#ffd977"),
    ):
        pal.setColor(role, QColor(color))
    return pal


def setup_needed(cfg: Config) -> bool:
    """True until the setup assistant was finished once."""
    if cfg.get("setup_done") == "1":
        return False
    if cfg.game_dir and cfg.servers():  # set up before the assistant existed
        cfg.set("setup_done", "1")
        cfg.save()
        return False
    return True


def _load_ahead(cfg: Config) -> None:
    """Fetch what the main window shows first while the player goes through the setup."""
    run_bg(news.fetch_story)
    if not cfg.get("background") and cfg.get("background_online") != "0":
        nsfw = cfg.get("background_nsfw") == "1"
        run_bg(lambda: wallpapers.fetch_new(nsfw, only_first=True))


def main() -> int:
    paths.ensure_dirs()
    try:
        updater.cleanup_old_exe()
    except OSError:
        pass
    if os.name == "nt":
        # Own taskbar group and icon instead of Python's.
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("propanisen.GCLauncher")
    app = QApplication([])
    app.setApplicationName(APP_NAME)
    app.setDesktopFileName("gclauncher")
    app.setStyle("Fusion")
    app.setPalette(_dark_palette())
    if paths.ICON.is_file():
        app.setWindowIcon(QIcon(str(paths.ICON)))
    app.setFont(QFont(app.font().family(), 10))
    cfg = Config()
    app.setProperty("accent", cfg.get("accent"))
    app.setStyleSheet(build_style(cfg.get("accent")))
    if setup_needed(cfg):
        _load_ahead(cfg)
    if cfg.get("setup_done") != "1" and cfg.get("language") in ("", "auto"):
        # First start: ask for the language before anything else is shown.
        dlg = LanguageDialog(i18n.system_language())
        if dlg.exec():
            cfg.set("language", dlg.code())
            cfg.save()
    install_qt_translation(app, i18n.set_language(cfg.get("language")))
    if setup_needed(cfg):
        # First start: the setup assistant is its own window, before the main window.
        from .wizard import SetupWizard
        wizard = SetupWizard(None, cfg, first_start=True)
        if not wizard.exec():
            return 0
        cfg = Config()
    win = MainWindow(cfg)
    win.show()
    code = app.exec()
    if getattr(win, "relaunch_after_quit", False):
        try:
            updater.relaunch()
        except OSError:
            pass
    return code
