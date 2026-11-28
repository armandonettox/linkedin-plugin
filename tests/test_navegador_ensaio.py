import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import erros  # noqa: E402
import linkedin_web_falso  # noqa: E402
import navegador  # noqa: E402

TEXTO = "Primeiro post de teste do plugin"


class SessaoDeEnsaioFalsa:
    """Sessao sem navegador: so conta o que o ensaio pediu."""

    def __init__(self):
        self.passos = []
        self.fechada = False

    def abrir_feed(self):
        self.passos.append("feed")

    def abrir_caixa_de_post(self):
        self.passos.append("caixa")

    def escrever(self, texto):
        self.passos.append(("escrever", texto))

    def anexar_imagem(self, caminho):
        self.passos.append(("anexar", caminho))

    def conferir_texto(self, texto):
        self.passos.append("conferir")

    def confirmar_visibilidade_publica(self):
        self.passos.append("visibilidade")

    def localizar_botao_publicar(self):
        self.passos.append("botao")

    def esperar_ate_fechar(self, tempo):
        self.passos.append("esperar")

    def fechar(self):
        self.fechada = True


class TestEnsaioSemNavegador(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.dict(os.environ, {"LINKEDIN_ALLOW_BROWSER": "1"})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_ensaio_escreve_e_espera_sem_publicar(self):
        sessao = SessaoDeEnsaioFalsa()
        resultado = navegador.ensaio({"kind": "text", "text": TEXTO}, tempo=1, abrir=lambda: sessao)
        self.assertEqual(sessao.passos, ["feed", "caixa", ("escrever", TEXTO), "visibilidade", "botao", "esperar"])
        self.assertEqual(
            resultado,
            {
                "ensaio": True,
                "publicado": False,
                "agendado": False,
                "caracteres": len(TEXTO),
                "visibilidade_publica": True,
                "botao_publicar_pronto": True,
                "imagem_anexada": False,
                "agendamento_conferido": False,
            },
        )
        self.assertTrue(sessao.fechada)

    def test_ensaio_de_imagem_anexa_a_imagem_e_nao_publica(self):
        with tempfile.TemporaryDirectory() as pasta, mock.patch.dict(os.environ, {"LINKEDIN_MEDIA_DIR": pasta}):
            (Path(pasta) / "capa.png").write_bytes(b"png")
            sessao = SessaoDeEnsaioFalsa()
            resultado = navegador.ensaio(
                {"kind": "image", "text": TEXTO, "media_path": str(Path(pasta) / "capa.png")}, 1, lambda: sessao
            )
        self.assertTrue(resultado["imagem_anexada"])
        self.assertEqual([p[0] for p in sessao.passos if isinstance(p, tuple)], ["escrever", "anexar"])
        self.assertFalse(resultado["publicado"])

    def test_imagem_fora_da_pasta_de_midia_nem_abre_o_navegador(self):
        abertos = []
        with tempfile.TemporaryDirectory() as midia, tempfile.TemporaryDirectory() as fora:
            (Path(fora) / "capa.png").write_bytes(b"png")
            with mock.patch.dict(os.environ, {"LINKEDIN_MEDIA_DIR": midia}):
                for caminho in (str(Path(fora) / "capa.png"), "", "nao-existe.png"):
                    with self.assertRaises(ValueError):
                        navegador.ensaio({"kind": "image", "text": TEXTO, "media_path": caminho}, 1, lambda: abertos.append(1))
        self.assertEqual(abertos, [])

    def test_link_vai_no_fim_do_texto(self):
        sessao = SessaoDeEnsaioFalsa()
        navegador.ensaio({"kind": "link", "text": TEXTO, "link": "https://exemplo.com/a"}, 1, lambda: sessao)
        self.assertEqual(sessao.passos[2], ("escrever", TEXTO + "\n\nhttps://exemplo.com/a"))

    def test_tipo_nao_suportado_nem_abre_o_navegador(self):
        abertos = []
        for tipo in ("document", "poll", "video"):
            with self.assertRaises(erros.TipoNaoSuportado):
                navegador.ensaio({"kind": tipo, "text": TEXTO}, 1, lambda: abertos.append(1))
        self.assertEqual(abertos, [])

    def test_texto_vazio_nem_abre_o_navegador(self):
        abertos = []
        with self.assertRaises(ValueError):
            navegador.ensaio({"kind": "text", "text": "   "}, 1, lambda: abertos.append(1))
        self.assertEqual(abertos, [])

    def test_sem_liberacao_nem_abre_o_navegador(self):
        abertos = []
        with mock.patch.dict(os.environ, {"LINKEDIN_ALLOW_BROWSER": ""}):
            with self.assertRaises(erros.NavegadorIndisponivel):
                navegador.ensaio({"kind": "text", "text": TEXTO}, 1, lambda: abertos.append(1))
        self.assertEqual(abertos, [])

    def test_erro_no_meio_fecha_o_navegador(self):
        sessao = SessaoDeEnsaioFalsa()
        sessao.abrir_caixa_de_post = lambda: (_ for _ in ()).throw(erros.ErroDePagina("mudou"))
        with self.assertRaises(erros.ErroDePagina):
            navegador.ensaio({"kind": "text", "text": TEXTO}, 1, lambda: sessao)
        self.assertTrue(sessao.fechada)

    def test_rotulos_do_botao_de_comecar_post(self):
        aceitos = ("Começar publicação", "Começar um post", "Começar uma publicação", "Start a post")
        for rotulo in aceitos:
            self.assertTrue(navegador.BOTAO_DE_POST.search(rotulo), rotulo)
        # Botoes de outras publicacoes do feed nao podem ser confundidos com o de criar
        for rotulo in ("Ocultar publicação de Alguem", "Novas publicações", "Compartilhar"):
            self.assertFalse(navegador.BOTAO_DE_POST.search(rotulo), rotulo)

    def test_linha_de_comando_pede_texto_ou_rascunho(self):
        with mock.patch("sys.stderr"):
            self.assertEqual(navegador.main(["ensaio"]), 1)
            self.assertEqual(navegador.main(["ensaio", "--texto", "a", "--rascunho", "b"]), 1)


def navegador_real_disponivel() -> bool:
    try:
        pasta = tempfile.mkdtemp()
        sessao = navegador.SessaoPlaywright(pasta, navegador.canal_do_navegador(), escondido=True)
        sessao.fechar()
        return True
    except Exception:
        return False


@unittest.skipUnless(navegador_real_disponivel(), "precisa do Playwright e de um navegador instalado")
class TestEnsaioComNavegadorDeVerdade(unittest.TestCase):
    """Usa o Chrome de verdade, mas contra o site de mentira (nunca o LinkedIn real)."""

    def setUp(self):
        self.falso = linkedin_web_falso.LinkedInWebFalso().iniciar()
        self.addCleanup(self.falso.parar)
        self.pasta = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.pasta.cleanup)
        patcher = mock.patch.dict(
            os.environ,
            {
                "LINKEDIN_DATA_DIR": self.pasta.name,
                "LINKEDIN_ALLOW_BROWSER": "1",
                "LINKEDIN_WEB_BASE_URL": self.falso.url,
            },
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        patcher_espera = mock.patch.object(navegador, "ESPERA_DA_PAGINA_MS", 2000)
        patcher_espera.start()
        self.addCleanup(patcher_espera.stop)
        patcher_pausa = mock.patch.object(navegador, "PAUSA_DO_FEED_MS", 0)
        patcher_pausa.start()
        self.addCleanup(patcher_pausa.stop)

    def abrir_escondido(self):
        pasta = Path(self.pasta.name) / "browser-profile"
        pasta.mkdir(exist_ok=True)
        return navegador.SessaoPlaywright(pasta, navegador.canal_do_navegador(), escondido=True)

    def test_ensaio_escreve_na_caixa_e_nao_clica_em_publicar(self):
        navegador.ensaio({"kind": "text", "text": TEXTO}, tempo=1, abrir=self.abrir_escondido)
        self.assertEqual(self.falso.digitados[-1], TEXTO)
        self.assertEqual(self.falso.publicados, [])

    def test_o_site_de_mentira_registra_quando_alguem_clica_em_publicar(self):
        # Irmao do teste acima: prova que o registro funciona, entao "nenhum clique" vale algo
        sessao = self.abrir_escondido()
        try:
            sessao.abrir_feed()
            sessao.abrir_caixa_de_post()
            sessao.escrever(TEXTO)
            sessao._pagina.get_by_role("button", name="Publicar").click()
            deadline = time.monotonic() + 5
            while not self.falso.publicados and time.monotonic() < deadline:
                time.sleep(0.1)
        finally:
            sessao.fechar()
        self.assertEqual(self.falso.publicados, [TEXTO])

    def test_sessao_vencida_pede_novo_login_e_nao_digita(self):
        self.falso.sessao_vencida = True
        with self.assertRaises(navegador.ErroDeLoginNavegador) as contexto:
            navegador.ensaio({"kind": "text", "text": TEXTO}, tempo=1, abrir=self.abrir_escondido)
        self.assertIn("venceu", str(contexto.exception))
        self.assertEqual(self.falso.digitados, [])

    def test_texto_que_nao_aparece_na_caixa_da_erro_e_nao_publica(self):
        self.falso.descarta_texto = True
        with self.assertRaises(erros.ErroDePagina) as contexto:
            navegador.ensaio({"kind": "text", "text": TEXTO}, tempo=1, abrir=self.abrir_escondido)
        self.assertIn("nao apareceu", str(contexto.exception))
        self.assertEqual(self.falso.publicados, [])

    def test_botao_que_ignora_o_primeiro_clique_e_clicado_de_novo(self):
        self.falso.ignora_primeiro_clique = True
        navegador.ensaio({"kind": "text", "text": TEXTO}, tempo=1, abrir=self.abrir_escondido)
        self.assertEqual(self.falso.digitados[-1], TEXTO)
        self.assertEqual(self.falso.publicados, [])

    def test_pagina_que_mudou_da_erro_claro(self):
        self.falso.sem_botao = True
        with self.assertRaises(erros.ErroDePagina) as contexto:
            navegador.ensaio({"kind": "text", "text": TEXTO}, tempo=1, abrir=self.abrir_escondido)
        self.assertIn("Nada foi publicado", str(contexto.exception))
        self.assertEqual(self.falso.publicados, [])


if __name__ == "__main__":
    unittest.main()
