"""Sube una imagen generada para una frase al bucket y guarda sus metadatos en Firestore.

Uso:
    python -I subir_imagen.py <imagen> <config.json> [--env <ruta/.env>] [--variantes 16x9,1x1]
                              [--borrar-tambien <ruta> ...] [--conservar-local]

- Lee proyecto, bucket, prefijo y colecciones del .env del repo (no hay nombres fijos aquí).
- Sube la imagen original como `maestra.<ext>` y las variantes que salen recortando poco.
- Escribe `frases/{frase_id}` (sin pisar `creada` si ya existía) e `imagenes/{imagen_id}`.
- Verifica que cada archivo esté en el bucket con el mismo tamaño y que el documento exista.
- Solo si la verificación sale bien, borra los archivos locales: <imagen>, la carpeta de
  variantes y cada ruta de --borrar-tambien (por ejemplo, la descarga original en Descargas).
  Con --conservar-local no borra nada.
- Autenticación: `gcloud auth print-access-token` (la sesión de gcloud del usuario).
Imprime al final un JSON con frase_id, imagen_id y la carpeta del bucket.
"""
import argparse, hashlib, json, os, random, re, shutil, subprocess, sys, time, unicodedata
import urllib.error, urllib.request
from datetime import datetime, timezone
from PIL import Image

# Tamaño de cada formato (docs/almacenamiento-imagenes.md).
FORMATOS = {"3x4": (1080, 1440), "4x5": (1080, 1350), "1x1": (1080, 1080),
            "9x16": (1080, 1920), "16x9": (1280, 720)}
MAX_RECORTE = 0.10  # sin --variantes, solo se generan formatos que pierden <= 10 % del área


def leer_env(ruta):
    env = {}
    with open(ruta, encoding="utf-8-sig", errors="replace") as f:
        for linea in f:
            linea = linea.strip()
            if linea and not linea.startswith("#") and "=" in linea:
                k, v = linea.split("=", 1)
                env[k.strip()] = v.strip()
    return env


