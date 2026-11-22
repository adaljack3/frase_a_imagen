# Despliega el explorador en Cloud Run con acceso solo via Identity-Aware Proxy (IAP).
# Version para Windows PowerShell 5.1 o PowerShell 7. Guia: docs/despliegue-cloud-run.md
#
# Uso, desde la raiz del repo:
#   powershell -ExecutionPolicy Bypass -File despliegue\desplegar_cloud_run.ps1
#
# Toma del .env: EXPLORADOR_EMAILS_PERMITIDOS, IAP_OAUTH_CLIENT_ID e IAP_OAUTH_CLIENT_SECRET.
# -Email y -ClientId tienen prioridad sobre el .env. Si el secret no esta en el .env,
# lo pide sin mostrarlo.
# Es repetible: crea solo lo que falta y en cada corrida publica una version nueva.
# El archivo es solo ASCII a proposito, para que Windows PowerShell 5.1 lo lea bien.

param(
    [string]$Email = "",
    [string]$ClientId = "",
    [string]$EnvFile = ".env",
    [string]$Servicio = "explorador",
    [string]$Region = "",
    [string]$RepoAR = "explorador",
    [string]$CuentaSA = "explorador-run",
    [string]$SecretoEnv = "explorador-env"
)

$ErrorActionPreference = "Continue"

function Invoke-GCloud {
    # Ejecuta gcloud y detiene el script si falla.
    & gcloud @args
    if ($LASTEXITCODE -ne 0) { throw "Fallo: gcloud $($args -join ' ')" }
}

function Test-GCloud {
    # Devuelve $true si el comando de gcloud termina bien (para saber si algo ya existe).
    & gcloud @args 2>&1 | Out-Null
    return ($LASTEXITCODE -eq 0)
}

if (-not (Test-Path $EnvFile)) { throw "No se encontro $EnvFile. Crealo a partir de .env.example." }
$envVals = @{}
foreach ($linea in Get-Content $EnvFile) {
    $l = $linea.Trim()
    if ($l -and -not $l.StartsWith("#") -and $l.Contains("=")) {
        $i = $l.IndexOf("=")
        $envVals[$l.Substring(0, $i).Trim()] = $l.Substring($i + 1).Trim()
    }
}

$Proyecto = $envVals["GOOGLE_CLOUD_PROJECT_ID"]
$Bucket = $envVals["GCS_BUCKET"]
if (-not $Region) { $Region = $envVals["GOOGLE_CLOUD_REGION"] }
if (-not $Region) { $Region = "us-central1" }
if (-not $Proyecto -or -not $Bucket) { throw "Faltan GOOGLE_CLOUD_PROJECT_ID o GCS_BUCKET en $EnvFile" }

if (-not $Email) { $Email = $envVals["EXPLORADOR_EMAILS_PERMITIDOS"] }
if (-not $Email) { throw "Define EXPLORADOR_EMAILS_PERMITIDOS en $EnvFile o pasa -Email." }
if (-not $ClientId) { $ClientId = $envVals["IAP_OAUTH_CLIENT_ID"] }
$Secreto = $envVals["IAP_OAUTH_CLIENT_SECRET"]
if ($ClientId -and -not $Secreto) {
    $seguro = Read-Host "Client secret de $ClientId" -AsSecureString
    $ptr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($seguro)
    try { $Secreto = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($ptr) }
    finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptr) }
}

$Numero = (& gcloud projects describe $Proyecto --format "value(projectNumber)").Trim()
if ($LASTEXITCODE -ne 0 -or -not $Numero) { throw "No se pudo leer el proyecto $Proyecto. Revisa 'gcloud auth login'." }
$Audiencia = "/projects/$Numero/locations/$Region/services/$Servicio"
$SA = "$CuentaSA@$Proyecto.iam.gserviceaccount.com"
$Imagen = "$Region-docker.pkg.dev/$Proyecto/$RepoAR/${Servicio}:$(Get-Date -Format yyyyMMdd-HHmmss)"
$G = @("--project", $Proyecto, "--quiet")

Write-Host "== Proyecto $Proyecto ($Numero), region $Region, servicio $Servicio"

Write-Host "== 1/8 APIs"
Invoke-GCloud services enable run.googleapis.com artifactregistry.googleapis.com cloudbuild.googleapis.com iap.googleapis.com secretmanager.googleapis.com @G

Write-Host "== 2/8 Repositorio de imagenes (conserva solo las 2 mas recientes)"
if (-not (Test-GCloud artifacts repositories describe $RepoAR --location $Region @G)) {
    Invoke-GCloud artifacts repositories create $RepoAR --repository-format docker --location $Region --description "Imagenes del explorador" @G
}
$politica = Join-Path $env:TEMP "explorador-politica.json"
Set-Content -Path $politica -Encoding ascii -Value @'
[
  {"name": "conservar-2", "action": {"type": "Keep"}, "mostRecentVersions": {"keepCount": 2}},
  {"name": "borrar-resto", "action": {"type": "Delete"}, "condition": {"tagState": "any", "olderThan": "1d"}}
]
'@
Invoke-GCloud artifacts repositories set-cleanup-policies $RepoAR --location $Region --policy $politica --no-dry-run @G | Out-Null
Remove-Item $politica -ErrorAction SilentlyContinue

