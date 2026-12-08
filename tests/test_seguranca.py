import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))

import seguranca  # noqa: E402


def com_ambiente(**variaveis):
    return mock.patch.dict(os.environ, variaveis, clear=False)


class TestModo(unittest.TestCase):
    def test_sem_variavel_o_padrao_e_draft(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(seguranca.modo_atual(), "draft")

    def test_valor_desconhecido_cai_em_draft(self):
        with com_ambiente(LINKEDIN_MODE="qualquer-coisa"):
            self.assertEqual(seguranca.modo_atual(), "draft")

    def test_modos_validos_sao_aceitos(self):
        for modo in seguranca.MODOS:
            with com_ambiente(LINKEDIN_MODE=modo):
                self.assertEqual(seguranca.modo_atual(), modo)

    def test_maiusculas_e_espacos_sao_aceitos(self):
        with com_ambiente(LINKEDIN_MODE="  Two-Step "):
            self.assertEqual(seguranca.modo_atual(), "two-step")


class TestFerramentasPorModo(unittest.TestCase):
    def test_draft_nao_tem_ferramenta_de_publicar(self):
        ferramentas = seguranca.ferramentas_do_modo("draft")
        for nome in ("publish_post", "request_publish", "check_pending_publish", "schedule_on_linkedin"):
            self.assertNotIn(nome, ferramentas)

    def test_two_step_so_guarda_pedido(self):
        ferramentas = seguranca.ferramentas_do_modo("two-step")
        self.assertIn("request_publish", ferramentas)
        self.assertNotIn("publish_post", ferramentas)
        self.assertNotIn("schedule_on_linkedin", ferramentas)

    def test_direct_publica(self):
        ferramentas = seguranca.ferramentas_do_modo("direct")
        self.assertIn("publish_post", ferramentas)
        self.assertIn("schedule_on_linkedin", ferramentas)
        self.assertNotIn("request_publish", ferramentas)

    def test_upload_media_existe_em_qualquer_modo(self):
        for modo in ("draft", "two-step", "direct"):
            with self.subTest(modo=modo):
                self.assertIn("upload_media", seguranca.ferramentas_do_modo(modo))

    def test_modo_desconhecido_usa_as_ferramentas_do_draft(self):
        self.assertEqual(
            seguranca.ferramentas_do_modo("xyz"), seguranca.ferramentas_do_modo("draft")
        )


class TestBackend(unittest.TestCase):
    def test_padrao_e_api(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(seguranca.backend_atual(), "api")

    def test_browser_sem_liberacao_cai_em_api(self):
        with mock.patch.dict(os.environ, {"LINKEDIN_BACKEND": "browser"}, clear=True):
            self.assertEqual(seguranca.backend_atual(), "api")

    def test_browser_com_liberacao_funciona(self):
        ambiente = {"LINKEDIN_BACKEND": "browser", "LINKEDIN_ALLOW_BROWSER": "1"}
        with mock.patch.dict(os.environ, ambiente, clear=True):
            self.assertEqual(seguranca.backend_atual(), "browser")


class TestValidarTexto(unittest.TestCase):
    def test_texto_valido_e_limpo(self):
        self.assertEqual(seguranca.validar_texto("  ola  "), "ola")

    def test_texto_vazio_e_recusado(self):
        for texto in ("", "   ", "\n"):
            with self.assertRaises(ValueError):
                seguranca.validar_texto(texto)

    def test_texto_acima_do_limite_e_recusado(self):
        with self.assertRaises(ValueError):
            seguranca.validar_texto("a" * (seguranca.LIMITE_TEXTO + 1))

    def test_texto_no_limite_passa(self):
        texto = "a" * seguranca.LIMITE_TEXTO
        self.assertEqual(seguranca.validar_texto(texto), texto)


if __name__ == "__main__":
    unittest.main()
