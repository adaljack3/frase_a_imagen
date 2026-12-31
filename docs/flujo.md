# Diagrama del flujo completo

Cómo se convierte una frase en una imagen publicada: desde el archivo de frases hasta el bucket, Firestore y la limpieza final. Los detalles de cada paso están en las skills y en los documentos que se enlazan abajo.

> **Regla:** si cambia cualquier paso del flujo (generador, prompt, proporciones, variantes, bucket, colecciones o campos de Firestore, borrado local, cierre de pestañas, etc.), **actualiza este diagrama en el mismo cambio**. Ver [Mantener el diagrama al día](#mantener-el-diagrama-al-día).

Última revisión: 2026-11-16, navegador según el agente: Claude in Chrome con Claude Code, plugin de ChatGPT con Codex.
Última revisión: 2026-11-22 (el explorador corre local o en Cloud Run con acceso solo por IAP; en la nube lee el mismo `.env` desde Secret Manager; ver `docs/despliegue-cloud-run.md`).

## Vista general

```mermaid
flowchart TD
    A([Inicio: el usuario pide la imagen de una frase]) --> B[Leer .env<br/>GCS_BUCKET, GOOGLE_CLOUD_PROJECT_ID,<br/>FIRESTORE_*, FRASES_DIR]
    B --> C[Elegir frase en FRASES_DIR<br/>frases_&lt;obra&gt;_&lt;autor&gt;.md<br/>bloque con convertida_a_imagen: no]
    C --> D[Anotar texto, autor, obra, presentador,<br/>episodio, minuto y enlace]
    D --> E{¿Qué generador?}

    E -- "Gemini (o el usuario lo pide)" --> G1
    E -- "ChatGPT (por defecto, 4:5)" --> C1

    subgraph GEM [Gemini]
        G1["Abrir pestaña nueva en Chrome<br/>Claude Code: Claude in Chrome<br/>Codex: plugin de ChatGPT<br/>chat nuevo = limpiar memoria"] --> G2[Elegir Aspect ratio si hace falta<br/>1:1, 9:16, 3:4, 4:3, 16:9 · sin 4:5]
        G2 --> G3[Escribir prompt y Enter<br/>esperar ~20 s]
        G3 --> G4{¿Generó imagen?}
        G4 -- Sí --> G5[Revisar texto en captura]
        G5 --> G6[Download full size image]
    end

    subgraph GPT [ChatGPT]
        C1["Abrir pestaña nueva en Chrome<br/>Claude Code: Claude in Chrome<br/>Codex: plugin de ChatGPT<br/>chat nuevo"] --> C2[Escribir prompt y Enter<br/>proporción en el prompt si no es 4:5]
        C2 --> C3[Esperar ~40 s · Thinking]
        C3 --> C4{¿Generó imagen?}
        C4 -- Sí --> C5[Revisar texto en captura<br/>Redimensionar opcional: 1:1, 3:4, 9:16]
        C5 --> C6[Abrir visor → Descargar]
    end

    G4 -- "No: límite, solo texto o más de 2 min<br/>(tras 1 reintento)" --> L{¿El otro generador<br/>está disponible?}
    C4 -- "No: límite, solo texto o más de 2 min<br/>(tras 1 reintento)" --> L
    L -- "Sí: misma frase y prompt,<br/>avisar al usuario" --> SW[Cambiar de generador<br/>y ajustar generador en config.json]
    SW -. "de Gemini" .-> C1
    SW -. "de ChatGPT" .-> G1
    L -- "No: los dos agotados" --> STOP([Detenerse y avisar al usuario])

    G5 -. "texto con faltas" .-> R[Preguntar al usuario si regenerar]
    C5 -. "texto con faltas" .-> R

    G6 --> DL
    C6 --> DL
    DL["Esperar archivo en %USERPROFILE%\Downloads<br/>sin .tmp ni .crdownload, máx. 90 s"] --> W[Copiar a carpeta de trabajo<br/>y comprobar con Pillow]
    W --> CFG[Escribir config.json<br/>frase, fuente, generador, prueba]
    CFG --> S[[subir_imagen.py]]

    S --> P1
    subgraph SCRIPT [subir_imagen.py]
        P1[Calcular frase_id = 12 hex de SHA-256<br/>e imagen_id = ULID] --> P2["Recortar y escalar variantes<br/>solo las que pierden ≤ 10 %<br/>o las de --variantes · JPG calidad 90"]
        P2 --> P3[gcloud storage cp a<br/>gs://GCS_BUCKET/imagenes/imagen_id/<br/>maestra.ext + variantes<br/>metadatos: frase_id, imagen_id, formato]
        P3 --> P4[Firestore REST:<br/>frases/frase_id · conserva creada si ya existía<br/>imagenes/imagen_id · estado generada]
        P4 --> P5{Verificar: documento existe<br/>y cada archivo en el bucket<br/>con el mismo tamaño}
        P5 -- Sí --> P6{"¿--conservar-local?"}
        P6 -- No --> P7["Borrar copia de trabajo, variantes<br/>y descarga original --borrar-tambien"]
        P6 -- Sí --> P8[Conservar archivos locales]
        P5 -- No --> P9[No borrar nada local<br/>y reportar error]
    end

    P7 --> T
    P8 --> T
    P9 --> T
    STOP --> T
    T[Cerrar pestañas propias con tabs_close_mcp<br/>y confirmar que el grupo desapareció<br/>también si el flujo falló] --> U([Contar al usuario: frase, prompt, captura,<br/>carpeta del bucket, IDs de Firestore y cambios de generador])
    U --> AP[Revisión en el explorador<br/>local o en Cloud Run con login de Google vía IAP<br/>en la nube el .env viene de Secret Manager<br/>Aprobar o regresar una imagen cambia el estado<br/>de todas las versiones con el mismo frase_id]
    AP --> CV[[completar_variantes.py --formatos 1x1<br/>por frase aprobada sin ese formato: imagen completa<br/>sobre fondo desenfocado · sube al bucket<br/>y escribe variantes.formato con ajuste fondo_desenfocado]]
```

## Proporción y variantes por red

Qué pedir al generador y qué variante se usa en cada red. Detalle en [resoluciones-redes-sociales.md](resoluciones-redes-sociales.md).

```mermaid
flowchart LR
    subgraph Generador
        CG[ChatGPT sin redimensionar<br/>PNG 1122 x 1402 · 4:5]
        CG9[ChatGPT Historia 9:16<br/>o Gemini 9:16]
        CG1[ChatGPT Cuadrado 1:1<br/>o Gemini 1:1]
        GM34[Gemini 3:4]
        GM169[Gemini por defecto<br/>2752 x 1536 · ~16:9]
    end

    subgraph Variantes [Variantes en el bucket]
        V45[4x5 · 1080 x 1350]
        V34[3x4 · 1080 x 1440]
        V916[9x16 · 1080 x 1920]
        V11[1x1 · 1080 x 1080]
        V169[16x9 · 1280 x 720]
    end

    CG --> V45
    CG --> V34
    GM34 --> V34
    GM34 --> V45
    CG9 --> V916
    CG1 --> V11
    CG --> |fondo desenfocado<br/>completar_variantes.py| V11
    GM169 --> V169

    V34 --> IG[Instagram]
    V45 --> FB[Facebook]
    V45 --> TH[Threads]
    V45 --> LI[LinkedIn]
    V916 --> TT[TikTok]
    V11 --> YT[YouTube comunidad]
```

Cada imagen regenerada (por ejemplo con Redimensionar) es una imagen aparte: mismo `frase_id`, otro `imagen_id`. La tabla red → formato vive en Firestore en `config/formatos_por_red`; el script usa los tamaños fijos de `FORMATOS`, que deben coincidir con ese documento.

## Dónde queda cada cosa

```mermaid
flowchart LR
    subgraph GCS ["Bucket (GCS_BUCKET)"]
        direction TB
        M["imagenes/{imagen_id}/maestra.png|jpg"]
        VV["imagenes/{imagen_id}/4x5_1080x1350.jpg<br/>3x4_1080x1440.jpg · 1x1 · 9x16 · 16x9"]
    end

    subgraph FS ["Firestore"]
        direction TB
        F["frases/{frase_id}<br/>texto, autor, obra, fuente, tipo, creada"]
        I["imagenes/{imagen_id}<br/>frase_id, bucket, ruta_bucket, estado,<br/>generador, maestra, variantes,<br/>redes_pendientes, redes_publicadas, fechas_publicacion"]
        PB["imagenes/{imagen_id}/publicaciones/{red}<br/>formato, uri, estado, programada_para, publicada"]
        CF["config/formatos_por_red<br/>bucket, formatos, redes"]
    end

    F -- "1 a N" --> I
    I -- "1 a N por red" --> PB
    CF -. "elige formato por red" .-> PB
    I -- "ruta_bucket / uri" --> M
    I -- "variantes.{formato}.uri" --> VV
    PB -- uri --> VV
```

- `subir_imagen.py` escribe `frases` e `imagenes`. **No** crea documentos en `publicaciones`: se crean al programar la publicación, con estado `pendiente` → `programada` → `publicada` (o `fallida` / `omitida`).
- El bucket hoy es `gs://publicaredes-media` y la base de Firestore es `(default)` en el proyecto `publicaredes-youtube-0dr9`.
- El nombre del bucket se lee siempre de `GCS_BUCKET` en `.env`; ya cambió una vez (antes era `publicaredes-youtube-0dr9-frase-imagenes`, borrado el 2026-11-10).
- Campos y tipos completos en [diccionario-datos-firestore.md](diccionario-datos-firestore.md); bucket y nombres de archivo en [almacenamiento-imagenes.md](almacenamiento-imagenes.md).

## Fuentes del diagrama

| Paso | Dónde está el detalle |
|---|---|
| Elegir frase, generar con Gemini, cambio a ChatGPT | `.claude/skills/frase-a-imagen-gemini/SKILL.md` |
| Generar con ChatGPT, Redimensionar, cambio a Gemini | `.claude/skills/frase-a-imagen-chatgpt/SKILL.md` |
| Variantes, subida, Firestore, verificación y borrado local | `.claude/skills/frase-a-imagen-gemini/scripts/subir_imagen.py` |
| Proporciones por red y por generador | `docs/resoluciones-redes-sociales.md` |
| Bucket y nombres de archivo | `docs/almacenamiento-imagenes.md` |
| Colecciones y campos | `docs/diccionario-datos-firestore.md` |

## Mantener el diagrama al día

Este diagrama es parte del flujo, no un anexo. Cualquier cambio en alguno de los archivos de la tabla anterior que altere **qué se hace, en qué orden o dónde se guarda** debe actualizar también este archivo en el mismo commit o PR:

1. Ajusta el bloque Mermaid que corresponda (vista general, variantes por red o dónde queda cada cosa).
2. Actualiza la línea "Última revisión" con la fecha y el commit o tema del cambio.
3. Revisa que el diagrama se vea bien en GitHub (la vista previa de Markdown dibuja Mermaid).

Cambios de redacción que no cambian el flujo no requieren tocar el diagrama.
