"""First-run setup assistant: game folder, server (own address or one on this PC), patch.

Shown on the first start and from Settings -> General. It writes everything into the config only
when the user presses Finish; Cancel leaves the config as it was.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QPushButton, QRadioButton, QSpinBox, QStackedWidget,
    QToolButton, QVBoxLayout, QWidget,
)

from . import APP_NAME, java_runtime, local_server, mongodb, patch, server
from .config import Config, Server
from .ui import INK, game_state_text, run_bg, svg_icon

LOCAL_NAME = "This PC"


class SetupWizard(QDialog):
    PAGES = ("Welcome", "Game", "Server", "Server address", "Server on this PC", "Patch", "Done")
    progress = Signal(str)

    def __init__(self, parent, cfg: Config):
        super().__init__(parent)
        self.cfg = cfg
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setModal(True)
        self.resize(820, 560)
        self._busy = False

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        panel = QFrame(objectName="panel")
        outer.addWidget(panel)
        v = QVBoxLayout(panel)
        v.setContentsMargins(32, 20, 20, 22)

        top = QHBoxLayout()
        self.title = QLabel("", objectName="paneltitle")
        top.addWidget(self.title)
        top.addStretch()
        self.step = QLabel("", objectName="muted")
        top.addWidget(self.step)
        close = QToolButton(objectName="close")
        close.setIcon(svg_icon("close", INK))
        close.setIconSize(QSize(20, 20))
        close.setFixedSize(32, 32)
        close.clicked.connect(self.reject)
        top.addWidget(close)
        v.addLayout(top)
        v.addSpacing(6)

        self.stack = QStackedWidget()
        for build in (self._page_welcome, self._page_game, self._page_server, self._page_remote,
                      self._page_local, self._page_patch, self._page_done):
            self.stack.addWidget(build())
        v.addWidget(self.stack, 1)

        nav = QHBoxLayout()
        self.back_btn = QPushButton("Back")
        self.back_btn.clicked.connect(self._back)
        nav.addWidget(self.back_btn)
        nav.addStretch()
        self.next_btn = QPushButton("Next", objectName="primary")
        self.next_btn.setDefault(True)
        self.next_btn.clicked.connect(self._next)
        nav.addWidget(self.next_btn)
        v.addLayout(nav)

        self.progress.connect(lambda m: self.local_state.setText(m))
        self._history: list[int] = []
        self._go(0)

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

    def _go(self, index: int):
        self.stack.setCurrentIndex(index)
        self.title.setText(self.PAGES[index])
        flow = self._flow()
        pos = flow.index(index) + 1 if index in flow else 0
        self.step.setText(f"Step {pos} of {len(flow)}   " if pos else "")
        self.back_btn.setVisible(bool(self._history))
        self.next_btn.setText("Finish" if index == 6 else "Next")
        enter = {1: self._enter_game, 4: self._enter_local, 6: self._enter_done}.get(index)
        if enter:
            enter()
        self._update_next()

    def _flow(self) -> list[int]:
        return [0, 1, 2, 4 if self.use_local.isChecked() else 3, 5, 6]

    def _back(self):
        if self._history and not self._busy:
            self._go(self._history.pop())

    def _next(self):
        i = self.stack.currentIndex()
        if i == 6:
            self._finish()
            return
        if i == 3 and not self._remote_ok():
            return
        flow = self._flow()
        self._history.append(i)
        self._go(flow[flow.index(i) + 1])

    def _update_next(self):
        i = self.stack.currentIndex()
        ok = not self._busy
        if i == 1:
            ok = ok and patch.find_game_exe(self._game_dir()) is not None
        self.next_btn.setEnabled(ok)

    # -- pages -----------------------------------------------------------------------------
    def _page_welcome(self) -> QWidget:
        w, v = self._page()
        self._text(v, f"<b>Welcome to {APP_NAME}!</b>")
        self._text(v, "This assistant sets up everything in a few steps:<br><br>"
                      "1. find your game folder<br>"
                      "2. choose a server: one you already have, or one on this PC<br>"
                      "3. get the client patch<br><br>"
                      "Everything is saved, and you can change it later under ⚙ Settings or run "
                      "this assistant again from Settings → General.")
        v.addStretch()
        return w

    def _page_game(self) -> QWidget:
        w, v = self._page()
        self._text(v, "Where is the game? The launcher searches the usual places; pick the right "
                      "one or choose the folder yourself. It is the folder that contains "
                      "<b>GenshinImpact.exe</b>.")
        self.game_list = QListWidget(objectName="serverlist")
        self.game_list.currentItemChanged.connect(
            lambda item, _old: item and self.game_dir.setText(item.data(Qt.UserRole)))
        v.addWidget(self.game_list, 1)
        row = QHBoxLayout()
        self.game_dir = QLineEdit()
        self.game_dir.setPlaceholderText("Game folder")
        self.game_dir.textChanged.connect(self._game_changed)
        row.addWidget(self.game_dir, 1)
        browse = QPushButton("Browse")
        browse.clicked.connect(self._browse_game)
        row.addWidget(browse)
        self.search_btn = QPushButton("Search again")
        self.search_btn.clicked.connect(self._search_game)
        row.addWidget(self.search_btn)
        v.addLayout(row)
        self.game_state = self._text(v, "", "muted")
        return w

    def _page_server(self) -> QWidget:
        w, v = self._page()
        self._text(v, "Which server do you want to play on?")
        self.use_remote = QRadioButton("I have a server: enter its address")
        self.use_local = QRadioButton("Set up a server on this PC: the launcher downloads and "
                                      "runs it for you")
        group = QButtonGroup(w)
        for b, note in ((self.use_remote, "For a server on another computer in your network or "
                                          "online, e.g. a home server."),
                        (self.use_local, "For playing alone without a second computer. Needs "
                                         "about 4 GB of disk space.")):
            group.addButton(b)
            v.addWidget(b)
            self._text(v, note, "muted").setContentsMargins(26, 0, 0, 8)
        self.use_remote.setChecked(True)
        v.addStretch()
        return w

    def _page_remote(self) -> QWidget:
        w, v = self._page()
        self._text(v, "Enter your server's address. Grasscutter's port is <b>8088</b> unless you "
                      "changed it.")
        grid = QVBoxLayout()
        self.srv_name = QLineEdit("My server")
        self.srv_host = QLineEdit()
        self.srv_host.setPlaceholderText("IP or host name, e.g. 192.168.1.30")
        self.srv_port = QSpinBox()
        self.srv_port.setRange(1, 65535)
        self.srv_port.setValue(8088)
        for label, widget in (("Name", self.srv_name), ("Address", self.srv_host),
                              ("Port", self.srv_port)):
            grid.addWidget(QLabel(label, objectName="section"))
            grid.addWidget(widget)
        v.addLayout(grid)
        test = QPushButton("Test connection")
        test.clicked.connect(self._test_remote)
        v.addWidget(test, alignment=Qt.AlignLeft)
        self.remote_state = self._text(v, "", "muted")
        v.addStretch()
        return w

    def _page_local(self) -> QWidget:
        w, v = self._page()
        self._text(v, "The launcher downloads the server, its resource pack, MongoDB and, if "
                      "needed, Java into its own folder. Nothing is installed system-wide. This "
                      "takes a few minutes.")
        self.local_checks = self._text(v, "", "")
        self.local_dl = QPushButton("Download everything", objectName="primary")
        self.local_dl.clicked.connect(self._download_local)
        v.addWidget(self.local_dl, alignment=Qt.AlignLeft)
        self.local_state = self._text(v, "", "muted")
        self.local_autostart = QCheckBox("Start the local server together with the launcher")
        self.local_autostart.setChecked(True)
        v.addWidget(self.local_autostart)
        v.addStretch()
        return w

    def _page_patch(self) -> QWidget:
        w, v = self._page()
        self._text(v, "The game needs a small patch (<b>ext.dll</b>) to connect to your server. "
                      "The launcher puts it in only while the game runs.")
        self.patch_release = QRadioButton("Download the verified release (recommended)")
        self.patch_file_btn = QRadioButton("Use my own ext.dll")
        group = QButtonGroup(w)
        group.addButton(self.patch_release)
        group.addButton(self.patch_file_btn)
        v.addWidget(self.patch_release)
        v.addWidget(self.patch_file_btn)
        row = QHBoxLayout()
        self.patch_file = QLineEdit()
        self.patch_file.setPlaceholderText("Path to ext.dll")
        row.addWidget(self.patch_file, 1)
        browse = QPushButton("Browse")
        browse.clicked.connect(self._browse_patch)
        row.addWidget(browse)
        v.addLayout(row)
        self.patch_state = self._text(v, "", "muted")
        self.patch_release.toggled.connect(self._patch_mode)
        self.patch_release.setChecked(True)
        self._patch_mode()
        v.addStretch()
        return w

    def _page_done(self) -> QWidget:
        w, v = self._page()
        self._text(v, "<b>All set.</b> Press Finish to save. Then press <b>Launch</b>.")
        self.summary = self._text(v, "", "")
        self._text(v, "No account yet? In the game's login window press <b>Register now</b>, or "
                      "use the account button in the launcher's side bar.", "muted")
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
        d = QFileDialog.getExistingDirectory(self, "Game folder", self.game_dir.text())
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
        self.game_state.setText("Searching for the game…")

        def show(dirs: list[Path]):
            self.search_btn.setEnabled(True)
            for d in dirs:
                ver = patch.game_version(d)
                item = QListWidgetItem(f"{d}    —    {ver or 'unknown version'}")
                item.setSizeHint(QSize(0, 34))
                item.setData(Qt.UserRole, str(d))
                self.game_list.addItem(item)
            if dirs and not self.game_dir.text():
                # Prefer a 7.2 install when several were found.
                best = next((i for i, d in enumerate(dirs) if patch.game_version(d) == "7.2.0"), 0)
                self.game_list.setCurrentRow(best)
            self._game_changed()
            if not dirs:
                self.game_state.setText("Not found automatically. Choose the folder with Browse.")
        run_bg(patch.search_game_dirs, show, owner=self)

    # -- server ----------------------------------------------------------------------------
    def _remote(self) -> Server:
        return Server(self.srv_name.text().strip() or "My server", self.srv_host.text().strip(),
                      self.srv_port.value())

    def _remote_ok(self) -> bool:
        if not self.srv_host.text().strip():
            self.remote_state.setText('<span style="color:#c0392b">Enter the address first.</span>')
            return False
        return True

    def _test_remote(self):
        if not self._remote_ok():
            return
        srv = self._remote()
        self.remote_state.setText("Testing…")

        def show(st):
            if st.online:
                self.remote_state.setText(f'<span style="color:#2e8b57">✔ {st.describe()}</span>')
            else:
                self.remote_state.setText(
                    f'<span style="color:#c0392b">✘ {st.describe()}</span><br>You can still go '
                    "on; Launch turns on once the server answers.")
        run_bg(lambda: server.probe(srv), show, owner=self)

    def _local_folder(self) -> Path:
        return Path(self.cfg.get("local_server_dir") or local_server.DEFAULT_DIR).expanduser()

    def _enter_local(self):
        self.local_checks.setText("Checking…")
        folder = self._local_folder()

        def show(issues):
            if issues:
                self.local_checks.setText("Still missing:<br>" + "<br>".join("• " + i.split(": press")[0] for i in issues))
            else:
                self.local_checks.setText('<span style="color:#2e8b57">✔ Everything is here.</span>')
            self.local_dl.setVisible(bool(issues))
        run_bg(lambda: local_server.problems(folder, self.cfg.get("java")), show, owner=self)

    def _download_local(self):
        folder = self._local_folder()
        java = self.cfg.get("java")
        say = self.progress.emit

        def work():
            if not local_server.find_jar(folder):
                local_server.download_server(folder, say)
            if not local_server.has_resources(folder):
                local_server.download_resources(folder, say)
            if not mongodb.answers() and not mongodb.mongod_path():
                mongodb.download(say)
            if (local_server.java_major(local_server.resolve_java(java)) or 0) < 21:
                java_runtime.download(say)
            return local_server.problems(folder, java)

        def done(issues):
            self._set_busy(False)
            self.local_state.setText("Done." if not issues else "")
            self._enter_local()

        def failed(msg):
            self._set_busy(False)
            self.local_state.setText(f'<span style="color:#c0392b">✘ {msg}</span>')
        self._set_busy(True)
        run_bg(work, done, failed, owner=self)

    def _set_busy(self, busy: bool):
        self._busy = busy
        self.local_dl.setEnabled(not busy)
        self.back_btn.setEnabled(not busy)
        self._update_next()

    # -- patch -----------------------------------------------------------------------------
    def _patch_mode(self):
        own = self.patch_file_btn.isChecked()
        self.patch_file.setEnabled(own)
        self.patch_state.setText("Your own build is used as it is; it is not verified." if own else
                                 "Downloaded from the hk4e-patch-universal releases and checked "
                                 "against its SHA-256 before every launch.")

    def _browse_patch(self):
        f = QFileDialog.getOpenFileName(self, "ext.dll", self.patch_file.text(), "DLL (*.dll)")[0]
        if f:
            self.patch_file.setText(f)
            self.patch_file_btn.setChecked(True)

    # -- finish ----------------------------------------------------------------------------
    def _enter_done(self):
        lines = [f"Game: {self._game_dir()}"]
        if self.use_local.isChecked():
            lines.append(f"Server: {LOCAL_NAME} (127.0.0.1:{local_server.DISPATCH_PORT}), "
                         + ("starts with the launcher" if self.local_autostart.isChecked()
                            else "start it with ☰ → Start local server"))
        else:
            srv = self._remote()
            lines.append(f"Server: {srv.name} ({srv.address})")
        lines.append("Patch: " + ("verified release" if self.patch_release.isChecked()
                                  else self.patch_file.text().strip() or "own file (not set yet)"))
        self.summary.setText("<br>".join(lines))

    def _finish(self):
        c = self.cfg
        c.set("game_dir", str(self._game_dir() or ""))
        if self.use_local.isChecked():
            existing = next((s for s in c.servers() if s.host in ("127.0.0.1", "localhost")
                             and s.port == local_server.DISPATCH_PORT), None)
            srv = existing or Server(LOCAL_NAME, "127.0.0.1", local_server.DISPATCH_PORT)
            c.set("local_server_autostart", "1" if self.local_autostart.isChecked() else "0")
        else:
            srv = self._remote()
        c.save_server(srv)
        c.set("active_server", srv.name)
        c.set("patch_source", "release" if self.patch_release.isChecked() else "file")
        if self.patch_file_btn.isChecked():
            c.set("patch_file", self.patch_file.text().strip())
        c.set("setup_done", "1")
        c.save()
        self.accept()

    def wants_local_server(self) -> bool:
        return self.use_local.isChecked()

    def showEvent(self, e):  # noqa: N802
        p = self.parentWidget()
        if p:
            geo = p.geometry()
            self.resize(min(820, geo.width() - 60), min(560, geo.height() - 60))
            self.move(geo.center() - self.rect().center())
        super().showEvent(e)
