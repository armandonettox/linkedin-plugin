import json
import os
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))

import confirm  # noqa: E402
import fila  # noqa: E402

AGORA = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
PASSADO = (AGORA - timedelta(hours=1)).isoformat()
FUTURO = (AGORA + timedelta(hours=2)).isoformat()


class Publicador:
    """Publicador de mentira: registra cada chamada para provar o que foi (ou nao foi) publicado."""

    def __init__(self, falhar=False):
        self.chamadas = []
        self.falhar = falhar

    def __call__(self, rascunho):
        self.chamadas.append(rascunho["id"])
        if self.falhar:
            raise RuntimeError("erro de mentira")
        return {"urn": f"urn:li:share:{rascunho['id']}"}


class Base(unittest.TestCase):
    modo = "direct"

    def setUp(self):
        self.pasta = tempfile.TemporaryDirectory()
        self.addCleanup(self.pasta.cleanup)
        self.dados = Path(self.pasta.name) / "dados"
        self.midia = Path(self.pasta.name) / "midia"
        self.midia.mkdir()
        ambiente = {
            "LINKEDIN_DATA_DIR": str(self.dados),
            "LINKEDIN_MEDIA_DIR": str(self.midia),
            "LINKEDIN_MODE": self.modo,
        }
        patcher = mock.patch.dict(os.environ, ambiente)
        patcher.start()
        self.addCleanup(patcher.stop)

    def rascunho(self, texto="Post de teste", **campos):
        return fila.criar_rascunho("text", texto, **campos)["id"]

    def agendado(self, quando=PASSADO, texto="Post de teste"):
        draft_id = self.rascunho(texto)
        # Grava direto: o agendamento pelo caminho normal recusa datas passadas
        fila._gravar(fila._arquivo("queue", draft_id), {"draft_id": draft_id, "publish_at": quando, "attempts": 0})
        return draft_id

    def arquivo_de_midia(self, nome="foto.png"):
        caminho = self.midia / nome
        caminho.write_bytes(b"conteudo")
        return str(caminho)


