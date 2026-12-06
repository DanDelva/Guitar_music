"""Sincronización: offset global, detección de retrasos, corrección de timing y cambio de BPM."""
import numpy as np

from .models import DIFFICULTIES, Note
from .tempo import RES, build_tempo_map


def note_errors(chart, analysis, diff="Expert", window=0.08):
    """Distancia (s) de cada nota al ataque real más cercano: positivo = la nota va adelantada."""
    notes = chart.notes.get(diff, [])
    if not notes or analysis is None or analysis.n_onsets == 0:
        return np.array([]), np.array([], dtype=int)
    ticks = np.array(sorted({n.tick for n in notes}))
    nt = chart.tempo.time_at(ticks) + chart.offset_s
    ons = analysis.onset_times
    j = np.clip(np.searchsorted(ons, nt), 1, len(ons) - 1)
    near = np.where(np.abs(ons[j - 1] - nt) < np.abs(ons[j] - nt), ons[j - 1], ons[j])
    d = near - nt
    m = np.abs(d) <= window
    return d[m], ticks[m]


def estimate_offset(chart, analysis, diff="Expert"):
    """Detecta retrasos: mediana del desfase nota↔audio y notas fuera de tiempo."""
    d, ticks = note_errors(chart, analysis, diff)
    if len(d) < 5:
        return {"suggested_ms": 0.0, "median_ms": 0.0, "spread_ms": 0.0, "n": int(len(d)),
                "in_sync_pct": 0.0, "late_ticks": [], "early_ticks": []}
    med = float(np.median(d))
    spread = float(np.median(np.abs(d - med)))
    return {
        "suggested_ms": round(med * 1000, 1),
        "median_ms": round(med * 1000, 1),
        "spread_ms": round(spread * 1000, 1),
        "n": int(len(d)),
        "in_sync_pct": round(float(np.mean(np.abs(d) <= 0.035)) * 100, 1),
        "late_ticks": ticks[d < -0.04].tolist(),
        "early_ticks": ticks[d > 0.04].tolist(),
    }


def apply_global_offset(chart, ms):
    chart.offset_s = round(chart.offset_s + ms / 1000.0, 4)


def _merge(notes):
    best = {}
    for n in notes:
        k = (n.tick, n.fret)
        if k not in best or best[k].length < n.length:
            best[k] = n
    return sorted(best.values())


def snap_notes(chart, diff, grid=RES // 4, keys=None):
    """Alinea notas (todas o las seleccionadas) a la rejilla de beats."""
    out = []
    for n in chart.notes[diff]:
        if keys is None or n.key in keys:
            n = Note(int(round(n.tick / grid) * grid), n.fret, n.length)
        out.append(n)
    chart.notes[diff] = _merge(out)


def correct_timing(chart, analysis, diff, tol_ms=60, grid=RES // 4):
    """Mueve las notas que caen fuera de tiempo al ataque real más cercano (y a la rejilla)."""
    if analysis is None:
        return 0
    ons = analysis.onset_times
    moved, out = 0, []
    for n in chart.notes[diff]:
        t = chart.audio_time(n.tick)
        j = int(np.clip(np.searchsorted(ons, t), 1, len(ons) - 1))
        o = ons[j - 1] if abs(ons[j - 1] - t) < abs(ons[j] - t) else ons[j]
        if 0.012 < abs(o - t) <= tol_ms / 1000.0:
            tk = int(round(chart.tick_of_audio_time(o) / grid) * grid)
            if tk != n.tick:
                moved += 1
                n = Note(tk, n.fret, n.length)
        out.append(n)
    chart.notes[diff] = _merge(out)
    return moved


def nudge_notes(chart, diff, keys, ms):
    """Ajuste individual: desplaza notas concretas `ms` milisegundos."""
    out = []
    for n in chart.notes[diff]:
        if n.key in keys:
            t = chart.tempo.time_at(n.tick) + ms / 1000.0
            n = Note(max(0, int(chart.tempo.tick_at(max(0.0, t)))), n.fret, n.length)
        out.append(n)
    chart.notes[diff] = _merge(out)


def retime(chart, new_tempo):
    """Sustituye el mapa de tempo conservando el instante real de cada evento."""
    old = chart.tempo

    def conv(tk):
        return int(new_tempo.tick_at(old.time_at(tk)))

    for d in DIFFICULTIES:
        new = []
        for n in chart.notes[d]:
            a = conv(n.tick)
            b = conv(n.tick + n.length) if n.length else a
            new.append(Note(a, n.fret, max(0, b - a)))
        chart.notes[d] = _merge(new)
        chart.star_power[d] = [(conv(t), max(1, conv(t + l) - conv(t))) for t, l in chart.star_power[d]]
    chart.solos = [(conv(a), conv(b)) for a, b in chart.solos]
    chart.sections = [(conv(s[0]),) + tuple(s[1:]) for s in chart.sections]
    chart.tempo = new_tempo


def set_constant_bpm(chart, bpm, first_beat=None):
    """Cambia el BPM (p. ej. corregir un BPM detectado al doble/mitad) sin desincronizar el audio."""
    if not (20 <= bpm <= 400):
        raise ValueError("El BPM debe estar entre 20 y 400.")
    duration = float(chart.meta.get("duration", 0) or old_duration(chart))
    t0 = float(first_beat if first_beat is not None else chart.meta.get("first_beat", 0.0))
    t0 -= chart.offset_s                       # pasar a tiempo de chart
    period = 60.0 / bpm
    t0 -= np.floor(t0 / period) * period       # primer beat lo más cerca posible de 0
    n = int(np.ceil((duration - chart.offset_s - t0) / period)) + 2
    beats = t0 + np.arange(max(n, 4)) * period
    meter = chart.tempo.time_sigs[-1][1]
    tm, _, _ = build_tempo_map(beats, meter, 0)
    retime(chart, tm)
    chart.meta["bpm"] = round(bpm, 3)


def old_duration(chart):
    return chart.tempo.time_at(chart.end_tick()) + 5
