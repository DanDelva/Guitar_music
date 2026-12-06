"""Importación de audio: validación, metadatos ID3, decodificación con FFmpeg y forma de onda.

Los formatos se registran en FORMATS; añadir uno nuevo (p. ej. OPUS) es añadir una entrada,
porque toda la decodificación pasa por FFmpeg.
"""
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from .errors import AudioImportError, CorruptAudioError
from .paths import find_ffmpeg, validate_input_path

ANALYSIS_SR = 22050

# extensión -> (nombre, es formato principal)
FORMATS = {
    ".mp3": ("MP3", True),
    ".wav": ("WAV", False),
    ".flac": ("FLAC", False),
    ".ogg": ("OGG", False),
    ".opus": ("OPUS", False),
    ".aac": ("AAC", False),
    ".m4a": ("AAC/M4A", False),
    ".wma": ("WMA", False),
    ".aiff": ("AIFF", False),
    ".aif": ("AIFF", False),
    ".alac": ("ALAC", False),
    ".mp4": ("MP4 (audio)", False),
    ".webm": ("WEBM (audio)", False),
    ".mkv": ("MKV (audio)", False),
}


@dataclass
class AudioInfo:
    path: str
    title: str = ""
    artist: str = ""
    album: str = ""
    genre: str = ""
    year: str = ""
    duration: float = 0.0
    sample_rate: int = 0
    channels: int = 0
    bitrate: int = 0
    format: str = ""
    cover: bytes = b""
    cover_mime: str = ""
    warnings: list = field(default_factory=list)

    def display_name(self):
        if self.artist and self.title:
            return f"{self.artist} - {self.title}"
        return self.title or Path(self.path).stem


@dataclass
class LoadedAudio:
    info: AudioInfo
    samples: np.ndarray            # mono float32 a ANALYSIS_SR
    sr: int
    peaks: np.ndarray              # (N, 2) min/max para dibujar la onda


def _first(tag):
    if tag is None:
        return ""
    if isinstance(tag, (list, tuple)):
        return str(tag[0]) if tag else ""
    return str(tag)


def _filename_guess(path: Path):
    stem = path.stem.replace("_", " ")
    m = re.match(r"^\s*(.+?)\s+-\s+(.+?)\s*$", stem)
    if m:
        return m.group(1), m.group(2)
    return "", stem


def read_metadata(path) -> AudioInfo:
    """Lee ID3/tags (título, artista, álbum, duración...). Si faltan, deduce del nombre del archivo."""
    p = validate_input_path(path, FORMATS.keys())
    info = AudioInfo(path=str(p), format=FORMATS[p.suffix.lower()][0])
    try:
        import mutagen
        mf = mutagen.File(str(p), easy=True)
    except Exception as e:  # mutagen lanza varios tipos (HeaderNotFoundError, MutagenError...)
        raise CorruptAudioError(
            f"No se pudo leer el archivo de audio. Puede estar dañado o no ser un {info.format} real.\nDetalle: {e}")
    if mf is None or getattr(mf, "info", None) is None:
        raise CorruptAudioError("El archivo no parece contener audio válido (cabecera no reconocida).")
    inf = mf.info
    info.duration = float(getattr(inf, "length", 0.0) or 0.0)
    info.sample_rate = int(getattr(inf, "sample_rate", 0) or 0)
    info.channels = int(getattr(inf, "channels", 0) or 0)
    info.bitrate = int(getattr(inf, "bitrate", 0) or 0)
    tags = mf.tags or {}
    info.title = _first(tags.get("title")).strip()
    info.artist = _first(tags.get("artist")).strip()
    info.album = _first(tags.get("album")).strip()
    info.genre = _first(tags.get("genre")).strip()
    info.year = _first(tags.get("date")).strip()[:4]
    g_artist, g_title = _filename_guess(p)
    if not info.title:
        info.title = g_title
    if not info.artist:
        info.artist = g_artist
    # Carátula (APIC en MP3, picture en FLAC/OGG...)
    try:
        raw = mutagen.File(str(p))
        if raw is not None and raw.tags is not None:
            if hasattr(raw.tags, "getall"):
                pics = raw.tags.getall("APIC")
                if pics:
                    info.cover, info.cover_mime = bytes(pics[0].data), pics[0].mime
            elif getattr(raw, "pictures", None):
                pic = raw.pictures[0]
                info.cover, info.cover_mime = bytes(pic.data), pic.mime
    except Exception:
        pass
    if info.duration <= 0:
        raise CorruptAudioError("No se pudo determinar la duración: el archivo está dañado o incompleto.")
    return info


