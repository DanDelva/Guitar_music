"""Páginas de la aplicación: Inicio, Editor, Exportar, Proyectos y Ajustes."""
import datetime
import importlib.util
import sys
from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QColor, QDesktopServices
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QHBoxLayout, QLabel,
                               QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPushButton, QScrollArea,
                               QScrollBar, QSpinBox, QSplitter, QVBoxLayout, QWidget)

from ..core import separation
from ..core.models import DIFF_ES, DIFFICULTIES
from ..core.paths import app_data_dir, find_ffmpeg
from ..core.sync import estimate_offset
from ..core.validate import validate_chart
from . import theme
from .highway import HighwayView
from .icons import icon
from .timeline import TimelineView
from .widgets import Card, DropArea, HRow, WaveformView, tool_button


def fmt_time(t):
    t = max(0.0, float(t))
    return f"{int(t // 60)}:{t % 60:04.1f}"


def page_header(title, subtitle):
    w = QWidget()
    lay = QVBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 4)
    lay.setSpacing(2)
    t = QLabel(title)
    t.setObjectName("pageTitle")
    s = QLabel(subtitle)
    s.setObjectName("muted")
    s.setWordWrap(True)
    lay.addWidget(t)
    lay.addWidget(s)
    return w


def scroll_page(inner):
    sa = QScrollArea()
    sa.setWidgetResizable(True)
    sa.setFrameShape(QScrollArea.NoFrame)
    sa.setWidget(inner)
    inner.setObjectName("root")
    return sa


