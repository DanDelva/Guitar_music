"""Generación automática de charts a partir del análisis musical.

Principios (nada aleatorio, nada "solo siguiendo el BPM"):
- Cada nota nace de un ataque real detectado en el audio (onset) y se cuantiza a la rejilla
  musical (semicorcheas o tresillos, elegido por beat según el error de ajuste).
- La densidad depende de la intensidad de cada compás y de la dificultad.
- El traste sigue el contorno melódico (altura / brillo) de la sección: si la música sube, las
  notas suben de traste; si repite, el traste se repite.
- Los riffs repetidos reutilizan exactamente el mismo patrón.
- Las dificultades bajas son subconjuntos de la superior (como en los juegos oficiales).
"""
import math

import numpy as np

from .errors import ChartGenError
from .models import DIFFICULTIES, Chart, Note
from .tempo import RES, build_tempo_map

CFG = {
    "Expert": dict(rel_floor=0.08, nfret=5, grids=(24, 32), min_gap=0.075, per_beat=4.2, max_chord=3, span2=3,
                   chord_budget=0.22, max_jump=4, run=9, sus_min=0.45, fast_gap=0.11),
    "Hard": dict(rel_floor=0.15, nfret=5, grids=(48, 64), min_gap=0.11, per_beat=2.5, max_chord=2, span2=2,
                 chord_budget=0.12, max_jump=3, run=7, sus_min=0.40, fast_gap=0.14),
    "Medium": dict(rel_floor=0.3, nfret=4, grids=(96, 64), min_gap=0.18, per_beat=1.45, max_chord=2, span2=1,
                   chord_budget=0.06, max_jump=2, run=6, sus_min=0.35, fast_gap=0.20),
    "Easy": dict(rel_floor=0.4, nfret=3, grids=(96,), min_gap=0.28, per_beat=0.85, max_chord=1, span2=0,
                 chord_budget=0.0, max_jump=1, run=5, sus_min=0.30, fast_gap=0.30),
}
MAX_RATIO = {"Hard": 0.82, "Medium": 0.8, "Easy": 0.75}   # máx. notas respecto a la dificultad superior

SECTION_EN = {"intro": "Intro", "verse": "Verse", "chorus": "Chorus", "bridge": "Bridge", "outro": "Outro"}


class _Cand:
    __slots__ = ("tick", "time", "strength", "prio", "contour", "chord", "low", "sustain", "bar")

    def __init__(self, **kw):
        for k, v in kw.items():
            setattr(self, k, v)


def _snap_ticks(ticks_f, res=RES):
    """Cuantiza cada beat a la rejilla que mejor explica sus ataques.

    Primero semicorchea (48) o tresillo (64); si el error sigue siendo grande se prueban fusas (24)
    y seisillos (32). Así las notas quedan en su sitio aunque el BPM se haya detectado a la mitad.
    """
    beat = np.floor(ticks_f / res).astype(int)
    out = np.empty(len(ticks_f), dtype=np.int64)

    def err(frac, g):
        return frac - np.round(frac / g) * g

    for b in np.unique(beat):
        m = beat == b
        frac = ticks_f[m] - b * res
        e16, e12 = np.sum(err(frac, 48) ** 2), np.sum(err(frac, 64) ** 2)
        g, e = (64, e12) if (m.sum() >= 2 and e12 < 0.5 * e16) else (48, e16)
        rms = np.sqrt(e / m.sum())
        if rms > 9:
            for g2 in (24, 32):
                e2 = np.sum(err(frac, g2) ** 2)
                if e2 < 0.3 * e:
                    g, e = g2, e2
        out[m] = b * res + (np.round(frac / g) * g).astype(np.int64)
    return out


def _contour(an, idx_sets):
    """Contorno 0..1 por sección: rango de altura (semitonos) y brillo dentro de cada sección."""
    from scipy.stats import rankdata
    c = np.full(an.n_onsets, 0.5)
    for idx in idx_sets:
        if len(idx) == 0:
            continue
        pitch = an.onset_pitch[idx]
        cent = np.log2(np.maximum(an.onset_centroid[idx], 1.0))
        cent = np.round(cent * 12)                      # agrupa brillos casi iguales
        valid = ~np.isnan(pitch)

        def r01(x):
            return (rankdata(x, method="average") - 1) / max(len(x) - 1, 1)

        rc = r01(cent)
        if valid.mean() >= 0.6:
            midi = np.where(valid, np.round(12 * np.log2(np.where(valid, pitch, 440) / 440) + 69), np.nan)
            fill = np.nanmedian(midi)
            midi = np.where(valid, midi, fill)
            c[idx] = 0.75 * r01(midi) + 0.25 * rc
        else:
            c[idx] = rc
    return c


