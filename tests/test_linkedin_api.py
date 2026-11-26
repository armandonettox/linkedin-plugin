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
sys.path.insert(0, str(Path(__file__).resolve().parent))

import confirm  # noqa: E402
import fila  # noqa: E402
import linkedin_api  # noqa: E402
import linkedin_falso  # noqa: E402
import main  # noqa: E402
from erros import ErroDeApi, PublicacaoIncerta, PublicadorIndisponivel, TipoNaoSuportado  # noqa: E402

AGORA = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
PASSADO = (AGORA - timedelta(hours=1)).isoformat()
RESERVADOS = ["|", "{", "}", "@", "[", "]", "(", ")", "<", ">", "*", "_", "~", chr(92)]


class TestFormatarComentario(unittest.TestCase):
    def test_texto_comum_nao_muda(self):
        self.assertEqual(linkedin_api.formatar_comentario("Ola, mundo. Tudo bem?"), "Ola, mundo. Tudo bem?")

    def test_caracteres_reservados_ganham_barra(self):
        for caractere in RESERVADOS:
            with self.subTest(caractere=caractere):
                self.assertEqual(linkedin_api.formatar_comentario(f"a{caractere}b"), f"a{chr(92)}{caractere}b")

    def test_hashtag_vira_hashtag_de_verdade(self):
        self.assertEqual(linkedin_api.formatar_comentario("#Dados"), r"{hashtag|\#|Dados}")
        self.assertEqual(
            linkedin_api.formatar_comentario("oi #ciência e #dados"), r"oi {hashtag|\#|ciência} e {hashtag|\#|dados}"
        )

    def test_underscore_dentro_da_hashtag_e_escapado(self):
        self.assertEqual(linkedin_api.formatar_comentario("#a_b"), r"{hashtag|\#|a\_b}")

    def test_cerquilha_solta_e_escapada(self):
        self.assertEqual(linkedin_api.formatar_comentario("# solto"), r"\# solto")

    def test_quebras_de_linha_ficam(self):
        self.assertEqual(linkedin_api.formatar_comentario("linha 1\n\nlinha 2"), "linha 1\n\nlinha 2")


class TestVersao(unittest.TestCase):
    def test_padrao_e_valor_invalido_usam_a_versao_padrao(self):
        for valor in ("", "abc", "2026-06", "20260\n", "2026061"):
            with self.subTest(valor=valor):
                with mock.patch.dict(os.environ, {"LINKEDIN_API_VERSION": valor}):
                    self.assertEqual(linkedin_api.versao_da_api(), linkedin_api.VERSAO_PADRAO)

    def test_valor_valido_e_usado(self):
        with mock.patch.dict(os.environ, {"LINKEDIN_API_VERSION": "202701"}):
            self.assertEqual(linkedin_api.versao_da_api(), "202701")


class BaseApi(unittest.TestCase):
    modo = "direct"

    def setUp(self):
        self.falso = linkedin_falso.LinkedInFalso().iniciar()
        self.addCleanup(self.falso.parar)
        self.pasta = tempfile.TemporaryDirectory()
        self.addCleanup(self.pasta.cleanup)
        self.dados = Path(self.pasta.name)
        ambiente = {
            "LINKEDIN_DATA_DIR": str(self.dados),
            "LINKEDIN_API_BASE_URL": self.falso.url,
            "LINKEDIN_MODE": self.modo,
        }
        patcher = mock.patch.dict(os.environ, ambiente)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.gravar_token()

    def gravar_token(self, expira_em=None, token=linkedin_falso.TOKEN_FALSO, autor="urn:li:person:pessoa123"):
        (self.dados / "token.json").write_text(
            json.dumps(
                {
                    "access_token": token,
                    "expires_at": expira_em if expira_em is not None else int(time.time()) + 3600,
                    "person_urn": autor,
                    "name": "Pessoa de Teste",
                }
            ),
            encoding="utf-8",
        )

    def posts_enviados(self):
        return self.falso.chamadas("/rest/posts")


