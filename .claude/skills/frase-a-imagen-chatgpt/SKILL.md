---
name: frase-a-imagen-chatgpt
description: Convierte una frase del proyecto Audio_download_and_transcription en una imagen con ChatGPT (chatgpt.com) usando Claude in Chrome, la descarga, la sube al bucket de medios con sus variantes y guarda la frase y la imagen en Firestore. Úsala cuando el usuario pida hacer la imagen de una frase con ChatGPT o GPT, comparar ChatGPT con Gemini, o quiera una imagen vertical 4:5 o 9:16 para redes, aunque no diga "skill". Si pide Gemini, usa frase-a-imagen-gemini.
---

# Frase → imagen con ChatGPT → bucket → Firestore

Flujo probado el 2026-11-10 con la cuenta Plus del usuario. Es el mismo flujo que `frase-a-imagen-gemini`, cambiando solo el generador. La subida usa el mismo script: `.claude/skills/frase-a-imagen-gemini/scripts/subir_imagen.py`.

## Por qué ChatGPT

Sin pedir proporción, ChatGPT entrega un **PNG vertical de 1122 x 1402 (4:5 exacto)**. De ahí salen sin cortar el texto la variante `4x5` (Facebook, Threads, LinkedIn) y la `3x4` (Instagram). Gemini entrega horizontal por defecto. El detalle está en `docs/resoluciones-redes-sociales.md`.

El diagrama de todo el flujo está en `docs/flujo.md`. **Si cambias esta skill, el script o los documentos de forma que cambie el flujo, actualiza también ese diagrama en el mismo cambio.**

## Requisitos

1. **Claude in Chrome instalado y conectado** (`mcp__claude-in-chrome__*`). El control de pantalla no sirve: con navegadores solo permite ver, no hacer clic.
2. **Sesión de ChatGPT iniciada en Chrome.** Al abrir `https://chatgpt.com/` debe verse "¿En qué puedo ayudarte, <nombre>?" y la cuenta abajo a la izquierda. Si aparece la página de inicio de sesión, pide al usuario que inicie sesión. Tú no escribes contraseñas. La generación de imágenes consume el límite del plan del usuario.
3. **Descargas de Chrome sin diálogo.** En `chrome://settings/downloads`, la opción "Preguntar dónde guardar cada archivo antes de descargarlo" debe estar **desactivada**. Si está activa, sale una ventana de Windows que Claude no puede presionar.
4. **gcloud con sesión iniciada**, **Python con Pillow** y el **`.env`** del repo (`GOOGLE_CLOUD_PROJECT_ID`, `GCS_BUCKET`, `GCS_PREFIJO_IMAGENES`, colecciones de Firestore). Lee el bucket del `.env`, no lo escribas a mano.

## Si ChatGPT ya no deja generar imágenes, usa Gemini

Señales: ChatGPT avisa que llegaste al límite de imágenes del plan (por ejemplo "límite", "limit", "vuelve a intentarlo más tarde"), responde solo con texto sin imagen, o se queda en "Thinking" más de 2 minutos. En ese caso:

1. No reintentes en bucle: un solo reintento como máximo.
2. Cambia a Gemini: lee `.claude/skills/frase-a-imagen-gemini/SKILL.md` y continúa desde su paso "Generar en Gemini", con la misma frase y el mismo prompt. Si necesitas formato vertical, elige 3:4 o 9:16 en "Aspect ratio" antes de enviar, porque Gemini entrega horizontal por defecto. En `config.json`, pon el `generador` de Gemini.
3. Avísale al usuario en tu respuesta que se usó Gemini porque ChatGPT llegó a su límite.
4. Si los dos servicios están agotados, detente y díselo al usuario. No uses otros generadores sin preguntar.

## Pasos

### 1. Elegir la frase

Igual que en `frase-a-imagen-gemini`: busca en `FRASES_DIR` un bloque con `convertida_a_imagen: no` que no se haya usado y anota el texto, el autor, la obra, el presentador, el episodio, el minuto y el enlace.

### 2. Generar en ChatGPT

1. `tabs_context_mcp` y luego abre `https://chatgpt.com/`. Cada imagen va en un **chat nuevo** (botón "Chat nuevo" o la URL raíz), para que no arrastre el contexto. No borres el historial ni la memoria de ChatGPT sin que el usuario lo pida explícitamente.
2. Haz clic en "Preguntar a ChatGPT", escribe el prompt y presiona Enter:

   > Crea una imagen que represente la frase: "<frase>"

   No incluyas el autor en el prompt (regla del usuario, 2026-11-16: con el autor los generadores repiten escenas parecidas, como la cima de una montaña). El autor solo va en Firestore.

   Con este prompt ChatGPT pone la frase como texto destacado sobre una ilustración.

   Para otra proporción desde el inicio, escríbela en el prompt ("Crea una imagen vertical en formato 9:16 que represente…"). Según la ayuda oficial de OpenAI, ChatGPT acepta cualquier proporción escrita así. En la web del usuario no hay selector antes de generar, solo Redimensionar después.
