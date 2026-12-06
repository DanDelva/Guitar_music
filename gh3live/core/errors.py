"""Excepciones propias con mensajes pensados para mostrarse al usuario."""
import threading


class GH3Error(Exception):
    """Error base de la aplicación (el mensaje es apto para el usuario)."""


class AudioImportError(GH3Error):
    pass


class CorruptAudioError(AudioImportError):
    pass


class AnalysisError(GH3Error):
    pass


class ChartGenError(GH3Error):
    pass


class ExportError(GH3Error):
    pass


class ValidationFailed(ExportError):
    def __init__(self, message, report=None):
        super().__init__(message)
        self.report = report


class Cancelled(GH3Error):
    """El usuario canceló la tarea."""


class CancelToken:
    """Token cooperativo de cancelación para tareas en segundo plano."""

    def __init__(self):
        self._ev = threading.Event()

    def cancel(self):
        self._ev.set()

    @property
    def cancelled(self):
        return self._ev.is_set()

    def check(self):
        if self._ev.is_set():
            raise Cancelled("Proceso cancelado por el usuario.")


def sub_progress(cb, lo, hi):
    """Devuelve un callback que mapea 0..1 al rango lo..hi del callback padre."""
    if cb is None:
        return lambda f, m="": None

    def inner(frac, msg=""):
        cb(lo + (hi - lo) * max(0.0, min(1.0, frac)), msg)

    return inner
