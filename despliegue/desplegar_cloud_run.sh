#!/usr/bin/env bash
# Despliega el explorador en Cloud Run con acceso solo vía Identity-Aware Proxy (IAP).
# Guía completa, requisitos y costos: docs/despliegue-cloud-run.md
#
# Uso (desde la raíz del repo, en Cloud Shell, Linux o macOS con gcloud):
#   bash despliegue/desplegar_cloud_run.sh
#
# Toma del .env: EXPLORADOR_EMAILS_PERMITIDOS, IAP_OAUTH_CLIENT_ID e IAP_OAUTH_CLIENT_SECRET.
# Las variables de entorno EMAIL_PERMITIDO, IAP_OAUTH_CLIENT_ID e IAP_OAUTH_CLIENT_SECRET
# tienen prioridad sobre el .env.
#
# Variables opcionales: ENV_FILE (.env), SERVICIO (explorador), REGION (GOOGLE_CLOUD_REGION del .env).
# El script es repetible: crea solo lo que falta y en cada corrida publica una versión nueva.
set -euo pipefail

ENV_FILE="${ENV_FILE:-.env}"
SERVICIO="${SERVICIO:-explorador}"
REPO_AR="${REPO_AR:-explorador}"
CUENTA_SA="${CUENTA_SA:-explorador-run}"
SECRETO_ENV="${SECRETO_ENV:-explorador-env}"

[[ -f "$ENV_FILE" ]] || { echo "No se encontró $ENV_FILE. Créalo a partir de .env.example." >&2; exit 1; }
leer() { local clave="$1"; { grep -E "^[[:space:]]*${clave}=" "$ENV_FILE" || true; } | tail -1 | cut -d= -f2- | tr -d '\r' | sed 's/^[[:space:]]*//;s/[[:space:]]*$//'; }

EMAIL_PERMITIDO="${EMAIL_PERMITIDO:-$(leer EXPLORADOR_EMAILS_PERMITIDOS)}"
IAP_OAUTH_CLIENT_ID="${IAP_OAUTH_CLIENT_ID:-$(leer IAP_OAUTH_CLIENT_ID)}"
IAP_OAUTH_CLIENT_SECRET="${IAP_OAUTH_CLIENT_SECRET:-$(leer IAP_OAUTH_CLIENT_SECRET)}"
[[ -n "$EMAIL_PERMITIDO" ]] || { echo "Define EXPLORADOR_EMAILS_PERMITIDOS en $ENV_FILE (varias cuentas separadas por coma)." >&2; exit 1; }

PROYECTO="$(leer GOOGLE_CLOUD_PROJECT_ID)"
REGION="${REGION:-$(leer GOOGLE_CLOUD_REGION)}"
REGION="${REGION:-us-central1}"
BUCKET="$(leer GCS_BUCKET)"
for v in PROYECTO BUCKET; do [[ -n "${!v}" ]] || { echo "Falta $v en $ENV_FILE" >&2; exit 1; }; done

NUMERO="$(gcloud projects describe "$PROYECTO" --format='value(projectNumber)')"
AUDIENCIA="/projects/$NUMERO/locations/$REGION/services/$SERVICIO"
SA="$CUENTA_SA@$PROYECTO.iam.gserviceaccount.com"
IMAGEN="$REGION-docker.pkg.dev/$PROYECTO/$REPO_AR/$SERVICIO:$(date +%Y%m%d-%H%M%S)"
G=(--project "$PROYECTO" --quiet)

echo "== Proyecto $PROYECTO ($NUMERO), región $REGION, servicio $SERVICIO"

echo "== 1/8 APIs"
gcloud services enable run.googleapis.com artifactregistry.googleapis.com \
  cloudbuild.googleapis.com iap.googleapis.com secretmanager.googleapis.com "${G[@]}"

echo "== 2/8 Repositorio de imágenes (conserva solo las 2 más recientes)"
if ! gcloud artifacts repositories describe "$REPO_AR" --location "$REGION" "${G[@]}" >/dev/null 2>&1; then
  gcloud artifacts repositories create "$REPO_AR" --repository-format docker \
    --location "$REGION" --description "Imágenes del explorador" "${G[@]}"
fi
POLITICA="$(mktemp)"
cat > "$POLITICA" <<'JSON'
[
  {"name": "conservar-2", "action": {"type": "Keep"}, "mostRecentVersions": {"keepCount": 2}},
  {"name": "borrar-resto", "action": {"type": "Delete"}, "condition": {"tagState": "any", "olderThan": "1d"}}
]
JSON
gcloud artifacts repositories set-cleanup-policies "$REPO_AR" --location "$REGION" \
  --policy "$POLITICA" --no-dry-run "${G[@]}" >/dev/null
rm -f "$POLITICA"

echo "== 3/8 Cuenta de servicio con permisos mínimos"
if ! gcloud iam service-accounts describe "$SA" "${G[@]}" >/dev/null 2>&1; then
  gcloud iam service-accounts create "$CUENTA_SA" --display-name "Explorador en Cloud Run" "${G[@]}"
