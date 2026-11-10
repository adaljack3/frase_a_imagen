# Resoluciones óptimas por red social (investigación, noviembre 2026)

Reporte de qué tamaño de imagen conviene para publicar una frase en cada red. Se usa para definir las variantes que se generan de cada imagen (ver [almacenamiento-imagenes.md](almacenamiento-imagenes.md)).

## Resumen

Con **cuatro variantes** se cubren las seis redes:

| Variante | Tamaño (px) | Aspecto | Sirve para |
|---|---|---|---|
| `3x4` | 1080 x 1440 | 3:4 | Instagram feed |
| `4x5` | 1080 x 1350 | 4:5 | Facebook, Threads, LinkedIn, TikTok (alternativo), Instagram (alternativo) |
| `1x1` | 1080 x 1080 | 1:1 | YouTube comunidad, LinkedIn y Facebook (cuadrado) |
| `9x16` | 1080 x 1920 | 9:16 | TikTok modo foto, historias de Instagram/Facebook, YouTube Shorts |

Opcional: `16x9` a 1280 x 720 solo si la frase será miniatura de un video de YouTube.

## Detalle por red

### Instagram
- **Feed:** 1080 x 1440 (3:4). Desde enero de 2025 la cuadrícula del perfil muestra miniaturas 3:4, y durante 2025 Instagram empezó a aceptar subidas 3:4. Una imagen 4:5 (1080 x 1350) se ve completa en el feed, pero en el perfil se recorta arriba y abajo.
- **Historias y Reels:** 1080 x 1920 (9:16).
- **Cuadrado:** 1080 x 1080 sigue siendo válido, pero ocupa menos pantalla.
- Las guías no coinciden en si el valor por defecto debe ser 3:4 o 4:5. Para frases, 3:4 es mejor porque se ve igual en feed y perfil.

### Facebook
- **Feed:** 1080 x 1350 (4:5), el formato vertical que más pantalla ocupa en móvil. 1080 x 1080 también funciona.
- **Historias:** 1080 x 1920 (9:16).

### Threads
- **Publicación:** 1080 x 1350 (4:5) recomendado; acepta cualquier imagen de al menos 1080 px de ancho.

### LinkedIn
- **Publicación:** 1080 x 1350 (4:5) o 1200 x 1200 / 1080 x 1080 (1:1). LinkedIn recorta en el feed lo que sea más alto que 4:5.
- Algunas guías siguen listando 1200 x 627 (1.91:1), pero es el formato de vista previa de enlaces; para una frase sola rinde menos que vertical o cuadrado.

### TikTok
- **Modo foto / carrusel:** 1080 x 1920 (9:16) recomendado; también acepta 4:5 y 1:1.
- Dejar libre la franja inferior (~350 px) y superior (~250 px), donde va la interfaz.

### YouTube
- **Publicaciones de la comunidad:** imagen cuadrada 1:1, se recomienda 1080 x 1080 (algunas guías indican mínimo 800 x 800). No se encontró una especificación oficial confirmada; verificar en la ayuda de YouTube.
- **Shorts** (si la frase se convierte en video): 1080 x 1920 (9:16).
- **Miniatura:** 1280 x 720 (16:9).

## Proporciones disponibles en Gemini (generación de imágenes)

