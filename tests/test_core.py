"""Pruebas unitarias y de integración del motor (importación → análisis → chart → exportación)."""
import numpy as np
import pytest

from gh3live.core import sync
from gh3live.core.audio_io import load_audio, read_metadata
from gh3live.core.analysis import AnalysisResult, analyze
from gh3live.core.chart_format import (chart_notes_from_parsed, parse_chart, parse_ini, read_midi_guitar,
                                       write_chart)
from gh3live.core.chart_gen import generate_chart
from gh3live.core.db import Database
from gh3live.core.editor_model import ChartEditor
from gh3live.core.errors import AudioImportError, CancelToken, Cancelled, CorruptAudioError
from gh3live.core.export import ExportOptions, export_song
from gh3live.core.models import DIFFICULTIES, Chart
from gh3live.core.paths import sanitize_name
from gh3live.core.tempo import RES, build_tempo_map
from gh3live.core.validate import validate_chart, validate_package

from .synth import make_song


@pytest.fixture(scope="session")
def song(tmp_path_factory):
    return make_song(tmp_path_factory.mktemp("audio"))


@pytest.fixture(scope="session")
def loaded(song):
    return load_audio(str(song["mp3"]))


@pytest.fixture(scope="session")
def an(loaded):
    return analyze(loaded.samples, loaded.sr)


@pytest.fixture()
def chart(an, loaded):
    return generate_chart(an, meta={"title": loaded.info.title, "artist": loaded.info.artist})


# ---------------------------------------------------------------- importación
def test_import_metadata(song, loaded):
    assert loaded.info.title == "Prueba Sintetica"
    assert loaded.info.artist == "GH3Live Tests"
    assert loaded.info.album == "Suite de pruebas"
    assert abs(loaded.info.duration - song["duration"]) < 0.2
    assert loaded.peaks.shape[1] == 2 and len(loaded.peaks) > 100


def test_import_wav_supported(song):
    la = load_audio(str(song["wav"]))
    assert la.info.format == "WAV"


def test_corrupt_file_detected(tmp_path):
    bad = tmp_path / "roto.mp3"
    bad.write_bytes(np.random.default_rng(0).bytes(50000))
    with pytest.raises(CorruptAudioError):
        load_audio(str(bad))


def test_invalid_paths(tmp_path):
    with pytest.raises(AudioImportError):
        read_metadata(str(tmp_path / "no_existe.mp3"))
    (tmp_path / "vacio.mp3").write_bytes(b"")
    with pytest.raises(AudioImportError):
        read_metadata(str(tmp_path / "vacio.mp3"))
    (tmp_path / "x.txt").write_text("hola")
    with pytest.raises(AudioImportError):
        read_metadata(str(tmp_path / "x.txt"))


def test_cancel_decoding(song):
    tok = CancelToken()
    tok.cancel()
    with pytest.raises(Cancelled):
        load_audio(str(song["mp3"]), cancel=tok)


# ---------------------------------------------------------------- análisis
def test_bpm_detection(an, song):
    assert abs(an.bpm - song["bpm"]) / song["bpm"] < 0.02
    assert an.meter == 4


def test_onsets_match_real_notes(an, song):
    err = np.array([np.min(np.abs(an.onset_times - o)) for o in song["onsets"]])
    assert np.mean(err < 0.03) > 0.9            # >90 % de las notas reales detectadas a ±30 ms


def test_solo_and_riffs_detected(an, song):
    solo_start = song["lead_in"] + 12 * 4 * song["beat"]
    assert any(abs(s - solo_start) < 2 * song["beat"] for s, _ in an.solos)
    assert len(an.riff_bars()) >= 8              # el riff se repite


def test_analysis_serialization(an):
    back = AnalysisResult.from_dict(an.to_dict())
    assert np.allclose(back.onset_times, an.onset_times)
    assert back.solos == an.solos


# ---------------------------------------------------------------- tempo
def test_tempo_map_roundtrip():
    beats = 0.4 + np.arange(40) * 0.5
    tm, n_pre, const = build_tempo_map(beats)
    assert const
    for i, b in enumerate(beats):
        assert abs(tm.time_at((i + n_pre) * RES) - b) < 0.002
    t = np.linspace(0, 20, 50)
    assert np.allclose(tm.time_at(tm.tick_at_float(t)), t, atol=1e-6)


