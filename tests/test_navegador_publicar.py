import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import erros  # noqa: E402
import fila  # noqa: E402
import linkedin_web_falso  # noqa: E402
import navegador  # noqa: E402
from test_navegador_ensaio import navegador_real_disponivel  # noqa: E402

TEXTO = "Primeira linha do post.\n\nSegunda linha, depois de uma em branco.\n\n#PowerBI #DAX"
URN = "urn:li:activity:7000000000000000001"


def linhas(texto):
    return [linha.strip() for linha in texto.split("\n") if linha.strip()]


class SessaoDePublicacaoFalsa:
    """Sessao sem navegador: registra a ordem das chamadas e deixa uma etapa falhar de proposito."""

    def __init__(self, falha_em=None, erro=None):
        self.chamadas = []
        self.falha_em = falha_em
        self.erro = erro or erros.ErroDePagina("falhou")
        self.fechada = False

    def _passo(self, nome):
        self.chamadas.append(nome)
        if self.falha_em == nome:
            raise self.erro

    def abrir_feed(self):
        self._passo("feed")

    def abrir_caixa_de_post(self):
        self._passo("caixa")

    def escrever(self, texto):
        self._passo("escrever")

    def anexar_imagem(self, caminho):
        self._passo("anexar")

    def confirmar_visibilidade_publica(self):
        self._passo("visibilidade")

    def conferir_texto(self, texto):
        self._passo("conferir")

    def clicar_publicar(self):
        self._passo("clicar")
        return {"urn": URN, "url": "https://exemplo.test/post"}

    def fechar(self):
        self.fechada = True


