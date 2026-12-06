# Formato de exportación «GH3Live»: investigación y documentación

## Qué es «GH3Live»

Lo encontré en el código fuente de Onyx Music Game Toolkit (github.com/mtolly/onyx). Al compilar una
canción para Guitar Hero III en Xbox 360, Onyx genera un archivo llamado **`gh3live`**
(`Onyx/CommandLine.hs`, `Onyx/Build/GuitarHero3.hs`). Es un **paquete STFS «LIVE» de Xbox 360** con:

| Archivo dentro del paquete | Qué es |
|---|---|
| `<id>.fsb.xen` / `<id>.dat.xen` | audio codificado en **XMA**, dentro de un FSB cifrado con la clave de GH3 |
| `<id>_song.pak.xen` | la chart traducida a **QB** (formato de scripts de Neversoft) dentro de un PAK |
| `dlNN.pak.xen`, `dlNN_text*.pak.xen` | registro de la canción en la lista de DLC, en 5 idiomas |
| cabecera STFS | Title ID **415607F7** (Guitar Hero III), tipo de contenido 00000002, paquete LIVE |

La app ejecuta este paso **automáticamente** con el motor de Onyx (línea de comandos), así no tienes que
abrir ningún otro programa:

```
onyx import "<Artista - Título>" --to proyecto          # lee notes.mid/notes.chart + song.ini + audio
(la app añade a song.yml:  targets: { gh3: { game: gh3 } })
onyx build proyecto/song.yml --target gh3 --to "<nombre>_gh3live"
```

Después comprueba la cabecera del paquete (`LIVE`, Title ID 415607F7) y lo coloca en:

```
<Nombre> - Xbox 360 (copiar a la USB)/
└── Content/0000000000000000/415607F7/00000002/<nombre>_gh3live
```

Se copia `Content` a la raíz de una USB en FAT32 (o al disco duro con Aurora/FTP) y la canción aparece en
GH3 entre las descargables, con las 4 dificultades. Requiere consola **RGH/JTAG**, porque los paquetes no
están firmados por Microsoft.

**Motor:** Onyx es software libre (GPL v3) de mtolly. La app **no lo incluye en su código**: la primera vez
descarga `onyx-command-line-<versión>-windows-x64.zip` desde las *releases* oficiales de GitHub, lo
guarda en `%APPDATA%\GH3LiveConverter\onyx\` y lo reutiliza. También puedes indicar tu propio
`onyx.exe` desde Exportar.

**Por qué no se reimplementó:** generar `gh3live` requiere un codificador XMA (Onyx incluye uno nativo),
el cifrado de FSB de Neversoft, el formato QB/PAK, la tabla de DLC en 5 idiomas y el firmado STFS.
Reescribirlo sin poder probarlo en una consola real arriesgaba paquetes que el Xbox ignore en silencio.
Usar el motor probado por la comunidad es lo más fiable.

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