def frase_id(texto):
    """12 hex del SHA-256 del texto normalizado (minúsculas, sin acentos ni signos, espacios simples)."""
    t = unicodedata.normalize("NFKD", texto.lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    t = re.sub(r"[^a-z0-9 ]", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    return hashlib.sha256(t.encode("utf-8")).hexdigest()[:12]


def ulid():
    abc = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
    n = (int(time.time() * 1000) << 80) | random.getrandbits(80)
    return "".join(abc[(n >> (5 * i)) & 31] for i in reversed(range(26)))


def gcloud(*args):
    r = subprocess.run(["gcloud", *args], capture_output=True, text=True, shell=os.name == "nt")
    if r.returncode:
        raise SystemExit(f"gcloud {' '.join(args[:2])} falló:\n{r.stderr}")
    return r.stdout.strip()


def valor(v):
    if v is None: return {"nullValue": None}
    if isinstance(v, bool): return {"booleanValue": v}
    if isinstance(v, int): return {"integerValue": str(v)}
    if isinstance(v, datetime): return {"timestampValue": v.strftime("%Y-%m-%dT%H:%M:%S.%fZ")}
    if isinstance(v, str): return {"stringValue": v}
    if isinstance(v, list): return {"arrayValue": {"values": [valor(x) for x in v]}}
    if isinstance(v, dict): return {"mapValue": {"fields": {k: valor(x) for k, x in v.items()}}}
    raise TypeError(type(v))


class Firestore:
    def __init__(self, proyecto, base, token):
        self.url = f"https://firestore.googleapis.com/v1/projects/{proyecto}/databases/{base}/documents/"
        self.h = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

    def leer(self, ruta):
        try:
            with urllib.request.urlopen(urllib.request.Request(self.url + ruta, headers=self.h)) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            raise

    def escribir(self, ruta, datos):
        body = json.dumps({"fields": {k: valor(v) for k, v in datos.items()}}).encode()
        req = urllib.request.Request(self.url + ruta, data=body, method="PATCH", headers=self.h)
        with urllib.request.urlopen(req) as r:
            return json.load(r)["name"]


def recortar(im, ancho, alto):
    """Recorte centrado a la proporción ancho:alto y escala al tamaño final."""
    w, h = im.size
    if w / h > ancho / alto:
        nw = round(h * ancho / alto); x = (w - nw) // 2; caja = (x, 0, x + nw, h)
    else:
        nh = round(w * alto / ancho); y = (h - nh) // 2; caja = (0, y, w, y + nh)
    return im.crop(caja).convert("RGB").resize((ancho, alto), Image.LANCZOS)


def perdida(w, h, ancho, alto):
    a, b = w / h, ancho / alto
    return 1 - min(a, b) / max(a, b)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("imagen"); p.add_argument("config")
    p.add_argument("--env", default=".env")
    p.add_argument("--variantes", help="Lista separada por comas; por defecto, las que recortan <= 10 %")
    p.add_argument("--borrar-tambien", action="append", default=[], metavar="RUTA",
                   help="Otro archivo local a borrar tras verificar (p. ej. la descarga original)")
    p.add_argument("--conservar-local", action="store_true",
                   help="No borrar los archivos locales después de subir")
    a = p.parse_args()

    env = leer_env(a.env)
    proyecto = env["GOOGLE_CLOUD_PROJECT_ID"]
    bucket = env.get("GCS_BUCKET") or env["GCS_BUCKET_IMAGENES"]  # GCS_BUCKET_IMAGENES: nombre anterior
    prefijo = env.get("GCS_PREFIJO_IMAGENES", "imagenes/")
    col_frases = env.get("FIRESTORE_COLECCION_FRASES", "frases")
    col_imagenes = env.get("FIRESTORE_COLECCION_IMAGENES", "imagenes")
    base = env.get("FIRESTORE_DATABASE", "(default)")

    with open(a.config, encoding="utf-8") as f:
        cfg = json.load(f)

    ahora = datetime.now(timezone.utc)
    fid, iid = frase_id(cfg["texto"]), ulid()
    carpeta = f"gs://{bucket}/{prefijo}{iid}/"
    trabajo = os.path.join(os.path.dirname(os.path.abspath(a.config)), iid)
    os.makedirs(trabajo, exist_ok=True)

    im = Image.open(a.imagen)
    w, h = im.size
    ext = {"JPEG": ("jpg", "image/jpeg"), "PNG": ("png", "image/png"),
           "WEBP": ("webp", "image/webp")}[im.format]

    if a.variantes:
        elegidas = [v.strip() for v in a.variantes.split(",") if v.strip()]
    else:
        elegidas = [f for f, (fw, fh) in FORMATOS.items() if perdida(w, h, fw, fh) <= MAX_RECORTE]

    subir = [("maestra", a.imagen, f"maestra.{ext[0]}", w, h, ext[1])]
    for f in elegidas:
        fw, fh = FORMATOS[f]
        local = os.path.join(trabajo, f"{f}_{fw}x{fh}.jpg")
        recortar(im, fw, fh).save(local, "JPEG", quality=90)
        subir.append((f, local, os.path.basename(local), fw, fh, "image/jpeg"))
    im.close()  # en Windows, un archivo abierto no se puede borrar después

    info = {}
    for formato, local, nombre, aw, ah, mime in subir:
        uri = carpeta + nombre
        meta = f"frase_id={fid},imagen_id={iid},formato={formato}"
        if cfg.get("prueba"):
            meta += ",prueba=true"
        gcloud("storage", "cp", local, uri, f"--content-type={mime}", f"--custom-metadata={meta}")
        info[formato] = {"uri": uri, "ancho": aw, "alto": ah, "bytes": os.path.getsize(local), "mime": mime}

    fs = Firestore(proyecto, base, gcloud("auth", "print-access-token"))

    previa = fs.leer(f"{col_frases}/{fid}")
    creada = ahora
    if previa and "creada" in previa.get("fields", {}):
        creada = datetime.strptime(previa["fields"]["creada"]["timestampValue"][:19],
                                   "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
    frase = {"frase_id": fid, **cfg["frase"], "texto": cfg["texto"],
             "creada": creada, "actualizada": ahora}

    imagen = {
        "imagen_id": iid, "frase_id": fid, "bucket": bucket, "ruta_bucket": carpeta,
        "estado": "generada",
        "generador": {k: v for k, v in cfg["generador"].items() if v is not None},
        "maestra": info["maestra"],
        "variantes": {k: v for k, v in info.items() if k != "maestra"},
        "redes_pendientes": cfg.get("redes_pendientes", []), "redes_publicadas": [],
        "fechas_publicacion": {}, "creada": ahora, "actualizada": ahora,
    }
    if cfg.get("prueba"):
        imagen["prueba"] = True

    fs.escribir(f"{col_frases}/{fid}", frase)
    fs.escribir(f"{col_imagenes}/{iid}", imagen)

    # Verificación: el documento existe y cada archivo está en el bucket con el mismo tamaño.
    if not fs.leer(f"{col_imagenes}/{iid}"):
        raise SystemExit("El documento de la imagen no se encontró al releerlo; no se borra nada local")
    listado = gcloud("storage", "ls", "-l", carpeta)
    print(listado)
    en_bucket = {}
    for linea in listado.splitlines():
        partes = linea.split()
        if len(partes) == 3 and partes[2].startswith("gs://"):
            en_bucket[partes[2]] = int(partes[0])
    faltan = [d["uri"] for d in info.values() if en_bucket.get(d["uri"]) != d["bytes"]]
    if faltan:
        raise SystemExit(f"Verificación fallida, no se borra nada local. Revisar: {faltan}")

    borrados = []
    if not a.conservar_local:
        for ruta in [a.imagen, *a.borrar_tambien]:
            if os.path.isfile(ruta):
                os.remove(ruta)
                borrados.append(ruta)
        shutil.rmtree(trabajo, ignore_errors=True)
        borrados.append(trabajo)

    print(json.dumps({"frase_id": fid, "imagen_id": iid, "carpeta": carpeta,
                      "variantes": list(imagen["variantes"]), "borrados_local": borrados},
                     ensure_ascii=False))


if __name__ == "__main__":
    main()
