"""Validaciones de jugabilidad y de compatibilidad con Guitar Hero."""
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from .chart_format import (TRACK_NAMES, chart_notes_from_parsed, parse_chart, parse_ini,
                           read_midi_guitar, tempo_from_parsed)
from .models import DIFFICULTIES, DIFF_ES
from .paths import find_ffmpeg

CHORD_SPAN = {"Expert": {2: 3, 3: 3}, "Hard": {2: 2}, "Medium": {2: 1}, "Easy": {}}
MIN_GAP = {"Expert": 0.06, "Hard": 0.09, "Medium": 0.15, "Easy": 0.24}
RUN_LIMIT = {"Expert": 16, "Hard": 12, "Medium": 10, "Easy": 8}


@dataclass
class Issue:
    severity: str        # "error" | "aviso"
    diff: str
    message: str
    tick: int = -1


@dataclass
class Report:
    issues: list = field(default_factory=list)
    stats: dict = field(default_factory=dict)

    @property
    def errors(self):
        return [i for i in self.issues if i.severity == "error"]

    @property
    def ok(self):
        return not self.errors

    def add(self, sev, diff, msg, tick=-1):
        self.issues.append(Issue(sev, diff, msg, tick))

    def text(self):
        if not self.issues:
            return "Sin problemas detectados."
        return "\n".join(f"[{i.severity.upper()}] {DIFF_ES.get(i.diff, i.diff)}: {i.message}" for i in self.issues)


def validate_chart(chart, duration=None, analysis=None) -> Report:
    rep = Report()
    if not chart.tempo.events or chart.tempo.events[0][0] != 0:
        rep.add("error", "-", "Falta el tempo inicial en el tick 0.")
    counts = {}
    for d in DIFFICULTIES:
        notes = sorted(chart.notes.get(d, []))
        counts[d] = len({n.tick for n in notes})
        if not notes:
            rep.add("error", d, "La dificultad no tiene notas.")
            continue
        keys = [n.key for n in notes]
        if len(keys) != len(set(keys)):
            rep.add("error", d, "Hay notas duplicadas (mismo tiempo y traste).")
        nf = 3 if d == "Easy" else 4 if d == "Medium" else 5
        by_tick = {}
        for n in notes:
            if n.tick < 0:
                rep.add("error", d, "Nota en tiempo negativo.", n.tick)
            if not 0 <= n.fret <= 4:
                rep.add("error", d, f"Traste inválido {n.fret}.", n.tick)
            elif n.fret >= nf:
                rep.add("aviso", d, f"Traste {n.fret + 1} poco habitual para esta dificultad.", n.tick)
            if n.length < 0:
                rep.add("error", d, "Duración de sostenido negativa.", n.tick)
            by_tick.setdefault(n.tick, []).append(n)
        ticks = sorted(by_tick)
        times = chart.tempo.time_at(np.array(ticks)) + chart.offset_s
        # acordes
        for tk in ticks:
            grp = by_tick[tk]
            size = len(grp)
            if size > 1:
                span = max(n.fret for n in grp) - min(n.fret for n in grp)
                allowed = CHORD_SPAN[d].get(size)
                if size > 3 or allowed is None:
                    rep.add("error", d, f"Acorde de {size} notas no permitido en esta dificultad.", tk)
                elif span > allowed:
                    rep.add("error", d, f"Acorde demasiado abierto (separación {span}).", tk)
        # separación, saltos imposibles, sostenidos solapados
        bad_gap = 0
        for i in range(1, len(ticks)):
            gap = times[i] - times[i - 1]
            if gap < MIN_GAP[d] - 1e-6:
                bad_gap += 1
            prev, cur = by_tick[ticks[i - 1]], by_tick[ticks[i]]
            jump = abs(np.mean([n.fret for n in cur]) - np.mean([n.fret for n in prev]))
            if jump >= 3 and gap < 0.09:
                rep.add("error", d, "Salto de traste imposible (demasiado rápido).", ticks[i])
            for n in prev:
                if n.length and ticks[i - 1] + n.length >= ticks[i]:
                    rep.add("error", d, "Un sostenido se solapa con la nota siguiente.", ticks[i - 1])
        if bad_gap:
            rep.add("aviso", d, f"{bad_gap} notas más juntas de lo recomendado ({MIN_GAP[d] * 1000:.0f} ms).")
        # repetición excesiva
        roots = [by_tick[t][0].fret for t in ticks]
        run, best = 1, 1
        for i in range(1, len(roots)):
            run = run + 1 if roots[i] == roots[i - 1] else 1
            best = max(best, run)
        if best > RUN_LIMIT[d]:
            rep.add("aviso", d, f"Patrón muy repetitivo: {best} notas seguidas en el mismo traste.")
        if duration and len(times) and times[-1] > duration:
            rep.add("error", d, "Hay notas después del final del audio.", ticks[-1])
    # escalado de dificultad
    order = ["Easy", "Medium", "Hard", "Expert"]
    for lo, hi in zip(order, order[1:]):
        if counts.get(lo, 0) > counts.get(hi, 0):
            rep.add("error", lo, f"Tiene más notas que {DIFF_ES[hi]}: dificultades mal escaladas.")
        elif counts.get(hi, 0) >= 20 and counts.get(lo, 0) > 0.95 * counts[hi]:
            rep.add("aviso", lo, f"Casi igual de densa que {DIFF_ES[hi]}.")
    if analysis is not None:
        from .sync import estimate_offset
        s = estimate_offset(chart, analysis)
        rep.stats["sync"] = s
        if s["n"] >= 10 and s["in_sync_pct"] < 55:
            rep.add("aviso", "Expert", f"Solo el {s['in_sync_pct']}% de las notas coincide con un ataque del audio "
                                       f"(±35 ms). Revisa el offset (sugerido {s['suggested_ms']} ms).")
    rep.stats["notes"] = counts
    return rep


