"""Qt user interface."""

from __future__ import annotations

import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QDesktopServices, QFont, QIcon, QPixmap
from PySide6.QtCore import QUrl
from PySide6.QtWidgets import (
    QApplication, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QFrame,
    QHBoxLayout, QLabel, QLineEdit, QMainWindow, QMessageBox, QPlainTextEdit, QPushButton,
    QSpinBox, QVBoxLayout, QWidget,
)

from . import APP_NAME, PATCH_REPO, __version__, paths, patch, runner, server, updater
from .config import Config, Server

STYLE = """
QWidget { color: #e8ecf4; font-size: 10.5pt; }
#root { background: #10141c; }
#card { background: rgba(18, 23, 33, 215); border: 1px solid rgba(255,255,255,30); border-radius: 14px; }
QLabel#title { font-size: 22pt; font-weight: 700; letter-spacing: 1px; }
QLabel#subtitle { color: #8a94a8; }
QLabel#muted { color: #8a94a8; }
QComboBox, QLineEdit, QSpinBox {
    background: rgba(255,255,255,14); border: 1px solid rgba(255,255,255,35);
    border-radius: 8px; padding: 6px 10px; min-height: 22px;
}
QComboBox:hover, QLineEdit:hover { border-color: #7aa2ff; }
QComboBox QAbstractItemView { background: #1a2030; selection-background-color: #34508f; }
QPushButton {
    background: rgba(255,255,255,18); border: 1px solid rgba(255,255,255,40);
    border-radius: 8px; padding: 6px 12px;
}
QPushButton:hover { background: rgba(255,255,255,30); }
QPushButton:disabled { color: #5d6577; }
QPushButton#play {
    font-size: 16pt; font-weight: 700; padding: 14px 48px; border-radius: 12px; border: none;
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #f6c453, stop:1 #e8912d); color: #1b1406;
}
QPushButton#play:hover { background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #ffd46e, stop:1 #f2a043); }
QPushButton#play:disabled { background: #3a3f4b; color: #8a8f9a; }
QPushButton#update {
    background: rgba(91,224,160,0.18); border: 1px solid rgba(91,224,160,0.55);
    color: #bff3d8; border-radius: 8px; padding: 6px 12px;
}
QPushButton#update:hover { background: rgba(91,224,160,0.30); }
"""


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


def run_bg(fn, on_done=None, on_fail=None) -> None:
    """Run fn in a worker thread, then call on_done(result) / on_fail(msg) in the GUI thread."""
    global _bridge
    if _bridge is None:
        _bridge = _Bridge()
    bridge = _bridge

    def work():
        try:
            res = fn()
        except Exception as e:  # noqa: BLE001
            if on_fail:
                msg = str(e)
                bridge.call.emit(lambda: on_fail(msg))
            return
        if on_done:
            bridge.call.emit(lambda: on_done(res))

    _pool.submit(work)


# ---------------------------------------------------------------------------
# Dialogs
# ---------------------------------------------------------------------------

class ServerDialog(QDialog):
    def __init__(self, parent, srv: Server | None = None):
        super().__init__(parent)
        self.setWindowTitle("Server")
        self.name = QLineEdit(srv.name if srv else "")
        self.host = QLineEdit(srv.host if srv else "")
        self.host.setPlaceholderText("e.g. 192.168.178.30")
        self.port = QSpinBox()
        self.port.setRange(1, 65535)
        self.port.setValue(srv.port if srv else 8088)
        form = QFormLayout(self)
        form.addRow("Name", self.name)
        form.addRow("Host / IP", self.host)
        form.addRow("Dispatch port", self.port)
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.accepted.connect(self._ok)
        bb.rejected.connect(self.reject)
        form.addRow(bb)

    def _ok(self):
        if not self.name.text().strip() or not self.host.text().strip():
            QMessageBox.warning(self, "Server", "Name and host are required.")
            return
        self.accept()

    def value(self) -> Server:
        return Server(self.name.text().strip(), self.host.text().strip(), self.port.value())


AUTO_PROTON = "Automatic (dwproton, downloaded if missing)"


