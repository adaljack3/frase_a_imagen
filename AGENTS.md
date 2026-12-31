# AGENTS.md

Instrucciones para agentes que trabajen en este repo, en especial **Codex**. Claude Code carga las skills de `.claude/skills/` de forma automática; Codex no, así que debe leerlas a mano antes de empezar.

## Qué hace el proyecto

Toma una frase del proyecto hermano `Audio_download_and_transcription`, genera una imagen que la represente (con Gemini o ChatGPT desde el navegador), sube la imagen y sus variantes por red social a un bucket de Cloud Storage y guarda la frase y la imagen en Firestore.

## Lee antes de trabajar

Según la tarea, lee estos archivos completos y sigue sus pasos como si fueran instrucciones tuyas:

| Tarea | Archivo |
|---|---|
| Imagen con **Gemini** (gemini.google.com/images) | `.claude/skills/frase-a-imagen-gemini/SKILL.md` |
| Imagen con **ChatGPT** (chatgpt.com) | `.claude/skills/frase-a-imagen-chatgpt/SKILL.md` |
| Qué proporción pedir según la red y qué ofrece cada generador | `docs/resoluciones-redes-sociales.md` |
| Bucket, nombres de archivo y variantes | `docs/almacenamiento-imagenes.md` |
| Campos de Firestore (`frases`, `imagenes`, `publicaciones`, `config`) | `docs/diccionario-datos-firestore.md` |
| Diagrama del flujo completo (frase → generador → bucket → Firestore → limpieza) | `docs/flujo.md` |
| Desplegar el explorador en Cloud Run con acceso solo por IAP | `docs/despliegue-cloud-run.md` |

Si el usuario no dice qué generador usar, pregúntale o usa ChatGPT: entrega 4:5 vertical por defecto, que sirve directo para Facebook, Threads, LinkedIn e Instagram.

**Lotes de varias imágenes:** alterna de plataforma en cada imagen nueva (una en ChatGPT, la siguiente en Gemini) y abre un chat nuevo para cada una, porque en el mismo chat las imágenes salen muy parecidas. Solo reutiliza el mismo chat y la misma plataforma para redimensionar una imagen ya generada. No pongas el autor en el prompt; el autor solo va en Firestore.

**Si un generador ya no deja crear imágenes** (aviso de límite, respuesta sin imagen o más de 2 minutos generando), cambia al otro: de Gemini a ChatGPT o de ChatGPT a Gemini. Usa la misma frase y el mismo prompt, ajusta el `generador` en `config.json` y avísale al usuario del cambio. Haz un solo reintento antes de cambiar. Si los dos están agotados, detente y avisa.

**Al terminar, cierra las pestañas y grupos de pestañas que abriste en el navegador**, también si el flujo falló a medias. No cierres las que el usuario ya tenía abiertas.

## Cómo adaptar las skills a Codex

Las skills están escritas para Claude Code. Las equivalencias son:

- **Claude in Chrome** (`mcp__claude-in-chrome__*`): Claude Code lo usa para abrir una pestaña nueva con Gemini o ChatGPT con la sesión del usuario, escribir el prompt y descargar la imagen. **En Codex, la pestaña nueva se abre con el plugin de ChatGPT** en el Chrome donde el usuario ya inició sesión, y con él se hacen los mismos pasos (y se cierran las pestañas al final). Si no tienes ninguna, pide al usuario que genere y descargue la imagen siguiendo el paso "Generar" de la skill, y continúa desde "Subir al bucket" con el archivo que te dé. No escribas contraseñas ni inicies sesión por el usuario.
- **Requisitos de la skill:** valen igual. Hacen falta la sesión de Google o de ChatGPT en Chrome, las descargas de Chrome sin la opción "Preguntar dónde guardar", `gcloud` con sesión iniciada, Python con Pillow y el `.env`.
- **Subida y registro:** usa el script compartido, que no depende de Claude:

  ```bash
  python -I .claude/skills/frase-a-imagen-gemini/scripts/subir_imagen.py <imagen> <config.json> --env .env
  ```

  El formato de `config.json` está en `.claude/skills/frase-a-imagen-gemini/assets/config_ejemplo.json`. Agrega `--borrar-tambien "<archivo en Descargas>"`: cuando la subida se verifica (documento en Firestore y cada archivo en el bucket con el mismo tamaño), el script borra las imágenes locales (la copia, las variantes y la descarga). Si la verificación falla, no borra nada. `--conservar-local` evita el borrado.

## Reglas del proyecto

- **No escribas a mano** el nombre del bucket, el proyecto de GCP ni las colecciones. Léelos del `.env`: `GCS_BUCKET`, `GOOGLE_CLOUD_PROJECT_ID`, `FIRESTORE_*`. El bucket ya cambió una vez. `.env` no se sube a Git; `.env.example` es la plantilla.
- **Credenciales:** la autenticación es la de `gcloud` del usuario. No crees llaves de cuenta de servicio.
- **Costos:** el proyecto se mantiene en capa gratuita. No habilites servicios de pago (Cloud Run, PITR de Firestore, etc.) sin preguntar.
- **Antes de escribir en Firestore**, relee `docs/diccionario-datos-firestore.md`, porque el esquema puede haber cambiado. Marca las pruebas con `"prueba": true`.
- **Acciones que no se deshacen:** pide confirmación antes de borrar el historial o la memoria de Gemini o ChatGPT, objetos del bucket o documentos de Firestore. "Limpiar la memoria" entre imágenes significa abrir un **chat nuevo**, no borrar nada.
- **Revisa el texto** de cada imagen generada; los generadores a veces escriben mal alguna palabra. No marques `convertida_a_imagen` en los archivos de frases salvo que el usuario lo pida.
- **Git:** el proyecto tiene solo dos desarrolladores, así que no se usan pull requests: los cambios se suben como commits directos a `main` (ver `CLAUDE.md`). No crees PR salvo que el usuario lo pida. Varios agentes pueden compartir esta carpeta: no cambies de rama ni descartes cambios ajenos sin confirmar.
- **Diagrama del flujo:** si cambias cualquier paso del flujo (generador, cambio por límite, prompt, proporciones, variantes, bucket, colecciones o campos de Firestore, verificación, borrado local o cierre de pestañas), actualiza `docs/flujo.md` en el mismo commit o PR, incluida su línea "Última revisión". Un cambio en una skill, en `subir_imagen.py` o en `docs/` que altere el flujo no está terminado hasta que el diagrama lo refleje.
- **Idioma:** documentación, mensajes de commit y respuestas al usuario, en español.
