"""Qt user interface.

Layout follows the usual game-launcher pattern: a full-window background, a slim icon
sidebar on the left, a news box, a bottom bar with the server picker, a status card and a large
launch button with a quick-actions menu, and a categorized settings panel that opens as an
overlay.
"""

from __future__ import annotations

import configparser
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PySide6.QtCore import QByteArray, QObject, QRectF, QSize, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices, QFont, QIcon, QPainter, QPalette, QColor, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QColorDialog, QComboBox, QDialog, QFileDialog, QFormLayout, QFrame, QHBoxLayout, QLabel,
    QGridLayout, QInputDialog, QLineEdit, QListWidget, QListWidgetItem, QMainWindow, QMenu, QMessageBox,
    QPlainTextEdit, QProgressBar, QPushButton, QSpinBox, QStackedWidget, QToolButton, QVBoxLayout, QWidget,
)
from shiboken6 import isValid

from . import (APP_NAME, PATCH_REPO, __version__, backup, browser_proxy, local_server, news, paths, patch,
               java_runtime, mongodb, runner, server, updater)
from .config import Config, Server

REPO_URL = f"https://github.com/{updater.LAUNCHER_REPO}"

INK = "#3b4255"          # dark text on light panels
PAPER = "#ece5d8"        # light panel background

# Accent colours to pick from (Settings -> General); any other #rrggbb works through config.ini.
ACCENTS = {
    "Gold": "#ffcb4d", "Sky": "#6cc4ff", "Mint": "#5fd6a4", "Rose": "#ff8fb1",
    "Lavender": "#b49cff", "Coral": "#ff9a6b",
}
DEFAULT_ACCENT = ACCENTS["Gold"]


def accent_colors(accent: str) -> tuple[str, str, str, str]:
    """(accent, darker end of the gradient, hover, text on the accent) for a #rrggbb colour."""
    c = QColor(accent or DEFAULT_ACCENT)
    if not c.isValid():
        c = QColor(DEFAULT_ACCENT)
    lum = (0.299 * c.red() + 0.587 * c.green() + 0.114 * c.blue()) / 255
    text = c.darker(420).name() if lum > 0.55 else "#ffffff"
    return c.name(), c.darker(112).name(), c.lighter(110).name(), text