Observado el 10 de noviembre de 2026 en el menú **Aspect ratio** de [gemini.google.com/images](https://gemini.google.com/images), en modo Pro. Gemini ofrece solo cinco proporciones:

| Opción en Gemini | Orientación | Variante que cubre directamente |
|---|---|---|
| 1:1 | Cuadrada | `1x1` |
| 9:16 | Vertical | `9x16` |
| 3:4 | Vertical | `3x4` |
| 4:3 | Horizontal | Ninguna (no se usa en las redes de este reporte) |
| 16:9 | Horizontal | `16x9` opcional (miniatura de YouTube) |

- **No existe 4:5.** La variante `4x5` (Facebook, Threads, LinkedIn) se obtiene recortando una imagen 3:4 (recorte vertical de ~6 %) o 9:16. Por eso conviene que el texto quede en la zona segura centrada.
- Para la **imagen maestra** de la regla 1, la mejor opción en Gemini es **9:16**: es la más alta y de ella salen por recorte 3:4, 4:5 y 1:1. Si la frase es para el feed, **3:4** pierde menos resolución al recortar a 4:5 y 1:1.
- El menú no muestra la resolución en píxeles; hay que comprobar el tamaño real de la imagen descargada antes de fijarlo en código.
- Sin elegir proporción, Gemini entregó imágenes horizontales JPEG de 2752 x 1536 (~16:9).

## Proporciones disponibles en ChatGPT (generación de imágenes)

Observado el 10 de noviembre de 2026 en [chatgpt.com](https://chatgpt.com/) (cuenta Plus). Al abrir una imagen generada aparece una barra con **Editar, Comentar, Quitar fondo, Borrar y Redimensionar**. El menú **Redimensionar** ofrece:

| Opción en ChatGPT | Proporción | Variante que cubre directamente |
|---|---|---|
| Cuadrado | 1:1 | `1x1` |
| Retrato | 3:4 | `3x4` |
| Historia | 9:16 | `9x16` |
| Horizontal | 4:3 | Ninguna |
| Panorámica | 16:9 | `16x9` opcional (miniatura de YouTube) |

- Son las mismas cinco proporciones que Gemini, con nombre. **Tampoco hay 4:5** en el menú.
- Pero **sin redimensionar**, ChatGPT entregó un PNG vertical de **1122 x 1402, exactamente 4:5**. De esa imagen salen sin cortar texto la variante `4x5` (sin recorte) y la `3x4` (recorte lateral de ~6 %). Para Facebook, Threads, LinkedIn e Instagram feed, conviene usar la imagen tal como sale.
- Redimensionar no recorta: crea una **imagen nueva** en la misma conversación, con la composición y el texto reacomodados (según la vista previa de la versión 9:16). Por eso sirve para obtener `9x16` sin perder la frase, que con un recorte de la 4:5 quedaría cortada. Cada versión hay que revisarla por separado, porque el texto se vuelve a dibujar y puede tener faltas.
- **Elegir la proporción antes de generar:** la [ayuda oficial de OpenAI](https://help.openai.com/en/articles/11084440-images-in-chatgpt) (consultada el 10 nov 2026, ChatGPT Images 2.6) dice que se pueden generar imágenes "in any aspect ratio", con el selector de proporción o **escribiendo la proporción en el prompt**. En la cuenta del usuario (web) no hay selector antes de generar: ni el menú **+ → Crea una imagen** ni la página **Imágenes** (`chatgpt.com/images`) lo muestran; solo aparece después, en Redimensionar. Por lo tanto, para pedir 9:16 o 1:1 desde el inicio hay que escribirlo en el prompt ("Crea una imagen vertical en formato 9:16…"). La ayuda no garantiza tamaños exactos en píxeles; el tamaño real se mide al descargar.
- La descarga está en el visor de la imagen (botón **Descargar**). El archivo se llama como el título de la imagen, por ejemplo `Superar hoy, conquistar mañana.png`.

## Qué pedir al generador según la red

Cruce de las tablas anteriores: qué proporción elegir en ChatGPT o Gemini para obtener cada variante sin cortar la frase.

| Red y uso | Variante | En ChatGPT | En Gemini |
|---|---|---|---|
| Facebook (feed), Threads, LinkedIn | `4x5` | Sin redimensionar (sale 4:5 exacto) | 3:4 y recortar a 4:5 (~6 %) |
| Instagram (feed y perfil) | `3x4` | Sin redimensionar y recortar a 3:4 (~6 %), o Retrato 3:4 | 3:4 |
| Historias de Instagram y Facebook, Reels, TikTok foto, YouTube Shorts | `9x16` | Redimensionar → Historia 9:16 | 9:16 |
| YouTube comunidad; LinkedIn y Facebook cuadrado | `1x1` | Redimensionar → Cuadrado 1:1 | 1:1 |
| Miniatura de YouTube (opcional) | `16x9` | Redimensionar → Panorámica 16:9 | 16:9 (o la imagen por defecto) |
| — | — | Horizontal 4:3: no se usa | 4:3: no se usa |

**Juego mínimo por frase:** con ChatGPT bastan **tres imágenes**: la de por defecto (cubre `4x5` y `3x4`), Historia 9:16 (`9x16`) y Cuadrado 1:1 (`1x1`). Con eso se cubren las seis redes. Cada una se sube como imagen aparte de la misma frase (mismo `frase_id`, distinto `imagen_id`), porque al redimensionar se regenera la imagen y no es un recorte de la maestra. Con Gemini son las mismas tres, pidiendo 3:4, 9:16 y 1:1.

## Reglas para diseñar una imagen que sirva en todas las variantes

1. Generar una **imagen maestra** grande y vertical y derivar las variantes recortando y escalando, no regenerar por red.
2. Poner el texto de la frase dentro de una **zona segura centrada de ~1080 x 1080**: sobrevive a los recortes 3:4, 4:5 y 1:1.
3. En 9:16, no poner texto en los ~250 px de arriba ni en los ~350 px de abajo.
4. Exportar en JPG calidad ~90, sRGB; PNG solo si hay letra muy fina. Todas las redes recomprimen, así que subir más de 1080 px de ancho no mejora la calidad visible.

## Confiabilidad

Las fuentes son guías de herramientas de gestión de redes actualizadas en 2026, no la documentación oficial de cada red, y discrepan en LinkedIn y YouTube. Las cifras de Instagram, Facebook, Threads y TikTok coinciden entre fuentes. Antes de fijar los tamaños en código conviene revisar la ayuda oficial de cada red.

## Fuentes

- [Buffer: Social Media Image Sizes in 2026](https://buffer.com/resources/social-media-image-sizes/)
- [Sked Social: The Ultimate Guide to Social Media Image Sizes in 2026](https://skedsocial.com/blog/the-ultimate-up-to-date-social-media-image-sizes-guide)
- [Sked Social: Instagram Post Size Guide 2026](https://skedsocial.com/blog/best-instagram-image-and-video-size-recommendations.md)
- [Metricool: Social Media Image & Video Size Guide 2026](https://metricool.com/social-media-image-sizes/)
- [Hopper HQ: Instagram's vertical grid](https://help.hopperhq.com/en/articles/10907941-instagram-s-vertical-grid)
- [Linearity: Social Media Image Sizes 2026](https://www.linearity.io/guide/social-media-image-sizes)
- [HeyOrca: Social media image sizes](https://www.heyorca.com/blog/social-media-image-sizes)
- [Neal Schaffer: Instagram post size](https://nealschaffer.com/instagram-post-size/)
