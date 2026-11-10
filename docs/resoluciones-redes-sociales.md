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
