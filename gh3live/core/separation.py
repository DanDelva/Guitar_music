"""Separación de instrumentos con IA (Demucs, opcional).

Si Demucs/PyTorch no están instalados, la app sigue funcionando con el audio original.
Instalación opcional:  pip install -r requirements-ai.txt
Modelo: htdemucs_6s (voces, batería, bajo, guitarra, piano, otros). Usa GPU (CUDA) si existe.
Todo se ejecuta en local: el audio nunca se sube a ningún servidor.
"""
import importlib.util
import re
import subprocess
import sys
from pathlib import Path

from .audio_io import decode_mono
from .errors import GH3Error

MODEL = "htdemucs_6s"
STEMS = ["vocals", "drums", "bass", "guitar", "piano", "other"]


def is_available():
    if getattr(sys, "frozen", False):
        return False, "En la versión .exe la separación IA no está incluida (usa la instalación con Python)."
    if importlib.util.find_spec("demucs") is None or importlib.util.find_spec("torch") is None:
        return False, "Demucs no está instalado (opcional: pip install -r requirements-ai.txt)."
    return True, "Demucs disponible"


def device():
    try:
        import torch
        if torch.cuda.is_available():
            return "cuda", f"GPU: {torch.cuda.get_device_name(0)}"
        return "cpu", "CPU (no se detectó GPU CUDA)"
    except Exception:
        return "cpu", "CPU"


def separate(audio_path, out_dir, sr, progress=None, cancel=None):
    ok, why = is_available()
    if not ok:
        raise GH3Error(why)
    dev, _ = device()
    out_dir = Path(out_dir)
    cmd = [sys.executable, "-m", "demucs", "-n", MODEL, "-d", dev, "-o", str(out_dir), str(audio_path)]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
    pct = re.compile(r"(\d{1,3})%\|")
    tail = []
    try:
        for line in proc.stdout:
            tail = (tail + [line])[-20:]
            m = pct.search(line)
            if m and progress:
                progress(min(0.95, int(m.group(1)) / 100.0), "Separando instrumentos con IA (Demucs)…")
            if cancel is not None and cancel.cancelled:
                proc.kill()
                cancel.check()
        proc.wait()
    finally:
        if proc.poll() is None:
            proc.kill()
    if proc.returncode != 0:
        raise GH3Error("Demucs falló:\n" + "".join(tail[-5:]))
    folder = out_dir / MODEL / Path(audio_path).stem
    stems = {}
    for name in STEMS:
        f = folder / f"{name}.wav"
        if f.is_file():
            stems[name] = decode_mono(f, sr, cancel)
    if "guitar" not in stems and "other" not in stems:
        raise GH3Error("Demucs no generó la pista de guitarra.")
    n = min(len(v) for v in stems.values())
    return {k: v[:n] for k, v in stems.items()}
