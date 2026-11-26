import json
import os
import re
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))

import confirm  # noqa: E402

ID = "a1b2c3d4e5f60718"
PEDIDO = {"id": ID, "text": "Meu post de teste"}


class BaseConfirm(unittest.TestCase):
    def setUp(self):
        self.pasta = tempfile.TemporaryDirectory()
        self.addCleanup(self.pasta.cleanup)
        patcher = mock.patch.dict(os.environ, {"LINKEDIN_DATA_DIR": self.pasta.name})
        patcher.start()
        self.addCleanup(patcher.stop)

    def criar_pedido(self, texto="Meu post de teste", pedido_id=ID):
        pasta = confirm.pasta_pedidos()
        pasta.mkdir(parents=True, exist_ok=True)
        (pasta / f"{pedido_id}.json").write_text(json.dumps({"text": texto}), encoding="utf-8")


class TestTerminal(unittest.TestCase):
    def test_palavra_certa_confirma(self):
        self.assertTrue(confirm.confirmar_no_terminal(PEDIDO, entrada=lambda _: " Publicar ", saida=lambda *_: None, eh_terminal=lambda: True))

    def test_outra_resposta_cancela(self):
        for resposta in ("", "sim", "publicar agora", "n"):
            with self.subTest(resposta=resposta):
                self.assertFalse(
                    confirm.confirmar_no_terminal(PEDIDO, entrada=lambda _: resposta, saida=lambda *_: None, eh_terminal=lambda: True)
                )

    def test_sem_terminal_recusa_em_vez_de_aprovar(self):
        with self.assertRaises(confirm.ErroDeConfirmacao):
            confirm.confirmar_no_terminal(PEDIDO, entrada=lambda _: "publicar", saida=lambda *_: None, eh_terminal=lambda: False)


def navegador(acao):
    """Devolve um abridor de navegador de mentira que roda `acao(url)` numa thread."""
    resultado = {}
    threads = []

    def abrir(url):
        def rodar():
            resultado["retorno"] = acao(url)

        thread = threading.Thread(target=rodar, daemon=True)
        threads.append(thread)
        thread.start()

    def esperar():
        # O servidor encerra ao registrar a decisao; a thread do cliente ainda pode estar lendo a resposta
        for thread in threads:
            thread.join(10)

    abrir.resultado = resultado
    abrir.esperar = esperar
    return abrir


def enviar(url, **campos):
    return httpx.post(url, data=campos, timeout=10)


