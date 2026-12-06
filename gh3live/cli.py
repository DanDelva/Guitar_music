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
    ap.add_argument("--xbox", action="store_true", help="crear también el paquete GH3Live de Xbox 360 (Guitar Hero III)")
    ap.add_argument("--biblioteca", default="", help="carpeta con tus paquetes GH3 para el gh3_custom_cache")
    ap.add_argument("--cache", action="store_true",
                    help="solo crear gh3_custom_cache con los paquetes dados (los argumentos son paquetes …_gh3live)")
    a = ap.parse_args(argv)
    rc = 0
    if a.cache:
        from pathlib import Path

        from .core import gh3xbox
        out = Path(a.out)
        out.mkdir(parents=True, exist_ok=True)
        try:
            n = gh3xbox.build_custom_cache(a.audio, out / "gh3_custom_cache")
            print(f"OK  gh3_custom_cache con {n} canciones en {out}")
            return 0
        except GH3Error as e:
            print(f"ERROR: {e}", file=sys.stderr)
            return 1
    for path in a.audio:
        def prog(f, m=""):
            print(f"\r[{int(f * 100):3d}%] {m:<60}", end="", flush=True)
        try:
            opts = ExportOptions(audio_format="mp3" if a.mp3 else "ogg", xbox360=a.xbox, xbox_library=a.biblioteca)
            res, an, chart = convert_file(path, a.out, a.ai, opts, prog)
            print(f"\nOK  {res.folder}")
            print(f"    BPM {an.bpm:.1f} | notas: " +
                  ", ".join(f"{d} {len({n.tick for n in chart.notes[d]})}" for d in chart.notes))
            for i in res.chart_report.issues:
                print(f"    aviso: {i.message}")
            if res.usb_folder:
                print(f"    Xbox 360: {res.xbox_file.name} + gh3_custom_cache ({res.cache_songs} canciones). "
                      f"Copia la carpeta Content de «{res.usb_folder}» a la raíz de la USB")
            elif res.xbox_error:
                print(f"    Xbox 360 FALLÓ: {res.xbox_error}", file=sys.stderr)
                rc = 1
        except GH3Error as e:
            print(f"\nERROR {path}: {e}", file=sys.stderr)
            rc = 1
    return rc


if __name__ == "__main__":
    sys.exit(main())
