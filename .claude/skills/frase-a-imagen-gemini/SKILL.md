---
name: frase-a-imagen-gemini
description: Convierte una frase del proyecto Audio_download_and_transcription en una imagen con Gemini (gemini.google.com/images) usando Claude in Chrome, la descarga, la sube al bucket de medios con sus variantes y guarda la frase y la imagen en Firestore. Úsala siempre que el usuario pida generar, crear o hacer una imagen de una frase, pasar frases a imágenes, "repetir el experimento" con Gemini, subir una imagen de frase al bucket o registrarla en Firestore, aunque no mencione el bucket ni Firestore por nombre. Si el usuario pide ChatGPT, usa frase-a-imagen-chatgpt.
---

# Frase → imagen con Gemini → bucket → Firestore

Flujo probado el 2026-11-10. Gemini genera la imagen en la cuenta de Google del usuario (sin API ni costo), y lo demás lo hace `scripts/subir_imagen.py`.

El diagrama de todo el flujo está en `docs/flujo.md`. **Si cambias esta skill, el script o los documentos de forma que cambie el flujo, actualiza también ese diagrama en el mismo cambio.**

## Requisitos (revisa antes de empezar)

1. **Claude in Chrome instalado y conectado.** Las herramientas `mcp__claude-in-chrome__*` deben responder. Si no están, pídele al usuario que abra Chrome con la extensión. El control de pantalla (computer-use) no sirve aquí: con navegadores solo da permiso de lectura y no puede hacer clic.
2. **Sesión de Google iniciada en Chrome** con acceso a Gemini. Al abrir `https://gemini.google.com/images` debe verse "Create images" y el avatar abajo a la izquierda. Si aparece una página de inicio de sesión, pide al usuario que inicie sesión. Tú no escribes contraseñas.
3. **Descargas de Chrome sin diálogo.** En `chrome://settings/downloads` debe estar **desactivada** la opción "Preguntar dónde guardar cada archivo antes de descargarlo". Si está activa, Chrome abre una ventana de Windows para guardar que Claude no puede presionar, y el archivo se queda como `.tmp`. Las descargas van a `%USERPROFILE%\Downloads`.
4. **gcloud con sesión iniciada** en la cuenta del proyecto (`gcloud auth login`). El script usa `gcloud storage cp` y `gcloud auth print-access-token`.
5. **Python con Pillow** (`pip install pillow`). No hace falta el cliente de Google, porque Firestore se usa por REST.
6. **`.env` en la raíz del repo** con `GOOGLE_CLOUD_PROJECT_ID`, `GCS_BUCKET`, `GCS_PREFIJO_IMAGENES`, `FIRESTORE_DATABASE`, `FIRESTORE_COLECCION_FRASES` y `FIRESTORE_COLECCION_IMAGENES`. No escribas el nombre del bucket a mano: léelo de ahí, porque ya cambió una vez.

El esquema de Firestore está en `docs/diccionario-datos-firestore.md` y los tamaños por red en `docs/resoluciones-redes-sociales.md`. Si el diccionario cambió, relee el diccionario y ajusta el script antes de escribir.

## Si Gemini ya no deja generar imágenes, usa ChatGPT

Señales: Gemini muestra un aviso de límite o cuota (por ejemplo "limit", "límite", "try again later"), responde solo con texto sin imagen, o se queda generando más de 2 minutos. En ese caso:

1. No reintentes en bucle: un solo reintento como máximo.
2. Cambia a ChatGPT: lee `.claude/skills/frase-a-imagen-chatgpt/SKILL.md` y continúa desde su paso "Generar en ChatGPT", con la misma frase y el mismo prompt. En `config.json`, pon el `generador` de ChatGPT.
3. Avísale al usuario en tu respuesta que se usó ChatGPT porque Gemini llegó a su límite.
4. Si los dos servicios están agotados, detente y díselo al usuario. No uses otros generadores sin preguntar.

## Pasos

### 1. Elegir la frase

