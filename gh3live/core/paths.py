"""Rutas seguras, archivos temporales controlados y localización de FFmpeg."""
import atexit
import os
import re
import shutil
import sys
import tempfile
import unicodedata
import uuid
from pathlib import Path

from .errors import AudioImportError, GH3Error

APP_DIR_NAME = "GH3LiveConverter"
_INVALID = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_RESERVED = {"CON", "PRN", "AUX", "NUL",
             *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}


def app_data_dir() -> Path:
    if sys.platform.startswith("win"):
        base = Path(os.environ.get("APPDATA") or (Path.home() / "AppData" / "Roaming"))
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local" / "share"))
    d = base / APP_DIR_NAME
    d.mkdir(parents=True, exist_ok=True)
    return d


def sanitize_name(name: str, fallback: str = "cancion", ascii_only: bool = False, max_len: int = 100) -> str:
    """Convierte un texto en un nombre de archivo/carpeta válido en Windows, macOS y Linux."""
    name = unicodedata.normalize("NFC", str(name or ""))
    if ascii_only:
        name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    name = _INVALID.sub("", name).strip().strip(".").strip()
    name = re.sub(r"\s+", " ", name)
    if not name:
        name = fallback
    if name.split(".")[0].upper() in _RESERVED:
        name = "_" + name
    return name[:max_len].rstrip(". ")


def validate_input_path(path, allowed_exts) -> Path:
    """Valida un archivo de entrada: existe, es archivo normal, no vacío y extensión permitida."""
    if path is None or "\x00" in str(path):
        raise AudioImportError("La ruta del archivo no es válida.")
    p = Path(str(path))
    try:
        p = p.expanduser().resolve(strict=True)
    except (FileNotFoundError, OSError, RuntimeError):
        raise AudioImportError(f"No se encontró el archivo:\n{path}")
    if not p.is_file():
        raise AudioImportError("La ruta seleccionada no es un archivo.")
    if p.suffix.lower() not in allowed_exts:
        raise AudioImportError(
            f"Formato '{p.suffix}' no admitido. Formatos disponibles: {', '.join(sorted(allowed_exts))}")
    if p.stat().st_size == 0:
        raise AudioImportError("El archivo está vacío (0 bytes).")
    return p


def validate_output_dir(path) -> Path:
    if path is None or "\x00" in str(path) or not str(path).strip():
        raise GH3Error("La carpeta de destino no es válida.")
    p = Path(str(path)).expanduser()
    try:
        p.mkdir(parents=True, exist_ok=True)
        p = p.resolve(strict=True)
    except OSError as e:
        raise GH3Error(f"No se puede usar la carpeta de destino: {e}")
    if not os.access(p, os.W_OK):
        raise GH3Error("No tienes permiso de escritura en la carpeta de destino.")
    return p


def unique_dir(parent: Path, name: str) -> Path:
    cand = parent / name
    i = 2
    while cand.exists():
        cand = parent / f"{name} ({i})"
        i += 1
    return cand


def secure_delete(path) -> None:
    """Sobrescribe con ceros y elimina un archivo temporal (mejor esfuerzo)."""
    p = Path(path)
    try:
        if p.is_file():
            size = p.stat().st_size
            with open(p, "r+b") as f:
                left = size
                chunk = b"\x00" * (1 << 20)
                while left > 0:
                    f.write(chunk[: min(left, len(chunk))])
                    left -= len(chunk)
                f.flush()
                os.fsync(f.fileno())
            p.unlink()
        elif p.is_dir():
            for child in p.rglob("*"):
                if child.is_file():
                    secure_delete(child)
            shutil.rmtree(p, ignore_errors=True)
    except OSError:
        shutil.rmtree(p, ignore_errors=True) if p.is_dir() else None


class TempManager:
    """Directorio temporal controlado; se elimina de forma segura al cerrar."""

    def __init__(self):
        self.root = Path(tempfile.gettempdir()) / f"gh3live-{uuid.uuid4().hex[:10]}"
        self.root.mkdir(parents=True, exist_ok=True)
        atexit.register(self.cleanup)

    def path(self, name: str) -> Path:
        return self.root / sanitize_name(name, "tmp")

    def subdir(self, name: str) -> Path:
        d = self.root / sanitize_name(name, "tmp")
        d.mkdir(parents=True, exist_ok=True)
        return d

    def cleanup(self):
        if self.root.exists():
            secure_delete(self.root)


_temp = None


def temp_manager() -> TempManager:
    global _temp
    if _temp is None:
        _temp = TempManager()
    return _temp


def find_ffmpeg():
    """Busca FFmpeg: variable GH3_FFMPEG, junto al ejecutable, PATH o el binario de imageio-ffmpeg."""
    env = os.environ.get("GH3_FFMPEG")
    if env and Path(env).is_file():
        return env
    base = getattr(sys, "_MEIPASS", None)
    if base:
        for n in ("ffmpeg.exe", "ffmpeg"):
            c = Path(base) / n
            if c.is_file():
                return str(c)
    exe_dir = Path(sys.argv[0]).resolve().parent
    for n in ("ffmpeg.exe", "ffmpeg"):
        c = exe_dir / n
        if c.is_file():
            return str(c)
    w = shutil.which("ffmpeg")
    if w:
        return w
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None
