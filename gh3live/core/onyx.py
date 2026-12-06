"""Paquete de Xbox 360 para Guitar Hero III mediante el motor de Onyx (integrado).

Onyx Music Game Toolkit (https://github.com/mtolly/onyx, software libre GPL v3, de mtolly) es la
herramienta que hace el último paso hacia la consola. Este módulo la maneja por línea de comandos para
que el usuario no tenga que abrirla nunca:

    1. onyx import  <carpeta de la canción>  --to <proyecto>   (lee notes.mid/notes.chart + song.ini + audio)
    2. se añade a song.yml el destino   targets: { gh3: { game: gh3 } }
    3. onyx build   <proyecto>/song.yml --target gh3 --to <archivo>_gh3live

Onyx entonces: codifica el audio a XMA dentro de un FSB cifrado (.fsb.xen/.dat.xen), traduce la chart al
formato QB/PAK de Neversoft, registra la canción en la lista de DLC (5 idiomas) y lo empaqueta todo como
paquete STFS "LIVE" con el Title ID de Guitar Hero III (415607F7). Ese archivo es el «GH3Live».

En la consola va en:  Content/0000000000000000/415607F7/00000002/<archivo>
"""
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

from .errors import ExportError
from .paths import app_data_dir, sanitize_name, temp_manager, unique_dir

GH3_TITLE_ID = "415607F7"
CONTENT_TYPE_DLC = "00000002"
RELEASES_API = "https://api.github.com/repos/mtolly/onyx/releases/latest"
FALLBACK_VERSIONS = ["20261111", "20261016"]
ASSET_RE = {"win": r"^onyx-command-line-(\d+)-windows-x64\.zip$"}
ONYX_URL = "https://github.com/mtolly/onyx"


def onyx_home() -> Path:
    d = app_data_dir() / "onyx"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _exe_names():
    return ["onyx.exe"] if sys.platform.startswith("win") else ["onyx", "onyx.exe"]


def find_onyx(configured=None):
    """Busca el ejecutable de Onyx: ruta configurada, variable GH3_ONYX, copia integrada o PATH."""
    for c in (configured, os.environ.get("GH3_ONYX")):
        if c and Path(c).is_file():
            return str(Path(c))
    home = onyx_home()
    found = []
    for name in _exe_names():
        found += [p for p in home.rglob(name) if p.is_file()]
    if found:
        return str(sorted(found, key=lambda p: str(p))[-1])     # la versión más nueva
    for name in _exe_names():
        w = shutil.which(name)
        if w:
            return w
    return None


def pick_asset(release_json, platform="win"):
    """Elige el zip de línea de comandos de un JSON de 'releases/latest' de GitHub."""
    pat = re.compile(ASSET_RE[platform])
    for a in release_json.get("assets", []):
        m = pat.match(a.get("name", ""))
        if m:
            return a["browser_download_url"], m.group(1)
    return None, None


def _urlopen(url, timeout=60):
    req = urllib.request.Request(url, headers={"User-Agent": "GH3Live-Audio-Converter-AI"})
    return urllib.request.urlopen(req, timeout=timeout)


