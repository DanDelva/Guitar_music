"""Exportación de la canción en una carpeta lista para Guitar Hero.

Estructura generada (estándar de customs .chart / Clone Hero, la que importan GHTCP, FastGH3,
Clone Hero, YARG y Onyx para crear paquetes de Xbox 360 / PS3):

    <Artista - Título>/
        notes.chart     chart en texto (4 dificultades, Star Power, solos, secciones)
        notes.mid       la misma chart en MIDI Harmonix (PART GUITAR)
        song.ogg        audio (Vorbis 44.1 kHz estéreo), con el offset ya aplicado
        song.ini        metadatos
        album.png/jpg   carátula (si el archivo la tenía)
        gh3live_report.json   informe de generación y validación
"""
import json
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from . import chart_format
from .errors import ExportError, ValidationFailed, sub_progress
from .paths import find_ffmpeg, sanitize_name, unique_dir, validate_output_dir
from .validate import validate_chart, validate_package


@dataclass
class ExportOptions:
    audio_format: str = "ogg"          # "ogg" (recomendado) o "mp3"
    write_midi: bool = True
    ascii_names: bool = True           # nombres sin acentos: más seguro para GHTCP/Xbox
    allow_warnings: bool = True
    xbox360: bool = False              # crear también el paquete LIVE de Guitar Hero III (motor Onyx)
    onyx_path: str = ""                # ruta de onyx.exe; vacío = buscar o descargar
    auto_download_onyx: bool = True


@dataclass
class ExportResult:
    folder: Path
    files: list
    chart_report: object
    package_report: object
    xbox_file: Path = None
    usb_folder: Path = None
    xbox_error: str = ""


def _encoders(ff):
    try:
        r = subprocess.run([ff, "-hide_banner", "-encoders"], capture_output=True, text=True, timeout=30)
        return r.stdout
    except Exception:
        return ""


def convert_audio(src, dst_dir, offset_s, fmt="ogg", cancel=None, duration=None):
    """Convierte el audio a OGG/MP3 44.1 kHz estéreo, aplicando el offset global de la chart."""
    ff = find_ffmpeg()
    if not ff:
        raise ExportError("No se encontró FFmpeg para convertir el audio.")
    enc = _encoders(ff)
    if fmt == "ogg" and "libvorbis" in enc:
        codec, ext = ["-c:a", "libvorbis", "-q:a", "6"], "ogg"
    elif fmt == "ogg" and " vorbis " in enc:
        codec, ext = ["-c:a", "vorbis", "-strict", "-2", "-b:a", "192k"], "ogg"
    else:
        codec, ext = ["-c:a", "libmp3lame", "-q:a", "2"], "mp3"
    out = Path(dst_dir) / f"song.{ext}"
    cmd = [ff, "-y", "-v", "error", "-nostdin"]
    if offset_s > 0:          # la chart va retrasada: recortar el inicio del audio
        cmd += ["-ss", f"{offset_s:.4f}"]
    cmd += ["-i", str(src), "-vn", "-map_metadata", "-1", "-ac", "2", "-ar", "44100"]
    if offset_s < 0:          # la chart va adelantada: añadir silencio al inicio
        ms = int(round(-offset_s * 1000))
        cmd += ["-af", f"adelay={ms}:all=1"]
    cmd += codec + [str(out)]
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    while True:
        try:
            proc.wait(timeout=0.25)
            break
        except subprocess.TimeoutExpired:
            if cancel is not None and cancel.cancelled:
                proc.kill()
                proc.wait()
                if out.exists():
                    out.unlink()
                cancel.check()
    err = proc.stderr.read().decode("utf-8", "replace")
    if proc.returncode != 0 or not out.is_file() or out.stat().st_size == 0:
        raise ExportError(f"No se pudo convertir el audio: {err.strip()[-300:]}")
    return out


