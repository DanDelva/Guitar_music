"""Escritura y lectura de los formatos reales de Guitar Hero personalizados.

- notes.chart : formato de texto (Feedback/Moonscraper), lo importan GH3 PC (GHTCP), Clone Hero,
  YARG, FastGH3 y Onyx (que lo convierte a paquetes de Xbox 360 / PS3).
- notes.mid   : formato MIDI de Harmonix (pista "PART GUITAR"), estándar de Guitar Hero II/Rock Band
  que también usan Onyx, Clone Hero y YARG.
- song.ini    : metadatos de la canción (formato Frets on Fire / Clone Hero).

Referencias en docs/FORMATO_GUITAR_HERO.md.
"""
import re

from .models import DIFFICULTIES, Chart, Note
from .tempo import TempoMap

TRACK_NAMES = {d: f"{d}Single" for d in DIFFICULTIES}
MIDI_BASE = {"Easy": 60, "Medium": 72, "Hard": 84, "Expert": 96}
MIDI_PPQ = 480
MIDI_STAR = 116
MIDI_SOLO = 103


def _q(s):
    return str(s or "").replace('"', "'").replace("\n", " ").strip()


# ---------------------------------------------------------------- .chart
def write_chart(chart: Chart, meta: dict, music_stream: str) -> str:
    res = chart.resolution
    L = ["[Song]", "{"]
    L.append(f'  Name = "{_q(meta.get("title"))}"')
    L.append(f'  Artist = "{_q(meta.get("artist"))}"')
    L.append(f'  Charter = "{_q(meta.get("charter", "GH3Live Audio Converter AI"))}"')
    if meta.get("album"):
        L.append(f'  Album = "{_q(meta.get("album"))}"')
    if meta.get("year"):
        L.append(f'  Year = ", {_q(meta.get("year"))}"')
    L.append("  Offset = 0")
    L.append(f"  Resolution = {res}")
    L.append("  Player2 = bass")
    L.append(f"  Difficulty = {int(meta.get('difficulty', 0))}")
    L.append(f"  PreviewStart = {float(meta.get('preview_start', 0.0)):.2f}")
    L.append("  PreviewEnd = 0")
    L.append(f'  Genre = "{_q(meta.get("genre") or "rock")}"')
    L.append('  MediaType = "cd"')
    L.append(f'  MusicStream = "{music_stream}"')
    L.append("}")

    L += ["[SyncTrack]", "{"]
    ev = [(t, 0, f"TS {n}" if e == 2 else f"TS {n} {e}") for t, n, e in chart.tempo.time_sigs]
    ev += [(t, 1, f"B {b}") for t, b in chart.tempo.events]
    for t, _, s in sorted(ev):
        L.append(f"  {t} = {s}")
    L.append("}")

    L += ["[Events]", "{"]
    end_tick = chart.end_tick() + res * 4
    for sec in sorted(chart.sections):
        name = sec[2] if len(sec) > 2 else sec[1]
        L.append(f'  {int(sec[0])} = E "section {_q(name)}"')
    L.append(f'  {end_tick} = E "end"')
    L.append("}")

    for d in reversed(DIFFICULTIES):          # Expert, Hard, Medium, Easy
        notes = chart.notes.get(d, [])
        if not notes:
            continue
        L += [f"[{TRACK_NAMES[d]}]", "{"]
        items = []
        for tk, ln in chart.star_power.get(d, []):
            items.append((int(tk), 0, f"S 2 {int(ln)}"))
        for s, e in chart.solos:
            items.append((int(s), 1, "E solo"))
            items.append((int(e), 3, "E soloend"))
        for n in notes:
            items.append((n.tick, 2, f"N {n.fret} {n.length}"))
        for t, _, s in sorted(items):
            L.append(f"  {t} = {s}")
        L.append("}")
    return "\r\n".join(L) + "\r\n"


_LINE = re.compile(r"^\s*(\S+)\s*=\s*(.*?)\s*$")


def parse_chart(text: str) -> dict:
    """Parser tolerante: devuelve {sección: [(clave, valor), ...]}."""
    text = text.lstrip("﻿")
    sections, cur, body = {}, None, False
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("[") and line.endswith("]"):
            cur = line[1:-1]
            sections[cur] = []
            body = False
        elif line == "{":
            body = True
        elif line == "}":
            body = False
            cur = None
        elif cur is not None and body:
            m = _LINE.match(line)
            if not m:
                raise ValueError(f"Línea inválida en [{cur}]: {line}")
            sections[cur].append((m.group(1), m.group(2)))
    return sections


def chart_notes_from_parsed(parsed: dict) -> dict:
    out = {}
    for d, name in TRACK_NAMES.items():
        notes = []
        for k, v in parsed.get(name, []):
            parts = v.split()
            if parts and parts[0] == "N":
                notes.append(Note(int(k), int(parts[1]), int(parts[2])))
        out[d] = sorted(notes)
    return out


