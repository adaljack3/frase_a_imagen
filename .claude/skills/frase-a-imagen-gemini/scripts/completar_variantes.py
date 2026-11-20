"""Agrega a las imágenes aprobadas las variantes que les faltan, sin recortar la frase.

Uso (desde la raíz del repo):
    python -I .claude/skills/frase-a-imagen-gemini/scripts/completar_variantes.py --formatos 1x1 [--env .env] [--simular]

- Para cada frase con imágenes en estado `aprobada` que no tenga el formato pedido en ninguna
  de ellas, toma la imagen aprobada cuya maestra tenga la proporción más cercana al formato.
- La variante se arma con la imagen completa centrada sobre un fondo desenfocado de ella misma
  (`ajuste: fondo_desenfocado`), así no se pierde texto. JPG calidad 90.
- Sube `{formato}_{ancho}x{alto}.jpg` a la carpeta de esa imagen, con metadatos frase_id,
  imagen_id y formato, y escribe solo `variantes.{formato}` y `actualizada` en Firestore.
- Verifica que el archivo esté en el bucket con el mismo tamaño. Los archivos locales se
  crean en una carpeta temporal que se borra al final.
- Lee proyecto, bucket y colecciones del .env. Autenticación: la sesión de gcloud.
"""
import argparse, json, os, sys, tempfile, urllib.request
from collections import defaultdict
from PIL import Image, ImageFilter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from subir_imagen import FORMATOS, gcloud, leer_env, valor  # noqa: E402


def fondo_desenfocado(im, ancho, alto):
    """Imagen completa centrada sobre una versión ampliada, desenfocada y oscurecida de sí misma."""
    im = im.convert("RGB")
    w, h = im.size
    s = max(ancho / w, alto / h)
    grande = im.resize((round(w * s), round(h * s)))
    x, y = (grande.width - ancho) // 2, (grande.height - alto) // 2
    fondo = grande.crop((x, y, x + ancho, y + alto)).filter(ImageFilter.GaussianBlur(40))
    fondo = Image.blend(fondo, Image.new("RGB", (ancho, alto)), 0.25)
    s = min(ancho / w, alto / h)
    frente = im.resize((round(w * s), round(h * s)), Image.LANCZOS)
    fondo.paste(frente, ((ancho - frente.width) // 2, (alto - frente.height) // 2))
    return fondo


def campos(doc):
    """Convierte un documento REST de Firestore a dict simple (solo lo que se usa aquí)."""
    def v(x):
        if "mapValue" in x:
            return {k: v(y) for k, y in x["mapValue"].get("fields", {}).items()}
        if "integerValue" in x:
            return int(x["integerValue"])
        return next(iter(x.values()))
    return {k: v(x) for k, x in doc["fields"].items()}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--formatos", default="1x1", help="Lista separada por comas, p. ej. 1x1,9x16")
    p.add_argument("--env", default=".env")
    p.add_argument("--simular", action="store_true", help="Solo lista qué haría")
    a = p.parse_args()
    formatos = [f.strip() for f in a.formatos.split(",") if f.strip()]
    for f in formatos:
        if f not in FORMATOS:
            raise SystemExit(f"Formato desconocido: {f}")

    env = leer_env(a.env)
    bucket = env["GCS_BUCKET"]
    col = env.get("FIRESTORE_COLECCION_IMAGENES", "imagenes")
    base = f"projects/{env['GOOGLE_CLOUD_PROJECT_ID']}/databases/{env.get('FIRESTORE_DATABASE', '(default)')}/documents"
    api = "https://firestore.googleapis.com/v1/"
    h = {"Authorization": f"Bearer {gcloud('auth', 'print-access-token')}", "Content-Type": "application/json"}

    consulta = {"structuredQuery": {"from": [{"collectionId": col}], "where": {"fieldFilter": {
        "field": {"fieldPath": "estado"}, "op": "EQUAL", "value": {"stringValue": "aprobada"}}}}}
    with urllib.request.urlopen(urllib.request.Request(api + base + ":runQuery", json.dumps(consulta).encode(), h)) as r:
        aprobadas = [campos(x["document"]) for x in json.load(r) if "document" in x]

    por_frase = defaultdict(list)
    for img in aprobadas:
        por_frase[img["frase_id"]].append(img)

    tareas = []
    for fid, imgs in por_frase.items():
        for f in formatos:
            if any(f in (i.get("variantes") or {}) for i in imgs):
                continue
            fw, fh = FORMATOS[f]
            elegida = min(imgs, key=lambda i: (bool(i.get("prueba")),  # las de prueba, solo si no hay otra
                                               abs(i["maestra"]["ancho"] / i["maestra"]["alto"] - fw / fh)))
            tareas.append((elegida, f))
    print(f"{len(aprobadas)} imágenes aprobadas, {len(por_frase)} frases, {len(tareas)} variantes por crear")
    if a.simular:
        for img, f in tareas:
            print(img["imagen_id"], f)
        return

    hechas, fallas = [], []
    with tempfile.TemporaryDirectory() as tmp:
        for img, f in tareas:
            iid, fw, fh = img["imagen_id"], *FORMATOS[f]
            try:
                origen = os.path.join(tmp, iid + "_" + img["maestra"]["uri"].rsplit("/", 1)[1])
                gcloud("storage", "cp", img["maestra"]["uri"], origen)
                with Image.open(origen) as im:
                    salida = os.path.join(tmp, f"{iid}_{f}_{fw}x{fh}.jpg")
                    fondo_desenfocado(im, fw, fh).save(salida, "JPEG", quality=90)
                carpeta = img.get("ruta_bucket") or f"gs://{bucket}/{env.get('GCS_PREFIJO_IMAGENES', 'imagenes/')}{iid}/"
                uri = carpeta + f"{f}_{fw}x{fh}.jpg"
                meta = f"frase_id={img['frase_id']},imagen_id={iid},formato={f}"
                gcloud("storage", "cp", salida, uri, "--content-type=image/jpeg", f"--custom-metadata={meta}")
                tam = os.path.getsize(salida)
                en_bucket = gcloud("storage", "ls", "-l", uri).split()
                if not en_bucket or int(en_bucket[0]) != tam:
                    raise RuntimeError(f"tamaño distinto en el bucket: {uri}")
                variante = {"uri": uri, "ancho": fw, "alto": fh, "bytes": tam, "mime": "image/jpeg",
                            "ajuste": "fondo_desenfocado"}
                escritura = {"writes": [{
                    "update": {"name": f"{base}/{col}/{iid}", "fields": {"variantes": valor({f: variante})}},
                    "updateMask": {"fieldPaths": [f"variantes.`{f}`"]},
                    "updateTransforms": [{"fieldPath": "actualizada", "setToServerValue": "REQUEST_TIME"}],
                    "currentDocument": {"exists": True}}]}
                h["Authorization"] = f"Bearer {gcloud('auth', 'print-access-token')}"  # el token caduca en lotes largos
                urllib.request.urlopen(urllib.request.Request(api + base + ":commit", json.dumps(escritura).encode(), h)).close()
                hechas.append((iid, f))
                print("ok", iid, f, tam)
            except Exception as e:  # sigue con las demás y reporta al final
                fallas.append((iid, f, str(e)))
                print("FALLA", iid, f, e)
    print(json.dumps({"creadas": len(hechas), "fallas": fallas}, ensure_ascii=False))
    if fallas:
        sys.exit(1)


if __name__ == "__main__":
    main()