def build_style(accent: str = "") -> str:
    ACCENT, ACCENT_2, ACCENT_HOVER, ON_ACCENT = accent_colors(accent)  # noqa: N806
    return f"""
/* ---------- main window (dark, over the background image) ---------- */
#root {{ background: #10141c; }}
#root QLabel {{ color: #f2f4f8; }}
#sidebar {{ background: rgba(0, 0, 0, 120); border-right: 1px solid rgba(255,255,255,22); }}
#sidebar QToolButton {{
    border: none; border-radius: 22px; background: transparent; padding: 0;
}}
#sidebar QToolButton:hover {{ background: rgba(255,255,255,40); }}
#bottombar {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                stop:0 rgba(0,0,0,0), stop:0.35 rgba(0,0,0,120), stop:1 rgba(0,0,0,175));
}}
QLabel#hint {{ color: rgba(255,255,255,190); font-size: 9.5pt; }}
QLabel#serverstatus {{ color: rgba(255,255,255,215); }}
#root QComboBox#serverbox {{
    background: rgba(255,255,255,30); color: #ffffff; border: 1px solid rgba(255,255,255,60);
    border-radius: 17px; padding: 6px 16px; min-height: 22px; min-width: 240px; font-weight: 600;
}}
#root QComboBox#serverbox:hover {{ border-color: {ACCENT}; }}
#root QComboBox#serverbox::drop-down {{ border: none; width: 26px; }}
QComboBox#serverbox QAbstractItemView {{
    background: #232838; color: #f2f4f8; selection-background-color: #4a5470; border: none;
}}
QToolButton#topbtn {{
    background: rgba(0,0,0,110); border: 1px solid rgba(255,255,255,45); border-radius: 19px;
}}
QToolButton#topbtn:hover {{ background: rgba(0,0,0,160); border-color: {ACCENT}; }}
QPushButton#update {{
    background: rgba(91,224,160,0.22); border: 1px solid rgba(91,224,160,0.6);
    color: #d6fbe8; border-radius: 19px; padding: 8px 16px; font-weight: 600;
}}
QPushButton#update:hover {{ background: rgba(91,224,160,0.36); }}
QPushButton#launch {{
    font-size: 17pt; font-weight: 700; color: {ON_ACCENT}; border: none;
    border-radius: 10px; padding: 0 64px; min-height: 64px;
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {ACCENT}, stop:1 {ACCENT_2});
}}
QPushButton#launch:hover {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {ACCENT_HOVER}, stop:1 {ACCENT});
}}
QPushButton#launch:pressed {{ background: {ACCENT_2}; }}
QPushButton#launch:disabled {{ background: #8a8576; color: #4d4a42; }}
QProgressBar#busy {{
    background: rgba(255,255,255,40); border: none; border-radius: 2px; max-height: 4px;
}}
QProgressBar#busy::chunk {{ background: {ACCENT}; border-radius: 2px; }}
#dimmer {{ background: rgba(0, 0, 0, 150); }}
#card {{
    background: rgba(12, 16, 26, 170); border: 1px solid rgba(255,255,255,28); border-radius: 12px;
}}
#card QLabel#cardtitle {{ font-weight: 700; font-size: 11pt; color: #ffffff; }}
#card QLabel#key {{ color: rgba(255,255,255,140); font-size: 9.5pt; }}
#card QLabel#val {{ color: rgba(255,255,255,225); font-size: 9.5pt; }}
#newsitem {{ background: transparent; border: none; border-radius: 8px; }}
#newsitem:hover {{ background: rgba(255,255,255,22); }}
QLabel#newsmeta {{ color: {ACCENT}; font-size: 8.5pt; font-weight: 600; }}
QLabel#newstitle {{ color: #ffffff; font-weight: 600; }}
QLabel#newssum {{ color: rgba(255,255,255,170); font-size: 9pt; }}
QToolButton#mini {{
    background: rgba(255,255,255,30); border: 1px solid rgba(255,255,255,60); border-radius: 17px;
}}
QToolButton#mini:hover {{ border-color: {ACCENT}; background: rgba(255,255,255,45); }}
QToolButton#minidark {{ background: transparent; border: none; border-radius: 13px; }}
QToolButton#minidark:hover {{ background: rgba(255,255,255,35); }}
QToolButton#menubtn {{
    border: none; border-radius: 10px; min-height: 64px; min-width: 64px;
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {ACCENT}, stop:1 {ACCENT_2});
}}
QToolButton#menubtn:hover {{ background: {ACCENT_HOVER}; }}
QToolButton#menubtn::menu-indicator {{ image: none; }}
QMenu {{ background: #232838; color: #f2f4f8; border: 1px solid rgba(255,255,255,40); padding: 6px; }}
QMenu::item {{ padding: 7px 22px 7px 14px; border-radius: 6px; }}
QMenu::item:selected {{ background: #4a5470; }}
QMenu::item:disabled {{ color: #7d8194; }}
QMenu::separator {{ height: 1px; background: rgba(255,255,255,30); margin: 5px 8px; }}


/* ---------- light panels: settings, server editor, config editor ---------- */
#panel, QDialog#light {{ background: {PAPER}; }}
#panel {{ border-radius: 14px; border: 1px solid rgba(0,0,0,40); }}
#panel QLabel, QDialog#light QLabel {{ color: {INK}; }}
#panel QLabel#paneltitle {{ font-size: 15pt; font-weight: 700; }}
#panel QLabel#pagetitle {{ font-size: 13pt; font-weight: 700; padding-bottom: 4px; }}
#panel QLabel#muted, QDialog#light QLabel#muted {{ color: #7d8194; }}
#panel QLabel#section {{ color: #a08a5c; font-weight: 700; padding-top: 8px; }}
#nav {{
    background: #e2d9c8; border: none; border-top-left-radius: 14px; border-bottom-left-radius: 14px;
    padding: 14px 10px; outline: none;
}}
#nav::item {{ color: {INK}; padding-left: 16px; border-radius: 8px; }}
#nav::item:hover {{ background: rgba(59,66,85,0.08); }}
#nav::item:selected {{ background: {INK}; color: {PAPER}; }}
#panel QLineEdit, #panel QComboBox, #panel QSpinBox, #panel QListWidget#serverlist,
QDialog#light QLineEdit, QDialog#light QSpinBox, QDialog#light QPlainTextEdit {{
    background: #fbf8f2; color: {INK}; border: 1px solid #d3c8b4; border-radius: 6px;
    padding: 6px 9px; min-height: 20px; selection-background-color: #d9c08a;
}}
#panel QLineEdit:focus, #panel QComboBox:focus, QDialog#light QLineEdit:focus {{ border-color: {ACCENT_2}; }}
#panel QComboBox QAbstractItemView {{ background: #fbf8f2; color: {INK}; selection-background-color: #e8d8b0; }}
#panel QListWidget#serverlist::item {{ padding-left: 6px; color: {INK}; }}
#panel QListWidget#serverlist::item:selected {{ background: #e8d8b0; border-radius: 4px; }}
#panel QPushButton, QDialog#light QPushButton {{
    background: #fbf8f2; color: {INK}; border: 1px solid #cdbfa6; border-radius: 16px;
    padding: 6px 18px; min-height: 20px;
}}
#panel QPushButton:hover, QDialog#light QPushButton:hover {{ border-color: {ACCENT_2}; background: #fffaf0; }}
#panel QPushButton:disabled {{ color: #a9a49a; }}
#panel QPushButton#primary, QDialog#light QPushButton#primary {{
    background: {INK}; color: {PAPER}; border: none; font-weight: 700; padding: 8px 34px;
}}
#panel QPushButton#primary:hover, QDialog#light QPushButton#primary:hover {{ background: #4b546c; }}
#panel QCheckBox, #panel QRadioButton {{ color: {INK}; spacing: 8px; }}
#panel QRadioButton {{ font-weight: 600; padding-top: 6px; }}
#panel QSpinBox {{ max-width: 120px; }}
#panel QToolButton#close {{ border: none; border-radius: 16px; background: transparent; }}
#panel QToolButton#close:hover {{ background: rgba(59,66,85,0.12); }}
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
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "edit": '<path d="M4 20h4L19 9l-4-4L4 16z"/><path d="M13.5 6.5l4 4"/>',
    "menu": '<path d="M4 7h16M4 12h16M4 17h16"/>',
    "refresh": '<path d="M20 11a8 8 0 1 0-2.3 5.7"/><path d="M20 4v7h-7"/>',
    "user": '<circle cx="12" cy="8" r="4"/><path d="M4 21c0-4 3.6-6.5 8-6.5s8 2.5 8 6.5"/>',
    "server": '<rect x="4" y="4" width="16" height="7" rx="1.5"/><rect x="4" y="13" width="16" height="7" rx="1.5"/>'
              '<path d="M8 7.5h.01M8 16.5h.01"/>',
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


def svg_icon(name: str, color: str = "#ffffff", size: int = 48) -> QIcon:
    body = _SVG[name]
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" '
           f'stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">{body}</svg>')
    renderer = QSvgRenderer(QByteArray(svg.encode()))
    pix = QPixmap(size, size)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    renderer.render(p, QRectF(0, 0, size, size))
    p.end()
    return QIcon(pix)


OFFLINE_HINT = "The server does not answer. Launch turns on again once it is back."


# ---------------------------------------------------------------------------
# Background work helper
# ---------------------------------------------------------------------------


class _Bridge(QObject):
    """Lives in the GUI thread; worker threads hand callbacks back through it."""

    call = Signal(object)

    def __init__(self):
        super().__init__()
        self.call.connect(lambda fn: fn(), Qt.QueuedConnection)


_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="gclauncher")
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


def open_path(p: Path | str) -> None:
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(p)))


def game_state_text(game_dir: Path | None, server_version: str = "") -> str:
    """One-line description of the game folder (rich text)."""
    exe = patch.find_game_exe(game_dir)
    if exe:
        ver = patch.game_version(game_dir)
        text = f"✔ {exe.name}" + (f" · version {ver}" if ver else "")
        if ver and server_version and server_version != ver:
            text += (f'  <span style="color:#f5b83d">⚠ server runs {server_version}; '
                     "versions must match</span>")
        return text
    if game_dir:
        return '<span style="color:#e06a6a">✘ no GenshinImpact.exe / YuanShen.exe in this folder</span>'
    return "No game folder set"


# ---------------------------------------------------------------------------
# Small dialogs (light style)
# ---------------------------------------------------------------------------

class ServerDialog(QDialog):
    def __init__(self, parent, srv: Server | None = None):
        super().__init__(parent)
        self.setObjectName("light")
        self.setWindowTitle("Edit server" if srv else "Add server")
        self.setMinimumWidth(420)
        self.name = QLineEdit(srv.name if srv else "")
        self.name.setPlaceholderText("e.g. Home")
        self.host = QLineEdit(srv.host if srv else "")
        self.host.setPlaceholderText("e.g. 192.168.178.30")
        self.port = QSpinBox()
        self.port.setRange(1, 65535)
        self.port.setValue(srv.port if srv else 8088)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 20, 22, 18)
        form = QFormLayout()
        form.setVerticalSpacing(10)
        form.addRow("Name", self.name)
        form.addRow("Host / IP", self.host)
        form.addRow("Dispatch port", self.port)
        lay.addLayout(form)
        lay.addSpacing(10)
        lay.addLayout(button_row(self, self._ok, self.reject, ok_text="Save"))

    def _ok(self):
        if not self.name.text().strip() or not self.host.text().strip():
            QMessageBox.warning(self, "Server", "Name and host are required.")
            return
        self.accept()

    def value(self) -> Server:
        return Server(self.name.text().strip(), self.host.text().strip(), self.port.value())


class ConfigEditor(QDialog):
    """Raw editor for config.ini, for users who want full control."""

    def __init__(self, parent, path):
        super().__init__(parent)
        self.setObjectName("light")
        self.path = path
        self.setWindowTitle("config.ini")
        self.resize(660, 500)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.addWidget(QLabel(str(path), objectName="muted"))
        self.edit = QPlainTextEdit(path.read_text(encoding="utf-8") if path.exists() else "")
        self.edit.setStyleSheet("font-family: monospace;")
        lay.addWidget(self.edit)
        lay.addLayout(button_row(self, self._save, self.reject, ok_text="Save"))

    def _save(self):
        text = self.edit.toPlainText()
        cp = configparser.ConfigParser(interpolation=None)
        try:
            cp.read_string(text)
        except configparser.Error as e:
            QMessageBox.warning(self, "config.ini", f"Not valid INI:\n{e}")
            return
        self.path.write_text(text, encoding="utf-8")
        self.accept()


def button_row(parent, on_ok, on_cancel, ok_text="Confirm", cancel_text="Cancel") -> QHBoxLayout:
    row = QHBoxLayout()
    row.addStretch()
    cancel = QPushButton(cancel_text, parent)
    cancel.clicked.connect(on_cancel)
    ok = QPushButton(ok_text, parent, objectName="primary")
    ok.setDefault(True)
    ok.clicked.connect(on_ok)
    row.addWidget(cancel)
    row.addWidget(ok)
    return row


# ---------------------------------------------------------------------------
# Settings panel
# ---------------------------------------------------------------------------

AUTO_PROTON = "Automatic (dwproton, downloaded if missing)"


class SettingsDialog(QDialog):
    """Categorized settings shown as a frameless panel over the dimmed main window.

    Works on its own copy of the config; nothing is written unless the user confirms.
    """

    PAGES = ("General", "Game", "Profiles", "Servers", "Local server", "Compatibility", "Patch",
             "About")
    progress = Signal(str)  # status text from download threads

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
            item = QListWidgetItem(name)
            item.setSizeHint(QSize(0, 42))
            self.nav.addItem(item)
        h.addWidget(self.nav)

        right = QVBoxLayout()
        right.setContentsMargins(30, 18, 18, 22)
        top = QHBoxLayout()
        top.addWidget(QLabel("Settings", objectName="paneltitle"))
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
            self.stack.addWidget(build())
        right.addWidget(self.stack, 1)
        right.addLayout(button_row(self, self.accept, self.reject))
        h.addLayout(right, 1)

        self.nav.currentRowChanged.connect(self.stack.setCurrentIndex)
        self.nav.setCurrentRow(self.PAGES.index(page) if page in self.PAGES else 0)
        self._load()

    # -- page helpers -------------------------------------------------------------
    @staticmethod
    def _page(title: str) -> tuple[QWidget, QVBoxLayout]:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 8, 0)
        v.setSpacing(8)
        v.addWidget(QLabel(title, objectName="pagetitle"))
        return w, v

    @staticmethod
    def _section(v: QVBoxLayout, text: str) -> None:
        v.addWidget(QLabel(text, objectName="section"))

    def _with_browse(self, edit: QLineEdit, folder: bool, on_pick=None) -> QHBoxLayout:
        row = QHBoxLayout()
        row.addWidget(edit, 1)
        b = QPushButton("Browse")

        def pick():
            p = (QFileDialog.getExistingDirectory(self, "Select folder", edit.text()) if folder
                 else QFileDialog.getOpenFileName(self, "Select file", edit.text())[0])
            if p:
                edit.setText(p)
                if on_pick:
                    on_pick()
        b.clicked.connect(pick)
        row.addWidget(b)
        return row

    # -- pages ---------------------------------------------------------------------
    def _page_general(self) -> QWidget:
        w, v = self._page("General")
        self._section(v, "Launcher background")
        self.background = QLineEdit()
        self.background.setPlaceholderText("Default background")
        v.addLayout(self._with_browse(self.background, folder=False))
        v.addWidget(QLabel("Any PNG or JPG; it is scaled to fill the window.", objectName="muted"))

        self._section(v, "Accent colour")
        self.accent = QComboBox()
        for name, color in ACCENTS.items():
            self.accent.addItem(self._swatch(color), name, color)
        self.accent.addItem("Custom…", "custom")
        self.accent.activated.connect(self._accent_picked)
        v.addWidget(self.accent, alignment=Qt.AlignLeft)
        v.addWidget(QLabel("Colours the Launch button, the menu button and highlights.",
                           objectName="muted"))

        self._section(v, "Configuration")
        row = QHBoxLayout()
        edit_ini = QPushButton("Edit config.ini…")
        edit_ini.clicked.connect(self._edit_ini)
        row.addWidget(edit_ini)
        open_dir = QPushButton("Open config folder")
        open_dir.clicked.connect(lambda: open_path(self.work.path.parent))
        row.addWidget(open_dir)
        open_log = QPushButton("Open game log")
        open_log.clicked.connect(lambda: open_path(paths.GAME_LOG))
        row.addWidget(open_log)
        row.addStretch()
        v.addLayout(row)
        v.addWidget(QLabel(str(self.work.path), objectName="muted"))

        self._section(v, "Setup assistant")
        wiz = QPushButton("Run the setup assistant again…")
        wiz.clicked.connect(self._run_wizard)
        v.addWidget(wiz, alignment=Qt.AlignLeft)
        v.addStretch()
        return w

    def _page_game(self) -> QWidget:
        w, v = self._page("Game")
        self._section(v, "Game install folder")
        self.game_dir = QLineEdit()
        self.game_dir.setPlaceholderText("Folder that contains GenshinImpact.exe")
        self.game_dir.textChanged.connect(self._update_game_state)
        v.addLayout(self._with_browse(self.game_dir, folder=True))
        self.game_state = QLabel("", objectName="muted")
        self.game_state.setTextFormat(Qt.RichText)
        v.addWidget(self.game_state)
        open_game = QPushButton("Open game folder")
        open_game.clicked.connect(lambda: self.game_dir.text().strip() and open_path(self.game_dir.text().strip()))
        v.addWidget(open_game, alignment=Qt.AlignLeft)

        self._section(v, "Wine prefix")
        self.prefix = QLineEdit()
        v.addLayout(self._with_browse(self.prefix, folder=True))
        v.addWidget(QLabel("Where Proton keeps its Windows environment for the game.", objectName="muted"))

        self._section(v, "Account pages")
        self.browser_redirect = QCheckBox("Open “Register now” and “Forgot password” on the server")
        v.addWidget(self.browser_redirect)
        note = QLabel("While the game runs, the in-game browser is routed through the launcher, so these "
                      "links show the server's account page instead of HoYoverse's. Needs no admin "
                      "rights; everything is set up only inside the Wine prefix and removed when the "
                      "game closes.", objectName="muted")
        note.setWordWrap(True)
        v.addWidget(note)
        clear = QPushButton("Clear in-game browser cache")
        clear.setToolTip("Use this if a page in the game still looks old. Logins and settings stay.")
        clear.clicked.connect(self._clear_browser_cache)
        v.addWidget(clear, alignment=Qt.AlignLeft)
        v.addStretch()
        return w

    def _page_profiles(self) -> QWidget:
        w, v = self._page("Profiles")
        note = QLabel("A profile is a saved set of the game settings: game folder, Wine prefix, "
                      "Proton, patch, selected server and account pages. Use one per game copy or "
                      "per setup and switch with ☰ → Profile. Changes always go into the active "
                      "profile.", objectName="muted")
        note.setWordWrap(True)
        v.addWidget(note)
        self.profile_list = QListWidget(objectName="serverlist")
        self.profile_list.itemDoubleClicked.connect(lambda _i: self._switch_profile())
        v.addWidget(self.profile_list, 1)
        row = QHBoxLayout()
        for text, slot in (("Save current as new…", self._new_profile), ("Switch to", self._switch_profile),
                           ("Rename…", self._rename_profile), ("Remove", self._remove_profile)):
            b = QPushButton(text)
            b.clicked.connect(slot)
            row.addWidget(b)
        row.addStretch()
        v.addLayout(row)
        return w

    def _page_local(self) -> QWidget:
        w, v = self._page("Local server")
        note = QLabel("Run a Grasscutter server on this PC, for playing without a server of your own. "
                      "Press the download buttons below; nothing has to be installed by hand. "
                      "The check below says what is still missing.", objectName="muted")
        note.setWordWrap(True)
        v.addWidget(note)

        self._section(v, "Server folder")
        self.local_dir = QLineEdit()
        self.local_dir.textChanged.connect(lambda _t: self._check_local())
        v.addLayout(self._with_browse(self.local_dir, folder=True))
        row = QHBoxLayout()
        self.dl_server = QPushButton("Download server")
        self.dl_server.setToolTip("Latest release of propanisen/Grasscutter, checksum-verified. "
                                  "config.json and resources stay.")
        self.dl_server.clicked.connect(self._download_server)
        row.addWidget(self.dl_server)
        self.dl_res = QPushButton("Download resources")
        self.dl_res.setToolTip("The resource pack (about 500 MB to download, 3 GB on disk; needs git).")
        self.dl_res.clicked.connect(self._download_resources)
        row.addWidget(self.dl_res)
        self.dl_mongo = QPushButton("Download MongoDB")
        self.dl_mongo.setToolTip("MongoDB 8.0 from mongodb.com (about 100 MB), checksum-verified. It "
                                 "runs only while the local server runs, on this PC only.")
        self.dl_mongo.clicked.connect(self._download_mongo)
        row.addWidget(self.dl_mongo)
        open_dir = QPushButton("Open folder")
        open_dir.clicked.connect(lambda: self.local_dir.text().strip() and open_path(self.local_dir.text().strip()))
        row.addWidget(open_dir)
        open_log = QPushButton("Open server log")
        open_log.clicked.connect(lambda: open_path(local_server.log_file(self._local_folder())))
        row.addWidget(open_log)
        row.addStretch()
        v.addLayout(row)

        self._section(v, "Java")
        self.java = QLineEdit()
        self.java.setPlaceholderText("java")
        self.java.setToolTip("Leave at “java”: the launcher uses a system Java 21, else the one "
                             "it downloaded. Or pick a java executable.")
        self.java.editingFinished.connect(self._check_local)
        java_row = self._with_browse(self.java, folder=False, on_pick=self._check_local)
        self.dl_java = QPushButton("Download Java")
        self.dl_java.setToolTip("Java 21 (Eclipse Temurin JRE, about 50 MB) from adoptium.net, "
                                "checksum-verified, only for the launcher.")
        self.dl_java.clicked.connect(self._download_java)
        java_row.addWidget(self.dl_java)
        v.addLayout(java_row)

        self.local_autostart = QCheckBox("Start the local server when the launcher opens (and stop "
                                         "it when the launcher closes)")
        v.addWidget(self.local_autostart)

        self._section(v, "Backup")
        row = QHBoxLayout()
        save = QPushButton("Back up database…")
        save.setToolTip("Accounts, characters and the server's config.json as one zip file.")
        save.clicked.connect(self._backup)
        row.addWidget(save)
        load = QPushButton("Restore backup…")
        load.setToolTip("Replaces the local database; the current one is kept next to it.")
        load.clicked.connect(self._restore)
        row.addWidget(load)
        row.addStretch()
        v.addLayout(row)

        self._section(v, "Check")
        self.local_state = QLabel("", objectName="muted")
        self.local_state.setWordWrap(True)
        self.local_state.setTextFormat(Qt.RichText)
        self.local_state.setOpenExternalLinks(True)
        v.addWidget(self.local_state)
        self.progress.connect(self.local_state.setText)
        v.addStretch()
        return w

    def _page_servers(self) -> QWidget:
        w, v = self._page("Servers")
        v.addWidget(QLabel("Private servers you can connect to. The selected one is used on launch.",
                           objectName="muted"))
        self.server_list = QListWidget(objectName="serverlist")
        self.server_list.itemDoubleClicked.connect(lambda _i: self._edit_server())
        v.addWidget(self.server_list, 1)
        row = QHBoxLayout()
        for text, slot in (("Add", self._add_server), ("Edit", self._edit_server),
                           ("Remove", self._remove_server)):
            b = QPushButton(text)
            b.clicked.connect(slot)
            row.addWidget(b)
        row.addStretch()
        v.addLayout(row)
        return w

    def _page_compat(self) -> QWidget:
        w, v = self._page("Compatibility")
        self._section(v, "Proton")
        self.proton = QComboBox()
        self.proton.setEditable(True)
        self.proton.addItem(AUTO_PROTON)
        self.proton.addItems(list(runner.PROTON_CHOICES) + [str(p) for p in runner.installed_protons()])
        row = QHBoxLayout()
        row.addWidget(self.proton, 1)
        self.dl_proton = QPushButton("Download dwproton")
        self.dl_proton.clicked.connect(self._download_proton)
        row.addWidget(self.dl_proton)
        v.addLayout(row)
        installed = runner.installed_dwproton()
        self.proton_status = QLabel(f"Installed: {installed.name}" if installed else "dwproton not installed yet",
                                    objectName="muted")
        v.addWidget(self.proton_status)
        v.addWidget(QLabel("Automatic uses dwproton, which current game versions need on Linux. "
                           "You can also pick a Proton name umu knows or a path to a Proton folder.",
                           objectName="muted", wordWrap=True))
        umu = runner.umu_run()
        self._section(v, "umu-launcher")
        v.addWidget(QLabel(f"✔ {umu}" if umu else
                           '<span style="color:#c94f4f">✘ umu-run not found — install umu-launcher</span>',
                           objectName="muted"))
        v.addStretch()
        return w

    def _page_patch(self) -> QWidget:
        w, v = self._page("Patch")
        self._section(v, "Patch source")
        self.patch_source = QComboBox()
        self.patch_source.addItem("Verified release (download from GitHub)", "release")
        self.patch_source.addItem("Local file (own ext.dll)", "file")
        self.patch_source.currentIndexChanged.connect(self._update_patch_file_enabled)
        v.addWidget(self.patch_source)
        self.patch_file = QLineEdit()
        self.patch_file.setPlaceholderText("Path to your own ext.dll")
        v.addLayout(self._with_browse(self.patch_file, folder=False))

        self._section(v, "Current patch")
        info = self.main.patch_info
        text = (f"{info.short()} · {'verified release' if info.source == 'release' else 'unverified custom file'}"
                if info else "No patch loaded")
        v.addWidget(QLabel(text, objectName="muted", wordWrap=True))
        src = QPushButton("Patch source code")
        src.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(f"https://github.com/{PATCH_REPO}")))
        v.addWidget(src, alignment=Qt.AlignLeft)
        v.addWidget(QLabel("The patch is copied into the game only while it runs; the original "
                           "Astrolabe.dll is restored afterwards.", objectName="muted", wordWrap=True))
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
        col.addWidget(QLabel("Grasscutter private server launcher for Linux", objectName="muted"))
        head.addLayout(col)
        head.addStretch()
        v.addLayout(head)

        row = QHBoxLayout()
        self.check_btn = QPushButton("Check for updates")
        self.check_btn.clicked.connect(self._check_updates)
        row.addWidget(self.check_btn)
        gh = QPushButton("GitHub")
        gh.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(REPO_URL)))
        row.addWidget(gh)
        row.addStretch()
        v.addLayout(row)
        self.update_status = QLabel("", objectName="muted")
        v.addWidget(self.update_status)
        v.addSpacing(10)
        v.addWidget(QLabel("Unofficial fan-made tool for private servers you run yourself. Not "
                           "affiliated with or endorsed by HoYoverse / miHoYo. Never use your official "
                           "account credentials with a private server.", objectName="muted", wordWrap=True))
        v.addWidget(QLabel("License: GPL-3.0-or-later", objectName="muted"))
        v.addStretch()
        return w

    # -- load / save -------------------------------------------------------------
    def _load(self) -> None:
        c = self.work
        self.background.setText(c.get("background"))
        self._set_accent(c.get("accent"))
        self.local_dir.setText(c.get("local_server_dir"))
        self.java.setText(c.get("java"))
        self.local_autostart.setChecked(c.get("local_server_autostart") == "1")
        self._reload_profiles()
        self.game_dir.setText(c.get("game_dir"))
        self.prefix.setText(str(c.prefix))
        self.browser_redirect.setChecked(c.get("browser_redirect") != "0")
        self.proton.setCurrentText(c.get("proton") or AUTO_PROTON)
        idx = self.patch_source.findData(c.get("patch_source"))
        self.patch_source.setCurrentIndex(max(idx, 0))
        self.patch_file.setText(c.get("patch_file"))
        self._update_patch_file_enabled()
        self._update_game_state()
        self._reload_servers()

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
        c.set("local_server_autostart", "1" if self.local_autostart.isChecked() else "0")
        proton = self.proton.currentText().strip()
        c.set("proton", "" if proton == AUTO_PROTON else proton)  # empty = automatic
        c.set("prefix", self.prefix.text().strip())
        c.set("browser_redirect", "1" if self.browser_redirect.isChecked() else "0")
        c.set("game_dir", self.game_dir.text().strip())
        c.set("patch_source", self.patch_source.currentData())
        c.set("patch_file", self.patch_file.text().strip())
        c.set("background", self.background.text().strip())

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
            self.accent.insertItem(idx, self._swatch(color), f"Custom {color}", color)
        self.accent.setCurrentIndex(idx)

    def _accent_picked(self, idx: int) -> None:
        if self.accent.itemData(idx) != "custom":
            return
        c = QColorDialog.getColor(QColor(self.work.get("accent") or DEFAULT_ACCENT), self, "Accent colour")
        self._set_accent(c.name() if c.isValid() else (self.work.get("accent") or DEFAULT_ACCENT))

    # profiles
    def _reload_profiles(self, select: str | None = None):
        self.profile_list.clear()
        active = self.work.active_profile()
        for name in self.work.profiles():
            item = QListWidgetItem(name + ("    —    active" if name == active else ""))
            item.setSizeHint(QSize(0, 36))
            item.setData(Qt.UserRole, name)
            self.profile_list.addItem(item)
            if name == (select or active):
                self.profile_list.setCurrentItem(item)

    def _selected_profile(self) -> str | None:
        item = self.profile_list.currentItem()
        return item.data(Qt.UserRole) if item else None

    def _ask_profile_name(self, title: str, text: str = "") -> str | None:
        name, ok = QInputDialog.getText(self, title, "Profile name:", text=text)
        name = name.strip().replace("[", "").replace("]", "")
        if not ok or not name:
            return None
        if name in self.work.profiles() and name != text:
            QMessageBox.warning(self, APP_NAME, f"A profile named '{name}' already exists.")
            return None
        return name

    def _new_profile(self):
        name = self._ask_profile_name("New profile")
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
        new = old and self._ask_profile_name("Rename profile", old)
        if new:
            self.work.rename_profile(old, new)
            self._reload_profiles(select=new)

    def _remove_profile(self):
        name = self._selected_profile()
        if name and QMessageBox.question(self, "Remove profile", f"Remove profile '{name}'? The "
                                         "settings in use stay as they are.") == QMessageBox.Yes:
            self.work.remove_profile(name)
            self._reload_profiles()

    # local server
    def _local_folder(self) -> Path:
        return Path(self.local_dir.text().strip() or local_server.DEFAULT_DIR).expanduser()

    def _check_local(self):
        folder, java = self._local_folder(), self.java.text().strip() or "java"
        self.local_state.setText("Checking…")

        def show(found):
            jar, issues = found
            head = f"Server: {jar.name}" if jar else "Server: not downloaded yet"
            mongo = mongodb.installed_version()
            head += f" · MongoDB: {mongo}" if mongo else ""
            own_java = java_runtime.installed_version()
            head += f" · Java: {own_java}" if own_java else ""
            if issues:
                body = "<br>".join("✘ " + i for i in issues)
                body += (f'<br>Help: <a href="{local_server.SETUP_GUIDE}">server setup guide</a>')
            else:
                body = "✔ Ready. Start it with ☰ → Start local server."
            self.local_state.setText(f"{head}<br>{body}")
        run_bg(lambda: (local_server.find_jar(folder), local_server.problems(folder, java)), show,
               owner=self)

    def _run_download(self, work, done_text: str):
        buttons = (self.dl_server, self.dl_res, self.dl_mongo, self.dl_java)
        for b in buttons:
            b.setEnabled(False)

        def finish(result):
            for b in buttons:
                b.setEnabled(True)
            QMessageBox.information(self, APP_NAME, done_text.format(result=result))
            self._check_local()

        def fail(msg):
            for b in buttons:
                b.setEnabled(True)
            self.local_state.setText(f"✘ {msg}")
        run_bg(work, finish, fail, owner=self)

    def _run_wizard(self):
        self.reject()
        QTimer.singleShot(0, self.main.open_wizard)

    def _backup_blocked(self) -> bool:
        if self.main.local.running():
            QMessageBox.information(self, APP_NAME, "Stop the local server first (☰ → Stop local "
                                    "server), so the database files are complete.")
            return True
        return False

    def _backup(self):
        if self._backup_blocked():
            return
        import time as _time
        name = f"gclauncher-backup-{_time.strftime('%Y-%m-%d')}.zip"
        dest = QFileDialog.getSaveFileName(self, "Back up database", str(Path.home() / name),
                                           "Backup (*.zip)")[0]
        if not dest:
            return
        folder = self._local_folder()
        self.local_state.setText("Writing the backup…")
        run_bg(lambda: backup.create(Path(dest), folder),
               lambda p: (self.local_state.setText(f"✔ Backup saved: {p}"),
                          QMessageBox.information(self, APP_NAME, f"Backup saved:\n{p}")),
               lambda m: self.local_state.setText(f"✘ {m}"), owner=self)

    def _restore(self):
        if self._backup_blocked():
            return
        src = QFileDialog.getOpenFileName(self, "Restore backup", str(Path.home()),
                                          "Backup (*.zip)")[0]
        if not src:
            return
        try:
            info = backup.read_manifest(Path(src))
        except backup.BackupError as e:
            QMessageBox.warning(self, APP_NAME, str(e))
            return
        if QMessageBox.question(self, APP_NAME, f"Restore the backup from {info.get('created')}?\n\n"
                                "It replaces the local server's accounts and characters. The "
                                "current database is kept next to it as a copy.") != QMessageBox.Yes:
            return
        folder = self._local_folder()
        self.local_state.setText("Restoring…")
        run_bg(lambda: backup.restore(Path(src), folder),
               lambda _m: self.local_state.setText("✔ Backup restored. Start the local server to use it."),
               lambda m: self.local_state.setText(f"✘ {m}"), owner=self)

    def _download_java(self):
        self._run_download(lambda: java_runtime.download(self.progress.emit),
                           "Java {result} is ready.")

    def _download_mongo(self):
        self._run_download(lambda: mongodb.download(self.progress.emit),
                           "MongoDB {result} is ready.")

    def _download_server(self):
        folder = self._local_folder()
        self._run_download(lambda: local_server.download_server(folder, self.progress.emit),
                           "Server {result} is ready in " + str(folder) + ".")

    def _download_resources(self):
        folder = self._local_folder()
        self._run_download(lambda: local_server.download_resources(folder, self.progress.emit),
                           "The resource pack is ready.")

    def _clear_browser_cache(self):
        text = self.game_dir.text().strip()
        if not text:
            QMessageBox.information(self, APP_NAME, "Set the game folder first.")
            return
        browser_proxy.clear_browser_cache(Path(text).expanduser())
        QMessageBox.information(self, APP_NAME, "In-game browser cache cleared.")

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
        if srv and QMessageBox.question(self, "Remove server", f"Remove '{srv.name}'?") == QMessageBox.Yes:
            self.work.remove_server(srv.name)
            self._reload_servers()

    def _download_proton(self):
        self.dl_proton.setEnabled(False)
        self.proton_status.setText("Downloading dwproton…")
        run_bg(
            lambda: runner.ensure_dwproton(progress=lambda m: None),
            self._proton_downloaded,
            lambda e: (self.dl_proton.setEnabled(True), self.proton_status.setText(f"Failed: {e}")),
            owner=self,
        )

    def _proton_downloaded(self, path):
        self.dl_proton.setEnabled(True)
        self.proton_status.setText(f"Installed: {Path(path).name}")

    def _check_updates(self):
        self.check_btn.setEnabled(False)
        self.update_status.setText("Checking…")

        def done(up):
            self.check_btn.setEnabled(True)
            if up:
                self.update_status.setText(f"Version {up.version} is available — use the update button "
                                           "in the top-right corner.")
                self.main._on_update_check(up)
            else:
                self.update_status.setText("You are on the latest version (or GitHub is unreachable).")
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

class Background(QLabel):
    """Scaled, cropped background image filling the window."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._pix: QPixmap | None = None
        self.setAlignment(Qt.AlignCenter)

    def set_image(self, path: str) -> None:
        # Fall back to the bundled background when no custom image is set.
        src = path or str(paths.BACKGROUND)
        pix = QPixmap(src)
        if pix.isNull() and src != str(paths.BACKGROUND):
            pix = QPixmap(str(paths.BACKGROUND))
        self._pix = pix if not pix.isNull() else None
        self._rescale()

    def resizeEvent(self, e):  # noqa: N802
        self._rescale()
        super().resizeEvent(e)

    def _rescale(self):
        if self._pix:
            self.setPixmap(self._pix.scaled(self.size(), Qt.KeepAspectRatioByExpanding,
                                            Qt.SmoothTransformation))
        else:
            self.clear()