Write-Host "== 3/8 Cuenta de servicio con permisos minimos"
if (-not (Test-GCloud iam service-accounts describe $SA @G)) {
    Invoke-GCloud iam service-accounts create $CuentaSA --display-name "Explorador en Cloud Run" @G
}
# Firestore: leer y cambiar 'estado'. Bucket: solo lectura.
Invoke-GCloud projects add-iam-policy-binding $Proyecto --member "serviceAccount:$SA" --role roles/datastore.user --condition None @G | Out-Null
Invoke-GCloud storage buckets add-iam-policy-binding "gs://$Bucket" --member "serviceAccount:$SA" --role roles/storage.objectViewer @G | Out-Null

Write-Host "== 4/8 Subir el .env a Secret Manager ($SecretoEnv)"
if (-not (Test-GCloud secrets describe $SecretoEnv @G)) {
    Invoke-GCloud secrets create $SecretoEnv --replication-policy automatic @G
}
$actual = Join-Path $env:TEMP "explorador-env-actual"
Remove-Item $actual -ErrorAction SilentlyContinue
$igual = $false
if (Test-GCloud secrets versions access latest --secret $SecretoEnv --out-file $actual @G) {
    $igual = (Get-FileHash $actual).Hash -eq (Get-FileHash $EnvFile).Hash
}
Remove-Item $actual -ErrorAction SilentlyContinue
if ($igual) {
    Write-Host "   Sin cambios: la ultima version ya es igual a $EnvFile."
} else {
    Invoke-GCloud secrets versions add $SecretoEnv --data-file $EnvFile @G
}
Invoke-GCloud secrets add-iam-policy-binding $SecretoEnv --member "serviceAccount:$SA" --role roles/secretmanager.secretAccessor @G | Out-Null

Write-Host "== 5/8 Construir imagen con Cloud Build"
Invoke-GCloud builds submit --tag $Imagen @G .

Write-Host "== 6/8 Desplegar en Cloud Run (escala a cero, 1 instancia max., IAP activado)"
# El .env llega como archivo montado desde Secret Manager en /secretos/.env.
# Como variables solo van la audiencia de IAP (calculada aqui) y los emails (por si se pasaron con -Email).
# Archivo YAML en vez de --set-env-vars: evita que cmd.exe (gcloud.cmd) rompa comas.
$archivoVars = Join-Path $env:TEMP "explorador-vars.yaml"
Set-Content -Path $archivoVars -Encoding ascii -Value @(
    "EXPLORADOR_IAP_AUDIENCIA: '$Audiencia'",
    ("EXPLORADOR_EMAILS_PERMITIDOS: '" + ($Email -replace "'", "''") + "'")
)
try {
    Invoke-GCloud run deploy $Servicio --image $Imagen --region $Region `
        --service-account $SA --no-allow-unauthenticated --iap `
        --min-instances 0 --max-instances 1 --cpu 1 --memory 256Mi `
        --concurrency 20 --timeout 60 --cpu-throttling `
        --set-secrets "/secretos/.env=${SecretoEnv}:latest" `
        --env-vars-file $archivoVars @G
} finally {
    Remove-Item $archivoVars -ErrorAction SilentlyContinue
}

Write-Host "== 7/8 Permisos de IAP"
& gcloud beta services identity create --service iap.googleapis.com @G 2>&1 | Out-Null
Invoke-GCloud run services add-iam-policy-binding $Servicio --region $Region `
    --member "serviceAccount:service-$Numero@gcp-sa-iap.iam.gserviceaccount.com" `
    --role roles/run.invoker @G | Out-Null
foreach ($correo in ($Email -split ",")) {
    $correo = $correo.Trim()
    if ($correo) {
        Invoke-GCloud iap web add-iam-policy-binding --member "user:$correo" `
            --role roles/iap.httpsResourceAccessor --resource-type cloud-run `
            --service $Servicio --region $Region @G | Out-Null
    }
}

Write-Host "== 8/8 Cliente OAuth propio para IAP (necesario en proyectos sin organizacion)"
if ($ClientId -and $Secreto) {
    $ajustes = Join-Path $env:TEMP "explorador-iap.yaml"
    Set-Content -Path $ajustes -Encoding ascii -Value @(
        "access_settings:",
        "  oauth_settings:",
        "    client_id: '$ClientId'",
        "    client_secret: '$Secreto'"
    )
    try {
        Invoke-GCloud iap settings set $ajustes --resource-type cloud-run --service $Servicio --region $Region @G | Out-Null
    } finally {
        Remove-Item $ajustes -ErrorAction SilentlyContinue
    }
} else {
    Write-Host "   Omitido: define IAP_OAUTH_CLIENT_ID e IAP_OAUTH_CLIENT_SECRET en $EnvFile (ver la guia, paso 2)."
}

$Url = (& gcloud run services describe $Servicio --region $Region --format "value(status.url)" @G).Trim()
Write-Host ""
Write-Host "Listo. Abre $Url e inicia sesion con $Email."
Write-Host "Si ves 'You don't have access', espera de 1 a 5 minutos a que IAP propague los permisos."