def download_onyx(progress=None, cancel=None):
    """Descarga e instala la versión de línea de comandos de Onyx (solo Windows) en la carpeta de datos."""
    p = progress or (lambda f, m="": None)
    if not sys.platform.startswith("win"):
        raise ExportError("La descarga automática del motor de Xbox 360 es para Windows. En este sistema, "
                          "descarga Onyx desde " + ONYX_URL + "/releases e indica la ruta en Exportar.")
    p(0.02, "Buscando la última versión del motor de Xbox 360 (Onyx)…")
    urls = []
    try:
        with _urlopen(RELEASES_API, 30) as r:
            url, ver = pick_asset(json.loads(r.read().decode("utf-8")))
            if url:
                urls.append((url, ver))
    except Exception:
        pass
    for v in FALLBACK_VERSIONS:
        urls.append((f"{ONYX_URL}/releases/download/{v}/onyx-command-line-{v}-windows-x64.zip", v))
    last_err = None
    for url, ver in urls:
        dest = onyx_home() / ver
        zpath = onyx_home() / f"onyx-{ver}.zip.part"
        try:
            with _urlopen(url, 60) as r, open(zpath, "wb") as f:
                total = int(r.headers.get("Content-Length") or 0)
                got = 0
                while True:
                    if cancel is not None:
                        cancel.check()
                    chunk = r.read(1 << 16)
                    if not chunk:
                        break
                    f.write(chunk)
                    got += len(chunk)
                    if total:
                        p(0.05 + 0.85 * got / total, f"Descargando motor de Xbox 360… {got / 1048576:.0f} de "
                                                     f"{total / 1048576:.0f} MB")
            p(0.92, "Instalando el motor…")
            if dest.exists():
                shutil.rmtree(dest, ignore_errors=True)
            with zipfile.ZipFile(zpath) as z:
                for member in z.namelist():                     # protección contra rutas fuera de la carpeta
                    target = (dest / member).resolve()
                    if not str(target).startswith(str(dest.resolve())):
                        raise ExportError("El archivo descargado contiene rutas no válidas.")
                z.extractall(dest)
            zpath.unlink(missing_ok=True)
            exe = find_onyx()
            if not exe:
                raise ExportError("No se encontró onyx.exe dentro de la descarga.")
            p(1.0, "Motor de Xbox 360 instalado")
            return exe
        except Exception as e:
            if cancel is not None and cancel.cancelled:
                zpath.unlink(missing_ok=True)
                raise
            last_err = e
            zpath.unlink(missing_ok=True)
    raise ExportError("No se pudo descargar el motor de Xbox 360 (Onyx). Revisa tu conexión a internet o "
                      f"descárgalo de {ONYX_URL}/releases (archivo onyx-command-line-…-windows-x64.zip), "
                      f"descomprímelo e indica la ruta de onyx.exe.\nDetalle: {last_err}")


def _run(cmd, cwd, cancel, progress, lo, hi, label, timeout=1800):
    flags = 0x08000000 if sys.platform.startswith("win") else 0     # CREATE_NO_WINDOW
    proc = subprocess.Popen([str(c) for c in cmd], cwd=str(cwd), stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, creationflags=flags)
    lines = []
    import threading
    import time

    def reader():
        for raw in iter(proc.stdout.readline, b""):
            lines.append(raw.decode("utf-8", "replace").rstrip())

    th = threading.Thread(target=reader, daemon=True)
    th.start()
    start = time.time()
    while proc.poll() is None:
        if cancel is not None and cancel.cancelled:
            proc.kill()
            cancel.check()
        el = time.time() - start
        if el > timeout:
            proc.kill()
            raise ExportError(f"Onyx tardó demasiado en «{label}».")
        if progress:
            last = next((l for l in reversed(lines) if l.strip()), "")
            progress(lo + (hi - lo) * min(0.95, el / (el + 20)), f"{label}… {last[:70]}")
        time.sleep(0.2)
    th.join(timeout=5)
    if proc.returncode != 0:
        tail = "\n".join(l for l in lines[-12:] if l.strip())
        raise ExportError(f"Onyx no pudo completar «{label}» (código {proc.returncode}).\n{tail}")
    return lines


def add_gh3_target(yml_path: Path):
    """Añade el destino Guitar Hero III a song.yml de Onyx sin tocar el resto del archivo."""
    text = yml_path.read_text(encoding="utf-8")
    lines = text.splitlines()
    block = ["  gh3:", "    game: gh3"]
    out, done, i = [], False, 0
    while i < len(lines):
        ln = lines[i]
        m = re.match(r"^targets:\s*(\{\s*\}|null|~)?\s*(#.*)?$", ln)
        if m and not done:
            out.append("targets:")
            out += block
            done = True
            i += 1
            # quitar un destino gh3 previo para no duplicar la clave
            while i < len(lines) and (lines[i].startswith(" ") or not lines[i].strip()):
                if re.match(r"^\s{2}gh3:\s*$", lines[i]):
                    i += 1
                    while i < len(lines) and re.match(r"^\s{4,}", lines[i]):
                        i += 1
                    continue
                out.append(lines[i])
                i += 1
            continue
        if re.match(r"^targets:\s*\{.+\}\s*$", ln) and not done:
            raise ExportError("Formato inesperado de 'targets' en el proyecto de Onyx.")
        out.append(ln)
        i += 1
    if not done:
        if out and out[-1].strip():
            out.append("")
        out += ["targets:"] + block
    new = "\n".join(out) + "\n"
    try:
        import yaml
        data = yaml.safe_load(new)
        assert data["targets"]["gh3"]["game"] == "gh3"
    except ImportError:
        pass
    except Exception as e:
        raise ExportError(f"No se pudo preparar el proyecto de Onyx (song.yml): {e}")
    yml_path.write_text(new, encoding="utf-8")


