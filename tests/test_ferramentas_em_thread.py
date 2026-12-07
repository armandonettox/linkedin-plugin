"""As ferramentas rodam numa thread: o Playwright sincrono nao pode rodar dentro do laco assincrono do servidor MCP."""

import asyncio
import os
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))

import main  # noqa: E402


def ha_laco_rodando() -> bool:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return False
    return True


class EmThreadTest(unittest.TestCase):
    def test_controle_chamada_direta_dentro_de_uma_corrotina_ve_o_laco(self):
        async def chamar():
            return ha_laco_rodando()

        self.assertTrue(asyncio.run(chamar()))

    def test_ferramenta_embrulhada_roda_sem_laco(self):
        embrulhada = main.em_thread(ha_laco_rodando)
        self.assertFalse(asyncio.run(embrulhada()))

    def test_mantem_nome_documentacao_e_argumentos(self):
        def exemplo(a: int, b: str = "x") -> dict:
            """Documentacao da ferramenta."""
            return {"a": a, "b": b}

        embrulhada = main.em_thread(exemplo)
        self.assertEqual(embrulhada.__name__, "exemplo")
        self.assertEqual(embrulhada.__doc__, "Documentacao da ferramenta.")
        self.assertEqual(asyncio.run(embrulhada(3, b="y")), {"a": 3, "b": "y"})

    def test_erro_da_ferramenta_chega_ao_chamador(self):
        def falha():
            raise ValueError("texto invalido")

        with self.assertRaises(ValueError):
            asyncio.run(main.em_thread(falha)())

    def test_ferramentas_que_alteram_rodam_uma_de_cada_vez(self):
        ativas = []
        maximo = []

        def lenta():
            ativas.append(1)
            maximo.append(len(ativas))
            time.sleep(0.15)
            ativas.pop()

        async def varias():
            ferramenta = main.em_thread(lenta)
            await asyncio.gather(ferramenta(), ferramenta(), ferramenta())

        asyncio.run(varias())
        self.assertEqual(max(maximo), 1)

    def test_ferramenta_de_leitura_nao_espera_a_que_altera(self):
        liberar = threading.Event()
        leitura_terminou = threading.Event()

        def altera():
            liberar.wait(timeout=5)

        def le():
            leitura_terminou.set()

        async def cenario():
            alteradora = asyncio.ensure_future(main.em_thread(altera)())
            await asyncio.sleep(0.1)
            await main.em_thread(le, com_trava=False)()
            leu_antes = leitura_terminou.is_set() and not liberar.is_set()
            liberar.set()
            await alteradora
            return leu_antes

        self.assertTrue(asyncio.run(cenario()))

    def test_o_registro_pede_a_trava_so_para_as_ferramentas_que_alteram(self):
        pedidos = {}

        def espiao(funcao, com_trava=True):
            pedidos[funcao.__name__] = com_trava
            return funcao

        with mock.patch.object(main, "em_thread", side_effect=espiao), mock.patch.object(main, "mcp"):
            main.registrar_ferramentas("direct")
        for nome in ("publish_post", "start_login", "schedule_post", "create_draft", "delete_draft", "cancel_scheduled"):
            with self.subTest(ferramenta=nome):
                self.assertTrue(pedidos[nome])
        for nome in ("get_account", "auth_status", "list_drafts", "list_queue"):
            with self.subTest(ferramenta=nome):
                self.assertFalse(pedidos[nome])

    def test_so_as_ferramentas_de_leitura_ficam_sem_trava(self):
        self.assertEqual(
            main.SOMENTE_LEITURA,
            frozenset({"get_account", "auth_status", "list_drafts", "list_queue", "check_pending_publish"}),
        )
        for nome in ("publish_post", "start_login", "schedule_post", "create_draft", "delete_draft", "cancel_scheduled"):
            self.assertNotIn(nome, main.SOMENTE_LEITURA)


class FerramentaPeloServidorTest(unittest.TestCase):
    """Chama pelo servidor MCP de verdade: e o caminho em que o Playwright sincrono falhava."""

    def setUp(self):
        patcher = mock.patch.dict(os.environ, {"LINKEDIN_BACKEND": "browser", "LINKEDIN_ALLOW_BROWSER": "1"})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_start_login_roda_fora_do_laco_quando_chamado_pelo_servidor(self):
        vistas = []

        def login_falso(tempo):
            vistas.append(ha_laco_rodando())
            return {"logado": True, "login_em": "2026-01-01T00:00:00+00:00"}

        with mock.patch.dict(os.environ, {"LINKEDIN_LOGIN_VNC": ""}):
            with mock.patch.object(main.navegador, "login", side_effect=login_falso):
                resposta = asyncio.run(main.mcp.call_tool("start_login", {"timeout_seconds": 60}))
        self.assertEqual(vistas, [False])
        self.assertIn("logado", str(resposta))

    def test_toda_ferramenta_registrada_e_assincrona_e_roda_numa_thread(self):
        registradas = main.mcp._tool_manager.list_tools()
        self.assertGreaterEqual(len(registradas), 8)
        for ferramenta in registradas:
            with self.subTest(ferramenta=ferramenta.name):
                self.assertTrue(asyncio.iscoroutinefunction(ferramenta.fn))

    def test_ferramenta_de_leitura_continua_respondendo_pelo_servidor(self):
        resposta = asyncio.run(main.mcp.call_tool("auth_status", {}))
        self.assertIn("backend", str(resposta))


if __name__ == "__main__":
    unittest.main()
