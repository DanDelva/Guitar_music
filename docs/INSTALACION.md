# Manual de instalación

## Requisitos

* Windows 10 u 11 (también funciona en macOS y Linux).
* **Python 3.12** (sirven 3.11 y 3.13).
* 4 GB de RAM como mínimo. Una canción de 5 minutos usa unos 600 MB.
* Unos 600 MB de disco para las dependencias, o 3 GB más si instalas la separación con IA.
* FFmpeg **no** hay que instalarlo: se descarga automáticamente con `imageio-ffmpeg`.

## Opción A: con los scripts (recomendada)

1. Descarga Python 3.12 de <https://www.python.org/downloads/>.
   En el instalador marca **"Add python.exe to PATH"**.
2. Descomprime el proyecto en una carpeta, por ejemplo `C:\GH3Live`.
3. Doble clic en `instalar.bat`. El script:
   - crea un entorno virtual `.venv` (no toca tu Python global),
   - instala las dependencias de `requirements.txt`,
   - ejecuta una **autoprueba**: sintetiza una canción, la convierte y valida el paquete. Debe terminar con `AUTOPRUEBA: OK`.
4. Abre la app con `ejecutar.bat`.

## Opción B: manual

```bat
cd C:\GH3Live
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m gh3live --selftest
.venv\Scripts\python -m gh3live
```

## Opción C: ejecutable `.exe` (sin Python en el equipo de destino)

Después de la opción A:

```bat
scripts\build_exe.bat
```

Se crea `dist\GH3Live Audio Converter AI\`. Esa carpeta se puede copiar a cualquier PC con Windows. El ejecutable incluye FFmpeg. La separación con IA (Demucs) no se incluye en el .exe por su tamaño.

## Opcional: separación de instrumentos con IA (Demucs)

```bat
.venv\Scripts\python -m pip install -r requirements-ai.txt
```

* Con tarjeta **NVIDIA**, instala primero PyTorch con CUDA (ver <https://pytorch.org>) y la app usará la GPU automáticamente.
* Sin GPU funciona por CPU, más lento: unos 1–3 minutos por canción.
* La primera vez Demucs descarga su modelo (~80 MB). Es lo único que se descarga; tu audio nunca sale del equipo.
* Actívalo en Inicio → «Separar instrumentos con IA» → **Reanalizar**.

## Opcional: beats con red neuronal (madmom)

Si `madmom` está instalado (`pip install madmom`, puede requerir compiladores), la app lo usa automáticamente para beats y downbeats. Si no, usa librosa. En **Ajustes** puedes ver qué componentes están activos.

## Problemas frecuentes

| Problema | Solución |
|---|---|
| «No se encontró Python» | Reinstala Python marcando *Add to PATH*, o usa el lanzador `py`. |
| Error al instalar `numba`/`llvmlite` | Usa Python 3.12; las versiones muy nuevas pueden no tener paquetes listos todavía. |
| No suena el audio | Revisa la salida de audio de Windows. La reproducción usa Qt Multimedia. |
| «Archivo dañado» | Prueba a convertirlo o descargarlo de nuevo. FFmpeg no pudo decodificarlo. |
| La autoprueba falla | Ejecuta `.venv\Scripts\python -m pytest -q` y revisa qué prueba falla. |