def decode_mono(path, sr=ANALYSIS_SR, cancel=None, stderr_out=None) -> np.ndarray:
    """Decodifica a mono float32 con FFmpeg leyendo en bloques (permite cancelar y no duplica memoria)."""
    ff = find_ffmpeg()
    if not ff:
        raise AudioImportError(
            "No se encontró FFmpeg. Instala las dependencias (pip install -r requirements.txt) "
            "o instala FFmpeg y añádelo al PATH.")
    cmd = [ff, "-v", "error", "-nostdin", "-i", str(path), "-vn", "-ac", "1", "-ar", str(sr), "-f", "f32le", "-"]
    chunks = []
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        while True:
            if cancel is not None:
                cancel.check()
            buf = proc.stdout.read(1 << 20)
            if not buf:
                break
            chunks.append(buf)
        err = proc.stderr.read().decode("utf-8", "replace").strip()
        rc = proc.wait()
    except BaseException:
        proc.kill()
        raise
    finally:
        try:
            proc.stdout.close()
            proc.stderr.close()
        except Exception:
            pass
    data = b"".join(chunks)
    data = data[: len(data) - (len(data) % 4)]
    if rc != 0 or not data:
        short = err.splitlines()[-1] if err else "sin detalle"
        raise CorruptAudioError(f"El archivo está dañado o no se puede decodificar.\nFFmpeg: {short}")
    if stderr_out is not None and err:
        stderr_out.append(err)
    return np.frombuffer(data, dtype=np.float32).copy()


def compute_peaks(y: np.ndarray, bins: int = 4000) -> np.ndarray:
    n = len(y)
    bins = max(1, min(bins, n))
    edges = np.linspace(0, n, bins + 1).astype(int)
    out = np.zeros((bins, 2), dtype=np.float32)
    for i in range(bins):
        seg = y[edges[i]:max(edges[i + 1], edges[i] + 1)]
        out[i, 0], out[i, 1] = seg.min(), seg.max()
    return out


def load_audio(path, sr=ANALYSIS_SR, cancel=None, progress=None) -> LoadedAudio:
    """Valida, lee metadatos, decodifica y calcula la forma de onda."""
    if progress:
        progress(0.05, "Leyendo metadatos…")
    info = read_metadata(path)
    if progress:
        progress(0.2, "Decodificando audio…")
    errs = []
    y = decode_mono(info.path, sr, cancel, errs)
    dur = len(y) / sr
    if np.max(np.abs(y)) < 1e-4:
        raise CorruptAudioError("El audio está en silencio o es ilegible (amplitud casi nula).")
    if errs:
        info.warnings.append("FFmpeg reportó errores de decodificación; el archivo puede estar parcialmente dañado.")
    if info.duration and dur < info.duration * 0.9:
        info.warnings.append(
            f"El audio decodificado ({dur:.1f}s) es más corto que lo indicado en el encabezado "
            f"({info.duration:.1f}s): el archivo parece truncado.")
    info.duration = dur
    if dur < 10:
        raise AudioImportError("La canción es demasiado corta (mínimo 10 segundos) para generar una chart.")
    if progress:
        progress(0.9, "Calculando forma de onda…")
    return LoadedAudio(info=info, samples=y, sr=sr, peaks=compute_peaks(y))