class NewsEntry(QFrame):
    """One release in the news box; a click opens its page."""

    def __init__(self, url: str):
        super().__init__(objectName="newsitem")
        self.url = url
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(url)

    def mouseReleaseEvent(self, e):  # noqa: N802
        if e.button() == Qt.LeftButton and self.rect().contains(e.position().toPoint()):
            QDesktopServices.openUrl(QUrl(self.url))
        super().mouseReleaseEvent(e)


def _styled(w: QWidget) -> QWidget:
    w.setAttribute(Qt.WA_StyledBackground, True)
    return w


class MainWindow(QMainWindow):
    progress = Signal(str)  # status text from worker threads (e.g. dwproton download)

    def __init__(self, cfg: Config):
        super().__init__()
        self.progress.connect(lambda m: self.play_hint.setText(m))
        self.cfg = cfg
        self.proc: subprocess.Popen | None = None
        self.browser_session: browser_proxy.Session | None = None
        self.local = local_server.LocalServer()
        self.patch_info: patch.PatchInfo | None = None
        self.server_version = ""
        self.server_online: bool | None = None  # None until the first status check answers
        self.update_info: updater.Update | None = None
        self._restart_path: Path | None = None  # updated AppImage waiting for a restart
        self._launch_action = None
        self.setWindowTitle(f"{APP_NAME} {__version__}")
        self.resize(1280, 720)
        self.setMinimumSize(980, 600)

        root = _styled(QWidget(objectName="root"))
        self.setCentralWidget(root)
        self.bg = Background(root)
        self.dimmer = _styled(QWidget(root, objectName="dimmer"))
        self.dimmer.hide()

        h = QHBoxLayout(root)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        h.addWidget(self._build_sidebar())

        main = QVBoxLayout()
        main.setContentsMargins(0, 0, 0, 0)
        main.setSpacing(0)
        main.addLayout(self._build_topbar())
        middle = QHBoxLayout()
        middle.setContentsMargins(32, 18, 32, 0)
        middle.addWidget(self._build_news(), alignment=Qt.AlignTop)
        middle.addStretch(1)
        main.addLayout(middle, 1)
        main.addWidget(self._build_bottombar())
        h.addLayout(main, 1)

        self.bg.set_image(cfg.get("background"))
        self.refresh_news()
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
        self.refresh_profile_state()
        if cfg.get("local_server_autostart") == "1":
            QTimer.singleShot(0, lambda: self.start_local_server(quiet=True))
        QTimer.singleShot(400, self._first_run)
        self.proc_timer = QTimer(self, interval=1_000, timeout=self.poll_game)

    # -- construction ------------------------------------------------------------
    def _side_button(self, icon: str, tip: str, slot) -> QToolButton:
        b = QToolButton()
        b.setIcon(svg_icon(icon))
        b.setIconSize(QSize(24, 24))
        b.setFixedSize(44, 44)
        b.setToolTip(tip)
        b.setCursor(Qt.PointingHandCursor)
        b.clicked.connect(slot)
        return b

    def _build_sidebar(self) -> QWidget:
        side = _styled(QFrame(objectName="sidebar"))
        side.setFixedWidth(72)
        v = QVBoxLayout(side)
        v.setContentsMargins(14, 18, 14, 18)
        v.setSpacing(12)
        if paths.ICON.is_file():
            logo = QLabel()
            logo.setPixmap(QPixmap(str(paths.ICON)).scaled(44, 44, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            logo.setToolTip(f"{APP_NAME} {__version__}")
            v.addWidget(logo, alignment=Qt.AlignHCenter)
            v.addSpacing(14)
        v.addWidget(self._side_button("folder", "Open game folder", self.open_game_folder))
        v.addWidget(self._side_button("log", "Open game log", lambda: open_path(paths.GAME_LOG)))
        v.addWidget(self._side_button("user", "Account page: create an account or change the "
                                      "password", self.open_account_page))
        v.addStretch()
        v.addWidget(self._side_button(
            "link", "GCLauncher on GitHub", lambda: QDesktopServices.openUrl(QUrl(REPO_URL))))
        return side

    def _build_topbar(self) -> QHBoxLayout:
        top = QHBoxLayout()
        top.setContentsMargins(28, 22, 28, 0)
        title = QLabel(APP_NAME)
        f = title.font()
        f.setPointSizeF(20)
        f.setBold(True)
        title.setFont(f)
        title.setStyleSheet("color: rgba(255,255,255,235);")
        top.addWidget(title, alignment=Qt.AlignTop)
        top.addStretch()
        self.update_btn = QPushButton(objectName="update")
        self.update_btn.hide()
        self.update_btn.clicked.connect(self.on_update_clicked)
        top.addWidget(self.update_btn, alignment=Qt.AlignTop)
        top.addSpacing(8)
        gear = QToolButton(objectName="topbtn")
        gear.setIcon(svg_icon("gear"))
        gear.setIconSize(QSize(22, 22))
        gear.setFixedSize(38, 38)
        gear.setToolTip("Settings")
        gear.setCursor(Qt.PointingHandCursor)
        gear.clicked.connect(lambda: self.open_settings())
        top.addWidget(gear, alignment=Qt.AlignTop)
        return top

    def _mini_button(self, icon: str, tip: str, slot, name: str = "mini", size: int = 34) -> QToolButton:
        b = QToolButton(objectName=name)
        b.setIcon(svg_icon(icon))
        b.setIconSize(QSize(size // 2, size // 2))
        b.setFixedSize(size, size)
        b.setToolTip(tip)
        b.setCursor(Qt.PointingHandCursor)
        b.clicked.connect(slot)
        return b

    def _build_news(self) -> QWidget:
        card = _styled(QFrame(objectName="card"))
        card.setFixedWidth(430)
        v = QVBoxLayout(card)
        v.setContentsMargins(16, 12, 10, 12)
        v.setSpacing(4)
        head = QHBoxLayout()
        head.addWidget(QLabel("News", objectName="cardtitle"))
        head.addStretch()
        head.addWidget(self._mini_button("refresh", "Reload news", self.refresh_news, "minidark", 26))
        v.addLayout(head)
        self.news_list = QVBoxLayout()
        self.news_list.setSpacing(2)
        v.addLayout(self.news_list)
        self.news_empty = QLabel("Loading…", objectName="newssum")
        v.addWidget(self.news_empty)
        return card

    def _build_status_card(self) -> QWidget:
        card = _styled(QFrame(objectName="card"))
        g = QGridLayout(card)
        g.setContentsMargins(16, 12, 16, 12)
        g.setHorizontalSpacing(14)
        g.setVerticalSpacing(5)

        srow = QHBoxLayout()
        srow.setSpacing(8)
        self.server_box = QComboBox(objectName="serverbox")
        self.server_box.setCursor(Qt.PointingHandCursor)
        self.server_box.currentTextChanged.connect(self.on_server_changed)
        srow.addWidget(self.server_box)
        srow.addWidget(self._mini_button("plus", "Add server", self.add_server))
        self.edit_server_btn = self._mini_button("edit", "Edit this server", self.edit_server)
        srow.addWidget(self.edit_server_btn)
        srow.addStretch()
        g.addLayout(srow, 0, 0, 1, 2)

        def row(r: int, key: str) -> QLabel:
            g.addWidget(QLabel(key, objectName="key"), r, 0, Qt.AlignTop)
            val = QLabel("…", objectName="val")
            val.setTextFormat(Qt.RichText)
            val.setWordWrap(True)
            g.addWidget(val, r, 1)
            return val

        self.status = row(1, "Server")
        self.game_state = row(2, "Game")
        self.patch_label = row(3, "Patch")
        self.proton_label = row(4, "Proton")
        self.profile_label = row(5, "Profile")
        self.local_label = row(6, "This PC")
        self._row_keys = {lbl: g.itemAtPosition(r, 0).widget() for r, lbl in
                          ((5, self.profile_label), (6, self.local_label))}
        g.setColumnStretch(1, 1)
        return card

    def _build_bottombar(self) -> QWidget:
        bar = _styled(QWidget(objectName="bottombar"))
        bar.setMinimumHeight(200)
        h = QHBoxLayout(bar)
        h.setContentsMargins(32, 30, 40, 28)
        h.setSpacing(24)

        left = QVBoxLayout()
        left.addStretch()
        status_card = self._build_status_card()
        status_card.setMaximumWidth(620)
        left.addWidget(status_card)
        h.addLayout(left, 1)

        right = QVBoxLayout()
        right.setSpacing(8)
        right.addStretch()
        self.busy = QProgressBar(objectName="busy")
        self.busy.setRange(0, 0)
        self.busy.setTextVisible(False)
        self.busy.setFixedHeight(4)
        self.busy.hide()
        right.addWidget(self.busy)
        launch_row = QHBoxLayout()
        launch_row.setSpacing(8)
        self.play = QPushButton("Launch", objectName="launch")
        self.play.setCursor(Qt.PointingHandCursor)
        self.play.setMinimumWidth(300)
        self.play.clicked.connect(self.on_launch_clicked)
        launch_row.addWidget(self.play)
        self.menu_btn = QToolButton(objectName="menubtn")
        self.menu_btn.setIcon(svg_icon("menu", accent_colors(self.cfg.get("accent"))[3]))
        self.menu_btn.setIconSize(QSize(24, 24))
        self.menu_btn.setToolTip("Quick actions")
        self.menu_btn.setCursor(Qt.PointingHandCursor)
        self.menu_btn.setPopupMode(QToolButton.InstantPopup)
        self.menu_btn.setMenu(self._build_quick_menu())
        launch_row.addWidget(self.menu_btn)
        right.addLayout(launch_row)
        self.play_hint = QLabel("", objectName="hint")
        self.play_hint.setAlignment(Qt.AlignRight)
        self.play_hint.setWordWrap(True)
        self.play_hint.setMaximumWidth(420)
        right.addWidget(self.play_hint, alignment=Qt.AlignRight)
        h.addLayout(right)
        return bar

    def _build_quick_menu(self) -> QMenu:
        """Actions only; every setting stays behind the gear."""
        m = QMenu(self)
        self.act_patch = m.addAction("Update patch now", lambda: self.load_patch(online=True))
        self.act_restore = m.addAction("Restore original game files", self.restore_game_files)
        self.act_proton = m.addAction("Download / update dwproton", self.download_proton)
        self.act_webcache = m.addAction("Clear in-game browser cache", self.clear_browser_cache)
        m.addSeparator()
        self.profile_menu = m.addMenu("Profile")
        m.addAction("Open account page", self.open_account_page)
        self.act_local = m.addAction("Start local server", self.toggle_local_server)
        m.addAction("Open local server log", lambda: open_path(local_server.log_file(
            Path(self.cfg.get("local_server_dir")).expanduser())))
        m.addSeparator()
        m.addAction("Open game folder", self.open_game_folder)
        m.addAction("Open game log", lambda: open_path(paths.GAME_LOG))
        m.addAction("Open Wine prefix", lambda: open_path(self.cfg.prefix))
        m.addAction("Open config folder", lambda: open_path(paths.CONFIG_DIR))
        m.addSeparator()
        m.addAction("Settings…", lambda: self.open_settings())
        m.aboutToShow.connect(self._update_quick_menu)
        return m

    def _update_quick_menu(self):
        idle = self.proc is None
        for act in (self.act_patch, self.act_restore, self.act_proton, self.act_webcache):
            act.setEnabled(idle)
        gd = self.cfg.game_dir
        self.act_restore.setEnabled(idle and bool(gd) and patch.is_applied(gd))
        self.act_local.setText("Stop local server" if self.local.running() else "Start local server")
        self.profile_menu.clear()
        active = self.cfg.active_profile()
        for name in self.cfg.profiles():
            act = self.profile_menu.addAction(name, lambda n=name: self.switch_profile(n))
            act.setCheckable(True)
            act.setChecked(name == active)
            act.setEnabled(idle)
        if self.cfg.profiles():
            self.profile_menu.addSeparator()
        self.profile_menu.addAction("Manage profiles…", lambda: self.open_settings("Profiles"))

    # -- self update -------------------------------------------------------------
    def _on_update_check(self, up):
        if self._restart_path:
            return  # an update is already installed and waits for the restart
        self.update_info = up
        if up:
            self.update_btn.setText(f"⬆  Update to v{up.version}")
            self.update_btn.show()

    def on_update_clicked(self):
        up = self.update_info
        if not up:
            return
        if not updater.running_appimage():
            QDesktopServices.openUrl(QUrl(up.url))
            return
        if self._restart_path:
            self.restart_launcher()
            return
        if QMessageBox.question(self, APP_NAME,
                                f"Download and install GCLauncher v{up.version}?\n"
                                "When it is done, a restart button appears here."
                                ) != QMessageBox.Yes:
            return
        self.update_btn.setEnabled(False)
        self.update_btn.setText("Downloading update…")
        run_bg(lambda: updater.apply_appimage_update(up), self._update_done, self._update_failed)

    def _update_done(self, path):
        self._restart_path = path
        self.update_btn.setEnabled(True)
        self.update_btn.setText(f"↻  Restart to v{self.update_info.version}")
        self.update_btn.setToolTip("The update is installed. Restart the launcher to use it.")

    def restart_launcher(self):
        """Start the updated AppImage and close this instance."""
        if self.proc and self.proc.poll() is None:
            QMessageBox.information(self, APP_NAME, "The game is still running. Close the game "
                                    "first, then restart the launcher.")
            return
        try:
            updater.start_detached(self._restart_path)
        except OSError as exc:
            QMessageBox.warning(self, APP_NAME, f"Could not restart: {exc}\n"
                                "Please start GCLauncher again yourself.")
            return
        QApplication.quit()

    def _update_failed(self, msg):
        self.update_btn.setEnabled(True)
        self.update_btn.setText("⬆  Update")
        QMessageBox.warning(self, APP_NAME, f"Update failed: {msg}")

    # -- layout ----------------------------------------------------------------
    def resizeEvent(self, e):  # noqa: N802
        r = self.centralWidget().rect()
        self.bg.setGeometry(r)
        self.bg.lower()
        self.dimmer.setGeometry(r)
        super().resizeEvent(e)

    # -- servers -----------------------------------------------------------------
    def reload_servers(self, select: str | None = None):
        self.server_box.blockSignals(True)
        self.server_box.clear()
        for s in self.cfg.servers():
            self.server_box.addItem(s.name)
        active = select or (self.cfg.active_server().name if self.cfg.active_server() else "")
        if active:
            self.server_box.setCurrentText(active)
        self.server_box.setVisible(self.server_box.count() > 0)
        self.edit_server_btn.setVisible(self.server_box.count() > 0)
        self.server_box.blockSignals(False)
        self.on_server_changed(self.server_box.currentText())

    def add_server(self):
        dlg = ServerDialog(self)
        if dlg.exec():
            srv = dlg.value()
            self.cfg.save_server(srv)
            self.cfg.set("active_server", srv.name)
            self.cfg.save()
            self.reload_servers(select=srv.name)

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
            self.reload_servers(select=new.name)

    def current_server(self) -> Server | None:
        return self.cfg.server(self.server_box.currentText())

    def on_server_changed(self, name: str):
        if name:
            self.cfg.set("active_server", name)
            self.cfg.save()
        self.server_version = ""
        self.server_online: bool | None = None  # None until the first status check answers
        self.refresh_status()
        self.refresh_game_state()

    @Slot()
    def refresh_status(self):
        self.refresh_local_state()
        srv = self.current_server()
        if not srv:
            self.status.setText("No server yet — add one with ＋.")
            return
        name = srv.name
        run_bg(lambda: server.probe(srv), lambda st: self._show_status(name, st))

    def _show_status(self, name: str, st: server.Status):
        if name != self.server_box.currentText():
            return
        color = "#5fd38d" if st.online else "#ef6b6b"
        self.status.setText(f'<span style="color:{color}">●</span> {st.describe()}')
        self.server_version = st.version if st.online else ""
        self.server_online = st.online
        self.refresh_game_state()

    # -- game folder -------------------------------------------------------------
    def open_game_folder(self):
        if self.cfg.game_dir:
            open_path(self.cfg.game_dir)
        else:
            self.open_settings("Game")

    def refresh_game_state(self):
        self.game_state.setText(game_state_text(self.cfg.game_dir, self.server_version))
        self.refresh_proton_state()
        self.update_play_state()

    def refresh_proton_state(self):
        chosen = self.cfg.get("proton")
        if chosen:
            self.proton_label.setText(chosen)
        elif (installed := runner.installed_dwproton()):
            self.proton_label.setText(f"✔ {installed.name} (automatic)")
        else:
            self.proton_label.setText("dwproton is downloaded on first launch")

    def restore_game_files(self):
        gd = self.cfg.game_dir
        restored = bool(gd) and patch.restore(gd)
        self.play_hint.setText("Original game files restored." if restored
                               else "Nothing to restore — the game files are original.")

    def download_proton(self):
        self._set_busy(True)
        self.play_hint.setText("Downloading dwproton…")

        def done(path):
            self._set_busy(False)
            self.play_hint.setText(f"dwproton ready: {Path(path).name}")
            self.refresh_proton_state()

        def failed(msg):
            self._set_busy(False)
            self.play_hint.setText(f"dwproton download failed: {msg}")
        run_bg(lambda: runner.ensure_dwproton(progress=self.progress.emit), done, failed, owner=self)

    # -- news --------------------------------------------------------------------
    def refresh_news(self):
        cached = news.cached_news()
        if cached:
            self._show_news(cached)
        run_bg(news.fetch, self._show_news, owner=self)

    def _show_news(self, items: list[news.NewsItem]):
        while self.news_list.count():
            w = self.news_list.takeAt(0).widget()
            if w:
                w.deleteLater()
        self.news_empty.setVisible(not items)
        self.news_empty.setText("No news — GitHub could not be reached.")
        for item in news.pick(items):
            self.news_list.addWidget(self._news_entry(item))

    def _news_entry(self, item: news.NewsItem) -> QWidget:
        entry = _styled(NewsEntry(item.url))
        v = QVBoxLayout(entry)
        v.setContentsMargins(8, 6, 8, 6)
        v.setSpacing(1)
        for text, name in ((f"{item.source.upper()} · {item.date}", "newsmeta"),
                           (item.title, "newstitle"), (item.summary, "newssum")):
            if text:
                lbl = QLabel(text, objectName=name)
                lbl.setWordWrap(True)
                v.addWidget(lbl)
        return entry

    # -- setup assistant -------------------------------------------------------------------
    def _first_run(self):
        if self.cfg.get("setup_done") == "1":
            return
        if self.cfg.game_dir and self.cfg.servers():  # set up before the assistant existed
            self.cfg.set("setup_done", "1")
            self.cfg.save()
            return
        self.open_wizard()

    def open_wizard(self):
        if self.proc:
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
        if dlg.wants_local_server() and self.cfg.get("local_server_autostart") == "1" \
                and not self.local.running():
            self.start_local_server()

    # -- account page, profiles, local server --------------------------------------------
    def open_account_page(self):
        srv = self.current_server()
        if not srv:
            self.play_hint.setText("Add a server first.")
            return
        QDesktopServices.openUrl(QUrl(f"{srv.base_url}/account"))

    def switch_profile(self, name: str):
        if self.proc:
            return
        self.cfg.switch_profile(name)
        self.cfg.save()
        self.play_hint.setText(f"Profile: {name}")
        self._reload_all()

    def refresh_profile_state(self):
        name = self.cfg.active_profile()
        self.profile_label.setText(name)
        for w in (self.profile_label, self._row_keys[self.profile_label]):
            w.setVisible(bool(name))

    def refresh_local_state(self):
        folder = Path(self.cfg.get("local_server_dir")).expanduser()
        running = self.local.running()
        show = running or local_server.find_jar(folder) is not None
        for w in (self.local_label, self._row_keys[self.local_label]):
            w.setVisible(show)
        if running:
            self.local_label.setText('<span style="color:#5fd38d">●</span> local server running')
        elif self.local.crashed():
            if self.local.mongo.running():  # the server is gone; its database can go too
                run_bg(self.local.mongo.stop)
            self.local_label.setText('<span style="color:#ef6b6b">●</span> local server stopped with '
                                     "an error (☰ → Open local server log)")
        else:
            self.local_label.setText('<span style="color:#9aa0b0">●</span> local server stopped '
                                     "(☰ → Start local server)")

    def toggle_local_server(self):
        if self.local.running():
            self.stop_local_server()
        else:
            self.start_local_server()

    def start_local_server(self, quiet: bool = False):
        folder = Path(self.cfg.get("local_server_dir")).expanduser()
        java = self.cfg.get("java") or "java"

        def checked(issues):
            if issues:
                if quiet:
                    self.play_hint.setText("Local server not started: " + issues[0])
                    return
                box = QMessageBox(QMessageBox.Warning, APP_NAME,
                                  "The local server cannot start yet:\n\n• " + "\n• ".join(issues),
                                  parent=self)
                settings = box.addButton("Open settings", QMessageBox.AcceptRole)
                box.addButton(QMessageBox.Close)
                box.exec()
                if box.clickedButton() is settings:
                    self.open_settings("Local server")
                return
            try:
                self.local.start(folder, java)
            except local_server.LocalServerError as e:
                self.play_hint.setText(f"Local server: {e}")
                return
            self._use_local_server()
            self.play_hint.setText("Local server starting… the first start takes a minute. "
                                   "Launch turns on once it answers.")
            self.refresh_local_state()
        run_bg(lambda: local_server.problems(folder, java), checked, owner=self)

    def _use_local_server(self):
        """Select the "This PC" server entry, adding it the first time."""
        name = "This PC"
        if not any(s.host in ("127.0.0.1", "localhost") and s.port == local_server.DISPATCH_PORT
                   for s in self.cfg.servers()):
            self.cfg.save_server(Server(name, "127.0.0.1", local_server.DISPATCH_PORT))
        local = next(s for s in self.cfg.servers()
                     if s.host in ("127.0.0.1", "localhost") and s.port == local_server.DISPATCH_PORT)
        self.cfg.set("active_server", local.name)
        self.cfg.save()
        self.reload_servers(select=local.name)

    def stop_local_server(self):
        if self.proc:
            QMessageBox.information(self, APP_NAME, "Close the game before stopping the local server.")
            return
        self.play_hint.setText("Stopping the local server…")
        local = self.local

        def done(_):
            self.play_hint.setText("Local server stopped.")
            self.refresh_local_state()
            self.refresh_status()
        run_bg(local.stop, done, owner=self)

    def clear_browser_cache(self):
        gd = self.cfg.game_dir
        if not gd:
            self.play_hint.setText("Set the game folder first.")
            return
        browser_proxy.clear_browser_cache(gd)
        self.play_hint.setText("In-game browser cache cleared. Pages load fresh on the next start.")

    def recover_crashed_session(self):
        gd = self.cfg.game_dir
        if gd and patch.is_applied(gd):
            patch.restore(gd)
            self.play_hint.setText("Restored original files from an interrupted session.")
        # A crash can leave the in-game browser pointed at a proxy that no longer runs.
        prefix = self.cfg.prefix
        if not browser_proxy.wine_running(prefix):
            try:
                browser_proxy.uninstall(prefix)
            except Exception as e:  # noqa: BLE001 - never block the launcher on this
                browser_proxy.log(f"cleanup at start failed: {e}")

    # -- patch -------------------------------------------------------------------
    def load_patch(self, online: bool):
        self.patch_label.setText("checking…")
        if self.cfg.get("patch_source") == "file":
            try:
                self._patch_ready(patch.custom_patch(Path(self.cfg.get("patch_file")).expanduser()))
            except patch.PatchError as e:
                self._patch_failed(str(e))
            return

        def work():
            try:
                return patch.fetch_latest_release() if online else patch.cached_release()
            except patch.PatchError:
                cached = patch.cached_release()
                if cached:
                    return cached
                raise
        run_bg(work, self._patch_ready, self._patch_failed)

    def _patch_ready(self, info: patch.PatchInfo | None):
        self.patch_info = info
        if info:
            check = "✔ verified" if info.source == "release" else "⚠ unverified custom file"
            self.patch_label.setText(f"{info.short()}  {check}")
        else:
            self.patch_label.setText("none available")
        self.update_play_state()

    def _patch_failed(self, msg: str):
        self.patch_info = None
        hint = " — build ext.dll (docs/build-patch.md) and set it under Settings → Patch"
        self.patch_label.setText(f"✘ {msg}{hint if self.cfg.get('patch_source') == 'release' else ''}")
        self.update_play_state()

    # -- launch ------------------------------------------------------------------
    def update_play_state(self):
        """Pick what the big button does: launch, or lead the user to what is missing."""
        if self.proc:
            return
        self._launch_action = None
        if not self.current_server():
            self.play.setText("Add server")
            self._launch_action = self.add_server
            self.play.setEnabled(True)
        elif not patch.find_game_exe(self.cfg.game_dir):
            self.play.setText("Set game folder")
            self._launch_action = lambda: self.open_settings("Game")
            self.play.setEnabled(True)
        elif self.server_online is False:
            # The game would only end at a connection error; the status check runs every 10 s
            # and turns the button back on once the server answers.
            self.play.setText("Server offline")
            self.play.setEnabled(False)
            self.play_hint.setText(OFFLINE_HINT)
        else:
            self.play.setText("Launch")
            ok = bool(self.patch_info) and bool(runner.umu_run())
            self.play.setEnabled(ok)
            if not runner.umu_run():
                self.play_hint.setText("umu-run not found — install umu-launcher")
            elif not self.patch_info:
                self.play_hint.setText("Waiting for the client patch…")
            elif self.play_hint.text() in ("Waiting for the client patch…", OFFLINE_HINT,
                                           "umu-run not found — install umu-launcher"):
                self.play_hint.setText("")

    def on_launch_clicked(self):
        if self._launch_action:
            self._launch_action()
        else:
            self.start_game()

    def _set_busy(self, busy: bool):
        self.busy.setVisible(busy)

    def start_game(self):
        srv, gd = self.current_server(), self.cfg.game_dir
        exe = patch.find_game_exe(gd)
        if not (srv and gd and exe and self.patch_info) or self.server_online is False:
            return
        self.play.setEnabled(False)
        self.play.setText("Starting…")
        self._set_busy(True)
        # Resolve Proton (may download dwproton on first run) off the GUI thread.
        chosen = self.cfg.get("proton")
        run_bg(
            lambda: chosen or runner.ensure_dwproton(progress=self.progress.emit),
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
            return f" · account pages: {e}"
        except Exception as e:  # noqa: BLE001 - the game still runs without it
            browser_proxy.log(f"not started: {e!r}")
            return " · account pages not redirected (see browser-proxy.log)"

    def _stop_browser_redirect(self):
        session, self.browser_session = self.browser_session, None
        if session:
            run_bg(lambda: session.close())

    def _do_launch(self, srv, gd, exe, proton):
        note = ""
        try:
            patch.apply(gd, self.patch_info, srv.address)
            note = self._start_browser_redirect(srv)
            self.proc = runner.launch(self.cfg, srv, exe, proton)
        except Exception as e:  # noqa: BLE001
            patch.restore(gd)
            self._stop_browser_redirect()
            self._launch_failed(str(e))
            return
        self._set_busy(False)
        self.play.setText("Running")
        self.play_hint.setText(f"Connected to {srv.name} · log: {paths.GAME_LOG}{note}")
        self.proc_timer.start()

    def _launch_failed(self, msg: str):
        self._set_busy(False)
        self.update_play_state()
        QMessageBox.critical(self, APP_NAME, msg)

    def poll_game(self):
        if self.proc and self.proc.poll() is not None:
            code = self.proc.returncode
            self.proc = None
            self.proc_timer.stop()
            self._set_busy(False)
            restored = patch.restore(self.cfg.game_dir) if self.cfg.game_dir else False
            self._stop_browser_redirect()
            self.play_hint.setText(f"Game exited (code {code})" + (" · original files restored" if restored else ""))
            self.update_play_state()

    # -- settings ------------------------------------------------------------------
    def open_settings(self, page: str = "General"):
        if self.proc:
            QMessageBox.information(self, APP_NAME, "Close the game before changing settings.")
            return
        dlg = SettingsDialog(self, self.cfg, page)
        self.dimmer.raise_()
        self.dimmer.show()
        try:
            if dlg.exec():
                dlg.apply()
        finally:
            self.dimmer.hide()
            dlg.deleteLater()
        # Reload from disk so raw config.ini edits take effect, then refresh the UI.
        self.cfg = Config()
        self._reload_all()

    def _reload_all(self):
        accent = self.cfg.get("accent")
        QApplication.instance().setStyleSheet(build_style(accent))
        self.menu_btn.setIcon(svg_icon("menu", accent_colors(accent)[3]))
        self.bg.set_image(self.cfg.get("background"))
        self.reload_servers()
        self.load_patch(online=False)
        self.refresh_profile_state()
        self.refresh_local_state()

    def closeEvent(self, e):  # noqa: N802
        if self.proc and self.proc.poll() is None:
            QMessageBox.information(self, APP_NAME, "The game is still running. Close the game first, "
                                    "so the launcher can restore the original files.")
            e.ignore()
            return
        if self.local.running():
            self.play_hint.setText("Stopping the local server…")
            QApplication.setOverrideCursor(Qt.WaitCursor)
            QApplication.processEvents()
            try:
                self.local.stop()
            finally:
                QApplication.restoreOverrideCursor()
        super().closeEvent(e)


def _dark_palette() -> QPalette:
    """Palette for message boxes, menus and file dialogs that the stylesheet does not cover."""
    pal = QPalette()
    for role, color in (
        (QPalette.Window, "#2a2f3d"), (QPalette.WindowText, "#f2f4f8"),
        (QPalette.Base, "#1f2430"), (QPalette.AlternateBase, "#2a2f3d"),
        (QPalette.Text, "#f2f4f8"), (QPalette.Button, "#353b4c"),
        (QPalette.ButtonText, "#f2f4f8"), (QPalette.Highlight, "#c99a2e"),
        (QPalette.HighlightedText, "#1b1406"), (QPalette.ToolTipBase, "#2a2f3d"),
        (QPalette.ToolTipText, "#f2f4f8"), (QPalette.PlaceholderText, "#9aa0b0"),
    ):
        pal.setColor(role, QColor(color))
    return pal


def main() -> int:
    paths.ensure_dirs()
    app = QApplication([])
    app.setApplicationName(APP_NAME)
    app.setDesktopFileName("gclauncher")
    app.setStyle("Fusion")
    app.setPalette(_dark_palette())
    if paths.ICON.is_file():
        app.setWindowIcon(QIcon(str(paths.ICON)))
    app.setFont(QFont(app.font().family(), 10))
    cfg = Config()
    app.setStyleSheet(build_style(cfg.get("accent")))
    win = MainWindow(cfg)
    win.show()
    return app.exec()