# =====================================================================  INICIO
class HomePage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        inner = QWidget()
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(14)
        lay.addWidget(page_header("Convertir canción", "Importa cualquier audio; la IA lo analiza y genera una chart "
                                  "jugable en 4 dificultades, lista para Guitar Hero."))

        top = QHBoxLayout()
        top.setSpacing(14)
        self.drop = DropArea()
        self.drop.file_dropped.connect(win.import_file)
        self.drop.clicked.connect(win.ask_import)
        dcol = QVBoxLayout()
        dcol.addWidget(self.drop, 1)
        self.btn_import = tool_button("Importar MP3", "import", "Abrir un archivo de audio (Ctrl+O)", primary=True)
        self.btn_import.clicked.connect(win.ask_import)
        dcol.addWidget(self.btn_import)
        top.addLayout(dcol, 2)

        self.info_card = Card("Canción")
        self.info_body = QLabel("Sin canción cargada.")
        self.info_body.setObjectName("muted")
        self.info_body.setWordWrap(True)
        self.info_card.lay.addWidget(self.info_body)
        self.info_card.lay.addStretch(1)
        top.addWidget(self.info_card, 3)

        self.bpm_card = Card("Análisis musical")
        self.bpm_big = QLabel("— BPM")
        self.bpm_big.setObjectName("big")
        self.bpm_card.lay.addWidget(self.bpm_big)
        self.an_body = QLabel("Se analiza automáticamente al importar.")
        self.an_body.setObjectName("muted")
        self.an_body.setWordWrap(True)
        self.bpm_card.lay.addWidget(self.an_body)
        self.bpm_card.lay.addStretch(1)
        top.addWidget(self.bpm_card, 3)
        lay.addLayout(top)

        wcard = Card("Forma de onda")
        self.wave = WaveformView()
        self.wave.seek_requested.connect(win.seek)
        self.wave.selection_changed.connect(self._on_selection)
        wcard.lay.addWidget(self.wave)
        self.btn_play = tool_button("", "play", "Reproducir / pausa (Espacio)")
        self.btn_play.clicked.connect(win.player.toggle)
        self.btn_stop = tool_button("", "stop", "Detener")
        self.btn_stop.clicked.connect(win.player.stop)
        self.time_lbl = QLabel("0:00.0 / 0:00.0")
        self.sel_lbl = QLabel("Segmento: canción completa (arrastra sobre la onda para elegir uno)")
        self.sel_lbl.setObjectName("muted")
        self.btn_clear_sel = QPushButton("Quitar segmento")
        self.btn_clear_sel.clicked.connect(self.wave.clear_selection)
        self.btn_clear_sel.setEnabled(False)
        wcard.lay.addWidget(HRow(self.btn_play, self.btn_stop, self.time_lbl, "stretch", self.sel_lbl,
                                 self.btn_clear_sel))
        lay.addWidget(wcard)

        acard = Card("Generación")
        self.diff_combo = QComboBox()
        for d in reversed(DIFFICULTIES):
            self.diff_combo.addItem(f"{DIFF_ES[d]} ({d})", d)
        self.diff_combo.currentIndexChanged.connect(
            lambda: win.set_view_difficulty(self.diff_combo.currentData()))
        self.chk_ai = QCheckBox("Separar instrumentos con IA (Demucs) para detectar mejor la guitarra")
        ok, why = separation.is_available()
        self.chk_ai.setEnabled(ok)
        self.chk_ai.setToolTip(why)
        if not ok:
            self.chk_ai.setText(self.chk_ai.text() + "  —  no instalado (opcional)")
        self.btn_reanalyze = tool_button("Reanalizar", "sync", "Volver a analizar (p. ej. tras activar Demucs)")
        self.btn_reanalyze.clicked.connect(win.start_analysis)
        self.btn_gen = tool_button("Generar Chart AI (4 dificultades)", "wand", "Genera Fácil, Medio, Difícil y Experto a la vez", primary=True)
        self.btn_gen.clicked.connect(win.generate)
        self.btn_edit = tool_button("Editar Chart", "edit", "Abrir el editor")
        self.btn_edit.clicked.connect(lambda: win.go("editor"))
        self.btn_export = tool_button("Exportar GH3Live", "export", "Exportar la canción para Guitar Hero")
        self.btn_export.clicked.connect(lambda: win.go("export"))
        all4 = QLabel("La canción se exporta con las <b>4 dificultades</b> (Fácil, Medio, Difícil y Experto): "
                      "en el juego eliges la que quieras.")
        all4.setTextFormat(Qt.RichText)
        all4.setWordWrap(True)
        acard.lay.addWidget(all4)
        acard.lay.addWidget(HRow(QLabel("Ver en el editor:"), self.diff_combo, "stretch", self.chk_ai))
        acard.lay.addWidget(HRow(self.btn_reanalyze, "stretch", self.btn_gen, self.btn_edit, self.btn_export))
        self.chart_lbl = QLabel("")
        self.chart_lbl.setObjectName("muted")
        self.chart_lbl.setWordWrap(True)
        acard.lay.addWidget(self.chart_lbl)
        lay.addWidget(acard)
        lay.addStretch(1)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll_page(inner))
        self.refresh()

    def _on_selection(self, sel):
        self.win.segment = sel
        self.btn_clear_sel.setEnabled(sel is not None)
        if sel:
            self.sel_lbl.setText(f"Segmento: {fmt_time(sel[0])} – {fmt_time(sel[1])} (la chart se genera solo ahí)")
            self.win.player.set_loop(sel)
        else:
            self.sel_lbl.setText("Segmento: canción completa (arrastra sobre la onda para elegir uno)")
            self.win.player.set_loop(None)

    def refresh(self):
        w = self.win
        busy = w.busy()
        self.btn_import.setEnabled(not busy)
        self.btn_reanalyze.setEnabled(not busy and w.loaded is not None)
        self.btn_gen.setEnabled(not busy and w.analysis is not None)
        self.btn_edit.setEnabled(w.editor is not None)
        self.btn_export.setEnabled(not busy and w.editor is not None)
        self.btn_play.setIcon(icon("pause" if w.player.is_playing() else "play"))

    def show_song(self, info):
        pairs = [("Título", info.title or "—"), ("Artista", info.artist or "—"), ("Álbum", info.album or "—"),
                 ("Duración", fmt_time(info.duration)), ("Formato", info.format),
                 ("Calidad", f"{info.bitrate // 1000} kbps, {info.sample_rate} Hz" if info.bitrate else
                  f"{info.sample_rate} Hz")]
        html = "".join(f"<tr><td style='color:{theme.MUTED};padding-right:12px'>{k}</td><td><b>{v}</b></td></tr>"
                       for k, v in pairs)
        warn = "".join(f"<p style='color:{theme.WARN}'>⚠ {x}</p>" for x in info.warnings)
        self.info_body.setText(f"<table>{html}</table>{warn}")
        self.info_body.setTextFormat(Qt.RichText)
        self.info_body.setStyleSheet("")
        self.bpm_big.setText("— BPM")
        self.an_body.setText("Analizando…")
        self.chart_lbl.setText("")

    def show_analysis(self, an):
        self.bpm_big.setText(f"{an.bpm:.1f} BPM")
        s = an.summary()
        html = "".join(f"<tr><td style='color:{theme.MUTED};padding-right:10px'>{k}</td><td><b>{v}</b></td></tr>"
                       for k, v in s.items() if k != "BPM")
        warn = "".join(f"<p style='color:{theme.MUTED}'>ⓘ {x}</p>" for x in an.warnings)
        self.an_body.setText(f"<table>{html}</table>{warn}")
        self.an_body.setTextFormat(Qt.RichText)
        self.an_body.setStyleSheet("")
        self.wave.set_analysis(an)

    def show_chart(self, chart):
        parts = []
        for d in reversed(DIFFICULTIES):
            n = len(chart.notes[d])
            ch = n - len({x.tick for x in chart.notes[d]})
            parts.append(f"<b>{DIFF_ES[d]}</b>: {n} notas ({ch} en acordes)")
        sp = len(chart.star_power["Expert"])
        self.chart_lbl.setText(" · ".join(parts) + f"<br>Star Power: {sp} frases · Solos: {len(chart.solos)} · "
                               f"Offset: {chart.offset_s * 1000:.0f} ms · BPM chart: {chart.meta.get('bpm', '')}")
        self.chart_lbl.setTextFormat(Qt.RichText)