class TestRascunhos(Base):
    def test_cria_rascunho_de_texto(self):
        resultado = fila.criar_rascunho("text", "  Ola, mundo  ")
        self.assertRegex(resultado["id"], r"\A[a-f0-9]{16}\Z")
        self.assertEqual(fila.carregar_rascunho(resultado["id"])["text"], "Ola, mundo")

    def test_texto_vazio_ou_grande_demais_e_recusado(self):
        for texto in ("", "   ", "a" * 3001):
            with self.subTest(tamanho=len(texto)):
                with self.assertRaises(ValueError):
                    fila.criar_rascunho("text", texto)
        self.assertEqual(fila.listar_rascunhos(), [])

    def test_tipo_desconhecido_e_recusado(self):
        with self.assertRaises(ValueError):
            fila.criar_rascunho("gif", "texto")

    def test_link_https_passa_e_o_resto_e_recusado(self):
        self.assertTrue(fila.criar_rascunho("link", "veja", link="https://example.com/artigo?a=1")["id"])
        for ruim in ("http://example.com", "ftp://example.com", "https://", "https://exa mple.com",
                     "https://example.com\n", "javascript:alert(1)", "example.com"):
            with self.subTest(link=ruim):
                with self.assertRaises(ValueError):
                    fila.criar_rascunho("link", "veja", link=ruim)

    def test_link_exige_o_campo_e_o_texto_simples_recusa(self):
        with self.assertRaises(ValueError):
            fila.criar_rascunho("link", "sem link")
        with self.assertRaises(ValueError):
            fila.criar_rascunho("text", "com link", link="https://example.com")

    def test_midia_dentro_da_pasta_passa(self):
        resultado = fila.criar_rascunho("image", "foto", media_path=self.arquivo_de_midia())
        self.assertEqual(fila.carregar_rascunho(resultado["id"])["kind"], "image")

    def test_midia_pode_ser_caminho_relativo_a_pasta_de_midia(self):
        self.arquivo_de_midia("capa.png")
        self.assertTrue(fila.criar_rascunho("image", "foto", media_path="capa.png")["id"])

    def test_midia_fora_da_pasta_e_recusada(self):
        fora = Path(self.pasta.name) / "fora.png"
        fora.write_bytes(b"x")
        with self.assertRaises(ValueError):
            fila.criar_rascunho("image", "foto", media_path=str(fora))

    def test_midia_com_ponto_ponto_e_recusada(self):
        (Path(self.pasta.name) / "segredo.png").write_bytes(b"x")
        with self.assertRaises(ValueError):
            fila.criar_rascunho("image", "foto", media_path="../segredo.png")

    def test_midia_com_extensao_errada_ou_inexistente_e_recusada(self):
        with self.assertRaises(ValueError):
            fila.criar_rascunho("image", "foto", media_path=self.arquivo_de_midia("nota.txt"))
        with self.assertRaises(ValueError):
            fila.criar_rascunho("image", "foto", media_path="nao-existe.png")
        with self.assertRaises(ValueError):
            fila.criar_rascunho("document", "pdf", media_path=self.arquivo_de_midia("foto.png"))

    def test_documento_e_video_com_a_extensao_certa(self):
        self.assertTrue(fila.criar_rascunho("document", "carrossel", media_path=self.arquivo_de_midia("slides.pdf"))["id"])
        self.assertTrue(fila.criar_rascunho("video", "video", media_path=self.arquivo_de_midia("clipe.mp4"))["id"])

    def test_link_simbolico_para_fora_e_recusado(self):
        alvo = Path(self.pasta.name) / "alvo.png"
        alvo.write_bytes(b"x")
        atalho = self.midia / "atalho.png"
        try:
            atalho.symlink_to(alvo)
        except (OSError, NotImplementedError):
            self.skipTest("sem permissao para criar link simbolico")
        with self.assertRaises(ValueError):
            fila.criar_rascunho("image", "foto", media_path=str(atalho))

    def test_enquete_valida_e_invalidas(self):
        ok = fila.criar_rascunho("poll", "vote", poll_question="Qual?", poll_options=["A", "B"])
        self.assertEqual(fila.carregar_rascunho(ok["id"])["poll"]["duration"], "THREE_DAYS")
        casos = [
            dict(poll_question="Qual?", poll_options=["so uma"]),
            dict(poll_question="Qual?", poll_options=["1", "2", "3", "4", "5"]),
            dict(poll_question="", poll_options=["A", "B"]),
            dict(poll_question="x" * 141, poll_options=["A", "B"]),
            dict(poll_question="Qual?", poll_options=["A", "b" * 31]),
            dict(poll_question="Qual?", poll_options=["A", "B"], poll_duration="UM_ANO"),
        ]
        for caso in casos:
            with self.subTest(caso=caso):
                with self.assertRaises(ValueError):
                    fila.criar_rascunho("poll", "vote", **caso)

    def test_lista_e_apaga_rascunho(self):
        draft_id = self.rascunho("Para apagar")
        self.assertEqual(fila.listar_rascunhos()[0]["status"], "rascunho")
        self.assertEqual(fila.apagar_rascunho(draft_id), {"apagado": True})
        self.assertEqual(fila.listar_rascunhos(), [])
        self.assertEqual(fila.apagar_rascunho(draft_id), {"apagado": False})

    def test_apagar_leva_junto_agendamento_e_pedido(self):
        draft_id = self.agendado(FUTURO)
        fila.pedir_publicacao(draft_id)
        fila.apagar_rascunho(draft_id)
        self.assertEqual(fila.listar_fila(), [])
        self.assertEqual(fila.listar_pedidos_pendentes(), [])

    def test_identificador_ruim_e_recusado(self):
        for ruim in ("../x", "abc", "a" * 16 + "\n"):
            with self.subTest(id=ruim):
                with self.assertRaises(ValueError):
                    fila.carregar_rascunho(ruim)


PNG_1X1 = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde"
    b"\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0\x00\x00\x03\x01\x01\x00\x18\xdd\x8d\xb0\x00\x00\x00\x00IEND\xaeB`\x82"
)


