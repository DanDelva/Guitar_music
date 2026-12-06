"""Conversión por línea de comandos:  python -m gh3live.cli cancion.mp3 -o salida/"""
import argparse
import sys

from .core.errors import GH3Error
from .core.export import ExportOptions
from .core.pipeline import convert_file


def main(argv=None):
    ap = argparse.ArgumentParser(description="Convierte audio en una canción para Guitar Hero.")
    ap.add_argument("audio", nargs="+", help="archivo(s) de audio (MP3, WAV, FLAC, OGG, M4A…)")
    ap.add_argument("-o", "--out", default="Canciones GH", help="carpeta de salida")
    ap.add_argument("--ai", action="store_true", help="usar separación de instrumentos con Demucs")
    ap.add_argument("--mp3", action="store_true", help="exportar audio como song.mp3 en lugar de song.ogg")
    ap.add_argument("--xbox", action="store_true", help="crear también el paquete de Xbox 360 (Guitar Hero III)")
    ap.add_argument("--onyx", default="", help="ruta de onyx.exe (si no, se busca o se descarga)")
    a = ap.parse_args(argv)
    rc = 0
    for path in a.audio:
        def prog(f, m=""):
            print(f"\r[{int(f * 100):3d}%] {m:<60}", end="", flush=True)
        try:
            opts = ExportOptions(audio_format="mp3" if a.mp3 else "ogg", xbox360=a.xbox, onyx_path=a.onyx)
            res, an, chart = convert_file(path, a.out, a.ai, opts, prog)
            print(f"\nOK  {res.folder}")
            print(f"    BPM {an.bpm:.1f} | notas: " +
                  ", ".join(f"{d} {len({n.tick for n in chart.notes[d]})}" for d in chart.notes))
            for i in res.chart_report.issues:
                print(f"    aviso: {i.message}")
            if res.usb_folder:
                print(f"    Xbox 360: copia la carpeta Content de «{res.usb_folder}» a la raíz de la USB")
            elif res.xbox_error:
                print(f"    Xbox 360 FALLÓ: {res.xbox_error}", file=sys.stderr)
                rc = 1
        except GH3Error as e:
            print(f"\nERROR {path}: {e}", file=sys.stderr)
            rc = 1
    return rc


if __name__ == "__main__":
    sys.exit(main())