# =====================================================================  EDITOR
GRIDS = [("1/4", 192), ("1/8", 96), ("1/12 (tresillo)", 64), ("1/16", 48), ("1/24", 32), ("1/32", 24)]


class EditorPage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 14, 18, 10)
        lay.setSpacing(10)
        lay.addWidget(page_header("Editor de chart", "Clic: seleccionar · arrastrar: mover · clic derecho: borrar · "
                                  "Ctrl+rueda: zoom · Supr: borrar · flechas: mover · teclas 1–5: añadir nota en el "
                                  "cursor · Espacio: reproducir"))

        # barra 1: edición
        self.diff = QComboBox()
        self.diff.setToolTip("Solo cambia la dificultad que estás viendo/editando; se exportan las 4")
        for d in reversed(DIFFICULTIES):
            self.diff.addItem(DIFF_ES[d], d)
        self.diff.currentIndexChanged.connect(lambda: win.set_view_difficulty(self.diff.currentData()))
        self.t_sel = tool_button("Seleccionar", "cursor", checkable=True)
        self.t_add = tool_button("Añadir", "plus", checkable=True)
        self.t_del = tool_button("Borrar", "eraser", checkable=True)
        for b, name in ((self.t_sel, "select"), (self.t_add, "add"), (self.t_del, "erase")):
            b.clicked.connect(lambda _=False, n=name: self.set_tool(n))
        self.grid = QComboBox()
        for name, g in GRIDS:
            self.grid.addItem(name, g)
        self.grid.setCurrentIndex(3)
        self.grid.currentIndexChanged.connect(lambda: setattr(self.timeline, "grid", self.grid.currentData()))
        b_zi = tool_button("", "zoom_in", "Acercar (Ctrl+rueda)")
        b_zo = tool_button("", "zoom_out", "Alejar")
        self.b_undo = tool_button("", "undo", "Deshacer (Ctrl+Z)")
        self.b_redo = tool_button("", "redo", "Rehacer (Ctrl+Y)")
        self.b_undo.clicked.connect(win.undo)
        self.b_redo.clicked.connect(win.redo)
        self.b_play = tool_button("", "play", "Reproducir / pausa (Espacio)")
        self.b_play.clicked.connect(win.player.toggle)
        self.follow = QCheckBox("Seguir cursor")
        self.follow.setChecked(True)
        lay.addWidget(HRow(QLabel("Editando"), self.diff, self.t_sel, self.t_add, self.t_del, QLabel("Rejilla"),
                           self.grid, b_zi, b_zo, self.b_undo, self.b_redo, "stretch", self.follow, self.b_play))

        # barra 2: sincronización y tempo
        self.bpm = QDoubleSpinBox()
        self.bpm.setRange(20, 400)
        self.bpm.setDecimals(2)
        self.bpm.setSuffix(" BPM")
        b_bpm = QPushButton("Aplicar BPM")
        b_bpm.setToolTip("Cambia el BPM de la chart sin desincronizar las notas (útil si se detectó el doble/mitad)")
        b_bpm.clicked.connect(self._apply_bpm)
        self.offset = QSpinBox()
        self.offset.setRange(-5000, 5000)
        self.offset.setSuffix(" ms")
        self.offset.setToolTip("Offset global: positivo = las notas suenan más tarde respecto al audio")
        b_off = QPushButton("Aplicar offset")
        b_off.clicked.connect(lambda: win.editor and win.editor.set_offset(self.offset.value() / 1000.0))
        b_auto = tool_button("Auto-sincronizar", "sync", "Detecta el retraso medio respecto al audio y lo corrige")
        b_auto.clicked.connect(self._auto_sync)
        b_fix = QPushButton("Corregir timing")
        b_fix.setToolTip("Mueve las notas fuera de tiempo al ataque real más cercano (±60 ms)")
        b_fix.clicked.connect(self._fix_timing)
        b_snap = tool_button("Alinear", "magnet", "Alinear la selección (o todo) a la rejilla")
        b_snap.clicked.connect(lambda: win.editor and win.editor.snap_selection(self.grid.currentData()))
        b_m = QPushButton("−5 ms")
        b_p = QPushButton("+5 ms")
        b_m.setToolTip("Ajuste fino de las notas seleccionadas")
        b_p.setToolTip("Ajuste fino de las notas seleccionadas")
        b_m.clicked.connect(lambda: win.editor and win.editor.nudge(-5))
        b_p.clicked.connect(lambda: win.editor and win.editor.nudge(5))
        self.sus = QDoubleSpinBox()
        self.sus.setRange(0, 16)
        self.sus.setSingleStep(0.25)
        self.sus.setSuffix(" beats")
        b_sus = QPushButton("Sostenido")
        b_sus.setToolTip("Aplica esta duración a las notas seleccionadas (0 = sin sostenido)")
        b_sus.clicked.connect(self._apply_sustain)
        b_x2 = QPushButton("×2")
        b_x2.setToolTip("Doblar el BPM (si se detectó a la mitad en una canción rápida)")
        b_x2.clicked.connect(lambda: self._scale_bpm(2.0))
        b_d2 = QPushButton("÷2")
        b_d2.setToolTip("Dividir el BPM entre 2 (si se detectó al doble)")
        b_d2.clicked.connect(lambda: self._scale_bpm(0.5))
        lay.addWidget(HRow(QLabel("Tempo"), self.bpm, b_bpm, b_x2, b_d2, QLabel("Sincronía"), self.offset, b_off, b_auto, b_fix,
                           stretch_last=True))
        lay.addWidget(HRow(QLabel("Notas seleccionadas"), b_snap, b_m, b_p, self.sus, b_sus, stretch_last=True))

        split = QSplitter(Qt.Horizontal)
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        self.timeline = TimelineView()
        self.timeline.seek_requested.connect(win.seek)
        self.timeline.status.connect(lambda m: self.status.setText(m))
        self.scroll = QScrollBar(Qt.Horizontal)
        self.scroll.valueChanged.connect(lambda v: self.timeline.set_t0(v / 100.0) if not self._syncing else None)
        self._syncing = False
        self.timeline.view_changed.connect(self._view_changed)
        self.follow.toggled.connect(lambda v: setattr(self.timeline, "follow", v))
        ll.addWidget(self.timeline, 1)
        ll.addWidget(self.scroll)
        split.addWidget(left)
        self.highway = HighwayView()
        split.addWidget(self.highway)
        split.setStretchFactor(0, 4)
        split.setStretchFactor(1, 1)
        split.setSizes([900, 260])
        lay.addWidget(split, 1)
        self.status = QLabel("")
        self.status.setObjectName("muted")
        lay.addWidget(self.status)
        b_zi.clicked.connect(lambda: self.timeline.zoom(1.4))
        b_zo.clicked.connect(lambda: self.timeline.zoom(1 / 1.4))
        self.set_tool("select")

    def set_tool(self, name):
        self.timeline.tool = name
        self.t_sel.setChecked(name == "select")
        self.t_add.setChecked(name == "add")
        self.t_del.setChecked(name == "erase")
        self.timeline.setCursor(Qt.CrossCursor if name == "add" else Qt.ArrowCursor)

    def _view_changed(self, t0, vis):
        self._syncing = True
        self.scroll.setRange(0, int(max(0.0, self.timeline.duration - vis * 0.5) * 100))
        self.scroll.setPageStep(int(vis * 100))
        self.scroll.setValue(int(t0 * 100))
        self._syncing = False

    def load(self):
        w = self.win
        if not w.editor:
            self.timeline.set_editor(None, None, None, 1)
            self.highway.set_editor(None)
            return
        dur = w.loaded.info.duration if w.loaded else w.editor.chart.meta.get("duration", 60)
        self.timeline.set_editor(w.editor, w.analysis, w.loaded.peaks if w.loaded else None, dur)
        self.highway.set_editor(w.editor)
        self.refresh()

    def refresh(self):
        ed = self.win.editor
        self.b_play.setIcon(icon("pause" if self.win.player.is_playing() else "play"))
        if not ed:
            return
        self.b_undo.setEnabled(ed.can_undo())
        self.b_redo.setEnabled(ed.can_redo())
        i = self.diff.findData(ed.diff)
        if i >= 0 and i != self.diff.currentIndex():
            self.diff.blockSignals(True)
            self.diff.setCurrentIndex(i)
            self.diff.blockSignals(False)
        if not self.bpm.hasFocus():
            self.bpm.setValue(float(ed.chart.meta.get("bpm") or ed.chart.tempo.main_bpm()))
        if not self.offset.hasFocus():
            self.offset.setValue(int(round(ed.chart.offset_s * 1000)))
        self.timeline.update()
        self.highway.update()
        txt = f"{len(ed.notes)} notas en {DIFF_ES[ed.diff]}"
        if self.win.analysis is not None:
            s = estimate_offset(ed.chart, self.win.analysis, ed.diff)
            if s["n"]:
                txt += f"  ·  sincronía: {s['in_sync_pct']}% de notas a ±35 ms del audio (desfase medio " \
                       f"{s['median_ms']:+.0f} ms)"
        self.status.setText(txt)

    def set_time(self, t):
        self.timeline.set_playhead(t)
        self.highway.set_time(t)

    def _apply_bpm(self):
        ed = self.win.editor
        if not ed:
            return
        try:
            ed.set_bpm(self.bpm.value())
        except ValueError as e:
            QMessageBox.warning(self, "BPM", str(e))

    def _scale_bpm(self, f):
        ed = self.win.editor
        if not ed:
            return
        cur = float(ed.chart.meta.get("bpm") or ed.chart.tempo.main_bpm())
        try:
            ed.set_bpm(cur * f)
            self.bpm.setValue(cur * f)
        except ValueError as e:
            QMessageBox.warning(self, "BPM", str(e))

    def _auto_sync(self):
        ed = self.win.editor
        if not ed or self.win.analysis is None:
            return
        rep = ed.auto_sync()
        self.status.setText(f"Desfase detectado: {rep['suggested_ms']:+.1f} ms en {rep['n']} notas "
                            f"{'(corregido)' if abs(rep['suggested_ms']) >= 2 else '(ya sincronizado)'}")

    def _fix_timing(self):
        ed = self.win.editor
        if ed and self.win.analysis is not None:
            n = ed.fix_timing()
            self.status.setText(f"{n} notas corregidas al ataque real más cercano.")

    def _apply_sustain(self):
        ed = self.win.editor
        if ed and ed.selection:
            ed.set_length(ed.selection, int(round(self.sus.value() * ed.chart.resolution)))


