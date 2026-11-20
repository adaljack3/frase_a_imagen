"use strict";

const $ = (selector) => document.querySelector(selector);
const state = { imagenes: [], filtradas: [], visibles: 36, detalle: null, variante: null };
const porPagina = 36;
const ordenFormatos = ["maestra", "4x5", "3x4", "1x1", "9x16", "16x9"];
const fechaCompleta = new Intl.DateTimeFormat("es-MX", {
  timeZone: "America/Mexico_City", day: "numeric", month: "short", year: "numeric",
  hour: "2-digit", minute: "2-digit",
});
const fechaCorta = new Intl.DateTimeFormat("es-MX", {
  timeZone: "America/Mexico_City", day: "numeric", month: "short", year: "numeric",
});

function texto(valor, fallback = "—") {
  return valor === null || valor === undefined || valor === "" ? fallback : String(valor);
}

function escapar(valor) {
  return String(valor ?? "").replace(/[&<>"']/g, (caracter) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[caracter]);
}

function normalizar(valor) {
  return String(valor ?? "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
}

function fecha(valor, corta = false) {
  if (!valor) return "—";
  const objeto = new Date(valor);
  if (Number.isNaN(objeto.getTime())) return "—";
  return (corta ? fechaCorta : fechaCompleta).format(objeto);
}

function bytes(valor) {
  if (typeof valor !== "number") return "—";
  if (valor < 1024) return `${valor} B`;
  if (valor < 1048576) return `${(valor / 1024).toFixed(0)} KB`;
  return `${(valor / 1048576).toFixed(1)} MB`;
}

function urlArchivo(imagen, formato, descargar = false) {
  const id = encodeURIComponent(imagen.imagen_id || imagen.id);
  const ruta = `/api/imagenes/${id}/archivos/${encodeURIComponent(formato)}`;
  return descargar ? `${ruta}?descargar=1` : ruta;
}

function formatos(imagen) {
  return ordenFormatos.filter((formato) => formato === "maestra" ? Boolean(imagen.maestra?.uri) : Boolean(imagen.variantes?.[formato]?.uri));
}

function formatoVista(imagen) {
  return ["4x5", "3x4", "1x1", "9x16", "16x9", "maestra"].find((formato) => formatos(imagen).includes(formato));
}

function etiquetaModelo(imagen) {
  return texto(imagen.generador?.modelo, "Modelo desconocido");
}

function redes(imagen) {
  return new Set([
    ...(imagen.redes_pendientes || []), ...(imagen.redes_publicadas || []),
    ...Object.keys(imagen.fechas_publicacion || {}),
  ]);
}

function origenSeguro(valor) {
  try {
    const url = new URL(valor);
    return ["http:", "https:"].includes(url.protocol) ? url.href : null;
  } catch { return null; }
}

function actualizarOpciones(selector, valores, etiquetas = {}) {
  const elemento = $(selector);
  const actual = elemento.value;
  elemento.replaceChildren(elemento.options[0]);
  [...valores].filter(Boolean).sort((a, b) => a.localeCompare(b, "es")).forEach((valor) => {
    const opcion = document.createElement("option");
    opcion.value = valor;
    opcion.textContent = etiquetas[valor] || valor;
    elemento.append(opcion);
  });
  elemento.value = [...elemento.options].some((opcion) => opcion.value === actual) ? actual : "";
}

function prepararFiltros() {
  actualizarOpciones("#filtro-estado", new Set(state.imagenes.map((imagen) => imagen.estado)));
  actualizarOpciones("#filtro-modelo", new Set(state.imagenes.map((imagen) => imagen.generador?.modelo)));
  actualizarOpciones("#filtro-formato", new Set(state.imagenes.flatMap((imagen) => Object.keys(imagen.variantes || {}))));
  actualizarOpciones("#filtro-red", new Set(state.imagenes.flatMap((imagen) => [...redes(imagen)])));
}

function aplicarFiltros() {
  const consulta = normalizar($("#busqueda").value.trim());
  const estado = $("#filtro-estado").value;
  const modelo = $("#filtro-modelo").value;
  const formato = $("#filtro-formato").value;
  const red = $("#filtro-red").value;
  const antiguos = $("#orden").value === "antiguas";
  state.filtradas = state.imagenes.filter((imagen) => {
    if (estado && imagen.estado !== estado) return false;
    if (modelo && imagen.generador?.modelo !== modelo) return false;
    if (formato && !imagen.variantes?.[formato]) return false;
    if (red && !redes(imagen).has(red)) return false;
    if (!consulta) return true;
    const frase = imagen.frase || {};
    const palabras = [imagen.imagen_id, imagen.frase_id, frase.texto, frase.autor, frase.obra,
      frase.presentador, imagen.generador?.modelo, ...(frase.etiquetas || [])].join(" ");
    return normalizar(palabras).includes(consulta);
  }).sort((a, b) => {
    const comparacion = (a.creada || "").localeCompare(b.creada || "");
    return antiguos ? comparacion : -comparacion;
  });
  state.visibles = porPagina;
  dibujarGaleria();
}

function tarjeta(imagen) {
  const boton = document.createElement("button");
  boton.type = "button";
  boton.className = "card";
  const frase = imagen.frase || {};
  const vista = formatoVista(imagen);
  const cantidad = Object.keys(imagen.variantes || {}).length;
  boton.setAttribute("aria-label", `Ver imagen: ${texto(frase.texto, imagen.imagen_id)}`);
  const imagenCaja = document.createElement("div");
  imagenCaja.className = "card-image";
  if (vista) {
    const img = document.createElement("img");
    img.src = urlArchivo(imagen, vista);
    img.alt = "";
    img.loading = "lazy";
    img.decoding = "async";
    img.addEventListener("error", () => {
      img.remove();
      const aviso = document.createElement("div");
      aviso.className = "card-placeholder";
      aviso.innerHTML = "<div><span>✦</span>Vista no disponible</div>";
      imagenCaja.append(aviso);
    }, { once: true });
    imagenCaja.append(img);
  } else {
    imagenCaja.innerHTML = '<div class="card-placeholder"><div><span>✦</span>Sin vista previa</div></div>';
  }
  const estado = document.createElement("span");
  estado.className = `card-status ${["aprobada", "descartada"].includes(imagen.estado) ? imagen.estado : ""}`;
  estado.textContent = texto(imagen.estado, "Sin estado");
  imagenCaja.append(estado);
  const cuerpo = document.createElement("div");
  cuerpo.className = "card-body";
  cuerpo.innerHTML = `
    <p class="card-quote">${escapar(texto(frase.texto, "Frase no encontrada"))}</p>
    <div class="card-author">${escapar(texto(frase.autor, "Autor no registrado"))}</div>
    <div class="card-footer"><span class="card-model" title="${escapar(etiquetaModelo(imagen))}">${escapar(etiquetaModelo(imagen))}</span><span class="card-format">${cantidad} ${cantidad === 1 ? "formato" : "formatos"}</span></div>`;
  boton.append(imagenCaja, cuerpo);
  boton.addEventListener("click", () => abrirDetalle(imagen.imagen_id || imagen.id));
  return boton;
}

function dibujarGaleria() {
  const visibles = state.filtradas.slice(0, state.visibles);
  const fragmento = document.createDocumentFragment();
  visibles.forEach((imagen) => fragmento.append(tarjeta(imagen)));
  $("#galeria").replaceChildren(fragmento);
  const hayFiltros = Boolean($("#busqueda").value.trim() || $("#filtro-estado").value || $("#filtro-modelo").value || $("#filtro-formato").value || $("#filtro-red").value);
  $("#resultados").textContent = `${state.filtradas.length.toLocaleString("es-MX")} ${state.filtradas.length === 1 ? "imagen" : "imágenes"}${hayFiltros ? " encontradas" : " en el catálogo"} · ${visibles.length.toLocaleString("es-MX")} visibles`;
  $("#limpiar").hidden = !hayFiltros;
  $("#vacio").hidden = state.filtradas.length !== 0;
  $("#mostrar-mas").hidden = state.visibles >= state.filtradas.length;
}

function limpiarFiltros() {
  $("#busqueda").value = "";
  ["#filtro-estado", "#filtro-modelo", "#filtro-formato", "#filtro-red"].forEach((id) => { $(id).value = ""; });
  $("#orden").value = "recientes";
  aplicarFiltros();
}

function meta(etiqueta, valor, clase = "") {
  return `<dt>${escapar(etiqueta)}</dt><dd${clase ? ` class="${clase}"` : ""}>${escapar(texto(valor))}</dd>`;
}

function filasPublicaciones(imagen) {
  let publicaciones = imagen.publicaciones || [];
  if (!publicaciones.length) {
    publicaciones = [...redes(imagen)].sort().map((red) => ({
      red, estado: (imagen.redes_publicadas || []).includes(red) ? "publicada" : "pendiente",
      ...imagen.fechas_publicacion?.[red],
    }));
  }
  if (!publicaciones.length) return '<p class="muted">Sin publicaciones registradas.</p>';
  return publicaciones.map((publicacion) => {
    const enlace = origenSeguro(publicacion.url);
    const fechaPublicacion = publicacion.publicada ? `Publicada: ${fecha(publicacion.publicada)}` :
      publicacion.programada_para ? `Programada: ${fecha(publicacion.programada_para)}` :
      publicacion.formato ? `Formato: ${publicacion.formato}` : "";
    return `<div class="publication"><strong>${escapar(texto(publicacion.red, publicacion.id))}</strong><span class="pill ${escapar(publicacion.estado || "")}">${escapar(texto(publicacion.estado, "sin estado"))}</span>
      ${fechaPublicacion ? `<small>${escapar(fechaPublicacion)}</small>` : ""}
      ${enlace ? `<small><a href="${escapar(enlace)}" target="_blank" rel="noopener noreferrer">Ver publicación</a></small>` : ""}</div>`;
  }).join("");
}

function dibujarDetalle(imagen) {
  const frase = imagen.frase || {};
  const fuente = frase.fuente || {};
  const fuenteUrl = origenSeguro(fuente.url);
  const modelo = etiquetaModelo(imagen);
  const varianteInicial = formatoVista(imagen);
  $("#detalle-titulo").textContent = `Imagen ${texto(imagen.imagen_id || imagen.id)}`;
  $("#detalle-contenido").innerHTML = `
    <div class="detail-visual">
      <div class="detail-stage" id="detalle-escenario"></div>
      <div class="variant-list" id="detalle-variantes" aria-label="Formatos disponibles">
        ${formatos(imagen).map((formato) => `<button class="variant-button" type="button" data-formato="${escapar(formato)}">${formato === "maestra" ? "Original" : escapar(formato)}</button>`).join("")}
      </div>
      <div class="file-line"><span id="detalle-tamano"></span><a class="download-button" id="detalle-descargar" href="#" download>Descargar imagen</a></div>
    </div>
    <div class="detail-info">
      <div class="detail-quote">“${escapar(texto(frase.texto, "Frase no encontrada"))}”</div>
      <p class="detail-author">${escapar(texto(frase.autor, "Autor no registrado"))}</p>
      <div class="pill-row"><span class="pill ${escapar(imagen.estado || "")}">${escapar(texto(imagen.estado, "sin estado"))}</span>${imagen.prueba ? '<span class="pill">Prueba</span>' : ""}${frase.tipo ? `<span class="pill">${escapar(frase.tipo)}</span>` : ""}</div>
      <section class="info-section"><h3>Generación</h3><dl class="meta-grid">
        ${meta("Modelo", modelo)}${meta("Creada", fecha(imagen.creada))}${meta("Actualizada", fecha(imagen.actualizada))}${meta("Proporción pedida", imagen.generador?.aspecto)}
      </dl></section>
      <section class="info-section"><h3>Prompt</h3><div class="prompt-box">${escapar(texto(imagen.generador?.prompt, "Sin prompt registrado"))}</div></section>
      <section class="info-section"><h3>Frase y origen</h3><dl class="meta-grid">
        ${meta("Obra", frase.obra)}${meta("Presentador", frase.presentador)}${meta("Parte", fuente.parte)}${meta("Minuto", fuente.minuto)}${meta("Archivo", fuente.archivo, "code-text")}
        ${fuenteUrl ? `<dt>Video</dt><dd><a href="${escapar(fuenteUrl)}" target="_blank" rel="noopener noreferrer">Abrir fuente</a></dd>` : ""}
        ${meta("ID de frase", imagen.frase_id, "code-text")}
      </dl></section>
      <section class="info-section"><h3>Publicaciones</h3>${filasPublicaciones(imagen)}</section>
      <section class="info-section"><h3>Archivo</h3><dl class="meta-grid">
        ${meta("ID de imagen", imagen.imagen_id || imagen.id, "code-text")}${meta("Ruta en bucket", imagen.ruta_bucket, "code-text")}
      </dl></section>
      <details class="raw-data"><summary>Ver todos los metadatos</summary><pre id="detalle-json"></pre></details>
    </div>`;
  $("#detalle-json").textContent = JSON.stringify(imagen, null, 2);
  $("#detalle-variantes").addEventListener("click", (evento) => {
    const boton = evento.target.closest("button[data-formato]");
    if (boton) seleccionarVariante(boton.dataset.formato);
  });
  if (varianteInicial) seleccionarVariante(varianteInicial);
  else $("#detalle-escenario").innerHTML = '<div class="card-placeholder">No hay archivos de imagen registrados.</div>';
}

function seleccionarVariante(formato) {
  const imagen = state.detalle;
  if (!imagen || !formatos(imagen).includes(formato)) return;
  state.variante = formato;
  $("#detalle-variantes").querySelectorAll("button").forEach((boton) => {
    boton.classList.toggle("active", boton.dataset.formato === formato);
    boton.setAttribute("aria-pressed", boton.dataset.formato === formato ? "true" : "false");
  });
  const info = formato === "maestra" ? imagen.maestra : imagen.variantes[formato];
  const escenario = $("#detalle-escenario");
  const vista = document.createElement("img");
  vista.alt = `Imagen ${texto(imagen.imagen_id)} en formato ${formato}`;
  vista.src = urlArchivo(imagen, formato);
  vista.addEventListener("error", () => {
    escenario.innerHTML = '<div class="card-placeholder">No se pudo cargar este archivo.</div>';
  }, { once: true });
  escenario.replaceChildren(vista);
  $("#detalle-tamano").textContent = `${texto(info.ancho)} × ${texto(info.alto)} px · ${bytes(info.bytes)}`;
  $("#detalle-descargar").href = urlArchivo(imagen, formato, true);
}

async function abrirDetalle(id) {
  const dialogo = $("#detalle");
  state.detalle = null;
  $("#detalle-titulo").textContent = "Cargando imagen…";
  $("#detalle-contenido").innerHTML = '<div class="detail-loading">Cargando metadatos…</div>';
  if (!dialogo.open) dialogo.showModal();
  try {
    const respuesta = await fetch(`/api/imagenes/${encodeURIComponent(id)}`);
    const datos = await respuesta.json();
    if (!respuesta.ok) throw new Error(datos.error || "No se pudo cargar la imagen.");
    if (!dialogo.open) return;
    state.detalle = datos;
    dibujarDetalle(datos);
  } catch (error) {
    if (dialogo.open) $("#detalle-contenido").innerHTML = `<div class="detail-loading">${escapar(error.message)}</div>`;
  }
}

async function cargarCatalogo(recargar = false) {
  $("#recargar").disabled = true;
  $("#aviso").hidden = true;
  $("#resultados").textContent = recargar ? "Actualizando catálogo…" : "Cargando catálogo…";
  try {
    const respuesta = await fetch(`/api/catalogo${recargar ? "?recargar=1" : ""}`);
    const datos = await respuesta.json();
    if (!respuesta.ok) throw new Error(datos.error || "No se pudo cargar el catálogo.");
    state.imagenes = datos.imagenes || [];
    $("#stat-imagenes").textContent = state.imagenes.length.toLocaleString("es-MX");
    $("#stat-frases").textContent = new Set(state.imagenes.map((imagen) => imagen.frase_id).filter(Boolean)).size.toLocaleString("es-MX");
    $("#stat-variantes").textContent = state.imagenes.reduce((total, imagen) => total + Object.keys(imagen.variantes || {}).length, 0).toLocaleString("es-MX");
    $("#total-etiqueta").textContent = `(${state.imagenes.length.toLocaleString("es-MX")})`;
    $("#actualizacion").textContent = `Actualizado ${fecha(new Date(datos.actualizado * 1000).toISOString())} · CDMX`;
    if (datos.incompleto) {
      $("#aviso").textContent = "El catálogo supera el límite de 5,000 registros de esta vista. Ajusta MAX_DOCUMENTOS en el servidor para incluirlos todos.";
      $("#aviso").hidden = false;
    }
    prepararFiltros();
    aplicarFiltros();
  } catch (error) {
    $("#aviso").textContent = `${error.message} Usa el botón de actualizar para reintentar.`;
    $("#aviso").hidden = false;
    $("#resultados").textContent = "No se pudo cargar el catálogo";
  } finally {
    $("#recargar").disabled = false;
  }
}

$("#busqueda").addEventListener("input", aplicarFiltros);
["#filtro-estado", "#filtro-modelo", "#filtro-formato", "#filtro-red", "#orden"].forEach((id) => $(id).addEventListener("change", aplicarFiltros));
$("#limpiar").addEventListener("click", limpiarFiltros);
$("#vacio-limpiar").addEventListener("click", limpiarFiltros);
$("#recargar").addEventListener("click", () => cargarCatalogo(true));
$("#mostrar-mas").addEventListener("click", () => { state.visibles += porPagina; dibujarGaleria(); });
$("#cerrar-detalle").addEventListener("click", () => $("#detalle").close());
$("#detalle").addEventListener("click", (evento) => { if (evento.target === $("#detalle")) $("#detalle").close(); });
document.addEventListener("keydown", (evento) => {
  if (evento.key === "/" && !$("#detalle").open && !["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement.tagName)) {
    evento.preventDefault();
    $("#busqueda").focus();
  }
});
cargarCatalogo();
