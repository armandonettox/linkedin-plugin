import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))

import erros  # noqa: E402
import navegador  # noqa: E402
import seguranca  # noqa: E402

COOKIE_SECRETO = "valor-secreto-do-cookie"


class SessaoFalsa:
    """Navegador de mentira: registra o que foi aberto e fica logado depois de N conferencias."""

    def __init__(self, logado_apos=1):
        self.abertos = []
        self.conferencias = 0
        self.logado_apos = logado_apos
        self.fechada = False

    def abrir(self, endereco):
        self.abertos.append(endereco)

    def logado(self):
        self.conferencias += 1
        return self.logado_apos is not None and self.conferencias >= self.logado_apos

    def fechar(self):
        self.fechada = True


class BaseNavegador(unittest.TestCase):
    def setUp(self):
        self.pasta = tempfile.TemporaryDirectory()
        self.addCleanup(self.pasta.cleanup)
        patcher = mock.patch.dict(
            os.environ, {"LINKEDIN_DATA_DIR": self.pasta.name, "LINKEDIN_ALLOW_BROWSER": "1"}
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def dados(self) -> Path:
        return Path(self.pasta.name)


class TestLogin(BaseNavegador):
    def test_login_abre_a_pagina_do_linkedin_e_salva_so_a_data(self):
        sessao = SessaoFalsa(logado_apos=2)
        resultado = navegador.login(tempo=30, abrir=lambda: sessao, dormir=lambda s: None)
        self.assertTrue(resultado["logado"])
        self.assertEqual(sessao.abertos, [navegador.ENDERECO_LOGIN])
        self.assertTrue(sessao.fechada)
        marcador = json.loads((self.dados() / "browser-session.json").read_text(encoding="utf-8"))
        self.assertEqual(list(marcador), ["login_em"])
        self.assertNotIn(COOKIE_SECRETO, json.dumps(resultado))

    def test_login_vencido_fecha_o_navegador_e_avisa(self):
        sessao = SessaoFalsa(logado_apos=None)
        with mock.patch.object(navegador.time, "monotonic", side_effect=[0, 1, 2, 400]):
            with self.assertRaises(navegador.ErroDeLoginNavegador):
                navegador.login(tempo=5, abrir=lambda: sessao, dormir=lambda s: None)
        self.assertTrue(sessao.fechada)
        self.assertFalse((self.dados() / "browser-session.json").exists())

    def test_sem_liberacao_o_navegador_nem_abre(self):
        with mock.patch.dict(os.environ, {"LINKEDIN_ALLOW_BROWSER": ""}):
            aberto = []
            with self.assertRaises(erros.NavegadorIndisponivel):
                navegador.login(tempo=5, abrir=lambda: aberto.append(1) or SessaoFalsa())
        self.assertEqual(aberto, [])

    def test_com_liberacao_o_navegador_abre(self):
        aberto = []
        navegador.login(tempo=5, abrir=lambda: aberto.append(1) or SessaoFalsa(), dormir=lambda s: None)
        self.assertEqual(aberto, [1])

    def test_sem_playwright_pede_a_instalacao(self):
        with mock.patch.dict(sys.modules, {"playwright": None, "playwright.sync_api": None}):
            with self.assertRaises(erros.NavegadorIndisponivel) as contexto:
                navegador.abrir_sessao()
        self.assertIn("--extra browser", str(contexto.exception))

    def test_falha_de_login_nao_gasta_tentativa_da_fila(self):
        self.assertTrue(issubclass(erros.NavegadorIndisponivel, erros.PublicadorIndisponivel))
        self.assertTrue(issubclass(navegador.ErroDeLoginNavegador, erros.PublicadorIndisponivel))


class TestStatusELogout(BaseNavegador):
    def test_sem_sessao_nao_esta_logado(self):
        self.assertFalse(navegador.status()["logado"])

    def test_com_sessao_mostra_a_data(self):
        navegador.login(tempo=5, abrir=lambda: SessaoFalsa(), dormir=lambda s: None)
        (self.dados() / "browser-profile").mkdir()
        estado = navegador.status()
        self.assertTrue(estado["logado"])
        self.assertIn("login_em", estado)

    def test_logout_apaga_so_o_perfil_do_plugin(self):
        perfil = self.dados() / "browser-profile"
        perfil.mkdir()
        (perfil / "Cookies").write_text(COOKIE_SECRETO, encoding="utf-8")
        outra = self.dados() / "drafts"
        outra.mkdir()
        (outra / "rascunho.json").write_text("{}", encoding="utf-8")
        navegador.login(tempo=5, abrir=lambda: SessaoFalsa(), dormir=lambda s: None)
        self.assertTrue(navegador.logout()["removido"])
        self.assertFalse(perfil.exists())
        self.assertFalse((self.dados() / "browser-session.json").exists())
        self.assertTrue((outra / "rascunho.json").exists())
        self.assertFalse(navegador.status()["logado"])


    def test_logout_nao_apaga_o_destino_de_um_atalho(self):
        fora = tempfile.TemporaryDirectory()
        self.addCleanup(fora.cleanup)
        (Path(fora.name) / "importante.txt").write_text("nao apagar", encoding="utf-8")
        atalho = self.dados() / "browser-profile"
        try:
            os.symlink(fora.name, atalho, target_is_directory=True)
        except (OSError, NotImplementedError):
            # Sem permissao para symlink (Windows comum): a juncao de pasta nao precisa de permissao
            if os.name != "nt":
                self.skipTest("este sistema nao permite criar atalho de pasta")
            criou = subprocess.run(["cmd", "/c", "mklink", "/J", str(atalho), fora.name], capture_output=True)
            if criou.returncode != 0:
                self.skipTest("nao foi possivel criar a juncao de pasta")
        self.assertFalse(navegador.logout()["removido"])
        self.assertTrue((Path(fora.name) / "importante.txt").exists())


class ContextoQueCaiu:
    """Contexto do Playwright depois que a pessoa fechou a janela: tudo levanta erro."""

    def cookies(self, *_):
        raise RuntimeError("Target page, context or browser has been closed")

    def close(self):
        raise RuntimeError("ja fechado")


class ParadorFalso:
    def stop(self):
        raise RuntimeError("ja parado")


class TestJanelaFechada(BaseNavegador):
    def sessao_caida(self):
        sessao = navegador.SessaoPlaywright.__new__(navegador.SessaoPlaywright)
        sessao._contexto = ContextoQueCaiu()
        sessao._playwright = ParadorFalso()
        return sessao

    def test_janela_fechada_vira_erro_claro_e_nao_traceback(self):
        with self.assertRaises(navegador.ErroDeLoginNavegador) as contexto:
            self.sessao_caida().logado()
        self.assertIn("fechada", str(contexto.exception))

    def test_fechar_janela_que_ja_foi_fechada_nao_da_erro(self):
        self.sessao_caida().fechar()

    def test_login_com_janela_fechada_encerra_com_mensagem_e_codigo_1(self):
        with mock.patch.object(navegador, "abrir_sessao", side_effect=self.sessao_caida_com_abrir):
            with mock.patch("sys.stderr"):
                self.assertEqual(navegador.main(["login", "--tempo", "30"]), 1)

    def sessao_caida_com_abrir(self, *_):
        sessao = self.sessao_caida()
        sessao.abrir = lambda endereco: None
        return sessao


class TestCanal(unittest.TestCase):
    def test_canal_desconhecido_cai_no_chrome(self):
        for valor, esperado in (("", "chrome"), ("firefox", "chrome"), ("chromium", "chromium"), ("msedge", "msedge")):
            with mock.patch.dict(os.environ, {"LINKEDIN_BROWSER_CHANNEL": valor}):
                self.assertEqual(navegador.canal_do_navegador(), esperado)


class TestEscolhaDoLogin(BaseNavegador):
    def test_backend_api_usa_o_login_da_api(self):
        import main

        with mock.patch.dict(os.environ, {"LINKEDIN_BACKEND": "api"}):
            self.assertIs(main._login_do_backend(), main.auth)

    def test_backend_browser_liberado_usa_o_navegador(self):
        import main

        with mock.patch.dict(os.environ, {"LINKEDIN_BACKEND": "browser", "LINKEDIN_ALLOW_BROWSER": "1"}):
            self.assertIs(main._login_do_backend(), main.navegador)

    def test_backend_browser_sem_liberacao_continua_na_api(self):
        import main

        with mock.patch.dict(os.environ, {"LINKEDIN_BACKEND": "browser", "LINKEDIN_ALLOW_BROWSER": ""}):
            self.assertEqual(seguranca.backend_atual(), "api")
            self.assertIs(main._login_do_backend(), main.auth)

    def test_start_login_no_navegador_devolve_erro_e_nao_excecao(self):
        import main

        with mock.patch.dict(os.environ, {"LINKEDIN_BACKEND": "browser", "LINKEDIN_ALLOW_BROWSER": "1"}):
            with mock.patch.object(navegador, "abrir_sessao", side_effect=erros.NavegadorIndisponivel("sem navegador")):
                resposta = main.start_login(30)
        self.assertEqual(resposta, {"erro": "sem navegador"})


if __name__ == "__main__":
    unittest.main()
