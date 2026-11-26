import json
import os
import socket
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import auth  # noqa: E402
import linkedin_falso  # noqa: E402
import seguranca  # noqa: E402


def porta_livre() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def navegador_que_segue(url: str):
    """Simula a pessoa no navegador: abre a pagina de login e segue o redirecionamento."""
    threading.Thread(target=lambda: httpx.get(url, follow_redirects=True, timeout=10), daemon=True).start()


class BaseAuth(unittest.TestCase):
    def setUp(self):
        self.falso = linkedin_falso.LinkedInFalso().iniciar()
        self.addCleanup(self.falso.parar)
        self.pasta = tempfile.TemporaryDirectory()
        self.addCleanup(self.pasta.cleanup)
        ambiente = {
            "LINKEDIN_DATA_DIR": self.pasta.name,
            "LINKEDIN_AUTH_BASE_URL": self.falso.url,
            "LINKEDIN_API_BASE_URL": self.falso.url,
            "LINKEDIN_CLIENT_ID": linkedin_falso.CLIENT_ID,
            "LINKEDIN_CLIENT_SECRET": linkedin_falso.CLIENT_SECRET,
            "LINKEDIN_REDIRECT_PORT": str(porta_livre()),
        }
        patcher = mock.patch.dict(os.environ, ambiente)
        patcher.start()
        self.addCleanup(patcher.stop)


class TestLogin(BaseAuth):
    def test_login_completo_guarda_token_e_mostra_a_conta(self):
        resultado = auth.login(abrir_navegador=navegador_que_segue, tempo=15)
        self.assertEqual(resultado["conta"], "Pessoa de Teste")
        self.assertNotIn("access_token", resultado)
        self.assertNotIn(linkedin_falso.TOKEN_FALSO, json.dumps(resultado))
        guardado = json.loads(auth.caminho_token().read_text(encoding="utf-8"))
        self.assertEqual(guardado["access_token"], linkedin_falso.TOKEN_FALSO)
        self.assertEqual(guardado["person_urn"], "urn:li:person:pessoa123")

    def test_o_segredo_do_app_nao_vai_para_o_arquivo_do_token(self):
        auth.login(abrir_navegador=navegador_que_segue, tempo=15)
        self.assertNotIn(linkedin_falso.CLIENT_SECRET, auth.caminho_token().read_text(encoding="utf-8"))

    def test_o_retorno_do_login_so_vai_para_127_0_0_1(self):
        self.assertTrue(auth.endereco_de_retorno().startswith("http://127.0.0.1:"))

    def test_login_negado_pela_pessoa_nao_guarda_token(self):
        self.falso.negar_login = True
        with self.assertRaises(auth.ErroDeLogin):
            auth.login(abrir_navegador=navegador_que_segue, tempo=15)
        self.assertFalse(auth.caminho_token().exists())
        self.assertEqual(self.falso.chamadas("/oauth/v2/accessToken"), [])

    def test_state_errado_e_recusado_e_nao_troca_o_codigo(self):
        porta = os.environ["LINKEDIN_REDIRECT_PORT"]

        def navegador_malicioso(url):
            alvo = f"http://127.0.0.1:{porta}/callback?code=qualquer&state=errado"
            threading.Thread(target=lambda: httpx.get(alvo, timeout=10), daemon=True).start()

        with self.assertRaises(auth.ErroDeLogin):
            auth.login(abrir_navegador=navegador_malicioso, tempo=15)
        self.assertFalse(auth.caminho_token().exists())
        self.assertEqual(self.falso.chamadas("/oauth/v2/accessToken"), [])

    def test_caminho_diferente_de_callback_nao_conta(self):
        porta = os.environ["LINKEDIN_REDIRECT_PORT"]
        respostas = []

        def navegador(url):
            def tentar():
                respostas.append(httpx.get(f"http://127.0.0.1:{porta}/outro", timeout=10).status_code)
                httpx.get(url, follow_redirects=True, timeout=10)

            threading.Thread(target=tentar, daemon=True).start()

        auth.login(abrir_navegador=navegador, tempo=15)
        self.assertEqual(respostas, [404])

    def test_sem_conclusao_o_login_expira(self):
        with self.assertRaises(auth.ErroDeLogin):
            auth.login(abrir_navegador=lambda url: None, tempo=1)
        self.assertFalse(auth.caminho_token().exists())

    def test_sem_credenciais_do_app_o_login_recusa(self):
        with mock.patch.dict(os.environ, {"LINKEDIN_CLIENT_ID": "", "LINKEDIN_CLIENT_SECRET": ""}):
            with self.assertRaises(auth.ErroDeLogin):
                auth.login(abrir_navegador=navegador_que_segue, tempo=2)

    def test_credenciais_podem_vir_do_client_json(self):
        (Path(self.pasta.name) / "client.json").write_text(
            json.dumps({"client_id": linkedin_falso.CLIENT_ID, "client_secret": linkedin_falso.CLIENT_SECRET}),
            encoding="utf-8",
        )
        with mock.patch.dict(os.environ, {"LINKEDIN_CLIENT_ID": "", "LINKEDIN_CLIENT_SECRET": ""}):
            resultado = auth.login(abrir_navegador=navegador_que_segue, tempo=15)
        self.assertEqual(resultado["conta"], "Pessoa de Teste")

    def test_porta_ocupada_da_erro_claro(self):
        with socket.socket() as ocupada:
            ocupada.bind(("127.0.0.1", int(os.environ["LINKEDIN_REDIRECT_PORT"])))
            with self.assertRaises(auth.ErroDeLogin):
                auth.login(abrir_navegador=lambda url: None, tempo=2)