# =====================================================================  EXPORTAR
class ExportPage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        inner = QWidget()
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(14)
        lay.addWidget(page_header("Exportar GH3Live", "Crea el paquete GH3Live para Guitar Hero III en Xbox 360 y la "
                                  "carpeta de la canción para PC (Clone Hero, YARG, GH3 PC), siempre con las 4 "
                                  "dificultades juntas (Fácil, Medio, Difícil y Experto)."))
        c1 = Card("Destino y opciones")
        self.out = QLineEdit(win.db.get("export_dir", str(Path.home() / "Canciones GH3Live")))
        b_browse = tool_button("Elegir…", "folder")
        b_browse.clicked.connect(self._browse)
        c1.lay.addWidget(HRow(QLabel("Carpeta de salida:"), self.out, b_browse))
        self.fmt = QComboBox()
        self.fmt.addItem("OGG Vorbis (recomendado: Clone Hero, YARG, GH3 PC)", "ogg")
        self.fmt.addItem("MP3", "mp3")
        self.chk_mid = QCheckBox("Incluir notes.mid (MIDI Harmonix: Rock Band / GH2 / Onyx)")
        self.chk_mid.setChecked(True)
        self.chk_ascii = QCheckBox("Nombres sin acentos ni símbolos (más seguro para Xbox 360 / GHTCP)")
        self.chk_ascii.setChecked(True)
        c1.lay.addWidget(HRow(QLabel("Audio:"), self.fmt, "stretch"))
        c1.lay.addWidget(self.chk_mid)
        c1.lay.addWidget(self.chk_ascii)
        lay.addWidget(c1)

        c2 = Card("Validación")
        self.b_val = tool_button("Validar chart", "check")
        self.b_val.clicked.connect(self.validate)
        self.val_list = QListWidget()
        self.val_list.setMinimumHeight(110)
        self.val_list.setMaximumHeight(170)
        c2.lay.addWidget(HRow(self.b_val, "stretch"))
        c2.lay.addWidget(self.val_list)
        lay.addWidget(c2)

        c3 = Card("Exportar (Fácil, Medio, Difícil y Experto)")
        self.b_exp = tool_button("Exportar GH3Live", "export", primary=True)
        self.b_exp.clicked.connect(self.export)
        self.b_open = tool_button("Abrir carpeta", "folder")
        self.b_open.setEnabled(False)
        self.b_open.clicked.connect(lambda: self.last and QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.last))))
        self.result = QLabel("")
        self.result.setTextFormat(Qt.RichText)
        self.result.setWordWrap(True)
        self.result.setTextInteractionFlags(Qt.TextSelectableByMouse)
        c3.lay.addWidget(HRow(self.b_exp, self.b_open, "stretch"))
        c3.lay.addWidget(self.result)
        lay.addWidget(c3)

        c4 = Card("Xbox 360 · Guitar Hero III (GH3Live)")
        self.chk_xbox = QCheckBox("Crear también el paquete GH3Live y el gh3_custom_cache para el Xbox 360")
        self.chk_xbox.setChecked(bool(win.db.get("xbox360", True)))
        self.chk_xbox.toggled.connect(lambda v: win.db.set("xbox360", v))
        c4.lay.addWidget(self.chk_xbox)
        expl = QLabel("El programa crea él mismo el archivo <b>…_gh3live</b>: audio MP3 cifrado, chart en el formato "
                      "interno de Guitar Hero III con las 4 dificultades y paquete LIVE de Xbox 360. También rehace "
                      "<b>gh3_custom_cache</b>, la lista que hace que el juego muestre <i>todas</i> tus canciones. "
                      "Al exportar te pregunta dónde guardarlos: elige tu carpeta de canciones o directamente "
                      "<b>USB:\\Content\\0000000000000000\\415607F7\\00000002</b>. El cache incluye todas las "
                      "canciones …_gh3live de esa carpeta. Requiere RGH/JTAG.")
        expl.setWordWrap(True)
        expl.setTextFormat(Qt.RichText)
        c4.lay.addWidget(expl)
        self.lib = QLineEdit(win.db.get("xbox_library", ""))
        self.lib.setPlaceholderText("Se pregunta al exportar")
        self.lib.setToolTip("Carpeta donde se guardan el _gh3live y el gh3_custom_cache. "
                            "El cache incluye todas las canciones …_gh3live de esa carpeta.")
        b_lib = tool_button("Elegir…", "folder")
        b_lib.clicked.connect(self._browse_lib)
        c4.lay.addWidget(HRow(QLabel("Guardar _gh3live en:"), self.lib, b_lib))
        self.b_cache = tool_button("Crear gh3_custom_cache con archivos que elija…", "list")
        self.b_cache.clicked.connect(self._make_cache)
        c4.lay.addWidget(HRow(self.b_cache, stretch_last=True))
        lay.addWidget(c4)
        lay.addStretch(1)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll_page(inner))
        self.last = None

    def refresh(self):
        has = self.win.editor is not None and not self.win.busy()
        self.b_exp.setEnabled(has)
        self.b_cache.setEnabled(not self.win.busy())
        self.b_val.setEnabled(self.win.editor is not None)

    def _browse(self):
        d = QFileDialog.getExistingDirectory(self, "Carpeta de salida", self.out.text())
        if d:
            self.out.setText(d)

    def _browse_lib(self):
        d = QFileDialog.getExistingDirectory(self, "Carpeta con tus paquetes GH3", self.lib.text() or str(Path.home()))
        if d:
            self.lib.setText(d)
            self.win.db.set("xbox_library", d)

    def _make_cache(self):
        from ..core import gh3xbox
        files, _ = QFileDialog.getOpenFileNames(self, "Paquetes GH3 (…_gh3live) a incluir", self.lib.text() or "",
                                                "Todos los archivos (*)")
        if not files:
            return
        out, _ = QFileDialog.getSaveFileName(self, "Guardar gh3_custom_cache",
                                             str(Path(files[0]).parent / "gh3_custom_cache"), "Todos (*)")
        if not out:
            return

        def job(prog, tok):
            pkgs = [f for f in files if Path(f).name.lower() != "gh3_custom_cache"]
            return gh3xbox.build_custom_cache(pkgs, out, prog), out

        def done(res):
            n, path = res
            self.result.setText(f"<p><b style='color:{theme.OK}'>✔ gh3_custom_cache creado con {n} canciones.</b>"
                                f"<br>{path}<br>Cópialo a USB:\\Content\\0000000000000000\\415607F7\\00000002\\ "
                                "junto a los paquetes.</p>")
            self.last = Path(path).parent
            self.b_open.setEnabled(True)

        self.win.run_task("Creando gh3_custom_cache", job, done)

    def show_report(self, issues):
        self.val_list.clear()
        if not issues:
            it = QListWidgetItem(icon("check", theme.OK), "Sin problemas: la chart es jugable y compatible.")
            self.val_list.addItem(it)
            return
        for i in issues:
            col = "#ff6b6b" if i.severity == "error" else theme.WARN
            it = QListWidgetItem(f"[{i.severity.upper()}] {DIFF_ES.get(i.diff, i.diff)}: {i.message}")
            it.setForeground(QColor(col))
            self.val_list.addItem(it)

    def validate(self):
        w = self.win
        if not w.editor:
            return
        rep = validate_chart(w.editor.chart, duration=w.loaded.info.duration if w.loaded else None,
                             analysis=w.analysis)
        self.show_report(rep.issues)
        return rep

    def export(self):
        w = self.win
        if not w.editor or not w.loaded:
            QMessageBox.information(self, "Exportar", "Primero importa una canción y genera la chart.")
            return
        w.db.set("export_dir", self.out.text())
        if self.chk_xbox.isChecked():
            d = QFileDialog.getExistingDirectory(self, "¿Dónde guardo el archivo _gh3live y el gh3_custom_cache?",
                                                 self.lib.text().strip() or self.out.text() or str(Path.home()))
            if not d:
                return
            self.lib.setText(d)
        from ..core.export import ExportOptions, export_song
        opts = ExportOptions(audio_format=self.fmt.currentData(), write_midi=self.chk_mid.isChecked(),
                             ascii_names=self.chk_ascii.isChecked(), xbox360=self.chk_xbox.isChecked(),
                             xbox_library=self.lib.text().strip())
        w.db.set("xbox_library", self.lib.text().strip())
        chart = w.editor.chart.clone()
        info, an, out = w.loaded.info, w.analysis, self.out.text()

        def job(prog, tok):
            return export_song(chart, info, out, an, opts, prog, tok)

        w.run_task("Exportando", job, self._done, on_fail=self._fail)

    def _done(self, res):
        self.last = res.library or res.folder
        self.b_open.setEnabled(True)
        self.show_report(res.chart_report.issues + res.package_report.issues)
        files = ", ".join(res.files)
        html = (f"<p><b style='color:{theme.OK}'>✔ Canción exportada y verificada con las 4 dificultades.</b></p>"
                f"<p>Carpeta (Clone Hero / YARG / GH3 PC): {res.folder}<br>Archivos: {files}</p>")
        if res.xbox_file:
            html += (f"<p><b style='color:{theme.OK}'>✔ GH3Live listo:</b> {res.xbox_file.name} "
                     f"+ gh3_custom_cache ({res.cache_songs} "
                     f"{'canción' if res.cache_songs == 1 else 'canciones'})</p>"
                     f"<p>Guardados en: {res.library}<br>Pásalos a USB:\\Content\\0000000000000000\\415607F7\\00000002\\ "
                     "(reemplaza el gh3_custom_cache anterior).</p>")
            self.b_open.setText(" Abrir carpeta del _gh3live")
        elif res.xbox_error:
            html += f"<p><b style='color:#ff6b6b'>No se pudo crear el paquete de Xbox 360:</b><br>{res.xbox_error}</p>"
            self.b_open.setText(" Abrir carpeta")
        self.result.setText(html)
        self.win.db.log("exportar", str(res.library or res.folder))

    def _fail(self, msg):
        self.result.setText(f"<p><b style='color:#ff6b6b'>No se exportó.</b></p><p>{msg}</p>")


