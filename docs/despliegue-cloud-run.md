# Explorador en Cloud Run con acceso solo para ti

El explorador (`explorador/`) puede vivir en Cloud Run en el mismo proyecto de GCP, con acceso solo para tu cuenta de Google. El login es el oficial de Google mediante **Identity-Aware Proxy (IAP)** activado directo en Cloud Run, sin balanceador de carga.

## Por qué IAP

| Opción | Login | Costo fijo | Código extra |
|---|---|---|---|
| **IAP directo en Cloud Run (elegida)** | Pantalla oficial de Google, con tu 2FA | $0 | Solo verificar el JWT |
| IAP con balanceador de carga | Igual | ~18 USD/mes por la regla de reenvío | Igual |
| Firebase Auth / Google Sign-In | Botón propio en la app | $0 | Pantalla de login, sesión, verificación de tokens y un servicio público expuesto |

Con IAP la solicitud ni siquiera llega al contenedor si no iniciaste sesión con una cuenta autorizada. Cloud Run no es público (`--no-allow-unauthenticated`): solo la cuenta de servicio de IAP puede invocarlo.

## Capas de seguridad

1. **IAP**: pide el login de Google y solo deja pasar a quien tenga `roles/iap.httpsResourceAccessor` en el servicio (tu email).
2. **IAM de Cloud Run**: solo el agente de servicio de IAP tiene `roles/run.invoker`.
3. **La app**: en modo `--nube` verifica en cada solicitud el JWT `X-Goog-IAP-JWT-Assertion` (firma ES256 con las llaves públicas de IAP, emisor, audiencia `/projects/NUMERO/locations/REGION/services/SERVICIO` y vigencia) y compara su email con `EXPLORADOR_EMAILS_PERMITIDOS`. No confía en la cabecera `X-Goog-Authenticated-User-Email`. Si falta la audiencia o la lista blanca, el servidor no arranca.
4. **Cuenta de servicio propia** (`explorador-run`) sin llaves: `roles/datastore.user` en el proyecto (leer y cambiar `estado`) y `roles/storage.objectViewer` solo en el bucket.
5. La imagen solo lleva `explorador/` y dos paquetes (`google-auth`, `cryptography`). No incluye `.env`, skills ni credenciales, y corre como usuario sin privilegios.

## Costo estimado

Para uso personal (unas cuantas visitas al día) el costo esperado es **0 USD/mes**, porque todo cabe en la capa gratuita mensual:

| Servicio | Capa gratuita mensual | Uso esperado |
|---|---|---|
| Cloud Run (facturación por solicitud, `us-central1`) | 180,000 vCPU-s, 360,000 GiB-s, 2 millones de solicitudes | Unos cientos de vCPU-s |
| Salida de red de Cloud Run | 1 GiB a Norteamérica | Cada imagen de la galería pesa ~300 KB |
| Artifact Registry | 0.5 GB | ~0.1 GB (se conservan solo las 2 imágenes más recientes) |
| Cloud Build | 2,500 minutos de compilación | ~1 minuto por despliegue |
| Firestore | 50,000 lecturas al día | Igual que el explorador local (catálogo en caché 10 min) |
| IAP | Sin costo para este uso | |

Lo que lo mantiene barato: `--min-instances 0` (escala a cero, no cobra cuando nadie entra), `--max-instances 1`, 256 MiB, CPU solo durante las solicitudes, región `us-central1` y sin balanceador. Recomendado: crea un presupuesto con alerta en 1 USD en *Facturación → Presupuestos y alertas*.

La primera visita tras un rato sin uso tarda 1 a 3 segundos (arranque en frío).

## Despliegue

Hay dos scripts que hacen lo mismo:

