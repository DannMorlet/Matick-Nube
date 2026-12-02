"""Búsqueda web compartida por las interfaces de Matick Nube."""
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
