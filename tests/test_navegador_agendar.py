import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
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
QUANDO = datetime(2031, 12, 2, 11, 30, tzinfo=timezone.utc)
FUTURO = "2099-01-01T08:30:00-03:00"


def linhas(texto):
    return [linha.strip() for linha in texto.split("\n") if linha.strip()]


class SessaoDeAgendaFalsa:
    """Sessao sem navegador: registra a ordem das chamadas e deixa uma etapa falhar de proposito."""

    def __init__(self, falha_em=None, erro=None):
        self.chamadas = []
        self.horarios = []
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

    def definir_agendamento(self, quando):
        self.horarios.append(quando)
        self._passo("definir")

    def clicar_agendar(self):
        self._passo("clicar")
        return {"agendado": True}

    def localizar_botao_publicar(self):
        self._passo("botao-publicar")

    def localizar_botao_agendar(self):
        self._passo("botao-agendar")

    def esperar_ate_fechar(self, tempo):
        self._passo("esperar")

    def fechar(self):
        self.fechada = True


class BaseComLiberacao(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.dict(os.environ, {"LINKEDIN_ALLOW_BROWSER": "1"})
        patcher.start()
        self.addCleanup(patcher.stop)


class TestAgendarSemNavegador(BaseComLiberacao):
    def agendar(self, sessao, rascunho=None, quando=QUANDO):
        return navegador.agendar(rascunho or {"kind": "text", "text": TEXTO}, quando, abrir=lambda: sessao)

    def test_ordem_confere_tudo_e_so_depois_clica_uma_vez(self):
        sessao = SessaoDeAgendaFalsa()
        resultado = self.agendar(sessao)
        self.assertEqual(
            sessao.chamadas, ["feed", "caixa", "escrever", "visibilidade", "conferir", "definir", "conferir", "clicar"]
        )
        self.assertEqual(resultado, {"agendado": True, "para": QUANDO.isoformat()})
        self.assertTrue(sessao.fechada)

    def test_o_horario_vai_para_o_site_no_fuso_do_computador(self):
        sessao = SessaoDeAgendaFalsa()
        self.agendar(sessao)
        self.assertEqual(sessao.horarios, [QUANDO.astimezone()])
        self.assertEqual(sessao.horarios[0].utcoffset(), QUANDO.astimezone().utcoffset())

    def test_com_imagem_anexa_antes_das_conferencias(self):
        with tempfile.TemporaryDirectory() as pasta, mock.patch.dict(os.environ, {"LINKEDIN_MEDIA_DIR": pasta}):
            (Path(pasta) / "capa.png").write_bytes(b"png")
            sessao = SessaoDeAgendaFalsa()
            self.agendar(sessao, {"kind": "image", "text": TEXTO, "media_path": str(Path(pasta) / "capa.png")})
        self.assertEqual(sessao.chamadas[2:5], ["escrever", "anexar", "visibilidade"])

    def test_falha_antes_do_clique_nunca_clica(self):
        for etapa in ("feed", "caixa", "escrever", "visibilidade", "conferir", "definir"):
            with self.subTest(etapa=etapa):
                sessao = SessaoDeAgendaFalsa(falha_em=etapa)
                with self.assertRaises(erros.ErroDePagina):
                    self.agendar(sessao)
                self.assertNotIn("clicar", sessao.chamadas)
                self.assertTrue(sessao.fechada)

    def test_resultado_incerto_e_repassado_e_o_clique_nao_se_repete(self):
        sessao = SessaoDeAgendaFalsa(falha_em="clicar", erro=erros.PublicacaoIncerta("incerto"))
        with self.assertRaises(erros.PublicacaoIncerta):
            self.agendar(sessao)
        self.assertEqual(sessao.chamadas.count("clicar"), 1)
        self.assertTrue(sessao.fechada)

    def test_horario_ruim_nem_abre_o_navegador(self):
        abertos = []
        agora = datetime.now(timezone.utc)
        for quando in (
            datetime(2031, 12, 2, 8, 30),  # sem fuso
            agora - timedelta(hours=1),  # passado
            agora + timedelta(minutes=10),  # perto demais
        ):
            with self.assertRaises(ValueError):
                navegador.agendar({"kind": "text", "text": TEXTO}, quando, abrir=lambda: abertos.append(1))
        self.assertEqual(abertos, [])

    def test_tipo_nao_suportado_e_sem_liberacao_nem_abrem(self):
        abertos = []
        with self.assertRaises(erros.TipoNaoSuportado):
            navegador.agendar({"kind": "poll", "text": TEXTO}, QUANDO, abrir=lambda: abertos.append(1))
        with mock.patch.dict(os.environ, {"LINKEDIN_ALLOW_BROWSER": ""}):
            with self.assertRaises(erros.NavegadorIndisponivel):
                navegador.agendar({"kind": "text", "text": TEXTO}, QUANDO, abrir=lambda: abertos.append(1))
        self.assertEqual(abertos, [])

    def test_ensaio_com_horario_confere_o_agendamento_e_nao_clica(self):
        sessao = SessaoDeAgendaFalsa()
        resultado = navegador.ensaio({"kind": "text", "text": TEXTO}, 1, lambda: sessao, quando=QUANDO)
        self.assertTrue(resultado["agendamento_conferido"])
        self.assertFalse(resultado["agendado"])
        self.assertNotIn("clicar", sessao.chamadas)
        self.assertIn("botao-agendar", sessao.chamadas)

    def test_linha_de_comando_do_ensaio_aceita_o_horario(self):
        with mock.patch.object(navegador, "ensaio", return_value={"ok": True}) as ensaio:
            with mock.patch("builtins.print"):
                codigo = navegador.main(["ensaio", "--texto", "teste", "--quando", "2031-12-02T08:30:00-03:00"])
        self.assertEqual(codigo, 0)
        self.assertEqual(ensaio.call_args.kwargs["quando"], datetime.fromisoformat("2031-12-02T08:30:00-03:00"))


class TestFilaAgendaNoLinkedin(unittest.TestCase):
    def setUp(self):
        self.pasta = tempfile.TemporaryDirectory()
        self.addCleanup(self.pasta.cleanup)
        patcher = mock.patch.dict(os.environ, {"LINKEDIN_DATA_DIR": self.pasta.name, "LINKEDIN_MODE": "draft"})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.rascunho = fila.criar_rascunho("text", "texto de teste")
        fila.agendar(self.rascunho["id"], FUTURO)
        self.chamadas = []

    def agendador(self, rascunho, quando):
        self.chamadas.append((rascunho["id"], quando))
        return {"agendado": True}

    def existe(self, nome):
        return fila._arquivo(nome, self.rascunho["id"]).exists()

    def test_sem_confirmacao_no_modo_draft_nao_agenda(self):
        with self.assertRaises(ValueError):
            fila.agendar_no_linkedin(self.rascunho["id"], agendador=self.agendador)
        self.assertEqual(self.chamadas, [])
        self.assertTrue(self.existe("queue"))

    def test_com_confirmacao_agenda_e_tira_da_fila_local(self):
        resultado = fila.agendar_no_linkedin(self.rascunho["id"], agendador=self.agendador, confirmado=True)
        self.assertTrue(resultado["agendado_no_linkedin"])
        self.assertEqual(self.chamadas[0][1], datetime.fromisoformat(FUTURO))
        self.assertTrue(self.existe("scheduled_linkedin"))
        self.assertFalse(self.existe("queue"))
        self.assertFalse(self.existe("drafts"))

    def test_no_modo_direct_nao_precisa_de_confirmacao(self):
        with mock.patch.dict(os.environ, {"LINKEDIN_MODE": "direct"}):
            fila.agendar_no_linkedin(self.rascunho["id"], agendador=self.agendador)
        self.assertEqual(len(self.chamadas), 1)

    def test_depois_de_agendado_o_run_due_nao_publica_de_novo(self):
        fila.agendar_no_linkedin(self.rascunho["id"], agendador=self.agendador, confirmado=True)
        publicados = []
        relatorio = fila.run_due(publicador=lambda r: publicados.append(r), agora=fila._agora().replace(year=2100), modo="direct")
        self.assertEqual((publicados, relatorio["publicados"]), ([], []))
        with self.assertRaises(ValueError):
            fila.agendar_no_linkedin(self.rascunho["id"], agendador=self.agendador, confirmado=True)
        self.assertEqual(len(self.chamadas), 1)

    def test_rascunho_fora_da_fila_nao_agenda(self):
        solto = fila.criar_rascunho("text", "outro texto")
        with self.assertRaises(ValueError):
            fila.agendar_no_linkedin(solto["id"], agendador=self.agendador, confirmado=True)
        self.assertEqual(self.chamadas, [])

    def test_resultado_incerto_vai_para_failed_e_nao_repete(self):
        def incerto(rascunho, quando):
            self.chamadas.append(1)
            raise erros.PublicacaoIncerta("incerto")

        with self.assertRaises(erros.PublicacaoIncerta):
            fila.agendar_no_linkedin(self.rascunho["id"], agendador=incerto, confirmado=True)
        self.assertTrue(self.existe("failed"))
        self.assertFalse(self.existe("queue"))
        self.assertFalse(self.existe("scheduled_linkedin"))
        with self.assertRaises(ValueError):
            fila.agendar_no_linkedin(self.rascunho["id"], agendador=incerto, confirmado=True)
        self.assertEqual(len(self.chamadas), 1)

    def test_erro_de_pagina_deixa_o_post_na_fila_para_tentar_de_novo(self):
        def falha(rascunho, quando):
            raise erros.ErroDePagina("mudou")

        with self.assertRaises(erros.ErroDePagina):
            fila.agendar_no_linkedin(self.rascunho["id"], agendador=falha, confirmado=True)
        self.assertTrue(self.existe("queue"))
        self.assertFalse(self.existe("failed"))
        self.assertFalse(self.existe("scheduled_linkedin"))

    def test_backend_api_nao_agenda_pelo_linkedin(self):
        with mock.patch.dict(os.environ, {"LINKEDIN_BACKEND": "api"}):
            with self.assertRaises(erros.PublicadorIndisponivel):
                fila.agendar_no_linkedin(self.rascunho["id"], confirmado=True)
        self.assertTrue(self.existe("queue"))

    def test_linha_de_comando_sem_sim_recusa(self):
        with mock.patch("sys.stderr"):
            self.assertEqual(fila.main(["agendar-linkedin", self.rascunho["id"]]), 1)
        self.assertTrue(self.existe("queue"))


@unittest.skipUnless(navegador_real_disponivel(), "precisa do Playwright e de um navegador instalado")
class TestAgendarComNavegadorDeVerdade(unittest.TestCase):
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
        self.local = QUANDO.astimezone()

    def abrir_escondido(self):
        pasta = Path(self.pasta.name) / "browser-profile"
        pasta.mkdir(exist_ok=True)
        return navegador.SessaoPlaywright(pasta, navegador.canal_do_navegador(), escondido=True)

    def agendar(self, rascunho=None):
        return navegador.agendar(rascunho or {"kind": "text", "text": TEXTO}, QUANDO, abrir=self.abrir_escondido)

    def test_agenda_uma_vez_com_a_data_e_a_hora_do_fuso_local(self):
        resultado = self.agendar()
        self.assertTrue(resultado["agendado"])
        self.assertEqual(len(self.falso.agendados), 1)
        agendado = self.falso.agendados[0]
        self.assertEqual((agendado["data"], agendado["hora"]), (self.local.strftime("%d/%m/%Y"), self.local.strftime("%H:%M")))
        self.assertEqual(linhas(agendado["texto"]), linhas(TEXTO))
        self.assertEqual(self.falso.publicados, [])

    def test_agenda_um_segundo_post_quando_o_relogio_ja_mostra_o_numero(self):
        self.agendar()
        outro = QUANDO + timedelta(days=7)
        navegador.agendar({"kind": "text", "text": TEXTO + " outra vez"}, outro, abrir=self.abrir_escondido)
        self.assertEqual(len(self.falso.agendados), 2)
        self.assertEqual(self.falso.agendados[1]["data"], outro.astimezone().strftime("%d/%m/%Y"))

    def test_agenda_com_a_imagem_anexada(self):
        pasta = Path(self.pasta.name) / "media"
        pasta.mkdir(exist_ok=True)
        (pasta / "capa.png").write_bytes(b"png")
        self.agendar({"kind": "image", "text": TEXTO, "media_path": str(pasta / "capa.png")})
        self.assertEqual(self.falso.agendados[0]["anexo"], "capa.png")

    def test_data_diferente_na_tela_nao_agenda(self):
        self.falso.resumo_errado = True
        with self.assertRaises(erros.ErroDePagina) as contexto:
            self.agendar()
        self.assertIn("nao e a pedida", str(contexto.exception))
        self.assertEqual(self.falso.agendados, [])

    def test_hora_que_nao_pegou_na_primeira_vez_e_digitada_de_novo(self):
        self.falso.ignora_primeira_hora = True
        self.agendar()
        self.assertEqual(len(self.falso.agendados), 1)
        self.assertEqual(self.falso.agendados[0]["hora"], self.local.strftime("%H:%M"))

    def test_hora_que_nunca_pega_nao_agenda(self):
        self.falso.ignora_primeira_hora = True
        with mock.patch.object(navegador, "TENTATIVAS_DE_ESCRITA", 1):
            with self.assertRaises(erros.ErroDePagina):
                self.agendar()
        self.assertEqual(self.falso.agendados, [])

    def test_sem_relogio_nao_agenda(self):
        self.falso.sem_relogio = True
        with self.assertRaises(erros.ErroDePagina):
            self.agendar()
        self.assertEqual(self.falso.agendados, [])

    def test_visibilidade_restrita_nao_agenda(self):
        self.falso.visibilidade = "Post to Connections only"
        with self.assertRaises(erros.ErroDePagina):
            self.agendar()
        self.assertEqual(self.falso.agendados, [])

    def test_caixa_que_nao_fecha_e_resultado_incerto_com_um_unico_clique(self):
        self.falso.agendar_nao_fecha = True
        with self.assertRaises(erros.PublicacaoIncerta) as contexto:
            self.agendar()
        self.assertIn("lista de posts agendados", str(contexto.exception))
        self.assertEqual(len(self.falso.agendados), 1)

    def test_sessao_vencida_nao_digita_nem_agenda(self):
        self.falso.sessao_vencida = True
        with self.assertRaises(navegador.ErroDeLoginNavegador):
            self.agendar()
        self.assertEqual((self.falso.digitados, self.falso.agendados), ([], []))

    def test_ensaio_com_horario_nao_agenda_nem_publica(self):
        resultado = navegador.ensaio({"kind": "text", "text": TEXTO}, tempo=1, abrir=self.abrir_escondido, quando=QUANDO)
        self.assertTrue(resultado["agendamento_conferido"])
        self.assertEqual((self.falso.agendados, self.falso.publicados), ([], []))


if __name__ == "__main__":
    unittest.main()
