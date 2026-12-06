"""Modelo de datos de la chart (independiente de la interfaz)."""
from dataclasses import dataclass, field

from .tempo import TempoMap

DIFFICULTIES = ["Easy", "Medium", "Hard", "Expert"]
DIFF_ES = {"Easy": "Fácil", "Medium": "Medio", "Hard": "Difícil", "Expert": "Experto"}
FRET_NAMES = ["Verde", "Rojo", "Amarillo", "Azul", "Naranja"]


@dataclass(order=True)
class Note:
    tick: int
    fret: int
    length: int = 0

    @property
    def key(self):
        return (self.tick, self.fret)


@dataclass
class Chart:
    tempo: TempoMap
    notes: dict = field(default_factory=lambda: {d: [] for d in DIFFICULTIES})
    star_power: dict = field(default_factory=lambda: {d: [] for d in DIFFICULTIES})   # (tick, length)
    solos: list = field(default_factory=list)          # (tick_inicio, tick_fin)
    sections: list = field(default_factory=list)       # (tick, nombre)
    offset_s: float = 0.0                              # retraso de la chart respecto al audio
    meta: dict = field(default_factory=dict)

    @property
    def resolution(self):
        return self.tempo.res

    def audio_time(self, tick):
        """Instante (s) del audio original al que suena un tick, incluyendo el offset global."""
        return self.tempo.time_at(tick) + self.offset_s

    def tick_of_audio_time(self, t):
        return self.tempo.tick_at(t - self.offset_s)

    def end_tick(self):
        e = 0
        for lst in self.notes.values():
            for n in lst:
                e = max(e, n.tick + n.length)
        return e

    def sort(self):
        for d in self.notes:
            self.notes[d].sort()

    # --- serialización ----------------------------------------------
    def to_dict(self):
        return {
            "tempo": self.tempo.to_dict(),
            "notes": {d: [[n.tick, n.fret, n.length] for n in v] for d, v in self.notes.items()},
            "star_power": {d: [list(x) for x in v] for d, v in self.star_power.items()},
            "solos": [list(x) for x in self.solos],
            "sections": [list(x) for x in self.sections],
            "offset_s": self.offset_s,
            "meta": self.meta,
        }

    @classmethod
    def from_dict(cls, d):
        c = cls(tempo=TempoMap.from_dict(d["tempo"]))
        c.notes = {k: [Note(*x) for x in d["notes"].get(k, [])] for k in DIFFICULTIES}
        c.star_power = {k: [tuple(x) for x in d.get("star_power", {}).get(k, [])] for k in DIFFICULTIES}
        c.solos = [tuple(x) for x in d.get("solos", [])]
        c.sections = [tuple(x) for x in d.get("sections", [])]
        c.offset_s = float(d.get("offset_s", 0.0))
        c.meta = dict(d.get("meta", {}))
        return c

    def clone(self):
        return Chart.from_dict(self.to_dict())
