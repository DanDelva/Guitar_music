"""Editor visual de charts: carriles de notas sobre una línea de tiempo (estilo editor de Guitar Hero)."""
import bisect

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QWidget

from ..core.models import FRET_NAMES
from . import theme
from .widgets import SECTION_COLORS

RULER = 26
SECT = 20


class TimelineView(QWidget):
    seek_requested = Signal(float)
    view_changed = Signal(float, float)       # inicio visible, segundos visibles
    status = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.editor = None
        self.analysis = None
        self.peaks = None
        self.duration = 1.0
        self.pps = 160.0          # píxeles por segundo (zoom)
        self.t0 = 0.0
        self.playhead = 0.0
        self.tool = "select"
        self.grid = 48
        self.follow = True
        self._press = None
        self._rubber = None
        self._move_preview = None     # (dtick, dfret)
        self._add_key = None
        self._add_len = 0
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMinimumHeight(300)

    # ------------------------------------------------------------ datos
    def set_editor(self, editor, analysis, peaks, duration):
        self.editor = editor
        self.analysis = analysis
        self.peaks = None if peaks is None else np.asarray(peaks)
        self.duration = max(1.0, float(duration))
        self.update()
        self._emit_view()

    @property
    def chart(self):
        return self.editor.chart if self.editor else None

    # ------------------------------------------------------------ geometría
    def lanes_top(self):
        return RULER + SECT

    def lane_h(self):
        return (self.height() - self.lanes_top() - 8) / 5.0

    def lane_y(self, fret):
        return self.lanes_top() + (fret + 0.5) * self.lane_h()

    def lane_at(self, y):
        return int(max(0, min(4, (y - self.lanes_top()) // max(1, self.lane_h()))))

    def x_of(self, t):
        return (t - self.t0) * self.pps

    def t_of(self, x):
        return self.t0 + x / self.pps

    def visible_secs(self):
        return self.width() / self.pps

    def set_t0(self, t):
        self.t0 = max(0.0, min(float(t), max(0.0, self.duration - self.visible_secs() * 0.5)))
        self.update()
        self._emit_view()

    def _emit_view(self):
        self.view_changed.emit(self.t0, self.visible_secs())

    def zoom(self, factor, anchor_x=None):
        ax = self.width() / 2 if anchor_x is None else anchor_x
        ta = self.t_of(ax)
        self.pps = float(np.clip(self.pps * factor, 20, 2500))
        self.set_t0(ta - ax / self.pps)

    def set_playhead(self, t):
        self.playhead = t
        if self.follow:
            vis = self.visible_secs()
            if t > self.t0 + vis * 0.8 or t < self.t0:
                self.set_t0(t - vis * 0.2)
        self.update()

    def snapped_tick(self, x):
        c = self.chart
        tk = c.tempo.tick_at_float(max(0.0, self.t_of(x) - c.offset_s))
        return max(0, int(round(tk / self.grid) * self.grid))

    # ------------------------------------------------------------ dibujo
    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        p.fillRect(self.rect(), QColor(theme.BG))
        if not self.editor:
            p.setPen(QColor(theme.MUTED))
            p.drawText(self.rect(), Qt.AlignCenter, "Genera una chart para editarla aquí")
            return
        c = self.chart
        top, lh = self.lanes_top(), self.lane_h()
        t1 = self.t_of(w)
        # carriles
        for f in range(5):
            r = QRectF(0, top + f * lh, w, lh)
            col = QColor(theme.FRET_COLORS[f])
            col.setAlpha(16)
            p.fillRect(r, col)
            p.setPen(QPen(QColor(theme.BORDER), 1))
            p.drawLine(QPointF(0, r.bottom()), QPointF(w, r.bottom()))
        # forma de onda tenue
        if self.peaks is not None and len(self.peaks):
            n = len(self.peaks)
            mid = top + 2.5 * lh
            amp = 2.4 * lh
            p.setPen(QPen(QColor(255, 255, 255, 28), 1))
            step = 2
            for x in range(0, w, step):
                ta, tb = self.t_of(x), self.t_of(x + step)
                if tb < 0 or ta > self.duration:
                    continue
                i0 = int(max(0, ta / self.duration * n))
                i1 = int(min(n, max(i0 + 1, tb / self.duration * n)))
                seg = self.peaks[i0:i1]
                if len(seg):
                    p.drawLine(QPointF(x, mid - seg[:, 1].max() * amp), QPointF(x, mid - seg[:, 0].min() * amp))
        # solos y star power
        for s, t in c.solos:
            a, b = self.x_of(c.audio_time(s)), self.x_of(c.audio_time(t))
            if b > 0 and a < w:
                p.fillRect(QRectF(a, top, b - a, 5 * lh), QColor(160, 90, 255, 30))
                p.setPen(QColor("#b48cff"))
                p.drawText(QPointF(a + 4, top + 14), "SOLO")
        for s, ln in c.star_power.get(self.editor.diff, []):
            a, b = self.x_of(c.audio_time(s)), self.x_of(c.audio_time(s + ln))
            if b > 0 and a < w:
                p.fillRect(QRectF(a, top - 4, b - a, 4), QColor("#4fd1ff"))
        # rejilla: líneas de beat y compás
        res = c.resolution
        tk_a = max(0, int(c.tempo.tick_at_float(max(0.0, self.t0 - c.offset_s))) // self.grid * self.grid)
        tk_b = int(c.tempo.tick_at_float(max(0.0, t1 - c.offset_s))) + res
        show_grid = self.pps * (60.0 / max(c.tempo.bpm_at(tk_a), 1)) * self.grid / res > 9
        measure = self._measure_ticks(tk_a, tk_b)
        tk = tk_a
        font = QFont(self.font())
        font.setPointSizeF(8)
        p.setFont(font)
        while tk <= tk_b:
            x = self.x_of(c.audio_time(tk))
            if tk in measure:
                p.setPen(QPen(QColor("#5a6390"), 1.6))
                p.drawLine(QPointF(x, RULER), QPointF(x, h))
                p.setPen(QColor(theme.MUTED))
                p.drawText(QPointF(x + 3, RULER - 4), str(measure[tk]))
            elif tk % res == 0:
                p.setPen(QPen(QColor("#323a5c"), 1))
                p.drawLine(QPointF(x, top), QPointF(x, h))
            elif show_grid:
                p.setPen(QPen(QColor("#20263b"), 1))
                p.drawLine(QPointF(x, top), QPointF(x, h))
            tk += self.grid if show_grid else (res - tk % res if tk % res else res)
        # regla de tiempo
        p.fillRect(QRectF(0, 0, w, RULER), QColor(theme.PANEL))
        step = 1 if self.pps > 60 else 5 if self.pps > 15 else 10
        s = int(self.t0 // step * step)
        p.setPen(QColor(theme.MUTED))
        while s <= t1:
            x = self.x_of(s)
            p.drawLine(QPointF(x, RULER - 6), QPointF(x, RULER))
            p.drawText(QPointF(x + 2, 11), f"{int(s // 60)}:{int(s % 60):02d}")
            s += step
        # secciones
        for sec in c.sections:
            x = self.x_of(c.audio_time(sec[0]))
            if -200 < x < w:
                label = sec[1]
                kind = (sec[2].split()[0] if len(sec) > 2 and sec[2] else "").lower()
                kmap = {"intro": "intro", "verse": "verse", "chorus": "chorus", "bridge": "bridge", "outro": "outro"}
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(SECTION_COLORS.get(kmap.get(kind, ""), "#444a66")))
                r = QRectF(x, RULER + 2, max(60, len(label) * 7 + 10), SECT - 4)
                p.drawRoundedRect(r, 4, 4)
                p.setPen(QColor("white"))
                p.drawText(r, Qt.AlignCenter, label)
        # notas
        notes = self.editor.notes
        ticks = [n.tick for n in notes]
        i0 = bisect.bisect_left(ticks, tk_a - res * 16)
        i1 = bisect.bisect_right(ticks, tk_b)
        rad = max(5.0, min(lh * 0.32, 13.0))
        sel = self.editor.selection
        dt, df = self._move_preview or (0, 0)
        for n in notes[i0:i1]:
            moving = n.key in sel and self._move_preview is not None
            tk, fr = (n.tick + dt, n.fret + df) if moving else (n.tick, n.fret)
            fr = max(0, min(4, fr))
            x = self.x_of(c.audio_time(tk))
            y = self.lane_y(fr)
            col = theme.FRET_COLORS[fr]
            length = n.length
            if self._add_key == n.key:
                length = self._add_len
            if length:
                xe = self.x_of(c.audio_time(tk + length))
                sc = QColor(col)
                sc.setAlpha(170)
                p.setPen(Qt.NoPen)
                p.setBrush(sc)
                p.drawRoundedRect(QRectF(x, y - rad * 0.28, xe - x, rad * 0.56), 3, 3)
            if x < -20 or x > w + 20:
                continue
            p.setBrush(col)
            p.setPen(QPen(QColor("white") if n.key in sel else QColor(0, 0, 0, 150), 2.5 if n.key in sel else 1.5))
            p.drawEllipse(QPointF(x, y), rad, rad)
            p.setBrush(QColor(255, 255, 255, 120))
            p.setPen(Qt.NoPen)
            p.drawEllipse(QPointF(x, y), rad * 0.35, rad * 0.35)
        # selección rectangular
        if self._rubber:
            p.setPen(QPen(QColor(theme.ACCENT2), 1, Qt.DashLine))
            p.setBrush(QColor(255, 159, 28, 30))
            p.drawRect(self._rubber)
        # cursor de reproducción
        x = self.x_of(self.playhead)
        p.setPen(QPen(QColor(theme.ACCENT), 2))
        p.drawLine(QPointF(x, 0), QPointF(x, h))

    def _measure_ticks(self, a, b):
        """{tick: número de compás} visibles según los cambios de compás (TS)."""
        c = self.chart
        res = c.resolution
        ts = c.tempo.time_sigs
        out = {}
        bar = 1
        for i, (t, num, ex) in enumerate(ts):
            end = ts[i + 1][0] if i + 1 < len(ts) else b + res * 8
            length = int(num * res * 4 / (2 ** ex))
            tk = t
            while tk < end:
                if tk >= a - length and tk <= b:
                    out[tk] = bar
                bar += 1
                tk += max(1, length)
                if tk > b:
                    break
        return out

    # ------------------------------------------------------------ interacción
    def note_at(self, pos):
        if not self.editor or pos.y() < self.lanes_top():
            return None
        c = self.chart
        fr = self.lane_at(pos.y())
        rad = max(5.0, min(self.lane_h() * 0.32, 13.0)) + 3
        best, bd = None, 1e9
        t = self.t_of(pos.x())
        for n in self.editor.notes:
            if n.fret != fr:
                continue
            nt = c.audio_time(n.tick)
            if abs(nt - t) * self.pps > 400:
                continue
            x = self.x_of(nt)
            d = abs(x - pos.x())
            if d <= rad and d < bd:
                best, bd = n, d
            elif n.length and x <= pos.x() <= self.x_of(c.audio_time(n.tick + n.length)) and bd > rad:
                best, bd = n, rad
        return best

    def mousePressEvent(self, e):
        if not self.editor:
            return
        self.setFocus()
        pos = e.position()
        if pos.y() < RULER:
            self.seek_requested.emit(max(0.0, self.t_of(pos.x())))
            return
        hit = self.note_at(pos)
        ed = self.editor
        if e.button() == Qt.RightButton:
            if hit:
                ed.delete_notes({hit.key})
            return
        if e.button() != Qt.LeftButton:
            return
        shift = bool(e.modifiers() & Qt.ShiftModifier)
        if self.tool == "erase":
            if hit:
                ed.delete_notes({hit.key})
            return
        if self.tool == "add" and not hit:
            tk, fr = self.snapped_tick(pos.x()), self.lane_at(pos.y())
            if ed.add_note(tk, fr):
                self._add_key, self._add_len = (tk, fr), 0
                self._press = pos
            return
        if hit:
            if shift:
                ed.selection ^= {hit.key}
                self.update()
                return
            if hit.key not in ed.selection:
                ed.selection = {hit.key}
            self._press = (pos, hit)
            self._move_preview = (0, 0)
        else:
            if not shift:
                ed.selection = set()
            self._press = (pos, None)
            self._rubber = QRectF(pos, pos)
        self.update()
        self._report()

    def mouseMoveEvent(self, e):
        pos = e.position()
        if self._add_key and self._press is not None:
            tk = self.snapped_tick(pos.x())
            self._add_len = max(0, tk - self._add_key[0])
            self.update()
            return
        if not self._press:
            return
        start, hit = self._press
        if hit is not None:
            tk = self.snapped_tick(pos.x())
            self._move_preview = (tk - hit.tick if abs(pos.x() - start.x()) > 3 else 0,
                                  self.lane_at(pos.y()) - hit.fret)
            self.update()
        elif self._rubber is not None:
            self._rubber = QRectF(start, pos).normalized()
            self._select_rubber()
            self.update()

    def mouseReleaseEvent(self, e):
        ed = self.editor
        if not ed:
            return
        if self._add_key:
            if self._add_len >= self.chart.resolution // 4:
                ed.set_length({self._add_key}, self._add_len)
            self._add_key, self._add_len, self._press = None, 0, None
            self.update()
            return
        if self._press and self._press[1] is not None and self._move_preview:
            dt, df = self._move_preview
            self._move_preview = None
            if dt or df:
                if not ed.move_notes(ed.selection, dt, df):
                    self.status.emit("No se puede mover ahí (fuera de los carriles o antes del inicio).")
        self._move_preview = None
        self._press = None
        self._rubber = None
        self.update()
        self._report()

    def _select_rubber(self):
        r = self._rubber
        c = self.chart
        sel = set()
        for n in self.editor.notes:
            x = self.x_of(c.audio_time(n.tick))
            if r.left() <= x <= r.right() and r.top() <= self.lane_y(n.fret) <= r.bottom():
                sel.add(n.key)
        self.editor.selection = sel

    def wheelEvent(self, e):
        d = e.angleDelta().y() or e.angleDelta().x()
        if e.modifiers() & Qt.ControlModifier:
            self.zoom(1.2 if d > 0 else 1 / 1.2, e.position().x())
        else:
            self.set_t0(self.t0 - d / 120.0 * self.visible_secs() * 0.15)

    def keyPressEvent(self, e):
        ed = self.editor
        if not ed:
            return
        k = e.key()
        if k in (Qt.Key_Delete, Qt.Key_Backspace):
            ed.delete_notes()
        elif k == Qt.Key_Left and ed.selection:
            ed.move_notes(ed.selection, -self.grid, 0)
        elif k == Qt.Key_Right and ed.selection:
            ed.move_notes(ed.selection, self.grid, 0)
        elif k == Qt.Key_Up and ed.selection:
            ed.move_notes(ed.selection, 0, -1)
        elif k == Qt.Key_Down and ed.selection:
            ed.move_notes(ed.selection, 0, 1)
        elif k == Qt.Key_A and e.modifiers() & Qt.ControlModifier:
            ed.selection = {n.key for n in ed.notes}
            self.update()
        elif Qt.Key_1 <= k <= Qt.Key_5 and not e.modifiers():
            fr = k - Qt.Key_1
            tk = self.snapped_tick(self.x_of(self.playhead))
            ed.add_note(tk, fr)
        else:
            super().keyPressEvent(e)
            return
        self._report()

    def _report(self):
        if not self.editor:
            return
        sel = self.editor.selection
        if sel:
            names = ", ".join(sorted({FRET_NAMES[f] for _, f in sel}))
            self.status.emit(f"{len(sel)} nota(s) seleccionada(s): {names}")
        else:
            self.status.emit(f"{len(self.editor.notes)} notas en {self.editor.diff}")
