"""Motor de la aplicación (independiente de la interfaz)."""
import os
import tempfile

# numba (usado por librosa) necesita una carpeta de caché con permisos de escritura,
# también cuando la app está instalada en una carpeta protegida o empaquetada como .exe
os.environ.setdefault("NUMBA_CACHE_DIR", os.path.join(tempfile.gettempdir(), "gh3live-numba-cache"))
