# Manual de uso

## 1. Importar

* Arrastra el archivo a la zona grande, o pulsa **Importar MP3** (Ctrl+O). También puedes soltarlo en cualquier parte de la ventana.
* Formatos: MP3 (principal), WAV, FLAC, OGG, OPUS, AAC/M4A, WMA, AIFF y el audio de MP4/MKV/WEBM.
* Se leen título, artista, álbum y carátula (ID3). Si faltan, se deducen del nombre del archivo (`Artista - Título.mp3`).
* Si el archivo está dañado, la app lo avisa con un mensaje claro y no se cuelga.

## 2. Análisis (automático)

Al importar, la canción se analiza en segundo plano. La barra inferior muestra el progreso real y tiene un botón **Cancelar**.

Verás:

* BPM y compás,
* beats y número de notas detectadas,
* secciones (intro, verso, coro, puente, outro) coloreadas bajo la onda,
* solos (franja morada),
* riffs repetidos y porcentaje de melodía con altura definida.

**Separación con IA**: si instalaste Demucs, marca la casilla y pulsa **Reanalizar**. La guitarra se analiza aislada y la chart sale más precisa.

**Segmento**: arrastra sobre la onda para generar la chart solo de una parte, por ejemplo para practicar un solo. Doble clic o **Quitar segmento** lo borra. Un clic simple mueve el cursor de reproducción.

## 3. Generar

Pulsa **Generar Chart AI**. Se crean las 4 dificultades a la vez:

| Dificultad | Trastes | Acordes | Rejilla |
|---|---|---|---|
| Fácil | Verde, Rojo, Amarillo | no | corcheas |
| Medio | + Azul | 2 notas contiguas | corcheas / tresillos |
| Difícil | los 5 | 2 notas | semicorcheas / tresillos |
| Experto | los 5 | 2–3 notas | hasta fusas, según lo que suene |

El proyecto se guarda solo en **Proyectos**.

## 4. Editar

**Editar Chart** abre el editor. A la izquierda están los carriles y la línea de tiempo; a la derecha, la autopista como en el juego.

| Acción | Cómo |
|---|---|
| Seleccionar | clic · Mayús+clic suma · arrastrar en vacío = rectángulo · Ctrl+A |
| Mover | arrastrar (tiempo y carril) · flechas ←→ (rejilla) ↑↓ (traste) |
| Añadir | herramienta **Añadir** y clic (arrastra para hacer sostenido) · teclas **1–5** en el cursor |
| Borrar | clic derecho · herramienta **Borrar** · Supr |
| Sostenido | escribe los beats y pulsa **Sostenido** (0 = quitar) |
| Zoom | Ctrl+rueda o lupas · rueda = desplazar |
| Reproducir | Espacio · clic en la regla para saltar |
| Deshacer / Rehacer | Ctrl+Z / Ctrl+Y |
| Rejilla | 1/4 … 1/32 y tresillos |

### Sincronización

* **Offset**: retrasa o adelanta toda la chart respecto al audio y se aplica al exportar. Un valor negativo como −130 ms significa que se añade silencio al inicio para que el primer beat caiga exacto. Es normal.
* **Auto-sincronizar** mide el desfase medio entre notas y ataques reales y lo corrige.
* **Corregir timing** mueve las notas que estén fuera de tiempo (hasta ±60 ms) al ataque real más cercano.
* **−5 ms / +5 ms** hace ajustes finos de las notas seleccionadas.
* **Alinear** pega la selección (o todo) a la rejilla.
* **BPM / ×2 / ÷2**: si una canción rápida salió a la mitad de BPM (150 → 75), pulsa ×2. Las notas no se mueven del audio.

Debajo del editor se muestra la sincronía: el porcentaje de notas a ±35 ms de un ataque real.

## 5. Exportar

En **Exportar GH3Live**:

1. Elige la carpeta de salida.
2. Audio: OGG (recomendado) o MP3.
3. Opciones: incluir `notes.mid` y usar nombres sin acentos (recomendado para Xbox 360 / GHTCP).
4. **Validar chart** muestra errores y avisos.
5. **Exportar GH3Live** crea `Artista - Título\` y la vuelve a leer desde disco para verificarla.

Si hay errores que harían injugable la chart, no se exporta nada y se explica el motivo.

## 6. Pasar al Xbox 360

Con la casilla **«Crear también el paquete listo para el Xbox 360»** activada (lo está por defecto), al
exportar se crea además la carpeta **«<Artista - Título> - Xbox 360 (copiar a la USB)»**:

1. Copia la carpeta `Content` que hay dentro a la **raíz** de tu memoria USB (FAT32). Debe quedar
   `USB:\Content\0000000000000000\415607F7\00000002\<canción>_gh3live`.
2. Conecta la USB al Xbox 360 (RGH/JTAG). También puedes copiarlo al disco duro con Aurora o por FTP en
   `Hdd1:\Content\0000000000000000\415607F7\00000002\`.
3. Abre Guitar Hero III: la canción aparece entre las descargables y en el juego eliges Fácil, Medio,
   Difícil o Experto.

La primera vez la app descarga el motor de Xbox 360 (Onyx, unos 60 MB) y lo guarda para siempre. También
puedes hacerlo antes con **Descargar motor ahora**. Si el paso de Xbox 360 falla, la carpeta normal de la
canción se conserva igual y se muestra el motivo.

**Otros juegos:** la carpeta normal se juega en Clone Hero y YARG (cópiala en `Songs`) y en GH3 PC (con GHTCP).

## Línea de comandos (conversión por lotes)

```
.venv\Scripts\python -m gh3live.cli "C:\Música\*.mp3" -o "C:\Canciones GH" --xbox
```