class TestSalvarMidia(Base):
    """upload_media: quem chama o servidor pela rede manda o arquivo em base64, nao um caminho."""

    def test_grava_e_devolve_caminho_dentro_da_pasta_de_midia(self):
        import base64

        resultado = fila.salvar_midia("image", base64.b64encode(PNG_1X1).decode(), extensao=".png")
        caminho = Path(resultado["media_path"])
        self.assertTrue(caminho.is_relative_to(self.midia.resolve()))
        self.assertEqual(caminho.read_bytes(), PNG_1X1)
        self.assertEqual(resultado["bytes"], len(PNG_1X1))

    def test_devolve_caminho_pronto_para_criar_rascunho(self):
        import base64

        resultado = fila.salvar_midia("image", base64.b64encode(PNG_1X1).decode(), extensao=".png")
        draft_id = fila.criar_rascunho("image", "post com foto", media_path=resultado["media_path"])["id"]
        self.assertEqual(fila.carregar_rascunho(draft_id)["media_path"], resultado["media_path"])

    def test_tipo_com_uma_unica_extensao_nao_exige_extensao_explicita(self):
        import base64

        resultado = fila.salvar_midia("document", base64.b64encode(b"conteudo").decode())
        self.assertTrue(resultado["media_path"].endswith(".pdf"))

    def test_tipo_com_varias_extensoes_exige_escolha_explicita(self):
        import base64

        with self.assertRaises(ValueError):
            fila.salvar_midia("image", base64.b64encode(PNG_1X1).decode())

    def test_tipo_invalido_e_recusado(self):
        import base64

        with self.assertRaises(ValueError):
            fila.salvar_midia("texto", base64.b64encode(b"x").decode())

    def test_extensao_fora_do_tipo_e_recusada(self):
        import base64

        with self.assertRaises(ValueError):
            fila.salvar_midia("document", base64.b64encode(b"x").decode(), extensao=".exe")

    def test_base64_invalido_e_recusado(self):
        with self.assertRaises(ValueError):
            fila.salvar_midia("image", "isto nao e base64 valido!!", extensao=".png")

    def test_conteudo_vazio_e_recusado(self):
        for vazio in ("", "   "):
            with self.subTest(valor=vazio):
                with self.assertRaises(ValueError):
                    fila.salvar_midia("image", vazio, extensao=".png")

    def test_arquivo_maior_que_o_limite_e_recusado(self):
        import base64

        grande = base64.b64encode(b"0" * (fila.TAMANHO_MAXIMO["image"] + 1)).decode()
        with self.assertRaises(ValueError):
            fila.salvar_midia("image", grande, extensao=".png")

    def test_nome_do_arquivo_e_sempre_gerado_aqui_nunca_vem_de_fora(self):
        # Nao ha parametro de nome de arquivo nem de caminho: salvar_midia nao aceita um deles
        import base64
        import inspect

        parametros = set(inspect.signature(fila.salvar_midia).parameters)
        self.assertEqual(parametros, {"tipo", "conteudo_base64", "extensao"})
        resultado = fila.salvar_midia("image", base64.b64encode(PNG_1X1).decode(), extensao=".png")
        self.assertRegex(Path(resultado["media_path"]).stem, r"\A[a-f0-9]{16}\Z")


class TestAgendamento(Base):
    def test_agenda_data_futura_com_fuso(self):
        draft_id = self.rascunho()
        resultado = fila.agendar(draft_id, "2026-12-02T09:00:00-03:00", agora=AGORA)
        self.assertEqual(resultado["publish_at"], "2026-12-02T12:00:00+00:00")
        self.assertEqual(fila.listar_rascunhos()[0]["status"], "agendado")

    def test_data_sem_fuso_passada_ou_invalida_e_recusada(self):
        draft_id = self.rascunho()
        for ruim in ("2026-12-02T09:00:00", PASSADO, "amanha", "", None):
            with self.subTest(data=ruim):
                with self.assertRaises(ValueError):
                    fila.agendar(draft_id, ruim, agora=AGORA)
        self.assertEqual(fila.listar_fila(), [])

    def test_rascunho_inexistente_nao_agenda(self):
        with self.assertRaises(ValueError):
            fila.agendar("a" * 16, FUTURO, agora=AGORA)

    def test_fila_vem_ordenada_por_data(self):
        tarde = self.agendado(FUTURO, "tarde")
        cedo = self.agendado(PASSADO, "cedo")
        self.assertEqual([i["draft_id"] for i in fila.listar_fila()], [cedo, tarde])

    def test_cancelar_tira_da_fila_e_guarda_o_rascunho(self):
        draft_id = self.agendado()
        self.assertEqual(fila.cancelar_agendamento(draft_id), {"cancelado": True})
        self.assertEqual(fila.listar_fila(), [])
        self.assertEqual(len(fila.listar_rascunhos()), 1)


