"""Punto de entrada de la aplicación de escritorio."""
import os
import sys


def selftest():
    """Comprobación sin interfaz: genera un audio de prueba, lo convierte y valida el paquete."""
    import tempfile
    from pathlib import Path

    import numpy as np

    from .core.paths import find_ffmpeg
    from .core.pipeline import convert_file

    print("FFmpeg:", find_ffmpeg())
    sr, bpm = 44100, 120
    t = np.arange(int(20 * sr)) / sr
    y = np.zeros_like(t, dtype=np.float32)
    for k, start in enumerate(np.arange(0.5, 19.5, 60 / bpm / 2)):
        i = int(start * sr)
        n = min(len(y) - i, int(0.3 * sr))
        f = [110, 147, 165, 196][k % 4]
        y[i:i + n] += (np.sin(2 * np.pi * f * t[:n]) * np.exp(-t[:n] * 8)).astype(np.float32)
    tmp = Path(tempfile.mkdtemp(prefix="gh3live-selftest-"))
    wav = tmp / "selftest.wav"
    import wave
    with wave.open(str(wav), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((np.clip(y / np.abs(y).max(), -1, 1) * 32000).astype("<i2").tobytes())
    from .core.export import ExportOptions
    res, an, chart = convert_file(str(wav), tmp / "out",
                                  options=ExportOptions(xbox360=True, xbox_library=str(tmp / "biblioteca")))
    print(f"BPM detectado: {an.bpm:.1f} (esperado {bpm})")
    print("Archivos:", ", ".join(res.files))
    print("Paquete:", res.package_report.text())
    xbox_ok = False
    if res.xbox_file:
        from .core.gh3xbox import STFSReader
        xbox_ok = STFSReader(res.xbox_file.read_bytes()).verify() and res.cache_songs == 1
        print("Xbox 360:", res.xbox_file.name, "+ gh3_custom_cache", "OK" if xbox_ok else "FALLÓ")
    else:
        print("Xbox 360 FALLÓ:", res.xbox_error)
    ok = res.package_report.ok and abs(an.bpm - bpm) < 3 and xbox_ok
    print("AUTOPRUEBA:", "OK" if ok else "FALLÓ")
    from .core.paths import app_data_dir
    log = app_data_dir() / "selftest.log"
    log.write_text(f"BPM {an.bpm:.1f}\nArchivos: {', '.join(res.files)}\n{res.package_report.text()}\n"
                   f"Xbox 360: {'OK' if xbox_ok else 'FALLO ' + res.xbox_error}\n"
                   f"AUTOPRUEBA: {'OK' if ok else 'FALLO'}\n", encoding="utf-8")
    return 0 if ok else 1


def main():
    if "--selftest" in sys.argv:
        return selftest()
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication

    from . import APP_NAME
    from .ui.main_window import MainWindow
    from .ui.theme import QSS

    if hasattr(Qt, "HighDpiScaleFactorRoundingPolicy"):
        QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName("GH3Live")
    app.setStyle("Fusion")
    app.setStyleSheet(QSS)
    win = MainWindow()
    win.show()
    if len(sys.argv) > 1 and os.path.isfile(sys.argv[1]):
        win.import_file(sys.argv[1])
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
