import sys
import types
import unittest
from unittest.mock import MagicMock, patch

# Stubs mínimos por si el entorno local de pruebas no tiene todas las deps de HF Space
for _mod in ("requests", "huggingface_hub", "fitz", "pymupdf", "ddgs", "PIL", "PIL.Image"):
    if _mod not in sys.modules:
        sys.modules[_mod] = types.ModuleType(_mod)
sys.modules["PIL"].Image = sys.modules["PIL.Image"]
sys.modules["PIL"].ImageOps = MagicMock()

if not hasattr(sys.modules["requests"], "RequestException"):
    sys.modules["requests"].RequestException = Exception
if not hasattr(sys.modules["requests"], "get"):
    sys.modules["requests"].get = MagicMock()
if not hasattr(sys.modules["requests"], "post"):
    sys.modules["requests"].post = MagicMock()
if not hasattr(sys.modules["huggingface_hub"], "hf_hub_download"):
    sys.modules["huggingface_hub"].hf_hub_download = MagicMock()
if not hasattr(sys.modules["ddgs"], "DDGS"):
    sys.modules["ddgs"].DDGS = MagicMock()

import fastapi.dependencies.utils as _fdu
_fdu.ensure_multipart_is_installed = lambda: None

from fastapi.testclient import TestClient

import app as matick_app


class MatickNubeAppTest(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(matick_app.app, raise_server_exceptions=False)

    def test_oauth_cimd_metadata(self):
        res = self.client.get("/.well-known/oauth-cimd")
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["client_id"], "https://danymorlet-matick-nube.hf.space/.well-known/oauth-cimd")
        self.assertEqual(data["redirect_uris"], ["morletreloj://oauth/callback"])
        self.assertEqual(data["token_endpoint_auth_method"], "none")
        self.assertIn("authorization_code", data["grant_types"])

    def test_cuenta_sin_token_devuelve_401(self):
        res = self.client.get("/api/cuenta")
        self.assertEqual(res.status_code, 401)

    @patch("app.requests.get")
    def test_cuenta_con_token_valido(self, mock_get):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.ok = True
        mock_resp.json.return_value = {"preferred_username": "danymorlet", "name": "Morlet"}
        mock_get.return_value = mock_resp

        res = self.client.get("/api/cuenta", headers={"Authorization": "Bearer hf_test_token"})
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertTrue(data["conectada"])
        self.assertEqual(data["usuario"], "danymorlet")

    @patch("app.requests.get")
    def test_estado_incluye_modelo(self, mock_get):
        mock_resp = MagicMock()
        mock_resp.ok = True
        mock_get.return_value = mock_resp

        res = self.client.get("/api/estado")
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertTrue(data["disponible"])
        self.assertEqual(data["estado"], "En línea")
        self.assertEqual(data["modelo"], matick_app.MODELO_NOMBRE)

    def test_chat_acepta_campo_modo_y_valida_vacio(self):
        res = self.client.post("/api/chat", data={"texto": "", "historial": "[]", "web": "auto", "modo": "normal"})
        self.assertEqual(res.status_code, 400)


    @patch("app.buscar")
    def test_buscar_web_devuelve_fuentes_estructuradas(self, mock_buscar):
        mock_buscar.return_value = ["Matick — Sitio oficial y documentación.\nhttps://example.com/docs"]
        res = self.client.get("/api/web/buscar", params={"q": "  Matick Studio  "})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["consulta"], "Matick Studio")
        self.assertEqual(res.json()["resultados"], [{
            "titulo": "Matick", "resumen": "Sitio oficial y documentación.",
            "url": "https://example.com/docs",
        }])
        mock_buscar.assert_called_once_with("Matick Studio")

    @patch("app.buscar")
    def test_buscar_web_filtra_fuentes_con_esquema_no_seguro(self, mock_buscar):
        mock_buscar.return_value = [
            "Inyección — prueba\njavascript:alert(1)",
            "Archivo — prueba\nfile:///secreto",
            "Sin enlace verificable",
        ]
        res = self.client.get("/api/web/buscar", params={"q": "prueba"})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["resultados"], [])

    def test_buscar_web_rechaza_consulta_vacia_o_muy_larga(self):
        for consulta in ("  ", "a" * 301):
            with self.subTest(consulta=consulta[:5]):
                res = self.client.get("/api/web/buscar", params={"q": consulta})
                self.assertEqual(res.status_code, 400)

    def test_inicio_muestra_pestana_y_vista_web_aislada(self):
        res = self.client.get("/")
        self.assertEqual(res.status_code, 200)
        self.assertIn('id="tab-web"', res.text)
        self.assertIn('id="webview-frame"', res.text)
        self.assertIn('sandbox="allow-scripts"', res.text)
        self.assertIn('id="web-search-form"', res.text)

    @patch("app.buscar")
    def test_buscar_web_filtra_credenciales_y_limita_a_tres(self, mock_buscar):
        mock_buscar.return_value = [
            "Privado — no válido\nhttps://usuario:clave@example.com/",
            "Uno — fuente\nhttps://example.com/1",
            "Dos — fuente\nhttps://example.com/2",
            "Tres — fuente\nhttps://example.com/3",
            "Cuatro — fuente\nhttps://example.com/4",
        ]
        res = self.client.get("/api/web/buscar", params={"q": "web"})
        self.assertEqual(res.status_code, 200)
        self.assertEqual([fila["titulo"] for fila in res.json()["resultados"]], ["Uno", "Dos", "Tres"])

    @patch("app.buscar", side_effect=RuntimeError("detalle interno que no debe salir"))
    def test_buscar_web_no_expone_errores_del_proveedor(self, mock_buscar):
        res = self.client.get("/api/web/buscar", params={"q": "web"})
        self.assertEqual(res.status_code, 502)
        self.assertNotIn("detalle interno", res.text)
        self.assertEqual(res.json()["detail"], "La búsqueda web no está disponible en este momento.")

if __name__ == "__main__":
    unittest.main()