class SettingsDialog(QDialog):
    def __init__(self, parent, cfg: Config):
        super().__init__(parent)
        self.cfg = cfg
        self.setWindowTitle("Settings")
        self.setMinimumWidth(600)
        form = QFormLayout(self)

        # Proton: default is automatic (empty value); dwproton is fetched on demand.
        self.proton = QComboBox()
        self.proton.setEditable(True)
        self.proton.addItem(AUTO_PROTON)
        self.proton.addItems(list(runner.PROTON_CHOICES) + [str(p) for p in runner.installed_protons()])
        self.proton.setCurrentText(cfg.get("proton") or AUTO_PROTON)
        prow = QWidget()
        ph = QHBoxLayout(prow)
        ph.setContentsMargins(0, 0, 0, 0)
        ph.addWidget(self.proton, 1)
        self.dl_proton = QPushButton("Download now")
        self.dl_proton.clicked.connect(self._download_proton)
        ph.addWidget(self.dl_proton)
        form.addRow("Proton", prow)
        self.proton_status = QLabel("", objectName="muted")
        form.addRow("", self.proton_status)

        self.prefix = QLineEdit(str(cfg.prefix))
        form.addRow("Wine prefix", self._with_browse(self.prefix, folder=True))

        self.patch_source = QComboBox()
        self.patch_source.addItems(["release", "file"])
        self.patch_source.setCurrentText(cfg.get("patch_source"))
        form.addRow("Patch source", self.patch_source)
        self.patch_file = QLineEdit(cfg.get("patch_file"))
        self.patch_file.setPlaceholderText("own ext.dll (only for patch source 'file')")
        form.addRow("Patch file", self._with_browse(self.patch_file, folder=False))

        self.background = QLineEdit(cfg.get("background"))
        self.background.setPlaceholderText("optional background image")
        form.addRow("Background", self._with_browse(self.background, folder=False))

        adv = QWidget()
        ah = QHBoxLayout(adv)
        ah.setContentsMargins(0, 0, 0, 0)
        edit_ini = QPushButton("Edit config.ini…")
        edit_ini.clicked.connect(self._edit_ini)
        ah.addWidget(edit_ini)
        open_dir = QPushButton("Open config folder")
        open_dir.clicked.connect(
            lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.cfg.path.parent))))
        ah.addWidget(open_dir)
        ah.addStretch()
        form.addRow("Advanced", adv)

        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        form.addRow(bb)

    def _download_proton(self):
        self.dl_proton.setEnabled(False)
        self.proton_status.setText("Downloading dwproton…")
        run_bg(
            lambda: runner.ensure_dwproton(progress=lambda m: None),
            self._proton_downloaded,
            lambda e: (self.dl_proton.setEnabled(True), self.proton_status.setText(f"Failed: {e}")),
        )

    def _proton_downloaded(self, path):
        self.dl_proton.setEnabled(True)
        self.proton_status.setText(f"Ready: {Path(path).name}")

    def _edit_ini(self):
        self.cfg.save()  # make sure the file reflects current settings before editing
        ConfigEditor(self, self.cfg.path).exec()

    def _with_browse(self, edit: QLineEdit, folder: bool) -> QWidget:
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(edit)
        b = QPushButton("…")
        b.setFixedWidth(36)

        def pick():
            p = (QFileDialog.getExistingDirectory(self, "Select folder", edit.text()) if folder
                 else QFileDialog.getOpenFileName(self, "Select file", edit.text())[0])
            if p:
                edit.setText(p)
        b.clicked.connect(pick)
        h.addWidget(b)
        return w

    def apply(self) -> None:
        proton = self.proton.currentText().strip()
        self.cfg.set("proton", "" if proton == AUTO_PROTON else proton)  # empty = automatic
        self.cfg.set("prefix", self.prefix.text().strip())
        self.cfg.set("patch_source", self.patch_source.currentText())
        self.cfg.set("patch_file", self.patch_file.text().strip())
        self.cfg.set("background", self.background.text().strip())