def test_variable_tempo_no_drift():
    iv = np.concatenate([np.full(20, 0.5), np.linspace(0.5, 0.4, 20), np.full(20, 0.4)])
    beats = 0.3 + np.concatenate([[0], np.cumsum(iv)])
    tm, n_pre, const = build_tempo_map(beats)
    assert not const
    errs = [abs(tm.time_at((i + n_pre) * RES) - b) for i, b in enumerate(beats)]
    assert max(errs) < 0.012


# ---------------------------------------------------------------- generación
def test_notes_synced_with_audio(chart, song):
    for d in DIFFICULTIES:
        times = np.array([chart.audio_time(n.tick) for n in chart.notes[d]])
        err = np.array([np.min(np.abs(song["onsets"] - t)) for t in times])
        assert np.mean(err < 0.03) > 0.95, d


def test_difficulty_scaling(chart):
    c = {d: len({n.tick for n in chart.notes[d]}) for d in DIFFICULTIES}
    assert c["Easy"] < c["Medium"] < c["Hard"] < c["Expert"]
    assert max(n.fret for n in chart.notes["Easy"]) <= 2
    assert max(n.fret for n in chart.notes["Medium"]) <= 3
    # las dificultades bajas son subconjuntos de las altas (como en los juegos oficiales)
    for lo, hi in zip(DIFFICULTIES, DIFFICULTIES[1:]):
        assert {n.tick for n in chart.notes[lo]} <= {n.tick for n in chart.notes[hi]}


def test_chart_valid_and_not_random(an, chart):
    rep = validate_chart(chart, duration=an.duration, analysis=an)
    assert rep.ok, rep.text()
    again = generate_chart(an, meta={})
    assert again.notes == chart.notes            # determinista: mismo audio → misma chart


def test_riff_repeats_same_pattern(an, chart):
    # compases que el análisis marca como repetición deben tener el mismo patrón de trastes
    same = 0
    total = 0
    for b in an.riff_bars()[:6]:
        src = int(an.bar_repeat_of[b])

        def pattern(i):
            a = int(round(chart.tempo.tick_at_float(an.bar_edges[i] - chart.offset_s) / 48) * 48)
            e = int(round(chart.tempo.tick_at_float(an.bar_edges[i + 1] - chart.offset_s) / 48) * 48)
            return [(n.tick - a, n.fret) for n in chart.notes["Expert"] if a <= n.tick < e]

        total += 1
        same += pattern(b) == pattern(src)
    assert total and same / total >= 0.5


def test_segment_selection(an):
    c = generate_chart(an, meta={}, segment=(5.0, 15.0))
    ts = [c.audio_time(n.tick) for n in c.notes["Expert"]]
    assert min(ts) >= 4.9 and max(ts) <= 15.1


# ---------------------------------------------------------------- sincronización
def test_offset_detection_and_correction(an, chart):
    base = sync.estimate_offset(chart, an)
    assert abs(base["suggested_ms"]) < 10
    sync.apply_global_offset(chart, 40)          # desincroniza 40 ms
    rep = sync.estimate_offset(chart, an)
    assert abs(rep["suggested_ms"] + 40) < 12
    ed = ChartEditor(chart, an)
    ed.auto_sync()
    assert abs(sync.estimate_offset(ed.chart, an)["suggested_ms"]) < 10


def test_change_bpm_keeps_audio_times(chart, an):
    before = [chart.audio_time(n.tick) for n in chart.notes["Hard"]]
    sync.set_constant_bpm(chart, an.bpm * 2)
    after = [chart.audio_time(n.tick) for n in chart.notes["Hard"]]
    assert np.max(np.abs(np.array(before) - np.array(after))) < 0.004


def test_correct_timing_moves_late_notes(chart, an):
    n0 = chart.notes["Expert"][10]
    chart.notes["Expert"][10] = type(n0)(n0.tick + 12, n0.fret, 0)   # ~31 ms tarde
    chart.sort()
    moved = sync.correct_timing(chart, an, "Expert")
    assert moved >= 1
    assert any(n.tick == n0.tick for n in chart.notes["Expert"])


