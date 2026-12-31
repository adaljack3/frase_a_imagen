# Diccionario de datos: Firestore

Esquema de la base de metadatos de imágenes. El porqué del diseño está en [almacenamiento-imagenes.md](almacenamiento-imagenes.md).

| Dato | Valor |
|---|---|
| Proyecto | `publicaredes-youtube-0dr9` |
| Base | `(default)`, modo Nativo, `us-central1` |
| Bucket de imágenes | `gs://publicaredes-media` |

## Estructura

```
frases/{frase_id}
imagenes/{imagen_id}
imagenes/{imagen_id}/publicaciones/{red}
config/formatos_por_red
```

- Una **frase** puede tener varias **imágenes** (intentos o estilos distintos).
- Una **imagen** tiene varias **variantes** (una por formato) guardadas en el bucket.
- Cada imagen tiene una **publicación** por red, con su estado. Así se sabe en qué redes ya se publicó, cuándo, y en cuáles falta.

Convenciones:

- Nombres de campos en español, minúsculas y con `_`.
- Fechas en tipo `timestamp` de Firestore (UTC). En los ejemplos se muestran en ISO 8601.
- Campos marcados como **Sí** en "Obligatorio" deben existir siempre; el resto puede faltar o ser `null`.

## Colección `frases`

ID del documento: `frase_id`.

| Campo | Tipo | Obligatorio | Descripción | Ejemplo |
|---|---|---|---|---|
| `frase_id` | string | Sí | Primeros 12 caracteres hex del SHA-256 del texto normalizado (minúsculas, sin acentos ni signos, espacios simples). La misma frase siempre da el mismo ID. | `a1b2c3d4e5f6` |
| `texto` | string | Sí | Frase tal como se publica. | `El éxito es...` |
| `tipo` | string | Sí | `literal` (cita textual) o `parafrasis`. | `literal` |
| `autor` | string | Sí | Autor de la idea (en una lectura de libro, el autor del libro). | `Zig Ziglar` |
| `obra` | string | No | Libro, serie o programa de origen. | `Nos veremos en la cumbre` |
| `presentador` | string | No | Quien la dice en el video, si no es el autor. | `Chris Olave` |
| `fuente` | map | Sí | Origen de la frase (ver abajo). | |
| `fuente.archivo` | string | Sí | Ruta del archivo `.md` relativa al proyecto Audio_download_and_transcription. | `transcriptions/youtube/.../frases_....md` |
| `fuente.parte` | integer | No | Número de parte o episodio. | `3` |
| `fuente.minuto` | string | No | Minuto en el video, `mm:ss` o `hh:mm:ss`. | `12:34` |
| `fuente.url` | string | No | Enlace al video en ese minuto. | `https://www.youtube.com/watch?v=ID&t=754s` |
| `destacada` | boolean | No | `true` si el presentador la marcó como importante. | `true` |
| `etiquetas` | array<string> | No | Temas para buscar o agrupar. | `["exito", "actitud"]` |
| `creada` | timestamp | Sí | Cuándo se importó. | `2026-11-10T07:30:00Z` |
| `actualizada` | timestamp | Sí | Última modificación. | `2026-11-10T07:30:00Z` |

## Colección `imagenes`

ID del documento: `imagen_id`.

