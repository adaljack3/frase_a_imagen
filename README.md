# frase_a_imagen

Proyecto para generar una imagen a partir de una frase de texto.

## Objetivo

Dada una frase, obtener una imagen que la represente.

## Flujo

El diagrama completo (leer frase → Gemini o ChatGPT → descargar → variantes por red → bucket → Firestore → borrar locales → cerrar pestañas) está en [docs/flujo.md](docs/flujo.md). Si el flujo cambia, el diagrama se actualiza en el mismo cambio.