class TestPublicarTexto(BaseApi):
    def test_publica_texto_com_o_corpo_e_os_cabecalhos_certos(self):
        resultado = linkedin_api.publicar({"id": "x", "kind": "text", "text": "Meu post"})
        self.assertEqual(resultado["urn"], linkedin_falso.URN_DO_POST)
        self.assertEqual(resultado["url"], f"https://www.linkedin.com/feed/update/{linkedin_falso.URN_DO_POST}/")
        envio = self.posts_enviados()
        self.assertEqual(len(envio), 1)
        corpo = envio[0]["corpo"]
        self.assertEqual(corpo["author"], "urn:li:person:pessoa123")
        self.assertEqual(corpo["commentary"], "Meu post")
        self.assertEqual(corpo["visibility"], "PUBLIC")
        self.assertEqual(corpo["lifecycleState"], "PUBLISHED")
        self.assertEqual(corpo["distribution"]["feedDistribution"], "MAIN_FEED")
        self.assertNotIn("content", corpo)
        cabecalhos = {k.lower(): v for k, v in envio[0]["cabecalhos"].items()}
        self.assertEqual(cabecalhos["linkedin-version"], linkedin_api.VERSAO_PADRAO)
        self.assertEqual(cabecalhos["x-restli-protocol-version"], "2.0.0")
        self.assertEqual(cabecalhos["authorization"], f"Bearer {linkedin_falso.TOKEN_FALSO}")

    def test_o_texto_chega_formatado(self):
        linkedin_api.publicar({"id": "x", "kind": "text", "text": "Veja (isso) #Dados"})
        self.assertEqual(self.posts_enviados()[0]["corpo"]["commentary"], r"Veja \(isso\) {hashtag|\#|Dados}")

    def test_versao_configurada_vai_no_cabecalho(self):
        with mock.patch.dict(os.environ, {"LINKEDIN_API_VERSION": "202701"}):
            linkedin_api.publicar({"id": "x", "kind": "text", "text": "oi"})
        cabecalhos = {k.lower(): v for k, v in self.posts_enviados()[0]["cabecalhos"].items()}
        self.assertEqual(cabecalhos["linkedin-version"], "202701")


class TestPublicarLink(BaseApi):
    def test_link_vai_como_artigo_com_o_dominio_de_titulo(self):
        linkedin_api.publicar({"id": "x", "kind": "link", "text": "Leia", "link": "https://example.com/artigo?a=1"})
        artigo = self.posts_enviados()[0]["corpo"]["content"]["article"]
        self.assertEqual(artigo, {"source": "https://example.com/artigo?a=1", "title": "example.com"})

    def test_titulo_do_link_pode_ser_informado(self):
        linkedin_api.publicar(
            {"id": "x", "kind": "link", "text": "Leia", "link": "https://example.com", "link_title": "Meu artigo"}
        )
        self.assertEqual(self.posts_enviados()[0]["corpo"]["content"]["article"]["title"], "Meu artigo")


