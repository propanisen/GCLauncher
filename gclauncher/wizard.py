"""First-run setup assistant: game folder, server (own address or one on this PC), Android data,
patch.

Shown on the first start and from Settings -> General. Next stays off until the step has what it
needs, and the hint next to it says what is missing. Downloads show a progress bar each. It
writes everything into the config only when the user presses Finish; Cancel leaves the config as
it was.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QPushButton, QRadioButton, QSpinBox, QStackedWidget,
    QToolButton, QVBoxLayout, QWidget,
)

from . import APP_NAME, android_mirror, exe_icon, java_runtime, local_server, mongodb, paths, patch, server
from .config import Config, Server
from .i18n import N_, tr
from .ui import (address_value, check_game_folder, link_address_fields, ANDROID_MIRROR_GUIDE, INK, android_mirror_text, ask, ProgressRow, accent_colors, game_state_text, run_bg,
                 svg_icon)

LOCAL_NAME = N_("This PC")
# Client versions the server releases support, newest first. The setup assistant accepts any of
# them; the main window warns when the game and the chosen server differ.
GAME_VERSIONS = ("7.3.0", "7.2.0")
GAME_VERSION = " / ".join(GAME_VERSIONS)  # shown in texts

WELCOME, GAME, CHOICE, REMOTE, LOCAL, ANDROID, PATCH, MODS, DONE = range(9)


class LocalDownloads(QWidget):
    """The four downloads a server on this PC needs, each with a progress bar.

    They are shared by every server on this PC, so they are fetched only once. `changed` fires
    when the state is known or changes; `ready` and `busy` tell where things stand.
    """

    changed = Signal()
    tick = Signal(str, object, str)  # download key, fraction (or None), detail
    note = Signal(str)

    WAITING = {"server": N_("waiting · about 90 MB"), "resources": N_("waiting · about 500 MB, 3 GB on disk"),
               "mongodb": N_("waiting · about 110 MB"), "java": N_("waiting · about 50 MB")}

    def __init__(self, cfg: Config, parent=None):
        super().__init__(parent)
        self.cfg = cfg
        self.ready = False
        self.busy = False
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(9)
        self.rows = {
            "server": ProgressRow(tr("Grasscutter server")),
            "resources": ProgressRow(tr("Resource pack")),
            "mongodb": ProgressRow(tr("MongoDB 8.0")),
            "java": ProgressRow(tr("Java 21")),
        }
        for row in self.rows.values():
            v.addWidget(row)
        line = QHBoxLayout()
        self.button = QPushButton(tr("Download everything"), objectName="primary")
        self.button.clicked.connect(self.download)
        line.addWidget(self.button)
        self.state = QLabel("", objectName="muted")
        self.state.setWordWrap(True)
        self.state.setTextFormat(Qt.RichText)
        line.addWidget(self.state, 1)
        v.addLayout(line)
        self.tick.connect(lambda key, f, d: self.rows[key].tick(f, d))
        self.note.connect(lambda m: self.state.setText(m))

    def folder(self) -> Path:
        return Path(self.cfg.get("local_server_dir") or local_server.DEFAULT_DIR).expanduser()

    def status(self) -> dict[str, str]:
        """For each download: "" if still needed, else a short "what is there" text."""
        folder, java = self.folder(), self.cfg.get("java")
        jar = local_server.find_jar(folder)
        java_ok = (local_server.java_major(local_server.resolve_java(java)) or 0) >= 21
        mongo = mongodb.answers() or bool(mongodb.mongod_path())
        return {
            "server": jar.name if jar else "",
            "resources": tr("in place") if jar and local_server.has_resources(folder) else "",
            "mongodb": (mongodb.installed_version() or tr("running")) if mongo else "",
            "java": (java_runtime.installed_version() or tr("found on this system")) if java_ok else "",
        }

    def check(self):
        if self.busy:
            return
        self.state.setText(tr("Checking…"))

        def show(state: dict[str, str]):
            for key, have in state.items():
                if have:
                    self.rows[key].done(have)
                else:
                    self.rows[key].waiting(tr(self.WAITING[key]))
            self.ready = all(state.values())
            self.button.setVisible(not self.ready)
            self.state.setText(tr("✔ Everything is here.") if self.ready else "")
            self.changed.emit()
        run_bg(self.status, show, owner=self)

    def download(self):
        folder = self.folder()
        say = self.note.emit

        def tick_for(key):
            return lambda fraction, detail: self.tick.emit(key, fraction, detail)

        def work():
            state = self.status()
            steps = (
                ("server", lambda t: local_server.download_server(folder, say, t)),
                ("resources", lambda t: local_server.download_resources(folder, say, t)),
                ("mongodb", lambda t: mongodb.download(say, t)),
                ("java", lambda t: java_runtime.download(say, t)),
            )
            for key, step in steps:
                if state[key]:
                    continue
                self.tick.emit(key, None, tr("Starting…"))
                try:
                    step(tick_for(key))
                except Exception as e:
                    raise RuntimeError(f"{key}: {e}") from e
                self.tick.emit(key, 1.0, tr("✔ done"))
            return True

        def done(_):
            self._set_busy(False)
            self.check()

        def failed(msg):
            self._set_busy(False)
            key, _, text = msg.partition(": ")
            if key in self.rows:
                self.rows[key].failed(text)
            self.state.setText(tr('<span style="color:#ef6b6b">✘ {msg}</span><br>Press the button again to retry.').format(msg=msg))
            self.changed.emit()
        self._set_busy(True)
        self.state.setText("")
        run_bg(work, done, failed, owner=self)

    def _set_busy(self, busy: bool):
        self.busy = busy
        self.button.setEnabled(not busy)
        self.changed.emit()


class NewLocalServer(QDialog):
    """+ → New server on this PC: a name, and the shared downloads if they are not there yet."""

    def __init__(self, parent, cfg: Config, taken: set[str]):
        super().__init__(parent)
        self.cfg = cfg
        self.taken = taken
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setModal(True)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        panel = QFrame(objectName="panel")
        outer.addWidget(panel)
        v = QVBoxLayout(panel)
        v.setContentsMargins(28, 20, 20, 22)
        v.setSpacing(10)
        top = QHBoxLayout()
        top.addWidget(QLabel(tr("New server on this PC"), objectName="paneltitle"))
        top.addStretch()
        close = QToolButton(objectName="close")
        close.setIcon(svg_icon("close", INK))
        close.setIconSize(QSize(20, 20))
        close.setFixedSize(32, 32)
        close.clicked.connect(self.reject)
        top.addWidget(close)
        v.addLayout(top)
        self.first = not any(s.local_key == "main" for s in cfg.servers())
        info = QLabel(tr("A Grasscutter server that runs on this PC. One of them runs at a time; "
                      "starting another stops the running one first."), objectName="muted")
        info.setWordWrap(True)
        v.addWidget(info)
        v.addWidget(QLabel(tr("Name"), objectName="section"))
        self.name = QLineEdit(self._free_name())
        self.name.textChanged.connect(lambda _t: self._update())
        v.addWidget(self.name)
        v.addWidget(QLabel(tr("Its own"), objectName="section"))
        self.own = QLabel("", objectName="muted")
        self.own.setWordWrap(True)
        self.own.setTextFormat(Qt.RichText)
        self.own.setTextInteractionFlags(Qt.TextSelectableByMouse)
        v.addWidget(self.own)
        v.addWidget(QLabel(tr("Shared by all servers on this PC (downloaded once)"), objectName="section"))
        self.downloads = LocalDownloads(cfg, self)
        self.downloads.changed.connect(self._update)
        v.addWidget(self.downloads)
        v.addStretch()
        nav = QHBoxLayout()
        nav.addStretch()
        self.why = QLabel("", objectName="warn")
        nav.addWidget(self.why)
        cancel = QPushButton(tr("Cancel"))
        cancel.clicked.connect(self.reject)
        nav.addWidget(cancel)
        self.ok = QPushButton(tr("Create"), objectName="primary")
        self.ok.clicked.connect(self.accept)
        nav.addWidget(self.ok)
        v.addLayout(nav)
        self.downloads.check()
        self._update()

    def _free_name(self) -> str:
        name, n = tr(LOCAL_NAME), 2
        while name in self.taken:
            name, n = f"{tr(LOCAL_NAME)} {n}", n + 1
        return name

    def value(self) -> str:
        return self.name.text().strip()

    def _own_text(self) -> str:
        if self.first:
            key = "main"
            folder = self.downloads.folder()
        else:
            key = local_server._slug(self.value() or "server")
            folder = local_server.INSTANCES / key
        home = str(Path.home())
        where = str(folder).replace(home, "~", 1) if str(folder).startswith(home) else str(folder)
        settings = (tr("<b>config.json</b> — the server's settings") if self.first else
                    tr("<b>config.json</b> — its own settings, copied from the first server on this PC"))
        return (tr('<b>Accounts, characters and world</b> — in its own database <code>{database_name}</code> in MongoDB<br>{settings}<br><b>Folder</b> — <code>{where}</code> (logs, settings').format(database_name=local_server.database_name(key), settings=settings, where=where)
                + (tr(", and the shared files below)") if self.first else tr("; about 100 KB)")))

    def _update(self):
        self.own.setText(self._own_text())
        why = ""
        if not self.value():
            why = tr("Enter a name")
        elif self.value() in self.taken:
            why = tr("A server with this name exists")
        elif self.downloads.busy:
            why = tr("Wait for the downloads to finish")
        elif not self.downloads.ready:
            why = tr("Download the shared files first")
        self.why.setText(why)
        self.ok.setEnabled(not why)

    def reject(self):
        if not self.downloads.busy:
            super().reject()

    def showEvent(self, e):  # noqa: N802
        p = self.parentWidget()
        if p:
            self.resize(640, self.sizeHint().height())
            self.move(p.geometry().center() - self.rect().center())
        super().showEvent(e)
TITLES = {WELCOME: N_("Welcome"), GAME: N_("Game folder"), CHOICE: N_("Server"), REMOTE: N_("Server address"),
          LOCAL: N_("Server on this PC"), ANDROID: N_("Android data"), PATCH: N_("Client patch"), MODS: N_("Mods"),
          DONE: N_("Done")}


class SetupWizard(QDialog):

    def __init__(self, parent, cfg: Config, first_start: bool = False):
        super().__init__(parent)
        self.cfg = cfg
        self.first_start = first_start  # its own window before the main window exists
        self.accent = accent_colors(cfg.get("accent"))[0]
        self.setWindowTitle(APP_NAME)
        self.setWindowFlags((Qt.Window if first_start else Qt.Dialog) | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setModal(True)
        self.resize(900, 600)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        panel = QFrame(objectName="panel")
        outer.addWidget(panel)
        h = QHBoxLayout(panel)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)

        steps = QFrame(objectName="steps")
        steps.setAttribute(Qt.WA_StyledBackground, True)
        steps.setFixedWidth(240)
        self.steps_box = QVBoxLayout(steps)
        self.steps_box.setContentsMargins(22, 24, 18, 22)
        self.steps_box.setSpacing(4)
        brand = QHBoxLayout()
        if paths.ICON.is_file():
            logo = QLabel()
            logo.setPixmap(QPixmap(str(paths.ICON)).scaled(34, 34, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            brand.addWidget(logo)
        brand.addWidget(QLabel(tr('{APP_NAME}\nsetup').format(APP_NAME=APP_NAME), objectName="brand"))
        brand.addStretch()
        self.steps_box.addLayout(brand)
        self.steps_box.addSpacing(18)
        self.step_rows: list[tuple[QLabel, QLabel]] = []
        for _ in range(8):
            row = QHBoxLayout()
            row.setSpacing(12)
            dot = QLabel()
            dot.setFixedSize(26, 26)
            dot.setAlignment(Qt.AlignCenter)
            text = QLabel()
            row.addWidget(dot)
            row.addWidget(text, 1)
            self.steps_box.addLayout(row)
            self.step_rows.append((dot, text))
        self.steps_box.addStretch()
        h.addWidget(steps)

        right = QVBoxLayout()
        right.setContentsMargins(30, 20, 20, 22)
        top = QHBoxLayout()
        self.title = QLabel("", objectName="paneltitle")
        top.addWidget(self.title)
        top.addStretch()
        close = QToolButton(objectName="close")
        close.setIcon(svg_icon("close", INK))
        close.setIconSize(QSize(20, 20))
        close.setFixedSize(32, 32)
        close.clicked.connect(self.reject)
        self.close_btn = close
        top.addWidget(close)
        right.addLayout(top)
        right.addSpacing(6)

        self.stack = QStackedWidget()
        for build in (self._page_welcome, self._page_game, self._page_choice, self._page_remote,
                      self._page_local, self._page_android, self._page_patch, self._page_mods,
                      self._page_done):
            self.stack.addWidget(build())
        right.addWidget(self.stack, 1)

        nav = QHBoxLayout()
        self.back_btn = QPushButton(tr("Back"))
        self.back_btn.clicked.connect(self._back)
        nav.addWidget(self.back_btn)
        nav.addStretch()
        self.why = QLabel("", objectName="warn")
        nav.addWidget(self.why)
        nav.addSpacing(10)
        self.next_btn = QPushButton(tr("Next"), objectName="primary")
        self.next_btn.setDefault(True)
        self.next_btn.clicked.connect(self._next)
        nav.addWidget(self.next_btn)
        right.addLayout(nav)
        h.addLayout(right, 1)

        self._history: list[int] = []
        self._go(WELCOME)

    # -- helpers ---------------------------------------------------------------------------
    @staticmethod
    def _page() -> tuple[QWidget, QVBoxLayout]:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(10)
        return w, v

    @staticmethod
    def _text(v: QVBoxLayout, text: str, name: str = "") -> QLabel:
        lbl = QLabel(text, objectName=name) if name else QLabel(text)
        lbl.setWordWrap(True)
        lbl.setTextFormat(Qt.RichText)
        lbl.setOpenExternalLinks(True)
        v.addWidget(lbl)
        return lbl

    @staticmethod
    def _choice(text: str) -> QRadioButton:
        b = QRadioButton(text, objectName="choice")
        b.setCursor(Qt.PointingHandCursor)
        return b

    def _flow(self) -> list[int]:
        middle = [LOCAL, ANDROID] if self.use_local.isChecked() else [REMOTE]
        return [WELCOME, GAME, CHOICE, *middle, PATCH, MODS, DONE]

    def _paint_steps(self, current: int):
        flow = self._flow()
        if not (self.use_local.isChecked() or self.use_remote.isChecked()):
            flow = [WELCOME, GAME, CHOICE, REMOTE, PATCH, MODS, DONE]  # until a server kind is picked
        pos = flow.index(current) if current in flow else 0
        for i, (dot, text) in enumerate(self.step_rows):
            if i >= len(flow):
                dot.hide()
                text.hide()
                continue
            dot.show()
            text.show()
            text.setText(tr(TITLES[flow[i]]))
            if i < pos:
                dot.setText("✓")
                dot.setStyleSheet("background:#3fb37a; color:#0d2a1b; border-radius:13px; font-weight:800;")
                text.setStyleSheet("color:#cfe8d8;")
            elif i == pos:
                dot.setText(str(i + 1))
                dot.setStyleSheet(f"border:2px solid {self.accent}; color:{self.accent}; border-radius:13px;"
                                  "font-weight:800;")
                text.setStyleSheet("color:#ffffff; font-weight:800;")
            else:
                dot.setText(str(i + 1))
                dot.setStyleSheet("border:2px solid #4a5080; color:#8a8fa8; border-radius:13px; font-weight:700;")
                text.setStyleSheet("")

    def _go(self, index: int):
        self.stack.setCurrentIndex(index)
        self.title.setText(tr(TITLES[index]))
        self._paint_steps(index)
        self.back_btn.setVisible(bool(self._history))
        self.next_btn.setText(tr("Finish") if index == DONE else tr("Next"))
        enter = {GAME: self._enter_game, LOCAL: self._enter_local, ANDROID: self._android_changed,
                 DONE: self._enter_done}.get(index)
        if enter:
            enter()
        self._update_next()

    @property
    def _busy(self) -> bool:
        return self.downloads.busy or self.xxmi_row.busy

    def _back(self):
        if self._history and not self._busy:
            self._go(self._history.pop())

    def _next(self):
        i = self.stack.currentIndex()
        if i == DONE:
            self._finish()
            return
        if self._blocker():
            return
        if i == GAME:
            # A protected folder (Windows, e.g. Program Files): warn, offer to copy the game.
            checked = check_game_folder(self, self._game_dir())
            if checked is None:
                return
            if checked != self._game_dir():
                self.game_dir.setText(str(checked))
        flow = self._flow()
        self._history.append(i)
        self._go(flow[flow.index(i) + 1])

    def _blocker(self) -> str:
        """Why Next is off on the current page ("" = it is on)."""
        i = self.stack.currentIndex()
        if self._busy:
            return tr("Wait for the downloads to finish")
        if i == GAME:
            gd = self._game_dir()
            if not patch.find_game_exe(gd):
                return tr("Pick the game folder first")
            ver = patch.game_version(gd)
            if ver and ver not in GAME_VERSIONS:
                return tr('This is version {ver}; the server needs {GAME_VERSION}').format(ver=ver, GAME_VERSION=GAME_VERSION)
        elif i == CHOICE:
            if not (self.use_local.isChecked() or self.use_remote.isChecked()):
                return tr("Choose one of the two")
        elif i == REMOTE:
            if not self.srv_host.text().strip():
                return tr("Enter the server's address")
        elif i == LOCAL:
            if not self.downloads.ready:
                return tr("Next turns on when all four are there")
        elif i == ANDROID:
            if self.android_folder.isChecked():
                folder = self._android_dir()
                if not folder:
                    return tr("Choose the folder")
                if not folder.is_dir():
                    return tr("That folder does not exist")
                result = self._android_result
                if result is None or result.folder != folder:
                    return tr("Checking…")
                if not result.is_mirror:
                    return tr("Choose a folder with the Android game data")
        elif i == PATCH:
            if self.patch_file_btn.isChecked():
                f = Path(self.patch_file.text().strip()).expanduser()
                if not self.patch_file.text().strip() or not f.is_file():
                    return tr("Choose your ext.dll")
        return ""

    def _update_next(self):
        if not hasattr(self, "next_btn"):
            return  # still building the pages
        why = self._blocker()
        self.next_btn.setEnabled(not why)
        self.why.setText(why)
        self.back_btn.setEnabled(not self._busy)
        self.close_btn.setEnabled(not self._busy)

    # -- pages -----------------------------------------------------------------------------
    def _page_welcome(self) -> QWidget:
        w, v = self._page()
        self._text(v, tr('<b>Welcome to {APP_NAME}!</b>').format(APP_NAME=APP_NAME))
        self._text(v, tr("This assistant sets up everything in a few steps:<br><br>"
                      "1. find your game folder<br>"
                      "2. choose a server: one you already have, or one on this PC<br>"
                      "3. if you also play on Android: the folder with the phone game data<br>"
                      "4. get the client patch<br><br>"
                      "Everything is saved, and you can change it later under ⚙ Settings or run "
                      "this assistant again from Settings → General."))
        v.addStretch()
        return w

    def _page_game(self) -> QWidget:
        w, v = self._page()
        self._text(v, tr('Where is the game? The launcher searches the usual places; pick the right one or choose the folder yourself. It is the folder that contains <b>GenshinImpact.exe</b>, version <b>{GAME_VERSION}</b>.').format(GAME_VERSION=GAME_VERSION))
        self.game_list = QListWidget(objectName="serverlist")
        self.game_list.setIconSize(QSize(28, 28))
        self.game_list.currentItemChanged.connect(
            lambda item, _old: item and self.game_dir.setText(item.data(Qt.UserRole)))
        v.addWidget(self.game_list, 1)
        row = QHBoxLayout()
        self.game_dir = QLineEdit()
        self.game_dir.setPlaceholderText(tr("Game folder"))
        self.game_dir.textChanged.connect(self._game_changed)
        row.addWidget(self.game_dir, 1)
        browse = QPushButton(tr("Browse"))
        browse.clicked.connect(self._browse_game)
        row.addWidget(browse)
        self.search_btn = QPushButton(tr("Search again"))
        self.search_btn.clicked.connect(self._search_game)
        row.addWidget(self.search_btn)
        v.addLayout(row)
        self.game_state = self._text(v, "", "muted")
        return w

    def _page_choice(self) -> QWidget:
        w, v = self._page()
        self._text(v, tr("Which server do you want to play on?"))
        self.use_remote = self._choice(tr("I have a server: enter its address\n"
                                       "For a server on another computer in your network or online, "
                                       "e.g. a home server."))
        self.use_local = self._choice(tr("Set up a server on this PC\n"
                                      "The launcher downloads and runs it for you. For playing without "
                                      "a second computer; needs about 4 GB of disk space."))
        group = QButtonGroup(w)
        group.setExclusive(True)
        for b in (self.use_remote, self.use_local):
            group.addButton(b)
            v.addWidget(b)
            b.toggled.connect(lambda _on: (self._paint_steps(self.stack.currentIndex()), self._update_next()))
        v.addStretch()
        return w

    def _page_remote(self) -> QWidget:
        w, v = self._page()
        self._text(v, tr("Enter your server's address. Grasscutter's port is <b>8088</b> unless you "
                      "changed it."))
        grid = QVBoxLayout()
        self.srv_name = QLineEdit(tr("My server"))
        self.srv_host = QLineEdit()
        self.srv_host.setPlaceholderText(tr("e.g. 192.168.1.30 or https://gc.example.org"))
        self.srv_host.textChanged.connect(lambda _t: self._update_next())
        self.srv_port = QSpinBox()
        self.srv_port.setRange(1, 65535)
        self.srv_port.setValue(8088)
        self.srv_https = QCheckBox(tr("Use HTTPS"))
        link_address_fields(self.srv_host, self.srv_port, self.srv_https)
        for label, widget in ((tr("Name"), self.srv_name), (tr("Address"), self.srv_host),
                              (tr("Port"), self.srv_port)):
            grid.addWidget(QLabel(label, objectName="section"))
            grid.addWidget(widget)
        grid.addWidget(self.srv_https)
        v.addLayout(grid)
        test = QPushButton(tr("Test connection"))
        test.clicked.connect(self._test_remote)
        v.addWidget(test, alignment=Qt.AlignLeft)
        self.remote_state = self._text(v, "", "muted")
        v.addStretch()
        return w

    def _page_local(self) -> QWidget:
        w, v = self._page()
        self._text(v, tr("Everything is downloaded into the launcher's own folder; nothing is "
                      "installed system-wide. This takes a few minutes, and only once: further "
                      "servers on this PC share these files."), "muted")
        self.downloads = LocalDownloads(self.cfg, w)
        self.downloads.changed.connect(self._update_next)
        v.addWidget(self.downloads)
        v.addStretch()
        return w

    def _page_android(self) -> QWidget:
        w, v = self._page()
        self._text(v, tr("Do you also play on Android with the "
                      '<a href="https://github.com/propanisen/Grasscutter-Android">Grasscutter-Android</a> '
                      "app? Phones download the game data (about 78 GB) after the first login. With a "
                      "folder that holds these files, they come from this PC instead of the official "
                      "server."))
        self.android_none = self._choice(tr("No Android\nPhones download from the official server, or you "
                                         "only play on this PC."))
        self.android_folder = self._choice(tr("Use a folder with the Android game data\nThe local server "
                                           "shares it with phones in your network."))
        group = QButtonGroup(w)
        for b in (self.android_none, self.android_folder):
            group.addButton(b)
            v.addWidget(b)
            b.toggled.connect(lambda _on: self._android_changed())
        row = QHBoxLayout()
        self.android_dir = QLineEdit(self.cfg.get("android_mirror"))
        self.android_dir.setPlaceholderText(tr("Folder with the Android game data, e.g. /mnt/data/gc-mirror"))
        self.android_dir.textChanged.connect(lambda _t: self._android_changed())
        row.addWidget(self.android_dir, 1)
        browse = QPushButton(tr("Browse"))
        browse.clicked.connect(self._browse_android)
        row.addWidget(browse)
        v.addLayout(row)
        self.android_state = self._text(v, "", "muted")
        self._android_result = None
        self._android_timer = QTimer(self, singleShot=True, interval=400)
        self._android_timer.timeout.connect(self._check_android)
        self._text(v, tr('How to fill the folder: <a href="{ANDROID_MIRROR_GUIDE}">mirror guide</a>. Phones must reach this PC: open TCP 8088 and UDP 22101 in the firewall.').format(ANDROID_MIRROR_GUIDE=ANDROID_MIRROR_GUIDE), "muted")
        (self.android_folder if self.cfg.get("android_mirror") else self.android_none).setChecked(True)
        v.addStretch()
        return w

    def _page_patch(self) -> QWidget:
        w, v = self._page()
        self._text(v, tr("The game needs a small patch (<b>ext.dll</b>) to connect to your server. "
                      "The launcher puts it in only while the game runs."))
        self.patch_release = self._choice(tr("Download the verified release (recommended)\nFrom the "
                                          "hk4e-patch-universal releases, checked against its SHA-256 "
                                          "before every start."))
        self.patch_file_btn = self._choice(tr("Use my own ext.dll\nYour own build is used as it is; it is "
                                           "not verified."))
        group = QButtonGroup(w)
        for b in (self.patch_release, self.patch_file_btn):
            group.addButton(b)
            v.addWidget(b)
        row = QHBoxLayout()
        self.patch_file = QLineEdit()
        self.patch_file.setPlaceholderText(tr("Path to ext.dll"))
        self.patch_file.textChanged.connect(lambda _t: self._update_next())
        row.addWidget(self.patch_file, 1)
        browse = QPushButton(tr("Browse"))
        browse.clicked.connect(self._browse_patch)
        row.addWidget(browse)
        v.addLayout(row)
        self.patch_release.toggled.connect(self._patch_mode)
        self.patch_release.setChecked(True)
        self._patch_mode()
        v.addStretch()
        return w

    def _page_mods(self) -> QWidget:
        w, v = self._page()
        self._text(v, tr("Do you want to use mods, for example from "
                         '<a href="https://gamebanana.com/games/8552">GameBanana</a>? The launcher can '
                         "browse, install and switch them. You can change this any time under "
                         "<b>Settings → Game</b>."))
        self.mods_no = self._choice(tr("No mods\nThe launcher shows nothing about mods."))
        self.mods_yes = self._choice(tr("Use mods\nAdds a Mods button on the left. Needs a 3DMigoto "
                                        "mod loader such as XXMI, which the launcher can download."))
        group = QButtonGroup(w)
        for b in (self.mods_no, self.mods_yes):
            group.addButton(b)
            v.addWidget(b)
        row = QHBoxLayout()
        self.mods_loader = QLineEdit(self.cfg.get("mods_loader_dir"))
        self.mods_loader.setPlaceholderText(tr("Mod loader folder (optional, can be set later)"))
        row.addWidget(self.mods_loader, 1)
        browse = QPushButton(tr("Browse"))
        browse.clicked.connect(self._browse_mods_loader)
        self.mods_browse = browse
        row.addWidget(browse)
        v.addLayout(row)
        self._text(v, tr("Download XXMI here, or choose where XXMI or GIMI is installed. The launcher "
                         "finds its <b>Mods</b> folder and makes it if it is missing. "
                         '<a href="https://github.com/SpectrumQT/XXMI-Launcher">XXMI on GitHub</a>'), "muted")
        from .mods_ui import XxmiRow
        self.xxmi_row = XxmiRow(self.cfg, lambda: self.mods_loader.text().strip())
        self.xxmi_row.folder_ready.connect(self.mods_loader.setText)
        self.xxmi_row.folder_ready.connect(lambda _f: self.mods_yes.setChecked(True))
        self.xxmi_row.busy_changed.connect(self._xxmi_busy)
        self.mods_loader.textChanged.connect(lambda _t: self.xxmi_row.refresh())
        v.addWidget(self.xxmi_row)
        self.mods_yes.toggled.connect(self.mods_loader.setEnabled)
        (self.mods_yes if self.cfg.get("mods_enabled") == "1" else self.mods_no).setChecked(True)
        self.mods_yes.toggled.connect(self.xxmi_row.setEnabled)
        self.mods_loader.setEnabled(self.mods_yes.isChecked())
        self.xxmi_row.setEnabled(self.mods_yes.isChecked())
        v.addStretch()
        return w

    def _xxmi_busy(self, busy: bool):
        # Back, Next and closing are off too (_busy); Cancel in the row is the way out.
        for w in (self.mods_no, self.mods_yes, self.mods_browse):
            w.setEnabled(not busy)
        self.mods_loader.setEnabled(not busy and self.mods_yes.isChecked())
        self._update_next()

    def _browse_mods_loader(self):
        p = QFileDialog.getExistingDirectory(self, tr("Select folder"), self.mods_loader.text())
        if p:
            self.mods_loader.setText(p)
            self.mods_yes.setChecked(True)

    def _page_done(self) -> QWidget:
        w, v = self._page()
        self._text(v, tr("<b>All set.</b> Press Finish to save. Then press <b>Start Game</b>."))
        self.summary = self._text(v, "", "")
        self._text(v, tr("No account yet? In the game's login window press <b>Register now</b>, or "
                      "use the account button on the right side of the launcher."), "muted")
        self._text(v, tr("The first login on a new server takes longer: the server prepares the world "
                      "once. Later logins are quicker."), "muted")
        v.addStretch()
        return w

    # -- game ------------------------------------------------------------------------------
    def _game_dir(self) -> Path | None:
        text = self.game_dir.text().strip()
        return Path(text).expanduser() if text else None

    def _game_changed(self):
        self.game_state.setText(game_state_text(self._game_dir()))
        self._update_next()

    def _browse_game(self):
        d = QFileDialog.getExistingDirectory(self, tr("Game folder"), self.game_dir.text())
        if d:
            self.game_dir.setText(d)

    def _enter_game(self):
        if not self.game_dir.text() and self.cfg.game_dir:
            self.game_dir.setText(str(self.cfg.game_dir))
        if self.game_list.count() == 0:
            self._search_game()

    def _search_game(self):
        self.search_btn.setEnabled(False)
        self.game_list.clear()
        self.game_state.setText(tr("Searching for the game…"))

        def show(dirs: list[Path]):
            self.search_btn.setEnabled(True)
            for d in dirs:
                ver = patch.game_version(d)
                ok = not ver or ver in GAME_VERSIONS
                label = ver or tr("unknown version")
                item = QListWidgetItem(f"{d}    —    {label}" + ("" if ok else tr(' (needs {GAME_VERSION})').format(GAME_VERSION=GAME_VERSION)))
                item.setSizeHint(QSize(0, 38))
                item.setData(Qt.UserRole, str(d))
                icon = exe_icon.cached_icon(patch.find_game_exe(d)) if ok else None
                if icon:
                    item.setIcon(QIcon(str(icon)))
                if not ok:
                    item.setForeground(QColor("#ef8a8a"))
                self.game_list.addItem(item)
            if dirs and not self.game_dir.text():
                rank = {v: n for n, v in enumerate(GAME_VERSIONS)}
                found = [(rank[v], i) for i, d in enumerate(dirs) if (v := patch.game_version(d)) in rank]
                best = min(found)[1] if found else None
                if best is not None:
                    self.game_list.setCurrentRow(best)
            self._game_changed()
            if not dirs:
                self.game_state.setText(tr("Not found automatically. Choose the folder with Browse."))
        run_bg(patch.search_game_dirs, show, owner=self)

    # -- server ----------------------------------------------------------------------------
    def _remote(self) -> Server:
        host, port, secure = address_value(self.srv_host, self.srv_port, self.srv_https)
        return Server(self.srv_name.text().strip() or tr("My server"), host, port, "", secure)

    def _test_remote(self):
        if not self.srv_host.text().strip():
            self.remote_state.setText(tr('<span style="color:#ef6b6b">Enter the address first.</span>'))
            return
        srv = self._remote()
        self.remote_state.setText(tr("Testing…"))

        def show(st):
            if st.online:
                self.remote_state.setText(f'<span style="color:#7ee2a0">✔ {st.describe()}</span>')
            else:
                self.remote_state.setText(
                    tr('<span style="color:#ef6b6b">✘ {describe}</span><br>You can still go on; Start Game turns on once the server answers.').format(describe=st.describe()))
        run_bg(lambda: server.probe(srv), show, owner=self)

    def _enter_local(self):
        self.downloads.check()

    # -- android -----------------------------------------------------------------------------
    def _android_dir(self) -> Path | None:
        text = self.android_dir.text().strip()
        return Path(text).expanduser() if text else None

    def _browse_android(self):
        d = QFileDialog.getExistingDirectory(self, tr("Android game data"), self.android_dir.text())
        if d:
            self.android_dir.setText(d)
            self.android_folder.setChecked(True)

    def _check_android(self):
        folder = self._android_dir()
        if not (self.android_folder.isChecked() and folder and folder.is_dir()):
            return

        def show(result):
            self._android_result = result
            if self._android_dir() == folder:
                self._android_changed()
        run_bg(lambda: android_mirror.check(folder), show, owner=self)

    def _android_changed(self):
        use = self.android_folder.isChecked()
        self.android_dir.setEnabled(use)
        folder = self._android_dir()
        if not use:
            self.android_state.setText("")
        elif folder and folder.is_dir():
            if self._android_result is None or self._android_result.folder != folder:
                self.android_state.setText(tr("Checking…"))
                self._android_timer.start()
            else:
                self.android_state.setText(android_mirror_text(self._android_result))
        elif folder:
            self.android_state.setText(tr('<span style="color:#ef6b6b">✘ this folder does not exist</span>'))
        else:
            self.android_state.setText("")
        self._update_next()

    # -- patch -----------------------------------------------------------------------------
    def _patch_mode(self):
        self.patch_file.setEnabled(self.patch_file_btn.isChecked())
        self._update_next()

    def _browse_patch(self):
        f = QFileDialog.getOpenFileName(self, tr("ext.dll"), self.patch_file.text(), "DLL (*.dll)")[0]
        if f:
            self.patch_file.setText(f)
            self.patch_file_btn.setChecked(True)

    # -- finish ----------------------------------------------------------------------------
    def _enter_done(self):
        lines = [tr('Game: {game_dir}').format(game_dir=self._game_dir())]
        if self.use_local.isChecked():
            lines.append(tr('Server: {LOCAL_NAME} (127.0.0.1:{DISPATCH_PORT}), ').format(LOCAL_NAME=tr(LOCAL_NAME), DISPATCH_PORT=local_server.DISPATCH_PORT)
                         + tr("start it with ☰ → Start local server"))
            lines.append(tr("Android data: ") + (str(self._android_dir()) if self.android_folder.isChecked()
                                             else tr("not shared")))
        else:
            srv = self._remote()
            lines.append(tr('Server: {name} ({address})').format(name=srv.name, address=srv.address))
        lines.append(tr("Patch: ") + (tr("verified release") if self.patch_release.isChecked()
                                  else self.patch_file.text().strip()))
        lines.append(tr("Mods: ") + ((self.mods_loader.text().strip() or tr("on, loader folder not set yet"))
                                     if self.mods_yes.isChecked() else tr("off")))
        self.summary.setText("<br>".join(lines))

    def _finish(self):
        c = self.cfg
        c.set("game_dir", str(self._game_dir() or ""))
        if self.use_local.isChecked():
            existing = next((s for s in c.servers() if s.local_key == "main"), None)
            srv = existing or Server(tr(LOCAL_NAME), "127.0.0.1", local_server.DISPATCH_PORT)
            c.set("android_mirror", str(self._android_dir() or "") if self.android_folder.isChecked() else "")
        else:
            srv = self._remote()
        c.save_server(srv)
        c.set("active_server", srv.name)
        c.set("patch_source", "release" if self.patch_release.isChecked() else "file")
        if self.patch_file_btn.isChecked():
            c.set("patch_file", self.patch_file.text().strip())
        c.set("mods_enabled", "1" if self.mods_yes.isChecked() else "0")
        if self.mods_yes.isChecked():
            c.set("mods_loader_dir", self.mods_loader.text().strip())
        c.set("setup_done", "1")
        c.save()
        self.accept()

    def reject(self):
        if self._busy:
            return  # a download is running; closing now would leave half a folder
        if self.first_start and not ask(self, APP_NAME, tr("Quit the setup? GCLauncher closes, and the setup "
                                                           "starts again the next time you open it.")):
            return
        super().reject()

    def mousePressEvent(self, e):  # noqa: N802
        # Frameless: dragging an empty spot moves the window.
        if e.button() == Qt.LeftButton and self.windowHandle():
            self.windowHandle().startSystemMove()
        super().mousePressEvent(e)

    def showEvent(self, e):  # noqa: N802
        p = self.parentWidget()
        if p:
            geo = p.geometry()
            self.resize(min(900, geo.width() - 60), min(600, geo.height() - 60))
            self.move(geo.center() - self.rect().center())
        elif self.screen():
            self.move(self.screen().availableGeometry().center() - self.rect().center())
        super().showEvent(e)