| Campo | Tipo | Obligatorio | Descripción | Ejemplo |
|---|---|---|---|---|
| `imagen_id` | string | Sí | ULID (único y ordenable por fecha). También es la carpeta en el bucket. | `01JCXK8Z5Q3T7V9M2N4P6R8S0A` |
| `frase_id` | string | Sí | Frase que representa (referencia a `frases`). | `a1b2c3d4e5f6` |
| `bucket` | string | Sí | Bucket donde está la imagen. | `publicaredes-media` |
| `ruta_bucket` | string | Sí | Carpeta completa de la imagen en el bucket; ahí están la maestra y todas las variantes. | `gs://publicaredes-media/imagenes/01JCXK8Z5Q3T7V9M2N4P6R8S0A/` |
| `estado` | string | Sí | `generada`, `aprobada` o `descartada`. Solo las `aprobada` se publican. El explorador aprueba o regresa a la vez todas las imágenes con el mismo `frase_id`. | `aprobada` |
| `generador` | map | Sí | Cómo se generó. | |
| `generador.modelo` | string | Sí | Modelo usado. | `gemini-...` |
| `generador.prompt` | string | Sí | Instrucción enviada al modelo. | `Fondo minimalista...` |
| `generador.aspecto` | string | No | Proporción pedida al modelo. | `9:16` |
| `generador.semilla` | integer | No | Semilla, si el modelo la admite. | `1234` |
| `maestra` | map | Sí | Imagen original de la que salen las variantes. Campos iguales a una variante. | |
| `variantes` | map<string, map> | Sí | Una entrada por formato (`3x4`, `4x5`, `1x1`, `9x16`, `16x9`). | |
| `variantes.{formato}.uri` | string | Sí | Ruta en el bucket. | `gs://.../imagenes/01JC.../4x5_1080x1350.jpg` |
| `variantes.{formato}.ancho` | integer | Sí | Ancho en px. | `1080` |
| `variantes.{formato}.alto` | integer | Sí | Alto en px. | `1350` |
| `variantes.{formato}.bytes` | integer | No | Tamaño del archivo. | `312000` |
| `variantes.{formato}.mime` | string | No | Tipo de archivo. | `image/jpeg` |
| `variantes.{formato}.ajuste` | string | No | Cómo se sacó de la maestra. Si falta, es `recorte` (recorte centrado de `subir_imagen.py`). `fondo_desenfocado`: imagen completa sobre un fondo desenfocado de sí misma, sin perder texto (`completar_variantes.py`). | `fondo_desenfocado` |
| `redes_pendientes` | array<string> | Sí | Redes donde aún falta publicar. Se quita la red al publicar. | `["tiktok", "youtube"]` |
| `redes_publicadas` | array<string> | Sí | Redes donde ya se publicó. | `["instagram"]` |
| `fechas_publicacion` | map<string, map> | Sí | Resumen por red de cuándo se programó y cuándo se publicó. Vacío `{}` al crear la imagen. | ver abajo |
| `fechas_publicacion.{red}.programada_para` | timestamp | No | Fecha y hora planeada en esa red. | `2026-11-12T15:00:00Z` |
| `fechas_publicacion.{red}.publicada` | timestamp | No | Fecha y hora real en que se publicó. | `2026-11-12T15:00:04Z` |
| `fechas_publicacion.{red}.uri_publicada` | string | No | Ruta en el bucket de la variante que se publicó en esa red. | `gs://.../imagenes/01JC.../3x4_1080x1440.jpg` |
| `fechas_publicacion.{red}.url` | string | No | Enlace a la publicación. | `https://www.instagram.com/p/...` |
| `creada` | timestamp | Sí | Cuándo se generó. | `2026-11-10T07:35:00Z` |
| `actualizada` | timestamp | Sí | Última modificación. | `2026-11-12T15:00:04Z` |

`redes_pendientes`, `redes_publicadas` y `fechas_publicacion` son un resumen de la subcolección `publicaciones`, para ver en un solo documento dónde está la imagen, dónde falta y cuándo se publicó en cada red. Se actualizan en la misma transacción que la publicación.

Ejemplo de `fechas_publicacion`:

```json
{
  "instagram": {
    "programada_para": "2026-11-12T15:00:00Z",
    "publicada": "2026-11-12T15:00:04Z",
    "uri_publicada": "gs://publicaredes-media/imagenes/01JCXK8Z5Q3T7V9M2N4P6R8S0A/3x4_1080x1440.jpg",
    "url": "https://www.instagram.com/p/..."
  },
  "tiktok": { "programada_para": "2026-11-13T01:00:00Z" }
}
```

