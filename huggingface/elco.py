"""Índice propio de Elco: rastreo público, respetuoso y de una sola cola."""
from __future__ import annotations

from html.parser import HTMLParser
import html
import os
import ipaddress
import re
import socket
import sqlite3
import time
from pathlib import Path
from contextlib import contextmanager
import hmac
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlsplit, urlunsplit
from urllib.robotparser import RobotFileParser
from urllib.request import HTTPRedirectHandler, Request, build_opener
import xml.etree.ElementTree as ET


AGENTE = "ElcoBot/0.1 (+https://danymorlet-matick-nube.hf.space/elco-bot)"
MAX_URL = 2048
MAX_HTML_BYTES = 1_000_000
MAX_ROBOTS_BYTES = 512_000
MAX_SITEMAP_BYTES = 2_000_000
MAX_ENLACES = 100
MAX_PROFUNDIDAD = 6
REVISITA_SEGUNDOS = 30 * 24 * 60 * 60
ROBOTS_TTL = 24 * 60 * 60
OMITIR_HTML = {"script", "style", "noscript", "svg", "iframe", "form", "nav", "footer", "header", "button", "template"}


def normalizar_url(valor: str) -> str:
    """Acepta HTTP(S) público, quita fragmentos y rechaza destinos locales."""
    direccion = str(valor or "").strip()
    if not direccion or len(direccion) > MAX_URL:
        raise ValueError("La dirección está vacía o supera el límite permitido.")
    if not re.match(r"^[a-z][a-z0-9+.-]*://", direccion, flags=re.IGNORECASE):
        direccion = "https://" + direccion
    try:
        partes = urlsplit(direccion)
        host = (partes.hostname or "").rstrip(".").encode("idna").decode("ascii").lower()
        puerto = partes.port
    except (UnicodeError, ValueError) as error:
        raise ValueError("La dirección web no tiene un formato válido.") from error
    esquema = partes.scheme.lower()
    if esquema not in {"http", "https"} or not host or partes.username or partes.password:
        raise ValueError("Elco solo admite páginas HTTP/HTTPS públicas, sin credenciales.")
    if host in {"localhost", "localhost.localdomain"} or host.endswith((".localhost", ".local", ".internal", ".lan")):
        raise ValueError("Elco no puede rastrear direcciones locales o privadas.")
    if puerto not in (None, 80, 443):
        raise ValueError("Elco solo rastrea los puertos web estándar 80 y 443.")
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None
    if ip is not None and not ip.is_global:
        raise ValueError("Elco no puede rastrear direcciones IP privadas o reservadas.")
    netloc = host
    if puerto and puerto != (443 if esquema == "https" else 80):
        netloc += f":{puerto}"
    ruta = partes.path or "/"
    return urlunsplit((esquema, netloc, ruta, partes.query, ""))


def validar_dns_publico(direccion: str) -> None:
    """Revisa cada IP resuelta para reducir riesgos de SSRF y DNS local."""
    url = normalizar_url(direccion)
    host = urlsplit(url).hostname or ""
    try:
        ip = ipaddress.ip_address(host)
        ips = [ip]
    except ValueError:
        try:
            ips = [ipaddress.ip_address(item[4][0]) for item in socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)]
        except (OSError, ValueError) as error:
            raise ValueError("No se pudo comprobar que el destino sea público.") from error
    if not ips or any(not ip.is_global for ip in ips):
        raise ValueError("Elco solo puede conectarse a direcciones IP públicas.")


