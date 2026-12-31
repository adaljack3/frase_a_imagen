# frase_a_imagen

Proyecto para generar una imagen a partir de una frase de texto.

## Objetivo

Dada una frase, obtener una imagen que la represente.

## Flujo

El diagrama completo (leer frase → Gemini o ChatGPT → descargar → variantes por red → bucket → Firestore → borrar locales → cerrar pestañas) está en [docs/flujo.md](docs/flujo.md). Si el flujo cambia, el diagrama se actualiza en el mismo cambio.

## Explorador web local

La carpeta `explorador/` contiene una galería para revisar las imágenes generadas, sus variantes y los metadatos de Firestore. Permite buscar en todo el catálogo por frase, autor, modelo o ID; filtrar por estado, modelo, formato y red; consultar el prompt, la fuente y las publicaciones; y descargar una variante.

La galería muestra **una ficha por frase**: las versiones de la misma frase (por ejemplo, la 4:5 y la 9:16, que son imágenes distintas con el mismo `frase_id`) se juntan en una sola tarjeta. Al abrirla, los botones de versión permiten ver cada formato (4x5, 3x4, 1x1, 9x16 y los originales), y debajo aparece qué redes usan ese formato: "preferida" si es su formato principal y "también" si es alternativo, según `config/formatos_por_red` en Firestore.

También sirve para aprobar imágenes. Las pestañas de estado (Todas, Por aprobar, Aprobadas) filtran la galería y muestran cuántas hay de cada una. Para aprobar una imagen, pasa el cursor sobre ella y pulsa **Aprobar**, o ábrela y usa **Aprobar imagen**. Para aprobar varias, toca el círculo de cada tarjeta (Mayús + clic elige un rango, y la barra inferior permite seleccionar todas las del filtro) y pulsa **Aprobar** en la barra. Aprobar (o regresar a generada) una imagen cambia también todas las versiones de la misma frase (por ejemplo, la 4:5 y la 9:16), porque son imágenes distintas con el mismo `frase_id`. Cada cambio se puede deshacer desde el aviso que aparece abajo. Es la única escritura que hace el explorador: cambia `estado` y `actualizada` en la colección de imágenes, todo en una sola operación.

Requisitos: Python 3.10 o posterior, `.env` configurado según `.env.example`, conexión a Google Cloud y sesión activa de `gcloud` (`gcloud auth login`). No hace falta instalar paquetes de Python.

Desde la raíz del repositorio:

```powershell
python explorador/servidor.py
```

Abre [http://127.0.0.1:8765](http://127.0.0.1:8765) en el navegador. Puedes elegir otro puerto con `--puerto 9000`. Detén el servidor con `Ctrl+C`.

El servidor solo escucha en `127.0.0.1`. Lee las colecciones y el bucket indicados en `.env`, usa el token de la sesión de `gcloud` para acceder a Firestore y Cloud Storage, y sirve los archivos privados al navegador sin exponer el token. Los metadatos se guardan en memoria durante diez minutos; el botón de actualización fuerza una nueva lectura. La vista limita el catálogo a 5,000 documentos y avisa si se supera ese límite.

### En Cloud Run

El explorador también está desplegado en Cloud Run, en https://explorador-e2lmljhgja-uc.a.run.app, con acceso solo para tu cuenta de Google (login oficial con Identity-Aware Proxy, escala a cero, costo esperado 0 USD/mes). En la nube, el encabezado muestra tu cuenta y un botón **Cerrar sesión**. Usa el mismo `.env`: el script de despliegue lo sube a Secret Manager y Cloud Run lo monta como archivo. El `Dockerfile` está en la raíz y la guía, los scripts de despliegue (PowerShell y bash) y el costo estimado están en [docs/despliegue-cloud-run.md](docs/despliegue-cloud-run.md).

<!-- Cambio mínimo para disparar el análisis de SonarCloud. -->

## Pruebas y análisis de SonarCloud

GitHub Actions ([.github/workflows/sonarcloud.yml](.github/workflows/sonarcloud.yml)) corre las pruebas con cobertura en cada push a `main` y en cada pull request, y manda el reporte a SonarCloud con la configuración de [sonar-project.properties](sonar-project.properties). Necesita el secreto `SONAR_TOKEN` en GitHub y el **Automatic Analysis** desactivado en SonarCloud (Administration > Analysis Method).

Para correr las pruebas en tu equipo:

```powershell
python -m pip install --require-hashes -r requirements-nube.txt -r requirements-pruebas.txt
python -m pytest --cov --cov-report=term
```

Las pruebas del explorador web (`explorador/app.js`) corren en Node 22 con jsdom, y c8 mide su cobertura (`coverage-js/lcov.info`, que también lee SonarCloud):

```powershell
npm ci --ignore-scripts
npm run test:cobertura
```
