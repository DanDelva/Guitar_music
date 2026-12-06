"""Componentes visuales reutilizables: tarjetas, zona de arrastrar y soltar, forma de onda."""
from pathlib import Path

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import (QFrame, QGraphicsDropShadowEffect, QHBoxLayout, QLabel, QPushButton,
                               QVBoxLayout, QWidget)

from . import theme
from .icons import icon

SECTION_COLORS = {"intro": "#5b6bd6", "verse": "#3aa17e", "chorus": "#e0567a", "bridge": "#c78b2c",
                  "outro": "#7a5bd6"}


class Card(QFrame):
    """Tarjeta flotante con sombra suave."""

    def __init__(self, title=None, parent=None):
        super().__init__(parent)
        self.setObjectName("card")
        sh = QGraphicsDropShadowEffect(self)
        sh.setBlurRadius(28)
        sh.setOffset(0, 6)
        sh.setColor(QColor(0, 0, 0, 120))
        self.setGraphicsEffect(sh)
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(16, 14, 16, 14)
        self.lay.setSpacing(8)
        if title:
            t = QLabel(title)
            t.setObjectName("cardTitle")
            self.lay.addWidget(t)


def tool_button(text, icon_name, tip=None, checkable=False, primary=False):
    b = QPushButton(icon(icon_name), f" {text}" if text else "")
    if primary:
        b.setObjectName("primary")
    b.setCheckable(checkable)
    if tip:
        b.setToolTip(tip)
    b.setCursor(Qt.PointingHandCursor)
    return b


class DropArea(QFrame):
    """Zona para arrastrar y soltar archivos de audio (o hacer clic para buscarlos)."""
    file_dropped = Signal(str)
    clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptDrops(True)
        self.setMinimumHeight(120)
        self.setCursor(Qt.PointingHandCursor)
        self._hover = False
        lay = QVBoxLayout(self)
        lay.setAlignment(Qt.AlignCenter)
        self.title = QLabel("Arrastra aquí tu canción")
        self.title.setStyleSheet("font-size: 14pt; font-weight: 700; background: transparent;")
        self.title.setAlignment(Qt.AlignCenter)
        self.sub = QLabel("o haz clic para buscarla  ·  MP3, WAV, FLAC, OGG, M4A, WMA y más")
        self.sub.setObjectName("muted")
        self.sub.setAlignment(Qt.AlignCenter)
        self.sub.setStyleSheet("background: transparent;")
        lay.addWidget(self.title)
        lay.addWidget(self.sub)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        g = QLinearGradient(r.topLeft(), r.bottomRight())
        g.setColorAt(0, QColor(255, 77, 109, 40 if self._hover else 18))
        g.setColorAt(1, QColor(255, 159, 28, 40 if self._hover else 14))
        p.setBrush(g)
        pen = QPen(QColor(theme.ACCENT if self._hover else theme.BORDER), 2, Qt.DashLine)
        p.setPen(pen)
        p.drawRoundedRect(r, 16, 16)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.clicked.emit()

    def dragEnterEvent(self, e):
        if dropped_paths(e.mimeData()):
            self._hover = True
            self.update()
            e.acceptProposedAction()
        else:
            e.ignore()

    def dragMoveEvent(self, e):
        if dropped_paths(e.mimeData()):
            e.acceptProposedAction()

    def dragLeaveEvent(self, e):
        self._hover = False
        self.update()

    def dropEvent(self, e):
        self._hover = False
        self.update()
        paths = dropped_paths(e.mimeData())
        if paths:
            e.acceptProposedAction()
            self.file_dropped.emit(paths[0])


def dropped_paths(md):
    """Rutas locales de lo arrastrado (Explorador, escritorio, otras apps que envían texto con la ruta)."""
    out = []
    if md.hasUrls():
        for u in md.urls():
            if u.isLocalFile() and u.toLocalFile():
                out.append(u.toLocalFile())
    if not out and md.hasText():
        for line in md.text().splitlines():
            line = line.strip().strip('"')
            if line.lower().startswith("file:"):
                from PySide6.QtCore import QUrl
                line = QUrl(line).toLocalFile()
            if line and Path(line).is_file():
                out.append(line)
    return out


