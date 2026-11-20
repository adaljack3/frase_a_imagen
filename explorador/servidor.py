"""Explorador web local, de solo lectura, para imágenes y metadatos del proyecto.

Uso desde la raíz del repositorio:
    python explorador/servidor.py

Solo escucha en 127.0.0.1. Usa el .env del repositorio y la sesión de gcloud;
no necesita llaves de cuenta de servicio ni paquetes de Python adicionales.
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


class ErrorExterno(Exception):
    """Error de autenticación o de una API remota, apto para mostrar al usuario."""


def leer_env(ruta: Path) -> dict[str, str]:
    if not ruta.is_file():
        raise ValueError(f"No se encontró {ruta}. Crea el archivo a partir de .env.example.")
    valores = {}
    for linea in ruta.read_text(encoding="utf-8-sig").splitlines():
        linea = linea.strip()
        if linea and not linea.startswith("#") and "=" in linea:
            clave, valor = linea.split("=", 1)
            valores[clave.strip()] = valor.strip()
    obligatorias = (
        "GOOGLE_CLOUD_PROJECT_ID",
        "GCS_BUCKET",
        "GCS_PREFIJO_IMAGENES",
        "FIRESTORE_DATABASE",
        "FIRESTORE_COLECCION_FRASES",
        "FIRESTORE_COLECCION_IMAGENES",
        "FIRESTORE_SUBCOLECCION_PUBLICACIONES",
    )
    faltantes = [clave for clave in obligatorias if not valores.get(clave)]
    if faltantes:
        raise ValueError("Faltan variables en .env: " + ", ".join(faltantes))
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


class Repositorio:
    def __init__(self, env: dict[str, str]):
        self.env = env
        self._token = ""
        self._token_hasta = 0.0
        self._token_lock = threading.Lock()
        self._catalogo = None
        self._catalogo_hasta = 0.0
        self._catalogo_lock = threading.Lock()
        proyecto = urllib.parse.quote(env["GOOGLE_CLOUD_PROJECT_ID"], safe="")
        base = urllib.parse.quote(env["FIRESTORE_DATABASE"], safe="")
        self.firestore_url = f"https://firestore.googleapis.com/v1/projects/{proyecto}/databases/{base}/documents"

    def token(self, forzar: bool = False) -> str:
        with self._token_lock:
            if not forzar and self._token and time.monotonic() < self._token_hasta:
                return self._token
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
            self._catalogo = {
                "imagenes": imagenes,
                "total": len(imagenes),
                "incompleto": imagenes_incompletas or frases_incompletas,
                "actualizado": int(time.time()),
            }
            self._catalogo_hasta = time.monotonic() + TIEMPO_CACHE
            return self._catalogo

    def detalle(self, imagen_id: str) -> dict | None:
        coleccion = self.env["FIRESTORE_COLECCION_IMAGENES"]
        imagen = self.documento(f"{coleccion}/{imagen_id}")
        if imagen is None:
            return None
        frase_id = imagen.get("frase_id")
        imagen["frase"] = self.documento(f"{self.env['FIRESTORE_COLECCION_FRASES']}/{frase_id}") if frase_id and ID_VALIDO.fullmatch(frase_id) else None
        publicaciones, _ = self.listar(f"{coleccion}/{imagen_id}/{self.env['FIRESTORE_SUBCOLECCION_PUBLICACIONES']}")
        imagen["publicaciones"] = sorted(publicaciones, key=lambda p: p.get("red") or p["id"])
        return imagen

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


class Manejador(BaseHTTPRequestHandler):
    repositorio: Repositorio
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
        coleccion = self.repositorio.env["FIRESTORE_COLECCION_IMAGENES"]
        imagen = self.repositorio.documento(f"{coleccion}/{imagen_id}")
        if imagen is None:
            self.enviar({"error": "Imagen no encontrada."}, codigo=404)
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

    def do_GET(self):
        host = self.headers.get("Host", "").split(":", 1)[0].lower()
        if host not in ("127.0.0.1", "localhost"):
            self.enviar({"error": "Solo se permite el acceso local."}, codigo=403)
            return
        ruta = urllib.parse.urlsplit(self.path)
        partes = ruta.path.strip("/").split("/")
        try:
            if ruta.path in ("/", "/index.html"):
                self.archivo_estatico("index.html", "text/html; charset=utf-8")
            elif ruta.path == "/styles.css":
                self.archivo_estatico("styles.css", "text/css; charset=utf-8")
            elif ruta.path == "/app.js":
                self.archivo_estatico("app.js", "text/javascript; charset=utf-8")
            elif ruta.path == "/api/catalogo":
                parametros = urllib.parse.parse_qs(ruta.query)
                self.enviar(self.repositorio.catalogo(recargar=parametros.get("recargar") == ["1"]))
            elif len(partes) == 3 and partes[:2] == ["api", "imagenes"] and ID_VALIDO.fullmatch(partes[2]):
                detalle = self.repositorio.detalle(partes[2])
                self.enviar(detalle if detalle else {"error": "Imagen no encontrada."}, codigo=200 if detalle else 404)
            elif len(partes) == 5 and partes[:2] == ["api", "imagenes"] and partes[3] == "archivos" and ID_VALIDO.fullmatch(partes[2]) and FORMATO_VALIDO.fullmatch(partes[4]):
                parametros = urllib.parse.parse_qs(ruta.query)
                self.imagen(partes[2], partes[4], descargar=parametros.get("descargar") == ["1"])
            else:
                self.enviar({"error": "Ruta no encontrada."}, codigo=404)
        except ErrorExterno as exc:
            self.enviar({"error": str(exc)}, codigo=502)
        except (OSError, json.JSONDecodeError, KeyError, ValueError) as exc:
            self.log_message("Error interno: %s", exc)
            self.enviar({"error": "No se pudieron cargar los datos. Revisa la consola del servidor."}, codigo=500)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env", type=Path, default=RAIZ / ".env", help="Ruta del archivo .env")
    parser.add_argument("--puerto", type=int, default=8765, help="Puerto local (por defecto: 8765)")
    argumentos = parser.parse_args()
    if not 1 <= argumentos.puerto <= 65535:
        parser.error("El puerto debe estar entre 1 y 65535.")
    try:
        repositorio = Repositorio(leer_env(argumentos.env))
    except ValueError as exc:
        parser.error(str(exc))
    Manejador.repositorio = repositorio
    try:
        servidor = ThreadingHTTPServer(("127.0.0.1", argumentos.puerto), Manejador)
    except OSError as exc:
        parser.error(f"No se pudo iniciar el servidor: {exc}")
    print(f"Explorador disponible en http://127.0.0.1:{argumentos.puerto}", flush=True)
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        servidor.server_close()


if __name__ == "__main__":
    main()
