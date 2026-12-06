"""Generador nativo GH3Live (Xbox 360): formatos binarios, sincronía y gh3_custom_cache."""
import os
import struct

import pytest

from gh3live.core import gh3xbox as G
from gh3live.core.analysis import analyze
from gh3live.core.audio_io import load_audio
from gh3live.core.chart_gen import generate_chart

from .synth import make_song


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    d = tmp_path_factory.mktemp("x360")
    song = make_song(d / "in")
    la = load_audio(str(song["mp3"]))
    an = analyze(la.samples, la.sr)
    chart = generate_chart(an, meta={})
    out = d / "Prueba_gh3live"
    info = G.build_gh3live(chart, la.info, out, preview_start=10)
    return song, la, chart, info, out


def test_qbkey_known_values():
    assert G.K(".qb") == 0xA7F505C4                 # tipo de nodo .qb en los PAK de Neversoft
    assert G.K("GH3") == G.K("gh3")                  # insensible a mayúsculas


def test_official_script_roundtrip():
    """El script de DLC real de GH3 se lee y se reescribe byte a byte idéntico."""
    data = (G.RESOURCES / "gh3-mystery-script.qb").read_bytes()
    assert G.put_qb(G.parse_qb(data)) == data


def test_qb_roundtrip_all_types():
    secs = [("struct", "s", 1, [("string", "a", b"x"), ("stringw", "b", "ñandú"), ("integer", "c", -5),
                                ("float", "f", 1.5), ("qbkey", 0, G.K("unlockall")), ("qbkeystring", "q", 7),
                                ("array", "arr", ("qbkey", [1, 2])), ("struct", "sub", [("integer", "z", 1)])]),
            ("array", "one", 1, ("integer", [42])), ("array", "e", 1, ("empty",)),
            ("array", "aa", 1, ("array", [("integer", [1, 2, 3]), ("integer", [4])])),
            ("array", "st", 1, ("struct", [[("integer", "time", 1)], [("integer", "time", 2)]])),
            ("integer", "v", 1, 9)]
    qb = G.put_qb(secs)
    assert G.put_qb(G.parse_qb(qb)) == qb


def test_crypto_and_pak():
    d = os.urandom(5000)
    assert G.gh3_decrypt(G.gh3_encrypt(d)) == d
    pak = G.build_pak([(".qb", "a", "b", d), G.last_node()])
    assert G.split_pak(pak)[0][3] == d and len(pak) % 16 == 0


@pytest.mark.parametrize("nblocks", [1, 169, 170, 171, 400])
def test_stfs_roundtrip_and_hashes(nblocks):
    data = os.urandom(max(1, (nblocks - 1) * 4096 - 7))
    pkg = G.build_stfs_live([("f.bin", data), ("g.bin", b"hola")], ["X"])
    st = G.STFSReader(pkg)
    assert st.root_files() == {"f.bin": data, "g.bin": b"hola"}
    assert st.verify()
    assert pkg[:4] == b"LIVE" and st.title_id == 0x415607F7 and st.content_type == 2


def test_package_contents(built):
    _, la, chart, info, out = built
    st = G.STFSReader(out.read_bytes())
    assert st.verify()
    files = st.root_files()
    dlc, dl = info["dlc_id"], info["dl"]
    assert set(files) == {f"{dlc}.fsb.xen", f"{dlc}.dat.xen", f"{dlc}_song.pak.xen", f"{dl}.pak.xen",
                          f"{dl}_text.pak.xen", f"{dl}_text_f.pak.xen", f"{dl}_text_g.pak.xen",
                          f"{dl}_text_i.pak.xen", f"{dl}_text_s.pak.xen"}
    assert all(len(n) <= 40 for n in files)
    songs = G.parse_fsb3(G.gh3_decrypt(files[f"{dlc}.fsb.xen"]))
    assert [s["name"] for s in songs] == ["preview.mp3", "song.mp3"]
    assert all(s["rate"] == 48000 and s["channels"] == 2 and s["data"][:2] == b"\xff\xfb" for s in songs)
    # la canción dura lo mismo que el original + el relleno inicial
    assert abs(songs[1]["frames"] / 48000 - (la.info.duration + info["pad_s"] - chart.offset_s)) < 0.1
    n, ln = struct.unpack(">II", files[f"{dlc}.dat.xen"][:8])
    assert n == 2 and ln == len(files[f"{dlc}.fsb.xen"])
    text = G.parse_qb(G.split_pak(files[f"{dl}_text.pak.xen"])[0][3])
    props = text[2][3][0]
    assert props[1] == G.K(dlc) and ("stringw", G.K("title"), "Prueba Sintetica") in props[2]


