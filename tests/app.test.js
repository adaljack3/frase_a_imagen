// Pruebas del explorador web (explorador/app.js) en un DOM simulado con jsdom.
// Se corren con `npm test`; `npm run test:cobertura` además genera coverage-js/lcov.info para SonarCloud.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { JSDOM } from "jsdom";

const raiz = new URL("../explorador/", import.meta.url);
const html = (await readFile(new URL("index.html", raiz), "utf8")).replace(/<script[^>]*><\/script>/, "");
const dom = new JSDOM(html, { url: "http://127.0.0.1:8765/", pretendToBeVisual: true });
const { window } = dom;

// Globales del navegador que usa app.js.
for (const nombre of ["window", "document", "HTMLElement", "Event", "KeyboardEvent", "MouseEvent", "Node"]) {
  globalThis[nombre] = nombre === "window" ? window : window[nombre];
}
// jsdom no implementa showModal ni close de <dialog>.
window.HTMLDialogElement.prototype.showModal = function showModal() { this.setAttribute("open", ""); };
window.HTMLDialogElement.prototype.close = function close() { this.removeAttribute("open"); };

const imagen = (id, fraseId, formato, estado, creada, extra = {}) => ({
  imagen_id: id, frase_id: fraseId, estado, creada,
  generador: { modelo: "gpt-image" },
  variantes: { [formato]: { uri: `gs://b/${id}-${formato}.jpg`, ancho: 1080, alto: 1350 } },
  maestra: { uri: `gs://b/${id}.png`, ancho: 1024, alto: 1536 },
  frase: { texto: `Frase ${fraseId}`, autor: "Autora" },
  ...extra,
});

const catalogo = {
  imagenes: [
    imagen("A1", "F1", "4x5", "generada", "2026-11-01T10:00:00Z", { redes_pendientes: ["instagram", "facebook"] }),
    imagen("A2", "F1", "9x16", "generada", "2026-11-02T10:00:00Z", {
      redes_publicadas: ["tiktok"],
      fechas_publicacion: { tiktok: { publicada: "2026-11-03T10:00:00Z", url: "https://example.com/p" } },
    }),
    imagen("B1", "F2", "1x1", "aprobada", "2026-10-01T10:00:00Z", {
      publicaciones: [
        { red: "linkedin", estado: "programada", programada_para: "2026-12-01T10:00:00Z" },
        { red: "threads", estado: "pendiente", formato: "1x1" },
        { red: "youtube", estado: "pendiente" },
      ],
    }),
  ],
  redes_formatos: { instagram: { principal: "4x5", alternativos: ["1x1"] }, facebook: { principal: "1x1", alternativos: ["4x5"] } },
  actualizado: 1798700000,
  incompleto: true,
};

const peticiones = [];
let sesion = { modo: "nube", email: "yo@example.com" };
let fallarEstado = false;
const respuesta = (datos, status = 200) => new Response(JSON.stringify(datos), { status, headers: { "Content-Type": "application/json" } });
globalThis.fetch = async (url, opciones = {}) => {
  peticiones.push({ url: String(url), metodo: opciones.method || "GET", cuerpo: opciones.body ? JSON.parse(opciones.body) : null });
  const ruta = String(url);
  if (ruta === "/api/sesion") return sesion ? respuesta(sesion) : respuesta({}, 500);
  if (ruta.startsWith("/api/catalogo")) return respuesta(catalogo);
  if (ruta === "/api/imagenes/estado") {
    if (fallarEstado) return respuesta({ error: "Firestore no respondió." }, 502);
    const { ids, estado } = JSON.parse(opciones.body);
    catalogo.imagenes.forEach((i) => { if (ids.includes(i.imagen_id)) i.estado = estado; });
    return respuesta({ actualizadas: ids.length });
  }
  const detalle = ruta.match(/^\/api\/imagenes\/([^/]+)$/);
  if (detalle) {
    const encontrada = catalogo.imagenes.find((i) => i.imagen_id === detalle[1]);
    return encontrada ? respuesta(encontrada) : respuesta({ error: "Imagen no encontrada." }, 404);
  }
  return respuesta({ error: "Ruta no encontrada." }, 404);
};

const $ = (selector) => document.querySelector(selector);
const esperar = async (condicion, mensaje) => {
  for (let i = 0; i < 100; i += 1) {
    if (condicion()) return;
    await new Promise((resolver) => setTimeout(resolver, 5));
  }
  assert.fail(`No se cumplió: ${mensaje}`);
};
const clic = (elemento, opciones = {}) => elemento.dispatchEvent(new window.MouseEvent("click", { bubbles: true, ...opciones }));

// app.js usa await de nivel superior: la importación termina cuando ya cargó la sesión y el catálogo.
await import("../explorador/app.js");

