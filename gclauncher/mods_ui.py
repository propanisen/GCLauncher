"""The Mods window: browse GameBanana and manage the mods in the 3DMigoto Mods folder."""

from __future__ import annotations

import html
import threading
import time
from pathlib import Path

from PySide6.QtCore import QObject, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QCursor, QFont, QFontMetrics, QIcon, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit,
    QListView, QListWidget, QListWidgetItem, QMenu, QMessageBox, QPushButton, QStackedWidget,
    QStyle, QStyledItemDelegate, QToolButton, QVBoxLayout, QWidget,
)

from . import mods
from .config import Config
from .i18n import N_, tr
from .ui import INK, MUTED, ProgressRow, accent_colors, open_path, open_url, run_bg, svg_icon

SORT_NAMES = {
    "newest": N_("New"),
    "updated": N_("Updated"),
    "liked": N_("Most liked"),
    "downloaded": N_("Most downloaded"),
    "viewed": N_("Most viewed"),
}
PERIOD_NAMES = {
    "today": N_("Today"), "week": N_("This week"), "month": N_("This month"), "alltime": N_("All time"),
}
THUMB = QSize(220, 124)  # smallest tile picture; tiles grow to fill the width
PICTURE = QSize(400, 225)  # pictures are kept at this size, so bigger tiles stay sharp
BIG = QSize(640, 360)  # pictures of the best-of cards and the detail view
ROW_THUMB = QSize(128, 72)  # pictures in the Installed list
CARD_TEXT = 62  # height of the text under a tile picture
FEATURED_H = 150