# ---------------------------------------------------------------- notes.mid
def write_midi(chart: Chart, meta: dict, path) -> None:
    import mido

    f = 0.0 + MIDI_PPQ / chart.resolution

    def mt(tick):
        return int(round(tick * f))

    mid = mido.MidiFile(type=1, ticks_per_beat=MIDI_PPQ)

    def track(name, events):
        tr = mido.MidiTrack()
        tr.append(mido.MetaMessage("track_name", name=name, time=0))
        last = 0
        for t, _, msg in sorted(events, key=lambda e: (e[0], e[1])):
            msg.time = t - last
            last = t
            tr.append(msg)
        tr.append(mido.MetaMessage("end_of_track", time=0))
        mid.tracks.append(tr)

    ev = []
    for t, n, e in chart.tempo.time_sigs:
        ev.append((mt(t), 0, mido.MetaMessage("time_signature", numerator=n, denominator=2 ** e)))
    for t, b in chart.tempo.events:
        ev.append((mt(t), 1, mido.MetaMessage("set_tempo", tempo=int(round(60e6 / (b / 1000.0))))))
    track(_q(meta.get("title")) or "song", ev)

    ev = []
    min_len = MIDI_PPQ // 8
    for d in DIFFICULTIES:
        for n in chart.notes.get(d, []):
            pitch = MIDI_BASE[d] + n.fret
            a = mt(n.tick)
            b = a + max(min_len, mt(n.length)) if n.length else a + min_len
            ev.append((a, 2, mido.Message("note_on", note=pitch, velocity=100)))
            ev.append((b, 0, mido.Message("note_off", note=pitch, velocity=0)))
    sp_src = chart.star_power.get("Expert") or []
    for tk, ln in sp_src:
        ev.append((mt(tk), 2, mido.Message("note_on", note=MIDI_STAR, velocity=100)))
        ev.append((mt(tk + ln), 0, mido.Message("note_off", note=MIDI_STAR, velocity=0)))
    for s, e in chart.solos:
        ev.append((mt(s), 2, mido.Message("note_on", note=MIDI_SOLO, velocity=100)))
        ev.append((mt(e), 0, mido.Message("note_off", note=MIDI_SOLO, velocity=0)))
    track("PART GUITAR", ev)

    ev = []
    for sec in sorted(chart.sections):
        name = sec[2] if len(sec) > 2 else sec[1]
        ev.append((mt(sec[0]), 1, mido.MetaMessage("text", text=f"[section {name}]")))
    end = mt(chart.end_tick() + chart.resolution * 2)
    ev.append((end, 1, mido.MetaMessage("text", text="[music_end]")))
    ev.append((end + MIDI_PPQ, 1, mido.MetaMessage("text", text="[end]")))
    track("EVENTS", ev)
    mid.save(str(path))


def read_midi_guitar(path) -> dict:
    """Lee la pista PART GUITAR de un notes.mid y devuelve las notas por dificultad (ticks MIDI)."""
    import mido
    mid = mido.MidiFile(str(path))
    out = {d: [] for d in DIFFICULTIES}
    for tr in mid.tracks:
        if tr.name != "PART GUITAR":
            continue
        t = 0
        for msg in tr:
            t += msg.time
            if msg.type == "note_on" and msg.velocity > 0:
                for d, base in MIDI_BASE.items():
                    if base <= msg.note <= base + 4:
                        out[d].append((t, msg.note - base))
    return out


# ---------------------------------------------------------------- song.ini
def write_song_ini(meta: dict, chart: Chart, song_length_ms: int) -> str:
    diff = int(meta.get("diff_guitar", 3))
    lines = ["[song]",
             f"name = {_q(meta.get('title'))}",
             f"artist = {_q(meta.get('artist'))}",
             f"album = {_q(meta.get('album'))}",
             f"genre = {_q(meta.get('genre') or 'rock')}",
             f"year = {_q(meta.get('year'))}",
             f"charter = {_q(meta.get('charter', 'GH3Live Audio Converter AI'))}",
             f"song_length = {int(song_length_ms)}",
             f"preview_start_time = {int(float(meta.get('preview_start', 0)) * 1000)}",
             f"diff_guitar = {diff}",
             "diff_band = -1",
             "delay = 0",
             "loading_phrase = Chart generada con GH3Live Audio Converter AI",
             ""]
    return "\r\n".join(lines)


def parse_ini(text: str) -> dict:
    out, sec = {}, None
    for line in text.lstrip("﻿").splitlines():
        line = line.strip()
        if not line or line.startswith(";") or line.startswith("#"):
            continue
        if line.startswith("[") and line.endswith("]"):
            sec = line[1:-1].lower()
            out[sec] = {}
        elif "=" in line and sec is not None:
            k, v = line.split("=", 1)
            out[sec][k.strip().lower()] = v.strip()
    return out


def tempo_from_parsed(parsed: dict) -> TempoMap:
    res = int(dict(parsed["Song"]).get("Resolution", "192"))
    tempos, ts = [], []
    for k, v in parsed.get("SyncTrack", []):
        p = v.split()
        if p[0] == "B":
            tempos.append((int(k), int(p[1])))
        elif p[0] == "TS":
            ts.append((int(k), int(p[1]), int(p[2]) if len(p) > 2 else 2))
    return TempoMap(tempos, ts, res)