class WaveformView(QWidget):
    """Forma de onda con secciones, cursor de reproducción y selección de segmento."""
    seek_requested = Signal(float)
    selection_changed = Signal(object)          # (inicio, fin) o None

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(140)
        self.peaks = None
        self.duration = 0.0
        self.playhead = 0.0
        self.sections = []
        self.solos = []
        self.selection = None
        self._drag = None
        self.setMouseTracking(True)
        self.setCursor(Qt.IBeamCursor)

    def set_audio(self, peaks, duration):
        self.peaks = np.asarray(peaks)
        self.duration = float(duration)
        self.selection = None
        self.sections, self.solos = [], []
        self.update()

    def set_analysis(self, an):
        self.sections = an.sections if an else []
        self.solos = an.solos if an else []
        self.update()

    def set_playhead(self, t):
        self.playhead = t
        self.update()

    def _x(self, t):
        return 8 + (self.width() - 16) * (t / self.duration if self.duration else 0)

    def _t(self, x):
        return max(0.0, min(self.duration, (x - 8) / max(1, self.width() - 16) * self.duration))

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        p.fillRect(self.rect(), QColor(theme.PANEL))
        if self.peaks is None or not self.duration:
            p.setPen(QColor(theme.MUTED))
            p.drawText(self.rect(), Qt.AlignCenter, "Importa una canción para ver su forma de onda")
            return
        band = 18
        wh = h - band - 6
        mid = 4 + wh / 2
        # selección
        if self.selection:
            a, b = self._x(self.selection[0]), self._x(self.selection[1])
            p.fillRect(QRectF(a, 0, b - a, h), QColor(255, 159, 28, 45))
        for s, t in self.solos:
            p.fillRect(QRectF(self._x(s), 0, self._x(t) - self._x(s), wh + 6), QColor(160, 90, 255, 35))
        # onda
        n = len(self.peaks)
        cols = max(1, w - 16)
        idx = np.linspace(0, n, cols + 1).astype(int)
        g = QLinearGradient(0, 4, 0, wh)
        g.setColorAt(0, QColor(theme.ACCENT2))
        g.setColorAt(0.5, QColor(theme.ACCENT))
        g.setColorAt(1, QColor(theme.ACCENT2))
        p.setPen(QPen(g, 1))
        amp = wh / 2 * 0.95
        for i in range(cols):
            seg = self.peaks[idx[i]:max(idx[i + 1], idx[i] + 1)]
            lo, hi = float(seg[:, 0].min()), float(seg[:, 1].max())
            x = 8 + i
            p.drawLine(QPointF(x, mid - hi * amp), QPointF(x, mid - lo * amp))
        # secciones
        for s in self.sections:
            a, b = self._x(s["start"]), self._x(s["end"])
            r = QRectF(a + 1, h - band, max(2, b - a - 2), band - 2)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(SECTION_COLORS.get(s["kind"], "#555")))
            p.drawRoundedRect(r, 4, 4)
            p.setPen(QColor("white"))
            p.drawText(r.adjusted(4, 0, 0, 0), Qt.AlignVCenter | Qt.AlignLeft, s["label"])
        # cursor
        x = self._x(self.playhead)
        p.setPen(QPen(QColor("white"), 2))
        p.drawLine(QPointF(x, 0), QPointF(x, h))

    def mousePressEvent(self, e):
        if self.peaks is None:
            return
        if e.button() == Qt.LeftButton:
            self._drag = (e.position().x(), self._t(e.position().x()))

    def mouseMoveEvent(self, e):
        if self._drag:
            a, b = self._drag[1], self._t(e.position().x())
            if abs(e.position().x() - self._drag[0]) > 4:
                self.selection = (min(a, b), max(a, b))
                self.update()

    def mouseReleaseEvent(self, e):
        if not self._drag:
            return
        if abs(e.position().x() - self._drag[0]) <= 4:
            self.seek_requested.emit(self._t(e.position().x()))
        elif self.selection and self.selection[1] - self.selection[0] < 3:
            self.selection = None
            self.update()
        else:
            self.selection_changed.emit(self.selection)
        self._drag = None

    def mouseDoubleClickEvent(self, e):
        self.clear_selection()

    def clear_selection(self):
        self.selection = None
        self.selection_changed.emit(None)
        self.update()


def kv_label_grid(pairs):
    """Bloque de pares clave/valor como texto enriquecido."""
    rows = "".join(f"<tr><td style='color:{theme.MUTED};padding-right:12px'>{k}</td><td><b>{v}</b></td></tr>"
                   for k, v in pairs)
    lab = QLabel(f"<table>{rows}</table>")
    lab.setTextFormat(Qt.RichText)
    lab.setWordWrap(True)
    return lab


class HRow(QWidget):
    def __init__(self, *widgets, spacing=8, stretch_last=False):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(spacing)
        for w in widgets:
            if w == "stretch":
                lay.addStretch(1)
            else:
                if isinstance(w, QPushButton):
                    w.setMinimumWidth(w.sizeHint().width())
                lay.addWidget(w)
        if stretch_last:
            lay.addStretch(1)
        self.lay = lay
