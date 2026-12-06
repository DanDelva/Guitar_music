"""Prueba de integración de la interfaz: importar → analizar → generar → editar → exportar."""
import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtWidgets = pytest.importorskip("PySide6.QtWidgets")

from PySide6.QtCore import QPointF, Qt  # noqa: E402
from PySide6.QtGui import QMouseEvent  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

from .synth import make_song  # noqa: E402


@pytest.fixture(scope="module")
def app():
    a = QApplication.instance() or QApplication([])
    from gh3live.ui.theme import QSS
    a.setStyleSheet(QSS)
    return a


def wait_until(app, cond, timeout=120):
    t = time.time()
    while time.time() - t < timeout:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.02)
    return False


def click(widget, x, y, button=Qt.LeftButton):
    pos = QPointF(x, y)
    for typ in (QMouseEvent.MouseButtonPress, QMouseEvent.MouseButtonRelease):
        ev = QMouseEvent(typ, pos, widget.mapToGlobal(pos), button, button if typ ==
                         QMouseEvent.MouseButtonPress else Qt.NoButton, Qt.NoModifier)
        QApplication.sendEvent(widget, ev)


def test_full_gui_flow(app, tmp_path, monkeypatch):
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: pytest.fail(f"Aviso inesperado: {a[2]}"))
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: None)
    song = make_song(tmp_path / "in")
    from gh3live.ui.main_window import MainWindow
    win = MainWindow(db_path=tmp_path / "gui.db")
    win.resize(1360, 860)
    win.show()
    shots = os.environ.get("GH3_SHOTS")

    win.import_file(str(song["mp3"]))
    assert wait_until(app, lambda: win.analysis is not None and not win.busy()), "el análisis no terminó"
    assert abs(win.analysis.bpm - 120) < 2
    home = win.pages["home"]
    assert home.btn_gen.isEnabled()
    home.btn_gen.click()
    assert wait_until(app, lambda: win.editor is not None and not win.busy())
    if shots:
        win.grab().save(os.path.join(shots, "1_inicio.png"))

    # editor: añadir y borrar nota con el ratón, deshacer
    win.go("editor", animate=False)
    ed_page = win.pages["editor"]
    app.processEvents()
    tl = ed_page.timeline
    n0 = len(win.editor.notes)
    ed_page.set_tool("add")
    x = tl.x_of(win.editor.chart.audio_time(5 * 192 + 24))
    click(tl, x, tl.lane_y(4))
    assert len(win.editor.notes) == n0 + 1
    win.undo()
    assert len(win.editor.notes) == n0
    ed_page.set_tool("select")
    first = win.editor.notes[0]
    click(tl, tl.x_of(win.editor.chart.audio_time(first.tick)), tl.lane_y(first.fret))
    assert first.key in win.editor.selection
    win.set_view_difficulty("Easy")
    assert win.editor.diff == "Easy"
    win.set_view_difficulty("Expert")
    ed_page._auto_sync()
    app.processEvents()
    win.player.seek(6.0)
    ed_page.set_time(6.0)
    app.processEvents()
    if shots:
        win.grab().save(os.path.join(shots, "2_editor.png"))

    # exportar
    win.go("export", animate=False)
    exp = win.pages["export"]
    exp.out.setText(str(tmp_path / "out"))
    exp.validate()
    from PySide6.QtWidgets import QFileDialog
    usb = tmp_path / "USB" / "Content" / "0000000000000000" / "415607F7" / "00000002"
    orig = QFileDialog.getExistingDirectory
    QFileDialog.getExistingDirectory = staticmethod(lambda *a, **k: str(usb))   # el usuario elige la USB
    try:
        exp.export()
    finally:
        QFileDialog.getExistingDirectory = orig
    assert wait_until(app, lambda: exp.last is not None and not win.busy())
    for _ in range(5):
        app.processEvents()
    assert exp.last == usb, exp.last
    assert sorted(p.name for p in usb.iterdir()) == ["Prueba Sintetica_gh3live", "gh3_custom_cache"]
    song_dir = tmp_path / "out" / "GH3Live Tests - Prueba Sintetica"
    files = {p.name for p in song_dir.iterdir()}
    assert {"notes.chart", "notes.mid", "song.ini", "song.ogg"} <= files
    if shots:
        win.grab().save(os.path.join(shots, "3_exportar.png"))
    # proyectos y ajustes
    win.go("projects", animate=False)
    assert win.pages["projects"].list.count() >= 1
    win.go("settings", animate=False)
    if shots:
        win.grab().save(os.path.join(shots, "4_ajustes.png"))
    win.close()


def test_cancel_analysis(app, tmp_path, monkeypatch):
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: None)
    song = make_song(tmp_path / "in")
    from gh3live.ui.main_window import MainWindow
    win = MainWindow(db_path=tmp_path / "gui2.db")
    win.import_file(str(song["mp3"]))
    assert wait_until(app, lambda: win.loaded is not None and win.busy())
    win.cancel_task()
    assert wait_until(app, lambda: not win.busy())
    assert win.analysis is None
    win.close()


def test_drag_and_drop(app, tmp_path, monkeypatch):
    """Arrastrar desde el Explorador (URL local o texto con la ruta) importa; lo inválido muestra un aviso."""
    from PySide6.QtCore import QMimeData, QUrl
    from gh3live.ui.widgets import dropped_paths
    warned = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: warned.append(a[1]))
    song = make_song(tmp_path / "in")
    md = QMimeData()
    md.setUrls([QUrl.fromLocalFile(str(song["mp3"]))])
    assert dropped_paths(md) == [str(song["mp3"])]
    md2 = QMimeData()
    md2.setText(f'"{song["mp3"]}"')
    assert dropped_paths(md2) == [str(song["mp3"])]
    from gh3live.ui.main_window import MainWindow
    win = MainWindow(db_path=tmp_path / "gui3.db")
    win.import_dropped([], md)
    win.import_dropped([str(tmp_path)])
    bad = tmp_path / "notas.txt"
    bad.write_text("x")
    win.import_dropped([str(bad)])
    assert warned == ["No se pudo abrir lo arrastrado", "Es una carpeta", "Formato no admitido"]
    win.pages["home"].drop.file_dropped.emit(str(song["mp3"]))
    assert wait_until(app, lambda: win.loaded is not None)
    assert win.loaded.info.title == "Prueba Sintetica"
    win.cancel_task()
    wait_until(app, lambda: not win.busy())
    win.close()
