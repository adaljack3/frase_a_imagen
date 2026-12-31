"""Explorador web local para imágenes y metadatos del proyecto.

Solo permite una escritura: cambiar el campo `estado` de las imágenes
(`generada`, `aprobada` o `descartada`) desde la galería.

Uso local, desde la raíz del repositorio:
    python explorador/servidor.py

En modo local solo escucha en 127.0.0.1. Usa el .env del repositorio y la sesión
de gcloud; no necesita llaves de cuenta de servicio ni paquetes adicionales.

Modo nube (Cloud Run, ver docs/despliegue-cloud-run.md):
    python explorador/servidor.py --nube

Lee la configuración del .env que Cloud Run monta desde Secret Manager
(/secretos/.env) y de las variables de entorno, escucha en 0.0.0.0:$PORT,
obtiene el token de la cuenta de servicio del servidor de metadatos y solo
atiende solicitudes que traigan un JWT de Identity-Aware Proxy válido cuyo
email esté en EXPLORADOR_EMAILS_PERMITIDOS. Necesita google-auth y
cryptography (requirements-nube.txt).
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import os
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


RAIZ = Path(__file__).resolve().parent.parent
ESTATICOS = Path(__file__).resolve().parent
ID_VALIDO = re.compile(r"^[A-Za-z0-9_-]{1,128}$")
FORMATO_VALIDO = re.compile(r"^[A-Za-z0-9_-]{1,32}$")
MAX_DOCUMENTOS = 5000
TIEMPO_CACHE = 600
ESTADOS_IMAGEN = ("generada", "aprobada", "descartada")
MAX_CAMBIOS = 500
MAX_CUERPO = 64 * 1024
# Archivos estáticos del explorador: ruta pedida -> (archivo en explorador/, Content-Type).
ESTATICOS_PERMITIDOS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/styles.css": ("styles.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
}
OBLIGATORIAS = (
    "GOOGLE_CLOUD_PROJECT_ID",
    "GCS_BUCKET",
    "GCS_PREFIJO_IMAGENES",
    "FIRESTORE_DATABASE",
    "FIRESTORE_COLECCION_FRASES",
    "FIRESTORE_COLECCION_IMAGENES",
    "FIRESTORE_SUBCOLECCION_PUBLICACIONES",
)
OPCIONALES = ("FIRESTORE_DOC_CONFIG_FORMATOS",)
CLAVES_NUBE = ("EXPLORADOR_IAP_AUDIENCIA", "EXPLORADOR_EMAILS_PERMITIDOS")
# Donde el script de despliegue monta el .env guardado en Secret Manager.
ENV_NUBE_PREDETERMINADO = Path("/secretos/.env")
URL_TOKEN_METADATOS = "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token"
URL_LLAVES_IAP = "https://www.gstatic.com/iap/verify/public_key"
EMISOR_IAP = "https://cloud.google.com/iap"
CABECERA_JWT_IAP = "X-Goog-IAP-JWT-Assertion"
TOKEN_IAP_INVALIDO = "Token de IAP inválido."
IMAGEN_NO_ENCONTRADA = "Imagen no encontrada."
RUTA_NO_ENCONTRADA = "Ruta no encontrada."
# re.ASCII: \d solo acepta dígitos 0-9, como los números de proyecto de Google.
AUDIENCIA_CLOUD_RUN = re.compile(r"^/projects/\d+/locations/[a-z0-9-]+/services/[a-z0-9-]+$", re.ASCII)


class ErrorExterno(Exception):
    """Error de autenticación o de una API remota, apto para mostrar al usuario."""


def leer_archivo_env(ruta: Path) -> dict[str, str]:
    """Lee un archivo .env (CLAVE=valor por línea; si una clave se repite, gana la última)."""
    valores = {}
    for linea in ruta.read_text(encoding="utf-8-sig").splitlines():
        linea = linea.strip()
        if linea and not linea.startswith("#") and "=" in linea:
            clave, valor = linea.split("=", 1)
            valores[clave.strip()] = valor.strip()
    return valores


def ruta_segura(ruta: Path) -> Path:
    """Devuelve la ruta resuelta del .env solo si queda dentro del repo o de /secretos/.

    Evita leer archivos arbitrarios del sistema con --env o EXPLORADOR_ENV_ARCHIVO.
    """
    resuelta = Path(os.path.realpath(ruta))
    for base in (RAIZ, ENV_NUBE_PREDETERMINADO.parent):
        base_texto = os.path.realpath(base)
        if str(resuelta).startswith(base_texto.rstrip(os.sep) + os.sep):
            return resuelta
    raise ValueError(f"La ruta del .env debe estar dentro de {RAIZ} o de {ENV_NUBE_PREDETERMINADO.parent}: {ruta}")


def leer_env(ruta: Path) -> dict[str, str]:
    if not ruta.is_file():
        raise ValueError(f"No se encontró {ruta}. Crea el archivo a partir de .env.example.")
    return validar_config(leer_archivo_env(ruta), "en .env")


def leer_entorno_proceso(entorno: dict[str, str] | None = None) -> dict[str, str]:
    """Configuración solo desde variables de entorno, con las mismas claves del .env."""
    return leer_config_nube(None, entorno)


def leer_config_nube(ruta: Path | None, entorno: dict[str, str] | None = None) -> dict[str, str]:
    """Configuración en Cloud Run: el .env montado desde Secret Manager más las variables de entorno.

    Si `ruta` existe, se lee como el .env local. Las variables de entorno no vacías
    con las mismas claves tienen prioridad (por ejemplo, EXPLORADOR_IAP_AUDIENCIA,
    que calcula el script de despliegue).
    """
    entorno = os.environ if entorno is None else entorno
    valores = leer_archivo_env(ruta) if ruta is not None and ruta.is_file() else {}
    for clave in OBLIGATORIAS + OPCIONALES + CLAVES_NUBE:
        valor = entorno.get(clave, "").strip()
        if valor:
            valores[clave] = valor
    origen = f"(ni en {ruta} ni en las variables de entorno)" if ruta is not None else "en las variables de entorno"
    return validar_config(valores, origen)


def validar_config(valores: dict[str, str], origen: str) -> dict[str, str]:
    faltantes = [clave for clave in OBLIGATORIAS if not valores.get(clave)]
    if faltantes:
        raise ValueError(f"Faltan variables {origen}: " + ", ".join(faltantes))
    for clave in ("FIRESTORE_COLECCION_FRASES", "FIRESTORE_COLECCION_IMAGENES", "FIRESTORE_SUBCOLECCION_PUBLICACIONES"):
        if not ID_VALIDO.fullmatch(valores[clave]):
            raise ValueError(f"El valor de {clave} no es un nombre de colección válido.")
    return valores


def convertir_valor(valor: dict):
    """Convierte los tipos del JSON REST de Firestore a tipos JSON normales."""
    if "stringValue" in valor:
        return valor["stringValue"]
    if "integerValue" in valor:
        return int(valor["integerValue"])
    if "doubleValue" in valor:
        return float(valor["doubleValue"])
    if "booleanValue" in valor:
        return valor["booleanValue"]
    if "timestampValue" in valor:
        return valor["timestampValue"]
    if "arrayValue" in valor:
        return [convertir_valor(v) for v in valor["arrayValue"].get("values", [])]
    if "mapValue" in valor:
        return {k: convertir_valor(v) for k, v in valor["mapValue"].get("fields", {}).items()}
    if "nullValue" in valor:
        return None
    if "referenceValue" in valor:
        return valor["referenceValue"]
    return None


def convertir_documento(documento: dict) -> dict:
    datos = {k: convertir_valor(v) for k, v in documento.get("fields", {}).items()}
    datos.setdefault("id", documento["name"].rsplit("/", 1)[-1])
    return datos


class VerificadorIAP:
    """Verifica el JWT firmado que Identity-Aware Proxy agrega a cada solicitud.

    No confía en X-Goog-Authenticated-User-Email (se puede falsificar si alguien
    llega al servicio sin pasar por IAP): valida firma ES256, emisor, audiencia
    y vigencia, y compara el email del token con la lista blanca.
    """

    def __init__(self, audiencia: str, emails: str):
        if not AUDIENCIA_CLOUD_RUN.fullmatch(audiencia or ""):
            raise ValueError("EXPLORADOR_IAP_AUDIENCIA debe tener la forma /projects/NUMERO/locations/REGION/services/SERVICIO.")
        self.audiencia = audiencia
        self.emails = {e.strip().lower() for e in (emails or "").split(",") if e.strip()}
        if not self.emails:
            raise ValueError("EXPLORADOR_EMAILS_PERMITIDOS está vacío; nadie podría entrar.")
        self._llaves: dict[str, str] = {}
        self._llaves_hasta = 0.0
        self._lock = threading.Lock()

    def llaves(self, forzar: bool = False) -> dict[str, str]:
        with self._lock:
            if forzar or not self._llaves or time.monotonic() >= self._llaves_hasta:
                with urllib.request.urlopen(URL_LLAVES_IAP, timeout=10) as respuesta:
                    llaves = json.load(respuesta)
                if not isinstance(llaves, dict) or not llaves:
                    raise ErrorExterno("No se pudieron leer las llaves públicas de IAP.")
                self._llaves = llaves
                self._llaves_hasta = time.monotonic() + 3600
            return self._llaves

    def _decodificar(self, token: str, llaves: dict[str, str]) -> dict:
        from google.auth import jwt  # Solo hace falta en modo nube.
        return jwt.decode(token, certs=llaves, audience=self.audiencia, clock_skew_in_seconds=30)

    def email(self, token: str) -> str:
        """Devuelve el email autorizado o lanza PermissionError."""
        if not token or len(token) > 8192:
            raise PermissionError("Falta el token de IAP.")
        from google.auth import jwt
        try:
            cabecera = jwt.decode_header(token)
        except ValueError as exc:
            raise PermissionError(TOKEN_IAP_INVALIDO) from exc
        if cabecera.get("alg") != "ES256":
            raise PermissionError(TOKEN_IAP_INVALIDO)
        llaves = self.llaves()
        if cabecera.get("kid") not in llaves:
            llaves = self.llaves(forzar=True)  # IAP rota sus llaves.
        try:
            datos = self._decodificar(token, llaves)
        except (ValueError, KeyError) as exc:
            raise PermissionError(TOKEN_IAP_INVALIDO) from exc
        if datos.get("iss") != EMISOR_IAP:
            raise PermissionError(TOKEN_IAP_INVALIDO)
        email = str(datos.get("email") or "").lower()
        if email not in self.emails:
            raise PermissionError("Esta cuenta no tiene acceso al explorador.")
        return email


class Repositorio:
    def __init__(self, env: dict[str, str], *, nube: bool = False):
        self.env = env
        self.nube = nube
        self._token = ""
        self._token_hasta = 0.0
        self._token_lock = threading.Lock()
        self._catalogo = None
        self._catalogo_hasta = 0.0
        self._catalogo_lock = threading.Lock()
        proyecto = urllib.parse.quote(env["GOOGLE_CLOUD_PROJECT_ID"], safe="")
        base = urllib.parse.quote(env["FIRESTORE_DATABASE"], safe="")
        self.firestore_url = f"https://firestore.googleapis.com/v1/projects/{proyecto}/databases/{base}/documents"
        self.nombre_base = f"projects/{env['GOOGLE_CLOUD_PROJECT_ID']}/databases/{env['FIRESTORE_DATABASE']}/documents"

    def token(self, forzar: bool = False) -> str:
        with self._token_lock:
            if not forzar and self._token and time.monotonic() < self._token_hasta:
                return self._token
            if self.nube:
                return self._token_metadatos()
            comando = "gcloud auth print-access-token" if os.name == "nt" else ["gcloud", "auth", "print-access-token"]
            try:
                resultado = subprocess.run(
                    comando, shell=os.name == "nt", capture_output=True,
                    text=True, timeout=30, check=True,
                )
            except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
                raise ErrorExterno("No se pudo usar la sesión de gcloud. Ejecuta 'gcloud auth login' y vuelve a intentar.") from exc
            self._token = resultado.stdout.strip()
            if not self._token:
                raise ErrorExterno("gcloud no devolvió un token. Revisa tu sesión con 'gcloud auth login'.")
            self._token_hasta = time.monotonic() + 45 * 60
            return self._token

    def _token_metadatos(self) -> str:
        """Token de la cuenta de servicio de Cloud Run (se llama con _token_lock tomado)."""
        solicitud = urllib.request.Request(URL_TOKEN_METADATOS, headers={"Metadata-Flavor": "Google"})
        try:
            with urllib.request.urlopen(solicitud, timeout=10) as respuesta:
                datos = json.load(respuesta)
        except (OSError, json.JSONDecodeError) as exc:
            raise ErrorExterno("No se pudo obtener el token de la cuenta de servicio.") from exc
        self._token = str(datos.get("access_token") or "")
        if not self._token:
            raise ErrorExterno("El servidor de metadatos no devolvió un token.")
        vigencia = int(datos.get("expires_in") or 300)
        self._token_hasta = time.monotonic() + max(60, vigencia - 120)
        return self._token

    def abrir(self, url: str, *, cuerpo: bytes | None = None):
        """Abre una URL autenticada; refresca una vez el token si expiró."""
        for intento in range(2):
            cabeceras = {"Authorization": "Bearer " + self.token(forzar=bool(intento))}
            if cuerpo is not None:
                cabeceras["Content-Type"] = "application/json"
            solicitud = urllib.request.Request(url, data=cuerpo, headers=cabeceras)
            try:
                return urllib.request.urlopen(solicitud, timeout=30)
            except urllib.error.HTTPError as exc:
                if exc.code == 401 and intento == 0:
                    exc.close()
                    continue
                if exc.code == 404:
                    exc.close()
                    return None
                codigo = exc.code
                exc.close()
                raise ErrorExterno(f"El servicio remoto respondió HTTP {codigo}.") from exc
            except (urllib.error.URLError, TimeoutError) as exc:
                raise ErrorExterno("No se pudo conectar con Google Cloud. Comprueba tu conexión e inténtalo de nuevo.") from exc
        raise ErrorExterno("No se pudo renovar la sesión de gcloud.")

    def json(self, url: str) -> dict:
        respuesta = self.abrir(url)
        if respuesta is None:
            return {}
        with respuesta:
            return json.load(respuesta)

    def listar(self, ruta: str) -> tuple[list[dict], bool]:
        documentos = []
        pagina = ""
        while True:
            parametros = {"pageSize": "300"}
            if pagina:
                parametros["pageToken"] = pagina
            url = f"{self.firestore_url}/{ruta}?{urllib.parse.urlencode(parametros)}"
            respuesta = self.json(url)
            documentos.extend(convertir_documento(d) for d in respuesta.get("documents", []))
            pagina = respuesta.get("nextPageToken", "")
            if len(documentos) >= MAX_DOCUMENTOS:
                return documentos[:MAX_DOCUMENTOS], bool(pagina)
            if not pagina:
                return documentos, False

    def documento(self, ruta: str) -> dict | None:
        url = f"{self.firestore_url}/{ruta}"
        respuesta = self.json(url)
        return convertir_documento(respuesta) if respuesta else None

    def catalogo(self, recargar: bool = False) -> dict:
        with self._catalogo_lock:
            if not recargar and self._catalogo is not None and time.monotonic() < self._catalogo_hasta:
                return self._catalogo
            with ThreadPoolExecutor(max_workers=2) as tareas:
                futuro_imagenes = tareas.submit(self.listar, self.env["FIRESTORE_COLECCION_IMAGENES"])
                futuro_frases = tareas.submit(self.listar, self.env["FIRESTORE_COLECCION_FRASES"])
                imagenes, imagenes_incompletas = futuro_imagenes.result()
                frases, frases_incompletas = futuro_frases.result()
            por_id = {f.get("frase_id", f["id"]): f for f in frases}
            for imagen in imagenes:
                imagen["frase"] = por_id.get(imagen.get("frase_id"))
            imagenes.sort(key=lambda i: i.get("creada") or "", reverse=True)
            # Tabla red -> formato principal y alternativos (config/formatos_por_red), para el
            # indicador de redes de cada versión. Si no se puede leer, la galería sigue sin él.
            redes_formatos = {}
            ruta_config = self.env.get("FIRESTORE_DOC_CONFIG_FORMATOS", "")
            if re.fullmatch(r"[A-Za-z0-9_-]+/[A-Za-z0-9_-]+", ruta_config):
                try:
                    redes_formatos = (self.documento(ruta_config) or {}).get("redes") or {}
                except (ErrorExterno, OSError, json.JSONDecodeError):
                    redes_formatos = {}
            self._catalogo = {
                "imagenes": imagenes,
                "redes_formatos": redes_formatos,
                "total": len(imagenes),
                "incompleto": imagenes_incompletas or frases_incompletas,
                "actualizado": int(time.time()),
            }
            self._catalogo_hasta = time.monotonic() + TIEMPO_CACHE
            return self._catalogo

    def detalle(self, imagen_id: str) -> dict | None:
        # El ID llega de la URL: sin esta validación podría cambiar la ruta de Firestore (p. ej. "../otra/doc").
        if not ID_VALIDO.fullmatch(imagen_id):
            return None
        coleccion = self.env["FIRESTORE_COLECCION_IMAGENES"]
        imagen = self.documento(f"{coleccion}/{imagen_id}")
        if imagen is None:
            return None
        frase_id = imagen.get("frase_id")
        imagen["frase"] = self.documento(f"{self.env['FIRESTORE_COLECCION_FRASES']}/{frase_id}") if frase_id and ID_VALIDO.fullmatch(frase_id) else None
        publicaciones, _ = self.listar(f"{coleccion}/{imagen_id}/{self.env['FIRESTORE_SUBCOLECCION_PUBLICACIONES']}")
        imagen["publicaciones"] = sorted(publicaciones, key=lambda p: p.get("red") or p["id"])
        return imagen

    def cambiar_estado(self, ids: list[str], estado: str) -> dict:
        """Cambia `estado` y `actualizada` de varias imágenes en una sola escritura atómica."""
        coleccion = self.env["FIRESTORE_COLECCION_IMAGENES"]
        escrituras = [{
            "update": {"name": f"{self.nombre_base}/{coleccion}/{imagen_id}", "fields": {"estado": {"stringValue": estado}}},
            "updateMask": {"fieldPaths": ["estado"]},
            "updateTransforms": [{"fieldPath": "actualizada", "setToServerValue": "REQUEST_TIME"}],
            "currentDocument": {"exists": True},
        } for imagen_id in ids]
        cuerpo = json.dumps({"writes": escrituras}).encode("utf-8")
        respuesta = self.abrir(f"{self.firestore_url}:commit", cuerpo=cuerpo)
        if respuesta is None:
            raise ValueError("Alguna de las imágenes ya no existe. Actualiza el catálogo y vuelve a intentar.")
        with respuesta:
            resultado = json.load(respuesta)
        actualizada = resultado.get("commitTime", "")
        with self._catalogo_lock:
            if self._catalogo is not None:
                cambiadas = set(ids)
                for imagen in self._catalogo["imagenes"]:
                    if imagen.get("imagen_id", imagen.get("id")) in cambiadas or imagen.get("id") in cambiadas:
                        imagen["estado"] = estado
                        if actualizada:
                            imagen["actualizada"] = actualizada
        return {"ids": ids, "estado": estado, "actualizada": actualizada}

    def uri_archivo(self, imagen: dict, formato: str) -> tuple[str, str]:
        info = imagen.get("maestra") if formato == "maestra" else (imagen.get("variantes") or {}).get(formato)
        if not isinstance(info, dict) or not isinstance(info.get("uri"), str):
            raise ValueError("La variante solicitada no existe.")
        uri = urllib.parse.urlsplit(info["uri"])
        prefijo = self.env["GCS_PREFIJO_IMAGENES"].strip("/") + "/" + imagen["imagen_id"] + "/"
        objeto = uri.path.lstrip("/")
        if uri.scheme != "gs" or uri.netloc != self.env["GCS_BUCKET"] or not objeto.startswith(prefijo) or not objeto[len(prefijo):] or uri.query or uri.fragment:
            raise ValueError("La ruta del archivo no coincide con el bucket configurado.")
        return objeto, info.get("mime") or mimetypes.guess_type(objeto)[0] or "application/octet-stream"

    def abrir_archivo(self, objeto: str):
        bucket = urllib.parse.quote(self.env["GCS_BUCKET"], safe="")
        nombre = urllib.parse.quote(objeto, safe="")
        return self.abrir(f"https://storage.googleapis.com/storage/v1/b/{bucket}/o/{nombre}?alt=media")


def validar_cambio_estado(datos) -> tuple[list[str], str]:
    """Valida el cuerpo de /api/imagenes/estado y devuelve (ids sin repetir, estado); lanza ValueError si no sirve."""
    ids = datos.get("ids") if isinstance(datos, dict) else None
    estado = datos.get("estado") if isinstance(datos, dict) else None
    if estado not in ESTADOS_IMAGEN:
        raise ValueError("Estado no permitido.")
    if not isinstance(ids, list) or not ids or len(ids) > MAX_CAMBIOS:
        raise ValueError(f"Envía entre 1 y {MAX_CAMBIOS} imágenes.")
    ids = list(dict.fromkeys(ids))
    if not all(isinstance(i, str) and ID_VALIDO.fullmatch(i) for i in ids):
        raise ValueError("Hay un ID de imagen inválido.")
    return ids, estado


class Manejador(BaseHTTPRequestHandler):
    repositorio: Repositorio
    verificador: VerificadorIAP | None = None
    usuario = ""
    protocol_version = "HTTP/1.1"

    def log_message(self, formato, *args):
        print(f"[{self.log_date_time_string()}] {formato % args}", file=sys.stderr)

    def cabeceras(self, tipo: str, longitud: int, *, cache: str = "no-store", codigo: int = 200, extra: dict | None = None):
        self.send_response(codigo)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(longitud))
        self.send_header("Cache-Control", cache)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'none'")
        if extra:
            for clave, valor in extra.items():
                self.send_header(clave, valor)
        self.end_headers()

    def enviar(self, datos, *, codigo: int = 200):
        cuerpo = json.dumps(datos, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self.cabeceras("application/json; charset=utf-8", len(cuerpo), codigo=codigo)
        self.wfile.write(cuerpo)

    def archivo_estatico(self, nombre: str, tipo: str):
        contenido = (ESTATICOS / nombre).read_bytes()
        self.cabeceras(tipo, len(contenido), cache="no-cache")
        self.wfile.write(contenido)

    def imagen(self, imagen_id: str, formato: str, descargar: bool):
        if not ID_VALIDO.fullmatch(imagen_id) or not FORMATO_VALIDO.fullmatch(formato):
            self.enviar({"error": IMAGEN_NO_ENCONTRADA}, codigo=404)
            return
        coleccion = self.repositorio.env["FIRESTORE_COLECCION_IMAGENES"]
        imagen = self.repositorio.documento(f"{coleccion}/{imagen_id}")
        if imagen is None:
            self.enviar({"error": IMAGEN_NO_ENCONTRADA}, codigo=404)
            return
        try:
            objeto, mime = self.repositorio.uri_archivo(imagen, formato)
        except ValueError as exc:
            self.enviar({"error": str(exc)}, codigo=404)
            return
        respuesta = self.repositorio.abrir_archivo(objeto)
        if respuesta is None:
            self.enviar({"error": "Archivo no encontrado en el bucket."}, codigo=404)
            return
        with respuesta:
            contenido = respuesta.read()
        extra = {}
        if descargar:
            extension = Path(objeto).suffix.lower()
            nombre = f"{imagen_id}_{formato}{extension}"
            extra["Content-Disposition"] = f'attachment; filename="{nombre}"'
        self.cabeceras(mime, len(contenido), cache="private, max-age=300", extra=extra)
        self.wfile.write(contenido)

    def acceso_permitido(self) -> bool:
        if self.verificador is not None:
            try:
                self.usuario = self.verificador.email(self.headers.get(CABECERA_JWT_IAP, ""))
            except PermissionError as exc:
                self.enviar({"error": str(exc)}, codigo=403)
                return False
            except (ErrorExterno, OSError, json.JSONDecodeError) as exc:
                self.log_message("No se pudo verificar IAP: %s", exc)
                self.enviar({"error": "No se pudo verificar la sesión."}, codigo=503)
                return False
            return True
        host = self.headers.get("Host", "").split(":", 1)[0].lower()
        if host not in ("127.0.0.1", "localhost"):
            self.enviar({"error": "Solo se permite el acceso local."}, codigo=403)
            return False
        return True

    def origen_permitido(self) -> bool:
        origen = urllib.parse.urlsplit(self.headers.get("Origin", ""))
        if self.verificador is not None:
            host = self.headers.get("Host", "").lower()
            return origen.scheme == "https" and bool(host) and origen.netloc.lower() == host
        return origen.hostname in ("127.0.0.1", "localhost") and origen.port == self.server.server_address[1]

    def do_POST(self):
        if not self.acceso_permitido():
            return
        error = self.error_previo_post()
        if error:
            self.enviar({"error": error[0]}, codigo=error[1])
            return
        try:
            ids, estado = validar_cambio_estado(json.loads(self.rfile.read(self.longitud_cuerpo())))
        except ValueError as exc:
            # JSONDecodeError y UnicodeDecodeError también son ValueError.
            self.enviar({"error": str(exc) if not isinstance(exc, json.JSONDecodeError) else "Solicitud inválida."}, codigo=400)
            return
        self.guardar_estado(ids, estado)

    def longitud_cuerpo(self) -> int:
        """Content-Length como entero, o -1 si no es un número."""
        try:
            return int(self.headers.get("Content-Length", "0"))
        except ValueError:
            return -1

    def error_previo_post(self) -> tuple[str, int] | None:
        """Revisa origen, ruta, tipo y tamaño antes de leer el cuerpo; devuelve (mensaje, código) si falla."""
        if not self.origen_permitido():
            return "Origen no permitido.", 403
        if urllib.parse.urlsplit(self.path).path != "/api/imagenes/estado":
            return RUTA_NO_ENCONTRADA, 404
        if not self.headers.get("Content-Type", "").startswith("application/json"):
            return "Se esperaba JSON.", 415
        if not 0 < self.longitud_cuerpo() <= MAX_CUERPO:
            return "Solicitud inválida.", 400
        return None

    def guardar_estado(self, ids: list[str], estado: str):
        try:
            resultado = self.repositorio.cambiar_estado(ids, estado)
            self.log_message("Estado '%s' aplicado a %d imagen(es)%s", estado, len(ids), f" por {self.usuario}" if self.usuario else "")
            self.enviar(resultado)
        except ErrorExterno as exc:
            self.enviar({"error": str(exc)}, codigo=502)
        except ValueError as exc:
            self.enviar({"error": str(exc)}, codigo=409)
        except OSError as exc:
            self.log_message("Error interno: %s", exc)
            self.enviar({"error": "No se pudo guardar el cambio. Revisa la consola del servidor."}, codigo=500)

    def do_GET(self):
        if not self.acceso_permitido():
            return
        ruta = urllib.parse.urlsplit(self.path)
        try:
            self.responder_get(ruta)
        except ErrorExterno as exc:
            self.enviar({"error": str(exc)}, codigo=502)
        except (OSError, KeyError, ValueError) as exc:
            # JSONDecodeError es ValueError.
            self.log_message("Error interno: %s", exc)
            self.enviar({"error": "No se pudieron cargar los datos. Revisa la consola del servidor."}, codigo=500)

    def responder_get(self, ruta: urllib.parse.SplitResult):
        if ruta.path in ESTATICOS_PERMITIDOS:
            self.archivo_estatico(*ESTATICOS_PERMITIDOS[ruta.path])
        elif ruta.path == "/api/sesion":
            self.enviar({"modo": "nube" if self.verificador is not None else "local", "email": self.usuario})
        elif ruta.path == "/api/catalogo":
            parametros = urllib.parse.parse_qs(ruta.query)
            self.enviar(self.repositorio.catalogo(recargar=parametros.get("recargar") == ["1"]))
        else:
            self.responder_imagen(ruta)

    def responder_imagen(self, ruta: urllib.parse.SplitResult):
        """/api/imagenes/<id> (detalle) y /api/imagenes/<id>/archivos/<formato> (archivo)."""
        partes = ruta.path.strip("/").split("/")
        if len(partes) not in (3, 5) or partes[:2] != ["api", "imagenes"] or not ID_VALIDO.fullmatch(partes[2]):
            self.enviar({"error": RUTA_NO_ENCONTRADA}, codigo=404)
            return
        imagen_id = partes[2]
        if len(partes) == 3:
            detalle = self.repositorio.detalle(imagen_id)
            self.enviar(detalle if detalle else {"error": IMAGEN_NO_ENCONTRADA}, codigo=200 if detalle else 404)
        elif partes[3] == "archivos" and FORMATO_VALIDO.fullmatch(partes[4]):
            parametros = urllib.parse.parse_qs(ruta.query)
            self.imagen(imagen_id, partes[4], descargar=parametros.get("descargar") == ["1"])
        else:
            self.enviar({"error": RUTA_NO_ENCONTRADA}, codigo=404)


def puerto_de(argumentos, parser) -> int:
    """Puerto pedido, o el de por defecto (local: 8765; nube: $PORT o 8080)."""
    puerto = argumentos.puerto
    if puerto is None:
        puerto = int(os.environ.get("PORT", "8080")) if argumentos.nube else 8765
    if not 1 <= puerto <= 65535:
        parser.error("El puerto debe estar entre 1 y 65535.")
    return puerto


def repositorio_nube(ruta_pedida: Path | None) -> "Repositorio":
    """Lee la configuración de Cloud Run, prepara el verificador de IAP y devuelve el repositorio."""
    ruta_env = ruta_segura(ruta_pedida or Path(os.environ.get("EXPLORADOR_ENV_ARCHIVO") or ENV_NUBE_PREDETERMINADO))
    if (ruta_pedida or os.environ.get("EXPLORADOR_ENV_ARCHIVO")) and not ruta_env.is_file():
        raise ValueError(f"No se encontró {ruta_env}.")
    config = leer_config_nube(ruta_env)
    print(f"Configuración: {ruta_env if ruta_env.is_file() else 'variables de entorno'}", flush=True)
    repositorio = Repositorio(config, nube=True)
    Manejador.verificador = VerificadorIAP(
        config.get("EXPLORADOR_IAP_AUDIENCIA", ""),
        config.get("EXPLORADOR_EMAILS_PERMITIDOS", ""),
    )
    return repositorio


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env", type=Path, default=None,
                        help="Ruta del .env (local: .env del repo; nube: $EXPLORADOR_ENV_ARCHIVO o /secretos/.env)")
    parser.add_argument("--puerto", type=int, default=None, help="Puerto (local: 8765; nube: $PORT o 8080)")
    parser.add_argument("--nube", action="store_true", help="Modo Cloud Run: variables de entorno, 0.0.0.0 y verificación de IAP")
    argumentos = parser.parse_args()
    argumentos.puerto = puerto_de(argumentos, parser)
    try:
        if argumentos.nube:
            repositorio = repositorio_nube(argumentos.env)
        else:
            repositorio = Repositorio(leer_env(ruta_segura(argumentos.env or RAIZ / ".env")))
    except ValueError as exc:
        parser.error(str(exc))
    Manejador.repositorio = repositorio
    host = "0.0.0.0" if argumentos.nube else "127.0.0.1"
    try:
        servidor = ThreadingHTTPServer((host, argumentos.puerto), Manejador)
    except OSError as exc:
        parser.error(f"No se pudo iniciar el servidor: {exc}")
    if argumentos.nube:
        print(f"Explorador en modo nube escuchando en el puerto {argumentos.puerto} (acceso solo vía IAP)", flush=True)
    else:
        print(f"Explorador disponible en http://127.0.0.1:{argumentos.puerto}", flush=True)
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        servidor.server_close()


if __name__ == "__main__":
    main()