def ago(ts: int, now: float | None = None) -> str:
    """How long ago a unix time was, short: "5 min", "3 h", "2 d", "4 mo", "1 y"."""
    if not ts:
        return ""
    s = max(0, int((now or time.time()) - ts))
    if s < 3600:
        return tr("{n} min ago").format(n=max(1, s // 60))
    if s < 86400:
        return tr("{n} h ago").format(n=s // 3600)
    if s < 30 * 86400:
        return tr("{n} d ago").format(n=s // 86400)
    if s < 365 * 86400:
        return tr("{n} mo ago").format(n=s // (30 * 86400))
    return tr("{n} y ago").format(n=s // (365 * 86400))


def _short(n: int) -> str:
    return f"{n / 1e6:.1f}M" if n >= 1e6 else f"{n / 1e3:.1f}k" if n >= 1e4 else str(n)


def _cover(p: QPainter, pm: QPixmap | None, rect: QRect) -> None:
    """Draw pm cut to fill rect, centred; a dim placeholder without a picture."""
    if pm is None or pm.isNull():
        p.fillRect(rect, QColor(255, 255, 255, 10))
        return
    scaled = pm.scaled(rect.size(), Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
    sx, sy = (scaled.width() - rect.width()) // 2, (scaled.height() - rect.height()) // 2
    p.drawPixmap(rect, scaled, QRect(sx, sy, rect.width(), rect.height()))


def _badge(p: QPainter, x: int, y: int, text: str, icon: QPixmap | None = None,
           bg: QColor = QColor(8, 10, 26, 200), fg: QColor = QColor(INK)) -> int:
    """A small rounded label at x, y; returns its width."""
    f = QFont(p.font())
    f.setPointSizeF(max(7.0, f.pointSizeF() - 1.5))
    f.setBold(True)
    p.setFont(f)
    fm = QFontMetrics(f)
    pad, ic = 7, (14 if icon is not None else 0)
    w = fm.horizontalAdvance(text) + pad * 2 + (ic + 4 if ic else 0)
    h = fm.height() + 6
    path = QPainterPath()
    path.addRoundedRect(QRectF(x, y, w, h), h / 2, h / 2)
    p.fillPath(path, bg)
    tx = x + pad
    if ic:
        p.drawPixmap(QRect(tx, y + (h - ic) // 2, ic, ic), icon)
        tx += ic + 4
    p.setPen(fg)
    p.drawText(QRect(tx, y, w, h), Qt.AlignVCenter | Qt.AlignLeft, text)
    return w


class CardDelegate(QStyledItemDelegate):
    """Paints a mod tile: picture with section and 18+ badges, name, author, age, likes, views."""

    def __init__(self, parent, accent: str, icons: dict[str, QPixmap]):
        super().__init__(parent)
        self.accent = QColor(accent)
        self.icons = icons  # section icon by URL, filled as they arrive

    def paint(self, p: QPainter, opt, index):
        m: mods.OnlineMod = index.data(Qt.UserRole)
        if m is None:
            return
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        r = opt.rect.adjusted(5, 5, -5, -5)
        hover = bool(opt.state & QStyle.State_MouseOver)
        selected = bool(opt.state & QStyle.State_Selected)
        card = QPainterPath()
        card.addRoundedRect(QRectF(r), 12, 12)
        p.fillPath(card, QColor(255, 255, 255, 26 if hover or selected else 13))
        img = QRect(r.x(), r.y(), r.width(), r.height() - CARD_TEXT)
        p.setClipPath(card)
        icon = index.data(Qt.DecorationRole)
        _cover(p, icon.pixmap(PICTURE) if isinstance(icon, QIcon) else None, img)
        p.setClipping(False)
        if m.category:
            _badge(p, img.x() + 8, img.bottom() - 26, tr(m.category), self.icons.get(m.category_icon))
        if m.mature:
            _badge(p, img.x() + 8, img.y() + 8, "18+", bg=QColor(214, 64, 82, 230), fg=QColor("#ffffff"))
        # text
        f = QFont(opt.font)
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor(INK))
        tr_ = QRect(r.x() + 10, img.bottom() + 6, r.width() - 20, 20)
        p.drawText(tr_, Qt.AlignLeft | Qt.AlignVCenter, QFontMetrics(f).elidedText(m.name, Qt.ElideRight, tr_.width()))
        f2 = QFont(opt.font)
        f2.setPointSizeF(max(7.5, f2.pointSizeF() - 1))
        p.setFont(f2)
        p.setPen(QColor(MUTED))
        line = QRect(r.x() + 10, tr_.bottom() + 2, r.width() - 20, 18)
        stats = f"♥ {_short(m.likes)}" + (f"   👁 {_short(m.views)}" if m.views else "")
        sw = QFontMetrics(f2).horizontalAdvance(stats)
        p.drawText(line, Qt.AlignRight | Qt.AlignVCenter, stats)
        left = "  ·  ".join(x for x in (m.author, ago(m.updated or m.added)) if x)
        p.drawText(QRect(line.x(), line.y(), line.width() - sw - 10, line.height()), Qt.AlignLeft | Qt.AlignVCenter,
                   QFontMetrics(f2).elidedText(left, Qt.ElideRight, line.width() - sw - 10))
        if selected:
            p.setPen(self.accent)
            p.drawPath(card)
        p.restore()

    def sizeHint(self, opt, index):  # noqa: N802
        return index.data(Qt.SizeHintRole) or QSize(THUMB.width(), THUMB.height() + CARD_TEXT)


class SectionDelegate(QStyledItemDelegate):
    """A section in the sidebar: icon, name and the number of mods on the right."""

    def __init__(self, parent, accent: str, icons: dict[str, QPixmap]):
        super().__init__(parent)
        self.accent = QColor(accent)
        self.icons = icons

    def paint(self, p: QPainter, opt, index):
        cat: mods.Category | None = index.data(Qt.UserRole)
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        r = opt.rect.adjusted(2, 2, -2, -2)
        selected = bool(opt.state & QStyle.State_Selected)
        hover = bool(opt.state & QStyle.State_MouseOver)
        if selected or hover:
            path = QPainterPath()
            path.addRoundedRect(QRectF(r), 8, 8)
            c = QColor(self.accent)
            c.setAlpha(45 if selected else 18)
            p.fillPath(path, c)
        x = r.x() + 10
        icon = self.icons.get(cat.icon) if cat else None
        if icon is not None:
            p.drawPixmap(QRect(x, r.center().y() - 9, 18, 18), icon)
        elif cat is None:
            p.drawPixmap(QRect(x, r.center().y() - 9, 18, 18), svg_icon("layers", INK).pixmap(18, 18))
        x += 26
        f = QFont(opt.font)
        f.setBold(selected)
        p.setFont(f)
        p.setPen(QColor("#ffffff" if selected else INK))
        count = _short(cat.count) if cat else ""
        cw = QFontMetrics(f).horizontalAdvance(count) + 10
        p.drawText(QRect(x, r.y(), r.right() - x - cw, r.height()), Qt.AlignVCenter | Qt.AlignLeft,
                   tr(cat.name) if cat else tr("All mods"))
        p.setPen(QColor(MUTED))
        p.drawText(QRect(r.right() - cw, r.y(), cw - 8, r.height()), Qt.AlignVCenter | Qt.AlignRight, count)
        p.restore()

    def sizeHint(self, opt, index):  # noqa: N802
        return QSize(180, 34)


class InstalledDelegate(QStyledItemDelegate):
    """Paints an installed mod: picture, on/off badge, name, author and a switch to turn it on/off."""

    toggled = Signal(object)  # the QListWidgetItem whose switch was clicked

    def __init__(self, parent, accent: str):
        super().__init__(parent)
        self.accent = QColor(accent)

    @staticmethod
    def switch_rect(r: QRect) -> QRect:
        return QRect(r.right() - 50, r.bottom() - 34, 40, 22)

    def paint(self, p: QPainter, opt, index):
        m: mods.InstalledMod = index.data(Qt.UserRole)
        if m is None:
            return
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        r = opt.rect.adjusted(5, 5, -5, -5)
        hover = bool(opt.state & QStyle.State_MouseOver)
        selected = bool(opt.state & QStyle.State_Selected)
        card = QPainterPath()
        card.addRoundedRect(QRectF(r), 12, 12)
        p.fillPath(card, QColor(255, 255, 255, 26 if hover or selected else 13))
        img = QRect(r.x(), r.y(), r.width(), r.height() - CARD_TEXT)
        p.setClipPath(card)
        icon = index.data(Qt.DecorationRole)
        _cover(p, icon.pixmap(PICTURE) if isinstance(icon, QIcon) else None, img)
        if not m.enabled:
            p.fillRect(img, QColor(8, 10, 26, 150))
        p.setClipping(False)
        if m.enabled:
            _badge(p, img.x() + 8, img.y() + 8, tr("Active"), bg=QColor(46, 160, 104, 230), fg=QColor("#ffffff"))
        else:
            _badge(p, img.x() + 8, img.y() + 8, tr("Off"), bg=QColor(90, 96, 128, 230), fg=QColor("#ffffff"))
        sw = self.switch_rect(r)
        f = QFont(opt.font)
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor(INK if m.enabled else MUTED))
        title = QRect(r.x() + 10, img.bottom() + 6, sw.x() - r.x() - 18, 20)
        p.drawText(title, Qt.AlignLeft | Qt.AlignVCenter, QFontMetrics(f).elidedText(m.name, Qt.ElideRight, title.width()))
        f2 = QFont(opt.font)
        f2.setPointSizeF(max(7.5, f2.pointSizeF() - 1))
        p.setFont(f2)
        p.setPen(QColor(MUTED))
        author = (m.info.get("submitter") or {}).get("name") or m.key
        sub = QRect(title.x(), title.bottom() + 2, title.width(), 18)
        p.drawText(sub, Qt.AlignLeft | Qt.AlignVCenter,
                   QFontMetrics(f2).elidedText(tr("by {name}").format(name=author) if (m.info.get("submitter") or {}).get("name")
                                               else author, Qt.ElideRight, sub.width()))
        # switch
        track = QPainterPath()
        track.addRoundedRect(QRectF(sw), sw.height() / 2, sw.height() / 2)
        p.fillPath(track, self.accent if m.enabled else QColor(255, 255, 255, 40))
        knob = sw.height() - 6
        kx = sw.right() - knob - 3 if m.enabled else sw.x() + 3
        p.setBrush(QColor("#ffffff"))
        p.setPen(Qt.NoPen)
        p.drawEllipse(QRect(kx, sw.y() + 3, knob, knob))
        if selected:
            p.setBrush(Qt.NoBrush)
            p.setPen(self.accent)
            p.drawPath(card)
        p.restore()

    def editorEvent(self, event, model, opt, index):  # noqa: N802
        from PySide6.QtCore import QEvent
        if event.type() == QEvent.MouseButtonRelease and event.button() == Qt.LeftButton:
            r = opt.rect.adjusted(5, 5, -5, -5)
            if self.switch_rect(r).adjusted(-6, -6, 6, 6).contains(event.position().toPoint()):
                self.toggled.emit(index)
                return True
        return super().editorEvent(event, model, opt, index)

    def sizeHint(self, opt, index):  # noqa: N802
        return index.data(Qt.SizeHintRole) or QSize(THUMB.width(), THUMB.height() + CARD_TEXT)


class FeaturedCard(QWidget):
    """A big best-of tile: the picture with name, author and likes over a dark fade."""

    clicked = Signal(object)

    def __init__(self, accent: str, parent=None):
        super().__init__(parent)
        self.accent = QColor(accent)
        self.mod: mods.OnlineMod | None = None
        self.pm: QPixmap | None = None
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(FEATURED_H)
        self.setAttribute(Qt.WA_Hover)

    def show_mod(self, m: mods.OnlineMod | None):
        self.mod, self.pm = m, None
        self.setVisible(m is not None)
        self.setToolTip(f"{m.name}\n{tr('by {name}').format(name=m.author)}" if m else "")
        self.update()

    def set_picture(self, pm: QPixmap | None):
        self.pm = pm
        self.update()

    def mousePressEvent(self, e):  # noqa: N802
        if self.mod and e.button() == Qt.LeftButton:
            self.clicked.emit(self.mod)

    def paintEvent(self, _e):  # noqa: N802
        if not self.mod:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        r = self.rect().adjusted(1, 1, -1, -1)
        path = QPainterPath()
        path.addRoundedRect(QRectF(r), 14, 14)
        p.setClipPath(path)
        _cover(p, self.pm, r)
        fade = QRect(r.x(), r.bottom() - 70, r.width(), 70)
        from PySide6.QtGui import QLinearGradient
        g = QLinearGradient(0, fade.top(), 0, fade.bottom())
        g.setColorAt(0, QColor(6, 8, 22, 0))
        g.setColorAt(1, QColor(6, 8, 22, 235))
        p.fillRect(fade, g)
        p.setClipping(False)
        if self.mod.period:
            _badge(p, r.x() + 10, r.y() + 10, tr(PERIOD_NAMES.get(self.mod.period, self.mod.period)),
                   bg=QColor(self.accent), fg=QColor(accent_colors(self.accent.name())[3]))
        if self.mod.mature:
            _badge(p, r.right() - 44, r.y() + 10, "18+", bg=QColor(214, 64, 82, 230), fg=QColor("#ffffff"))
        f = QFont(self.font())
        f.setBold(True)
        f.setPointSizeF(f.pointSizeF() + 1.5)
        p.setFont(f)
        p.setPen(QColor("#ffffff"))
        line = QRect(r.x() + 14, r.bottom() - 46, r.width() - 28, 22)
        p.drawText(line, Qt.AlignLeft | Qt.AlignVCenter, QFontMetrics(f).elidedText(self.mod.name, Qt.ElideRight, line.width()))
        f2 = QFont(self.font())
        p.setFont(f2)
        p.setPen(QColor(INK))
        sub = "  ·  ".join(x for x in (self.mod.author, tr(self.mod.category), f"♥ {_short(self.mod.likes)}") if x)
        p.drawText(QRect(line.x(), line.bottom(), line.width(), 20), Qt.AlignLeft | Qt.AlignVCenter,
                   QFontMetrics(f2).elidedText(sub, Qt.ElideRight, line.width()))
        if self.underMouse():
            p.setPen(self.accent)
            p.drawPath(path)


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
        self.setGridSize(QSize(cell, icon.height() + CARD_TEXT + 10))
        for i in range(self.count()):
            self.item(i).setSizeHint(QSize(cell, icon.height() + CARD_TEXT + 10))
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
        self.sections: list[mods.Category] = []
        self.best: dict[str, list[mods.OnlineMod]] = {}
        self.icons: dict[str, QPixmap] = {}  # section icons by URL
        self.accent = accent_colors(cfg.get("accent"))[0]
        self._query = 0  # bumps with every list request; older answers are dropped
        self._detail_query = 0
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setModal(True)
        self.resize(1240, 780)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        panel = QFrame(objectName="panel")
        outer.addWidget(panel)
        v = QVBoxLayout(panel)
        v.setContentsMargins(22, 14, 18, 16)
        v.setSpacing(10)

        top = QHBoxLayout()
        top.addWidget(QLabel(tr("Mods"), objectName="paneltitle"))
        top.addSpacing(18)
        self.tabs = QButtonGroup(self)
        for i, name in enumerate((N_("Discover"), N_("Installed"))):
            b = QPushButton(tr(name), objectName="tab")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setChecked(i == 0)
            self.tabs.addButton(b, i)
            top.addWidget(b)
        top.addStretch()
        # The mod loader in one line; its settings open below on request.
        self.loader_btn = QPushButton(objectName="ghost")
        self.loader_btn.setIcon(svg_icon("gear", INK))
        self.loader_btn.setCursor(Qt.PointingHandCursor)
        self.loader_btn.setToolTip(tr("Mod loader settings"))
        self.loader_btn.clicked.connect(lambda: self._show_loader(not self.loader_box.isVisible()))
        top.addWidget(self.loader_btn)
        close = QToolButton(objectName="close")
        close.setIcon(svg_icon("close", INK))
        close.setIconSize(QSize(20, 20))
        close.setFixedSize(32, 32)
        close.clicked.connect(self.reject)
        self.close_btn = close
        top.addWidget(close)
        v.addLayout(top)

        self.loader_box = QFrame(objectName="loaderbox")
        lb = QVBoxLayout(self.loader_box)
        lb.setContentsMargins(12, 10, 12, 10)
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
        lb.addLayout(loader)
        self.loader_state = QLabel("", objectName="muted")
        self.loader_state.setTextFormat(Qt.RichText)
        self.loader_state.setOpenExternalLinks(True)
        self.loader_state.setWordWrap(True)
        lb.addWidget(self.loader_state)
        self.xxmi = XxmiRow(cfg, self._loader)
        self.xxmi.folder_ready.connect(self._xxmi_ready)
        self.xxmi.busy_changed.connect(self._xxmi_busy)
        lb.addWidget(self.xxmi)
        v.addWidget(self.loader_box)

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
        self._show_loader(not self._loader_ok())
        self.load_sections()
        self.load_best()
        self.load_page(1)

    # -- layout ------------------------------------------------------------------------------
    def _build_browse(self) -> QWidget:
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(14)

        # Sections, like GameBanana's sidebar.
        side = QVBoxLayout()
        side.addWidget(QLabel(tr("Sections"), objectName="section"))
        self.section_list = QListWidget(objectName="sections")
        self.section_list.setItemDelegate(SectionDelegate(self.section_list, self.accent, self.icons))
        self.section_list.setFixedWidth(200)
        self.section_list.setMouseTracking(True)
        self.section_list.currentRowChanged.connect(lambda _r: self.load_page(1))
        side.addWidget(self.section_list, 1)
        self.mature = QCheckBox(tr("Show mature mods"))
        self.mature.setToolTip(tr("Mods that GameBanana marks as mature (nudity, sexual themes, …)"))
        self.mature.setChecked(self.cfg.get("mods_mature") == "1")
        self.mature.toggled.connect(self._mature_changed)
        side.addWidget(self.mature)
        h.addLayout(side)

        main = QVBoxLayout()
        main.setSpacing(10)
        row = QHBoxLayout()
        self.sort = QButtonGroup(self)
        for i, (key, name) in enumerate(SORT_NAMES.items()):
            b = QPushButton(tr(name), objectName="chip")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setProperty("key", key)
            b.setChecked(i == 0)
            self.sort.addButton(b, i)
            row.addWidget(b)
        self.sort.idClicked.connect(lambda _i: self.load_page(1))
        row.addStretch()
        self.search = QLineEdit()
        self.search.setPlaceholderText(tr("Search GameBanana…"))
        self.search.setClearButtonEnabled(True)
        self.search.setMinimumWidth(260)
        self.search.returnPressed.connect(lambda: self.load_page(1))
        self.search.textChanged.connect(lambda t: t or self.load_page(1))
        row.addWidget(self.search)
        main.addLayout(row)

        # Best of today / this week / ...
        self.best_box = QWidget()
        bb = QVBoxLayout(self.best_box)
        bb.setContentsMargins(0, 0, 0, 0)
        bb.setSpacing(6)
        head = QHBoxLayout()
        head.addWidget(QLabel(tr("Best of"), objectName="section"))
        self.period = QButtonGroup(self)
        for i, (key, name) in enumerate(PERIOD_NAMES.items()):
            b = QPushButton(tr(name), objectName="chip")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setProperty("key", key)
            b.setChecked(key == "week")
            self.period.addButton(b, i)
            head.addWidget(b)
        self.period.idClicked.connect(lambda _i: self._show_best())
        head.addStretch()
        bb.addLayout(head)
        cards = QHBoxLayout()
        cards.setSpacing(12)
        self.best_cards = []
        for _ in range(3):
            c = FeaturedCard(self.accent)
            c.clicked.connect(self._show_detail)
            c.hide()
            cards.addWidget(c, 1)
            self.best_cards.append(c)
        bb.addLayout(cards)
        self.best_box.hide()
        main.addWidget(self.best_box)

        self.grid = ModGrid(objectName="modgrid")
        self.grid.setItemDelegate(CardDelegate(self.grid, self.accent, self.icons))
        self.grid.setViewMode(QListView.IconMode)
        self.grid.setResizeMode(QListView.Adjust)
        self.grid.setMovement(QListView.Static)
        self.grid.setSpacing(0)
        self.grid.setMouseTracking(True)
        self.grid.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)  # no jumping columns
        self.grid.setContextMenuPolicy(Qt.CustomContextMenu)
        self.grid.customContextMenuRequested.connect(self._grid_menu)
        self.grid.currentItemChanged.connect(lambda it, _old: it and self._show_detail(it.data(Qt.UserRole)))
        self.grid.itemDoubleClicked.connect(lambda it: self.install_online(it.data(Qt.UserRole)))
        main.addWidget(self.grid, 1)

        nav = QHBoxLayout()
        self.list_state = QLabel("", objectName="muted")
        nav.addWidget(self.list_state, 1)
        self.prev_btn = QPushButton(tr("Previous"))
        self.prev_btn.clicked.connect(lambda: self.load_page(self.page - 1))
        nav.addWidget(self.prev_btn)
        self.page_label = QLabel("")
        nav.addWidget(self.page_label)
        self.next_btn = QPushButton(tr("Next"))
        self.next_btn.clicked.connect(lambda: self.load_page(self.page + 1))
        nav.addWidget(self.next_btn)
        main.addLayout(nav)
        h.addLayout(main, 1)

        # The chosen mod.
        self.detail = QFrame(objectName="detail")
        self.detail.setFixedWidth(300)
        d = QVBoxLayout(self.detail)
        d.setContentsMargins(12, 12, 12, 12)
        d.setSpacing(8)
        self.d_pic = QLabel()
        self.d_pic.setFixedSize(276, 156)
        self.d_pic.setAlignment(Qt.AlignCenter)
        self.d_pic.setObjectName("detailpic")
        d.addWidget(self.d_pic)
        self.d_name = QLabel("", objectName="pagetitle")
        self.d_name.setWordWrap(True)
        d.addWidget(self.d_name)
        self.d_meta = QLabel("", objectName="muted")
        self.d_meta.setWordWrap(True)
        self.d_meta.setTextFormat(Qt.RichText)
        d.addWidget(self.d_meta)
        d.addStretch()
        self.install_btn = QPushButton(tr("Install"), objectName="primary")
        self.install_btn.clicked.connect(lambda: self.install_online(self.chosen))
        d.addWidget(self.install_btn)
        self.open_btn = QPushButton(tr("Open on GameBanana"))
        self.open_btn.clicked.connect(lambda: self.chosen and open_url(self.chosen.url))
        d.addWidget(self.open_btn)
        self.chosen: mods.OnlineMod | None = None
        self.detail.hide()
        h.addWidget(self.detail)
        return w

    def _build_installed(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(10)
        row = QHBoxLayout()
        self.installed_filter = QLineEdit()
        self.installed_filter.setPlaceholderText(tr("Filter installed mods…"))
        self.installed_filter.setClearButtonEnabled(True)
        self.installed_filter.setMinimumWidth(260)
        self.installed_filter.textChanged.connect(self._filter_installed)
        row.addWidget(self.installed_filter)
        self.installed_state = QLabel("", objectName="muted")
        row.addWidget(self.installed_state)
        row.addStretch()
        for icon, text, tip, slot in (
                ("plus", N_("Install from archive…"), N_("A .zip, .7z or .rar from any source"), self.install_archive),
                ("folder", N_("Install from folder…"), N_("A mod folder you unpacked yourself"), self.install_folder),
                ("folder", N_("Open Mods folder"), "", self._open_mods_folder)):
            b = QPushButton(tr(text), objectName="chip")
            b.setIcon(svg_icon(icon, INK))
            b.setCursor(Qt.PointingHandCursor)
            if tip:
                b.setToolTip(tr(tip))
            b.clicked.connect(slot)
            row.addWidget(b)
        v.addLayout(row)
        self.installed_list = ModGrid(objectName="modgrid")
        self.installed_delegate = InstalledDelegate(self.installed_list, self.accent)
        self.installed_delegate.toggled.connect(lambda idx: self._toggle(self.installed_list.item(idx.row())))
        self.installed_list.setItemDelegate(self.installed_delegate)
        self.installed_list.setViewMode(QListView.IconMode)
        self.installed_list.setResizeMode(QListView.Adjust)
        self.installed_list.setMovement(QListView.Static)
        self.installed_list.setSpacing(0)
        self.installed_list.setMouseTracking(True)
        self.installed_list.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)
        self.installed_list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.installed_list.customContextMenuRequested.connect(self._installed_menu)
        self.installed_list.itemDoubleClicked.connect(self._toggle)
        v.addWidget(self.installed_list, 1)
        self.installed_empty = QLabel(tr("No mods installed yet. Find some under Discover, or install one "
                                         "from an archive or folder."), objectName="muted")
        self.installed_empty.setAlignment(Qt.AlignCenter)
        self.installed_empty.hide()
        v.addWidget(self.installed_empty, 1)
        v.addWidget(QLabel(tr("A mod that is off stays in the folder as DISABLED_<name> and the mod loader "
                              "skips it. Right-click a mod for more."), objectName="muted"))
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
        if hasattr(self, "loader_box"):
            self._show_loader(self.loader_box.isVisible())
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

    def _show_loader(self, show: bool):
        self.loader_box.setVisible(show)
        mark = "✓ " if self._loader_ok() else "⚠ "
        self.loader_btn.setText(mark + tr("Mod loader") + ("  ▴" if show else "  ▾"))

    def _loader_ok(self) -> bool:
        text = self._loader()
        return bool(text) and Path(text).expanduser().is_dir() and mods.loader_root(text) is not None

    def _mature_changed(self, on: bool):
        self.cfg.set("mods_mature", "1" if on else "0")
        self.cfg.save()
        self.load_best()
        self.load_page(1)

    def _section(self) -> mods.Category | None:
        it = self.section_list.currentItem()
        return it.data(Qt.UserRole) if it else None

    def _fetch_icon(self, url: str, then=None):
        if not url or url in self.icons:
            return

        def show(data):
            pm = QPixmap()
            if pm.loadFromData(data):
                self.icons[url] = pm.scaled(36, 36, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                self.section_list.viewport().update()
                self.grid.viewport().update()
        run_bg(lambda: mods.fetch_image(url), show, lambda _m: None, owner=self)

    def load_sections(self):
        def show(found):
            self.sections = found
            self.section_list.blockSignals(True)
            self.section_list.clear()
            for cat in [None, *found]:
                it = QListWidgetItem()
                it.setData(Qt.UserRole, cat)
                self.section_list.addItem(it)
            self.section_list.setCurrentRow(0)
            self.section_list.blockSignals(False)
            for cat in found:
                self._fetch_icon(cat.icon)
        run_bg(mods.categories, show, lambda _m: None, owner=self)

    def load_best(self):
        mature = self.mature.isChecked()

        def show(best):
            self.best = best
            self._show_best()
        run_bg(lambda: mods.top(mature), show, lambda _m: None, owner=self)

    def _show_best(self):
        b = self.period.checkedButton()
        key = b.property("key") if b else "week"
        # Fill up to three tiles from the chosen period and then the longer ones.
        order = mods.PERIODS[mods.PERIODS.index(key):] if key in mods.PERIODS else mods.PERIODS
        picked: list[mods.OnlineMod] = []
        for period in order:
            for m in self.best.get(period, []):
                if len(picked) < 3 and all(m.id != x.id for x in picked):
                    picked.append(m)
        for card, m in zip(self.best_cards, picked + [None] * 3):
            card.show_mod(m)
            if m and m.image:
                run_bg(lambda u=m.image: mods.fetch_image(u),
                       lambda data, c=card, mod=m: c.mod is mod and c.set_picture(_picture(data, BIG)),
                       lambda _m: None, owner=self)
        self._best_visible()

    def _best_visible(self):
        self.best_box.setVisible(bool(self.best) and self.page == 1 and not self.search.text().strip()
                                 and self._section() is None)

    def load_page(self, page: int):
        page = max(1, page)
        self._query += 1
        query = self._query
        self.list_state.setText(tr("Loading…"))
        self.prev_btn.setEnabled(False)
        self.next_btn.setEnabled(False)
        b = self.sort.checkedButton()
        sort = b.property("key") if b else "newest"
        search, mature = self.search.text(), self.mature.isChecked()
        cat = self._section()
        cat_id, cat_name = (cat.id, cat.name) if cat else (0, "")

        def show(result):
            if query != self._query:
                return
            found, more, hidden = result
            self.page, self.more, self.online = page, more, found
            self.grid.clear()
            for m in found:
                it = QListWidgetItem()
                it.setData(Qt.UserRole, m)
                it.setToolTip(f"{m.name}\n{tr(m.category)}\n{tr('by {name}').format(name=m.author)}")
                self.grid.addItem(it)
                self._fetch_icon(m.category_icon)
            self.grid.fit()
            self.grid.scrollToTop()
            self.page_label.setText(tr("Page {n}").format(n=page))
            self.prev_btn.setEnabled(page > 1)
            self.next_btn.setEnabled(more)
            state = "" if found else tr("Nothing found on this page.")
            if hidden:
                state = (state + "  " if state else "") + tr("{n} mature mods hidden.").format(n=hidden)
            self.list_state.setText(state)
            self._best_visible()
            self._load_thumbs(query, found)

        def fail(msg):
            if query == self._query:
                self.list_state.setText(tr("GameBanana could not be reached: {msg}").format(msg=msg))
                self.prev_btn.setEnabled(self.page > 1)
        run_bg(lambda: mods.browse(page, sort, search, mature, cat_id, cat_name), show, fail, owner=self)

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

    def _show_detail(self, m: mods.OnlineMod | None):
        self.chosen = m
        self.detail.setVisible(m is not None)
        if not m:
            return
        self.d_name.setText(m.name)
        lines = [tr("by {name}").format(name=html.escape(m.author))]
        if m.category:
            lines.append(html.escape(tr(m.category)))
        if m.added:
            lines.append(tr("Added {when}").format(when=ago(m.added)))
        if m.updated and m.updated != m.added:
            lines.append(tr("Updated {when}").format(when=ago(m.updated)))
        stats = f"♥ {_short(m.likes)}" + (f"   👁 {_short(m.views)}" if m.views else "")
        lines.append(stats)
        if m.mature:
            lines.append('<span style="color:#ff8a98">' + tr("Marked as mature on GameBanana") + "</span>")
        self.d_meta.setText("<br>".join(lines))
        self.d_pic.clear()
        self._detail_query += 1
        q = self._detail_query
        url = m.big_image or m.image
        if url:
            def show(data):
                if q == self._detail_query:
                    pm = _picture(data, QSize(552, 312))
                    if pm:
                        self.d_pic.setPixmap(pm.scaled(self.d_pic.size(), Qt.KeepAspectRatio,
                                                       Qt.SmoothTransformation))
            run_bg(lambda: mods.fetch_image(url), show, lambda _m: None, owner=self)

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
        for w in (self.close_btn, self.loader, self.pick_btn, self.stack, self.loader_btn, *self.tabs.buttons()):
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
        if not hasattr(self, "installed_list"):
            return
        self.installed_list.clear()
        found = mods.installed(self._loader())
        for m in found:
            it = QListWidgetItem()
            it.setData(Qt.UserRole, m)
            it.setToolTip(f"{m.name}\n{m.folder}")
            self.installed_list.addItem(it)
        self.installed_list.fit()
        self._filter_installed()
        self._installed_pictures(found)

    def _filter_installed(self, *_):
        text = self.installed_filter.text().strip().lower()
        total = on = shown = 0
        for i in range(self.installed_list.count()):
            it = self.installed_list.item(i)
            m: mods.InstalledMod = it.data(Qt.UserRole)
            total += 1
            on += m.enabled
            hide = bool(text) and text not in m.name.lower() and text not in m.key.lower()
            it.setHidden(hide)
            shown += not hide
        text = tr("1 mod, {on} on") if total == 1 else tr("{n} mods, {on} on")
        self.installed_state.setText(text.format(n=total, on=on))
        self.installed_list.setVisible(total > 0)
        self.installed_empty.setVisible(total == 0)
        tab = self.tabs.button(1)
        tab.setText(tr("Installed") + (f"  {total}" if total else ""))

    def _installed_pictures(self, found: list[mods.InstalledMod]):
        self._pictures = getattr(self, "_pictures", 0) + 1
        run_id, todo = self._pictures, list(enumerate(found))

        def next_one():
            if not todo or run_id != self._pictures:
                return
            i, m = todo.pop(0)

            def show(data):
                if run_id == self._pictures and data and i < self.installed_list.count():
                    pm = _picture(data, PICTURE)
                    if pm:
                        self.installed_list.item(i).setIcon(QIcon(pm))
                next_one()
            run_bg(lambda: mods.preview(m), show, lambda _m: next_one(), owner=self)
        next_one()

    def _toggle(self, it: QListWidgetItem | None):
        if it is None:
            return
        m: mods.InstalledMod = it.data(Qt.UserRole)
        try:
            new = mods.set_enabled(m, not m.enabled)
        except (OSError, mods.ModError) as e:
            QMessageBox.warning(self, tr("Mods"), str(e))
            self.refresh_installed()
            return
        it.setData(Qt.UserRole, new)
        self._filter_installed()

    def _installed_menu(self, pos):
        it = self.installed_list.itemAt(pos)
        if not it:
            return
        m: mods.InstalledMod = it.data(Qt.UserRole)
        menu = QMenu(self)
        menu.addAction(tr("Turn off") if m.enabled else tr("Turn on"), lambda: self._toggle(it))
        menu.addAction(tr("Open folder"), lambda: open_path(m.folder))
        if m.info.get("url"):
            menu.addAction(tr("Open on GameBanana"), lambda: open_url(m.info["url"]))
        menu.addSeparator()
        menu.addAction(tr("Remove"), lambda: self.remove_mod(m))
        menu.exec(self.installed_list.viewport().mapToGlobal(pos))

    def remove_selected(self):
        it = self.installed_list.currentItem()
        if it:
            self.remove_mod(it.data(Qt.UserRole))

    def remove_mod(self, m: mods.InstalledMod):
        if QMessageBox.question(self, tr("Mods"), tr("Delete the mod {name} and its folder?").format(
                name=m.name)) != QMessageBox.Yes:
            return
        try:
            mods.remove(m)
        except OSError as e:
            QMessageBox.warning(self, tr("Mods"), str(e))
        self.refresh_installed()
