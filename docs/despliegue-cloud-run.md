# Explorador en Cloud Run con acceso solo para ti

El explorador (`explorador/`) puede vivir en Cloud Run en el mismo proyecto de GCP, con acceso solo para tu cuenta de Google. El login es el oficial de Google mediante **Identity-Aware Proxy (IAP)** activado directo en Cloud Run, sin balanceador de carga.

## Despliegue actual

Desplegado el 2026-11-22 con `despliegue/desplegar_cloud_run.ps1` desde Windows. Última publicación: 2026-11-22, con el botón **Cerrar sesión** (commit 67bb419).

| | |
|---|---|
| URL | https://explorador-e2lmljhgja-uc.a.run.app |
| URL alterna (mismo servicio) | https://explorador-293072078236.us-central1.run.app |
| Proyecto y región | El de `GOOGLE_CLOUD_PROJECT_ID` en `.env`, `us-central1` |
| Servicio de Cloud Run | `explorador` (escala a cero, 1 instancia máx., 256 MiB) |
| Acceso | IAP con cliente OAuth propio "IAP explorador"; solo las cuentas de `EXPLORADOR_EMAILS_PERMITIDOS` |
| Configuración | Secreto `explorador-env` en Secret Manager, montado en `/secretos/.env` |
| Imágenes | Artifact Registry `us-central1-docker.pkg.dev/<proyecto>/explorador/explorador` (se conservan las 2 más recientes) |
| Cuenta de servicio | `explorador-run@<proyecto>.iam.gserviceaccount.com` |

**Cerrar sesión:** en la nube, el encabezado muestra tu email y el botón **Cerrar sesión**, que abre `/?gcp-iap-mode=CLEAR_LOGIN_COOKIE`, la forma oficial de IAP para borrar su cookie de sesión. La próxima visita vuelve a pasar por el login de Google. Si tu navegador sigue con la sesión de Google abierta, Google puede volver a entrar sin pedir la contraseña; para pedirla siempre, cierra también la sesión de Google. En local, el botón no aparece.

La URL no cambia al publicar versiones nuevas: depende del proyecto, la región y el nombre del servicio. Para publicar cambios del código o del `.env`, haz `git pull` y vuelve a ejecutar el script.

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
4. **Cuenta de servicio propia** (`explorador-run`) sin llaves: `roles/datastore.user` en el proyecto (leer y cambiar `estado`), `roles/storage.objectViewer` solo en el bucket y `roles/secretmanager.secretAccessor` solo en el secreto `explorador-env`.
5. La imagen solo lleva `explorador/` y dos paquetes (`google-auth`, `cryptography`). No incluye `.env`, skills ni credenciales, y corre como usuario sin privilegios. El `.env` llega aparte, desde Secret Manager.

## Configuración: un solo `.env` en local y en la nube

El explorador lee siempre el mismo `.env` (plantilla en `.env.example`):

| | Local | Cloud Run |
|---|---|---|
| Comando | `python explorador/servidor.py` | `python explorador/servidor.py --nube` (lo pone el `Dockerfile`) |
| De dónde sale el `.env` | El archivo `.env` de la raíz del repo | El secreto `explorador-env` de Secret Manager, montado como archivo en `/secretos/.env` |
| Credenciales de Google | Tu sesión de `gcloud` | La cuenta de servicio `explorador-run` (servidor de metadatos) |
| Quién puede entrar | Solo `127.0.0.1` | Solo vía IAP, con un email de `EXPLORADOR_EMAILS_PERMITIDOS` |

En la nube, las variables de entorno con las mismas claves tienen prioridad sobre el archivo montado. El script solo pasa así `EXPLORADOR_IAP_AUDIENCIA`, que calcula con el número del proyecto. Otra ruta del archivo se indica con `--env` o `EXPLORADOR_ENV_ARCHIVO`.

Cada vez que ejecutas el script de despliegue, compara tu `.env` con la última versión del secreto y sube una versión nueva solo si cambió. Luego despliega con `:latest`, así que Cloud Run usa siempre lo último que subiste. Para cambiar un valor en la nube: edita tu `.env` local y vuelve a ejecutar el script.

El `.env` subido incluye `IAP_OAUTH_CLIENT_SECRET`. La app no lo usa, pero queda legible para la cuenta de servicio del explorador. Si prefieres que no esté ahí, quítalo del `.env` antes de desplegar: el script de PowerShell lo pide en pantalla cuando falta.

Para ver o bajar lo que hay en Secret Manager:

```powershell
gcloud secrets versions list explorador-env
gcloud secrets versions access latest --secret explorador-env --out-file env-nube.txt
```

## Costo estimado

Para uso personal (unas cuantas visitas al día) el costo esperado es **0 USD/mes**, porque todo cabe en la capa gratuita mensual:

| Servicio | Capa gratuita mensual | Uso esperado |
|---|---|---|
| Cloud Run (facturación por solicitud, `us-central1`) | 180,000 vCPU-s, 360,000 GiB-s, 2 millones de solicitudes | Unos cientos de vCPU-s |
| Salida de red de Cloud Run | 1 GiB a Norteamérica | Cada imagen de la galería pesa ~300 KB |
| Artifact Registry | 0.5 GB | ~0.1 GB (se conservan solo las 2 imágenes más recientes) |
| Cloud Build | 2,500 minutos de compilación | ~1 minuto por despliegue |
| Firestore | 50,000 lecturas al día | Igual que el explorador local (catálogo en caché 10 min) |
| Secret Manager | 6 versiones activas y 10,000 accesos | 1 secreto; se agrega una versión solo cuando cambia el `.env` |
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

Para dar acceso a más de una cuenta, sepáralas con comas. Si dejas `IAP_OAUTH_CLIENT_SECRET` vacío, el script de PowerShell lo pide sin mostrarlo. El `.env` no se sube a Cloud Build ni entra en la imagen (`.gcloudignore` lo deja fuera); va a Secret Manager, como se explica en "Configuración".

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

1. Habilita Cloud Run, Artifact Registry, Cloud Build, IAP y Secret Manager.
2. Crea el repositorio `explorador` en Artifact Registry con limpieza automática (2 imágenes).
3. Crea la cuenta de servicio `explorador-run` con los permisos mínimos.
4. Sube tu `.env` al secreto `explorador-env` (solo si cambió) y deja que la cuenta de servicio lo lea.
5. Construye la imagen con Cloud Build (no necesitas Docker local).
6. Despliega el servicio `explorador` con IAP, escala a cero y el `.env` montado en `/secretos/.env`.
7. Da `run.invoker` al agente de IAP y `iap.httpsResourceAccessor` a tu email.
8. Configura IAP con tu cliente OAuth.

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

Borrar el servicio no toca el bucket ni Firestore. El secreto se borra aparte con `gcloud secrets delete explorador-env`, y eso no se puede deshacer.

## Probar la imagen en local

Requiere Docker Desktop. En PowerShell, cambia los `\` del final de línea por `` ` ``.

```bash
docker build -t explorador .
docker run --rm -p 8080:8080 -v "$PWD/.env:/secretos/.env:ro" \
  -e EXPLORADOR_IAP_AUDIENCIA=/projects/123/locations/us-central1/services/explorador explorador
```

Fuera de Cloud Run toda solicitud responde 403 porque no hay JWT de IAP ni servidor de metadatos: sirve para comprobar que arranca y que niega el acceso. Para usar el explorador en tu equipo, sigue con `python explorador/servidor.py`.