class TestRunDueDraft(Base):
    modo = "draft"

    def test_no_modo_draft_nada_e_publicado(self):
        draft_id = self.agendado()
        publicador = Publicador()
        rel = fila.run_due(publicador=publicador, agora=AGORA)
        self.assertEqual(publicador.chamadas, [])
        self.assertEqual(rel["bloqueados"], [draft_id])
        self.assertEqual(len(fila.listar_fila()), 1)


class TestRunDueDirect(Base):
    modo = "direct"

    def test_publica_so_o_que_venceu(self):
        vencido = self.agendado(PASSADO, "vencido")
        futuro = self.agendado(FUTURO, "futuro")
        publicador = Publicador()
        rel = fila.run_due(publicador=publicador, agora=AGORA)
        self.assertEqual(publicador.chamadas, [vencido])
        self.assertEqual(rel["publicados"], [vencido])
        self.assertEqual([i["draft_id"] for i in fila.listar_fila()], [futuro])
        self.assertTrue(fila._arquivo("published", vencido).exists())
        self.assertFalse(fila._arquivo("drafts", vencido).exists())

    def test_rodar_de_novo_nao_publica_duas_vezes(self):
        self.agendado()
        publicador = Publicador()
        fila.run_due(publicador=publicador, agora=AGORA)
        fila.run_due(publicador=publicador, agora=AGORA)
        self.assertEqual(len(publicador.chamadas), 1)

    def test_falha_conta_tentativa_e_depois_vai_para_failed(self):
        draft_id = self.agendado()
        publicador = Publicador(falhar=True)
        for esperado in (1, 2):
            rel = fila.run_due(publicador=publicador, agora=AGORA)
            self.assertEqual(len(rel["erros"]), 1)
            self.assertEqual(fila.listar_fila()[0]["tentativas"], esperado)
        fila.run_due(publicador=publicador, agora=AGORA)
        self.assertEqual(fila.listar_fila(), [])
        self.assertTrue(fila._arquivo("failed", draft_id).exists())
        self.assertTrue(fila._arquivo("drafts", draft_id).exists())
        fila.run_due(publicador=publicador, agora=AGORA)
        self.assertEqual(len(publicador.chamadas), 3)

    def test_falha_de_um_post_nao_para_os_outros(self):
        primeiro = self.agendado(PASSADO, "primeiro")
        segundo = self.agendado((AGORA - timedelta(minutes=30)).isoformat(), "segundo")

        def publicador(rascunho):
            if rascunho["id"] == primeiro:
                raise RuntimeError("falhou")
            return {"urn": "ok"}

        rel = fila.run_due(publicador=publicador, agora=AGORA)
        self.assertEqual(rel["publicados"], [segundo])
        self.assertEqual(len(rel["erros"]), 1)

    def test_publicador_indisponivel_deixa_tudo_como_estava(self):
        self.agendado()
        rel = fila.run_due(agora=AGORA)
        self.assertTrue(rel["indisponivel"])
        self.assertEqual(rel["publicados"], [])
        self.assertEqual(fila.listar_fila()[0]["tentativas"], 0)

    def test_midia_que_sumiu_nao_e_publicada(self):
        caminho = self.arquivo_de_midia()
        draft_id = fila.criar_rascunho("image", "foto", media_path=caminho)["id"]
        fila._gravar(fila._arquivo("queue", draft_id), {"draft_id": draft_id, "publish_at": PASSADO, "attempts": 0})
        os.remove(caminho)
        publicador = Publicador()
        rel = fila.run_due(publicador=publicador, agora=AGORA)
        self.assertEqual(publicador.chamadas, [])
        self.assertEqual(len(rel["erros"]), 1)

    def test_rascunho_apagado_sai_da_fila_com_erro(self):
        draft_id = self.agendado()
        os.remove(fila._arquivo("drafts", draft_id))
        rel = fila.run_due(publicador=Publicador(), agora=AGORA)
        self.assertEqual(len(rel["erros"]), 1)
        self.assertEqual(fila.listar_fila(), [])

    def test_trava_recente_impede_segundo_run_due(self):
        self.agendado()
        trava = self.dados / "queue" / ".run-due.lock"
        trava.parent.mkdir(parents=True, exist_ok=True)
        trava.write_text("")
        publicador = Publicador()
        with self.assertRaises(ValueError):
            fila.run_due(publicador=publicador, agora=AGORA)
        self.assertEqual(publicador.chamadas, [])

    def test_trava_velha_e_ignorada_e_removida_no_fim(self):
        self.agendado()
        trava = self.dados / "queue" / ".run-due.lock"
        trava.parent.mkdir(parents=True, exist_ok=True)
        trava.write_text("")
        velha = time.time() - fila.TEMPO_TRAVA - 60
        os.utime(trava, (velha, velha))
        publicador = Publicador()
        fila.run_due(publicador=publicador, agora=AGORA)
        self.assertEqual(len(publicador.chamadas), 1)
        self.assertFalse(trava.exists())

    def test_publicar_agora_funciona_no_direct(self):
        draft_id = self.rascunho()
        publicador = Publicador()
        resultado = fila.publicar_agora(draft_id, publicador=publicador)
        self.assertEqual(resultado["urn"], f"urn:li:share:{draft_id}")
        self.assertEqual(publicador.chamadas, [draft_id])