Las frases están en `FRASES_DIR` (del `.env`), en archivos `frases_<obra>_<autor>.md`. Cada frase es un bloque así:

```
> "Texto de la frase."
> — Autor (leído por Presentador), Obra, ep. N, mm:ss · [enlace](https://www.youtube.com/watch?v=ID&t=NNNs)
...
- id: pNN-mmss
- convertida_a_imagen: no
```

Elige una con `convertida_a_imagen: no` que no se haya usado en esta sesión, salvo que el usuario indique otra. Anota el texto, el autor, la obra, el presentador, el episodio, el minuto y el enlace: van a Firestore.

### 2. Generar en Gemini

1. `tabs_context_mcp` y luego abre una pestaña nueva (o reutiliza la tuya) con `https://gemini.google.com/images`. Cada imagen va en un **chat nuevo**, así Gemini no arrastra el contexto de la anterior. Eso es lo que el usuario llama "limpiar la memoria". No borres el historial ni la memoria guardada de la cuenta sin que lo pida explícitamente, porque no se puede deshacer.
2. Haz clic en "Describe your image", escribe el prompt y presiona Enter. El prompt que mejor resultado dio:

   > Crea una imagen que represente la frase: "<frase>"

   No incluyas el autor en el prompt (regla del usuario, 2026-11-16: con el autor los generadores repiten escenas parecidas, como la cima de una montaña). El autor solo va en Firestore.

   Con este prompt Gemini decide el estilo y suele poner la frase como texto. A veces la parafrasea; si pasa, regenera en un chat nuevo agregando "Escribe la frase exactamente así, sin cambiar ninguna palabra." Si el usuario quiere el texto sí o sí, usa:

   > Crea una imagen inspiradora que muestre escrita, de forma clara y legible, la frase: "<frase>". El texto debe estar en español y sin errores de ortografía.

3. Espera unos 20 segundos (el título de la pestaña cambia al terminar), baja la página y toma una captura para revisar el texto. Gemini a veces escribe mal palabras sueltas (por ejemplo "ÉRCASO"). Si hay un error, díselo al usuario y pregúntale si quiere regenerar la imagen.
4. Proporción: por defecto sale horizontal (2752 x 1536). El menú "Aspect ratio" solo tiene 1:1, 9:16, 3:4, 4:3 y 16:9, no 4:5. Si la imagen es para el feed o las historias, elige 9:16 o 3:4 antes de enviar el prompt.

### 3. Descargar y esperar

1. `find` con "Download full size image" y haz clic en esa referencia.
2. Espera a que aparezca en Descargas un archivo nuevo **que no sea** `.tmp` ni `.crdownload` (Gemini lo nombra `Gemini_Generated_Image_*.jfif` o `.png`). En PowerShell:

   ```powershell
   $fin=(Get-Date).AddSeconds(90); do { Start-Sleep 3; $n = Get-ChildItem "$env:USERPROFILE\Downloads" | Where-Object { $_.LastWriteTime -gt (Get-Date).AddMinutes(-3) } } until (($n | Where-Object { $_.Extension -notin '.tmp','.crdownload' }) -or (Get-Date) -gt $fin); $n | Select-Object FullName, Length
   ```

   Si después de 90 segundos solo hay un `.tmp`, casi seguro Chrome está mostrando la ventana de Guardar (requisito 3). Pide al usuario que le dé Guardar y que desactive la opción.
3. Copia el archivo a una carpeta de trabajo propia (en el scratchpad) y comprueba con Pillow que se abre.

### 4. Subir al bucket y guardar en Firestore

Escribe un `config.json` como `assets/config_ejemplo.json`, con la frase, la fuente y el `generador` (el modelo "Gemini app, Nano Banana (modo Pro)", el prompt exacto y el aspecto elegido). Pon `"prueba": true` si es una prueba, para poder encontrarla y borrarla después. Luego, desde la raíz del repo:

```bash
python -I .claude/skills/frase-a-imagen-gemini/scripts/subir_imagen.py <copia_de_trabajo> <config.json> --env .env --borrar-tambien "<archivo en Descargas>"
```

