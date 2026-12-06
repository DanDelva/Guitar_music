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

Con la casilla **«Crear también el paquete GH3Live y el gh3_custom_cache»** activada (lo está por defecto),
al exportar se crea la carpeta **«<Artista - Título> - Xbox 360 (copiar a la USB)»** con:

* `Content\0000000000000000\415607F7\00000002\<Título>_gh3live`: la canción.
* `…\00000002\gh3_custom_cache`: la lista de **todas** tus canciones personalizadas.

**Biblioteca:** pon en «Biblioteca de canciones GH3» la carpeta donde guardas tus `…_gh3live`, por ejemplo
`C.Hechas`. Cada canción nueva se guarda ahí y el `gh3_custom_cache` se rehace con todas. Así el juego
muestra la lista completa y no solo la última. Si quieres un cache con archivos concretos, usa **«Crear
gh3_custom_cache con archivos que elija…»**.

Para pasarlo:

1. Copia la carpeta `Content` a la raíz de tu USB (FAT32). Si Windows pregunta, reemplaza el `gh3_custom_cache`.
2. Conecta la USB al Xbox 360 con RGH/JTAG, o cópialo al disco duro con Aurora/FTP en la misma ruta.
3. En Guitar Hero III la canción aparece entre las descargables con Fácil, Medio, Difícil y Experto.

**Desde la web:** pulsa **«Descargar para Xbox 360 (GH3Live)»**. Baja un ZIP con la misma carpeta
`Content`: descomprímelo en la raíz de la USB. Antes de descargar, usa **«Añadir mis canciones GH3…»** con
tus `…_gh3live` anteriores para que el `gh3_custom_cache` las incluya todas.

**Otros juegos:** la carpeta normal se juega en Clone Hero y YARG (cópiala en `Songs`) y en GH3 PC (con GHTCP).

## Línea de comandos (conversión por lotes)

```
.venv\Scripts\python -m gh3live.cli "C:\Música\*.mp3" -o "C:\Canciones GH" --xbox --biblioteca "C:\C.Hechas"
```
