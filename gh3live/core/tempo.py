"""Mapa de tempo: conversión tick <-> segundos y construcción a partir de beats detectados.

Formato .chart: Resolution = ticks por negra (192). Tempo `B` en milésimas de BPM.
"""
import numpy as np

RES = 192


class TempoMap:
    def __init__(self, tempos, time_sigs=None, resolution=RES):
        d = {}
        for t, b in tempos:
            d[int(t)] = int(b)
        if 0 not in d:
            d[0] = 120000
        self.res = int(resolution)
        self.events = sorted(d.items())
        ts = {}
        for item in (time_sigs or [(0, 4, 2)]):
            ts[int(item[0])] = (int(item[1]), int(item[2]) if len(item) > 2 else 2)
        if 0 not in ts:
            ts[0] = (4, 2)
        self.time_sigs = [(t, n, e) for t, (n, e) in sorted(ts.items())]
        self._build()

    def _build(self):
        self._ticks = np.array([t for t, _ in self.events], dtype=np.float64)
        self._mbpm = np.array([b for _, b in self.events], dtype=np.float64)
        self._spt = 60000.0 / (self._mbpm * self.res)          # segundos por tick
        seg = np.diff(self._ticks) * self._spt[:-1]
        self._cum = np.concatenate([[0.0], np.cumsum(seg)])

    # --- conversiones -------------------------------------------------
    def time_at(self, tick):
        t = np.asarray(tick, dtype=np.float64)
        i = np.clip(np.searchsorted(self._ticks, t, side="right") - 1, 0, None)
        r = self._cum[i] + (t - self._ticks[i]) * self._spt[i]
        return float(r) if r.ndim == 0 else r

    def tick_at_float(self, sec):
        s = np.asarray(sec, dtype=np.float64)
        i = np.clip(np.searchsorted(self._cum, s, side="right") - 1, 0, None)
        r = self._ticks[i] + (s - self._cum[i]) / self._spt[i]
        return float(r) if r.ndim == 0 else r

    def tick_at(self, sec):
        r = self.tick_at_float(sec)
        if np.ndim(r) == 0:
            return int(round(r))
        return np.rint(r).astype(np.int64)

    def bpm_at(self, tick):
        i = max(0, int(np.searchsorted(self._ticks, tick, side="right")) - 1)
        return self._mbpm[i] / 1000.0

    @property
    def first_bpm(self):
        return self._mbpm[0] / 1000.0

    def main_bpm(self):
        """BPM dominante (por duración acumulada) ignorando el primer segmento de ajuste."""
        if len(self.events) == 1:
            return self._mbpm[0] / 1000.0
        ticks = self._ticks[1:]
        mb = self._mbpm[1:]
        lens = np.diff(np.concatenate([ticks, [ticks[-1] + self.res * 4]]))
        vals = {}
        for m, l in zip(mb, lens):
            vals[m] = vals.get(m, 0) + l
        return max(vals, key=vals.get) / 1000.0

    # --- serialización -----------------------------------------------
    def to_dict(self):
        return {"res": self.res, "tempos": [list(e) for e in self.events],
                "ts": [list(t) for t in self.time_sigs]}

    @classmethod
    def from_dict(cls, d):
        return cls([tuple(e) for e in d["tempos"]], [tuple(t) for t in d["ts"]], d.get("res", RES))


def _mbpm(period):
    return int(np.clip(round(60000.0 / period), 20000, 600000))


def build_tempo_map(beats, meter=4, first_downbeat=0, res=RES, tol=0.03, group=4):
    """Construye un TempoMap cuyo tick k*res cae sobre el beat k detectado.

    - Si el pulso es estable (desviación < tol s), usa un BPM constante (ajuste lineal).
    - Si no, usa un tempo por grupo de `group` beats (sin deriva acumulada).
    - El tick 0 se corresponde con el segundo 0 del audio: se anteponen beats extrapolados
      y el primer beat absorbe el pequeño resto, de modo que ningún evento queda en tiempo negativo.

    Devuelve (TempoMap, n_pre, es_constante): el beat detectado i está en el tick (i+n_pre)*res.
    """
    beats = np.asarray(beats, dtype=np.float64)
    if len(beats) < 3:
        raise ValueError("Se necesitan al menos 3 beats.")
    idx = np.arange(len(beats))
    slope, inter = np.polyfit(idx, beats, 1)
    resid = beats - (inter + slope * idx)
    constant = bool(slope > 0 and np.max(np.abs(resid)) < tol)
    if constant:
        times = inter + slope * idx
        ival0 = slope
    else:
        times = beats.copy()
        ival0 = float(np.median(np.diff(beats)[:8]))
    # El tick 0 es el segundo 0. Los beats k>=1 son reales o extrapolados; el segmento 0 -> beat 1
    # absorbe el resto (entre 0.3 y 1.3 beats para que su BPM no sea absurdo).
    t0 = float(times[0])
    if t0 <= 0.004:
        n_pre = 0
        g = np.concatenate([[0.0], times[1:]])
    else:
        n_pre = int(np.floor(t0 / ival0 + 1e-9)) + 1
        g1 = t0 - (n_pre - 1) * ival0
        if g1 < 0.3 * ival0:
            n_pre -= 1
        if n_pre >= 1:
            pre = t0 - ival0 * np.arange(n_pre - 1, 0, -1)
            g = np.concatenate([[0.0], pre, times])
        else:                                                # beat 0 casi en 0: se ancla en 0
            g = np.concatenate([[0.0], times[1:]])
    if len(g) < 3:
        raise ValueError("Se necesitan al menos 3 beats.")
    last_iv = g[-1] - g[-2]
    g = np.concatenate([g, [g[-1] + last_iv]])               # beat virtual de cierre
    K = len(g) - 1
    tempos = []
    if K >= 2:
        tempos.append((0, _mbpm(max(g[1], 1e-3))))           # beat 0 absorbe el resto inicial
    k = 1
    while k < K:
        m = min(group, K - k)
        if constant:
            period = slope
        else:
            period = (g[k + m] - g[k]) / m
        tempos.append((k * res, _mbpm(period)))
        k += m
    # eliminar eventos consecutivos idénticos
    clean = []
    for t, b in tempos:
        if not clean or clean[-1][1] != b:
            clean.append((t, b))
    lead = (int(first_downbeat) + n_pre) % max(1, meter)
    ts = [(0, lead if lead > 0 else meter, 2)]
    if lead > 0:
        ts.append((lead * res, meter, 2))
    return TempoMap(clean, ts, res), n_pre, constant
