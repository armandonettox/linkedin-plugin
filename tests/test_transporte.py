"""Testes da escolha de transporte do servidor MCP (stdio ou HTTP em rede privada)."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))

import main  # noqa: E402


class TransporteTest(unittest.TestCase):
    def test_padrao_e_stdio(self):
        self.assertEqual(main.configurar_transporte({}), "stdio")

    def test_valor_desconhecido_e_recusado(self):
        with self.assertRaises(ValueError):
            main.configurar_transporte({"LINKEDIN_TRANSPORT": "sse"})

    def test_http_local_nao_exige_lista_de_nomes(self):
        ambiente = {"LINKEDIN_TRANSPORT": "streamable-http", "LINKEDIN_HTTP_PORT": "9001"}
        self.assertEqual(main.configurar_transporte(ambiente), "streamable-http")
        self.assertEqual(main.mcp.settings.host, "127.0.0.1")
        self.assertEqual(main.mcp.settings.port, 9001)

    def test_http_fora_do_local_sem_lista_de_nomes_e_recusado(self):
        ambiente = {"LINKEDIN_TRANSPORT": "streamable-http", "LINKEDIN_HTTP_HOST": "0.0.0.0"}
        with self.assertRaises(ValueError):
            main.configurar_transporte(ambiente)

    def test_http_fora_do_local_com_lista_de_nomes_libera(self):
        ambiente = {
            "LINKEDIN_TRANSPORT": "streamable-http",
            "LINKEDIN_HTTP_HOST": "0.0.0.0",
            "LINKEDIN_HTTP_ALLOWED_HOSTS": "linkedin-plugin:8780, linkedin-plugin",
        }
        self.assertEqual(main.configurar_transporte(ambiente), "streamable-http")
        self.assertEqual(main.mcp.settings.host, "0.0.0.0")
        self.assertEqual(
            main.mcp.settings.transport_security.allowed_hosts, ["linkedin-plugin:8780", "linkedin-plugin"]
        )


if __name__ == "__main__":
    unittest.main()
