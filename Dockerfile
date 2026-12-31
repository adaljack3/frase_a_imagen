# Imagen del explorador web para Cloud Run (acceso solo vía Identity-Aware Proxy).
# Guía de despliegue y costos: docs/despliegue-cloud-run.md
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

COPY requirements-nube.txt .
RUN pip install --no-compile --only-binary :all: --require-hashes -r requirements-nube.txt

# Solo el explorador: sin .env, sin skills, sin credenciales.
COPY explorador/ explorador/

RUN useradd --system --uid 10001 --no-create-home explorador
USER explorador

# Cloud Run define PORT (8080 por defecto).
EXPOSE 8080
CMD ["python", "explorador/servidor.py", "--nube"]