# =====================================================================  PROYECTOS
class ProjectsPage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(14)
        lay.addWidget(page_header("Proyectos", "Las charts se guardan automáticamente al generarlas y con Ctrl+S. "
                                  "Todo queda en tu equipo (SQLite local)."))
        card = Card()
        self.list = QListWidget()
        self.list.itemDoubleClicked.connect(lambda *_: self._open())
        b_open = tool_button("Abrir", "folder", primary=True)
        b_open.clicked.connect(self._open)
        b_save = tool_button("Guardar actual", "save")
        b_save.clicked.connect(win.save_project)
        b_del = tool_button("Eliminar", "trash")
        b_del.clicked.connect(self._delete)
        card.lay.addWidget(HRow(b_open, b_save, b_del, stretch_last=True))
        card.lay.addWidget(self.list, 1)
        lay.addWidget(card, 1)

    def refresh(self):
        self.list.clear()
        for p in self.win.db.list_projects():
            when = datetime.datetime.fromtimestamp(p["updated"]).strftime("%d/%m/%Y %H:%M")
            it = QListWidgetItem(icon("guitar"), f"{p['artist']} - {p['title']}    ·    {when}")
            it.setData(Qt.UserRole, p["id"])
            it.setToolTip(p["audio_path"])
            self.list.addItem(it)

    def _sel(self):
        it = self.list.currentItem()
        return it.data(Qt.UserRole) if it else None

    def _open(self):
        pid = self._sel()
        if pid:
            self.win.open_project(pid)

    def _delete(self):
        pid = self._sel()
        if pid and QMessageBox.question(self, "Eliminar", "¿Eliminar este proyecto? (El audio no se borra)") \
                == QMessageBox.Yes:
            self.win.db.delete_project(pid)
            self.refresh()


