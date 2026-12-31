"""Comprobaciones del lector REST y de los límites del proxy de imágenes."""

import importlib.util
import time
import unittest
from pathlib import Path
from unittest.mock import patch


RUTA = Path(__file__).resolve().parents[1] / "explorador" / "servidor.py"
ESPECIFICACION = importlib.util.spec_from_file_location("servidor_explorador", RUTA)
modulo = importlib.util.module_from_spec(ESPECIFICACION)
ESPECIFICACION.loader.exec_module(modulo)


def entorno():
    return {
        "GOOGLE_CLOUD_PROJECT_ID": "proyecto-prueba",
        "GCS_BUCKET": "bucket-prueba",
        "GCS_PREFIJO_IMAGENES": "imagenes/",
        "FIRESTORE_DATABASE": "(default)",
        "FIRESTORE_COLECCION_FRASES": "frases",
        "FIRESTORE_COLECCION_IMAGENES": "imagenes",
        "FIRESTORE_SUBCOLECCION_PUBLICACIONES": "publicaciones",
    }


class ExploradorTests(unittest.TestCase):
    def test_convierte_tipos_anidados_de_firestore(self):
        documento = {
            "name": "projects/p/databases/(default)/documents/imagenes/ABC123",
            "fields": {
                "imagen_id": {"stringValue": "ABC123"},
                "creada": {"timestampValue": "2026-11-20T12:00:00Z"},
                "prueba": {"booleanValue": True},
                "variantes": {"mapValue": {"fields": {
                    "4x5": {"mapValue": {"fields": {
                        "ancho": {"integerValue": "1080"},
                        "bytes": {"integerValue": "325000"},
                    }}},
                }}},
                "redes": {"arrayValue": {"values": [{"stringValue": "instagram"}]}},
            },
        }
        datos = modulo.convertir_documento(documento)
        self.assertEqual(datos["id"], "ABC123")
        self.assertEqual(datos["variantes"]["4x5"]["ancho"], 1080)
        self.assertEqual(datos["redes"], ["instagram"])
        self.assertTrue(datos["prueba"])
        self.assertEqual(datos["creada"], "2026-11-20T12:00:00Z")

    def test_proxy_acepta_solo_archivo_de_imagen_en_bucket_configurado(self):
        repo = modulo.Repositorio(entorno())
        imagen = {
            "imagen_id": "ABC123",
            "variantes": {"4x5": {
                "uri": "gs://bucket-prueba/imagenes/ABC123/4x5_1080x1350.jpg",
                "mime": "image/jpeg",
            }},
        }
        self.assertEqual(repo.uri_archivo(imagen, "4x5"),
                         ("imagenes/ABC123/4x5_1080x1350.jpg", "image/jpeg"))
        for uri in (
            "gs://otro-bucket/imagenes/ABC123/4x5_1080x1350.jpg",
            "gs://bucket-prueba/imagenes/OTRA/4x5_1080x1350.jpg",
            "https://bucket-prueba/imagenes/ABC123/4x5_1080x1350.jpg",
        ):
            imagen["variantes"]["4x5"]["uri"] = uri
            with self.subTest(uri=uri), self.assertRaises(ValueError):
                repo.uri_archivo(imagen, "4x5")

    def test_catalogo_enlaza_frases_ordena_y_usa_cache(self):
        repo = modulo.Repositorio(entorno())
        imagenes = [
            {"id": "A", "imagen_id": "A", "frase_id": "F", "creada": "2026-11-19T00:00:00Z"},
            {"id": "B", "imagen_id": "B", "frase_id": "F", "creada": "2026-11-20T00:00:00Z"},
        ]
        frases = [{"id": "F", "frase_id": "F", "texto": "Una frase"}]
        def listar(ruta):
            return (imagenes, False) if ruta == "imagenes" else (frases, False)
        with patch.object(repo, "listar", side_effect=listar) as lector:
            primero = repo.catalogo()
            segundo = repo.catalogo()
        self.assertIs(primero, segundo)
        self.assertEqual(lector.call_count, 2)
        self.assertEqual([imagen["id"] for imagen in primero["imagenes"]], ["B", "A"])
        self.assertEqual(primero["imagenes"][0]["frase"]["texto"], "Una frase")


    def test_config_nube_combina_env_montado_y_variables(self):
        import tempfile
        with tempfile.TemporaryDirectory() as carpeta:
            ruta = Path(carpeta) / ".env"
            lineas = [f"{k}={v}" for k, v in entorno().items()]
            lineas += ["EXPLORADOR_EMAILS_PERMITIDOS=viejo@example.com", "EXPLORADOR_EMAILS_PERMITIDOS=yo@example.com",
                       "IAP_OAUTH_CLIENT_SECRET=secreto"]
            ruta.write_text("\ufeff" + "\r\n".join(lineas) + "\r\n", encoding="utf-8")
            valores = modulo.leer_config_nube(ruta, {"EXPLORADOR_IAP_AUDIENCIA": "/projects/1/locations/r/services/s", "GCS_BUCKET": ""})
        self.assertEqual(valores["GCS_BUCKET"], "bucket-prueba")
        self.assertEqual(valores["EXPLORADOR_EMAILS_PERMITIDOS"], "yo@example.com")
        self.assertEqual(valores["EXPLORADOR_IAP_AUDIENCIA"], "/projects/1/locations/r/services/s")
        sin_archivo = modulo.leer_config_nube(Path("/no/existe/.env"), entorno())
        self.assertEqual(sin_archivo["GCS_BUCKET"], "bucket-prueba")

    def test_ruta_segura_solo_acepta_repo_y_secretos(self):
        self.assertEqual(modulo.ruta_segura(modulo.RAIZ / ".env"), modulo.RAIZ / ".env")
        self.assertEqual(modulo.ruta_segura(Path("/secretos/.env")), Path("/secretos/.env"))
        for ruta in ("/etc/passwd", f"{modulo.RAIZ}/../otro/.env", "/secretosX/.env", f"{modulo.RAIZ}X/.env"):
            with self.subTest(ruta=ruta), self.assertRaises(ValueError):
                modulo.ruta_segura(Path(ruta))

    def test_lee_config_de_variables_de_entorno(self):
        valores = modulo.leer_entorno_proceso({**entorno(), "OTRA": "x"})
        self.assertEqual(valores["GCS_BUCKET"], "bucket-prueba")
        self.assertNotIn("OTRA", valores)
        with self.assertRaises(ValueError):
            modulo.leer_entorno_proceso({})


try:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from google.auth import crypt, jwt
except ImportError:  # google-auth y cryptography solo hacen falta en modo nube.
    jwt = None


@unittest.skipIf(jwt is None, "requiere google-auth y cryptography (requirements-nube.txt)")
class VerificadorIAPTests(unittest.TestCase):
    AUDIENCIA = "/projects/123456/locations/us-central1/services/explorador"

    def setUp(self):
        privada = ec.generate_private_key(ec.SECP256R1())
        pem_privada = privada.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
        pem_publica = privada.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
        self.firmante = crypt.ES256Signer.from_string(pem_privada, key_id="llave1")
        self.verificador = modulo.VerificadorIAP(self.AUDIENCIA, "Yo@Example.com, otra@example.com")
        self.verificador._llaves = {"llave1": pem_publica.decode()}
        self.verificador._llaves_hasta = time.monotonic() + 3600

    def token(self, **cambios):
        ahora = int(time.time())
        datos = {"iss": modulo.EMISOR_IAP, "aud": self.AUDIENCIA, "email": "yo@example.com",
                 "sub": "accounts.google.com:1", "iat": ahora, "exp": ahora + 600, **cambios}
        return jwt.encode(self.firmante, datos).decode()

    def test_acepta_token_valido_de_email_permitido(self):
        self.assertEqual(self.verificador.email(self.token()), "yo@example.com")

    def test_rechaza_tokens_invalidos(self):
        casos = {
            "vacío": "",
            "basura": "abc.def.ghi",
            "otro email": self.token(email="intruso@example.com"),
            "otra audiencia": self.token(aud="/projects/1/locations/us-central1/services/otro"),
            "otro emisor": self.token(iss="https://accounts.google.com"),
            "vencido": self.token(iat=int(time.time()) - 3600, exp=int(time.time()) - 1800),
        }
        for nombre, token in casos.items():
            with self.subTest(nombre), self.assertRaises(PermissionError):
                self.verificador.email(token)

    def test_rechaza_firma_de_otra_llave(self):
        ajena = ec.generate_private_key(ec.SECP256R1()).private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
        self.firmante = crypt.ES256Signer.from_string(ajena, key_id="llave1")
        token = self.token()
        with self.assertRaises(PermissionError):
            self.verificador.email(token)

    def test_exige_audiencia_y_lista_blanca(self):
        with self.assertRaises(ValueError):
            modulo.VerificadorIAP("", "yo@example.com")
        with self.assertRaises(ValueError):
            modulo.VerificadorIAP(self.AUDIENCIA, " , ")


