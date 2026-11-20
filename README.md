# frase_a_imagen

Proyecto para generar una imagen a partir de una frase de texto.

## Objetivo

Dada una frase, obtener una imagen que la represente.

## Explorador web local

La carpeta `explorador/` contiene una galería de solo lectura para revisar las imágenes generadas, sus variantes y los metadatos de Firestore. Permite buscar en todo el catálogo por frase, autor, modelo o ID; filtrar por estado, modelo, formato y red; consultar el prompt, la fuente y las publicaciones; y descargar una variante.

Requisitos: Python 3.10 o posterior, `.env` configurado según `.env.example`, conexión a Google Cloud y sesión activa de `gcloud` (`gcloud auth login`). No hace falta instalar paquetes de Python.

Desde la raíz del repositorio:

```powershell
python explorador/servidor.py
```

Abre [http://127.0.0.1:8765](http://127.0.0.1:8765) en el navegador. Puedes elegir otro puerto con `--puerto 9000`. Detén el servidor con `Ctrl+C`.

El servidor solo escucha en `127.0.0.1`. Lee las colecciones y el bucket indicados en `.env`, usa el token de la sesión de `gcloud` para acceder a Firestore y Cloud Storage, y sirve los archivos privados al navegador sin exponer el token. Los metadatos se guardan en memoria durante diez minutos; el botón de actualización fuerza una nueva lectura. La vista limita el catálogo a 5,000 documentos y avisa si se supera ese límite.