def generate_chart(an, meta=None, segment=None, difficulties=None, progress=None):
    """Genera una Chart completa (4 dificultades) a partir de un AnalysisResult."""
    p = progress or (lambda f, m="": None)
    meta = dict(meta or {})
    difficulties = difficulties or DIFFICULTIES
    first_db = int(an.downbeat_idx[0]) if len(an.downbeat_idx) else 0
    # tau: instante del audio que corresponde al tick 0. Se elige para que el primer beat caiga
    # exactamente en la rejilla con el BPM real (se añade ese silencio al exportar).
    bb = an.beats[:32]
    ival, inter = (float(v) for v in np.polyfit(np.arange(len(bb)), bb, 1))
    g0 = inter - np.floor(inter / ival) * ival
    tau = 0.0 if g0 < 0.004 else float(g0 - ival)
    tempo, n_pre, constant = build_tempo_map(an.beats - tau, an.meter, first_db)
    meta.update({"bpm": round(tempo.main_bpm(), 3),
                 "constant_tempo": constant, "first_beat": float(an.beats[0]),
                 "meter": an.meter, "duration": an.duration})
    chart = Chart(tempo=tempo, meta=meta, offset_s=round(tau, 4))

    def tk_of(t):
        return tempo.tick_at(np.asarray(t) - tau)

    p(0.1, "Preparando candidatos a nota…")
    # contorno por sección
    sec_sets = []
    for s in an.sections:
        sec_sets.append(np.where((an.onset_times >= s["start"]) & (an.onset_times < s["end"]))[0])
    covered = np.zeros(an.n_onsets, bool)
    for s in sec_sets:
        covered[s] = True
    if (~covered).any():
        sec_sets.append(np.where(~covered)[0])
    contour = _contour(an, sec_sets)

    t = an.onset_times
    keep = t < an.duration - 0.3
    if segment:
        keep &= (t >= segment[0]) & (t <= segment[1])
    idx = np.where(keep)[0]
    if len(idx) < 8:
        raise ChartGenError("No hay suficientes notas detectadas en el rango seleccionado.")
    ticks = _snap_ticks(tempo.tick_at_float(t[idx] - tau))
    # inicio de cada compás en ticks (alineado a semicorchea); la pertenencia a compás se decide
    # por tick ya cuantizado para que una nota en la "1" no caiga en el compás anterior
    bar_start_tick = np.rint(tempo.tick_at_float(an.bar_edges - tau) / (RES // 4)).astype(int) * (RES // 4)
    bar_of = np.clip(np.searchsorted(bar_start_tick, ticks, side="right") - 1, 0, len(an.bar_intensity) - 1)
    db_ticks = set(((an.downbeat_idx + n_pre) * RES).tolist())
    cands = {}
    for j, i in enumerate(idx):
        tk = int(ticks[j])
        if tk < 0:
            continue
        s = float(an.onset_strength[i])
        prio = s + (0.3 if tk % RES == 0 else 0.15 if tk % (RES // 2) == 0 else 0) + (0.1 if tk in db_ticks else 0)
        c = _Cand(tick=tk, time=float(tempo.time_at(tk)) + tau, strength=s, prio=prio, contour=float(contour[i]),
                  chord=int(an.onset_chord[i]), low=float(an.onset_low[i]), sustain=float(an.onset_sustain[i]),
                  bar=int(bar_of[j]))
        if tk not in cands or cands[tk].prio < prio:
            cands[tk] = c
    pool = sorted(cands.values(), key=lambda c: c.tick)

    # intensidad efectiva por compás (los solos se tocan más densos)
    inten = an.bar_intensity.copy()
    for s, e in an.solos:
        m = (an.bar_edges[:-1] >= s - 0.01) & (an.bar_edges[:-1] < e)
        inten[m] = np.maximum(inten[m], 0.85)
    # densidad por tiempo real (normalizada a 120 BPM) para que no dependa de la octava del BPM
    bar_beats = np.diff(an.bar_edges) / 0.5

    selections = {}
    parent = pool
    for d in ["Expert", "Hard", "Medium", "Easy"]:
        sel = _select(parent, CFG[d], inten, bar_beats, bar_start_tick, an.bar_repeat_of)
        if d in MAX_RATIO and len(parent) >= 20:
            limit = int(len(parent) * MAX_RATIO[d])
            if len(sel) > limit:
                sel = sorted(sorted(sel, key=lambda c: -c.prio)[:limit], key=lambda c: c.tick)
        selections[d] = sel
        parent = sel
    p(0.5, "Asignando trastes, acordes y sostenidos…")

    for d in difficulties:
        chart.notes[d] = _assign(selections[d], CFG[d], an, bar_start_tick, tempo, tau)
    p(0.8, "Star Power, solos y secciones…")
    for s, e in an.solos:
        a = int(tempo.tick_at_float(s - tau) // RES * RES)                 # inicio: beat anterior
        b = int(-(-tempo.tick_at_float(e - tau) // RES) * RES)             # fin: beat siguiente
        if not segment or (a >= tk_of(segment[0]) and b <= tk_of(segment[1]) + RES * 8):
            chart.solos.append((a, b))
    counts = {}
    for sec in an.sections:
        en = SECTION_EN[sec["kind"]]
        counts[en] = counts.get(en, 0) + 1
        if en in ("Verse", "Chorus"):
            en = f"{en} {counts[en]}"
        tk = max(0, int(round(tempo.tick_at_float(sec["start"] - tau) / RES)) * RES)
        chart.sections.append((tk, sec["label"], en))
    for d in difficulties:
        chart.star_power[d] = _star_power(chart.notes[d], an, tk_of, chart.solos)
    chart.sort()
    if not chart.notes["Expert"]:
        raise ChartGenError("La generación no produjo notas.")
    p(1.0, "Chart generada")
    return chart


def _select(parent, cfg, inten, bar_beats, bar_start_tick, repeat_of):
    """Elige las notas de una dificultad compás a compás.

    - Cupo por compás según intensidad y dificultad; prioridad = fuerza del ataque + posición rítmica.
    - Se descartan ataques débiles respecto al más fuerte del compás (ecos, resonancias).
    - Si el compás repite un riff anterior, se reutiliza exactamente su ritmo.
    - Separación mínima entre notas según la dificultad.
    """
    grids = cfg["grids"]
    by_bar = {}
    for c in parent:
        if any(c.tick % g == 0 for g in grids):
            by_bar.setdefault(c.bar, []).append(c)
    accepted = []
    pattern = {}
    last_time = -10.0
    for b in sorted(by_bar):
        lst = sorted(by_bar[b], key=lambda c: c.tick)
        it = float(inten[b]) if b < len(inten) else 0.5
        if it <= 0.0:
            continue
        bstart = int(bar_start_tick[b]) if b < len(bar_start_tick) else lst[0].tick
        src = int(repeat_of[b]) if b < len(repeat_of) else -1
        chosen = None
        if src >= 0 and src in pattern:
            offs = {c.tick - bstart: c for c in lst}
            if all(o in offs for o in pattern[src]) and pattern[src]:
                chosen = [offs[o] for o in pattern[src]]
        if chosen is None:
            nb = float(bar_beats[b]) if b < len(bar_beats) else 4.0
            k = max(1, int(math.ceil(cfg["per_beat"] * nb * (0.45 + 0.9 * it))))
            top = max(c.strength for c in lst)
            floor = cfg.get("rel_floor", 0.3) * top
            cand = sorted([c for c in lst if c.strength >= floor], key=lambda c: (-c.prio, c.tick))
            chosen, times = [], []
            for c in cand:
                if len(chosen) >= k:
                    break
                if c.time - last_time < cfg["min_gap"]:
                    continue
                if all(abs(c.time - t) >= cfg["min_gap"] for t in times):
                    chosen.append(c)
                    times.append(c.time)
            chosen.sort(key=lambda c: c.tick)
        else:
            chosen = [c for c in chosen if c.time - last_time >= cfg["min_gap"]]
        if chosen:
            last_time = chosen[-1].time
            accepted.extend(chosen)
            pattern[b] = [c.tick - bstart for c in chosen]
    accepted.sort(key=lambda c: c.tick)
    return accepted


def _assign(sel, cfg, an, bar_start_tick, tempo, tau=0.0):
    nf, mj = cfg["nfret"], cfg["max_jump"]
    notes = []
    prev = None            # traste "raíz" anterior
    run = 0
    alt = []               # historial para detectar ABAB
    chords_used = 0
    by_bar = {}
    for c in sel:
        by_bar.setdefault(c.bar, []).append(c)
    bar_patterns = {}      # bar -> (offsets, [frets por nota])
    prev_time = -10.0
    for b in sorted(by_bar):
        lst = by_bar[b]
        bstart = int(bar_start_tick[b]) if b < len(bar_start_tick) else lst[0].tick
        offs = tuple(c.tick - bstart for c in lst)
        src = int(an.bar_repeat_of[b]) if b < len(an.bar_repeat_of) else -1
        shapes = None
        if src >= 0 and src in bar_patterns and bar_patterns[src][0] == offs:
            shapes = bar_patterns[src][1]             # riff repetido: mismo patrón exacto
        bar_shapes = []
        for k, c in enumerate(lst):
            if shapes is not None:
                frets = list(shapes[k])
                if len(frets) == 1 and frets[0] == prev and run >= cfg["run"] + 3:
                    frets = [max(0, min(nf - 1, prev + (1 if prev < (nf - 1) / 2 else -1)))]
            else:
                target = c.contour * (nf - 1)
                if prev is None:
                    f = int(round(target))
                elif abs(target - prev) < 0.6:
                    f = prev
                else:
                    f = int(round(target))
                    f = max(prev - mj, min(prev + mj, f))
                # salto grande demasiado rápido -> imposible de tocar
                if prev is not None and abs(f - prev) >= 3 and c.time - prev_time < cfg["fast_gap"]:
                    f = prev + (2 if f > prev else -2)
                f = max(0, min(nf - 1, f))
                # exceso de repetición del mismo traste
                if prev is not None and f == prev and run >= cfg["run"] and (abs(target - prev) > 0.25
                                                                             or run >= cfg["run"] + 3):
                    f = prev + (1 if target > prev or (target == prev and prev < (nf - 1) / 2) else -1)
                    f = max(0, min(nf - 1, f))
                # patrón ABABAB… demasiado largo
                if len(alt) >= 7 and alt[-1] != alt[-2] and all(alt[-i] == alt[-i - 2] for i in range(1, 6)) \
                        and f == alt[-2]:
                    f = max(0, min(nf - 1, f + (1 if f < nf - 1 else -1)))
                    if f == alt[-1]:
                        f = max(0, f - 2)
                frets = [f]
                # acordes
                want = 1
                if cfg["max_chord"] >= 2 and c.strength >= 0.6 and (c.chord >= 3 or c.strength >= 0.85):
                    if chords_used < cfg["chord_budget"] * (len(notes) + 6):
                        want = 3 if (cfg["max_chord"] >= 3 and c.chord >= 4 and c.strength >= 0.9) else 2
                if want == 2 and cfg["span2"] >= 1:
                    span = 2 if (cfg["span2"] >= 2 and c.chord >= 4) else 1
                    other = f - span if c.low > 0.5 else f + span
                    if other < 0 or other >= nf:
                        other = f + span if other < 0 else f - span
                    if 0 <= other < nf:
                        frets = sorted({f, other})
                elif want == 3 and nf >= 3:
                    st = max(0, min(nf - 3, f - 1))
                    frets = [st, st + 1, st + 2]
                if len(frets) > 1:
                    chords_used += 1
            root = frets[0] if len(frets) == 1 else frets[len(frets) // 2]
            run = run + 1 if root == prev else 1
            prev = root
            alt.append(root)
            alt = alt[-12:]
            prev_time = c.time
            bar_shapes.append(tuple(frets))
            for f in frets:
                notes.append([c.tick, f, 0, c])
        bar_patterns[b] = (offs, bar_shapes)

    # sostenidos: solo si el sonido realmente se mantiene y hay espacio hasta la siguiente nota
    ticks = sorted({n[0] for n in notes})
    nxt = {t: (ticks[i + 1] if i + 1 < len(ticks) else None) for i, t in enumerate(ticks)}
    out = []
    for tk, f, _, c in notes:
        length = 0
        nt = nxt[tk]
        if c.sustain >= cfg["sus_min"]:
            end_t = c.time + c.sustain
            end_tick = int(tempo.tick_at(end_t - tau))
            if nt is not None:
                end_tick = min(end_tick, nt - RES // 4)        # deja una semicorchea libre
            length = (end_tick - tk) // (RES // 4) * (RES // 4)
            if length < RES // 2:
                length = 0
        out.append(Note(tk, f, max(0, int(length))))
    out.sort()
    return out


def _star_power(notes, an, tk_of, solos):
    """Frases de Star Power de 2 compases en zonas intensas, separadas al menos 8 compases."""
    if not notes:
        return []
    nb = len(an.bar_intensity)
    order = np.argsort(-an.bar_intensity)
    picked = []
    max_n = max(1, int(an.duration / 25))
    ticks = np.array([n.tick for n in notes])
    for b in order:
        if len(picked) >= max_n:
            break
        if an.bar_intensity[b] < 0.6 or b + 2 > nb:
            continue
        if any(abs(int(b) - q) < 8 for q in picked):
            continue
        a = int(tk_of(an.bar_edges[b]))
        e = int(tk_of(an.bar_edges[min(b + 2, nb)]))
        if any(not (e <= s or a >= t) for s, t in solos):
            continue
        inside = ticks[(ticks >= a) & (ticks < e)]
        if len(np.unique(inside)) < 4:
            continue
        picked.append(int(b))
    res = []
    for b in sorted(picked):
        a = int(tk_of(an.bar_edges[b]))
        e = int(tk_of(an.bar_edges[min(b + 2, nb)]))
        inside = ticks[(ticks >= a) & (ticks < e)]
        res.append((int(inside.min()), int(inside.max() - inside.min() + 1)))
    return res
