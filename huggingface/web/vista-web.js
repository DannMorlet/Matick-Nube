(function (root, factory) {
  const api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  else root.MatickNubeVistaWeb = api;
  if (typeof document !== "undefined") api.iniciarCuandoListo(document, root);
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  const MAX_ARCHIVOS = 2 * 1024 * 1024;
  const HTTP_LOCAL = new Set(["localhost", "127.0.0.1", "[::1]"]);
  const POLITICA = "default-src 'none'; img-src data: blob:; media-src data: blob:; "
    + "font-src data: blob:; style-src 'unsafe-inline' data:; script-src 'unsafe-inline'; "
    + "connect-src 'none'; form-action 'none'; navigate-to 'none'; base-uri 'none'; object-src 'none'; frame-src 'none'";

  function validarUrl(valor) {
    let entrada = String(valor || "").trim();
    if (!entrada) throw new Error("Escribe una dirección web.");
    if (!/^[a-z][a-z0-9+.-]*:\/\//i.test(entrada)) entrada = "https://" + entrada;
    let url;
    try { url = new URL(entrada); }
    catch { throw new Error("La dirección no tiene un formato válido."); }
    if (!new Set(["http:", "https:"]).has(url.protocol)) {
      throw new Error("La vista web solo admite HTTP o HTTPS.");
    }
    if (url.username || url.password) throw new Error("Quita el usuario y la contraseña de la dirección.");
    if (url.protocol === "http:" && !HTTP_LOCAL.has(url.hostname.toLowerCase())) {
      throw new Error("Los sitios externos deben usar HTTPS; HTTP se permite solo en localhost.");
    }
    return url.href;
  }

  function validarArchivos(archivos) {
    const lista = Array.from(archivos || []).filter(Boolean);
    if (!lista.length) throw new Error("Selecciona un archivo HTML.");
    const total = lista.reduce((suma, archivo) => suma + Number(archivo.size || 0), 0);
    if (lista.some((archivo) => !Number.isFinite(Number(archivo.size)) || Number(archivo.size) < 0)) {
      throw new Error("No pude leer el tamaño de uno de los archivos.");
    }
    if (total > MAX_ARCHIVOS) throw new Error("Los archivos HTML, CSS y JS no pueden superar 2 MB en total.");
    return true;
  }

  function construirSrcdoc(html, css = "", js = "") {
    let documento = String(html || "").trim();
    if (!documento) throw new Error("Selecciona un archivo HTML para previsualizar.");
    if (!/<html\b/i.test(documento)) {
      documento = "<!doctype html><html><head></head><body>" + documento + "</body></html>";
    }
    const cssSeguro = String(css || "").replace(/<\/style/gi, "<\\/style");
    const jsSeguro = String(js || "").replace(/<\/script/gi, "<\\/script");
    const proteccion = '<meta http-equiv="Content-Security-Policy" content="' + POLITICA + '">';
    const cabeza = '<meta charset="utf-8">' + proteccion + (cssSeguro ? "<style>" + cssSeguro + "</style>" : "");
    if (/<head\b[^>]*>/i.test(documento)) {
      documento = documento.replace(/<head\b[^>]*>/i, (m) => m + cabeza);
    } else {
      documento = documento.replace(/<html\b[^>]*>/i, (m) => m + "<head>" + cabeza + "</head>");
    }
    if (jsSeguro) {
      const script = "<script>" + jsSeguro + "</script>";
      if (/<\/body\s*>/i.test(documento)) documento = documento.replace(/<\/body\s*>/i, script + "</body>");
      else documento += script;
    }
    return documento;
  }

  function iniciar(doc, root) {
    const $ = (id) => doc.getElementById(id);
    const frame = $("webview-frame");
    const estado = $("webview-status");
    const direccion = $("webview-url");
    const urlForma = $("webview-url-form");
    const buscaForma = $("web-search-form");
    const resultados = $("web-search-results");
    const archivoHtml = $("webview-html-file");
    const archivoCss = $("webview-css-file");
    const archivoJs = $("webview-js-file");
    if (!frame || !estado || !direccion || !urlForma || !buscaForma || !resultados) return;

    const entradas = [];
    let posicion = -1;
    frame.setAttribute("sandbox", "allow-scripts");
    frame.referrerPolicy = "no-referrer";
    frame.loading = "lazy";

    function actualizarBotones() {
      $("webview-back").disabled = posicion <= 0;
      $("webview-forward").disabled = posicion < 0 || posicion >= entradas.length - 1;
    }

    function cargar(tipo, valor, agregar = true) {
      if (agregar) {
        entradas.splice(posicion + 1);
        entradas.push({ tipo, valor });
        posicion = entradas.length - 1;
      }
      const pagina = entradas[posicion];
      if (!pagina) return;
      if (pagina.tipo === "url") {
        frame.removeAttribute("srcdoc");
        frame.src = pagina.valor;
        direccion.value = pagina.valor;
        estado.textContent = "Página abierta en una vista aislada. Algunos sitios bloquean la incrustación.";
      } else {
        frame.removeAttribute("src");
        frame.srcdoc = pagina.valor;
        direccion.value = "";
        estado.textContent = "Código local abierto aquí; no se subió al servidor.";
      }
      actualizarBotones();
    }

    function irA(url) {
      let segura;
      try { segura = validarUrl(url); }
      catch (error) {
        estado.textContent = error.message || "No pude abrir esa dirección.";
        return false;
      }
      cargar("url", segura);
      return true;
    }

    function urlExterna(valor) {
      try {
        const url = new URL(String(valor || ""));
        if (!new Set(["http:", "https:"]).has(url.protocol) || url.username || url.password) return "";
        return url.href;
      } catch { return ""; }
    }

    function abrirEnPestana(url) {
      const segura = urlExterna(url);
      if (!segura) {
        estado.textContent = "El enlace no es HTTP o HTTPS.";
        return;
      }
      root.open(segura, "_blank", "noopener,noreferrer");
    }

    function dibujarResultados(filas) {
      resultados.replaceChildren();
      if (!filas.length) {
        resultados.textContent = "No encontré fuentes para esa búsqueda.";
        return;
      }
      for (const fila of filas) {
        const enlace = urlExterna(fila.url);
        if (!enlace) continue;
        const tarjeta = doc.createElement("article");
        tarjeta.className = "web-result";
        const titulo = doc.createElement("h3");
        titulo.textContent = String(fila.titulo || "Resultado web").slice(0, 200);
        const resumen = doc.createElement("p");
        resumen.textContent = String(fila.resumen || "").slice(0, 800);
        const url = doc.createElement("small");
        url.textContent = enlace;
        const acciones = doc.createElement("div");
        acciones.className = "web-result-actions";
        const vista = doc.createElement("button");
        vista.type = "button";
        vista.textContent = "Ver aquí";
        try { validarUrl(enlace); }
        catch { vista.disabled = true; vista.title = "La vista previa requiere HTTPS."; }
        vista.addEventListener("click", () => irA(enlace));
        const fuera = doc.createElement("a");
        fuera.href = enlace;
        fuera.target = "_blank";
        fuera.rel = "noopener noreferrer";
        fuera.textContent = "Abrir aparte";
        acciones.append(vista, fuera);
        tarjeta.append(titulo, resumen, url, acciones);
        resultados.append(tarjeta);
      }
    }

    urlForma.addEventListener("submit", (evento) => {
      evento.preventDefault();
      irA(direccion.value);
    });
    $("webview-back").addEventListener("click", () => {
      if (posicion > 0) { posicion--; cargar(entradas[posicion].tipo, entradas[posicion].valor, false); }
    });
    $("webview-forward").addEventListener("click", () => {
      if (posicion < entradas.length - 1) { posicion++; cargar(entradas[posicion].tipo, entradas[posicion].valor, false); }
    });
    $("webview-reload").addEventListener("click", () => {
      if (posicion >= 0) cargar(entradas[posicion].tipo, entradas[posicion].valor, false);
      else estado.textContent = "Escribe una dirección o busca una página para comenzar.";
    });
    $("webview-open-tab").addEventListener("click", () => {
      if (posicion >= 0 && entradas[posicion].tipo === "url") abrirEnPestana(entradas[posicion].valor);
    });

    buscaForma.addEventListener("submit", async (evento) => {
      evento.preventDefault();
      const consulta = $("web-search-query").value.trim();
      if (!consulta || consulta.length > 300) {
        estado.textContent = "Escribe una búsqueda de hasta 300 caracteres.";
        return;
      }
      const buscarBoton = $("web-search-button");
      buscarBoton.disabled = true;
      estado.textContent = "Buscando fuentes…";
      resultados.replaceChildren();
      try {
        const respuesta = await root.fetch("/api/web/buscar?q=" + encodeURIComponent(consulta), {
          headers: { Accept: "application/json" },
        });
        const datos = await respuesta.json();
        if (!respuesta.ok) throw new Error(datos.detail || "La búsqueda web no respondió.");
        dibujarResultados(Array.isArray(datos.resultados) ? datos.resultados : []);
        estado.textContent = "Listo. Elige «Ver aquí» para probar la vista aislada.";
      } catch (error) {
        estado.textContent = error.message || "No pude realizar la búsqueda.";
      } finally {
        buscarBoton.disabled = false;
      }
    });

    $("webview-render-files").addEventListener("click", async () => {
      const files = [archivoHtml?.files?.[0], archivoCss?.files?.[0], archivoJs?.files?.[0]].filter(Boolean);
      try {
        validarArchivos(files);
        if (!archivoHtml?.files?.[0]) throw new Error("Selecciona primero un archivo HTML.");
        const [html, css, js] = await Promise.all([
          archivoHtml.files[0].text(),
          archivoCss?.files?.[0]?.text() || "",
          archivoJs?.files?.[0]?.text() || "",
        ]);
        cargar("srcdoc", construirSrcdoc(html, css, js));
      } catch (error) {
        estado.textContent = error.message || "No pude renderizar estos archivos.";
      }
    });

    $("webview-mobile").addEventListener("click", () => {
      frame.classList.add("webview-frame-mobile");
      $("webview-mobile").setAttribute("aria-pressed", "true");
      $("webview-desktop").setAttribute("aria-pressed", "false");
    });
    $("webview-desktop").addEventListener("click", () => {
      frame.classList.remove("webview-frame-mobile");
      $("webview-mobile").setAttribute("aria-pressed", "false");
      $("webview-desktop").setAttribute("aria-pressed", "true");
    });

    const tabChat = $("tab-chat");
    const tabWeb = $("tab-web");
    const vistaWeb = $("vista-web");
    tabChat?.addEventListener("click", () => {
      if (vistaWeb) vistaWeb.hidden = true;
      doc.body.classList.remove("nube-vista-web-activa");
      tabChat.setAttribute("aria-selected", "true");
      tabWeb?.setAttribute("aria-selected", "false");
    });
    tabWeb?.addEventListener("click", () => {
      if (vistaWeb) vistaWeb.hidden = false;
      doc.body.classList.add("nube-vista-web-activa");
      tabWeb.setAttribute("aria-selected", "true");
      tabChat?.setAttribute("aria-selected", "false");
    });
  }

  function iniciarCuandoListo(doc, root) {
    if (doc.getElementById("web-search-form")) {
      iniciar(doc, root);
      return true;
    }
    const Observador = root.MutationObserver;
    if (typeof Observador !== "function" || !doc.documentElement) return false;
    const observer = new Observador(() => {
      if (!doc.getElementById("web-search-form")) return;
      observer.disconnect();
      iniciar(doc, root);
    });
    observer.observe(doc.documentElement, { childList: true, subtree: true });
    return true;
  }

  return { validarUrl, validarArchivos, construirSrcdoc, iniciar, iniciarCuandoListo };
});
