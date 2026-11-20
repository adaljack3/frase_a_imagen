"""Comprobaciones del lector REST y de los límites del proxy de imágenes."""

import importlib.util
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


if __name__ == "__main__":
    unittest.main()