# ---------------------------------------------------------------- editor
def test_editor_undo_redo(chart):
    ed = ChartEditor(chart)
    n = len(ed.notes)
    assert ed.add_note(10 * RES + 24, 4)
    assert len(ed.notes) == n + 1
    ed.move_notes({(10 * RES + 24, 4)}, RES, -1)
    assert any(x.key == (11 * RES + 24, 3) for x in ed.notes)
    ed.delete_notes({(11 * RES + 24, 3)})
    assert len(ed.notes) == n
    ed.undo(); ed.undo()
    assert any(x.key == (10 * RES + 24, 4) for x in ed.notes)
    ed.redo()
    assert any(x.key == (11 * RES + 24, 3) for x in ed.notes)
    ed.set_difficulty("Easy")
    assert ed.notes is ed.chart.notes["Easy"]


# ---------------------------------------------------------------- formatos y exportación
def test_chart_text_roundtrip(chart):
    txt = write_chart(chart, {"title": "T", "artist": "A"}, "song.ogg")
    parsed = parse_chart(txt)
    assert dict(parsed["Song"])["Resolution"] == "192"
    assert chart_notes_from_parsed(parsed) == {d: sorted(chart.notes[d]) for d in DIFFICULTIES}
    assert any(v.startswith("B ") for k, v in parsed["SyncTrack"] if k == "0")


def test_export_package(chart, loaded, an, tmp_path):
    res = export_song(chart, loaded.info, tmp_path, an, ExportOptions())
    files = set(res.files)
    assert {"notes.chart", "notes.mid", "song.ini", "song.ogg"} <= files
    assert res.package_report.ok, res.package_report.text()
    ini = parse_ini((res.folder / "song.ini").read_text(encoding="utf-8"))
    assert ini["song"]["name"] == "Prueba Sintetica"
    mid = read_midi_guitar(res.folder / "notes.mid")
    assert len(mid["Expert"]) == len(chart.notes["Expert"])
    # integridad: el paquete vuelve a validar desde disco
    assert validate_package(res.folder, chart).ok
    # el offset se aplica en el audio exportado (silencio añadido si es negativo)
    dur = res.package_report.stats["audio_seconds"]
    assert abs(dur - (loaded.info.duration - chart.offset_s)) < 0.15


def test_export_mp3_and_offset(chart, loaded, an, tmp_path):
    chart.offset_s = 0.25
    res = export_song(chart, loaded.info, tmp_path, an, ExportOptions(audio_format="mp3"))
    assert "song.mp3" in res.files
    assert abs(res.package_report.stats["audio_seconds"] - (loaded.info.duration - 0.25)) < 0.15


def test_export_rejects_broken_chart(chart, loaded, tmp_path):
    chart.notes["Easy"] = []
    from gh3live.core.errors import ValidationFailed
    with pytest.raises(ValidationFailed):
        export_song(chart, loaded.info, tmp_path)
    assert not any(tmp_path.iterdir())          # no deja carpetas a medias


def test_sanitize_names():
    assert sanitize_name('AC/DC: "Back" <In> Black?') == "ACDC Back In Black"
    assert sanitize_name("Canción Ñandú", ascii_only=True) == "Cancion Nandu"
    assert sanitize_name("CON") == "_CON"
    assert sanitize_name("   ") == "cancion"


# ---------------------------------------------------------------- base de datos
def test_database(tmp_path, chart, an, loaded):
    db = Database(tmp_path / "t.db")
    info = {"title": "T", "artist": "A", "path": loaded.info.path}
    pid = db.save_project(info, an.to_dict(), chart.to_dict())
    assert db.list_projects()[0]["id"] == pid
    p = db.load_project(pid)
    assert Chart.from_dict(p["chart"]).notes == chart.notes
    db.set("ultima_carpeta", "/tmp")
    assert db.get("ultima_carpeta") == "/tmp"
    db.delete_project(pid)
    assert db.list_projects() == []
