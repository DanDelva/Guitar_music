"""Integración con el motor de Xbox 360 (Onyx) usando un Onyx simulado con su misma interfaz."""
import json
from pathlib import Path

import pytest

from gh3live.core import onyx
from gh3live.core.audio_io import load_audio
from gh3live.core.analysis import analyze
from gh3live.core.chart_gen import generate_chart
from gh3live.core.errors import ExportError
from gh3live.core.export import ExportOptions, export_song

from .synth import make_song

FAKE = str(Path(__file__).parent / "fake_onyx" / "onyx")


@pytest.fixture(scope="module")
def exported(tmp_path_factory):
    d = tmp_path_factory.mktemp("x")
    song = make_song(d / "in")
    la = load_audio(str(song["mp3"]))
    an = analyze(la.samples, la.sr)
    chart = generate_chart(an, meta={})
    return la, an, chart, d


@pytest.mark.parametrize("style", ["empty", "ps", "none"])
def test_export_with_xbox360(exported, tmp_path, monkeypatch, style):
    la, an, chart, _ = exported
    monkeypatch.setenv("FAKE_ONYX_TARGETS", style)
    res = export_song(chart, la.info, tmp_path, an, ExportOptions(xbox360=True, onyx_path=FAKE))
    assert not res.xbox_error, res.xbox_error
    rel = res.xbox_file.relative_to(res.usb_folder)
    assert rel.parts[:4] == ("Content", "0000000000000000", "415607F7", "00000002")
    assert res.xbox_file.name.endswith("_gh3live")
    assert res.xbox_file.read_bytes()[:4] == b"LIVE"
    assert (res.usb_folder / "LEEME - como pasarlo al Xbox 360.txt").is_file()
    assert (res.folder / "notes.chart").is_file()         # la carpeta normal también se conserva


def test_onyx_failure_keeps_folder(exported, tmp_path, monkeypatch):
    la, an, chart, _ = exported
    monkeypatch.setenv("FAKE_ONYX_FAIL", "build")
    res = export_song(chart, la.info, tmp_path, an, ExportOptions(xbox360=True, onyx_path=FAKE))
    assert res.usb_folder is None and "fallo simulado" in res.xbox_error
    assert (res.folder / "notes.chart").is_file()


def test_missing_engine_without_download(exported, tmp_path, monkeypatch):
    la, an, chart, _ = exported
    monkeypatch.setattr(onyx, "find_onyx", lambda *a: None)
    res = export_song(chart, la.info, tmp_path, an, ExportOptions(xbox360=True, auto_download_onyx=False))
    assert "Falta el motor" in res.xbox_error


def test_rejects_non_live_or_wrong_game(tmp_path):
    f = tmp_path / "x"
    f.write_bytes(b"CON " + bytes(0x400))
    with pytest.raises(ExportError):
        onyx.check_live_package(f)
    head = bytearray(0x400)
    head[:4] = b"LIVE"
    head[0x360:0x364] = bytes.fromhex("45410914")             # Rock Band 3
    f.write_bytes(bytes(head))
    with pytest.raises(ExportError, match="otro juego"):
        onyx.check_live_package(f)


def test_add_gh3_target_replaces_existing(tmp_path):
    import yaml
    y = tmp_path / "song.yml"
    y.write_text("metadata:\n  title: T\ntargets:\n  gh3:\n    game: gh3\n    dl: 5\n  ps:\n    game: ps\nparts: {}\n")
    onyx.add_gh3_target(y)
    d = yaml.safe_load(y.read_text())
    assert d["targets"] == {"gh3": {"game": "gh3"}, "ps": {"game": "ps"}} and d["parts"] == {}


def test_pick_release_asset():
    rel = {"assets": [{"name": "onyx-20261111-windows-x64.exe", "browser_download_url": "a"},
                      {"name": "onyx-command-line-20261111-windows-x64.zip", "browser_download_url": "b"}]}
    assert onyx.pick_asset(rel) == ("b", "20261111")
    assert onyx.pick_asset(json.loads('{"assets": []}')) == (None, None)
