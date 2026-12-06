"""Lógica del editor de charts (sin interfaz): edición con deshacer/rehacer."""
from . import sync
from .models import DIFFICULTIES, Note

MAX_UNDO = 200


class ChartEditor:
    def __init__(self, chart, analysis=None):
        self.chart = chart
        self.analysis = analysis
        self.diff = "Expert"
        self.selection = set()          # claves (tick, fret)
        self._undo, self._redo = [], []
        self.listeners = []

    # --- infraestructura
    def _notify(self):
        for cb in list(self.listeners):
            cb()

    def _commit(self, label):
        self._undo.append((label, self.chart.to_dict(), set(self.selection)))
        if len(self._undo) > MAX_UNDO:
            self._undo.pop(0)
        self._redo.clear()

    def _restore(self, state):
        from .models import Chart
        self.chart = Chart.from_dict(state[1])
        self.selection = set(state[2])

    def can_undo(self):
        return bool(self._undo)

    def can_redo(self):
        return bool(self._redo)

    def undo(self):
        if not self._undo:
            return None
        st = self._undo.pop()
        self._redo.append((st[0], self.chart.to_dict(), set(self.selection)))
        self._restore(st)
        self._notify()
        return st[0]

    def redo(self):
        if not self._redo:
            return None
        st = self._redo.pop()
        self._undo.append((st[0], self.chart.to_dict(), set(self.selection)))
        self._restore(st)
        self._notify()
        return st[0]

    @property
    def notes(self):
        return self.chart.notes[self.diff]

    def set_difficulty(self, d):
        if d in DIFFICULTIES:
            self.diff = d
            self.selection.clear()
            self._notify()

    # --- edición de notas
    def add_note(self, tick, fret, length=0):
        if not 0 <= fret <= 4 or tick < 0:
            return False
        if any(n.key == (tick, fret) for n in self.notes):
            return False
        self._commit("Añadir nota")
        self.notes.append(Note(int(tick), int(fret), int(length)))
        self.notes.sort()
        self.selection = {(int(tick), int(fret))}
        self._notify()
        return True

    def delete_notes(self, keys=None):
        keys = set(keys if keys is not None else self.selection)
        if not keys:
            return 0
        before = len(self.notes)
        self._commit("Eliminar notas")
        self.chart.notes[self.diff] = [n for n in self.notes if n.key not in keys]
        self.selection -= keys
        self._notify()
        return before - len(self.notes)

    def move_notes(self, keys, dtick, dfret):
        keys = set(keys)
        if not keys or (dtick == 0 and dfret == 0):
            return False
        moved = [n for n in self.notes if n.key in keys]
        if any(n.tick + dtick < 0 or not 0 <= n.fret + dfret <= 4 for n in moved):
            return False
        self._commit("Mover notas")
        rest = [n for n in self.notes if n.key not in keys]
        new = [Note(n.tick + dtick, n.fret + dfret, n.length) for n in moved]
        occupied = {n.key for n in new}
        rest = [n for n in rest if n.key not in occupied]
        self.chart.notes[self.diff] = sorted(rest + new)
        self.selection = occupied
        self._notify()
        return True

    def set_length(self, keys, length):
        keys = set(keys)
        self._commit("Cambiar sostenido")
        self.chart.notes[self.diff] = [Note(n.tick, n.fret, max(0, int(length))) if n.key in keys else n
                                       for n in self.notes]
        self._notify()

    def nudge(self, ms, keys=None):
        keys = set(keys if keys is not None else self.selection)
        if not keys:
            return
        self._commit("Ajuste fino de notas")
        old = {k: self.chart.tempo.time_at(k[0]) for k in keys}
        sync.nudge_notes(self.chart, self.diff, keys, ms)
        self.selection = {(int(self.chart.tempo.tick_at(t + ms / 1000.0)), k[1]) for k, t in old.items()}
        self._notify()

    def snap_selection(self, grid):
        self._commit("Alinear a la rejilla")
        sync.snap_notes(self.chart, self.diff, grid, set(self.selection) or None)
        self.selection.clear()
        self._notify()

    # --- sincronización global
    def apply_offset(self, ms):
        self._commit("Offset global")
        sync.apply_global_offset(self.chart, ms)
        self._notify()

    def set_offset(self, seconds):
        self._commit("Offset global")
        self.chart.offset_s = round(float(seconds), 4)
        self._notify()

    def auto_sync(self):
        """Detecta el retraso medio y lo corrige; devuelve el informe usado."""
        rep = sync.estimate_offset(self.chart, self.analysis, self.diff)
        if rep["n"] >= 5 and abs(rep["suggested_ms"]) >= 2:
            self.apply_offset(rep["suggested_ms"])
        return rep

    def fix_timing(self, tol_ms=60):
        self._commit("Corregir timing")
        moved = sync.correct_timing(self.chart, self.analysis, self.diff, tol_ms)
        self.selection.clear()
        self._notify()
        return moved

    def set_bpm(self, bpm):
        self._commit("Cambiar BPM")
        try:
            sync.set_constant_bpm(self.chart, bpm)
        except Exception:
            self._undo.pop()
            raise
        self.selection.clear()
        self._notify()

    def replace_chart(self, chart, label="Regenerar chart"):
        self._commit(label)
        self.chart = chart
        self.selection.clear()
        self._notify()
