# Almacenamiento de imágenes y metadatos

Cómo se guardan las imágenes generadas a partir de frases, en qué resoluciones y dónde vive su información.

## Bucket

| Dato | Valor |
|---|---|
| Bucket | `gs://publicaredes-media` |
| Proyecto | `publicaredes-youtube-0dr9` |
| Región | `us-central1` (misma que el resto del proyecto, sin costo de salida entre servicios) |
| Clase | `STANDARD` |
| Acceso | Privado: acceso uniforme a nivel de bucket y prevención de acceso público activada |
| Borrado suave | 7 días (valor por defecto; permite recuperar algo borrado por error) |

Creado con:

```bash
gcloud storage buckets create gs://publicaredes-media --project=publicaredes-youtube-0dr9 --location=us-central1 --default-storage-class=STANDARD --uniform-bucket-level-access --public-access-prevention
```

El bucket guarda todo el contenido a publicar, no solo imágenes: las imágenes van bajo `imagenes/{imagen_id}/` y los videos bajo `videos/{video_id}/`, con la misma lógica de una carpeta por pieza y un archivo por formato. Reemplazó al bucket `publicaredes-youtube-0dr9-frase-imagenes` (borrado el 2026-11-10), cuyo nombre incluía "youtube".

Costo esperado: centavos al mes. Una imagen JPG de 1080 px pesa ~200-500 KB; mil imágenes con sus variantes caben en menos de 2 GB (~0.04 USD/mes en Standard).

## Resoluciones por red

El detalle y las fuentes están en [resoluciones-redes-sociales.md](resoluciones-redes-sociales.md).

Una misma imagen tiene varias versiones. Las variantes se definen por **formato** (relación de aspecto + tamaño), no por red, porque varias redes comparten el mismo formato.

| Formato | Tamaño | Redes que lo usan |
|---|---|---|
| `4x5` | 1080 x 1350 | Facebook (feed), Threads, LinkedIn (vertical), TikTok (modo foto 4:5) |
| `3x4` | 1080 x 1440 | Instagram (feed; la cuadrícula del perfil recorta a 3:4 desde 2025) |
| `1x1` | 1080 x 1080 | YouTube (publicaciones de la comunidad), LinkedIn y Facebook (cuadrado) |
| `9x16` | 1080 x 1920 | TikTok (modo foto), historias de Instagram y Facebook, YouTube Shorts |
| `16x9` | 1280 x 720 | Miniatura de YouTube (opcional, solo si la frase acompaña un video) |

Recomendación por red (formato principal):

| Red | Formato principal | Alternativo |
|---|---|---|
| Instagram | `3x4` | `4x5` (se ve completo en el feed, pero la cuadrícula recorta arriba y abajo) |
| Facebook | `4x5` | `1x1` |
| Threads | `4x5` | `1x1` |
| LinkedIn | `4x5` | `1x1` (LinkedIn recorta lo más alto que 4:5) |
| TikTok | `9x16` | `4x5` |
| YouTube | `1x1` (comunidad) | `9x16` (Short), `16x9` (miniatura) |

Reglas de diseño para que una frase sirva en todos los formatos:

- Mantener el texto dentro de una zona segura centrada de ~1080 x 1080; así sobrevive al recorte 3:4 de la cuadrícula de Instagram y a los recortes de 4:5.
- En `9x16`, dejar libres ~250 px arriba y ~350 px abajo (ahí van los botones e interfaz de TikTok, Reels e Historias).
- Generar primero una imagen **maestra** grande (por ejemplo 2160 x 3840, 9:16, o el tamaño que dé el generador) y derivar las variantes recortando y escalando; no regenerar por red.
- Exportar en JPG calidad ~90 (PNG solo si hay mucho texto fino), en sRGB.