class TestPagina(unittest.TestCase):
    def test_palavra_certa_na_pagina_confirma(self):
        abrir = navegador(lambda url: (httpx.get(url, timeout=10), enviar(url, palavra="publicar")))
        self.assertTrue(confirm.confirmar_na_pagina(PEDIDO, abrir_navegador=abrir, tempo=15))

    def test_a_pagina_mostra_o_texto_do_post(self):
        abrir = navegador(lambda url: (httpx.get(url, timeout=10), enviar(url, acao="cancelar"))[0])
        confirm.confirmar_na_pagina(PEDIDO, abrir_navegador=abrir, tempo=15)
        abrir.esperar()
        self.assertIn("Meu post de teste", abrir.resultado["retorno"].text)

    def test_texto_com_html_aparece_escapado(self):
        perigoso = {"id": ID, "text": "<script>alert(1)</script>"}
        abrir = navegador(lambda url: (httpx.get(url, timeout=10), enviar(url, acao="cancelar"))[0])
        confirm.confirmar_na_pagina(perigoso, abrir_navegador=abrir, tempo=15)
        abrir.esperar()
        pagina = abrir.resultado["retorno"].text
        self.assertNotIn("<script>alert(1)</script>", pagina)
        self.assertIn("&lt;script&gt;", pagina)

    def test_cancelar_na_pagina_nao_aprova(self):
        abrir = navegador(lambda url: enviar(url, acao="cancelar"))
        self.assertFalse(confirm.confirmar_na_pagina(PEDIDO, abrir_navegador=abrir, tempo=15))

    def test_palavra_errada_tres_vezes_nao_aprova(self):
        abrir = navegador(lambda url: [enviar(url, palavra="sim") for _ in range(3)])
        self.assertFalse(confirm.confirmar_na_pagina(PEDIDO, abrir_navegador=abrir, tempo=15))

    def test_erro_e_acerto_na_mesma_pagina_aprova(self):
        abrir = navegador(lambda url: (enviar(url, palavra="sim"), enviar(url, palavra="publicar")))
        self.assertTrue(confirm.confirmar_na_pagina(PEDIDO, abrir_navegador=abrir, tempo=15))

    def test_sem_resposta_expira_sem_aprovar(self):
        self.assertFalse(confirm.confirmar_na_pagina(PEDIDO, abrir_navegador=lambda url: None, tempo=1))

    def test_caminho_sem_o_codigo_secreto_da_404(self):
        codigos = []

        def acao(url):
            base = url.rsplit("/c/", 1)[0]
            codigos.append(httpx.get(f"{base}/c/errado", timeout=10).status_code)
            codigos.append(httpx.post(f"{base}/c/errado", data={"palavra": "publicar"}, timeout=10).status_code)
            codigos.append(httpx.get(f"{base}/", timeout=10).status_code)
            return enviar(url, acao="cancelar")

        confirm.confirmar_na_pagina(PEDIDO, abrir_navegador=navegador(acao), tempo=15)
        self.assertEqual(codigos, [404, 404, 404])

    def test_host_estranho_e_barrado_mesmo_com_o_codigo_certo(self):
        codigos = []

        def acao(url):
            resposta = httpx.post(url, data={"palavra": "publicar"}, headers={"Host": "site-malicioso.example"}, timeout=10)
            codigos.append(resposta.status_code)
            return enviar(url, acao="cancelar")

        self.assertFalse(confirm.confirmar_na_pagina(PEDIDO, abrir_navegador=navegador(acao), tempo=15))
        self.assertEqual(codigos, [403])

    def test_corpo_grande_demais_e_recusado(self):
        codigos = []

        def acao(url):
            codigos.append(httpx.post(url, content=b"x" * 10000, timeout=10).status_code)
            return enviar(url, acao="cancelar")

        confirm.confirmar_na_pagina(PEDIDO, abrir_navegador=navegador(acao), tempo=15)
        self.assertEqual(codigos, [413])

    def test_o_codigo_secreto_muda_a_cada_confirmacao(self):
        enderecos = []
        for _ in range(2):
            abrir = navegador(lambda url: (enderecos.append(url), enviar(url, acao="cancelar")))
            confirm.confirmar_na_pagina(PEDIDO, abrir_navegador=abrir, tempo=15)
        self.assertEqual(len(enderecos), 2)
        self.assertNotEqual(enderecos[0].rsplit("/", 1)[1], enderecos[1].rsplit("/", 1)[1])
        self.assertTrue(re.match(r"http://127\.0\.0\.1:\d+/c/", enderecos[0]))


class TestPedidos(BaseConfirm):
    def test_carrega_pedido_valido(self):
        self.criar_pedido()
        self.assertEqual(confirm.carregar_pedido(ID)["text"], "Meu post de teste")

    def test_identificador_com_caminho_e_recusado(self):
        for ruim in ("../fora", ID + "\n", "x"):
            with self.subTest(ruim=ruim):
                with self.assertRaises(ValueError):
                    confirm.carregar_pedido(ruim)

    def test_pedido_inexistente_da_erro(self):
        with self.assertRaises(confirm.ErroDeConfirmacao):
            confirm.carregar_pedido(ID)

    def test_aprovar_move_o_pedido(self):
        self.criar_pedido()
        confirm.aprovar(ID)
        self.assertFalse((confirm.pasta_pedidos() / f"{ID}.json").exists())
        self.assertTrue((confirm.pasta_aprovados() / f"{ID}.json").exists())

    def test_listar_ignora_arquivos_fora_do_padrao(self):
        self.criar_pedido()
        (confirm.pasta_pedidos() / "lixo.json").write_text("{}", encoding="utf-8")
        self.assertEqual(confirm.listar_pedidos(), [ID])


class TestComandoConfirm(BaseConfirm):
    def test_cancelado_nao_move_o_pedido(self):
        self.criar_pedido()
        abrir = navegador(lambda url: enviar(url, acao="cancelar"))
        with mock.patch.object(confirm.webbrowser, "open", abrir):
            codigo = confirm.main(["publish", ID, "--web"])
        self.assertEqual(codigo, 1)
        self.assertTrue((confirm.pasta_pedidos() / f"{ID}.json").exists())
        self.assertFalse((confirm.pasta_aprovados() / f"{ID}.json").exists())

    def test_confirmado_move_o_pedido(self):
        self.criar_pedido()
        abrir = navegador(lambda url: enviar(url, palavra="publicar"))
        with mock.patch.object(confirm.webbrowser, "open", abrir):
            codigo = confirm.main(["publish", ID, "--web"])
        self.assertEqual(codigo, 0)
        self.assertTrue((confirm.pasta_aprovados() / f"{ID}.json").exists())

    def test_identificador_ruim_falha_sem_mexer_em_nada(self):
        self.assertEqual(confirm.main(["publish", "../x", "--web"]), 1)


if __name__ == "__main__":
    unittest.main()