El script:
- calcula `frase_id` (12 hex del SHA-256 del texto normalizado) y un `imagen_id` ULID;
- sube la original como `imagenes/{imagen_id}/maestra.<ext>` y las variantes que se pueden sacar recortando como máximo un 10 % (por ejemplo, de una 16:9 sale solo `16x9_1280x720.jpg`). Con `--variantes 9x16,3x4,4x5,1x1` puedes forzar otras, pero un recorte grande puede cortar el texto de la frase, así que revisa el resultado;
- pone en cada archivo los metadatos `frase_id`, `imagen_id` y `formato`;
- escribe `frases/{frase_id}` sin cambiar `creada` si la frase ya existía, e `imagenes/{imagen_id}` con `bucket`, `ruta_bucket`, `generador`, `maestra`, `variantes`, `estado: generada`, `redes_pendientes`, `redes_publicadas` y `fechas_publicacion: {}`;
- verifica que el documento exista y que cada archivo esté en el bucket con el mismo tamaño;
- **solo si la verificación sale bien, borra las imágenes locales**: la copia de trabajo, la carpeta de variantes y la descarga original de `--borrar-tambien`. Así no se acumulan imágenes en Descargas. Si algo falla, no borra nada, y la imagen sigue en tu equipo para reintentar. Con `--conservar-local` no borra nada (por ejemplo, si el usuario quiere quedarse con una copia).

Antes de enviarle una captura al usuario, tómala del navegador; el archivo local ya no existirá.

No crea documentos en `publicaciones` porque eso se hace al programar la publicación.

### 5. Cerrar las pestañas del navegador

Al terminar, también si el flujo falló a medias, cierra con `tabs_close_mcp` cada pestaña que abriste en Chrome. Al cerrar la última, Chrome elimina el grupo de pestañas de la sesión. Confirma con `tabs_context_mcp` que el grupo ya no existe. No cierres pestañas que el usuario ya tenía abiertas. Toma las capturas que vayas a enviar antes de cerrar.

### 6. Contarle al usuario

Adjunta la captura de la imagen y explica en pocas líneas: la frase, el prompt, qué dibujó Gemini (y si el texto tiene faltas), la carpeta del bucket, los IDs de Firestore y cualquier cosa que no se haya podido hacer. No cambies `convertida_a_imagen` en el archivo de frases salvo que el usuario lo pida.

## Completar variantes de imágenes aprobadas

Cuando una frase aprobada no tiene algún formato (por ejemplo `1x1`) y recortar cortaría el texto, desde la raíz del repo:

```bash
python -I .claude/skills/frase-a-imagen-gemini/scripts/completar_variantes.py --formatos 1x1 --simular
python -I .claude/skills/frase-a-imagen-gemini/scripts/completar_variantes.py --formatos 1x1
```

Por cada frase con imágenes `aprobada` sin ese formato, toma la aprobada de proporción más cercana (evita las de prueba), pone la imagen completa sobre un fondo desenfocado de ella misma, sube `{formato}_{ancho}x{alto}.jpg` a su carpeta y escribe `variantes.{formato}` con `ajuste: fondo_desenfocado`. Verifica el tamaño en el bucket.

## Problemas conocidos

| Síntoma | Causa | Qué hacer |
|---|---|---|
| Solo aparece un `.tmp` en Descargas | Chrome muestra la ventana de Guardar | El usuario le da Guardar y desactiva "Preguntar dónde guardar". El `.tmp` suele ya estar completo: si Pillow lo abre, puedes usarlo |
| `gcloud ... falló` con un error de autenticación | La sesión de gcloud expiró | El usuario ejecuta `gcloud auth login` |
| Error 404 del bucket | Cambió el bucket | Revisa `GCS_BUCKET` en `.env` |
| Texto mal escrito en la imagen | Límite de Gemini | Regenera la imagen o usa el prompt de "texto claro y legible" |
