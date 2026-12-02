import unittest

from busqueda import buscar_resultados, crear_vista_previa, renderizar_resultados


class BusquedaWebTest(unittest.TestCase):
    def test_normaliza_consulta_y_formatea_hasta_tres_fuentes(self):
        consultas = []

        def proveedor(consulta):
            consultas.append(consulta)
            return [
                f"Título {i} — Resumen {i}\nhttps://ejemplo.com/{i}"
                for i in range(5)
            ]

        resultado = buscar_resultados("  Matick web  ", proveedor)

        self.assertEqual(consultas, ["Matick web"])
        self.assertEqual(resultado["consulta"], "Matick web")
        self.assertEqual(len(resultado["resultados"]), 3)
        self.assertEqual(resultado["resultados"][0]["titulo"], "Título 0")
        self.assertEqual(resultado["resultados"][0]["url"], "https://ejemplo.com/0")

    def test_rechaza_consultas_vacias_o_mayores_a_300_sin_llamar_proveedor(self):
        llamadas = []
        proveedor = lambda q: llamadas.append(q) or []

        for consulta in (" ", "x" * 301):
            with self.subTest(consulta=len(consulta)):
                with self.assertRaises(ValueError):
                    buscar_resultados(consulta, proveedor)

        self.assertEqual(llamadas, [])

    def test_descarta_url_insegura_y_trunca_campos_publicados(self):
        fuentes = [
            "Con credenciales — Se descarta\nhttps://usuario:clave@ejemplo.com",
            "Esquema inseguro — Se descarta\njavascript://alert(1)",
            "T" * 250 + " — " + "R" * 900 + "\nhttps://ejemplo.com/valido",
        ]

        resultado = buscar_resultados("consulta", lambda _: fuentes)

        self.assertEqual(len(resultado["resultados"]), 1)
        self.assertEqual(len(resultado["resultados"][0]["titulo"]), 200)
        self.assertEqual(len(resultado["resultados"][0]["resumen"]), 800)

    def test_devuelve_error_generico_si_falla_el_proveedor(self):
        def fallar(_):
            raise RuntimeError("detalle privado del proveedor")

        with self.assertRaisesRegex(RuntimeError, "búsqueda web no está disponible") as error:
            buscar_resultados("consulta", fallar)

        self.assertNotIn("detalle privado", str(error.exception))

    def test_renderiza_fuentes_escapando_texto_y_enlaces(self):
        html = renderizar_resultados({"resultados": [{
            "titulo": '<script>alert("x")</script>',
            "resumen": '<img src=x onerror="alert(1)">',
            "url": "https://ejemplo.com/?a=1&b=2",
        }]})

        self.assertNotIn("<script>alert", html)
        self.assertIn("&lt;script&gt;", html)
        self.assertIn("&lt;img", html)
        self.assertIn('href="https://ejemplo.com/?a=1&amp;b=2"', html)
        self.assertIn('target="_blank" rel="noopener noreferrer"', html)

    def test_crea_vista_aislada_y_rechaza_direcciones_inseguras(self):
        html = crear_vista_previa("example.com/docs")

        self.assertIn('src="https://example.com/docs"', html)
        self.assertIn('sandbox="allow-scripts"', html)
        self.assertIn('referrerpolicy="no-referrer"', html)
        self.assertIn('src="http://localhost:7860"', crear_vista_previa("http://localhost:7860"))

        for url in ("javascript:alert(1)", "javascript://alert(1)", "http://example.com", "https://user:pass@example.com"):
            with self.subTest(url=url):
                with self.assertRaises(ValueError):
                    crear_vista_previa(url)


if __name__ == "__main__":
    unittest.main()