class TestStatusELogout(BaseAuth):
    def test_status_sem_login(self):
        self.assertEqual(auth.status(), {"logado": False})

    def test_status_depois_do_login_nao_vaza_o_token(self):
        auth.login(abrir_navegador=navegador_que_segue, tempo=15)
        estado = auth.status()
        self.assertTrue(estado["logado"])
        self.assertEqual(estado["conta"], "Pessoa de Teste")
        self.assertFalse(estado["expirado"])
        self.assertNotIn(linkedin_falso.TOKEN_FALSO, json.dumps(estado))

    def test_arquivo_corrompido_conta_como_sem_login(self):
        auth.caminho_token().parent.mkdir(parents=True, exist_ok=True)
        auth.caminho_token().write_text("isso nao e json", encoding="utf-8")
        self.assertEqual(auth.status(), {"logado": False})

    def test_logout_apaga_o_token_e_revoga(self):
        auth.login(abrir_navegador=navegador_que_segue, tempo=15)
        self.assertEqual(auth.logout(), {"removido": True})
        self.assertFalse(auth.caminho_token().exists())
        self.assertEqual(len(self.falso.chamadas("/oauth/v2/revoke")), 1)

    def test_logout_sem_login_nao_quebra(self):
        self.assertEqual(auth.logout(), {"removido": False})


class TestFerramentasDeLogin(unittest.TestCase):
    def test_login_existe_em_todos_os_modos(self):
        for modo in seguranca.MODOS:
            with self.subTest(modo=modo):
                self.assertIn("start_login", seguranca.ferramentas_do_modo(modo))
                self.assertIn("auth_status", seguranca.ferramentas_do_modo(modo))

    def test_identificador_so_aceita_hexadecimal(self):
        self.assertEqual(seguranca.validar_id("a" * 16), "a" * 16)
        for ruim in ("../etc/passwd", "abc", "a" * 16 + "\n", "A" * 16, "", None):
            with self.subTest(ruim=ruim):
                with self.assertRaises(ValueError):
                    seguranca.validar_id(ruim)


if __name__ == "__main__":
    unittest.main()