fi
# Firestore: leer y cambiar `estado`. Bucket: solo lectura.
gcloud projects add-iam-policy-binding "$PROYECTO" --member "serviceAccount:$SA" \
  --role roles/datastore.user --condition None "${G[@]}" >/dev/null
gcloud storage buckets add-iam-policy-binding "gs://$BUCKET" --member "serviceAccount:$SA" \
  --role roles/storage.objectViewer "${G[@]}" >/dev/null

echo "== 4/8 Subir el .env a Secret Manager ($SECRETO_ENV)"
if ! gcloud secrets describe "$SECRETO_ENV" "${G[@]}" >/dev/null 2>&1; then
  gcloud secrets create "$SECRETO_ENV" --replication-policy automatic "${G[@]}"
fi
ACTUAL="$(mktemp)"
if gcloud secrets versions access latest --secret "$SECRETO_ENV" --out-file "$ACTUAL" "${G[@]}" >/dev/null 2>&1 \
   && cmp -s "$ACTUAL" "$ENV_FILE"; then
  echo "   Sin cambios: la última versión ya es igual a $ENV_FILE."
else
  gcloud secrets versions add "$SECRETO_ENV" --data-file "$ENV_FILE" "${G[@]}"
fi
rm -f "$ACTUAL"
gcloud secrets add-iam-policy-binding "$SECRETO_ENV" --member "serviceAccount:$SA" \
  --role roles/secretmanager.secretAccessor "${G[@]}" >/dev/null

echo "== 5/8 Construir imagen con Cloud Build"
gcloud builds submit --tag "$IMAGEN" "${G[@]}" .

echo "== 6/8 Desplegar en Cloud Run (escala a cero, 1 instancia máx., IAP activado)"
# El .env llega como archivo montado desde Secret Manager en /secretos/.env.
# Como variables solo van la audiencia de IAP (calculada aquí) y los emails (por si se pasaron aparte).
# Separador | porque la lista de emails puede llevar comas.
VARS="^|^EXPLORADOR_IAP_AUDIENCIA=$AUDIENCIA|EXPLORADOR_EMAILS_PERMITIDOS=$EMAIL_PERMITIDO"
gcloud run deploy "$SERVICIO" --image "$IMAGEN" --region "$REGION" \
  --service-account "$SA" --no-allow-unauthenticated --iap \
  --min-instances 0 --max-instances 1 --cpu 1 --memory 256Mi \
  --concurrency 20 --timeout 60 --cpu-throttling \
  --set-secrets "/secretos/.env=$SECRETO_ENV:latest" \
  --set-env-vars "$VARS" "${G[@]}"

echo "== 7/8 Permisos de IAP"
gcloud beta services identity create --service iap.googleapis.com "${G[@]}" >/dev/null 2>&1 || true
gcloud run services add-iam-policy-binding "$SERVICIO" --region "$REGION" \
  --member "serviceAccount:service-$NUMERO@gcp-sa-iap.iam.gserviceaccount.com" \
  --role roles/run.invoker "${G[@]}" >/dev/null
IFS=',' read -ra EMAILS <<< "$EMAIL_PERMITIDO"
for email in "${EMAILS[@]}"; do
  email="$(echo "$email" | xargs)"
  [[ -n "$email" ]] && gcloud iap web add-iam-policy-binding --member "user:$email" \
    --role roles/iap.httpsResourceAccessor --resource-type cloud-run \
    --service "$SERVICIO" --region "$REGION" "${G[@]}" >/dev/null
done

echo "== 8/8 Cliente OAuth propio para IAP (necesario en proyectos sin organización)"
if [[ -n "${IAP_OAUTH_CLIENT_ID:-}" && -n "${IAP_OAUTH_CLIENT_SECRET:-}" ]]; then
  AJUSTES="$(mktemp)"
  chmod 600 "$AJUSTES"
  printf 'access_settings:\n  oauth_settings:\n    client_id: %s\n    client_secret: %s\n' \
    "$IAP_OAUTH_CLIENT_ID" "$IAP_OAUTH_CLIENT_SECRET" > "$AJUSTES"
  gcloud iap settings set "$AJUSTES" --resource-type cloud-run --service "$SERVICIO" \
    --region "$REGION" "${G[@]}" >/dev/null
  rm -f "$AJUSTES"
else
  echo "   Omitido: define IAP_OAUTH_CLIENT_ID e IAP_OAUTH_CLIENT_SECRET en $ENV_FILE (ver la guía, paso 2)."
fi

URL="$(gcloud run services describe "$SERVICIO" --region "$REGION" --format 'value(status.url)' "${G[@]}")"
echo
echo "Listo. Abre $URL e inicia sesión con $EMAIL_PERMITIDO."
echo "Si ves 'You don't have access', espera 1 a 5 minutos a que IAP propague los permisos."