Fuentes: guías 2026 de [Buffer](https://buffer.com/resources/social-media-image-sizes/), [Sked Social](https://skedsocial.com/blog/the-ultimate-up-to-date-social-media-image-sizes-guide), [Metricool](https://metricool.com/social-media-image-sizes/) y [Hopper HQ sobre la cuadrícula vertical de Instagram](https://help.hopperhq.com/en/articles/10907941-instagram-s-vertical-grid). Son blogs de proveedores y no coinciden en todo (sobre todo LinkedIn y YouTube); conviene revisar la ayuda oficial de cada red antes de fijarlo en código.

## Nombres de archivo: ID, no red

Se recomienda nombrar por **ID + formato**, y dejar la relación red → formato en los metadatos.

Motivos:

- Instagram, Facebook, Threads y LinkedIn comparten casi el mismo formato; nombrar por red duplicaría archivos idénticos.
- Si una red cambia su tamaño recomendado (como Instagram en 2025), solo cambia la tabla de metadatos, no los nombres.
- El texto de la frase no va en el nombre: es largo, tiene acentos y puede editarse.

Estructura:

```
gs://publicaredes-media/
  imagenes/{imagen_id}/maestra.png
  imagenes/{imagen_id}/4x5_1080x1350.jpg
  imagenes/{imagen_id}/3x4_1080x1440.jpg
  imagenes/{imagen_id}/1x1_1080x1080.jpg
  imagenes/{imagen_id}/9x16_1080x1920.jpg
```

- `imagen_id`: ULID (por ejemplo `01JCXK8Z5Q3T7V9M2N4P6R8S0A`). Es único, se ordena por fecha de creación y no necesita base de datos para generarse.
- Una frase puede tener varias imágenes (distintos intentos o estilos); cada una tiene su propio `imagen_id`.
- `frase_id`: hash corto del texto normalizado (minúsculas, sin acentos ni signos, espacios simples), por ejemplo los primeros 12 caracteres de SHA-256. Así la misma frase siempre tiene el mismo ID aunque se procese dos veces.
- Cada objeto lleva metadatos propios de GCS mínimos para no depender de la base: `frase_id`, `imagen_id`, `formato`.

## Dónde guardar los metadatos: Firestore

Recomendación: **Firestore** como fuente de verdad. BigQuery solo más adelante, si se quiere analizar publicaciones o métricas.

| | Firestore | BigQuery |
|---|---|---|
| Uso típico | Estado que cambia (publicada / pendiente por red) | Análisis de muchos datos históricos |
| Actualizar un registro | Directo y barato | Requiere DML (`UPDATE`), lento y con cuotas |
| Lectura de un registro por ID | Milisegundos | Consulta completa |
| Costo a este volumen | Gratis (cuota diaria: 50 mil lecturas, 20 mil escrituras, 1 GiB) | Gratis en almacenamiento y consultas pequeñas, pero las inserciones en streaming cobran |
| Esquema | Flexible (documentos anidados) | Fijo (tabla) |

El flujo (generar imagen, marcarla publicada en Instagram, luego en TikTok…) es de muchas actualizaciones pequeñas, que es justo lo que Firestore hace bien y BigQuery hace mal.

Estado (2026-11-10): API de Firestore habilitada y base `(default)` creada en `us-central1`, modo **Nativo**, capa gratuita activa, protección contra borrado activada y sin recuperación a un punto en el tiempo (PITR), que tiene costo. El repo PublicaRedes no usaba Firestore y el proyecto no tenía ninguna base.

Ya creado en la base:

- Documento `config/formatos_por_red` con la tabla red → formato principal y alternativos, el tamaño de cada formato y el nombre del bucket.
- Índice compuesto de grupo de colecciones en `publicaciones` (`red`, `estado`, `programada_para`) para consultar qué falta publicar en cada red.

Autenticación local: credenciales por defecto de la aplicación (`gcloud auth application-default login`), sin llaves de cuenta de servicio. La configuración está en `.env` (excluido de Git); `.env.example` es la plantilla.

### Esquema propuesto

El diccionario de datos completo, con tipos, valores permitidos e índices, está en [diccionario-datos-firestore.md](diccionario-datos-firestore.md).

Colección `frases` (documento = `frase_id`):

```json
{
  "frase_id": "a1b2c3d4e5f6",
  "texto": "Texto editado de la frase.",
  "autor": "Zig Ziglar",
  "obra": "Nos veremos en la cumbre",
  "presentador": "Chris Olave",
  "fuente": {
    "archivo": "transcriptions/youtube/nos-veremos-en-la-cumbre/frases_nos_veremos_en_la_cumbre_zig_ziglar.md",
    "parte": 3,
    "minuto": "12:34",
    "url": "https://www.youtube.com/watch?v=ID&t=754s"
  },
  "tipo": "literal | parafrasis",
  "creada": "2026-11-10T07:30:00Z"
}
```

Colección `imagenes` (documento = `imagen_id`):

```json
{
  "imagen_id": "01JCXK8Z5Q3T7V9M2N4P6R8S0A",
  "frase_id": "a1b2c3d4e5f6",
  "estado": "generada | aprobada | descartada",
  "generador": { "modelo": "nombre-del-modelo", "prompt": "…", "semilla": 1234 },
  "maestra": { "uri": "gs://…/imagenes/01JC…/maestra.png", "ancho": 2160, "alto": 3840 },
  "variantes": {
    "4x5":  { "uri": "gs://…/4x5_1080x1350.jpg", "ancho": 1080, "alto": 1350, "bytes": 312000 },
    "3x4":  { "uri": "gs://…/3x4_1080x1440.jpg", "ancho": 1080, "alto": 1440, "bytes": 330000 },
    "1x1":  { "uri": "gs://…/1x1_1080x1080.jpg", "ancho": 1080, "alto": 1080, "bytes": 280000 },
    "9x16": { "uri": "gs://…/9x16_1080x1920.jpg", "ancho": 1080, "alto": 1920, "bytes": 410000 }
  },
  "creada": "2026-11-10T07:35:00Z"
}
```

Subcolección `imagenes/{imagen_id}/publicaciones` (documento = red, por ejemplo `instagram`):

```json
{
  "red": "instagram",
  "formato": "3x4",
  "estado": "pendiente | programada | publicada | fallida",
  "programada_para": "2026-11-12T15:00:00Z",
  "publicada": "2026-11-12T15:00:04Z",
  "post_id": "id que devuelve la red",
  "url": "https://www.instagram.com/p/…"
}
```

Documento de configuración `config/formatos_por_red` con la tabla red → formato principal y alternativo, para cambiarla sin tocar código.

Si más adelante se quiere BigQuery, Firestore tiene exportación programada a BigQuery, así que empezar con Firestore no cierra esa puerta.