def robots_permite(reglas: str, direccion: str, estado_http: int = 200) -> bool:
    """Evalúa robots.txt; ante errores del servidor o permisos explícitos, se detiene."""
    if estado_http in {401, 403, 429} or estado_http >= 500:
        return False
    if 400 <= estado_http < 500:
        return True
    try:
        url = normalizar_url(direccion)
    except ValueError:
        return False
    partes = urlsplit(url)
    if partes.path == "/robots.txt":
        return True
    agente = AGENTE.split("/", 1)[0].split(";", 1)[0].lower()
    grupos: list[tuple[list[str], list[tuple[str, str]]]] = []
    agentes: list[str] = []
    reglas_grupo: list[tuple[str, str]] = []
    ya_hay_reglas = False
    for linea in str(reglas or "").splitlines():
        linea = linea.split("#", 1)[0].strip()
        clave, separador, valor = linea.partition(":")
        if not separador:
            continue
        clave, valor = clave.strip().lower(), valor.strip()
        if clave == "user-agent":
            if agentes and ya_hay_reglas:
                grupos.append((agentes, reglas_grupo))
                agentes, reglas_grupo, ya_hay_reglas = [], [], False
            agentes.append(valor.lower())
        elif clave in {"allow", "disallow"} and agentes:
            ya_hay_reglas = True
            if valor:
                reglas_grupo.append((clave, valor))
    if agentes:
        grupos.append((agentes, reglas_grupo))
    exactos = [reglas_grupo for user_agents, reglas_grupo in grupos if any(agente in ua for ua in user_agents if ua != "*")]
    aplicables = exactos or [reglas_grupo for user_agents, reglas_grupo in grupos if "*" in user_agents]
    ruta = partes.path or "/"
    if partes.query:
        ruta += "?" + partes.query
    coincidencias = []
    for reglas_grupo in aplicables:
        for accion, patron in reglas_grupo:
            termina = patron.endswith("$")
            base = patron[:-1] if termina else patron
            regex = "^" + re.escape(base).replace(r"\*", ".*") + ("$" if termina else "")
            if re.search(regex, ruta):
                coincidencias.append((len(base.replace("*", "")), accion))
    if not coincidencias:
        return True
    mayor = max(longitud for longitud, _ in coincidencias)
    return any(accion == "allow" for longitud, accion in coincidencias if longitud == mayor)


def extraer_sitemaps(reglas: str, origen: str) -> list[str]:
    encontrados = []
    for linea in str(reglas or "").splitlines():
        clave, separador, valor = linea.partition(":")
        if separador and clave.strip().lower() == "sitemap":
            try:
                encontrados.append(normalizar_url(urljoin(origen, valor.strip())))
            except ValueError:
                continue
    return list(dict.fromkeys(encontrados[:20]))