test("carga la sesión de la nube y el catálogo", () => {
  assert.equal($("#modo-sesion").textContent, "yo@example.com");
  assert.equal($("#cerrar-sesion").hidden, false);
  assert.equal($("#stat-imagenes").textContent, "3");
  assert.equal($("#stat-frases").textContent, "2");
  assert.equal($("#resultados").textContent, "2 frases en el catálogo · 2 visibles");
  assert.equal($("#aviso").hidden, false, "avisa que el catálogo está incompleto");
  assert.equal(document.querySelectorAll(".card-wrap").length, 2);
});

test("filtra por estado, búsqueda y orden", () => {
  clic($('#filtro-estado [data-estado="aprobada"]'));
  assert.equal(document.querySelectorAll(".card-wrap").length, 1);
  clic($('#filtro-estado [data-estado=""]'));
  $("#busqueda").value = "f2";
  $("#busqueda").dispatchEvent(new window.Event("input"));
  assert.equal($("#resultados").textContent, "1 frase encontradas · 1 visibles");
  clic($("#limpiar"));
  $("#orden").value = "antiguas";
  $("#orden").dispatchEvent(new window.Event("change"));
  assert.equal($(".card-wrap").dataset.id, "F2");
  $("#orden").value = "recientes";
  $("#orden").dispatchEvent(new window.Event("change"));
  assert.equal($(".card-wrap").dataset.id, "F1");
});

test("aprueba una selección y la deshace", async () => {
  clic($('.card-wrap[data-id="F1"] .card-select'));
  assert.equal($("#barra-seleccion").hidden, false);
  assert.equal($("#seleccion-conteo").textContent, "1 seleccionada");
  clic($("#seleccion-aprobar"));
  await esperar(() => $("#toast-texto").textContent === "2 imágenes aprobadas", "aviso de aprobación");
  assert.deepEqual(peticiones.at(-1).cuerpo, { ids: ["A1", "A2"], estado: "aprobada" });
  clic($("#toast-deshacer"));
  await esperar(() => $("#toast-texto").textContent === "Cambio deshecho", "aviso de deshacer");
  assert.equal(catalogo.imagenes[0].estado, "generada");
});

test("marca una imagen como generada con mensaje en singular", async () => {
  catalogo.imagenes[2].estado = "aprobada";
  clic($('.card-wrap[data-id="F2"] .card-select'));
  clic($("#seleccion-generada"));
  await esperar(() => $("#toast-texto").textContent === "1 imagen marcada como generada", "aviso en singular");
  document.dispatchEvent(new window.KeyboardEvent("keydown", { key: "Escape" }));
});

test("si falla el guardado, regresa el estado y avisa", async () => {
  fallarEstado = true;
  clic($('.card-wrap[data-id="F1"] .card-quick-approve'));
  await esperar(() => $("#toast-texto").textContent.includes("No se cambió nada."), "aviso de error");
  assert.equal(catalogo.imagenes[0].estado, "generada");
  fallarEstado = false;
});

test("abre el detalle con redes, versiones y publicaciones", async () => {
  clic($('.card-wrap[data-id="F1"] .card'));
  await esperar(() => $("#detalle-redes .net-chip"), "chips de redes");
  const chips = [...document.querySelectorAll("#detalle-redes .net-chip")];
  assert.deepEqual(chips.map((chip) => chip.className), ["net-chip preferred", "net-chip"]);
  assert.equal(chips[0].title, "Formato preferido de esta red");
  assert.match(chips[1].textContent, /también$/);
  assert.match($("#detalle-estado").textContent, /Aprobar las 2 versiones/);
  clic($('#detalle-variantes [data-clave="A2:9x16"]'));
  assert.match($("#detalle-contenido").textContent, /Publicada:/);
  assert.ok($('#detalle-contenido a[href="https://example.com/p"]'));
  for (const boton of document.querySelectorAll("#detalle-variantes [data-clave]")) clic(boton);
  assert.match($("#detalle-redes").textContent, /Es el original del generador/);
  clic($("#detalle-estado [data-cambiar]"));
  await esperar(() => $("#toast-texto").textContent === "2 imágenes aprobadas", "aprobación desde el detalle");
  assert.match($("#detalle-estado").textContent, /Regresar a generada/);
  clic($("#cerrar-detalle"));
});

test("el detalle de una frase aprobada muestra fechas programadas y formatos", async () => {
  clic($('.card-wrap[data-id="F2"] .card'));
  await esperar(() => $("#detalle-contenido .publication"), "publicaciones");
  const textoDetalle = $("#detalle-contenido").textContent;
  assert.match(textoDetalle, /Programada:/);
  assert.match(textoDetalle, /Formato: 1x1/);
  assert.match($("#detalle-estado").textContent, /Aprobar imagen/);
  clic($("#cerrar-detalle"));
});

test("recarga el catálogo sin sesión de nube", async () => {
  sesion = null;
  clic($("#recargar"));
  await esperar(() => !$("#recargar").disabled, "fin de la recarga");
  assert.ok(peticiones.some((p) => p.url === "/api/catalogo?recargar=1"));
});
