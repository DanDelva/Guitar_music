# Formato de exportación «GH3Live»: investigación y documentación

## Qué es «GH3Live»

Es el nombre del archivo de canción de **Guitar Hero III para Xbox 360** que genera Onyx Music Game Toolkit
(`…_gh3live`). Este programa lo **genera por sí mismo**, sin Onyx ni otros programas. El generador
(`gh3live/core/gh3xbox.py`) es un port de esa parte de Onyx (GPL v3, ver `CREDITOS.md`).

### Contenido del paquete

Paquete **STFS «LIVE»** de Xbox 360: Title ID `415607F7` (Guitar Hero III), tipo de contenido `00000002`
(contenido descargable), tablas de hash SHA-1 y firma en blanco (para consolas RGH/JTAG). Lleva 9 archivos:

| Archivo | Contenido |
|---|---|
| `<id>.fsb.xen` | FSB3 v3.1 con 2 pistas MP3 (vista previa de 30 s y canción), 128 kbps, 48 kHz estéreo; cada byte con los bits invertidos y XOR con `5atu6w4zaw` |
| `<id>.dat.xen` | índice: nº de pistas, tamaño del FSB y la clave QB de `<id>_preview` / `<id>_song` con su posición |
| `<id>_song.pak.xen` | PAK con `songs\<id>.mid.qb`: notas de las 4 dificultades `[ms, duración, trastes]`, Star Power, `fretbars`, `timesig`, secciones (`markers`) |
| `dlNNNNNNNNNN.pak.xen` | script de DLC de GH3 |
| `dlNNNNNNNNNN_text.pak.xen` (+ `_f`, `_g`, `_i`, `_s`) | lista de canciones descargables («Temas descargados» en español) con título, artista, etc. |

Detalles de la conversión:

* Las notas se escriben en milisegundos. Cada nota lleva una máscara de bits por traste (verde = 1, rojo = 2, amarillo = 4, azul = 8, naranja = 16). Los HOPO los calcula el juego.
* GH3 necesita al menos 3 s antes de la primera nota. Si hace falta, se añaden compases de silencio al inicio del audio y de la chart.
* Al final se pone una nota de relleno en la pista de ritmo para que la canción dure hasta que acabe el audio, igual que hace Onyx.
* El audio va en MP3, una de las dos opciones de Onyx para Xbox (la otra es XMA). En algunos casos puede tener un pequeño retraso; si notas desfase, ajusta el offset en el editor.

### gh3_custom_cache

Cada paquete trae su propia lista de DLC, y GH3 se queda solo con la última que carga. Por eso, con varias
canciones personalizadas solo verías una. **`gh3_custom_cache`** es otro paquete LIVE que reúne las listas
de todas tus canciones (`dl2000000000_text*.pak.xen`, ordenadas por título).

El programa lo rehace en cada exportación con **todas las canciones de tu biblioteca**. La biblioteca es la
carpeta donde guardas tus `…_gh3live`; puedes apuntarla a la carpeta de las que ya tenías hechas con Onyx.
También lo puedes crear a mano con **«Crear gh3_custom_cache con archivos que elija…»**.

### En la consola

```
<Artista - Título> - Xbox 360 (copiar a la USB)/
└── Content/0000000000000000/415607F7/00000002/
    ├── <Título>_gh3live
    └── gh3_custom_cache
```

Copia `Content` a la raíz de la USB en FAT32, reemplazando el `gh3_custom_cache` anterior, o al disco duro
con Aurora/FTP en la misma ruta.

### Verificación

`tests/test_gh3xbox.py` comprueba:

* que los archivos se escriben y se vuelven a leer idénticos;
* que el script de DLC oficial se reescribe byte a byte igual;
* los SHA-1 del STFS;
* que las notas del paquete caen sobre los ataques del MP3 que va dentro;
* el cache.

Falta probar el paquete en una consola real; es lo primero que hay que hacer con cada versión nueva.

## Carpeta intermedia (también se usa en PC)

La carpeta de abajo es la entrada que lee Onyx y, a la vez, la canción para Clone Hero, YARG y GH3 PC.

## Estructura de la carpeta exportada

```
Artista - Título/
├── notes.chart          chart de texto (Feedback/Moonscraper)
├── notes.mid            la misma chart en MIDI Harmonix
├── song.ogg             audio Vorbis 44.1 kHz estéreo (o song.mp3)
├── song.ini             metadatos
├── album.png|jpg        carátula (si el MP3 la tenía)
└── gh3live_report.json  informe: BPM, offset, notas, sincronía, validación
```

