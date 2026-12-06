"""Ejecución de tareas pesadas en segundo plano (la interfaz nunca se bloquea)."""
import traceback

from PySide6.QtCore import QThread, Signal

from ..core.errors import Cancelled, CancelToken, GH3Error


class Worker(QThread):
    progress = Signal(float, str)
    done = Signal(object)
    failed = Signal(str)
    cancelled = Signal()

    def __init__(self, fn, parent=None):
        super().__init__(parent)
        self.fn = fn
        self.token = CancelToken()

    def cancel(self):
        self.token.cancel()

    def run(self):
        try:
            result = self.fn(lambda f, m="": self.progress.emit(float(f), str(m)), self.token)
        except Cancelled:
            self.cancelled.emit()
            return
        except GH3Error as e:
            self.failed.emit(str(e))
            return
        except MemoryError:
            self.failed.emit("Memoria insuficiente para procesar este archivo. Cierra otros programas o "
                             "selecciona un segmento más corto.")
            return
        except Exception as e:  # error inesperado: mensaje claro + detalle técnico
            self.failed.emit(f"Error inesperado: {e}\n\nDetalle técnico:\n{traceback.format_exc(limit=4)}")
            return
        self.done.emit(result)
