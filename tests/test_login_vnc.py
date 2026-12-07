"""Testes do login por noVNC: liga so quando pedido, devolve endereco e senha do VNC, desliga ao terminar."""

import json
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))

import login_vnc  # noqa: E402
import main  # noqa: E402
from erros import NavegadorIndisponivel  # noqa: E402

AMBIENTE_DO_NAVEGADOR = {"LINKEDIN_BACKEND": "browser", "LINKEDIN_ALLOW_BROWSER": "1"}
AMBIENTE_DO_VNC = {"LINKEDIN_LOGIN_VNC": "1", "DISPLAY": ":99"}


class ProcessoFalso:
    def __init__(self, comando):
        self.comando = comando
        self.terminado = False
        self.morto = False

    def terminate(self):
        self.terminado = True

    def wait(self, timeout=None):
        return 0

    def kill(self):
        self.morto = True


class Bancada:
    """Troca os processos reais por falsos e deixa o teste controlar quando o login termina."""

    def __init__(self):
        self.lancados = []
        self.executados = []
        self.liberar = threading.Event()
        self.erro_do_login = None
        self.pasta_novnc = tempfile.mkdtemp(prefix="novnc-falso-")

    def lancar(self, comando, **opcoes):
        processo = ProcessoFalso(comando)
        self.lancados.append(processo)
        return processo

    def executar(self, comando, **opcoes):
        self.executados.append(comando)
        # O x11vnc de verdade grava o arquivo da senha; o falso so cria o arquivo
        Path(comando[-1]).write_text("senha-cifrada", encoding="utf-8")

    def fazer_login(self, tempo):
        self.liberar.wait(timeout=10)
        if self.erro_do_login:
            raise self.erro_do_login

    def iniciar(self, ambiente=None, **extras):
        ambiente = AMBIENTE_DO_VNC if ambiente is None else ambiente
        return login_vnc.iniciar(
            300, ambiente=ambiente, procurar=lambda nome: f"/usr/bin/{nome}", lancar=self.lancar,
            executar=self.executar, fazer_login=self.fazer_login, pasta_novnc=self.pasta_novnc, **extras
        )

    def terminar_e_esperar(self):
        self.liberar.set()
        if login_vnc._sessao is not None and login_vnc._sessao.thread is not None:
            login_vnc._sessao.thread.join(timeout=10)


