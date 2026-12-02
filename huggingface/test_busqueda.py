import unittest

from busqueda import buscar_resultados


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


if __name__ == "__main__":
    unittest.main()
