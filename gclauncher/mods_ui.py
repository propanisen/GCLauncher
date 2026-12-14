"""The Mods window: browse GameBanana and manage the mods in the 3DMigoto Mods folder."""

from __future__ import annotations

import html
import threading
from pathlib import Path

from PySide6.QtCore import QObject, QSize, Qt, Signal
from PySide6.QtGui import QCursor, QIcon, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QComboBox, QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit,
    QListView, QListWidget, QListWidgetItem, QMenu, QMessageBox, QPushButton, QStackedWidget,
    QToolButton, QVBoxLayout, QWidget,
)

from . import mods
from .config import Config
from .i18n import N_, tr
from .ui import INK, ProgressRow, open_path, open_url, run_bg, svg_icon

SORT_NAMES = {
    "newest": N_("Newest"),
    "updated": N_("Recently updated"),
    "liked": N_("Most liked"),
    "downloaded": N_("Most downloaded"),
    "viewed": N_("Most viewed"),
}
THUMB = QSize(220, 124)  # smallest tile picture; tiles grow to fill the width
PICTURE = QSize(400, 225)  # pictures are kept at this size, so bigger tiles stay sharp
ROW_THUMB = QSize(128, 72)  # pictures in the Installed list


def _picture(data: bytes, size: QSize) -> QPixmap | None:
    """The picture cut to size's 16:9 shape, centred."""
    pm = QPixmap()
    if not pm.loadFromData(data):
        return None
    pm = pm.scaled(size, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
    return pm.copy((pm.width() - size.width()) // 2, (pm.height() - size.height()) // 2,
                   size.width(), size.height())


class ModGrid(QListWidget):
    """Tiles that share the full width: as many columns as fit, each as wide as possible."""

    def resizeEvent(self, e):  # noqa: N802
        super().resizeEvent(e)
        self.fit()

    def fit(self):
        width = self.viewport().width() - 1
        cols = max(1, width // (THUMB.width() + 18))
        cell = width // cols
        icon = QSize(cell - 20, (cell - 20) * 9 // 16)
        if self.iconSize() != icon:
            self.setIconSize(icon)
        self.setGridSize(QSize(cell, icon.height() + 58))
        for i in range(self.count()):
            self.item(i).setSizeHint(QSize(cell - 6, icon.height() + 54))
LOADER_GUIDE = "https://github.com/SpectrumQT/XXMI-Launcher"


def _fmt_size(n: int) -> str:
    return f"{n / 1e6:.1f} MB" if n >= 1e5 else f"{n / 1e3:.0f} KB"


class ModJob(QObject):
    """The mod being installed. It belongs to the launcher, not to the mods window, so closing
    the window does not stop a download; the main window shows it too."""

    changed = Signal()
    installed = Signal()
    _tick = Signal(object, str)

    def __init__(self):
        super().__init__()
        self.name = ""
        self.state = "idle"  # running, done, failed, cancelled
        self.fraction = None
        self.detail = ""
        self.cancellable = False
        self._stop = threading.Event()
        self._tick.connect(self._on_tick)

    @property
    def running(self) -> bool:
        return self.state == "running"

    def start(self, name: str, work, detail: str, cancellable: bool = False) -> bool:
        """Run work(tick) in the background; False if another mod is still being installed."""
        if self.running:
            return False
        self.name, self.state, self.fraction, self.detail = name, "running", None, detail
        self.cancellable = cancellable
        self._stop.clear()
        stop, emit = self._stop, self._tick.emit

        def tick(fraction, text):
            if stop.is_set():
                raise mods.Cancelled()
            emit(fraction, text)
        run_bg(lambda: work(tick), self._done, self._failed)
        self.changed.emit()
        return True

    def cancel(self):
        self._stop.set()

    def _on_tick(self, fraction, detail):
        if self.running:
            self.fraction, self.detail = fraction, detail
            self.changed.emit()

    def _done(self, target):
        self.state, self.fraction = "done", 1.0
        self.detail = tr("installed as {name}").format(name=Path(target).name)
        self.changed.emit()
        self.installed.emit()

    def _failed(self, msg: str):
        self.fraction = None
        if self._stop.is_set():
            self.state, self.detail = "cancelled", tr("cancelled")
        else:
            self.state, self.detail = "failed", msg
        self.changed.emit()

    def show_in(self, row: ProgressRow) -> None:
        row.setVisible(self.state != "idle")
        row.name.setText(self.name)
        if self.state == "running":
            row.tick(self.fraction, html.escape(self.detail))
        elif self.state == "done":
            row.done(html.escape(self.detail))
        else:
            row.failed(html.escape(self.detail))


_job: ModJob | None = None


def job() -> ModJob:
    global _job
    if _job is None:
        _job = ModJob()
    return _job


class XxmiRow(QWidget):
    """Download XXMI with GIMI from their GitHub releases.

    Used in the mods window, the settings and the setup assistant. folder_ready carries the
    XXMI folder after a download. While busy, the window around it stays open (busy_changed);
    Cancel is the way out.
    """

    folder_ready = Signal(str)
    busy_changed = Signal(bool)
    tick = Signal(object, str)

    def __init__(self, cfg: Config, folder, parent=None):
        super().__init__(parent)
        self.cfg = cfg
        self.folder = folder  # callable: the folder currently entered
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        self.get_btn = QPushButton()
        self.get_btn.setToolTip(tr("XXMI with GIMI and the Mods folder, from their GitHub releases, "
                                   "checked the same way XXMI checks them"))
        self.get_btn.clicked.connect(self.download)
        row.addWidget(self.get_btn)
        row.addStretch()
        v.addLayout(row)
        self.busy = False
        self._stop = threading.Event()
        self.progress = ProgressRow("XXMI")
        self.progress.hide()
        self.cancel_btn = QPushButton(tr("Cancel"))
        self.cancel_btn.clicked.connect(self.cancel)
        self.cancel_btn.hide()
        self.progress.layout().itemAt(0).layout().addWidget(self.cancel_btn)
        v.addWidget(self.progress)
        self.tick.connect(lambda f, d: self.progress.tick(f, tr(d)))
        self.refresh()

    def refresh(self):
        have = (mods.XXMI_DIR / mods.XXMI_EXE).is_file()
        self.get_btn.setText(tr("Update XXMI") if have else tr("Download XXMI"))

    def _set_busy(self, busy: bool):
        self.busy = busy
        self.get_btn.setEnabled(not busy)
        self.cancel_btn.setEnabled(busy)
        self.cancel_btn.setVisible(busy)
        self.busy_changed.emit(busy)

    def cancel(self):
        self._stop.set()
        self.cancel_btn.setEnabled(False)

    def download(self):
        if self.busy:
            return
        self._stop.clear()
        self._set_busy(True)
        self.progress.waiting(tr("Asking GitHub…"))
        self.progress.show()

        def done(folder):
            self._set_busy(False)
            self.progress.done(tr("XXMI is in {path}").format(path=html.escape(str(folder))))
            self.folder_ready.emit(str(folder))
            self.refresh()

        def failed(msg):
            self._set_busy(False)
            self.progress.failed(tr("cancelled") if self._stop.is_set() else html.escape(msg))
            self.refresh()
        stop = self._stop

        def tick(f, d):
            if stop.is_set():
                raise mods.Cancelled()
            self.tick.emit(f, d)
        run_bg(lambda: mods.install_xxmi(tick), done, failed, owner=self)


class ModsDialog(QDialog):

    def __init__(self, parent, cfg: Config):
        super().__init__(parent)
        self.cfg = cfg
        self.page = 1
        self.more = False
        self.online: list[mods.OnlineMod] = []
        self._query = 0  # bumps with every list request; older answers are dropped
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setModal(True)
        self.resize(1000, 640)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        panel = QFrame(objectName="panel")
        outer.addWidget(panel)
        v = QVBoxLayout(panel)
        v.setContentsMargins(26, 16, 18, 18)
        v.setSpacing(10)

        top = QHBoxLayout()
        top.addWidget(QLabel(tr("Mods"), objectName="paneltitle"))
        top.addSpacing(18)
        self.tabs = QButtonGroup(self)
        for i, name in enumerate((N_("GameBanana"), N_("Installed"))):
            b = QPushButton(tr(name), objectName="tab")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setChecked(i == 0)
            self.tabs.addButton(b, i)
            top.addWidget(b)
        top.addStretch()
        close = QToolButton(objectName="close")
        close.setIcon(svg_icon("close", INK))
        close.setIconSize(QSize(20, 20))
        close.setFixedSize(32, 32)
        close.clicked.connect(self.reject)
        self.close_btn = close
        top.addWidget(close)
        v.addLayout(top)

        # Mod loader folder
        loader = QHBoxLayout()
        loader.addWidget(QLabel(tr("XXMI / GIMI folder:")))
        self.loader = QLineEdit(cfg.get("mods_loader_dir"))
        self.loader.setPlaceholderText(tr("Where XXMI or GIMI is installed; the Mods folder is found or made"))
        self.loader.editingFinished.connect(self._loader_changed)
        loader.addWidget(self.loader, 1)
        pick = QPushButton(tr("Browse"))
        pick.clicked.connect(self._pick_loader)
        loader.addWidget(pick)
        self.pick_btn = pick
        v.addLayout(loader)
        self.loader_state = QLabel("", objectName="muted")
        self.loader_state.setTextFormat(Qt.RichText)
        self.loader_state.setOpenExternalLinks(True)
        self.loader_state.setWordWrap(True)
        v.addWidget(self.loader_state)
        self.xxmi = XxmiRow(cfg, self._loader)
        self.xxmi.folder_ready.connect(self._xxmi_ready)
        self.xxmi.busy_changed.connect(self._xxmi_busy)
        v.addWidget(self.xxmi)

        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_browse())
        self.stack.addWidget(self._build_installed())
        v.addWidget(self.stack, 1)
        self.tabs.idClicked.connect(self._switch)

        self.progress = ProgressRow("")
        self.progress.hide()
        self.cancel_btn = QPushButton(tr("Cancel"))
        self.cancel_btn.clicked.connect(lambda: job().cancel())
        self.progress.layout().itemAt(0).layout().addWidget(self.cancel_btn)
        v.addWidget(self.progress)
        job().changed.connect(self._show_job)
        job().installed.connect(self.refresh_installed)
        self._show_job()

        self._loader_changed()
        self.load_page(1)

    # -- layout ------------------------------------------------------------------------------
    def _build_browse(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText(tr("Search GameBanana…"))
        self.search.returnPressed.connect(lambda: self.load_page(1))
        row.addWidget(self.search, 1)
        go = QPushButton(tr("Search"))
        go.clicked.connect(lambda: self.load_page(1))
        row.addWidget(go)
        self.sort = QComboBox()
        for key, name in SORT_NAMES.items():
            self.sort.addItem(tr(name), key)
        self.sort.currentIndexChanged.connect(lambda: self.load_page(1))
        row.addWidget(self.sort)
        self.mature = QCheckBox(tr("Show mature mods"))
        self.mature.setToolTip(tr("Mods that GameBanana marks as mature (nudity, sexual themes, …)"))
        self.mature.setChecked(self.cfg.get("mods_mature") == "1")
        self.mature.toggled.connect(self._mature_changed)
        row.addWidget(self.mature)
        v.addLayout(row)

        self.grid = ModGrid(objectName="modlist")
        self.grid.setViewMode(QListView.IconMode)
        self.grid.setResizeMode(QListView.Adjust)
        self.grid.setMovement(QListView.Static)
        self.grid.setWordWrap(True)
        self.grid.setSpacing(0)
        self.grid.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)  # no jumping columns
        self.grid.setContextMenuPolicy(Qt.CustomContextMenu)
        self.grid.customContextMenuRequested.connect(self._grid_menu)
        self.grid.itemDoubleClicked.connect(lambda it: self.install_online(it.data(Qt.UserRole)))
        v.addWidget(self.grid, 1)

        nav = QHBoxLayout()
        self.list_state = QLabel("", objectName="muted")
        nav.addWidget(self.list_state, 1)
        self.open_btn = QPushButton(tr("Open on GameBanana"))
        self.open_btn.clicked.connect(lambda: self._selected() and open_url(self._selected().url))
        nav.addWidget(self.open_btn)
        self.install_btn = QPushButton(tr("Install"), objectName="primary")
        self.install_btn.clicked.connect(lambda: self.install_online(self._selected()))
        nav.addWidget(self.install_btn)
        nav.addSpacing(16)
        self.prev_btn = QPushButton(tr("Previous"))
        self.prev_btn.clicked.connect(lambda: self.load_page(self.page - 1))
        nav.addWidget(self.prev_btn)
        self.page_label = QLabel("")
        nav.addWidget(self.page_label)
        self.next_btn = QPushButton(tr("Next"))
        self.next_btn.clicked.connect(lambda: self.load_page(self.page + 1))
        nav.addWidget(self.next_btn)
        v.addLayout(nav)
        return w

    def _build_installed(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.addWidget(QLabel(tr("Ticked mods are on. A mod that is off stays in the folder as "
                              "DISABLED_<name> and the mod loader skips it."), objectName="muted"))
        self.installed_list = QListWidget(objectName="modlist")
        self.installed_list.setIconSize(ROW_THUMB)
        self.installed_list.setSpacing(2)
        self.installed_list.itemChanged.connect(self._toggle)
        v.addWidget(self.installed_list, 1)
        row = QHBoxLayout()
        b = QPushButton(tr("Install from archive…"))
        b.setToolTip(tr("A .zip, .7z or .rar from any source"))
        b.clicked.connect(self.install_archive)
        row.addWidget(b)
        b = QPushButton(tr("Install from folder…"))
        b.setToolTip(tr("A mod folder you unpacked yourself"))
        b.clicked.connect(self.install_folder)
        row.addWidget(b)
        row.addStretch()
        b = QPushButton(tr("Open Mods folder"))
        b.clicked.connect(self._open_mods_folder)
        row.addWidget(b)
        b = QPushButton(tr("Remove"))
        b.clicked.connect(self.remove_selected)
        row.addWidget(b)
        v.addLayout(row)
        return w

    # -- loader folder ------------------------------------------------------------------------
    def _pick_loader(self):
        p = QFileDialog.getExistingDirectory(self, tr("Select folder"), self.loader.text())
        if p:
            self.loader.setText(p)
            self._loader_changed()

    def _loader_changed(self):
        text = self.loader.text().strip()
        if text != self.cfg.get("mods_loader_dir"):
            self.cfg.set("mods_loader_dir", text)
            self.cfg.save()
        if not text:
            self.loader_state.setText(tr(
                'Mods need a mod loader such as XXMI or GIMI (3DMigoto). Press Download XXMI, or '
                'choose the folder where yours is installed. <a href="{url}">XXMI on GitHub</a>'
            ).format(url=LOADER_GUIDE))
        elif not Path(text).expanduser().is_dir():
            self.loader_state.setText(tr('<span style="color:#ef6b6b">✘ this folder does not exist</span>'))
        else:
            found = mods.loader_root(text)
            if found:
                self.loader_state.setText(tr("Mods go to {path}").format(
                    path=html.escape(str(mods.ensure_mods_dir(text)))))
            elif mods.xxmi_exe(text):
                self.loader_state.setText(tr(
                    '<span style="color:#f2c94c">⚠ XXMI is here, but GIMI is not '
                    'installed yet. Press Download XXMI to install it.</span>'))
            else:
                self.loader_state.setText(tr(
                    '<span style="color:#f2c94c">⚠ no d3dx.ini found in this folder; choose the folder '
                    'where XXMI or GIMI is installed</span>'))
        if hasattr(self, "xxmi"):
            self.xxmi.refresh()
        self.refresh_installed()

    def _xxmi_ready(self, folder: str):
        self.loader.setText(folder)
        self._loader_changed()

    def _loader(self) -> str:
        return self.loader.text().strip()

    def _need_loader(self) -> bool:
        if self._loader() and Path(self._loader()).expanduser().is_dir():
            return True
        QMessageBox.information(self, tr("Mods"), tr("Choose the mod loader folder first."))
        return False

    def _open_mods_folder(self):
        if self._need_loader():
            open_path(mods.ensure_mods_dir(self._loader()))

    # -- GameBanana list ---------------------------------------------------------------------
    def _switch(self, i: int):
        self.stack.setCurrentIndex(i)
        if i == 1:
            self.refresh_installed()

    def _mature_changed(self, on: bool):
        self.cfg.set("mods_mature", "1" if on else "0")
        self.cfg.save()
        self.load_page(1)

    def load_page(self, page: int):
        page = max(1, page)
        self._query += 1
        query = self._query
        self.list_state.setText(tr("Loading…"))
        self.prev_btn.setEnabled(False)
        self.next_btn.setEnabled(False)
        sort, search, mature = self.sort.currentData(), self.search.text(), self.mature.isChecked()

        def show(result):
            if query != self._query:
                return
            found, more, hidden = result
            self.page, self.more, self.online = page, more, found
            self.grid.clear()
            for m in found:
                it = QListWidgetItem(f"{m.name}\n{m.author}  ·  ♥ {m.likes}")
                it.setData(Qt.UserRole, m)
                it.setToolTip(f"{m.name}\n{m.category}\n{tr('by {name}').format(name=m.author)}")
                self.grid.addItem(it)
            self.grid.fit()
            self.page_label.setText(tr("Page {n}").format(n=page))
            self.prev_btn.setEnabled(page > 1)
            self.next_btn.setEnabled(more)
            state = "" if found else tr("Nothing found on this page.")
            if hidden:
                state = (state + "  " if state else "") + tr("{n} mature mods hidden.").format(n=hidden)
            self.list_state.setText(state)
            self._load_thumbs(query, found)

        def fail(msg):
            if query == self._query:
                self.list_state.setText(tr("GameBanana could not be reached: {msg}").format(msg=msg))
                self.prev_btn.setEnabled(self.page > 1)
        run_bg(lambda: mods.browse(page, sort, search, mature), show, fail, owner=self)

    def _load_thumbs(self, query: int, found: list[mods.OnlineMod]):
        # One worker after another, so pictures come in at the pace mods.IMAGE_GAP allows.
        todo = [(i, m.image) for i, m in enumerate(found) if m.image]

        def next_one():
            if not todo or query != self._query:
                return
            i, url = todo.pop(0)

            def show(data):
                if query == self._query and i < self.grid.count():
                    pm = _picture(data, PICTURE)
                    if pm:
                        self.grid.item(i).setIcon(QIcon(pm))
                next_one()
            run_bg(lambda: mods.fetch_image(url), show, lambda _m: next_one(), owner=self)
        next_one()

    def _selected(self) -> mods.OnlineMod | None:
        it = self.grid.currentItem()
        return it.data(Qt.UserRole) if it else None

    def _grid_menu(self, pos):
        it = self.grid.itemAt(pos)
        if not it:
            return
        m = it.data(Qt.UserRole)
        menu = QMenu(self)
        menu.addAction(tr("Install"), lambda: self.install_online(m))
        menu.addAction(tr("Open on GameBanana"), lambda: open_url(m.url))
        menu.exec(self.grid.viewport().mapToGlobal(pos))

    # -- installing ---------------------------------------------------------------------------
    def _show_job(self):
        j = job()
        j.show_in(self.progress)
        self.cancel_btn.setVisible(j.running and j.cancellable)

    def _xxmi_busy(self, busy: bool):
        # The mod loader is being replaced: no closing and no mod installs until that is over.
        for w in (self.close_btn, self.loader, self.pick_btn, self.stack, *self.tabs.buttons()):
            w.setEnabled(not busy)

    def reject(self):
        if not self.xxmi.busy:
            super().reject()

    def done(self, r):
        # The job outlives this window; stop it from calling into a deleted one.
        job().changed.disconnect(self._show_job)
        job().installed.disconnect(self.refresh_installed)
        super().done(r)

    def _start(self, name: str, work, detail: str, cancellable: bool = False) -> None:
        if not job().start(name, work, detail, cancellable):
            QMessageBox.information(self, tr("Mods"), tr("Another mod is being installed."))

    def install_online(self, m: mods.OnlineMod | None):
        if not m or not self._need_loader():
            return
        loader = self._loader()

        def got_files(found: list[mods.ModFile]):
            usable = [f for f in found if Path(f.name).suffix.lower() in mods.ARCHIVE_SUFFIXES]
            if not usable:
                QMessageBox.information(self, tr("Mods"), tr(
                    "This mod has no .zip, .7z or .rar file to install. Open it on GameBanana instead."))
                return
            f = usable[0]
            if len(usable) > 1:
                menu = QMenu(self)
                for option in usable:
                    act = menu.addAction(f"{option.name}  ({_fmt_size(option.size)})")
                    act.setData(option)
                chosen = menu.exec(QCursor.pos())
                if not chosen:
                    return
                f = chosen.data()
            warn = []
            if f.contains_exe:
                warn.append(tr("The archive contains a program (.exe)."))
            if f.analysis and f.analysis != "ok":
                warn.append(tr("GameBanana's virus check says: {result}").format(result=f.analysis))
            if warn and QMessageBox.question(
                    self, tr("Mods"), "\n".join(warn) + "\n\n" + tr("Install it anyway?")) != QMessageBox.Yes:
                return
            self._start(m.name, lambda tick: mods.install_online(m, f, loader, tick),
                        tr("Connecting…"), cancellable=True)

        run_bg(lambda: mods.files(m.id), got_files,
               lambda msg: QMessageBox.warning(self, tr("Mods"), msg), owner=self)

    def install_archive(self):
        if not self._need_loader():
            return
        p, _ = QFileDialog.getOpenFileName(self, tr("Select file"), str(Path.home()),
                                           tr("Archives (*.zip *.7z *.rar)"))
        if not p:
            return
        loader = self._loader()
        self._start(Path(p).name, lambda _tick: mods.install_archive(Path(p), loader), tr("Unpacking…"))

    def install_folder(self):
        if not self._need_loader():
            return
        p = QFileDialog.getExistingDirectory(self, tr("Select folder"), str(Path.home()))
        if not p:
            return
        root = mods.mods_dir(self._loader()).resolve()
        if Path(p).resolve() == root or Path(p).resolve().is_relative_to(root):
            QMessageBox.information(self, tr("Mods"), tr("This folder is already in the Mods folder."))
            return
        loader = self._loader()
        self._start(Path(p).name, lambda _tick: mods.install_folder(Path(p), loader), tr("Copying…"))

    # -- installed list -----------------------------------------------------------------------
    def refresh_installed(self):
        self.installed_list.blockSignals(True)
        self.installed_list.clear()
        found = mods.installed(self._loader())
        for m in found:
            text = m.name if m.name == m.key else f"{m.name}\n{m.key}"
            author = (m.info.get("submitter") or {}).get("name")
            if author:
                text += "\n" + tr("by {name}").format(name=author)
            it = QListWidgetItem(text)
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if m.enabled else Qt.Unchecked)
            it.setData(Qt.UserRole, m)
            it.setSizeHint(QSize(0, ROW_THUMB.height() + 14))
            self.installed_list.addItem(it)
        self.installed_list.blockSignals(False)
        self._installed_pictures(found)

    def _installed_pictures(self, found: list[mods.InstalledMod]):
        self._pictures = getattr(self, "_pictures", 0) + 1
        run_id, todo = self._pictures, list(enumerate(found))

        def next_one():
            if not todo or run_id != self._pictures:
                return
            i, m = todo.pop(0)

            def show(data):
                if run_id == self._pictures and data and i < self.installed_list.count():
                    pm = _picture(data, ROW_THUMB * 2)
                    if pm:
                        self.installed_list.blockSignals(True)
                        self.installed_list.item(i).setIcon(QIcon(pm))
                        self.installed_list.blockSignals(False)
                next_one()
            run_bg(lambda: mods.preview(m), show, lambda _m: next_one(), owner=self)
        next_one()

    def _toggle(self, it: QListWidgetItem):
        m: mods.InstalledMod = it.data(Qt.UserRole)
        try:
            new = mods.set_enabled(m, it.checkState() == Qt.Checked)
        except (OSError, mods.ModError) as e:
            QMessageBox.warning(self, tr("Mods"), str(e))
            self.refresh_installed()
            return
        self.installed_list.blockSignals(True)
        it.setData(Qt.UserRole, new)
        self.installed_list.blockSignals(False)

    def remove_selected(self):
        it = self.installed_list.currentItem()
        if not it:
            return
        m: mods.InstalledMod = it.data(Qt.UserRole)
        if QMessageBox.question(self, tr("Mods"), tr("Delete the mod {name} and its folder?").format(
                name=m.name)) != QMessageBox.Yes:
            return
        try:
            mods.remove(m)
        except OSError as e:
            QMessageBox.warning(self, tr("Mods"), str(e))
        self.refresh_installed()