class TestRecusasDaApi(BaseApi):
    RASCUNHO = {"id": "x", "kind": "text", "text": "oi"}

    def test_tipos_ainda_nao_suportados_nao_chamam_a_api(self):
        for tipo in ("image", "document", "video", "poll"):
            with self.subTest(tipo=tipo):
                with self.assertRaises(TipoNaoSuportado):
                    linkedin_api.publicar({"id": "x", "kind": tipo, "text": "oi"})
        self.assertEqual(self.posts_enviados(), [])

    def test_sem_login_nao_chama_a_api(self):
        (self.dados / "token.json").unlink()
        with self.assertRaises(PublicadorIndisponivel):
            linkedin_api.publicar(self.RASCUNHO)
        self.assertEqual(self.posts_enviados(), [])

    def test_login_vencido_nao_chama_a_api(self):
        self.gravar_token(expira_em=int(time.time()) - 10)
        with self.assertRaises(PublicadorIndisponivel):
            linkedin_api.publicar(self.RASCUNHO)
        self.assertEqual(self.posts_enviados(), [])

    def test_login_sem_identificador_valido_nao_chama_a_api(self):
        for autor in ("", "pessoa123", "urn:li:person:abc\n", "urn:li:organization:1"):
            with self.subTest(autor=autor):
                self.gravar_token(autor=autor)
                with self.assertRaises(PublicadorIndisponivel):
                    linkedin_api.publicar(self.RASCUNHO)
        self.assertEqual(self.posts_enviados(), [])

    def test_status_de_erro_viram_mensagens_claras_sem_vazar_o_token(self):
        casos = {401: "start_login", 403: "w_member_social", 429: "limite", 500: "temporario", 502: "temporario"}
        for status, trecho in casos.items():
            with self.subTest(status=status):
                self.falso.resposta_posts = status
                with self.assertRaises(ErroDeApi) as contexto:
                    linkedin_api.publicar(self.RASCUNHO)
                self.assertIn(trecho, str(contexto.exception))
                self.assertNotIn(linkedin_falso.TOKEN_FALSO, str(contexto.exception))

    def test_recusa_do_post_mostra_a_mensagem_do_linkedin_sem_o_token(self):
        self.falso.resposta_posts = 422
        self.falso.mensagem_posts = f"texto invalido {linkedin_falso.TOKEN_FALSO}"
        with self.assertRaises(ErroDeApi) as contexto:
            linkedin_api.publicar(self.RASCUNHO)
        mensagem = str(contexto.exception)
        self.assertIn("422", mensagem)
        self.assertIn("texto invalido", mensagem)
        self.assertNotIn(linkedin_falso.TOKEN_FALSO, mensagem)

    def test_token_errado_no_servidor_vira_erro_de_login(self):
        self.gravar_token(token="outro-token")
        with self.assertRaises(ErroDeApi):
            linkedin_api.publicar(self.RASCUNHO)

    def test_resposta_que_demora_e_publicacao_incerta(self):
        self.falso.atraso_posts = 2
        with mock.patch.object(linkedin_api, "TEMPO_LIMITE", 0.4):
            with self.assertRaises(PublicacaoIncerta):
                linkedin_api.publicar(self.RASCUNHO)
        self.assertEqual(len(self.posts_enviados()), 1)

    def test_servidor_fora_do_ar_e_erro_comum_e_nao_incerto(self):
        self.falso.parar()
        with self.assertRaises(ErroDeApi) as contexto:
            linkedin_api.publicar(self.RASCUNHO)
        self.assertNotIsInstance(contexto.exception, PublicacaoIncerta)