def test_notes_synced_in_package(built):
    """Las notas del paquete (ms) caen sobre los ataques reales del audio, desplazados por el relleno."""
    song, _, chart, info, out = built
    files = G.STFSReader(out.read_bytes()).root_files()
    qb = {s[1]: s for s in G.parse_qb(G.split_pak(files[info["dlc_id"] + "_song.pak.xen"])[0][3])}
    for diff in ("easy", "medium", "hard", "expert"):
        vals = qb[G.K(info["dlc_id"] + "_song_" + diff)][3][1]
        notes = [vals[i:i + 3] for i in range(0, len(vals), 3)]
        assert len(notes) == len({n.tick for n in chart.notes[diff.capitalize()]})
        # tiempo en el audio original = tiempo en el paquete - relleno + offset de la chart
        hits = sum(1 for ms, _, _ in notes
                   if min(abs((ms / 1000 - info["pad_s"] + chart.offset_s) - o) for o in song["onsets"]) < 0.03)
        assert hits / len(notes) > 0.95, diff
        assert all(1 <= bits < 32 for _, _, bits in notes)
        assert notes[0][0] >= 3000                                    # GH3 necesita ≥3 s antes de la 1.ª nota
    bars = qb[G.K(info["dlc_id"] + "_fretbars")][3][1]
    assert bars[0] == 0 and all(b > a for a, b in zip(bars, bars[1:]))
    rhythm = qb[G.K(info["dlc_id"] + "_song_rhythm_expert")][3][1]
    assert rhythm[0] >= bars[-2]                                      # nota de relleno al final


def test_custom_cache(built, tmp_path):
    _, la, chart, info, out = built
    other = tmp_path / "Otra_gh3live"
    la.info.title, la.info.artist = "Abeja", "Zeta"
    G.build_gh3live(chart, la.info, other)
    cache = tmp_path / "gh3_custom_cache"
    assert G.build_custom_cache([out, other, out], cache) == 2
    st = G.STFSReader(cache.read_bytes())
    assert st.verify() and st.names[0] == "GH3 Customs Database"
    files = st.root_files()
    assert sorted(files) == ["dl2000000000.pak.xen", "dl2000000000_text.pak.xen", "dl2000000000_text_f.pak.xen",
                             "dl2000000000_text_g.pak.xen", "dl2000000000_text_i.pak.xen",
                             "dl2000000000_text_s.pak.xen"]
    q = G.parse_qb(G.split_pak(files["dl2000000000_text_s.pak.xen"])[0][3])
    titles = [next(v for t, k, v in items if t == "stringw" and k == G.K("title")) for _, _, items in q[2][3]]
    assert titles == ["Abeja", "Prueba Sintetica"]                    # ordenadas por título
    assert q[0][3][2][2][0][2] == "Temas descargados"


def test_cache_rejects_non_gh3(tmp_path):
    bad = tmp_path / "x"
    bad.write_bytes(b"\x00" * 100)
    from gh3live.core.errors import ExportError
    with pytest.raises(ExportError):
        G.build_custom_cache([bad], tmp_path / "c")


def test_audio_inside_package_matches_notes(built, tmp_path):
    """Decodifica el MP3 del FSB y comprueba que sus ataques coinciden con las notas en ms."""
    import numpy as np
    _, _, _, info, out = built
    files = G.STFSReader(out.read_bytes()).root_files()
    song = G.parse_fsb3(G.gh3_decrypt(files[info["dlc_id"] + ".fsb.xen"]))[1]
    mp3 = tmp_path / "s.mp3"
    mp3.write_bytes(song["data"])
    la = load_audio(str(mp3))
    an = analyze(la.samples, la.sr)
    qb = {s[1]: s for s in G.parse_qb(G.split_pak(files[info["dlc_id"] + "_song.pak.xen"])[0][3])}
    vals = qb[G.K(info["dlc_id"] + "_song_expert")][3][1]
    # FFmpeg descuenta el retraso de LAME (cabecera LAME); GH3 no: aquí el audio aparece MP3_DELAY_S antes
    times = np.array(vals[0::3]) / 1000 - G.MP3_DELAY_S
    err = np.array([np.min(np.abs(an.onset_times - t)) for t in times])
    assert np.mean(err < 0.03) > 0.95


def test_export_saves_gh3live_directly_with_cache(built, tmp_path):
    from gh3live.core.export import ExportOptions, export_song
    _, la, chart, info, out = built
    lib = tmp_path / "C.Hechas"
    lib.mkdir()
    import shutil
    shutil.copy2(out, lib / "Cancion anterior_gh3live")             # una canción que ya tenías
    (lib / "notas.txt").write_text("no es un paquete")
    la.info.title, la.info.artist = "Nueva", "Artista"
    res = export_song(chart, la.info, tmp_path / "salida", None, ExportOptions(xbox360=True, xbox_library=str(lib)))
    assert not res.xbox_error, res.xbox_error
    dest = lib                                                       # se guarda directo, sin subcarpetas
    assert res.xbox_file == lib / "Nueva_gh3live" and res.cache_file == lib / "gh3_custom_cache"
    assert res.cache_songs == 2
    assert (lib / "Nueva_gh3live").is_file() and (lib / "gh3_custom_cache").is_file()
    assert G.STFSReader((dest / "Nueva_gh3live").read_bytes()).verify()