class ConfigEditor(QDialog):
    """Raw editor for config.ini, for users who want full control."""

    def __init__(self, parent, path):
        super().__init__(parent)
        self.path = path
        self.setWindowTitle("config.ini")
        self.resize(640, 480)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(str(path), objectName="muted"))
        self.edit = QPlainTextEdit(path.read_text(encoding="utf-8") if path.exists() else "")
        self.edit.setStyleSheet("font-family: monospace;")
        lay.addWidget(self.edit)
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.accepted.connect(self._save)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def _save(self):
        import configparser
        text = self.edit.toPlainText()
        cp = configparser.ConfigParser(interpolation=None)
        try:
            cp.read_string(text)
        except configparser.Error as e:
            QMessageBox.warning(self, "config.ini", f"Not valid INI:\n{e}")
            return
        self.path.write_text(text, encoding="utf-8")
        QMessageBox.information(self, "config.ini", "Saved. Reopen Settings or restart to see changes.")
        self.accept()


# ---------------------------------------------------------------------------
# Main window
# ---------------------------------------------------------------------------

class Background(QLabel):
    """Scaled, cropped background image behind the main card."""

    def __init__(self):
        super().__init__()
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


class MainWindow(QMainWindow):
    progress = Signal(str)  # status text from worker threads (e.g. dwproton download)

    def __init__(self, cfg: Config):
        super().__init__()
        self.progress.connect(lambda m: self.play_hint.setText(m))
        self.cfg = cfg
        self.proc: subprocess.Popen | None = None
        self.patch_info: patch.PatchInfo | None = None
        self.setWindowTitle(f"{APP_NAME} {__version__}")
        self.resize(960, 560)

        root = QWidget(objectName="root")
        self.setCentralWidget(root)
        self.bg = Background()
        self.bg.setParent(root)

        outer = QVBoxLayout(root)
        outer.setContentsMargins(28, 24, 28, 24)

        # Header
        head = QHBoxLayout()
        titles = QVBoxLayout()
        titles.addWidget(QLabel(APP_NAME, objectName="title"))
        titles.addWidget(QLabel("Grasscutter private server launcher for Linux", objectName="subtitle"))
        head.addLayout(titles)
        head.addStretch()
        self.update_btn = QPushButton()
        self.update_btn.setObjectName("update")
        self.update_btn.hide()
        self.update_btn.clicked.connect(self.on_update_clicked)
        head.addWidget(self.update_btn, alignment=Qt.AlignTop)
        settings = QPushButton("⚙  Settings")
        settings.clicked.connect(self.open_settings)
        head.addWidget(settings, alignment=Qt.AlignTop)
        outer.addLayout(head)
        outer.addStretch()

        # Card
        card = QFrame(objectName="card")
        grid = QFormLayout(card)
        grid.setContentsMargins(22, 18, 22, 18)
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(12)

        srow = QHBoxLayout()
        self.server_box = QComboBox()
        self.server_box.setMinimumWidth(320)
        self.server_box.currentTextChanged.connect(self.on_server_changed)
        srow.addWidget(self.server_box, 1)
        for text, slot in (("Add", self.add_server), ("Edit", self.edit_server), ("Remove", self.remove_server)):
            b = QPushButton(text)
            b.clicked.connect(slot)
            srow.addWidget(b)
        grid.addRow("Server", srow)
        self.status = QLabel("…", objectName="muted")
        grid.addRow("", self.status)

        grow = QHBoxLayout()
        self.game_dir = QLineEdit(str(cfg.game_dir or ""))
        self.game_dir.setPlaceholderText("folder that contains GenshinImpact.exe")
        self.game_dir.editingFinished.connect(self.on_game_dir_changed)
        grow.addWidget(self.game_dir, 1)
        browse = QPushButton("Browse")
        browse.clicked.connect(self.pick_game_dir)
        grow.addWidget(browse)
        grid.addRow("Game", grow)
        self.game_state = QLabel("", objectName="muted")
        grid.addRow("", self.game_state)

        prow = QHBoxLayout()
        self.patch_label = QLabel("checking…", objectName="muted")
        prow.addWidget(self.patch_label, 1)
        self.patch_link = QPushButton("Source")
        self.patch_link.clicked.connect(
            lambda: QDesktopServices.openUrl(QUrl(self.patch_info.url if self.patch_info and self.patch_info.url
                                                  else f"https://github.com/{PATCH_REPO}")))
        prow.addWidget(self.patch_link)
        upd = QPushButton("Update")
        upd.clicked.connect(lambda: self.load_patch(online=True))
        prow.addWidget(upd)
        grid.addRow("Patch", prow)

        bottom = QHBoxLayout()
        bottom.addWidget(card, 1)
        bottom.addSpacing(24)
        play_col = QVBoxLayout()
        play_col.addStretch()
        self.play = QPushButton("▶  PLAY", objectName="play")
        self.play.clicked.connect(self.start_game)
        play_col.addWidget(self.play)
        self.play_hint = QLabel("", objectName="muted")
        self.play_hint.setAlignment(Qt.AlignCenter)
        play_col.addWidget(self.play_hint)
        bottom.addLayout(play_col)
        outer.addLayout(bottom)

        self.bg.set_image(cfg.get("background"))
        self.reload_servers()
        self.refresh_game_state()
        self.recover_crashed_session()
        self.load_patch(online=True)

        self.update_info: updater.Update | None = None
        run_bg(updater.check, self._on_update_check)
        if updater.running_appimage() and not updater.desktop_integrated():
            run_bg(lambda: (updater.integrate_desktop(), None)[1])

        self.status_timer = QTimer(self, interval=10_000, timeout=self.refresh_status)
        self.status_timer.start()
        self.proc_timer = QTimer(self, interval=1_000, timeout=self.poll_game)

    # -- self update -------------------------------------------------------------
    def _on_update_check(self, up):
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
        if QMessageBox.question(self, APP_NAME,
                                f"Download and install GCLauncher v{up.version}?\n"
                                "The launcher will replace itself and ask you to restart."
                                ) != QMessageBox.Yes:
            return
        self.update_btn.setEnabled(False)
        self.update_btn.setText("Updating…")
        run_bg(lambda: updater.apply_appimage_update(up), self._update_done, self._update_failed)

    def _update_done(self, _path):
        QMessageBox.information(self, APP_NAME, "Update installed. Please restart GCLauncher.")
        self.update_btn.setText("Restart to apply")

    def _update_failed(self, msg):
        self.update_btn.setEnabled(True)
        self.update_btn.setText("⬆  Update")
        QMessageBox.warning(self, APP_NAME, f"Update failed: {msg}")

    # -- layout ----------------------------------------------------------------
    def resizeEvent(self, e):  # noqa: N802
        self.bg.setGeometry(self.centralWidget().rect())
        self.bg.lower()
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
        self.server_box.blockSignals(False)
        self.on_server_changed(self.server_box.currentText())

    def current_server(self) -> Server | None:
        return self.cfg.server(self.server_box.currentText())

    def on_server_changed(self, name: str):
        if name:
            self.cfg.set("active_server", name)
            self.cfg.save()
        self.refresh_status()
        self.update_play_state()

    def add_server(self):
        dlg = ServerDialog(self)
        if dlg.exec():
            srv = dlg.value()
            self.cfg.save_server(srv)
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
            self.cfg.save()
            self.reload_servers(select=new.name)

    def remove_server(self):
        srv = self.current_server()
        if srv and QMessageBox.question(self, "Remove server", f"Remove '{srv.name}'?") == QMessageBox.Yes:
            self.cfg.remove_server(srv.name)
            self.cfg.save()
            self.reload_servers()

    @Slot()
    def refresh_status(self):
        srv = self.current_server()
        if not srv:
            self.status.setText("Add a server to get started.")
            return
        name = srv.name
        run_bg(lambda: server.probe(srv), lambda st: self._show_status(name, st))

    def _show_status(self, name: str, st: server.Status):
        if name != self.server_box.currentText():
            return
        color = "#5fd38d" if st.online else "#ef6b6b"
        self.status.setText(f'<span style="color:{color}">●</span> {st.describe()}')
        self.server_version = st.version if st.online else ""
        self.refresh_game_state()

    # -- game folder -------------------------------------------------------------
    def pick_game_dir(self):
        d = QFileDialog.getExistingDirectory(self, "Game folder", self.game_dir.text())
        if d:
            self.game_dir.setText(d)
            self.on_game_dir_changed()

    def on_game_dir_changed(self):
        self.cfg.set("game_dir", self.game_dir.text().strip())
        self.cfg.save()
        self.refresh_game_state()

    def refresh_game_state(self):
        exe = patch.find_game_exe(self.cfg.game_dir)
        if exe:
            ver = patch.game_version(self.cfg.game_dir)
            text = f"✔ {exe.name} found"
            if ver:
                text += f" · version {ver}"
                srv_ver = getattr(self, "server_version", "")
                if srv_ver and srv_ver != ver:
                    text += (f'  <span style="color:#f5c35b">⚠ server runs {srv_ver}; '
                             "versions must match</span>")
            self.game_state.setText(text)
        elif self.cfg.game_dir:
            self.game_state.setText("✘ no GenshinImpact.exe / YuanShen.exe in this folder")
        else:
            self.game_state.setText("")
        self.update_play_state()

    def recover_crashed_session(self):
        gd = self.cfg.game_dir
        if gd and patch.is_applied(gd):
            patch.restore(gd)
            self.play_hint.setText("Restored original files from an interrupted session.")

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
            self.patch_label.setText("no patch available")
        self.update_play_state()

    def _patch_failed(self, msg: str):
        self.patch_info = None
        hint = "  — build ext.dll (see docs/build-patch.md) and set it under Settings → Patch"
        self.patch_label.setText(f"✘ {msg}{hint if self.cfg.get('patch_source') == 'release' else ''}")
        self.update_play_state()

    # -- play --------------------------------------------------------------------
    def update_play_state(self):
        if self.proc:
            return
        ok = bool(self.current_server() and patch.find_game_exe(self.cfg.game_dir) and self.patch_info)
        if not runner.umu_run():
            ok = False
            self.play_hint.setText("umu-run not found")
        self.play.setEnabled(ok)

    def start_game(self):
        srv, gd = self.current_server(), self.cfg.game_dir
        exe = patch.find_game_exe(gd)
        if not (srv and gd and exe and self.patch_info):
            return
        self.play.setEnabled(False)
        self.play.setText("STARTING…")
        # Resolve Proton (may download dwproton on first run) off the GUI thread.
        chosen = self.cfg.get("proton")
        run_bg(
            lambda: chosen or runner.ensure_dwproton(progress=self.progress.emit),
            lambda proton: self._do_launch(srv, gd, exe, proton),
            self._launch_failed,
        )

    def _do_launch(self, srv, gd, exe, proton):
        try:
            patch.apply(gd, self.patch_info, srv.address)
            self.proc = runner.launch(self.cfg, srv, exe, proton)
        except Exception as e:  # noqa: BLE001
            patch.restore(gd)
            self._launch_failed(str(e))
            return
        self.play.setText("RUNNING")
        self.play_hint.setText(f"Connected to {srv.name} · log: {paths.GAME_LOG}")
        self.proc_timer.start()

    def _launch_failed(self, msg: str):
        self.play.setText("▶  PLAY")
        self.update_play_state()
        QMessageBox.critical(self, APP_NAME, msg)

    def poll_game(self):
        if self.proc and self.proc.poll() is not None:
            code = self.proc.returncode
            self.proc = None
            self.proc_timer.stop()
            restored = patch.restore(self.cfg.game_dir) if self.cfg.game_dir else False
            self.play.setText("▶  PLAY")
            self.play_hint.setText(f"Game exited (code {code})" + (" · original files restored" if restored else ""))
            self.update_play_state()

    def open_settings(self):
        dlg = SettingsDialog(self, self.cfg)
        if dlg.exec():
            dlg.apply()
            self.cfg.save()
        # Reload from disk so raw config.ini edits take effect, then refresh the UI.
        self.cfg = Config()
        self.bg.set_image(self.cfg.get("background"))
        self.game_dir.setText(str(self.cfg.game_dir or ""))
        self.reload_servers()
        self.refresh_game_state()
        self.load_patch(online=False)

    def closeEvent(self, e):  # noqa: N802
        if self.proc and self.proc.poll() is None:
            QMessageBox.information(self, APP_NAME, "The game is still running. Close the game first, "
                                    "so the launcher can restore the original files.")
            e.ignore()
            return
        super().closeEvent(e)


def main() -> int:
    paths.ensure_dirs()
    app = QApplication([])
    app.setApplicationName(APP_NAME)
    app.setDesktopFileName("gclauncher")
    if paths.ICON.is_file():
        app.setWindowIcon(QIcon(str(paths.ICON)))
    app.setFont(QFont(app.font().family(), 10))
    app.setStyleSheet(STYLE)
    win = MainWindow(Config())
    win.show()
    return app.exec()