class LoginVncTest(unittest.TestCase):
    def setUp(self):
        login_vnc._sessao = None
        self.bancada = Bancada()
        patcher = mock.patch.dict(os.environ, AMBIENTE_DO_NAVEGADOR)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.bancada.terminar_e_esperar)
        self.addCleanup(setattr, login_vnc, "_sessao", None)

    def test_so_liga_com_a_variavel_valendo_um(self):
        for valor, esperado in (("1", True), ("", False), ("0", False), ("true", False)):
            with self.subTest(valor=valor):
                self.assertEqual(login_vnc.habilitado({"LINKEDIN_LOGIN_VNC": valor}), esperado)

    def test_devolve_endereco_senha_e_tempo_na_hora(self):
        resposta = self.bancada.iniciar()
        self.assertEqual(resposta["endereco"], "http://localhost:6080/vnc.html")
        self.assertGreaterEqual(len(resposta["senha_vnc"]), 12)
        self.assertEqual(resposta["expira_em_segundos"], 300)
        self.assertTrue(resposta["login_em_andamento"])

    def test_vnc_escuta_so_dentro_do_container_e_a_senha_nao_vai_na_linha_do_x11vnc(self):
        resposta = self.bancada.iniciar()
        x11vnc, websockify = (p.comando for p in self.bancada.lancados)
        self.assertIn("-localhost", x11vnc)
        self.assertIn("-rfbauth", x11vnc)
        self.assertNotIn(resposta["senha_vnc"], x11vnc)
        self.assertIn("6080", websockify)
        self.assertEqual(self.bancada.executados[0][1], "-storepasswd")

    def test_a_porta_pode_ser_trocada(self):
        resposta = self.bancada.iniciar(ambiente={**AMBIENTE_DO_VNC, "LINKEDIN_LOGIN_VNC_PORT": "7001"})
        self.assertEqual(resposta["endereco"], "http://localhost:7001/vnc.html")

    def test_porta_invalida_e_recusada_e_nada_e_ligado(self):
        for valor in ("80", "abc", "70000"):
            with self.subTest(porta=valor):
                with self.assertRaises(ValueError):
                    self.bancada.iniciar(ambiente={**AMBIENTE_DO_VNC, "LINKEDIN_LOGIN_VNC_PORT": valor})
        self.assertEqual(self.bancada.lancados, [])

    def test_chamar_de_novo_durante_a_sessao_devolve_a_mesma_sem_ligar_outro_vnc(self):
        primeira = self.bancada.iniciar()
        segunda = self.bancada.iniciar()
        self.assertEqual(primeira["senha_vnc"], segunda["senha_vnc"])
        self.assertEqual(len(self.bancada.lancados), 2)

    def test_ao_terminar_o_login_desliga_o_vnc_e_apaga_o_arquivo_da_senha(self):
        self.bancada.iniciar()
        pasta = login_vnc._sessao.pasta_senha
        self.assertTrue(pasta.exists())
        self.bancada.terminar_e_esperar()
        self.assertTrue(all(p.terminado for p in self.bancada.lancados))
        self.assertFalse(pasta.exists())
        self.assertEqual(login_vnc.estado(), {"login_em_andamento": False, "login_resultado": "concluido"})

    def test_login_com_erro_tambem_desliga_o_vnc_e_registra_o_erro(self):
        self.bancada.erro_do_login = RuntimeError("tempo esgotado")
        self.bancada.iniciar()
        pasta = login_vnc._sessao.pasta_senha
        self.bancada.terminar_e_esperar()
        self.assertTrue(all(p.terminado for p in self.bancada.lancados))
        self.assertFalse(pasta.exists())
        self.assertEqual(login_vnc.estado()["login_resultado"], "erro: tempo esgotado")

    def test_processo_que_nao_para_e_morto(self):
        self.bancada.iniciar()
        for processo in self.bancada.lancados:
            processo.wait = mock.Mock(side_effect=RuntimeError("nao parou"))
        self.bancada.terminar_e_esperar()
        self.assertTrue(all(p.morto for p in self.bancada.lancados))

    def test_depois_de_terminar_uma_nova_sessao_tem_outra_senha(self):
        primeira = self.bancada.iniciar()
        self.bancada.terminar_e_esperar()
        self.bancada.liberar.clear()
        segunda = self.bancada.iniciar()
        self.assertNotEqual(primeira["senha_vnc"], segunda["senha_vnc"])

    def test_estado_nunca_traz_a_senha(self):
        resposta = self.bancada.iniciar()
        self.assertNotIn(resposta["senha_vnc"], json.dumps(login_vnc.estado()))
        self.bancada.terminar_e_esperar()
        self.assertNotIn(resposta["senha_vnc"], json.dumps(login_vnc.estado()))

    def test_sem_x11vnc_websockify_ou_novnc_recusa_e_nao_liga_nada(self):
        casos = (
            {"procurar": lambda nome: None if nome == "x11vnc" else f"/usr/bin/{nome}"},
            {"procurar": lambda nome: None if nome == "websockify" else f"/usr/bin/{nome}"},
            {"pasta_novnc": "/pasta/que/nao/existe"},
        )
        for caso in casos:
            with self.subTest(caso=list(caso)):
                argumentos = {"ambiente": AMBIENTE_DO_VNC, "lancar": self.bancada.lancar, "executar": self.bancada.executar,
                              "fazer_login": self.bancada.fazer_login, "pasta_novnc": self.bancada.pasta_novnc,
                              "procurar": lambda nome: f"/usr/bin/{nome}"}
                argumentos.update(caso)
                with self.assertRaises(NavegadorIndisponivel):
                    login_vnc.iniciar(300, **argumentos)
        self.assertEqual(self.bancada.lancados, [])

    def test_sem_tela_virtual_recusa(self):
        with self.assertRaises(NavegadorIndisponivel):
            self.bancada.iniciar(ambiente={"LINKEDIN_LOGIN_VNC": "1"})
        self.assertEqual(self.bancada.lancados, [])

    def test_sem_a_liberacao_do_navegador_recusa_e_nao_liga_nada(self):
        with mock.patch.dict(os.environ, {"LINKEDIN_ALLOW_BROWSER": "0"}):
            with self.assertRaises(NavegadorIndisponivel):
                self.bancada.iniciar()
        self.assertEqual(self.bancada.lancados, [])

    def test_falha_ao_ligar_o_vnc_desliga_o_que_ja_subiu_e_apaga_a_senha(self):
        chamadas = []

        def lancar_com_falha(comando, **opcoes):
            chamadas.append(comando)
            if len(chamadas) == 2:
                raise OSError("porta ocupada")
            return self.bancada.lancar(comando, **opcoes)

        with self.assertRaises(NavegadorIndisponivel):
            login_vnc.iniciar(
                300, ambiente=AMBIENTE_DO_VNC, procurar=lambda nome: f"/usr/bin/{nome}", lancar=lancar_com_falha,
                executar=self.bancada.executar, fazer_login=self.bancada.fazer_login, pasta_novnc=self.bancada.pasta_novnc
            )
        self.assertTrue(all(p.terminado for p in self.bancada.lancados))
        self.assertIsNone(login_vnc._sessao)