def export_song(chart, info, out_root, analysis=None, options=None, progress=None, cancel=None) -> ExportResult:
    opts = options or ExportOptions()
    full = progress or (lambda f, m="": None)
    p = full
    p(0.02, "Validando la chart…")
    rep = validate_chart(chart, duration=info.duration, analysis=analysis)
    if not rep.ok:
        raise ValidationFailed("La chart tiene errores que impedirían jugarla:\n" + rep.text(), rep)
    if not opts.allow_warnings and rep.issues:
        raise ValidationFailed("La chart tiene avisos:\n" + rep.text(), rep)

    root = validate_output_dir(out_root)
    title = info.title or Path(info.path).stem
    artist = info.artist or "Desconocido"
    folder_name = sanitize_name(f"{artist} - {title}", "cancion", ascii_only=opts.ascii_names)
    folder = unique_dir(root, folder_name)
    tmp = folder.with_name(folder.name + ".partial")
    if tmp.exists():
        shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    try:
        if opts.xbox360:
            p = sub_progress(full, 0, 0.85)
        p(0.1, "Convirtiendo audio…")
        audio = convert_audio(info.path, tmp, chart.offset_s, opts.audio_format, cancel, info.duration)
        if cancel:
            cancel.check()
        meta = {
            "title": sanitize_name(title, "Cancion", ascii_only=opts.ascii_names, max_len=200),
            "artist": sanitize_name(artist, "Desconocido", ascii_only=opts.ascii_names, max_len=200),
            "album": sanitize_name(info.album, "", ascii_only=opts.ascii_names, max_len=200) if info.album else "",
            "genre": info.genre, "year": info.year,
            "preview_start": _preview(chart, analysis),
            "diff_guitar": _diff_rating(chart),
        }
        p(0.7, "Escribiendo notes.chart…")
        (tmp / "notes.chart").write_text(chart_format.write_chart(chart, meta, audio.name), encoding="utf-8",
                                         newline="")
        if opts.write_midi:
            p(0.76, "Escribiendo notes.mid…")
            chart_format.write_midi(chart, meta, tmp / "notes.mid")
        exported_len = info.duration - max(chart.offset_s, 0) + max(-chart.offset_s, 0)
        (tmp / "song.ini").write_text(chart_format.write_song_ini(meta, chart, int(exported_len * 1000)),
                                      encoding="utf-8", newline="")
        if info.cover:
            ext = "png" if "png" in (info.cover_mime or "") else "jpg"
            (tmp / f"album.{ext}").write_bytes(info.cover)
        p(0.85, "Verificando compatibilidad del paquete…")
        prep = validate_package(tmp, chart)
        report = {
            "app": "GH3Live Audio Converter AI",
            "source": Path(info.path).name,
            "offset_s": chart.offset_s,
            "bpm": chart.meta.get("bpm"),
            "notes": rep.stats.get("notes"),
            "sync": rep.stats.get("sync"),
            "chart_issues": [i.__dict__ for i in rep.issues],
            "package_issues": [i.__dict__ for i in prep.issues],
        }
        (tmp / "gh3live_report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
        if not prep.ok:
            raise ValidationFailed("El paquete exportado no pasó la verificación:\n" + prep.text(), prep)
        tmp.rename(folder)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    result = ExportResult(folder=folder, files=sorted(x.name for x in folder.iterdir()),
                          chart_report=rep, package_report=prep)
    if opts.xbox360:
        from . import onyx
        from .errors import Cancelled, GH3Error
        try:
            exe = onyx.find_onyx(opts.onyx_path)
            if not exe:
                if not opts.auto_download_onyx:
                    raise ExportError("Falta el motor de Xbox 360 (Onyx). Indica la ruta de onyx.exe en Exportar.")
                exe = onyx.download_onyx(sub_progress(full, 0.85, 0.9), cancel)
            result.xbox_file, result.usb_folder = onyx.build_xbox360(folder, root, exe, sub_progress(full, 0.9, 1.0),
                                                                      cancel)
        except Cancelled:
            raise
        except GH3Error as e:
            result.xbox_error = str(e)
    full(1.0, "Exportación completada")
    return result


def _preview(chart, analysis):
    if analysis is not None:
        for s in analysis.sections:
            if s["kind"] == "chorus":
                return round(max(0.0, s["start"] - chart.offset_s), 2)
    return round(max(0.0, chart.tempo.time_at(chart.end_tick()) * 0.35), 2)


def _diff_rating(chart):
    """Calificación 0–6 de song.ini según notas por segundo en Experto."""
    notes = chart.notes.get("Expert", [])
    if not notes:
        return 0
    ticks = sorted({n.tick for n in notes})
    dur = max(1.0, chart.tempo.time_at(ticks[-1]) - chart.tempo.time_at(ticks[0]))
    nps = len(ticks) / dur
    return int(min(6, max(0, round((nps - 1.5) / 1.1))))
