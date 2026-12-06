# Créditos y licencia

**GH3Live Audio Converter AI** se distribuye bajo la **GNU General Public License v3** (archivo `LICENSE`).

El generador de paquetes de Xbox 360 (`gh3live/core/gh3xbox.py` y su versión web en `web/core.js`) es un
port a Python/JavaScript de partes de **Onyx Music Game Toolkit** de Michael Tolly (mtolly),
software libre GPL v3: https://github.com/mtolly/onyx

Partes portadas: formato QB y claves CRC de Neversoft, archivos PAK, cifrado de audio de GH3, contenedor FSB3,
conversión de chart a `.mid.qb` de GH3, listas de DLC (`dl*_text.pak.xen`), `gh3_custom_cache` y el formato
de paquete STFS de Xbox 360. Onyx a su vez da crédito a Queen Bee (Nanook), Honeycomb/GH Toolkit (AddyMills),
SanicStudios, py360 y la comunidad de ScoreHero / Customs Creators.

`gh3live/resources/gh3-mystery-script.qb` (script de DLC de GH3) proviene de los recursos de Onyx.

Por la GPL, cualquier versión que distribuyas de este programa debe incluir su código fuente bajo la misma licencia.

## lamejs (versión web)

Codificador MP3 en JavaScript (LGPL-3), de zhuker/lamejs. La página lo carga desde jsDelivr y no lo incluye en el repositorio.