class StartLoginTest(unittest.TestCase):
    def setUp(self):
        login_vnc._sessao = None
        patcher = mock.patch.dict(os.environ, AMBIENTE_DO_NAVEGADOR)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_sem_a_variavel_start_login_continua_bloqueando_pelo_login_normal(self):
        with mock.patch.dict(os.environ, {"LINKEDIN_LOGIN_VNC": ""}):
            with mock.patch.object(main.navegador, "login", return_value={"logado": True}) as login:
                with mock.patch.object(main.login_vnc, "iniciar") as vnc:
                    resposta = main.start_login(120)
        login.assert_called_once_with(tempo=120)
        vnc.assert_not_called()
        self.assertEqual(resposta, {"logado": True})

    def test_com_a_variavel_start_login_usa_o_vnc_e_responde_na_hora(self):
        with mock.patch.dict(os.environ, {"LINKEDIN_LOGIN_VNC": "1"}):
            with mock.patch.object(main.navegador, "login") as login:
                with mock.patch.object(main.login_vnc, "iniciar", return_value={"endereco": "x"}) as vnc:
                    resposta = main.start_login(120)
        vnc.assert_called_once_with(120)
        login.assert_not_called()
        self.assertEqual(resposta, {"endereco": "x"})

    def test_com_a_variavel_mas_backend_da_api_nao_usa_o_vnc(self):
        ambiente = {"LINKEDIN_LOGIN_VNC": "1", "LINKEDIN_BACKEND": "api"}
        with mock.patch.dict(os.environ, ambiente):
            with mock.patch.object(main.auth, "login", return_value={"logado": True}) as login:
                with mock.patch.object(main.login_vnc, "iniciar") as vnc:
                    main.start_login(120)
        login.assert_called_once()
        vnc.assert_not_called()

    def test_erro_do_vnc_volta_como_resposta_da_ferramenta(self):
        with mock.patch.dict(os.environ, {"LINKEDIN_LOGIN_VNC": "1"}):
            with mock.patch.object(main.login_vnc, "iniciar", side_effect=NavegadorIndisponivel("sem x11vnc")):
                self.assertEqual(main.start_login(120), {"erro": "sem x11vnc"})

    def test_auth_status_mostra_o_andamento_do_login_por_vnc(self):
        sessao = login_vnc._Sessao({}, [], Path(tempfile.gettempdir()))
        login_vnc._sessao = sessao
        self.addCleanup(setattr, login_vnc, "_sessao", None)
        with mock.patch.object(main.navegador, "status", return_value={"logado": False, "backend": "browser"}):
            self.assertTrue(main.auth_status()["login_em_andamento"])
            sessao.resultado = "concluido"
            self.assertEqual(main.auth_status()["login_resultado"], "concluido")


if __name__ == "__main__":
    unittest.main()
