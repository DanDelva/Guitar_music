"""Reproductor de audio con posición interpolada (cursor fluido para el editor)."""
import time

from PySide6.QtCore import QObject, QTimer, QUrl, Signal

try:
    from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
    HAVE_MM = True
except Exception:  # Qt Multimedia no disponible
    HAVE_MM = False


class AudioPlayer(QObject):
    position = Signal(float)          # segundos
    playing_changed = Signal(bool)
    error = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.available = HAVE_MM
        self._base_ms = 0.0
        self._base_wall = 0.0
        self._playing = False
        self._loop = None
        self._timer = QTimer(self)
        self._timer.setInterval(15)
        self._timer.timeout.connect(self._tick)
        if HAVE_MM:
            self.out = QAudioOutput(self)
            self.out.setVolume(0.9)
            self.mp = QMediaPlayer(self)
            self.mp.setAudioOutput(self.out)
            self.mp.positionChanged.connect(self._on_pos)
            self.mp.playbackStateChanged.connect(self._on_state)
            self.mp.errorOccurred.connect(lambda *_: self.error.emit(self.mp.errorString()))

    def load(self, path):
        if not self.available:
            return
        self.stop()
        self.mp.setSource(QUrl.fromLocalFile(str(path)))

    def is_playing(self):
        return self._playing

    def current(self):
        if self._playing:
            return (self._base_ms + (time.perf_counter() - self._base_wall) * 1000.0) / 1000.0
        return self._base_ms / 1000.0

    def play(self):
        if not self.available:
            self.error.emit("Reproducción no disponible (falta Qt Multimedia).")
            return
        self.mp.play()

    def pause(self):
        if self.available:
            self.mp.pause()

    def toggle(self):
        self.pause() if self._playing else self.play()

    def stop(self):
        if self.available:
            self.mp.stop()
        self._base_ms = 0.0
        self.position.emit(0.0)

    def seek(self, seconds):
        seconds = max(0.0, float(seconds))
        self._base_ms = seconds * 1000.0
        self._base_wall = time.perf_counter()
        if self.available:
            self.mp.setPosition(int(seconds * 1000))
        self.position.emit(seconds)

    def set_volume(self, v):
        if self.available:
            self.out.setVolume(max(0.0, min(1.0, v)))

    def set_loop(self, seg):
        self._loop = seg

    def _on_pos(self, ms):
        est = self._base_ms + (time.perf_counter() - self._base_wall) * 1000.0 if self._playing else ms
        if not self._playing or abs(est - ms) > 60:
            self._base_ms = float(ms)
            self._base_wall = time.perf_counter()

    def _on_state(self, st):
        playing = st == QMediaPlayer.PlayingState
        if playing:
            self._base_ms = float(self.mp.position())
            self._base_wall = time.perf_counter()
            self._timer.start()
        else:
            self._base_ms = float(self.mp.position())
            self._timer.stop()
        self._playing = playing
        self.playing_changed.emit(playing)
        self.position.emit(self.current())

    def _tick(self):
        t = self.current()
        if self._loop and t >= self._loop[1]:
            self.seek(self._loop[0])
            return
        self.position.emit(t)