class _LectorHTML(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.titulo = []
        self.descripcion = ""
        self.robots = ""
        self.canonica = ""
        self.texto = []
        self.enlaces = []
        self.ignorar = 0
        self.en_titulo = False
        self.nofollow = False

    def handle_starttag(self, tag, atributos):
        attrs = {str(k).lower(): (v or "") for k, v in atributos}
        if tag in OMITIR_HTML:
            self.ignorar += 1
            return
        if self.ignorar:
            return
        if tag == "title":
            self.en_titulo = True
        elif tag == "meta":
            nombre = attrs.get("name", "").lower()
            if nombre == "description" and not self.descripcion:
                self.descripcion = attrs.get("content", "")
            if nombre in {"robots", "googlebot"}:
                self.robots += "," + attrs.get("content", "")
            if nombre == "robots" and "nofollow" in attrs.get("content", "").lower():
                self.nofollow = True
        elif tag == "link" and "canonical" in attrs.get("rel", "").lower().split():
            self.canonica = attrs.get("href", "")
        elif tag == "a" and attrs.get("href") and "nofollow" not in attrs.get("rel", "").lower().split():
            self.enlaces.append(attrs["href"])
        if tag in {"p", "div", "li", "br", "h1", "h2", "h3", "article", "section"}:
            self.texto.append(" ")

    def handle_endtag(self, tag):
        if tag in OMITIR_HTML and self.ignorar:
            self.ignorar -= 1
            return
        if not self.ignorar and tag == "title":
            self.en_titulo = False
        if not self.ignorar and tag in {"p", "div", "li", "br", "h1", "h2", "h3", "article", "section"}:
            self.texto.append(" ")

    def handle_data(self, data):
        if self.ignorar:
            return
        limpio = re.sub(r"\s+", " ", data).strip()
        if not limpio:
            return
        if self.en_titulo:
            self.titulo.append(limpio)
        else:
            self.texto.append(limpio)


def extraer_documento(direccion: str, html: str, cabeceras: dict | None = None) -> dict | None:
    """Extrae texto visible, metadatos y enlaces; descarta páginas con noindex."""
    url = normalizar_url(direccion)
    lector = _LectorHTML()
    try:
        lector.feed(str(html or ""))
        lector.close()
    except Exception:
        return None
    xrobots = " ".join(str(v) for k, v in (cabeceras or {}).items() if str(k).lower() == "x-robots-tag")
    directivas = (lector.robots + "," + xrobots).lower()
    if re.search(r"(?:^|[,\s])noindex(?:$|[,\s])", directivas):
        return None
    texto = re.sub(r"\s+", " ", " ".join(lector.texto)).strip()[:30_000]
    if not texto:
        return None
    canonica = url
    if lector.canonica:
        try:
            canonica = normalizar_url(urljoin(url, lector.canonica))
        except ValueError:
            pass
    enlaces = []
    if not lector.nofollow and "nofollow" not in directivas:
        for enlace in lector.enlaces:
            try:
                limpio = normalizar_url(urljoin(url, enlace))
            except ValueError:
                continue
            if limpio not in enlaces:
                enlaces.append(limpio)
            if len(enlaces) >= MAX_ENLACES:
                break
    return {
        "url": canonica,
        "titulo": re.sub(r"\s+", " ", " ".join(lector.titulo)).strip()[:250] or urlsplit(canonica).hostname,
        "descripcion": re.sub(r"\s+", " ", lector.descripcion).strip()[:500],
        "texto": texto,
        "enlaces": enlaces,
    }


class ElcoIndex:
    """Índice persistible en SQLite/FTS5 para arrancar un nodo de Elco."""
    def __init__(self, ruta):
        self.ruta = str(ruta)
        Path(self.ruta).parent.mkdir(parents=True, exist_ok=True)
        with self._conexion() as db:
            db.execute("CREATE TABLE IF NOT EXISTS paginas (id INTEGER PRIMARY KEY, url TEXT NOT NULL UNIQUE, titulo TEXT NOT NULL, descripcion TEXT NOT NULL, texto TEXT NOT NULL, actualizada REAL NOT NULL, profundidad INTEGER NOT NULL DEFAULT 0)")
            db.execute("CREATE VIRTUAL TABLE IF NOT EXISTS paginas_fts USING fts5(url UNINDEXED, titulo, descripcion, texto, tokenize='unicode61 remove_diacritics 2')")
            db.execute("CREATE TABLE IF NOT EXISTS frontera (url TEXT PRIMARY KEY, profundidad INTEGER NOT NULL DEFAULT 0, tipo TEXT NOT NULL DEFAULT 'pagina', prioridad INTEGER NOT NULL DEFAULT 0, disponible REAL NOT NULL, intentos INTEGER NOT NULL DEFAULT 0)")

    @contextmanager
    def _conexion(self):
        db = sqlite3.connect(self.ruta, timeout=20)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA busy_timeout=20000")
        db.execute("PRAGMA journal_mode=WAL")
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def agregar_semilla(self, direccion: str, profundidad: int = 0, tipo: str = "pagina", prioridad: int = 10, disponible: float | None = None) -> bool:
        url = normalizar_url(direccion)
        if tipo not in {"pagina", "sitemap"}:
            raise ValueError("El tipo de semilla no es válido.")
        with self._conexion() as db:
            cur = db.execute(
                "INSERT INTO frontera(url,profundidad,tipo,prioridad,disponible) VALUES(?,?,?,?,?) "
                "ON CONFLICT(url) DO UPDATE SET profundidad=MIN(frontera.profundidad,excluded.profundidad), "
                "tipo=excluded.tipo, prioridad=MAX(frontera.prioridad,excluded.prioridad), disponible=MIN(frontera.disponible,excluded.disponible)",
                (url, max(0, int(profundidad)), tipo, int(prioridad), float(disponible if disponible is not None else time.time()),),
            )
            return cur.rowcount > 0

    def siguiente(self, ahora: float | None = None) -> dict | None:
        with self._conexion() as db:
            fila = db.execute("SELECT url,profundidad,tipo,prioridad,intentos FROM frontera WHERE disponible<=? ORDER BY prioridad DESC,disponible,url LIMIT 1", (float(ahora if ahora is not None else time.time()),)).fetchone()
            return dict(fila) if fila else None

    def posponer(self, direccion: str, segundos: float, profundidad: int = 0, tipo: str = "pagina", prioridad: int = 0) -> None:
        url = normalizar_url(direccion)
        disponible = time.time() + max(1, float(segundos))
        with self._conexion() as db:
            db.execute(
                "INSERT INTO frontera(url,profundidad,tipo,prioridad,disponible,intentos) VALUES(?,?,?,?,?,1) "
                "ON CONFLICT(url) DO UPDATE SET profundidad=MIN(frontera.profundidad,excluded.profundidad), "
                "tipo=excluded.tipo, prioridad=excluded.prioridad, disponible=excluded.disponible, "
                "intentos=frontera.intentos+1",
                (url, max(0, int(profundidad)), tipo, int(prioridad), disponible),
            )

    def terminar(self, direccion: str, revisitar: float | None = None, profundidad: int = 0) -> None:
        url = normalizar_url(direccion)
        with self._conexion() as db:
            db.execute("DELETE FROM frontera WHERE url=?", (url,))
        if revisitar is not None:
            self.agregar_semilla(url, profundidad, prioridad=-10, disponible=time.time() + max(60, revisitar))

    def indexar(self, direccion: str, html: str, cabeceras: dict | None = None, profundidad: int = 0) -> bool:
        doc = extraer_documento(direccion, html, cabeceras)
        if not doc:
            return False
        ahora = time.time()
        with self._conexion() as db:
            anterior = db.execute("SELECT id FROM paginas WHERE url=?", (doc["url"],)).fetchone()
            if anterior:
                page_id = int(anterior["id"])
                db.execute("UPDATE paginas SET titulo=?,descripcion=?,texto=?,actualizada=?,profundidad=? WHERE id=?", (doc["titulo"], doc["descripcion"], doc["texto"], ahora, profundidad, page_id))
                db.execute("DELETE FROM paginas_fts WHERE rowid=?", (page_id,))
            else:
                cur = db.execute("INSERT INTO paginas(url,titulo,descripcion,texto,actualizada,profundidad) VALUES(?,?,?,?,?,?)", (doc["url"], doc["titulo"], doc["descripcion"], doc["texto"], ahora, profundidad))
                page_id = int(cur.lastrowid)
            db.execute("INSERT INTO paginas_fts(rowid,url,titulo,descripcion,texto) VALUES(?,?,?,?,?)", (page_id, doc["url"], doc["titulo"], doc["descripcion"], doc["texto"]))
        return True

    def buscar(self, consulta: str, limite: int = 10) -> list[dict]:
        consulta = str(consulta or "").strip()
        if not consulta or len(consulta) > 300:
            raise ValueError("Escribe una búsqueda de hasta 300 caracteres.")
        tokens = re.findall(r"[^\W_]+", consulta, flags=re.UNICODE)[:10]
        if not tokens:
            return []
        fts = " OR ".join('"' + token.replace('"', '') + '"*' for token in tokens)
        limite = max(1, min(int(limite), 20))
        with self._conexion() as db:
            filas = db.execute(
                "SELECT p.url,p.titulo,p.descripcion,p.texto,p.actualizada,bm25(paginas_fts) AS ranking "
                "FROM paginas_fts JOIN paginas p ON p.id=paginas_fts.rowid "
                "WHERE paginas_fts MATCH ? ORDER BY ranking ASC,p.actualizada DESC LIMIT ?",
                (fts, limite),
            ).fetchall()
        resultados = []
        for fila in filas:
            texto = str(fila["texto"] or "")
            fragmento = texto[:260]
            for token in tokens:
                posicion = texto.casefold().find(token.casefold())
                if posicion >= 0:
                    fragmento = ("…" if posicion > 60 else "") + texto[max(0, posicion - 60):posicion + 200]
                    break
            resultados.append({"url": fila["url"], "titulo": fila["titulo"], "descripcion": fila["descripcion"] or fragmento, "actualizada": float(fila["actualizada"]), "ranking": float(fila["ranking"])})
        return resultados

    def estadisticas(self) -> dict:
        with self._conexion() as db:
            paginas = int(db.execute("SELECT count(*) FROM paginas").fetchone()[0])
            pendientes = int(db.execute("SELECT count(*) FROM frontera").fetchone()[0])
            ultima = db.execute("SELECT MAX(actualizada) FROM paginas").fetchone()[0]
        return {"paginas": paginas, "pendientes": pendientes, "ultima_actualizacion": float(ultima) if ultima is not None else None, "motor": "SQLite FTS5"}


def buscar_elco(indice: ElcoIndex, consulta: str, limite: int = 10) -> dict:
    """Devuelve una respuesta pública estable para la búsqueda de Elco."""
    texto = str(consulta or "").strip()
    if not texto or len(texto) > 300:
        raise ValueError("Escribe una búsqueda de hasta 300 caracteres.")
    resultados = indice.buscar(texto, limite=limite)
    return {"consulta": texto, "resultados": resultados, "total": len(resultados), "motor": "Elco · SQLite FTS5"}


def renderizar_resultados_elco(resultados: list[dict]) -> str:
    """Genera enlaces seguros para la interfaz web de Elco."""
    tarjetas = []
    for fila in resultados or []:
        try:
            url = normalizar_url(fila.get("url", ""))
        except ValueError:
            continue
        titulo = html.escape(str(fila.get("titulo", "Página pública")))
        descripcion = html.escape(str(fila.get("descripcion", "")))
        direccion = html.escape(url, quote=True)
        tarjetas.append(
            '<article class="elco-resultado"><a href="' + direccion + '" target="_blank" rel="noopener noreferrer">'
            + titulo + '</a><p>' + descripcion + '</p><small>' + direccion + '</small></article>'
        )
    if not tarjetas:
        return '<p class="elco-vacio">Elco aún no tiene páginas indexadas para esta búsqueda.</p>'
    return '<div class="elco-resultados">' + "".join(tarjetas) + '</div>'


def estado_elco(indice: ElcoIndex, rastreador_activo: bool = False) -> dict:
    """Expone contadores y estado operativo sin revelar rutas locales."""
    datos = indice.estadisticas()
    return {
        "estado": "rastreo_activo" if rastreador_activo else "búsqueda_disponible",
        "paginas": datos["paginas"],
        "pendientes": datos["pendientes"],
        "ultima_actualizacion": datos["ultima_actualizacion"],
        "motor": datos["motor"],
        "rastreador_activo": bool(rastreador_activo),
    }


def autorizar_elco_admin(token: str | None, configurado: str | None) -> bool:
    """Autoriza operaciones de siembra solo si existe un secreto configurado."""
    secreto = str(configurado or "")
    recibido = str(token or "")
    return bool(secreto and recibido and hmac.compare_digest(recibido, secreto))


def configuracion_rastreo_elco(entorno: dict | None = None) -> dict:
    """Evita arrancar un rastreador con índice efímero o sin habilitación explícita."""
    valores = os.environ if entorno is None else entorno
    ruta = str(valores.get("ELCO_DB_PATH") or "").strip()
    persistente = str(valores.get("ELCO_STORAGE_PERSISTENT") or "").strip() == "1"
    solicitado = str(valores.get("ELCO_ENABLE_CRAWLER") or "").strip() == "1"
    return {"habilitado": bool(solicitado and ruta and persistente), "ruta_db": ruta or None, "almacenamiento_persistente": persistente}


def _robots_desde_texto(texto: str) -> tuple[RobotFileParser, list[str]]:
    parser = RobotFileParser()
    parser.parse(str(texto or "").splitlines())
    return parser, extraer_sitemaps(texto, "https://elco.invalid/")


def _leer_respuesta(url: str, max_bytes: int) -> dict:
    url = normalizar_url(url)
    validar_dns_publico(url)
    agente = AGENTE

    class RedireccionesPublicas(HTTPRedirectHandler):
        cuenta = 0
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            self.cuenta += 1
            if self.cuenta > 5:
                raise ValueError("La página redirigió demasiadas veces.")
            destino = normalizar_url(urljoin(req.full_url, newurl))
            validar_dns_publico(destino)
            return super().redirect_request(req, fp, code, msg, headers, destino)

    solicitud = Request(url, headers={"User-Agent": agente, "Accept": "text/html,application/xml,text/xml;q=0.9,*/*;q=0.1"})
    opener = build_opener(RedireccionesPublicas())
    try:
        with opener.open(solicitud, timeout=8) as respuesta:
            final = normalizar_url(respuesta.geturl())
            validar_dns_publico(final)
            datos = respuesta.read(max_bytes + 1)
            return {"estado": int(respuesta.status), "url_final": final, "tipo": respuesta.headers.get_content_type(), "cabeceras": dict(respuesta.headers.items()), "cuerpo": datos}
    except HTTPError as error:
        return {"estado": int(error.code), "url_final": url, "tipo": error.headers.get_content_type() if error.headers else "", "cabeceras": dict(error.headers.items()) if error.headers else {}, "cuerpo": b""}
    except (URLError, TimeoutError, OSError) as error:
        raise RuntimeError("El sitio no respondió al rastreador Elco.") from error


def obtener_robots(origen: str) -> tuple[int, str]:
    resultado = _leer_respuesta(urljoin(origen, "/robots.txt"), MAX_ROBOTS_BYTES)
    if len(resultado["cuerpo"]) > MAX_ROBOTS_BYTES:
        return 500, ""
    return resultado["estado"], resultado["cuerpo"].decode("utf-8", errors="replace")


def obtener_pagina(direccion: str) -> dict:
    resultado = _leer_respuesta(direccion, MAX_HTML_BYTES)
    if len(resultado["cuerpo"]) > MAX_HTML_BYTES:
        resultado["estado"] = 413
        return resultado
    charset = "utf-8"
    for clave, valor in resultado["cabeceras"].items():
        if str(clave).lower() == "content-type":
            coincide = re.search(r"charset=([\w.-]+)", str(valor), re.I)
            if coincide:
                charset = coincide.group(1)
    resultado["html"] = resultado["cuerpo"].decode(charset, errors="replace")
    return resultado


def _parsear_sitemap(texto: str) -> tuple[str, list[str]]:
    if len(texto.encode("utf-8", errors="ignore")) > MAX_SITEMAP_BYTES:
        raise ValueError("El mapa del sitio supera el límite permitido.")
    raiz = ET.fromstring(texto)
    etiqueta = raiz.tag.rsplit("}", 1)[-1].lower()
    tipo = "sitemap" if etiqueta == "sitemapindex" else "pagina"
    enlaces = []
    for elemento in raiz.iter():
        if elemento.tag.rsplit("}", 1)[-1].lower() != "loc" or not (elemento.text or "").strip():
            continue
        try:
            enlaces.append(normalizar_url(elemento.text.strip()))
        except ValueError:
            continue
        if len(enlaces) >= 5000:
            break
    return tipo, list(dict.fromkeys(enlaces))


class ElcoCrawler:
    """Un trabajador serial con respeto a robots, límites de bytes y reintentos espaciados."""
    def __init__(self, indice: ElcoIndex, obtener_pagina=obtener_pagina, obtener_robots=obtener_robots, pausa: float = 2.0):
        self.indice = indice
        self.obtener_pagina = obtener_pagina
        self.obtener_robots = obtener_robots
        self.pausa = max(0.0, float(pausa))
        self._robots_cache: dict[str, tuple[float, int, str]] = {}
        self._ultimo_por_origen: dict[str, float] = {}

    def _esperar_origen(self, origen: str) -> None:
        ahora = time.monotonic()
        anterior = self._ultimo_por_origen.get(origen, 0.0)
        restante = self.pausa - (ahora - anterior)
        if restante > 0:
            time.sleep(restante)
        self._ultimo_por_origen[origen] = time.monotonic()

    def _obtener_reglas(self, origen: str) -> tuple[int, str]:
        ahora = time.time()
        cache = self._robots_cache.get(origen)
        if cache and ahora - cache[0] < ROBOTS_TTL:
            return cache[1], cache[2]
        self._esperar_origen(origen)
        try:
            estado, reglas = self.obtener_robots(origen)
        except Exception:
            estado, reglas = 503, ""
        self._robots_cache[origen] = (ahora, int(estado), str(reglas or ""))
        return int(estado), str(reglas or "")

    def rastrear_una(self) -> str:
        item = self.indice.siguiente()
        if not item:
            return "sin_pendientes"
        url, profundidad, tipo = item["url"], int(item["profundidad"]), item["tipo"]
        partes = urlsplit(url)
        origen = f"{partes.scheme}://{partes.netloc}"
        estado_robots, reglas = self._obtener_reglas(origen)
        if estado_robots in {401, 403}:
            self.indice.terminar(url)
            return "robots_no_disponible"
        if estado_robots == 429 or estado_robots >= 500:
            self.indice.posponer(url, 24 * 60 * 60, profundidad, tipo, -5)
            return "robots_no_disponible"
        if not robots_permite(reglas, url, estado_http=estado_robots):
            self.indice.posponer(url, 7 * 24 * 60 * 60, profundidad, tipo, -5)
            return "robots_denegado"
        if profundidad > MAX_PROFUNDIDAD:
            self.indice.terminar(url)
            return "profundidad_maxima"
        for sitemap in extraer_sitemaps(reglas, origen):
            self.indice.agregar_semilla(sitemap, profundidad, "sitemap", 20)
        try:
            self._esperar_origen(origen)
            respuesta = self.obtener_pagina(url)
            final = normalizar_url(respuesta.get("url_final") or url)
        except ValueError:
            self.indice.terminar(url)
            return "destino_no_publico"
        except Exception:
            self.indice.posponer(url, min(24 * 60 * 60, 60 * (2 ** min(item["intentos"], 10))), profundidad, tipo, -1)
            return "error_de_red"
        estado = int(respuesta.get("estado", 0))
        if estado < 200 or estado >= 300:
            self.indice.posponer(url, 24 * 60 * 60, profundidad, tipo, -2)
            return "error_http"
        tipo_contenido = str(respuesta.get("tipo") or "").split(";", 1)[0].strip().lower()
        html = str(respuesta.get("html") or "")
        if tipo == "sitemap":
            if tipo_contenido not in {"application/xml", "text/xml", "application/sitemap+xml"}:
                self.indice.terminar(url)
                return "sitemap_no_valido"
            try:
                tipo_hijo, urls = _parsear_sitemap(html)
            except (ET.ParseError, ValueError):
                self.indice.terminar(url)
                return "sitemap_no_valido"
            for hijo in urls:
                self.indice.agregar_semilla(hijo, profundidad + 1, tipo_hijo, 20 if tipo_hijo == "sitemap" else 10)
            self.indice.terminar(url)
            return "sitemap_procesado"
        if tipo_contenido != "text/html" or not html:
            self.indice.terminar(url)
            return "no_es_html"
        if len(html.encode("utf-8", errors="replace")) > MAX_HTML_BYTES:
            self.indice.terminar(url)
            return "pagina_demasiado_grande"
        doc = extraer_documento(final, html, respuesta.get("cabeceras") or {})
        if not doc:
            self.indice.terminar(url, REVISITA_SEGUNDOS, profundidad)
            return "noindex_o_sin_texto"
        self.indice.indexar(final, html, respuesta.get("cabeceras") or {}, profundidad)
        self.indice.terminar(url, REVISITA_SEGUNDOS, profundidad)
        if profundidad < MAX_PROFUNDIDAD:
            for enlace in doc["enlaces"]:
                self.indice.agregar_semilla(enlace, profundidad + 1, "pagina", 1)
        return "indexada"