# =====================================================================  AJUSTES
class SettingsPage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        inner = QWidget()
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(14)
        lay.addWidget(page_header("Ajustes y estado", "Componentes detectados en este equipo."))
        self.card = Card("Componentes")
        self.body = QLabel()
        self.body.setTextFormat(Qt.RichText)
        self.body.setWordWrap(True)
        self.body.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.card.lay.addWidget(self.body)
        lay.addWidget(self.card)
        c2 = Card("Privacidad y archivos")
        txt = QLabel("Todo el procesamiento es local. La aplicación <b>nunca sube tus canciones</b> a ningún "
                     "servidor. Los archivos temporales se guardan en una carpeta propia y se eliminan de forma "
                     "segura (sobrescritos) al cerrar.")
        txt.setWordWrap(True)
        txt.setTextFormat(Qt.RichText)
        c2.lay.addWidget(txt)
        b_data = tool_button("Abrir carpeta de datos", "folder")
        b_data.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(app_data_dir()))))
        b_tmp = tool_button("Limpiar temporales ahora", "trash")
        b_tmp.clicked.connect(self._clean)
        c2.lay.addWidget(HRow(b_data, b_tmp, stretch_last=True))
        lay.addWidget(c2)
        c3 = Card("Historial")
        self.hist = QListWidget()
        self.hist.setMinimumHeight(180)
        c3.lay.addWidget(self.hist)
        lay.addWidget(c3)
        lay.addStretch(1)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll_page(inner))

    def _clean(self):
        from ..core.paths import temp_manager
        tm = temp_manager()
        tm.cleanup()
        tm.root.mkdir(parents=True, exist_ok=True)
        QMessageBox.information(self, "Temporales", "Archivos temporales eliminados.")

    def refresh(self):
        ff = find_ffmpeg()
        ok_d, why_d = separation.is_available()
        dev = separation.device()[1] if ok_d else "—"
        mad = importlib.util.find_spec("madmom") is not None

        def row(k, ok, v):
            col = theme.OK if ok else theme.WARN
            return f"<tr><td style='padding-right:14px;color:{theme.MUTED}'>{k}</td>" \
                   f"<td><span style='color:{col}'>●</span> {v}</td></tr>"

        html = "<table>" + "".join([
            row("FFmpeg", bool(ff), ff or "no encontrado (necesario)"),
            row("Separación IA (Demucs)", ok_d, why_d),
            row("Dispositivo IA", ok_d, dev),
            row("Beats con red neuronal (madmom)", mad, "instalado" if mad else "no instalado: se usa librosa"),
            row("Reproducción de audio", self.win.player.available, "Qt Multimedia" if self.win.player.available
                else "no disponible"),
            row("Base de datos", True, str(self.win.db.path)),
            row("Python", True, sys.version.split()[0]),
        ]) + "</table>"
        self.body.setText(html)
        self.hist.clear()
        for ts, action, detail in self.win.db.history():
            when = datetime.datetime.fromtimestamp(ts).strftime("%d/%m %H:%M")
            self.hist.addItem(f"{when}  {action}: {detail}")