Las fechas se guardan en UTC (así las maneja Firestore). Para mostrarlas se convierten a hora de Ciudad de México (`America/Mexico_City`, UTC-6): `2026-11-12T15:00:00Z` = 12 nov 2026, 09:00 en CDMX.

## Subcolección `imagenes/{imagen_id}/publicaciones`

ID del documento: nombre de la red. Se crea un documento por cada red a la que va la imagen, con estado `pendiente`.

| Campo | Tipo | Obligatorio | Descripción | Ejemplo |
|---|---|---|---|---|
| `red` | string | Sí | `instagram`, `facebook`, `threads`, `linkedin`, `tiktok` o `youtube`. | `instagram` |
| `formato` | string | Sí | Variante que se usa en esa red (de `config/formatos_por_red`). | `3x4` |
| `uri` | string | Sí | Ruta en el bucket del archivo que se sube a esa red. | `gs://publicaredes-media/imagenes/01JC.../3x4_1080x1440.jpg` |
| `estado` | string | Sí | `pendiente`, `programada`, `publicada`, `fallida` u `omitida`. | `publicada` |
| `texto_publicacion` | string | No | Texto que acompaña la imagen (pie, hashtags). | `#motivacion ...` |
| `programada_para` | timestamp | No | Fecha y hora planeada. | `2026-11-12T15:00:00Z` |
| `publicada` | timestamp | No | Fecha y hora real de publicación. | `2026-11-12T15:00:04Z` |
| `post_id` | string | No | ID que devuelve la red. | `17890000000000000` |
| `url` | string | No | Enlace a la publicación. | `https://www.instagram.com/p/...` |
| `intentos` | integer | No | Número de intentos de publicación. | `1` |
| `error` | string | No | Último error, si `estado` es `fallida`. | `token expirado` |
| `actualizada` | timestamp | Sí | Última modificación. | `2026-11-12T15:00:04Z` |

Ciclo de estados: `pendiente` → `programada` → `publicada`, o `fallida` (se puede reintentar). `omitida` se usa cuando se decide no publicar en esa red.

## Documento `config/formatos_por_red`

Ya creado. Se cambia aquí, sin tocar código, si una red cambia su tamaño recomendado.

| Campo | Tipo | Descripción |
|---|---|---|
| `bucket` | string | Bucket de las imágenes. |
| `formatos` | map | Cada formato con su tamaño: `{ "4x5": { "ancho": 1080, "alto": 1350 }, ... }`. |
| `redes` | map | Cada red con su formato: `{ "instagram": { "principal": "3x4", "alternativos": ["4x5", "9x16"] }, ... }`. |

Valores actuales:

| Red | Principal | Alternativos |
|---|---|---|
| instagram | `3x4` | `4x5`, `9x16` |
| facebook | `4x5` | `1x1`, `9x16` |
| threads | `4x5` | `1x1` |
| linkedin | `4x5` | `1x1` |
| tiktok | `9x16` | `4x5` |
| youtube | `1x1` | `9x16`, `16x9` |

## Índices

| Grupo | Campos | Para qué |
|---|---|---|
| `publicaciones` (grupo de colecciones) | `red` ↑, `estado` ↑, `programada_para` ↑ | Lista lo pendiente o programado de una red, en orden de fecha. |

Las consultas de un solo campo (por ejemplo `imagenes` donde `redes_pendientes` contiene `tiktok`, o `imagenes` por `frase_id`) usan los índices automáticos de Firestore.

## Consultas típicas

- **Qué falta publicar en TikTok:** grupo de colecciones `publicaciones` con `red == "tiktok"` y `estado == "pendiente"`, ordenado por `programada_para`.
- **En qué redes ya se publicó una imagen, cuándo y dónde está en el bucket:** leer `imagenes/{imagen_id}` (campos `ruta_bucket` y `fechas_publicacion`); el detalle completo está en `imagenes/{imagen_id}/publicaciones`.
- **Imágenes de una frase:** `imagenes` con `frase_id == "a1b2c3d4e5f6"`.
- **Si una frase ya existe antes de importarla:** leer `frases/{frase_id}`.
