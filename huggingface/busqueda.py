"""Búsqueda web compartida por las interfaces de Matick Nube."""
from html import escape
import re
from urllib.parse import urlsplit

def buscar(consulta):
    import requests
    from ddgs import DDGS

    try:
        filas = DDGS(timeout=5).text(consulta[:300], region="mx-es", max_results=3)
    except Exception:
        filas = []
    if not filas:
        respuesta = requests.get(
            "https://es.wikipedia.org/w/api.php",
            params={
                "action": "query", "generator": "search", "gsrsearch": consulta[:300],
                "gsrlimit": 3, "prop": "extracts|info", "exintro": 1,
                "explaintext": 1, "exsentences": 2, "inprop": "url", "format": "json",
            },
            headers={"User-Agent": "MatickNube/1.0 (huggingface.co/spaces/danymorlet/Matick-Nube)"},
            timeout=5,
        )
        respuesta.raise_for_status()
        filas = [
            {"title": pagina["title"], "href": pagina["fullurl"], "body": pagina.get("extract", "")}
            for pagina in respuesta.json().get("query", {}).get("pages", {}).values()
        ]
    return [
        f"{fila['title']} — {fila.get('body', '')[:700]}\n{fila['href']}"
        for fila in filas
        if urlsplit(fila.get("href", "")).scheme in {"https", "http"}
    ][:3]


def buscar_resultados(consulta, proveedor=buscar):
    consulta_limpia = str(consulta or "").strip()
    if not consulta_limpia or len(consulta_limpia) > 300:
        raise ValueError("Escribe una consulta de hasta 300 caracteres.")
    try:
        fuentes = proveedor(consulta_limpia) or []
    except Exception as error:
        raise RuntimeError("La búsqueda web no está disponible en este momento.") from error

    resultados = []
    for fuente in fuentes:
        texto, separador, enlace = str(fuente).rpartition("\n")
        if not separador:
            continue
        try:
            url = urlsplit(enlace.strip())
            if (url.scheme.lower() not in {"http", "https"} or not url.hostname
                    or url.username or url.password):
                continue
        except ValueError:
            continue
        titulo, separador, resumen = texto.partition(" — ")
        if not separador:
            titulo, resumen = texto, ""
        resultados.append({
            "titulo": titulo.strip()[:200] or "Resultado web",
            "resumen": resumen.strip()[:800],
            "url": url.geturl(),
        })
        if len(resultados) == 3:
            break
    return {"consulta": consulta_limpia, "resultados": resultados}


def validar_direccion_web(valor):
    """Normaliza una dirección segura para mostrarla dentro de un iframe aislado."""
    direccion = str(valor or "").strip()
    if not direccion:
        raise ValueError("Escribe una dirección web.")
    if not re.match(r"^[a-z][a-z0-9+.-]*://", direccion, flags=re.IGNORECASE):
        direccion = "https://" + direccion
    try:
        url = urlsplit(direccion)
        hostname = (url.hostname or "").lower()
        _ = url.port
    except ValueError as error:
        raise ValueError("La dirección no tiene un formato válido.") from error
    if url.scheme.lower() not in {"http", "https"} or not hostname:
        raise ValueError("La vista web solo admite HTTP o HTTPS.")
    if url.username or url.password:
        raise ValueError("Quita el usuario y la contraseña de la dirección.")
    if url.scheme.lower() == "http" and hostname not in {"localhost", "127.0.0.1", "::1"}:
        raise ValueError("Los sitios externos deben usar HTTPS; HTTP se permite solo en localhost.")
    return url.geturl()


def crear_vista_previa(direccion):
    """Construye un marco aislado para una página HTTPS o una dirección local."""
    url = escape(validar_direccion_web(direccion), quote=True)
    return (
        '<div class="nube-web-frame-wrap">'
        f'<iframe src="{url}" title="Vista web aislada" sandbox="allow-scripts" '
        'referrerpolicy="no-referrer" loading="lazy" '
        'style="width:100%;height:min(65vh,760px);min-height:340px;border:1px solid #e3d8c4;border-radius:12px;background:#fff"></iframe>'
        '</div>'
    )


def renderizar_resultados(datos):
    """Renderiza resultados de búsqueda escapando el texto no confiable."""
    filas = (datos or {}).get("resultados") or []
    tarjetas = []
    for fila in filas[:3]:
        try:
            url = urlsplit(str(fila.get("url") or ""))
            _ = url.port
        except ValueError:
            continue
        if (url.scheme.lower() not in {"http", "https"} or not url.hostname
                or url.username or url.password):
            continue
        enlace = escape(url.geturl(), quote=True)
        titulo = escape(str(fila.get("titulo") or "Resultado web")[:200])
        resumen = escape(str(fila.get("resumen") or "")[:800])
        tarjetas.append(
            '<article class="nube-web-source" style="padding:14px;margin:10px 0;border:1px solid #f0d186;border-radius:12px;background:#fff">'
            f'<h3 style="margin:0 0 8px">{titulo}</h3><p>{resumen}</p>'
            f'<p><code>{enlace}</code></p>'
            f'<a href="{enlace}" target="_blank" rel="noopener noreferrer">Abrir en otra pestaña</a>'
            '</article>'
        )
    return "".join(tarjetas) or "<p>No encontré fuentes para esa búsqueda.</p>"