class SesionTests(unittest.TestCase):
    def consultar(self, verificador):
        import http.client
        import threading
        modulo.Manejador.repositorio = modulo.Repositorio(entorno())
        modulo.Manejador.verificador = verificador
        servidor = modulo.ThreadingHTTPServer(("127.0.0.1", 0), modulo.Manejador)
        hilo = threading.Thread(target=servidor.serve_forever, daemon=True)
        hilo.start()
        try:
            conexion = http.client.HTTPConnection("127.0.0.1", servidor.server_address[1], timeout=5)
            conexion.request("GET", "/api/sesion", headers={"Host": "localhost", "X-Goog-IAP-JWT-Assertion": "t"})
            respuesta = conexion.getresponse()
            import json
            return respuesta.status, json.loads(respuesta.read())
        finally:
            servidor.shutdown()
            servidor.server_close()
            modulo.Manejador.verificador = None

    def test_sesion_local_y_nube(self):
        self.assertEqual(self.consultar(None), (200, {"modo": "local", "email": ""}))

        class Verificador:
            def email(self, token):
                return "yo@example.com"
        self.assertEqual(self.consultar(Verificador()), (200, {"modo": "nube", "email": "yo@example.com"}))



class RepositorioFalso:
    """Repositorio en memoria para probar las rutas HTTP sin tocar GCP."""

    def catalogo(self, recargar=False):
        return {"imagenes": [], "recargar": recargar}

    def detalle(self, imagen_id):
        if imagen_id == "falla":
            raise KeyError(imagen_id)
        if imagen_id == "externo":
            raise modulo.ErrorExterno("externo")
        return None if imagen_id == "nada" else {"id": imagen_id}

    def cambiar_estado(self, ids, estado):
        errores = {"conflicto": ValueError("conflicto"), "externo": modulo.ErrorExterno("externo"), "disco": OSError("disco")}
        if ids[0] in errores:
            raise errores[ids[0]]
        return {"ids": ids, "estado": estado}


class RutasTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import threading
        modulo.Manejador.repositorio = RepositorioFalso()
        modulo.Manejador.verificador = None
        cls.log_original = modulo.Manejador.log_message
        modulo.Manejador.log_message = lambda *args, **kwargs: None
        cls.imagen_original = modulo.Manejador.imagen
        modulo.Manejador.imagen = lambda self, imagen_id, formato, descargar=False: self.enviar(
            {"imagen": imagen_id, "formato": formato, "descargar": descargar})
        cls.servidor = modulo.ThreadingHTTPServer(("127.0.0.1", 0), modulo.Manejador)
        cls.puerto = cls.servidor.server_address[1]
        threading.Thread(target=cls.servidor.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.servidor.shutdown()
        cls.servidor.server_close()
        modulo.Manejador.log_message = cls.log_original
        modulo.Manejador.imagen = cls.imagen_original

    def pedir(self, metodo, ruta, cuerpo=None, cabeceras=None):
        import http.client
        import json
        conexion = http.client.HTTPConnection("127.0.0.1", self.puerto, timeout=5)
        todas = {"Host": f"127.0.0.1:{self.puerto}", "Origin": f"http://127.0.0.1:{self.puerto}", "Content-Type": "application/json"}
        todas.update(cabeceras or {})
        conexion.request(metodo, ruta, body=cuerpo, headers=todas)
        respuesta = conexion.getresponse()
        datos = respuesta.read()
        conexion.close()
        if respuesta.getheader("Content-Type", "").startswith("application/json"):
            datos = json.loads(datos)
        return respuesta.status, datos

    def test_get_estaticos_y_api(self):
        import http.client
        estaticos = {"/": ("text/html", b"<!doctype html>"), "/index.html": ("text/html", b"<!doctype html>"),
                     "/styles.css": ("text/css", b":root"), "/app.js": ("text/javascript", b"use strict")}
        for ruta, (tipo, inicio) in estaticos.items():
            with self.subTest(ruta):
                conexion = http.client.HTTPConnection("127.0.0.1", self.puerto, timeout=5)
                conexion.request("GET", ruta, headers={"Host": f"127.0.0.1:{self.puerto}"})
                respuesta = conexion.getresponse()
                cuerpo = respuesta.read()
                conexion.close()
                self.assertEqual(respuesta.status, 200)
                self.assertTrue(respuesta.getheader("Content-Type").startswith(tipo))
                self.assertIn(inicio, cuerpo[:200])
        self.assertEqual(self.pedir("GET", "/api/catalogo?recargar=1"), (200, {"imagenes": [], "recargar": True}))
        self.assertEqual(self.pedir("GET", "/api/imagenes/abc"), (200, {"id": "abc"}))
        self.assertEqual(self.pedir("GET", "/api/imagenes/nada"), (404, {"error": "Imagen no encontrada."}))
        self.assertEqual(self.pedir("GET", "/api/imagenes/falla")[0], 500)
        self.assertEqual(self.pedir("GET", "/api/imagenes/externo"), (502, {"error": "externo"}))
        self.assertEqual(self.pedir("GET", "/api/imagenes/abc/archivos/4x5?descargar=1"),
                         (200, {"imagen": "abc", "formato": "4x5", "descargar": True}))
        for ruta in ("/otra", "/api/imagenes/a%20b", "/api/imagenes/abc/otra/4x5", "/api/imagenes/abc/archivos/.."):
            with self.subTest(ruta):
                self.assertEqual(self.pedir("GET", ruta), (404, {"error": "Ruta no encontrada."}))

    def test_post_cambia_estado_y_valida(self):
        ruta = "/api/imagenes/estado"
        self.assertEqual(self.pedir("POST", ruta, b'{"ids":["a","a","b"],"estado":"aprobada"}'),
                         (200, {"ids": ["a", "b"], "estado": "aprobada"}))
        casos = {
            b'{"ids":["a"],"estado":"malo"}': (400, "Estado no permitido."),
            b'{"ids":[],"estado":"aprobada"}': (400, "Envía entre 1 y 500 imágenes."),
            b'{"ids":["a b"],"estado":"aprobada"}': (400, "Hay un ID de imagen inválido."),
            b"no es json": (400, "Solicitud inválida."),
            b'{"ids":["conflicto"],"estado":"aprobada"}': (409, "conflicto"),
            b'{"ids":["externo"],"estado":"aprobada"}': (502, "externo"),
            b'{"ids":["disco"],"estado":"aprobada"}': (500, "No se pudo guardar el cambio. Revisa la consola del servidor."),
        }
        for cuerpo, (codigo, mensaje) in casos.items():
            with self.subTest(cuerpo):
                self.assertEqual(self.pedir("POST", ruta, cuerpo), (codigo, {"error": mensaje}))

    def test_post_rechaza_antes_de_leer(self):
        ruta = "/api/imagenes/estado"
        self.assertEqual(self.pedir("POST", ruta, b"{}", {"Origin": "https://otro.example"}), (403, {"error": "Origen no permitido."}))
        self.assertEqual(self.pedir("POST", "/otra", b"{}"), (404, {"error": "Ruta no encontrada."}))
        self.assertEqual(self.pedir("POST", ruta, b"{}", {"Content-Type": "text/plain"}), (415, {"error": "Se esperaba JSON."}))
        self.assertEqual(self.pedir("POST", ruta, b"{}", {"Content-Length": "abc"}), (400, {"error": "Solicitud inválida."}))


class ValidacionIdTests(unittest.TestCase):
    def test_detalle_rechaza_ids_que_cambian_la_ruta(self):
        repositorio = modulo.Repositorio(entorno())
        with patch.object(repositorio, "documento") as documento, patch.object(repositorio, "listar") as listar:
            for imagen_id in ("../frases/otro", "a/b", "", "x" * 129):
                with self.subTest(imagen_id=imagen_id):
                    self.assertIsNone(repositorio.detalle(imagen_id))
        documento.assert_not_called()
        listar.assert_not_called()

    def test_detalle_valido_consulta_imagen_frase_y_publicaciones(self):
        repositorio = modulo.Repositorio(entorno())
        documentos = {"imagenes/A1": {"frase_id": "F1"}, "frases/F1": {"texto": "Hola"}}
        publicaciones = [{"id": "p2", "red": "x"}, {"id": "p1", "red": "instagram"}]
        with patch.object(repositorio, "documento", side_effect=documentos.get), \
                patch.object(repositorio, "listar", return_value=(publicaciones, None)) as listar:
            detalle = repositorio.detalle("A1")
        self.assertEqual(detalle["frase"], {"texto": "Hola"})
        self.assertEqual([p["red"] for p in detalle["publicaciones"]], ["instagram", "x"])
        listar.assert_called_once_with("imagenes/A1/publicaciones")

    def test_archivo_rechaza_id_o_formato_invalido(self):
        class Falso:
            enviado = None
            repositorio = None

            def enviar(self, datos, codigo=200):
                self.enviado = (codigo, datos)
        for imagen_id, formato in (("../x", "4x5"), ("A1", "../x")):
            with self.subTest(imagen_id=imagen_id, formato=formato):
                falso = Falso()
                modulo.Manejador.imagen(falso, imagen_id, formato, False)
                self.assertEqual(falso.enviado, (404, {"error": "Imagen no encontrada."}))

    @unittest.skipIf(jwt is None, "requiere google-auth (requirements-nube.txt)")
    def test_rechaza_algoritmo_distinto_de_es256(self):
        verificador = modulo.VerificadorIAP("/projects/1/locations/r/services/s", "yo@example.com")
        with patch("google.auth.jwt.decode_header", return_value={"alg": "RS256"}), \
                self.assertRaisesRegex(PermissionError, modulo.TOKEN_IAP_INVALIDO):
            verificador.email("a.b.c")

    def test_validar_cambio_estado(self):
        self.assertEqual(modulo.validar_cambio_estado({"ids": ["a", "a"], "estado": "aprobada"}), (["a"], "aprobada"))
        for datos in (None, [], {"ids": ["a"]}, {"ids": "a", "estado": "aprobada"}, {"ids": ["../x"], "estado": "aprobada"}):
            with self.subTest(datos=datos), self.assertRaises(ValueError):
                modulo.validar_cambio_estado(datos)


class ArranqueTests(unittest.TestCase):
    def test_puerto_por_defecto_y_rango(self):
        import argparse
        parser = argparse.ArgumentParser()
        with patch.dict(modulo.os.environ, {"PORT": "9090"}):
            self.assertEqual(modulo.puerto_de(argparse.Namespace(puerto=None, nube=True), parser), 9090)
        self.assertEqual(modulo.puerto_de(argparse.Namespace(puerto=None, nube=False), parser), 8765)
        with patch.object(parser, "error", side_effect=SystemExit) as error, self.assertRaises(SystemExit):
            modulo.puerto_de(argparse.Namespace(puerto=70000, nube=False), parser)
        error.assert_called_once()

    def test_main_local_arranca_y_se_detiene(self):
        import tempfile
        with tempfile.NamedTemporaryFile("w", dir=modulo.RAIZ, suffix=".env", delete=False) as archivo:
            archivo.write("\n".join(f"{k}={v}" for k, v in entorno().items()))
        ruta = Path(archivo.name)

        class ServidorFalso:
            def __init__(self, direccion, manejador):
                self.direccion = direccion
                self.cerrado = False

            def serve_forever(self):
                raise KeyboardInterrupt

            def server_close(self):
                self.cerrado = True
        try:
            with patch.object(modulo.sys, "argv", ["servidor.py", "--env", str(ruta), "--puerto", "8123"]), \
                    patch.object(modulo, "ThreadingHTTPServer", ServidorFalso), patch("builtins.print") as imprimir:
                modulo.main()
            imprimir.assert_called_once_with("Explorador disponible en http://127.0.0.1:8123", flush=True)
            self.assertIsInstance(modulo.Manejador.repositorio, modulo.Repositorio)
        finally:
            ruta.unlink()

    def test_repositorio_nube_lee_env_del_repo(self):
        import tempfile
        variables = {**entorno(), "EXPLORADOR_IAP_AUDIENCIA": "/projects/1/locations/r/services/s",
                     "EXPLORADOR_EMAILS_PERMITIDOS": "yo@example.com"}
        with tempfile.NamedTemporaryFile("w", dir=modulo.RAIZ, suffix=".env", delete=False) as archivo:
            archivo.write("\n".join(f"{k}={v}" for k, v in variables.items()))
        ruta = Path(archivo.name)
        try:
            with patch("builtins.print"):
                repositorio = modulo.repositorio_nube(ruta)
            self.assertIsInstance(repositorio, modulo.Repositorio)
            self.assertIsInstance(modulo.Manejador.verificador, modulo.VerificadorIAP)
            with self.assertRaisesRegex(ValueError, "No se encontró"):
                modulo.repositorio_nube(modulo.RAIZ / "no-existe.env")
        finally:
            ruta.unlink()
            modulo.Manejador.verificador = None

if __name__ == "__main__":
    unittest.main()