def check_live_package(path: Path):
    """Comprueba que el archivo es un paquete STFS LIVE de Xbox 360 para Guitar Hero III."""
    data = Path(path).read_bytes()[:0x400] if Path(path).is_file() else b""
    if len(data) < 0x364 or data[:4] != b"LIVE":
        raise ExportError("Onyx no generó un paquete LIVE de Xbox 360 válido.")
    title_id = data[0x360:0x364].hex().upper()
    if title_id != GH3_TITLE_ID:
        raise ExportError(f"El paquete es para otro juego (Title ID {title_id}), no Guitar Hero III.")
    content_type = data[0x344:0x348].hex().upper()
    return title_id, content_type if content_type != "00000000" else CONTENT_TYPE_DLC


def build_xbox360(song_folder, out_root, onyx_exe, progress=None, cancel=None):
    """Crea el paquete GH3 de Xbox 360 a partir de la carpeta exportada.

    Devuelve (archivo_gh3live, carpeta_usb) donde carpeta_usb contiene Content/... lista para copiar.
    """
    p = progress or (lambda f, m="": None)
    if not onyx_exe or not Path(onyx_exe).is_file():
        raise ExportError("No se encontró el motor de Xbox 360 (Onyx).")
    song_folder = Path(song_folder)
    name = sanitize_name(song_folder.name, "cancion", ascii_only=True)
    work = temp_manager().subdir(f"onyx-{os.getpid()}-{abs(hash(str(song_folder))) % 10 ** 8}")
    if work.exists():
        shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    proj = work / "proyecto"
    p(0.02, "Preparando la canción para Xbox 360…")
    _run([onyx_exe, "import", song_folder, "--to", proj], work, cancel, p, 0.02, 0.2, "Importando en Onyx")
    ymls = sorted(proj.rglob("song.yml"))
    if not ymls:
        raise ExportError("Onyx importó la canción pero no creó song.yml.")
    add_gh3_target(ymls[0])
    built = work / f"{name}_gh3live"
    _run([onyx_exe, "build", ymls[0], "--target", "gh3", "--to", built], ymls[0].parent, cancel, p, 0.2, 0.92,
         "Creando paquete de Guitar Hero III (audio XMA, chart y LIVE)")
    p(0.94, "Verificando el paquete…")
    title_id, content_type = check_live_package(built)
    out_root = Path(out_root)
    usb = unique_dir(out_root, f"{name} - Xbox 360 (copiar a la USB)")
    dest_dir = usb / "Content" / "0000000000000000" / title_id / content_type
    dest_dir.mkdir(parents=True)
    dest = dest_dir / built.name
    shutil.copy2(built, dest)
    (usb / "LEEME - como pasarlo al Xbox 360.txt").write_text(
        "CÓMO PASAR LA CANCIÓN A TU XBOX 360 (Guitar Hero III)\r\n"
        "=====================================================\r\n\r\n"
        "1. Copia la carpeta «Content» de aquí a la RAÍZ de tu memoria USB (formateada en FAT32).\r\n"
        "   Debe quedar:  USB:\\Content\\0000000000000000\\" + title_id + "\\" + content_type + "\\" + built.name + "\r\n"
        "   Si ya existe «Content» en la USB, deja que Windows combine las carpetas.\r\n"
        "2. Conecta la USB al Xbox 360. Con Aurora/FSD también puedes copiarlo al disco duro en\r\n"
        "   Hdd1:\\Content\\0000000000000000\\" + title_id + "\\" + content_type + "\\  (o por FTP).\r\n"
        "3. Abre Guitar Hero III: la canción aparece en la lista de canciones descargables\r\n"
        "   con las 4 dificultades (Fácil, Medio, Difícil y Experto).\r\n\r\n"
        "Requisitos: consola con RGH/JTAG (los paquetes de canciones personalizadas no están firmados por\r\n"
        "Microsoft).\r\n\r\n"
        "Paquete creado con el motor de Onyx Music Game Toolkit (GPL v3): " + ONYX_URL + "\r\n",
        encoding="utf-8")
    p(1.0, "Paquete de Xbox 360 listo")
    shutil.rmtree(work, ignore_errors=True)
    return dest, usb