class TestRunDueTwoStep(Base):
    modo = "two-step"

    def test_vencidos_viram_pedidos_e_nada_e_publicado(self):
        draft_id = self.agendado()
        publicador = Publicador()
        rel = fila.run_due(publicador=publicador, agora=AGORA)
        self.assertEqual(publicador.chamadas, [])
        self.assertEqual(rel["pedidos_criados"], [draft_id])
        self.assertEqual(fila.listar_fila(), [])
        self.assertEqual(len(fila.listar_pedidos_pendentes()), 1)
        self.assertEqual(fila.listar_rascunhos()[0]["status"], "aguardando-confirmacao")

    def test_rodar_de_novo_nao_duplica_pedido(self):
        self.agendado()
        fila.run_due(publicador=Publicador(), agora=AGORA)
        fila.run_due(publicador=Publicador(), agora=AGORA)
        self.assertEqual(len(fila.listar_pedidos_pendentes()), 1)

    def test_pedido_aprovado_e_publicado_no_proximo_run_due(self):
        draft_id = self.agendado()
        fila.run_due(publicador=Publicador(), agora=AGORA)
        pedido = fila.listar_pedidos_pendentes()[0]["pedido"]
        confirm.aprovar(pedido)
        publicador = Publicador()
        rel = fila.run_due(publicador=publicador, agora=AGORA)
        self.assertEqual(publicador.chamadas, [draft_id])
        self.assertEqual(rel["publicados"], [draft_id])
        self.assertEqual(list((self.dados / "approved").glob("*.json")), [])

    def test_pedido_nao_aprovado_nao_e_publicado(self):
        self.agendado()
        fila.run_due(publicador=Publicador(), agora=AGORA)
        publicador = Publicador()
        fila.run_due(publicador=publicador, agora=AGORA)
        self.assertEqual(publicador.chamadas, [])

    def test_publicar_direto_e_recusado_fora_do_direct(self):
        draft_id = self.rascunho()
        publicador = Publicador()
        with self.assertRaises(ValueError):
            fila.publicar_agora(draft_id, publicador=publicador)
        self.assertEqual(publicador.chamadas, [])

    def test_pedido_criado_e_legivel_pelo_confirm(self):
        draft_id = self.rascunho("Texto do pedido")
        pedido = fila.pedir_publicacao(draft_id)
        self.assertFalse(pedido["ja_existia"])
        self.assertEqual(confirm.carregar_pedido(pedido["pedido"])["text"], "Texto do pedido")
        self.assertTrue(fila.pedir_publicacao(draft_id)["ja_existia"])


class TestModoDraftNaoPublicaDireto(Base):
    modo = "draft"

    def test_publicar_agora_e_recusado_no_draft(self):
        draft_id = self.rascunho()
        publicador = Publicador()
        with self.assertRaises(ValueError):
            fila.publicar_agora(draft_id, publicador=publicador)
        self.assertEqual(publicador.chamadas, [])


class TestComando(Base):
    modo = "draft"

    def test_run_due_pelo_comando_devolve_json(self):
        self.agendado()
        with mock.patch("builtins.print") as imprimir:
            codigo = fila.main(["run-due"])
        self.assertEqual(codigo, 0)
        self.assertEqual(json.loads(imprimir.call_args[0][0])["modo"], "draft")


if __name__ == "__main__":
    unittest.main()