3. La generación tarda **~40 segundos** (primero muestra "Thinking"). Espera en tramos de 10 s y toma una captura hasta que aparezca la imagen. Revisa que el texto no tenga faltas.

### 3. Redimensionar (opcional)

Haz clic en la imagen para abrir el visor. La barra inferior tiene **Editar, Comentar, Quitar fondo, Borrar y Redimensionar**. Redimensionar ofrece Cuadrado 1:1, Retrato 3:4, Historia 9:16, Horizontal 4:3 y Panorámica 16:9.

- No recorta: crea **otra imagen** en la conversación, con el texto reacomodado. Úsalo cuando necesites `9x16` (historias, TikTok, Shorts), porque recortar la 4:5 a 9:16 corta la frase.
- Cada versión es una imagen distinta: se descarga y se sube por separado, con su propio `imagen_id` y `generador.aspecto` (por ejemplo `9:16 (Redimensionar)`).

### 4. Descargar y esperar

1. Con el visor abierto, `find` "Descargar" y haz clic. En la conversación no hay botón de descarga directo; primero hay que abrir la imagen.
2. El archivo llega a `%USERPROFILE%\Downloads` con el título de la imagen (por ejemplo `Superar hoy, conquistar mañana.png`). Espera a que exista sin `.tmp` ni `.crdownload`:

   ```powershell
   $fin=(Get-Date).AddSeconds(90); do { Start-Sleep 3; $n = Get-ChildItem "$env:USERPROFILE\Downloads" | Where-Object { $_.LastWriteTime -gt (Get-Date).AddMinutes(-2) } } until (($n | Where-Object { $_.Extension -notin '.tmp','.crdownload' }) -or (Get-Date) -gt $fin); $n | Select-Object FullName, Length
   ```

3. Copia el archivo a una carpeta de trabajo con un nombre sin espacios ni acentos y comprueba con Pillow el formato y el tamaño.
4. Cierra el visor con Escape.

### 5. Subir al bucket y guardar en Firestore

Escribe un `config.json` como `.claude/skills/frase-a-imagen-gemini/assets/config_ejemplo.json`, con `generador.modelo` = `"ChatGPT (cuenta Plus), generación de imágenes integrada"`, el prompt exacto y `aspecto` (`"predeterminado"` o el que elegiste al redimensionar). Pon `"prueba": true` si es una prueba. Desde la raíz del repo:

```bash
python -I .claude/skills/frase-a-imagen-gemini/scripts/subir_imagen.py <copia_de_trabajo> <config.json> --env .env --borrar-tambien "<archivo en Descargas>"
```

Con la imagen 4:5 por defecto, el script genera solo `4x5_1080x1350.jpg` y `3x4_1080x1440.jpg`, porque recortan como máximo un 10 %, y sube la original como `maestra.png`. Escribe `frases/{frase_id}` e `imagenes/{imagen_id}` según `docs/diccionario-datos-firestore.md` y verifica que el documento exista y que cada archivo esté en el bucket con el mismo tamaño.

**Solo si la verificación sale bien, borra las imágenes locales**: la copia de trabajo, las variantes y la descarga original de `--borrar-tambien`. Si algo falla, no borra nada. Con `--conservar-local` se conservan. Como las variantes locales se borran, revisa que el texto no se haya cortado en el `3x4` antes de subir: ejecuta primero con `--conservar-local` si tienes dudas, o mira la variante en el bucket.

### 6. Cerrar las pestañas del navegador

Al terminar, también si el flujo falló a medias, cierra con `tabs_close_mcp` cada pestaña que abriste en Chrome. Al cerrar la última, Chrome elimina el grupo de pestañas de la sesión. Confirma con `tabs_context_mcp` que el grupo ya no existe. No cierres pestañas que el usuario ya tenía abiertas. Toma las capturas que vayas a enviar antes de cerrar.

### 7. Contarle al usuario

Adjunta la variante `3x4` o una captura y resume en pocas líneas: la frase, el prompt, qué dibujó ChatGPT (y si el texto tiene faltas), el enlace `https://storage.cloud.google.com/<bucket>/imagenes/<imagen_id>/maestra.png` (solo se abre con su sesión de Google, porque el bucket es privado) y los IDs de Firestore.

## Problemas conocidos

| Síntoma | Causa | Qué hacer |
|---|---|---|
| `find` no encuentra "Descargar" | El visor no está abierto | Haz clic en la imagen ("Imagen generada 1") y vuelve a buscar |
| Se queda en "Thinking" más de 2 minutos | Cola o límite del plan | Espera o avisa al usuario; no reenvíes el prompt varias veces |
| Solo aparece un `.tmp` en Descargas | Chrome pregunta dónde guardar | El usuario le da Guardar y desactiva la opción |
| Error de autenticación de gcloud | La sesión expiró | El usuario ejecuta `gcloud auth login` |
