"""Genera canciones de prueba sintetizadas (libres de derechos) con tiempos de notas conocidos."""
import subprocess
from pathlib import Path

import numpy as np

from gh3live.core.paths import find_ffmpeg

SR = 44100


def _guitar(f, dur, sr=SR):
    t = np.arange(int(dur * sr)) / sr
    env = np.exp(-t * 3.0) * np.minimum(1, t / 0.004)
    rel = int(0.06 * sr)
    env[-rel:] *= np.linspace(1, 0, rel) ** 2          # liberación suave (sin clics)
    tone = sum((0.6 / k) * np.sin(2 * np.pi * f * k * t) for k in range(1, 7))
    return (tone * env).astype(np.float32)


def _kick(sr=SR):
    t = np.arange(int(0.25 * sr)) / sr
    return (np.sin(2 * np.pi * (50 + 80 * np.exp(-t * 30)) * t) * np.exp(-t * 18)).astype(np.float32)


def _noise(dur, decay, sr=SR, seed=0):
    rng = np.random.default_rng(seed)
    t = np.arange(int(dur * sr)) / sr
    return (rng.standard_normal(len(t)) * np.exp(-t * decay)).astype(np.float32)


def make_song(out_dir, bpm=120.0, bars=20, lead_in=0.37, name="test_song", title="Prueba Sintetica",
              artist="GH3Live Tests"):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    beat = 60.0 / bpm
    dur = lead_in + bars * 4 * beat + 2.0
    y = np.zeros(int(dur * SR), dtype=np.float32)

    def put(sig, t, gain):
        i = int(round(t * SR))
        j = min(len(y), i + len(sig))
        y[i:j] += gain * sig[: j - i]

    from scipy import signal as sps
    kick = _kick()
    snare = sps.sosfilt(sps.butter(2, [180, 5000], "band", fs=SR, output="sos"), _noise(0.2, 25, seed=1))
    snare = (snare / np.max(np.abs(snare))).astype(np.float32)
    hat = sps.sosfilt(sps.butter(4, 6000, "high", fs=SR, output="sos"), _noise(0.05, 80, seed=2))   # charles real: >6 kHz
    hat = (hat / np.max(np.abs(hat))).astype(np.float32)
    riff = [82.4, 82.4, 98.0, 110.0, 82.4, 123.5, 110.0, 98.0]               # riff en corcheas (repite)
    solo = [329.6, 392.0, 440.0, 493.9, 587.3, 523.3, 493.9, 440.0,
            392.0, 440.0, 493.9, 587.3, 659.3, 587.3, 523.3, 493.9]         # solo en semicorcheas
    onsets = []
    for b in range(bars):
        t0 = lead_in + b * 4 * beat
        for k in range(4):
            tb = t0 + k * beat
            put(kick if k in (0, 2) else snare, tb, 0.9 if k in (0, 2) else 0.5)
            put(hat, tb, 0.15)
            put(hat, tb + beat / 2, 0.1)
        if 12 <= b < 16:
            for k, f in enumerate(solo):
                t = t0 + k * beat / 4
                put(_guitar(f, 0.3), t, 0.5)
                onsets.append(t)
        else:
            for k, f in enumerate(riff):
                t = t0 + k * beat / 2
                put(_guitar(f, 0.45), t, 0.55)
                onsets.append(t)
    y /= np.max(np.abs(y)) * 1.1
    stereo = np.stack([y, y], axis=1)
    wav = out_dir / f"{name}.wav"
    import soundfile as sf
    sf.write(str(wav), stereo, SR)
    mp3 = out_dir / f"{name}.mp3"
    subprocess.run([find_ffmpeg(), "-y", "-v", "error", "-i", str(wav), "-c:a", "libmp3lame", "-q:a", "2",
                    "-id3v2_version", "3", "-metadata", f"title={title}", "-metadata", f"artist={artist}",
                    "-metadata", "album=Suite de pruebas", str(mp3)], check=True)
    return {"mp3": mp3, "wav": wav, "onsets": np.array(onsets), "bpm": bpm, "lead_in": lead_in,
            "duration": dur, "beat": beat}