Los nombres `notes.chart`, `song.ogg` y `song.ini` son los que buscan Clone Hero e importadores como Onyx.
Un chart importado de GH3 que no se llame así no aparece en el juego.

## notes.chart

Texto UTF-8, secciones `[Nombre]` con bloque `{ }` y líneas `posición = evento`.

```
[Song]
{
  Name = "Título"
  Artist = "Artista"
  Charter = "GH3Live Audio Converter AI"
  Offset = 0
  Resolution = 192          ← ticks por negra (obligatorio)
  MusicStream = "song.ogg"
}
[SyncTrack]
{
  0 = TS 4                  ← compás 4/4 (exponente opcional, 2 = negra)
  0 = B 120000              ← tempo en milésimas de BPM (120000 = 120 BPM)
}
[Events]
{
  768 = E "section Verse 1"
  15744 = E "end"
}
[ExpertSingle]              ← también HardSingle, MediumSingle, EasySingle
{
  768 = N 0 0               ← N traste duración: 0 verde, 1 rojo, 2 amarillo, 3 azul, 4 naranja
  768 = N 1 0               ← misma posición = acorde
  960 = N 2 192             ← duración > 0 = nota sostenida
  1536 = S 2 1440           ← frase de Star Power (tipo 2) y su longitud
  9216 = E solo             ← inicio de solo (evento local)
  12288 = E soloend
}
```

Reglas que aplica la app:

* tempo y compás obligatorios en el tick 0;
* el tick 0 equivale al segundo 0 del audio exportado (el offset se aplica al audio, por eso `Offset = 0`);
* solo se usan N 0–4, que es lo que soporta GH3 (sin notas abiertas);
* HOPO natural: el juego calcula los HOPO según la distancia entre notas (umbral por defecto 65/192 de negra).

## notes.mid (MIDI Harmonix)

* Tipo 1, 480 ticks por negra. Pista 0: tempo y compás.
* Pista **`PART GUITAR`**: notas 60–64 Fácil, 72–76 Medio, 84–88 Difícil, 96–100 Experto (verde → naranja); 116 = Star Power; 103 = solo.
* Pista **`EVENTS`**: `[section …]`, `[music_end]`, `[end]`.

## song.ini

```
[song]
name = Título
artist = Artista
album = …
genre = rock
charter = GH3Live Audio Converter AI
song_length = 245000        (ms)
preview_start_time = 61000  (ms, inicio del primer coro)
diff_guitar = 3             (0–6, calculado por notas/segundo en Experto)
delay = 0
```

## Audio

* OGG Vorbis (`libvorbis -q 6`), 44.1 kHz, estéreo, sin metadatos. Si FFmpeg no tiene Vorbis, se usa MP3 (`libmp3lame -q 2`).
* El offset global se aplica aquí: si es positivo se recorta el inicio; si es negativo se añade silencio.

## Validaciones de compatibilidad

Antes de exportar (`validate_chart`):

* cada dificultad tiene notas, sin duplicados ni ticks negativos y con trastes 0–4;
* acordes válidos por dificultad (Fácil ninguno; Medio 2 contiguas; Difícil 2 notas; Experto hasta 3);
* sin saltos de ≥3 trastes en menos de 90 ms, sin sostenidos solapados y sin notas después del audio;
* escalado Fácil < Medio < Difícil < Experto y aviso de repetición excesiva;
* sincronía con el audio medida contra los ataques reales.

Después de exportar (`validate_package`), se vuelven a leer los archivos desde disco:

* `notes.chart` parsea, tiene `Resolution`, `B` y `TS` en 0, secciones conocidas y las notas coinciden 1:1 con la chart editada;
* `MusicStream` apunta a un audio existente que FFmpeg decodifica completo;
* la chart no dura más que el audio;
* `song.ini` tiene `[song]` y nombre;
* `notes.mid` tiene el mismo número de notas por dificultad que `notes.chart`.

Si algo falla, la carpeta parcial se borra y no queda nada a medias.

## Fuentes

* Especificación .chart y song.ini: GuitarGame_ChartFormats (TheNathannator): thenathannator.github.io/GuitarGame_ChartFormats
* Nombres de archivo que espera Clone Hero (`notes.chart`, `song.ogg`/`song.mp3`): wiki.clonehero.net
* Onyx Music Game Toolkit: github.com/mtolly/onyx (`CommandLine.hs`, `Build/GuitarHero3.hs`, `Project.hs` → `TargetGH3`)
* Customs de GH3 en Xbox 360 con Onyx en consolas RGH/JTAG: guías de la comunidad (YouTube, RhythmVerse)