class TestComAFila(BaseApi):
    def rascunho_agendado(self, tipo="text", texto="Post de teste", quando=PASSADO, **campos):
        draft_id = fila.criar_rascunho(tipo, texto, **campos)["id"]
        fila._gravar(fila._arquivo("queue", draft_id), {"draft_id": draft_id, "publish_at": quando, "attempts": 0})
        return draft_id

    def test_run_due_direct_publica_pela_api_e_guarda_o_urn(self):
        draft_id = self.rascunho_agendado()
        rel = fila.run_due(agora=AGORA)
        self.assertEqual(rel["publicados"], [draft_id])
        publicado = json.loads(fila._arquivo("published", draft_id).read_text(encoding="utf-8"))
        self.assertEqual(publicado["result"]["urn"], linkedin_falso.URN_DO_POST)
        self.assertEqual(len(self.posts_enviados()), 1)

    def test_run_due_nao_publica_o_mesmo_post_duas_vezes(self):
        self.rascunho_agendado()
        fila.run_due(agora=AGORA)
        fila.run_due(agora=AGORA)
        self.assertEqual(len(self.posts_enviados()), 1)

    def test_sem_login_o_run_due_para_sem_gastar_tentativas(self):
        (self.dados / "token.json").unlink()
        self.rascunho_agendado()
        rel = fila.run_due(agora=AGORA)
        self.assertTrue(rel["indisponivel"])
        self.assertIn("start_login", rel["motivo"])
        self.assertEqual(fila.listar_fila()[0]["tentativas"], 0)
        self.assertEqual(self.posts_enviados(), [])

    def test_erro_da_api_gasta_tentativa_e_depois_vai_para_failed(self):
        self.falso.resposta_posts = 500
        draft_id = self.rascunho_agendado()
        for esperado in (1, 2):
            fila.run_due(agora=AGORA)
            self.assertEqual(fila.listar_fila()[0]["tentativas"], esperado)
        fila.run_due(agora=AGORA)
        self.assertEqual(fila.listar_fila(), [])
        self.assertTrue(fila._arquivo("failed", draft_id).exists())
        self.assertEqual(len(self.posts_enviados()), 3)

    def test_publicacao_incerta_vai_direto_para_failed_sem_repetir(self):
        self.falso.atraso_posts = 2
        draft_id = self.rascunho_agendado()
        with mock.patch.object(linkedin_api, "TEMPO_LIMITE", 0.4):
            rel = fila.run_due(agora=AGORA)
        self.assertTrue(rel["erros"][0]["incerto"])
        self.assertEqual(fila.listar_fila(), [])
        self.assertTrue(fila._arquivo("failed", draft_id).exists())
        self.falso.atraso_posts = 0
        fila.run_due(agora=AGORA)
        self.assertEqual(len(self.posts_enviados()), 1)

    def test_tipo_nao_suportado_fica_na_fila_e_nao_barra_os_outros(self):
        midia = Path(self.pasta.name) / "midia"
        midia.mkdir()
        (midia / "foto.png").write_bytes(b"x")
        with mock.patch.dict(os.environ, {"LINKEDIN_MEDIA_DIR": str(midia)}):
            # A imagem vence antes do texto, para provar que ela nao trava o que vem depois
            imagem = self.rascunho_agendado(
                "image", "com foto", quando=(AGORA - timedelta(hours=3)).isoformat(), media_path="foto.png"
            )
            texto = self.rascunho_agendado("text", "so texto", quando=(AGORA - timedelta(hours=2)).isoformat())
            rel = fila.run_due(agora=AGORA)
        self.assertEqual(rel["publicados"], [texto])
        self.assertEqual([e["draft_id"] for e in rel["erros"]], [imagem])
        self.assertEqual([i["draft_id"] for i in fila.listar_fila()], [imagem])
        self.assertEqual(fila.listar_fila()[0]["tentativas"], 0)

    def test_publicar_agora_pela_api(self):
        draft_id = fila.criar_rascunho("link", "veja", link="https://example.com", link_title="Titulo")["id"]
        resultado = fila.publicar_agora(draft_id)
        self.assertEqual(resultado["urn"], linkedin_falso.URN_DO_POST)
        self.assertEqual(self.posts_enviados()[0]["corpo"]["content"]["article"]["title"], "Titulo")

    def test_ferramenta_publish_post_devolve_erro_em_vez_de_quebrar(self):
        (self.dados / "token.json").unlink()
        draft_id = fila.criar_rascunho("text", "oi")["id"]
        resposta = main.publish_post(draft_id)
        self.assertIn("erro", resposta)
        self.assertEqual(self.posts_enviados(), [])

    def test_ferramenta_publish_post_publica_quando_tudo_esta_certo(self):
        draft_id = fila.criar_rascunho("text", "oi")["id"]
        self.assertEqual(main.publish_post(draft_id)["urn"], linkedin_falso.URN_DO_POST)

    def test_ferramenta_create_draft_aceita_titulo_do_link(self):
        resposta = main.create_draft("link", "veja", link="https://example.com", link_title="Titulo")
        self.assertEqual(fila.carregar_rascunho(resposta["id"])["link_title"], "Titulo")

    def test_titulo_do_link_so_vale_para_o_tipo_link(self):
        self.assertIn("erro", main.create_draft("text", "oi", link_title="Titulo"))
        self.assertIn("erro", main.create_draft("link", "oi", link="https://example.com", link_title="a\nb"))


class TestTwoStepComAApi(BaseApi):
    modo = "two-step"

    def test_pedido_aprovado_e_publicado_pela_api_so_depois_da_aprovacao(self):
        draft_id = fila.criar_rascunho("text", "Post do two-step")["id"]
        fila._gravar(fila._arquivo("queue", draft_id), {"draft_id": draft_id, "publish_at": PASSADO, "attempts": 0})
        fila.run_due(agora=AGORA)
        self.assertEqual(self.posts_enviados(), [])
        confirm.aprovar(fila.listar_pedidos_pendentes()[0]["pedido"])
        fila.run_due(agora=AGORA)
        self.assertEqual(len(self.posts_enviados()), 1)


if __name__ == "__main__":
    unittest.main()