- **Windows (PowerShell):** [despliegue/desplegar_cloud_run.ps1](../despliegue/desplegar_cloud_run.ps1), desde tu copia local del repo, que ya tiene el `.env`. Necesitas el [Google Cloud CLI para Windows](https://cloud.google.com/sdk/docs/install#windows) con sesión iniciada. Docker no hace falta, porque la imagen se construye en Cloud Build.
- **Cloud Shell o Linux/macOS (bash):** [despliegue/desplegar_cloud_run.sh](../despliegue/desplegar_cloud_run.sh). Cloud Shell es gratis y ya trae `gcloud` con sesión iniciada.

En los dos casos necesitas ser propietario del proyecto.

### 1. Preparar el repo

**Windows (PowerShell):**

```powershell
cd $env:USERPROFILE\OneDrive\Documentos\frase_a_imagen   # o donde tengas el repo
git pull origin main
gcloud auth login
```

**Cloud Shell (bash):**

```bash
git clone https://github.com/adaljack3/frase_a_imagen.git
cd frase_a_imagen
cp .env.example .env   # revisa que los valores coincidan con tu .env local
```

### 2. Crear el cliente OAuth para IAP (una sola vez, en la consola)

Un proyecto sin organización (cuenta Gmail) no puede usar el cliente OAuth que IAP administra, ni crear clientes OAuth desde `gcloud`. Se hace a mano en la consola:

1. *APIs y servicios → Google Auth Platform → Branding*: nombre de la app (por ejemplo "Explorador") y tu email de soporte.
2. *Audience*: tipo **External**. Puede quedar en modo **Testing**; agrega tu email en *Test users*.
3. *Clients → Create client*: tipo **Web application**, nombre "IAP explorador". Guarda el **Client ID** y el **Client secret**.
4. Edita ese cliente y agrega en *Authorized redirect URIs*:
   `https://iap.googleapis.com/v1/oauth/clientIds/CLIENT_ID:handleRedirect` (con tu Client ID).

En modo Testing Google puede pedirte iniciar sesión de nuevo cada 7 días. Si te molesta, publica la app en *Audience → Publish app*; con los permisos básicos (email) no requiere verificación de Google.

### 3. Completar el `.env` y ejecutar el script

Agrega estas tres líneas a tu `.env`, el local, que no se sube a Git:

```
EXPLORADOR_EMAILS_PERMITIDOS=tu@gmail.com
IAP_OAUTH_CLIENT_ID=...apps.googleusercontent.com
IAP_OAUTH_CLIENT_SECRET=...
```

Para dar acceso a más de una cuenta, sepáralas con comas. Si dejas `IAP_OAUTH_CLIENT_SECRET` vacío, el script de PowerShell lo pide sin mostrarlo. El secret solo se usa para configurar IAP: no se sube a Cloud Build, a la imagen ni a las variables de Cloud Run (`.gcloudignore` deja fuera el `.env`).

**Windows (PowerShell):**

```powershell
powershell -ExecutionPolicy Bypass -File despliegue\desplegar_cloud_run.ps1
```

`-ExecutionPolicy Bypass` solo aplica a esa ejecución; no cambia la política de tu equipo. `-Email` y `-ClientId` permiten pasar otros valores sin editar el `.env`.

**Cloud Shell, Linux o macOS (bash):**

```bash
bash despliegue/desplegar_cloud_run.sh
```

Los dos scripts leen del `.env` el proyecto, la región, el bucket, las colecciones y los tres valores anteriores, y hacen solo lo que falte:

1. Habilita Cloud Run, Artifact Registry, Cloud Build e IAP.
2. Crea el repositorio `explorador` en Artifact Registry con limpieza automática (2 imágenes).
3. Crea la cuenta de servicio `explorador-run` con los permisos mínimos.
4. Construye la imagen con Cloud Build (no necesitas Docker local).
5. Despliega el servicio `explorador` con IAP, escala a cero y las variables del `.env`.
6. Da `run.invoker` al agente de IAP y `iap.httpsResourceAccessor` a tu email.
7. Configura IAP con tu cliente OAuth.

Al final imprime la URL (`https://explorador-....run.app`). Ábrela e inicia sesión con tu cuenta. Los permisos de IAP pueden tardar de 1 a 5 minutos en propagarse.

Para publicar cambios del explorador, vuelve a ejecutar el mismo comando.

### Comprobar el acceso

- Con tu cuenta: ves la galería.
- En una ventana de incógnito con otra cuenta de Google: IAP muestra "You don't have access".
- Sin login, la URL responde 302 hacia el login de Google, nunca la app. En PowerShell:
  `curl.exe -sI https://explorador-....run.app` (en bash, `curl -I ...`).

### Problemas comunes

- **"Setting IAM permissions failed" al activar IAP** en un proyecto nuevo: vuelve a ejecutar el script; el paso 6 aplica el permiso a mano.
- **Cloud Build falla por permisos**: en proyectos recientes Cloud Build usa la cuenta de servicio predeterminada de Compute. Dale `roles/cloudbuild.builds.builder` en *IAM*, o ejecuta `gcloud builds submit` con `--service-account`.
- **PowerShell dice que la ejecución de scripts está deshabilitada**: usa el comando con `powershell -ExecutionPolicy Bypass -File ...` tal como está arriba.
- **`gcloud` no se reconoce en PowerShell**: cierra y vuelve a abrir PowerShell después de instalar el Google Cloud CLI, o usa la consola "Google Cloud SDK Shell".
- **403 "Esta cuenta no tiene acceso al explorador"**: IAP te dejó pasar pero tu email no está en `EXPLORADOR_EMAILS_PERMITIDOS`. Vuelve a ejecutar el script con el email correcto.

## Apagar o borrar

Funciona igual en PowerShell y en bash:

```bash
gcloud run services update explorador --region us-central1 --no-iap    # quita IAP (el servicio sigue privado)
gcloud run services delete explorador --region us-central1             # borra el servicio
```

Borrar el servicio no toca el bucket ni Firestore.

## Probar la imagen en local

Requiere Docker Desktop. En PowerShell, cambia los `\` del final de línea por `` ` ``.

```bash
docker build -t explorador .
docker run --rm -p 8080:8080 --env-file .env \
  -e EXPLORADOR_IAP_AUDIENCIA=/projects/123/locations/us-central1/services/explorador \
  -e EXPLORADOR_EMAILS_PERMITIDOS=tu@gmail.com explorador
```

Fuera de Cloud Run toda solicitud responde 403 porque no hay JWT de IAP ni servidor de metadatos: sirve para comprobar que arranca y que niega el acceso. Para usar el explorador en tu equipo, sigue con `python explorador/servidor.py`.