def probe_duration(path):
    ff = find_ffmpeg()
    if not ff:
        return None
    r = subprocess.run([ff, "-v", "error", "-nostdin", "-i", str(path), "-f", "null", "-"],
                       capture_output=True, text=True)
    if r.returncode != 0:
        return -1.0
    r = subprocess.run([ff, "-hide_banner", "-nostdin", "-i", str(path)], capture_output=True, text=True)
    import re
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+\.\d+)", r.stderr)
    if not m:
        return None
    h, mi, s = m.groups()
    return int(h) * 3600 + int(mi) * 60 + float(s)


def validate_package(folder, original_chart=None) -> Report:
    """Comprueba la carpeta exportada tal como la leerán Guitar Hero/Clone Hero/Onyx."""
    rep = Report()
    folder = Path(folder)
    chart_p, ini_p, mid_p = folder / "notes.chart", folder / "song.ini", folder / "notes.mid"
    for p in (chart_p, ini_p):
        if not p.is_file():
            rep.add("error", "-", f"Falta el archivo {p.name}.")
    if rep.errors:
        return rep
    try:
        parsed = parse_chart(chart_p.read_text(encoding="utf-8"))
    except Exception as e:
        rep.add("error", "-", f"notes.chart no se puede leer: {e}")
        return rep
    song = dict(parsed.get("Song", []))
    if "Resolution" not in song:
        rep.add("error", "-", "notes.chart: falta Resolution en [Song].")
    sync = parsed.get("SyncTrack", [])
    if not any(k == "0" and v.startswith("B ") for k, v in sync):
        rep.add("error", "-", "notes.chart: falta el tempo (B) en el tick 0.")
    if not any(k == "0" and v.startswith("TS ") for k, v in sync):
        rep.add("aviso", "-", "notes.chart: falta el compás (TS) en el tick 0.")
    for sec in parsed:
        if sec not in ("Song", "SyncTrack", "Events") and sec not in TRACK_NAMES.values():
            rep.add("aviso", "-", f"Sección desconocida [{sec}].")
    for k, v in parsed.get(TRACK_NAMES["Expert"], []):
        p = v.split()
        if p[0] == "N" and not (0 <= int(p[1]) <= 7):
            rep.add("error", "Expert", f"Nota con valor inválido N {p[1]}.")
    notes = chart_notes_from_parsed(parsed)
    for d in DIFFICULTIES:
        if not notes[d]:
            rep.add("error", d, "notes.chart no contiene esta dificultad.")
    if original_chart is not None:
        for d in DIFFICULTIES:
            if notes[d] != sorted(original_chart.notes[d]):
                rep.add("error", d, "Las notas escritas no coinciden con la chart (fallo de integridad).")
    stream = song.get("MusicStream", "").strip('"')
    audio = folder / stream if stream else None
    if not audio or not audio.is_file():
        rep.add("error", "-", f"No existe el audio indicado en MusicStream ({stream}).")
    else:
        dur = probe_duration(audio)
        if dur is not None and dur < 0:
            rep.add("error", "-", f"El audio {audio.name} está dañado (FFmpeg no puede decodificarlo).")
        elif dur:
            tm = tempo_from_parsed(parsed)
            last = max((n.tick + n.length for d in DIFFICULTIES for n in notes[d]), default=0)
            if tm.time_at(last) > dur + 0.05:
                rep.add("error", "-", "La chart dura más que el audio exportado.")
            rep.stats["audio_seconds"] = round(dur, 2)
    ini = parse_ini(ini_p.read_text(encoding="utf-8"))
    if "song" not in ini or not ini["song"].get("name"):
        rep.add("error", "-", "song.ini sin sección [song] o sin nombre.")
    if mid_p.is_file():
        try:
            mg = read_midi_guitar(mid_p)
            for d in DIFFICULTIES:
                if len({t for t, _ in mg[d]}) != len({n.tick for n in notes[d]}):
                    rep.add("error", d, "notes.mid y notes.chart no tienen el mismo número de notas.")
        except Exception as e:
            rep.add("error", "-", f"notes.mid no se puede leer: {e}")
    rep.stats["files"] = sorted(p.name for p in folder.iterdir())
    return rep
