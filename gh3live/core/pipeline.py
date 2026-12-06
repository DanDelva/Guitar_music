"""Flujo completo reutilizable por la interfaz y por la línea de comandos."""
from .analysis import analyze
from .audio_io import load_audio
from .chart_gen import generate_chart
from .errors import sub_progress
from .export import ExportOptions, export_song
from .paths import temp_manager


def run_import(path, progress=None, cancel=None):
    return load_audio(path, cancel=cancel, progress=progress)


def run_analysis(loaded, use_ai_separation=False, progress=None, cancel=None):
    stems = None
    warnings = []
    if use_ai_separation:
        from . import separation
        ok, why = separation.is_available()
        if ok:
            try:
                stems = separation.separate(loaded.info.path, temp_manager().subdir("stems"), loaded.sr,
                                            sub_progress(progress, 0.0, 0.5), cancel)
            except Exception as e:
                if cancel is not None and cancel.cancelled:
                    raise
                warnings.append(f"Separación IA no disponible ({e}); se usa el audio original.")
        else:
            warnings.append(why + " Se usa el audio original.")
    lo = 0.5 if stems else 0.0
    an = analyze(loaded.samples, loaded.sr, stems=stems, progress=sub_progress(progress, lo, 1.0), cancel=cancel)
    an.warnings = warnings + an.warnings
    return an


def run_generate(analysis, info, segment=None, progress=None):
    meta = {"title": info.title, "artist": info.artist, "album": info.album}
    return generate_chart(analysis, meta=meta, segment=segment, progress=progress)


def convert_file(path, out_dir, use_ai_separation=False, options=None, progress=None, cancel=None):
    """MP3 -> carpeta de canción para Guitar Hero, en un solo paso."""
    loaded = run_import(path, sub_progress(progress, 0, 0.1), cancel)
    an = run_analysis(loaded, use_ai_separation, sub_progress(progress, 0.1, 0.6), cancel)
    chart = run_generate(an, loaded.info, progress=sub_progress(progress, 0.6, 0.7))
    res = export_song(chart, loaded.info, out_dir, an, options or ExportOptions(),
                      sub_progress(progress, 0.7, 1.0), cancel)
    return res, an, chart
