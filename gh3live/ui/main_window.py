"""Ventana principal: navegación lateral, estado de la canción y tareas en segundo plano."""
from pathlib import Path

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (QFileDialog, QGraphicsOpacityEffect, QHBoxLayout, QLabel, QMainWindow,
                               QMessageBox, QProgressBar, QPushButton, QStackedWidget, QVBoxLayout, QWidget)

from .. import APP_NAME, VERSION
from ..core.analysis import AnalysisResult
from ..core.audio_io import FORMATS
from ..core.db import Database
from ..core.editor_model import ChartEditor
from ..core.models import Chart
from ..core.pipeline import run_analysis, run_generate, run_import
from .icons import icon
from .pages import EditorPage, ExportPage, HomePage, ProjectsPage, SettingsPage
from .player import AudioPlayer
from .widgets import dropped_paths
from .workers import Worker

def is_windows_admin():
    import sys
    if not sys.platform.startswith("win"):
        return False
    try:
        import ctypes
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


NAV = [("home", "Inicio", "home"), ("editor", "Editor", "edit"), ("export", "Exportar", "export"),
       ("projects", "Proyectos", "list"), ("settings", "Ajustes", "gear")]


class MainWindow(QMainWindow):
    def __init__(self, db_path=None):
        super().__init__()
        self.setWindowTitle(f"{APP_NAME} {VERSION}")
        self.setWindowIcon(icon("guitar", "#ff4d6d"))
        self.resize(1360, 860)
        self.setMinimumSize(1000, 680)
        self.db = Database(db_path)
        self.player = AudioPlayer(self)
        self.loaded = None
        self.analysis = None
        self.editor = None
        self.segment = None
        self.project_id = None
        self.worker = None
        self._view_diff = "Expert"

        root = QWidget()
        root.setObjectName("root")
        h = QHBoxLayout(root)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        side = QWidget()
        side.setObjectName("sidebar")
        side.setFixedWidth(210)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(12, 16, 12, 12)
        sl.setSpacing(4)
        brand = QLabel("🎸 GH3Live")
        brand.setObjectName("brand")
        sub = QLabel("Audio Converter AI")
        sub.setObjectName("brandSub")
        sl.addWidget(brand)
        sl.addWidget(sub)
        self.nav = {}
        for key, text, ic in NAV:
            b = QPushButton(icon(ic), f"  {text}")
            b.setObjectName("nav")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, k=key: self.go(k))
            sl.addWidget(b)
            self.nav[key] = b
        sl.addStretch(1)
        ver = QLabel(f"v{VERSION} · procesamiento local")
        ver.setObjectName("muted")
        sl.addWidget(ver)
        h.addWidget(side)

        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(0)
        self.stack = QStackedWidget()
        self.pages = {"home": HomePage(self), "editor": EditorPage(self), "export": ExportPage(self),
                      "projects": ProjectsPage(self), "settings": SettingsPage(self)}
        for k, _, _ in NAV:
            self.stack.addWidget(self.pages[k])
        rl.addWidget(self.stack, 1)

        # barra de progreso global
        bar = QWidget()
        bar.setObjectName("sidebar")
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(14, 6, 14, 6)
        self.prog_lbl = QLabel("Listo")
        self.prog_lbl.setObjectName("muted")
        self.prog = QProgressBar()
        self.prog.setRange(0, 1000)
        self.prog.setTextVisible(False)
        self.prog.setFixedWidth(320)
        self.prog.hide()
        self.btn_cancel = QPushButton("Cancelar")
        self.btn_cancel.hide()
        self.btn_cancel.clicked.connect(self.cancel_task)
        bl.addWidget(self.prog_lbl, 1)
        bl.addWidget(self.prog)
        bl.addWidget(self.btn_cancel)
        rl.addWidget(bar)
        h.addWidget(right, 1)
        self.setCentralWidget(root)

        self.player.position.connect(self._on_position)
        self.player.playing_changed.connect(lambda _: self.refresh())
        self.player.error.connect(lambda m: self.prog_lbl.setText(f"Audio: {m}"))
        for seq, fn in (("Space", self.player.toggle), ("Ctrl+Z", self.undo), ("Ctrl+Y", self.redo),
                        ("Ctrl+Shift+Z", self.redo), ("Ctrl+S", self.save_project), ("Ctrl+O", self.ask_import)):
            sc = QShortcut(QKeySequence(seq), self)
            sc.activated.connect(fn)
        self.setAcceptDrops(True)
        self.go("home", animate=False)

    # ----------------------------------------------------------- navegación
    def go(self, key, animate=True):
        for k, b in self.nav.items():
            b.setChecked(k == key)
        page = self.pages[key]
        if key == "editor":
            page.load()
        if hasattr(page, "refresh"):
            page.refresh()
        self.stack.setCurrentWidget(page)
        if animate:
            eff = QGraphicsOpacityEffect(page)
            page.setGraphicsEffect(eff)
            an = QPropertyAnimation(eff, b"opacity", page)
            an.setDuration(180)
            an.setStartValue(0.0)
            an.setEndValue(1.0)
            an.setEasingCurve(QEasingCurve.OutCubic)
            an.finished.connect(lambda: page.setGraphicsEffect(None))
            an.start()
            self._anim = an

    def refresh(self):
        for k in ("home", "export"):
            self.pages[k].refresh()
        if self.stack.currentWidget() is self.pages["editor"]:
            self.pages["editor"].refresh()

    # ----------------------------------------------------------- tareas
    def busy(self):
        return self.worker is not None and self.worker.isRunning()

    def run_task(self, title, fn, on_done, on_fail=None):
        if self.busy():
            QMessageBox.information(self, "Ocupado", "Espera a que termine la tarea actual o cancélala.")
            return
        w = Worker(fn, self)
        self.worker = w
        self.prog.setValue(0)
        self.prog.show()
        self.btn_cancel.show()
        self.prog_lbl.setText(f"{title}…")
        w.progress.connect(lambda f, m: (self.prog.setValue(int(f * 1000)), self.prog_lbl.setText(m or title)))

        def finish():
            self.prog.hide()
            self.btn_cancel.hide()
            self.refresh()

        def ok(res):
            self.worker = None
            finish()
            self.prog_lbl.setText("Listo")
            on_done(res)
            self.refresh()

        def fail(msg):
            self.worker = None
            finish()
            self.prog_lbl.setText("Error")
            if on_fail:
                on_fail(msg)
            QMessageBox.warning(self, title, msg)

        def cancelled():
            self.worker = None
            finish()
            self.prog_lbl.setText("Cancelado")

        w.done.connect(ok)
        w.failed.connect(fail)
        w.cancelled.connect(cancelled)
        w.start()
        self.refresh()

    def cancel_task(self):
        if self.worker:
            self.worker.cancel()
            self.prog_lbl.setText("Cancelando…")

    # ----------------------------------------------------------- flujo principal
    def ask_import(self):
        if self.busy():
            return
        exts = " ".join(f"*{e}" for e in FORMATS)
        start = self.db.get("import_dir", str(Path.home()))
        f, _ = QFileDialog.getOpenFileName(self, "Importar canción", start,
                                           f"Audio ({exts});;MP3 (*.mp3);;Todos (*)")
        if f:
            self.db.set("import_dir", str(Path(f).parent))
            self.import_file(f)

    def import_file(self, path, then=None):
        if self.busy():
            return
        self.player.stop()

        def done(loaded):
            self.loaded = loaded
            self.analysis = None
            self.editor = None
            self.project_id = None
            self.segment = None
            home = self.pages["home"]
            home.wave.set_audio(loaded.peaks, loaded.info.duration)
            home.show_song(loaded.info)
            self.player.load(loaded.info.path)
            self.db.log("importar", loaded.info.display_name())
            self.go("home", animate=False)
            if then:
                then()
            else:
                self.start_analysis()

        self.run_task("Importando", lambda p, t: run_import(path, p, t), done)

    def start_analysis(self):
        if not self.loaded:
            return
        loaded = self.loaded
        ai = self.pages["home"].chk_ai.isChecked()

        def done(an):
            self.analysis = an
            self.pages["home"].show_analysis(an)
            self.prog_lbl.setText(f"Análisis completo: {an.bpm:.1f} BPM, {an.n_onsets} eventos. "
                                  f"Pulsa «Generar Chart AI».")

        self.run_task("Analizando", lambda p, t: run_analysis(loaded, ai, p, t), done)

    def generate(self):
        if not self.analysis or not self.loaded:
            return
        an, info, seg = self.analysis, self.loaded.info, self.segment

        def done(chart):
            if self.editor is None:
                self.editor = ChartEditor(chart, an)
                self.editor.listeners.append(self._on_chart_changed)
            else:
                self.editor.analysis = an
                self.editor.replace_chart(chart)
            self.editor.diff = self._view_diff
            self.pages["home"].show_chart(chart)
            self.save_project(silent=True)
            self.prog_lbl.setText("Chart generada. Revisa en «Editar Chart» o exporta.")
            self.refresh()

        self.run_task("Generando chart", lambda p, t: run_generate(an, info, seg, p), done)

    def _on_chart_changed(self):
        self.pages["home"].show_chart(self.editor.chart)
        self.pages["editor"].refresh()

    def set_view_difficulty(self, d):
        self._view_diff = d
        for key in ("home", "editor"):
            combo = self.pages[key].diff_combo if key == "home" else self.pages[key].diff
            i = combo.findData(d)
            if i >= 0 and combo.currentIndex() != i:
                combo.blockSignals(True)
                combo.setCurrentIndex(i)
                combo.blockSignals(False)
        if self.editor:
            self.editor.set_difficulty(d)

    def seek(self, t):
        self.player.seek(t)

    def _on_position(self, t):
        home = self.pages["home"]
        home.wave.set_playhead(t)
        dur = self.loaded.info.duration if self.loaded else 0
        home.time_lbl.setText(f"{int(t // 60)}:{t % 60:04.1f} / {int(dur // 60)}:{dur % 60:04.1f}")
        if self.stack.currentWidget() is self.pages["editor"]:
            self.pages["editor"].set_time(t)

    def undo(self):
        if self.editor:
            lbl = self.editor.undo()
            if lbl:
                self.prog_lbl.setText(f"Deshecho: {lbl}")

    def redo(self):
        if self.editor:
            lbl = self.editor.redo()
            if lbl:
                self.prog_lbl.setText(f"Rehecho: {lbl}")

    # ----------------------------------------------------------- proyectos
    def save_project(self, silent=False):
        if not (self.editor and self.loaded and self.analysis):
            if not silent:
                QMessageBox.information(self, "Guardar", "No hay ninguna chart para guardar.")
            return
        i = self.loaded.info
        info = {"title": i.title, "artist": i.artist, "album": i.album, "path": i.path}
        self.project_id = self.db.save_project(info, self.analysis.to_dict(), self.editor.chart.to_dict(),
                                               self.project_id)
        self.prog_lbl.setText("Proyecto guardado.")
        self.pages["projects"].refresh()

    def open_project(self, pid):
        data = self.db.load_project(pid)
        if not data:
            return
        path = data["info"].get("path", "")
        if not Path(path).is_file():
            QMessageBox.information(self, "Audio no encontrado",
                                    f"El audio original ya no está en:\n{path}\n\nIndica dónde está ahora.")
            f, _ = QFileDialog.getOpenFileName(self, "Ubicar audio", str(Path.home()),
                                               "Audio (" + " ".join(f"*{e}" for e in FORMATS) + ")")
            if not f:
                return
            path = f

        def after():
            self.analysis = AnalysisResult.from_dict(data["analysis"])
            self.pages["home"].show_analysis(self.analysis)
            chart = Chart.from_dict(data["chart"])
            self.editor = ChartEditor(chart, self.analysis)
            self.editor.listeners.append(self._on_chart_changed)
            self.editor.diff = self._view_diff
            self.project_id = pid
            self.pages["home"].show_chart(chart)
            self.refresh()
            self.go("editor")

        self.import_file(path, then=after)

    # ----------------------------------------------------------- arrastrar a la ventana
    def dragEnterEvent(self, e):
        md = e.mimeData()
        if dropped_paths(md) or md.hasUrls():
            e.acceptProposedAction()

    def dragMoveEvent(self, e):
        e.acceptProposedAction()

    def dropEvent(self, e):
        self.import_dropped(dropped_paths(e.mimeData()), e.mimeData())

    def import_dropped(self, paths, md=None):
        """Importa lo arrastrado o explica claramente por qué no se puede."""
        if self.busy():
            QMessageBox.information(self, "Ocupado", "Espera a que termine la tarea actual o cancélala.")
            return
        if not paths:
            urls = [u.toString() for u in md.urls()] if md is not None and md.hasUrls() else []
            QMessageBox.warning(self, "No se pudo abrir lo arrastrado",
                                "Lo que arrastraste no es un archivo guardado en tu PC"
                                + (f" ({urls[0][:80]})" if urls else "")
                                + ".\n\nSi viene de un navegador, WhatsApp o un archivo comprimido (.zip/.rar), "
                                  "guárdalo o descomprímelo primero en una carpeta y arrástralo desde ahí, "
                                  "o usa el botón «Importar MP3».")
            return
        p = Path(paths[0])
        if p.is_dir():
            QMessageBox.warning(self, "Es una carpeta", "Arrastra el archivo de audio, no la carpeta que lo contiene.")
            return
        if p.suffix.lower() not in FORMATS:
            QMessageBox.warning(self, "Formato no admitido",
                                f"«{p.name}» no es un formato de audio admitido.\n\nFormatos: "
                                + ", ".join(sorted(FORMATS)) + ".")
            return
        self.import_file(str(p))

    def closeEvent(self, e):
        if self.busy():
            self.worker.cancel()
            self.worker.wait(3000)
        self.player.stop()
        self.db.close()
        super().closeEvent(e)
