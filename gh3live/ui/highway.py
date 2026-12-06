"""Vista previa "autopista" en perspectiva, como en el juego, sincronizada con la reproducción."""
import bisect

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from . import theme


class HighwayView(QWidget):
    LOOKAHEAD = 1.6

    def __init__(self, parent=None):
        super().__init__(parent)
        self.editor = None
        self.t = 0.0
        self.setMinimumWidth(220)

    def set_editor(self, editor):
        self.editor = editor
        self.update()

    def set_time(self, t):
        self.t = t
        self.update()

    def _map(self, u, lane_pos):
        """u: 0 (línea de golpe) .. 1 (horizonte); lane_pos: -0.5..4.5 -> punto en pantalla."""
        w, h = self.width(), self.height()
        bottom, top = h - 40, 24
        y = bottom - (bottom - top) * (1 - (1 - u) ** 1.6)
        half_b, half_t = w * 0.46, w * 0.14
        half = half_b + (half_t - half_b) * (1 - (1 - u) ** 1.6)
        x = w / 2 + (lane_pos - 2) / 2.5 * half
        return QPointF(x, y), half / 2.5

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(theme.BG))
        poly = QPolygonF([self._map(0, -0.5)[0], self._map(0, 4.5)[0], self._map(1, 4.5)[0], self._map(1, -0.5)[0]])
        g = QLinearGradient(0, 0, 0, self.height())
        g.setColorAt(0, QColor("#0d0f15"))
        g.setColorAt(1, QColor("#252c48"))
        p.setBrush(g)
        p.setPen(QPen(QColor("#3a4470"), 1))
        p.drawPolygon(poly)
        for k in range(1, 5):
            p.drawLine(self._map(0, k - 0.5)[0], self._map(1, k - 0.5)[0])
        if not self.editor:
            return
        c = self.editor.chart
        # líneas de beat
        res = c.resolution
        tk = int(c.tempo.tick_at_float(max(0.0, self.t - c.offset_s))) // res * res
        while True:
            tt = c.audio_time(tk)
            u = (tt - self.t) / self.LOOKAHEAD
            if u > 1:
                break
            if u >= 0:
                p.setPen(QPen(QColor(255, 255, 255, 40), 1))
                p.drawLine(self._map(u, -0.5)[0], self._map(u, 4.5)[0])
            tk += res
        # notas (de lejos a cerca)
        notes = self.editor.notes
        ticks = [n.tick for n in notes]
        a = bisect.bisect_left(ticks, c.tempo.tick_at(max(0.0, self.t - c.offset_s - 0.1)))
        b = bisect.bisect_right(ticks, c.tempo.tick_at(max(0.0, self.t + self.LOOKAHEAD - c.offset_s)))
        for n in reversed(notes[a:b]):
            u = (c.audio_time(n.tick) - self.t) / self.LOOKAHEAD
            if n.length:
                u2 = min(1.0, (c.audio_time(n.tick + n.length) - self.t) / self.LOOKAHEAD)
                if u2 > max(u, 0):
                    p1, s1 = self._map(max(u, 0), n.fret)
                    p2, s2 = self._map(u2, n.fret)
                    col = QColor(theme.FRET_COLORS[n.fret])
                    col.setAlpha(150)
                    p.setPen(QPen(col, max(2.0, s1 * 0.25), Qt.SolidLine, Qt.RoundCap))
                    p.drawLine(p1, p2)
            if u < -0.03:
                continue
            pt, scale = self._map(max(u, 0), n.fret)
            r = scale * 0.38
            p.setPen(QPen(QColor(0, 0, 0, 160), 1.5))
            p.setBrush(theme.FRET_COLORS[n.fret])
            p.drawEllipse(QRectF(pt.x() - r, pt.y() - r * 0.55, 2 * r, 1.1 * r))
            p.setBrush(QColor(255, 255, 255, 150))
            p.setPen(Qt.NoPen)
            p.drawEllipse(QRectF(pt.x() - r * 0.4, pt.y() - r * 0.25, 0.8 * r, 0.45 * r))
        # línea de golpe con botones
        for f in range(5):
            pt, scale = self._map(0, f)
            r = scale * 0.42
            p.setPen(QPen(theme.FRET_COLORS[f], 3))
            p.setBrush(QColor(0, 0, 0, 120))
            p.drawEllipse(QRectF(pt.x() - r, pt.y() - r * 0.55, 2 * r, 1.1 * r))
        p.setPen(QColor(theme.MUTED))
        p.drawText(QRectF(0, self.height() - 22, self.width(), 20), Qt.AlignCenter,
                   f"{int(self.t // 60)}:{self.t % 60:05.2f}")
