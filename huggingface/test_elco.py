import tempfile
import unittest
from pathlib import Path

from elco import (
    ElcoCrawler, ElcoIndex, autorizar_elco_admin, buscar_elco, configuracion_rastreo_elco, estado_elco,
    extraer_documento, normalizar_url, renderizar_resultados_elco, robots_permite,
)


class ElcoIndexTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.index = ElcoIndex(Path(self.temp.name) / "elco.sqlite3")

    def tearDown(self):
        self.temp.cleanup()

    def test_normaliza_urls_publicas_y_rechaza_destinos_privados(self):
        self.assertEqual(normalizar_url("HTTPS://Example.org/a#seccion"), "https://example.org/a")
        for url in (
            "file:///C:/privado", "javascript:alert(1)", "https://usuario:clave@example.org",
            "http://127.0.0.1/admin", "http://169.254.169.254/latest/meta-data",
            "http://192.168.1.8/", "https://localhost/",
        ):
            with self.subTest(url=url):
                with self.assertRaises(ValueError):
                    normalizar_url(url)

    def test_sigue_robots_txt_y_deniega_si_el_servidor_no_es_alcanzable(self):
        reglas = "User-agent: *\nDisallow: /privado\nAllow: /privado/publico\n"
        self.assertFalse(robots_permite(reglas, "https://example.org/privado/nota"))
        self.assertTrue(robots_permite(reglas, "https://example.org/privado/publico/nota"))
        self.assertTrue(robots_permite("", "https://example.org/publico", estado_http=404))
        self.assertFalse(robots_permite("", "https://example.org/publico", estado_http=503))

    def test_extrae_texto_y_enlaces_sin_indexar_paginas_noindex(self):
        html = """<html><head><title>Elco búsqueda</title>
        <meta name="description" content="Índice público" /></head><body>
        <nav>Menú que no debe indexarse</nav><main>Matick organiza páginas públicas.
        <a href="/guia">Guía</a><a rel="nofollow" href="/anuncio">Anuncio</a></main>
        <script>clave interna</script></body></html>"""
        doc = extraer_documento("https://example.org/inicio", html)
        self.assertEqual(doc["titulo"], "Elco búsqueda")
        self.assertIn("Matick organiza páginas públicas", doc["texto"])
        self.assertNotIn("Menú que no debe indexarse", doc["texto"])
        self.assertNotIn("clave interna", doc["texto"])
        self.assertEqual(doc["enlaces"], ["https://example.org/guia"])
        noindex = extraer_documento(
            "https://example.org/privado", '<meta name="robots" content="noindex,nofollow"><p>secreto</p>'
        )
        self.assertIsNone(noindex)

    def test_indexa_y_actualiza_sin_duplicar_paginas_y_busca_con_fts(self):
        url = "https://example.org/elco"
        self.assertTrue(self.index.indexar(url, "<title>Elco</title><p>Buscador propio de páginas públicas.</p>"))
        self.assertTrue(self.index.indexar(url, "<title>Elco</title><p>Elco encuentra páginas y documentos.</p>"))
        self.assertEqual(self.index.estadisticas()["paginas"], 1)
        resultados = self.index.buscar("documentos", limite=5)
        self.assertEqual([fila["url"] for fila in resultados], [url])
        self.assertIn("Elco", resultados[0]["titulo"])

    def test_posponer_mueve_la_fecha_de_rastreo_y_no_reintenta_de_inmediato(self):
        url = "https://example.org/reintento"
        self.index.agregar_semilla(url)
        self.index.posponer(url, 600, profundidad=2, prioridad=-1)
        ahora = __import__("time").time()
        self.assertIsNone(self.index.siguiente(ahora=ahora + 30))
        self.assertEqual(self.index.siguiente(ahora=ahora + 700)["url"], url)

    def test_api_elco_expone_resultados_y_estado_sin_rutas_locales(self):
        self.index.indexar("https://example.org/guia", "<title>Guía Elco</title><p>Información pública de búsqueda.</p>")
        datos = buscar_elco(self.index, "búsqueda", limite=5)
        self.assertEqual(datos["consulta"], "búsqueda")
        self.assertEqual(datos["resultados"][0]["url"], "https://example.org/guia")
        self.assertNotIn(self.temp.name, str(estado_elco(self.index, rastreador_activo=False)))
        self.assertEqual(estado_elco(self.index, rastreador_activo=False)["paginas"], 1)
        self.assertFalse(estado_elco(self.index, rastreador_activo=False)["rastreador_activo"])

    def test_solo_el_token_administrador_configurado_autoriza_semillas(self):
        self.assertFalse(autorizar_elco_admin("secreto", ""))
        self.assertFalse(autorizar_elco_admin("incorrecto", "secreto"))
        self.assertTrue(autorizar_elco_admin("secreto", "secreto"))

    def test_rastreador_solo_se_activa_con_habilitacion_y_almacenamiento_persistente(self):
        apagado = configuracion_rastreo_elco({})
        sin_ruta = configuracion_rastreo_elco({"ELCO_ENABLE_CRAWLER": "1", "ELCO_STORAGE_PERSISTENT": "1"})
        sin_volumen = configuracion_rastreo_elco({"ELCO_ENABLE_CRAWLER": "1", "ELCO_DB_PATH": "/data/elco.sqlite3"})
        listo = configuracion_rastreo_elco({
            "ELCO_ENABLE_CRAWLER": "1", "ELCO_DB_PATH": "/data/elco.sqlite3", "ELCO_STORAGE_PERSISTENT": "1",
        })
        self.assertFalse(apagado["habilitado"])
        self.assertFalse(sin_ruta["habilitado"])
        self.assertFalse(sin_volumen["habilitado"])
        self.assertTrue(listo["habilitado"])

    def test_resultados_html_escapan_texto_y_rechazan_enlaces_no_web(self):
        html = renderizar_resultados_elco([
            {"url": "https://example.org/?x=1&y=2", "titulo": "<script>alert(1)</script>", "descripcion": "<b>texto</b>"},
            {"url": "javascript:alert(1)", "titulo": "No seguro", "descripcion": "No debe enlazarse"},
        ])
        self.assertIn("&lt;script&gt;", html)
        self.assertIn("&lt;b&gt;texto&lt;/b&gt;", html)
        self.assertNotIn("<script>", html)
        self.assertNotIn("javascript:", html)

    def test_crawler_no_descarga_rutas_prohibidas_y_solo_indexa_html_publico(self):
        url = "https://example.org/inicio"
        self.index.agregar_semilla(url)
        llamadas = []

        def robots(origen):
            return 200, "User-agent: *\nDisallow: /\n"

        def pagina(direccion):
            llamadas.append(direccion)
            return {"estado": 200, "url_final": direccion, "tipo": "text/html", "html": "<p>no debe descargarse</p>"}

        crawler = ElcoCrawler(self.index, obtener_pagina=pagina, obtener_robots=robots, pausa=0)
        self.assertEqual(crawler.rastrear_una(), "robots_denegado")
        self.assertEqual(llamadas, [])
        self.assertEqual(self.index.estadisticas()["paginas"], 0)

    def test_crawler_rechaza_redireccion_a_un_destino_privado(self):
        url = "https://example.org/inicio"
        self.index.agregar_semilla(url)
        crawler = ElcoCrawler(
            self.index,
            obtener_pagina=lambda _: {"estado": 200, "url_final": "http://127.0.0.1/", "tipo": "text/html", "html": "<p>no</p>"},
            obtener_robots=lambda _: (404, ""),
            pausa=0,
        )
        self.assertEqual(crawler.rastrear_una(), "destino_no_publico")
        self.assertEqual(self.index.estadisticas()["paginas"], 0)

    def test_error_temporal_de_robots_conserva_semilla_y_la_reintenta_despues(self):
        url = "https://example.org/reintentar-robots"
        self.index.agregar_semilla(url)
        llamadas = []
        crawler = ElcoCrawler(
            self.index,
            obtener_pagina=lambda direccion: llamadas.append(direccion),
            obtener_robots=lambda _: (503, ""),
            pausa=0,
        )
        self.assertEqual(crawler.rastrear_una(), "robots_no_disponible")
        self.assertEqual(llamadas, [])
        self.assertEqual(self.index.estadisticas()["pendientes"], 1)
        self.assertIsNone(self.index.siguiente(ahora=__import__("time").time() + 60))


if __name__ == "__main__":
    unittest.main()
