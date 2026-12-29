"""First-run setup assistant: game folder, server (own address or one on this PC), Android data,
patch.

Shown on the first start and from Settings -> General. Next stays off until the step has what it
needs, and the hint next to it says what is missing. Downloads show a progress bar each. It
writes everything into the config only when the user presses Finish; Cancel leaves the config as
it was.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QComboBox, QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QPushButton, QRadioButton, QSpinBox, QStackedWidget,
    QToolButton, QVBoxLayout, QWidget,
)

from . import APP_NAME, android_mirror, exe_icon, java_runtime, local_server, mongodb, paths, patch, saves, server
from .config import Config, Server
from .i18n import N_, tr
from .ui import (address_value, check_game_folder, link_address_fields, ANDROID_MIRROR_GUIDE, INK, android_mirror_text, ask, ProgressRow, accent_colors, game_state_text, open_path, open_url, run_bg,
                 svg_icon)

LOCAL_NAME = N_("This PC")
# Client versions the server releases support, newest first. The setup assistant accepts any of
# them; the main window warns when the game and the chosen server differ.
GAME_VERSIONS = ("7.3.0", "7.2.0")
GAME_VERSION = " / ".join(GAME_VERSIONS)  # shown in texts

WELCOME, GAME, CHOICE, REMOTE, LOCAL, ANDROID, PATCH, MODS, DONE = range(9)


@dataclass
class Upgrade:
    """A move of the local server to a newer game version, and what has to be there for it."""
    old: str
    new: str
    ready: bool  # the game on this PC has the new version (or none is set)
    needs: list[str]  # rich text, one line each


def _upgrade(inst: local_server.Instance, game_dir: Path | None, android_dir: str) -> Upgrade | None:
    new = local_server.upgrade_version(inst.files)
    if not new:
        return None
    good = '<span style="color:#7ee2a0">✔ {}</span>'
    bad = '<span style="color:#ef6b6b">✘ {}</span>'
    game, needs = patch.game_version(game_dir), []
    if game == new:
        needs.append(good.format(tr("Game on this PC: {version}").format(version=game)))
    else:
        needs.append(bad.format(tr("Game on this PC: {have}, needs {version}. Get that version and set its "
                                   "folder first (Settings → Game).").format(have=game or tr("none"), version=new)))
    if android_dir:
        data = android_mirror.check(Path(android_dir).expanduser())
        have = data.version if data.is_mirror else ""
        if have and new.startswith(have + ".") and data.complete:
            needs.append(good.format(tr("Android data in your folder: {version}").format(version=have)))
        elif have and new.startswith(have + "."):
            needs.append(bad.format(tr("Android data in your folder: {version}, but not complete").format(version=have)))
        else:
            needs.append(bad.format(tr("Android data in your folder: {have}, needs {version}")
                                    .format(have=have or tr("none"), version=new)))
        needs.append("• " + tr("Android phones: the app for {version}").format(version=new))
    else:
        needs.append("• " + tr("Android phones, if you use any: the app and the game data for {version}").format(version=new))
    return Upgrade(inst.version, new, not game or game == new, needs)


class LocalDownloads(QWidget):
    """The four downloads a server on this PC needs, each with a progress bar.

    Servers of the same game version share them, so they are fetched only once. `changed` fires
    when the state is known or changes; `ready` and `busy` tell where things stand.
    """

    changed = Signal()
    tick = Signal(str, object, str)  # download key, fraction (or None), detail
    note = Signal(str)
    finished = Signal(bool)  # a download run ended; True if all of it worked

    WAITING = {"server": N_("waiting · about 90 MB"), "resources": N_("waiting · about 500 MB, 3 GB on disk"),
               "mongodb": N_("waiting · about 110 MB"), "java": N_("waiting · about 50 MB")}

    def __init__(self, cfg: Config, parent, target, full=False):
        """target() -> (folder of the server files, game version they are for)."""
        super().__init__(parent)
        self.cfg = cfg
        self.target = target
        self.full = full  # the update window: also data/, MongoDB and Java are compared
        self.unknown = ""  # why newer versions could not be looked up
        self._check = 0  # number of the newest check; answers of older ones are dropped
        self.updates: dict[str, str] = {}  # download key -> what is newer, see status()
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
        if full:
            order = ("server", "data", "resources", "mongodb", "java")
            self.rows["data"] = ProgressRow(tr("Server data (data folder)"))
            self.rows = {k: self.rows[k] for k in order}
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
        return self.target()[0]

    def status(self, folder: Path) -> dict[str, str]:
        """For each download: "" if still needed, else a short "what is there" text."""
        java = self.cfg.get("java")
        jar = local_server.find_jar(folder)
        java_ok = (local_server.java_major(local_server.resolve_java(java)) or 0) >= 21
        mongo = mongodb.answers() or bool(mongodb.mongod_path())
        return {
            "server": local_server.server_name(folder),
            "resources": (local_server.resources_date(folder) or tr("in place"))
                         if jar and local_server.has_resources(folder) else "",
            "mongodb": (mongodb.installed_version() or tr("running")) if mongo else "",
            "java": (java_runtime.installed_version() or tr("found on this system")) if java_ok else "",
        }

    def find_updates(self, folder: Path, version: str) -> dict[str, str]:
        """What of the things that are there is newer elsewhere, for servers of this game version."""
        found = {}
        try:
            local_server.pick_release(version)
            local_server._resources_head(version)
            self.unknown = ""
        except Exception as e:  # noqa: BLE001 - said below instead of "up to date"
            self.unknown = str(e)
        tag = local_server.server_update(folder, version)
        if tag:
            found["server"] = tag
        if local_server.resources_update(folder, version):
            found["resources"] = local_server.resources_date(folder, version) or tr("newer version")
        if self.full:
            found |= {k: v for k, v in (("mongodb", mongodb.newer_version()),
                                        ("java", java_runtime.newer_version())) if v}
        return found

    def check(self, then=None):
        """Look at everything again; then() is called once the rows show it."""
        if self.busy:
            return
        self._check += 1
        number, (folder, version) = self._check, self.target()
        self.ready, self.updates = False, {}
        self.state.setText(tr("Checking…"))
        self.button.hide()  # until it is known what it would do
        self.changed.emit()

        def failed(msg: str):
            if number == self._check:
                self.state.setText(f'<span style="color:#ef6b6b">✘ {msg}</span>')

        def show(result):
            if number != self._check:
                return
            state, self.updates, changed = result
            if self.full:
                own = " · " + tr("{n} changed by you, they stay").format(n=changed) if changed else ""
                if not state["server"]:
                    self.rows["data"].waiting(tr("comes with the server"))
                elif "server" in self.updates:
                    self.rows["data"].outdated(tr("updated with the server") + own)
                else:
                    self.rows["data"].done(tr("up to date") + own)
            for key, have in state.items():
                if have and key in self.updates:
                    self.rows[key].outdated(f"{have}  →  <b>{self.updates[key]}</b>")
                elif have:
                    self.rows[key].done(have)
                else:
                    self.rows[key].waiting(tr(self.WAITING[key]))
            self.ready = all(state.values())
            self.button.setText(tr("Update now") if self.ready else tr("Download everything"))
            self.button.setVisible(not self.ready or bool(self.updates))
            if self.ready and self.unknown:
                self.state.setText('<span style="color:#f5b83d">⚠ ' + tr("Could not look for updates: {e}").format(e=self.unknown)
                                   + "</span>")
            elif self.ready and self.updates:
                self.state.setText(tr("Accounts, world and settings stay. The old version is kept in "
                                      "the backups folder."))
            else:
                self.state.setText("" if not self.ready else tr("✔ Everything is up to date.") if self.full
                                   else tr("✔ Everything is here."))
            self.changed.emit()
            if then:
                then()
        run_bg(lambda: (self.status(folder), self.find_updates(folder, version),
                        local_server.changed_data(folder) if self.full else 0), show, failed, owner=self)

    def download(self):
        folder, version = self.target()
        updates = set(self.updates)
        say = self.note.emit

        def tick_for(key):
            return lambda fraction, detail: self.tick.emit(key, fraction, detail)

        def work():
            state = self.status(folder)
            steps = (
                ("server", lambda t: local_server.download_server(folder, say, t, version)),
                ("resources", lambda t: local_server.download_resources(folder, say, t)),
                ("mongodb", lambda t: mongodb.download(say, t)),
                ("java", lambda t: java_runtime.download(say, t)),
            )
            for key, step in steps:
                if state[key] and key not in updates:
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
            self.finished.emit(True)
            self.check()

        def failed(msg):
            self._set_busy(False)
            self.finished.emit(False)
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


class _Sheet(QDialog):
    """A framed window over the main window with a title, a close button and the downloads."""

    downloads: LocalDownloads

    def _frame(self, title: str) -> QVBoxLayout:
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
        top.addWidget(QLabel(title, objectName="paneltitle"))
        top.addStretch()
        close = QToolButton(objectName="close")
        close.setIcon(svg_icon("close", INK))
        close.setIconSize(QSize(20, 20))
        close.setFixedSize(32, 32)
        close.clicked.connect(self.reject)
        top.addWidget(close)
        v.addLayout(top)
        return v

    def _fit(self):
        """Grow with the notes below the downloads; a too low window would cut the rows off."""
        need = self.layout().totalHeightForWidth(self.width())
        if self.isVisible() and need > self.height():
            self.resize(self.width(), need)

    def _fit_soon(self):
        for ms in (0, 100):  # again once a note that has just appeared is laid out
            QTimer.singleShot(ms, self, self._fit)

    def reject(self):
        if not self.downloads.busy:
            super().reject()

    def showEvent(self, e):  # noqa: N802
        p = self.parentWidget()
        if p:
            self.resize(640, self.sizeHint().height())
            self.move(p.geometry().center() - self.rect().center())
        super().showEvent(e)


def local_base(cfg: Config) -> Path:
    return Path(cfg.get("local_server_dir") or local_server.DEFAULT_DIR).expanduser()


def _free_name(taken: set[str]) -> str:
    name, n = tr(LOCAL_NAME), 2
    while name in taken:
        name, n = f"{tr(LOCAL_NAME)} {n}", n + 1
    return name


def new_server(cfg: Config, name: str, version: str, save: str = "", copy: bool = False) -> str:
    """Make a server on this PC and return its key. save: continue this one, or with `copy` a copy
    of it; "" = a new, empty save. Runs in a worker thread (MongoDB may have to start)."""
    base = local_base(cfg)
    if save and not copy:
        _keep_old_save(save, version)
        database = save
    else:
        database = saves.free_name(name)
        if save:
            saves.copy(save, database, name)
        saves.note(database, name=name)
    return local_server.create_instance(base, name, version, database)


def _keep_old_save(database: str, new: str) -> None:
    """Before a save goes to a newer game version, which older servers cannot open any more:
    keep a copy of it, which can be chosen for a new server later."""
    info = saves.records().get(database, {})
    old = info.get("version", "")
    if old and not saves.newer(new, old) or not saves.available():
        return
    if not next((s.accounts for s in saves.listing() if s.database == database), 0):
        return  # nobody has played there
    name = tr("{name} (before {version})").format(name=info.get("name") or database, version=new)
    saves.copy(database, saves.free_name(f"{database.removeprefix('grasscutter').strip('_') or 'main'}-{old or 'old'}"), name)


class UpdateLocalServer(_Sheet):
    """What a server on this PC consists of, what is newer, a button that updates it, and one that
    moves it to a newer game version."""

    def __init__(self, main, cfg: Config, key: str):
        super().__init__(main)
        self.main = main
        self.cfg = cfg
        self.key = key
        self.base = local_base(cfg)
        self.inst = local_server.instance(self.base, key)
        self.files, self.version = self.inst.files, self.inst.version
        self.upgrade: Upgrade | None = None
        self.restart_key = ""  # the server that ran and starts again after the update
        self.name = next((s.name for s in cfg.servers() if s.local_key == key), tr(LOCAL_NAME))
        v = self._frame(tr("Update {name}").format(name=f"{self.name} · {self.version}"))
        info = QLabel(tr("Accounts, world and config.json stay. Replaced files go to the backups folder. "
                      "Servers on this PC with the same game version share these parts."), objectName="muted")
        info.setWordWrap(True)
        v.addWidget(info)
        self.downloads = LocalDownloads(cfg, self, lambda: (self.files, self.version), full=True)
        self.downloads.button.clicked.disconnect()
        self.downloads.button.clicked.connect(lambda: self._stopped(self.downloads.download))
        self.downloads.changed.connect(self._changed)
        self.downloads.finished.connect(self._finished)
        v.addWidget(self.downloads)
        self.needs = QLabel("")
        self.needs.setWordWrap(True)
        self.needs.setTextFormat(Qt.RichText)
        self.needs.hide()
        v.addWidget(self.needs)
        self.up_btn = QPushButton("")
        self.up_btn.clicked.connect(self._upgrade_clicked)
        self.up_btn.hide()
        v.addWidget(self.up_btn, alignment=Qt.AlignLeft)
        v.addStretch()
        nav = QHBoxLayout()
        self.news = QPushButton(tr("What is new?"))
        self.news.clicked.connect(lambda: open_url(
            f"https://github.com/{local_server.SERVER_REPO}/releases/tag/{self.downloads.updates['server']}"))
        self.news.hide()
        nav.addWidget(self.news)
        folder = QPushButton(tr("Open folder"))
        folder.clicked.connect(lambda: open_path(self.files))
        nav.addWidget(folder)
        nav.addStretch()
        self.close_btn = QPushButton(tr("Close"))
        self.close_btn.clicked.connect(self.reject)
        nav.addWidget(self.close_btn)
        v.addLayout(nav)
        self.downloads.check()
        self._look_for_upgrade()

    def _look_for_upgrade(self):
        def show(up: Upgrade | None):
            self.upgrade = up
            if up:
                self.needs.setText(
                    '<b style="color:#f5b83d">⬆ ' + tr("Upgrade to game version {version} available").format(version=up.new)
                    + "</b><br>" + tr("Every device needs the new game version first, or it cannot connect to the server:")
                    + "<br>" + "<br>".join(up.needs))
                self.up_btn.setText(tr("Upgrade to {version}…").format(version=up.new))
                self.up_btn.setEnabled(up.ready)
            self._changed()
        inst, game_dir, android = self.inst, self.cfg.game_dir, self.cfg.get("android_mirror")
        run_bg(lambda: _upgrade(inst, game_dir, android), show, owner=self)

    def _changed(self):
        d = self.downloads
        self.close_btn.setEnabled(not d.busy)
        for w in (self.needs, self.up_btn):
            w.setVisible(bool(self.upgrade) and not d.busy)
        self.news.setVisible("server" in d.updates)
        if self.main.local.running() and not d.busy and d.updates:
            d.state.setText(tr("The server is running: it is stopped for the update and started again."))
        self._fit_soon()

    def _stopped(self, then):
        """Run then() with the local server stopped."""
        if not self.main.local.running():
            then()
            return
        self.restart_key = self.main.local.key
        self.downloads._set_busy(True)
        self.downloads.state.setText(tr("Stopping the local server…"))
        run_bg(self.main.local.stop, lambda _r: then(), self._failed, owner=self)

    def _failed(self, msg: str):
        self.downloads._set_busy(False)
        self._finished(False)
        self.downloads.state.setText(f'<span style="color:#ef6b6b">✘ {msg}</span>')

    def _upgrade_clicked(self):
        up = self.upgrade
        text = tr("Upgrade {name} from {old} to {new}?\n\nEvery device needs the game in version {new}, "
                  "Android phones also the app and the game data for it. Devices with {old} can no longer "
                  "connect.\n\nA copy of accounts and world is kept first. It can be chosen for a new {old} "
                  "server later.")
        if ask(self, tr("Upgrade"), text.format(name=self.name, old=up.old, new=up.new)):
            self._stopped(self._upgrade_now)

    def _upgrade_now(self):
        new, d = self.upgrade.new, self.downloads
        d._set_busy(True)
        d.state.setText(tr("Keeping a copy of accounts and world…"))
        inst, base = self.inst, self.base
        others = [s.local_key for s in self.cfg.servers() if s.local_key and s.local_key != self.key]

        def prepare() -> Path:
            if not saves.records().get(inst.database, {}).get("version"):
                saves.note(inst.database, name=self.name, version=inst.version)
            _keep_old_save(inst.database, new)
            files = local_server.files_dir(base, new)
            # The files are turned into the new version if this is the only server that uses them;
            # with others, or when the new version is here already, they stay.
            if not local_server.find_jar(files) and all(
                    local_server.instance(base, k).files != inst.files for k in others):
                return inst.files
            return files

        def go(files: Path):
            self.files, self.version = files, new
            d._set_busy(False)
            d.check(then=lambda: d.download() if d.updates or not d.ready else self._finished(True))
        run_bg(prepare, go, self._failed, owner=self)

    def _finished(self, _ok: bool):
        # What counts is which version the files have now, also after a failed upgrade.
        if self.version != self.inst.version:
            if local_server.server_version(self.files) == self.version:
                local_server.set_instance(self.base, self.key, self.version, self.inst.database)
                self.upgrade = None
            else:
                self.files, self.version = self.inst.files, self.inst.version
            self.inst = local_server.instance(self.base, self.key)
        key, self.restart_key = self.restart_key, ""
        if key:
            self.main.start_local_server(key, quiet=True)


class NewLocalServer(_Sheet):
    """+ → New server on this PC: name, game version, save, and the downloads still needed."""

    def __init__(self, parent, cfg: Config, taken: set[str]):
        super().__init__(parent)
        self.cfg = cfg
        self.taken = taken
        self.key = ""  # of the server that was made
        self.making = False
        self.found: list[saves.Save] = []
        self.game = patch.game_version(cfg.game_dir) or ""
        v = self._frame(tr("New server on this PC"))
        info = QLabel(tr("A Grasscutter server that runs on this PC. One of them runs at a time; "
                      "starting another stops the running one first."), objectName="muted")
        info.setWordWrap(True)
        v.addWidget(info)
        v.addWidget(QLabel(tr("Name"), objectName="section"))
        self.name = QLineEdit(_free_name(taken))
        self.name.textChanged.connect(lambda _t: self._update())
        v.addWidget(self.name)

        v.addWidget(QLabel(tr("Game version"), objectName="section"))
        self.version = QComboBox()
        for ver in GAME_VERSIONS:
            self.version.addItem(ver + (" · " + tr("fits your game") if ver == self.game else ""), ver)
        self.version.setCurrentIndex(max(0, self.version.findData(self.game)))
        self.version.currentIndexChanged.connect(lambda _i: self._version_changed())
        v.addWidget(self.version)
        self.version_note = QLabel("", objectName="warn")
        self.version_note.setWordWrap(True)
        v.addWidget(self.version_note)

        v.addWidget(QLabel(tr("Accounts and world"), objectName="section"))
        self.save = QComboBox()
        self.save.currentIndexChanged.connect(lambda _i: self._update())
        v.addWidget(self.save)
        self.save_note = QLabel("", objectName="muted")
        self.save_note.setWordWrap(True)
        v.addWidget(self.save_note)

        v.addWidget(QLabel(tr("Server files (servers with the same game version share them)"), objectName="section"))
        self.downloads = LocalDownloads(cfg, self, self._target)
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
        self.ok.clicked.connect(self._create)
        nav.addWidget(self.ok)
        v.addLayout(nav)
        self._version_changed()
        run_bg(self._find_saves, self._show_saves, owner=self)

    def _target(self) -> tuple[Path, str]:
        version = self.version.currentData()
        return local_server.files_dir(local_base(self.cfg), version), version

    def _find_saves(self) -> list[saves.Save]:
        found = [s for s in saves.listing() if s.accounts]
        # Saves from before the launcher noted versions belong to the first server's version.
        base = local_base(self.cfg)
        names = {local_server.instance(base, s.local_key).database: s.name
                 for s in self.cfg.servers() if s.local_key}
        for s in found:
            s.version = s.version or local_server.server_version(base)
            s.name = names.get(s.database, tr(LOCAL_NAME) if s.name == "grasscutter" else s.name)
        return found

    def _show_saves(self, found: list[saves.Save]):
        self.found = found
        self._fill_saves()

    def _fill_saves(self):
        self.save.blockSignals(True)
        self.save.clear()
        self.save.addItem(tr("New, empty"), None)
        version = self.version.currentData()
        for s in self.found:
            if saves.newer(s.version, version):
                continue  # an older server cannot open it
            about = " · ".join(filter(None, (
                s.version, tr("{n} accounts").format(n=s.accounts),
                tr("last used {date}").format(date=s.last) if s.last else "")))
            self.save.addItem(tr("Copy of “{name}”").format(name=s.name) + f" · {about}", (s, True))
            self.save.addItem(tr("Continue “{name}”").format(name=s.name) + f" · {about}", (s, False))
        self.save.blockSignals(False)
        self._update()

    def _version_changed(self):
        version = self.version.currentData()
        fits = not self.game or self.game == version
        self.version_note.setText("" if fits else tr(
            "⚠ Your game is {game}. To play on this server you need the game in version {version} (a second game "
            "folder; switch with ☰ → Profile).").format(game=self.game, version=version))
        self.version_note.setVisible(not fits)
        self._fill_saves()
        self.downloads.check()

    def value(self) -> str:
        return self.name.text().strip()

    def _save_text(self) -> str:
        chosen = self.save.currentData()
        if not chosen:
            hidden = sum(saves.newer(s.version, self.version.currentData()) for s in self.found)
            text = tr("Everyone starts from the beginning on this server.")
            return text + (" " + tr("{n} saves from a newer game version cannot be opened with this one.")
                           .format(n=hidden) if hidden else "")
        s, copy = chosen
        if copy:
            return tr("The original stays as it is; both go on separately.")
        text = tr("The same accounts and world, not a copy.")
        if saves.newer(self.version.currentData(), s.version):
            text += " " + tr("It is moved from {old} to {new}; servers for {old} cannot open it any more. A copy of the "
                             "old state is kept.").format(old=s.version, new=self.version.currentData())
        return text

    def _update(self):
        self.save_note.setText(self._save_text())
        busy = self.downloads.busy or self.making
        self.version.setEnabled(not busy)
        self.save.setEnabled(not busy)
        self.name.setEnabled(not self.making)
        why = ""
        if self.making:
            why = tr("Creating the server…")
        elif not self.value():
            why = tr("Enter a name")
        elif self.value() in self.taken:
            why = tr("A server with this name exists")
        elif self.downloads.busy:
            why = tr("Wait for the downloads to finish")
        elif not self.downloads.ready:
            why = tr("Download the server files first")
        self.why.setText(why)
        self.ok.setEnabled(not why)
        self._fit_soon()

    def _create(self):
        chosen = self.save.currentData()
        name, version = self.value(), self.version.currentData()
        save, copy = (chosen[0], chosen[1]) if chosen else (None, False)

        def work() -> str:
            if save:
                saves.note(save.database, name=save.name, version=save.version)
            return new_server(self.cfg, name, version, save.database if save else "", copy)

        def done(key: str):
            self.key = key
            self.making = False
            self.accept()

        def failed(msg: str):
            self.making = False
            self._update()
            self.why.setText(f"✘ {msg}")
        self.making = True
        self._update()
        run_bg(work, done, failed, owner=self)

    def reject(self):
        if not self.making:
            super().reject()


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
                if not (result.is_mirror or result.windows):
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
        self.downloads = LocalDownloads(self.cfg, w, self._local_target)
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

    def _local_target(self) -> tuple[Path, str]:
        """An existing server on this PC stays as it is; else one for the chosen game is made."""
        base = local_base(self.cfg)
        old = next((s for s in self.cfg.servers() if s.local_key), None)
        if old:
            inst = local_server.instance(base, old.local_key)
            return inst.files, inst.version
        game = patch.game_version(self._game_dir())
        version = game if game in GAME_VERSIONS else GAME_VERSIONS[0]
        return local_server.files_dir(base, version), version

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
            srv = next((s for s in c.servers() if s.local_key), None)
            if not srv:
                name = _free_name({s.name for s in c.servers()})
                key = new_server(c, name, self._local_target()[1])
                srv = Server(name, "127.0.0.1", local_server.DISPATCH_PORT, key)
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
