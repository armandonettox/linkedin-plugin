import importlib.util
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "server"))

import fila  # noqa: E402
import seguranca  # noqa: E402

# Valores inventados com o formato de cada padrao, nunca credenciais de verdade
TOKEN = "AQ" + "x" * 70
BEARER = "Bearer " + "abc.def-ghi_" * 3
CLIENT_SECRET = "client_secret = inventado123"
AMOSTRAS = (TOKEN, BEARER, CLIENT_SECRET)


def carregar_hook():
    especificacao = importlib.util.spec_from_file_location("pre_publish_guard", RAIZ / "hooks" / "pre_publish_guard.py")
    modulo = importlib.util.module_from_spec(especificacao)
    especificacao.loader.exec_module(modulo)
    return modulo


class TestTextoComCredencial(unittest.TestCase):
    def test_o_servidor_recusa_texto_com_credencial(self):
        for segredo in AMOSTRAS:
            with self.subTest(segredo=segredo[:12]):
                with self.assertRaises(ValueError) as contexto:
                    seguranca.validar_texto(f"meu post com {segredo} no meio")
                self.assertIn("credencial", str(contexto.exception))

    def test_a_mensagem_nunca_repete_o_trecho_achado(self):
        for segredo in AMOSTRAS:
            with self.assertRaises(ValueError) as contexto:
                seguranca.validar_texto(f"texto {segredo}")
            self.assertNotIn(segredo[:15], str(contexto.exception))

    def test_texto_comum_passa(self):
        for texto in ("Post normal sobre Power BI e DAX.", "Usei o token de acesso do meu plano, sem mostrar", "bearer na frase curta"):
            self.assertEqual(seguranca.validar_texto(texto), texto)

    def test_criar_rascunho_recusa_credencial(self):
        with tempfile.TemporaryDirectory() as pasta, mock.patch.dict(os.environ, {"LINKEDIN_DATA_DIR": pasta}):
            with self.assertRaises(ValueError):
                fila.criar_rascunho("text", f"olha {TOKEN}")
            self.assertEqual(fila.listar_rascunhos(), [])

    def test_rascunho_adulterado_no_disco_nao_e_publicado(self):
        publicados = []
        with tempfile.TemporaryDirectory() as pasta, mock.patch.dict(os.environ, {"LINKEDIN_DATA_DIR": pasta, "LINKEDIN_MODE": "direct"}):
            rascunho = fila.criar_rascunho("text", "texto limpo")
            arquivo = fila._arquivo("drafts", rascunho["id"])
            dados = fila._ler(arquivo)
            dados["text"] = f"agora com {TOKEN}"
            fila._gravar(arquivo, dados)
            with self.assertRaises(ValueError):
                fila.publicar_agora(rascunho["id"], publicador=lambda r: publicados.append(r) or {"urn": "x", "url": ""})
        self.assertEqual(publicados, [])

    def test_texto_limpo_e_publicado_pelo_mesmo_caminho(self):
        # Irmao do teste acima: prova que o bloqueio vem da credencial e nao de um erro do ambiente
        publicados = []
        with tempfile.TemporaryDirectory() as pasta, mock.patch.dict(os.environ, {"LINKEDIN_DATA_DIR": pasta, "LINKEDIN_MODE": "direct"}):
            rascunho = fila.criar_rascunho("text", "texto limpo")
            fila.publicar_agora(rascunho["id"], publicador=lambda r: publicados.append(r) or {"urn": "x", "url": ""})
        self.assertEqual(len(publicados), 1)

    def test_o_hook_e_o_servidor_usam_exatamente_os_mesmos_padroes(self):
        hook = carregar_hook()
        self.assertEqual([p.pattern for p in hook.PADROES_SEGREDO], [p.pattern for p in seguranca.PADROES_SEGREDO])
        self.assertEqual([p.flags for p in hook.PADROES_SEGREDO], [p.flags for p in seguranca.PADROES_SEGREDO])
        self.assertEqual(hook.LIMITE_TEXTO, seguranca.LIMITE_TEXTO)

    def test_o_hook_e_o_servidor_concordam_nas_amostras(self):
        hook = carregar_hook()
        for texto in [f"x {s} y" for s in AMOSTRAS] + ["texto limpo", "", "a" * 3001]:
            with self.subTest(texto=texto[:20]):
                try:
                    seguranca.validar_texto(texto)
                    servidor_recusa = False
                except ValueError:
                    servidor_recusa = True
                self.assertEqual(servidor_recusa, bool(hook.motivo_do_bloqueio(texto)))


if __name__ == "__main__":
    unittest.main()
