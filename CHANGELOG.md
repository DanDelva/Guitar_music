# Cambios

## 2.0.0 (6 de diciembre de 2026)

**Xbox 360 sin programas externos.** El convertidor crea por su cuenta los archivos que lee Guitar Hero III
en el Xbox 360, sin Onyx ni otras herramientas.

* **Paquete `…_gh3live`**: paquete LIVE de Xbox 360 con el audio en MP3 (FSB cifrado), la chart en el
  formato interno de GH3 con Fácil, Medio, Difícil y Experto, y la entrada de la lista de descargables.
* **`gh3_custom_cache`**: la lista de canciones personalizadas, para que el juego muestre todas.
* **Guardado directo**: al exportar, la app pregunta dónde guardar y deja ahí solo el `…_gh3live` y el
  `gh3_custom_cache`, sin subcarpetas. Puedes elegir directamente
  `USB:\Content\0000000000000000\415607F7\00000002\`.
* **Botón «Crear gh3_custom_cache con archivos que elija…»**: arma el cache con los paquetes que quieras.
* **Versión web**: «Descargar para Xbox 360 (GH3Live)» genera el mismo paquete en el navegador, con salida
  idéntica byte a byte a la de escritorio. «Añadir mis canciones GH3…» mete tus canciones anteriores en el
  cache.
* **Sincronía**: se recorta el retraso del codificador MP3, así que el audio y las notas quedan a unos 3 ms.
* **Arrastrar y soltar**: corregido; avisa si Windows lo bloquea por abrir la app como administrador.
* **Línea de comandos**: nuevas opciones `--xbox`, `--biblioteca` y `--cache`.
* **Licencia**: pasa a GPL-3, por el código adaptado de Onyx (ver `CREDITOS.md`).

Requisito para el Xbox 360: consola con RGH/JTAG (los paquetes personalizados no están firmados).

## 1.0.0

Primera versión: análisis de audio, chart con 4 dificultades, editor y exportación a Clone Hero, YARG y
GH3 PC (`notes.chart`, `notes.mid`, `song.ini`).
