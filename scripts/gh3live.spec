# -*- mode: python ; coding: utf-8 -*-
# PyInstaller: python -m PyInstaller --noconfirm --clean scripts/gh3live.spec
import os
import sys

from PyInstaller.utils.hooks import collect_all

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
datas, binaries, hidden = [], [], []
for pkg in ("librosa", "imageio_ffmpeg", "soxr", "lazy_loader", "audioread", "mido"):
    try:
        d, b, h = collect_all(pkg)
        datas += d
        binaries += b
        hidden += h
    except Exception:
        pass
hidden += ["sklearn.cluster", "sklearn.utils._typedefs", "sklearn.neighbors._partition_nodes",
           "scipy.signal", "scipy.ndimage", "numba", "mutagen", "mido.backends"]

datas += [(os.path.join(ROOT, "gh3live", "resources"), os.path.join("gh3live", "resources"))]

a = Analysis(
    [os.path.join(ROOT, "run_app.py")],
    pathex=[ROOT],
    binaries=binaries,
    datas=datas,
    hiddenimports=hidden,
    excludes=["torch", "torchaudio", "demucs", "matplotlib", "tkinter", "IPython", "pytest"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="GH3Live Audio Converter AI",
    console=False,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="GH3Live Audio Converter AI")