class TestPublicarSemNavegador(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.dict(os.environ, {"LINKEDIN_ALLOW_BROWSER": "1"})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_ordem_confere_tudo_e_so_depois_clica(self):
        sessao = SessaoDePublicacaoFalsa()
        resultado = navegador.publicar({"kind": "text", "text": TEXTO}, abrir=lambda: sessao)
        self.assertEqual(sessao.chamadas, ["feed", "caixa", "escrever", "visibilidade", "conferir", "clicar"])
        self.assertEqual(resultado["urn"], URN)
        self.assertTrue(sessao.fechada)

    def com_imagem(self):
        """Rascunho de imagem com um arquivo dentro de uma pasta de midia temporaria."""
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        patcher = mock.patch.dict(os.environ, {"LINKEDIN_MEDIA_DIR": pasta.name})
        patcher.start()
        self.addCleanup(patcher.stop)
        (Path(pasta.name) / "capa.png").write_bytes(b"png")
        return {"kind": "image", "text": TEXTO, "media_path": str(Path(pasta.name) / "capa.png")}

    def test_com_imagem_anexa_antes_de_conferir_e_clicar(self):
        sessao = SessaoDePublicacaoFalsa()
        navegador.publicar(self.com_imagem(), abrir=lambda: sessao)
        self.assertEqual(
            sessao.chamadas, ["feed", "caixa", "escrever", "anexar", "visibilidade", "conferir", "clicar"]
        )

    def test_falha_ao_anexar_nunca_clica(self):
        sessao = SessaoDePublicacaoFalsa(falha_em="anexar")
        with self.assertRaises(erros.ErroDePagina):
            navegador.publicar(self.com_imagem(), abrir=lambda: sessao)
        self.assertNotIn("clicar", sessao.chamadas)
        self.assertTrue(sessao.fechada)

    def test_texto_sem_imagem_nao_anexa_nada(self):
        sessao = SessaoDePublicacaoFalsa()
        navegador.publicar({"kind": "text", "text": TEXTO}, abrir=lambda: sessao)
        self.assertNotIn("anexar", sessao.chamadas)

    def test_falha_antes_do_clique_nunca_clica(self):
        for etapa in ("feed", "caixa", "escrever", "visibilidade", "conferir"):
            with self.subTest(etapa=etapa):
                sessao = SessaoDePublicacaoFalsa(falha_em=etapa)
                with self.assertRaises(erros.ErroDePagina):
                    navegador.publicar({"kind": "text", "text": TEXTO}, abrir=lambda: sessao)
                self.assertNotIn("clicar", sessao.chamadas)
                self.assertTrue(sessao.fechada)

    def test_resultado_incerto_e_repassado_e_o_clique_nao_se_repete(self):
        sessao = SessaoDePublicacaoFalsa(falha_em="clicar", erro=erros.PublicacaoIncerta("incerto"))
        with self.assertRaises(erros.PublicacaoIncerta):
            navegador.publicar({"kind": "text", "text": TEXTO}, abrir=lambda: sessao)
        self.assertEqual(sessao.chamadas.count("clicar"), 1)
        self.assertTrue(sessao.fechada)

    def test_tipo_vazio_e_sem_liberacao_nem_abrem_o_navegador(self):
        abertos = []
        for rascunho in ({"kind": "document", "text": TEXTO}, {"kind": "text", "text": "  "}):
            with self.assertRaises((erros.TipoNaoSuportado, ValueError)):
                navegador.publicar(rascunho, abrir=lambda: abertos.append(1))
        with mock.patch.dict(os.environ, {"LINKEDIN_ALLOW_BROWSER": ""}):
            with self.assertRaises(erros.NavegadorIndisponivel):
                navegador.publicar({"kind": "text", "text": TEXTO}, abrir=lambda: abertos.append(1))
        self.assertEqual(abertos, [])


class TestFilaEscolheOPublicador(unittest.TestCase):
    def test_backend_browser_usa_o_navegador(self):
        with mock.patch.dict(os.environ, {"LINKEDIN_BACKEND": "browser", "LINKEDIN_ALLOW_BROWSER": "1"}):
            with mock.patch.object(navegador, "publicar", return_value={"urn": "a", "url": "b"}) as publicar:
                self.assertEqual(fila.publicador_padrao({"kind": "text"}), {"urn": "a", "url": "b"})
        publicar.assert_called_once()

    def test_backend_api_continua_usando_a_api(self):
        import linkedin_api

        with mock.patch.dict(os.environ, {"LINKEDIN_BACKEND": "api"}):
            with mock.patch.object(linkedin_api, "publicar", return_value={"urn": "x", "url": "y"}) as api:
                with mock.patch.object(navegador, "publicar") as site:
                    fila.publicador_padrao({"kind": "text"})
        api.assert_called_once()
        site.assert_not_called()

    def test_run_due_direct_publica_pelo_navegador_e_move_para_published(self):
        sessao = SessaoDePublicacaoFalsa()
        with tempfile.TemporaryDirectory() as pasta, mock.patch.dict(
            os.environ,
            {"LINKEDIN_DATA_DIR": pasta, "LINKEDIN_BACKEND": "browser", "LINKEDIN_ALLOW_BROWSER": "1"},
        ):
            rascunho = fila.criar_rascunho("text", "texto de teste")
            fila.agendar(rascunho["id"], "2099-01-01T08:30:00-03:00")
            with mock.patch.object(navegador, "abrir_sessao", return_value=sessao):
                relatorio = fila.run_due(agora=fila._agora().replace(year=2100), modo="direct")
        self.assertEqual(relatorio["publicados"], [rascunho["id"]])
        self.assertEqual(sessao.chamadas.count("clicar"), 1)


@unittest.skipUnless(navegador_real_disponivel(), "precisa do Playwright e de um navegador instalado")
class TestPublicarComNavegadorDeVerdade(unittest.TestCase):
    """Usa o Chrome de verdade contra o site de mentira (nunca o LinkedIn real)."""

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
        for nome, valor in (("ESPERA_DA_PAGINA_MS", 2000), ("PAUSA_DO_FEED_MS", 0)):
            outro = mock.patch.object(navegador, nome, valor)
            outro.start()
            self.addCleanup(outro.stop)

    def abrir_escondido(self):
        pasta = Path(self.pasta.name) / "browser-profile"
        pasta.mkdir(exist_ok=True)
        return navegador.SessaoPlaywright(pasta, navegador.canal_do_navegador(), escondido=True)

    def publicar(self):
        return navegador.publicar({"kind": "text", "text": TEXTO}, abrir=self.abrir_escondido)

    def test_publica_uma_vez_com_os_paragrafos_e_devolve_o_link(self):
        resultado = self.publicar()
        self.assertEqual(len(self.falso.publicados), 1)
        self.assertEqual(linhas(self.falso.publicados[0]), linhas(TEXTO))
        self.assertEqual(resultado["urn"], URN)
        self.assertTrue(resultado["url"].endswith(f"/feed/update/{URN}/"), resultado["url"])

    def rascunho_com_imagem(self):
        pasta = Path(self.pasta.name) / "media"
        pasta.mkdir(exist_ok=True)
        (pasta / "capa.png").write_bytes(b"png")
        return {"kind": "image", "text": TEXTO, "media_path": str(pasta / "capa.png")}

    def test_publica_com_a_imagem_anexada(self):
        navegador.publicar(self.rascunho_com_imagem(), abrir=self.abrir_escondido)
        self.assertEqual(len(self.falso.publicados), 1)
        self.assertEqual(self.falso.anexos_publicados, ["capa.png"])
        self.assertEqual(linhas(self.falso.publicados[0]), linhas(TEXTO))

    def test_post_de_texto_sai_sem_anexo(self):
        self.publicar()
        self.assertEqual(self.falso.anexos_publicados, [""])

    def test_imagem_que_nao_aparece_na_caixa_nao_publica(self):
        self.falso.previa_nao_aparece = True
        with self.assertRaises(erros.ErroDePagina) as contexto:
            navegador.publicar(self.rascunho_com_imagem(), abrir=self.abrir_escondido)
        self.assertIn("imagem nao apareceu", str(contexto.exception))
        self.assertEqual(self.falso.publicados, [])

    def test_sem_botao_de_midia_nao_publica(self):
        self.falso.sem_botao_midia = True
        with self.assertRaises(erros.ErroDePagina):
            navegador.publicar(self.rascunho_com_imagem(), abrir=self.abrir_escondido)
        self.assertEqual(self.falso.publicados, [])

    def test_ensaio_de_imagem_anexa_e_nao_clica(self):
        resultado = navegador.ensaio(self.rascunho_com_imagem(), tempo=1, abrir=self.abrir_escondido)
        self.assertTrue(resultado["imagem_anexada"])
        self.assertEqual(self.falso.publicados, [])

    def test_visibilidade_em_portugues_tambem_vale(self):
        self.falso.visibilidade = "Publicar para Qualquer pessoa"
        self.publicar()
        self.assertEqual(len(self.falso.publicados), 1)

    def test_visibilidade_restrita_nao_publica(self):
        self.falso.visibilidade = "Post to Connections only"
        with self.assertRaises(erros.ErroDePagina) as contexto:
            self.publicar()
        self.assertIn("publico", str(contexto.exception))
        self.assertEqual(self.falso.publicados, [])

    def test_texto_alterado_pelo_site_nao_publica(self):
        self.falso.altera_texto = True
        with self.assertRaises(erros.ErroDePagina):
            self.publicar()
        self.assertEqual(self.falso.publicados, [])

    def test_sem_botao_publicar_nao_publica(self):
        self.falso.sem_botao_publicar = True
        with self.assertRaises(erros.ErroDePagina):
            self.publicar()
        self.assertEqual(self.falso.publicados, [])

    def test_dois_botoes_publicar_e_ambiguo_e_nao_publica(self):
        self.falso.dois_botoes_publicar = True
        with self.assertRaises(erros.ErroDePagina) as contexto:
            self.publicar()
        self.assertIn("2 botoes", str(contexto.exception))
        self.assertEqual(self.falso.publicados, [])

    def test_botao_publicar_desabilitado_nao_publica(self):
        self.falso.botao_publicar_desabilitado = True
        with self.assertRaises(erros.ErroDePagina) as contexto:
            self.publicar()
        self.assertIn("desabilitado", str(contexto.exception))
        self.assertEqual(self.falso.publicados, [])

    def test_caixa_que_nao_fecha_e_resultado_incerto_com_um_unico_clique(self):
        self.falso.caixa_nao_fecha = True
        with self.assertRaises(erros.PublicacaoIncerta):
            self.publicar()
        self.assertEqual(len(self.falso.publicados), 1)

    def test_sessao_vencida_nao_digita_nem_publica(self):
        self.falso.sessao_vencida = True
        with self.assertRaises(navegador.ErroDeLoginNavegador):
            self.publicar()
        self.assertEqual((self.falso.digitados, self.falso.publicados), ([], []))

    def test_ensaio_confere_o_botao_mas_nao_clica(self):
        resultado = navegador.ensaio({"kind": "text", "text": TEXTO}, tempo=1, abrir=self.abrir_escondido)
        self.assertTrue(resultado["botao_publicar_pronto"])
        self.assertEqual(self.falso.publicados, [])


if __name__ == "__main__":
    unittest.main()
