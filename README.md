# 🎸 GH3Live Audio Converter AI

Aplicación de escritorio que convierte **cualquier canción** (MP3, WAV, FLAC, OGG, M4A, WMA…) en una
**canción jugable de Guitar Hero III para Xbox 360**: genera las 4 dificultades (Fácil, Medio, Difícil y
Experto), te deja editarlas y crea él mismo el paquete **GH3Live** y el **gh3_custom_cache**, listos para
copiar a la memoria USB. No necesita Onyx ni ningún otro programa. La misma exportación sirve también para
Clone Hero, YARG y GH3 PC.

Todo se procesa en tu computadora: **ninguna canción se sube a internet**.

## Inicio rápido (Windows)

1. Instala **Python 3.12** desde <https://www.python.org/downloads/> y marca *"Add python.exe to PATH"*.
2. Doble clic en **`instalar.bat`** (crea un entorno propio, instala todo, incluido FFmpeg, y hace una autoprueba).
3. Doble clic en **`ejecutar.bat`**.
4. Arrastra tu canción → **Generar Chart AI** → (opcional) **Editar Chart** → **Exportar GH3Live**.
5. Elige dónde guardar el `…_gh3live` y el `gh3_custom_cache` (puede ser directo la USB) y pásalos a
   `USB:\Content\0000000000000000\415607F7\00000002\`. Conéctala al Xbox 360 (RGH/JTAG).

¿Prefieres un `.exe` sin Python? Ejecuta `scripts\build_exe.bat` una vez y copia la carpeta
`dist\GH3Live Audio Converter AI\` a donde quieras.

Manuales: [Instalación](docs/INSTALACION.md) · [Uso](docs/USO.md) · [Formato y Xbox 360](docs/FORMATO_GUITAR_HERO.md)

## Qué hace

| Etapa | Cómo |
|---|---|
| Importación | Arrastrar/soltar o botón, metadatos ID3 (título, artista, álbum, carátula), onda, reproducción, selección de segmento, detección de archivos dañados |
| Análisis | BPM, compás, beats y downbeats, cambios de tempo, intensidad por compás, riffs repetidos, melodía (altura), acordes, solos, bandas de frecuencia, secciones (intro/verso/coro/puente/outro) |
| IA | Detección de beats con red neuronal (madmom, si está instalado) y separación de instrumentos con Demucs (opcional, usa GPU si hay) |
| Generación | Notas nacidas de ataques reales del audio (no aleatorias), cuantizadas a semicorcheas/tresillos/fusas, trastes que siguen la melodía, acordes en acentos, sostenidos donde el sonido se mantiene, riffs repetidos con el mismo patrón, Star Power y solos |
| Dificultades | Fácil (3 trastes) · Medio (4) · Difícil (5) · Experto; cada una es subconjunto de la superior |
| Reglas | Sin notas imposibles, acordes válidos por dificultad, límite de repeticiones, separación mínima, escalado correcto |
| Editor | Carriles estilo Guitar Hero, autopista en perspectiva, zoom, añadir/mover/borrar, sostenidos, deshacer/rehacer, cambio de BPM (×2/÷2), offset, auto-sincronización, corrección de timing, ajustes por nota |
| Exportación | Carpeta con `notes.chart`, `notes.mid`, `song.ini`, `song.ogg`/`song.mp3`, carátula e informe; validada leyendo de nuevo los archivos |
| Xbox 360 | Genera él mismo el paquete LIVE de Guitar Hero III (`…_gh3live`: audio MP3 en FSB cifrado, chart en QB, lista de DLC) y el `gh3_custom_cache` con todas tus canciones, guardados directo en la carpeta que elijas |

## Resultados medidos (pruebas automáticas)

* BPM detectado con error < 0.3 % (tempos de 78 a 190 BPM; en temas muy rápidos puede salir a la mitad → botón ×2).
* 100 % de las notas generadas caen a menos de 20 ms de un ataque real del audio.
* Experto recoge entre el 80 % y el 98 % de las notas reales.
* Canción de 5 minutos: unos 16 s de análisis y menos de 600 MB de memoria.

## Línea de comandos

```
.venv\Scripts\python -m gh3live.cli "mi cancion.mp3" -o "Canciones GH"
.venv\Scripts\python -m gh3live.cli *.mp3 --mp3        (varias a la vez, audio en MP3)
.venv\Scripts\python -m gh3live.cli cancion.mp3 --xbox --biblioteca "C:\C.Hechas"   (también GH3Live + cache)
.venv\Scripts\python -m gh3live.cli --cache "C:\C.Hechas\*_gh3live" -o salida        (solo gh3_custom_cache)
```

## Pruebas

```
.venv\Scripts\python -m pytest -q
```
44 pruebas: importación, archivos corruptos, BPM, onsets, solos y riffs, mapa de tempo, sincronía,
dificultades, determinismo, offset, cambio de BPM, editor (deshacer/rehacer), formatos, exportación
completa, integridad, paquete GH3Live y gh3_custom_cache (formatos binarios, hashes y sincronía del audio dentro del paquete), base de datos e interfaz (flujo completo, cancelación, arrastrar y soltar). Las canciones de prueba se
sintetizan en el momento (sin derechos de autor).

## Versión web

`web/index.html` hace todo en el navegador, sin instalar nada: analiza, genera y edita la canción.
**«Descargar para Xbox 360 (GH3Live)»** baja un ZIP con solo el paquete
`…_gh3live` y el `gh3_custom_cache`. **«Añadir mis canciones GH3…»** mete en el cache
tus paquetes anteriores. El generador es `web/gh3x.js`, un port a JavaScript de `gh3xbox.py` que da salida
idéntica byte a byte. El MP3 se codifica con lamejs (LGPL-3), que se carga desde jsDelivr la primera vez.
Para reconstruir la página: `python web/build.py`.

## Licencia y créditos

GPL v3 (`LICENSE`). El generador de Xbox 360 es un port de Onyx Music Game Toolkit de mtolly
(GPL v3). Detalles en `CREDITOS.md`.

## Estructura

```
gh3live/
  core/            motor sin interfaz
    audio_io.py    importación, ID3, FFmpeg, forma de onda
    analysis.py    análisis musical
    separation.py  Demucs (opcional)
    tempo.py       mapa de tempo tick <-> segundos
    chart_gen.py   generación de notas y dificultades
    sync.py        offset, timing, BPM
    editor_model.py edición con deshacer/rehacer
    chart_format.py notes.chart / notes.mid / song.ini
    validate.py    jugabilidad y compatibilidad
    export.py      carpeta final
    gh3xbox.py     GH3Live (Xbox 360): QB, PAK, FSB, STFS y gh3_custom_cache
    db.py          SQLite: proyectos, ajustes, historial
  ui/              interfaz PySide6
tests/             pruebas + sintetizador de canciones
scripts/           ejecutable de Windows
```
