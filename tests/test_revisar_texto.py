import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "skills" / "escrever-post-linkedin" / "scripts"))

import revisar_texto as rt  # noqa: E402

# Texto com voz de pessoa: fatos, frases de tamanhos variados, sem enchimento
TEXTO_HUMANO = (
    "Passei duas semanas tentando medir o tempo de resposta do meu painel. Nada.\n\n"
    "O erro estava numa medida que somava a tabela inteira a cada clique, e eu so percebi "
    "isso quando abri o analisador de desempenho e vi o tempo gasto em cada visual. Troquei por uma "
    "tabela agregada. O carregamento caiu de 14 segundos para 3.\n\n"
    "Ainda nao sei se isso aguenta o dobro de dados. Vou testar.\n\n"
    "Se voce usa Power BI no trabalho, como mede o tempo de abertura dos seus relatorios?"
)


def tipos(texto):
    return {a["tipo"] for a in rt.revisar(texto)["achados"]}


class TestTextoHumano(unittest.TestCase):
    def test_texto_com_voz_propria_nao_tem_achados(self):
        resultado = rt.revisar(TEXTO_HUMANO)
        self.assertEqual(resultado["total"], 0, resultado["achados"])


class TestVicios(unittest.TestCase):
    def test_expressoes_de_enchimento_com_ou_sem_acento_e_maiuscula(self):
        for frase in ("No mundo atual, dados importam.", "Vamos MERGULHAR nesse tema.", "Essa jornada foi longa.",
                      "E importante ressaltar o custo.", "É importante ressaltar o custo."):
            with self.subTest(frase=frase):
                self.assertIn("enchimento", tipos(frase))

    def test_nao_e_x_e_y(self):
        for frase in ("Isso não é apenas uma ferramenta, é uma mudança de cultura.",
                      "Nao e so codigo; e um jeito de trabalhar."):
            with self.subTest(frase=frase):
                self.assertIn("nao-e-x-e-y", tipos(frase))

    def test_negacao_normal_nao_e_marcada(self):
        self.assertNotIn("nao-e-x-e-y", tipos("Isso nao funciona no Mac. Testei duas vezes."))

    def test_travessao_so_a_partir_do_segundo(self):
        um = "Testei isso — e funcionou."
        dois = "Testei isso — e funcionou — de primeira."
        self.assertNotIn("travessao", tipos(um))
        self.assertEqual(sum(a["tipo"] == "travessao" for a in rt.revisar(dois)["achados"]), 1)

    def test_emoji(self):
        self.assertIn("emoji", tipos("Lancei o plugin " + chr(0x1F680)))
        self.assertIn("emoji", tipos("Funciona " + chr(0x2705)))

    def test_hashtags_acima_de_cinco(self):
        seis = " ".join(f"#tag{i}" for i in range(6))
        cinco = " ".join(f"#tag{i}" for i in range(5))
        self.assertIn("hashtags-demais", tipos("Texto simples.\n" + seis))
        self.assertNotIn("hashtags-demais", tipos("Texto simples.\n" + cinco))

    def test_exclamacao_demais(self):
        self.assertIn("exclamacao", tipos("Saiu! Testei! Funciona! Uau!"))
        self.assertNotIn("exclamacao", tipos("Saiu! Testei e funciona."))

    def test_markdown_que_o_linkedin_nao_mostra(self):
        self.assertIn("markdown", tipos("Isso e **muito importante** para mim."))
        self.assertIn("markdown", tipos("# Titulo\nTexto."))

    def test_hashtag_nao_e_confundida_com_titulo_markdown(self):
        self.assertNotIn("markdown", tipos("Texto.\n#PowerBI #DAX"))

    def test_abertura_com_pergunta_generica(self):
        self.assertIn("abertura-com-pergunta", tipos("Voce usa Power BI?\nEu uso todo dia."))
        self.assertNotIn("abertura-com-pergunta", tipos("Uso Power BI todo dia.\nE voce?"))

    def test_ritmo_uniforme(self):
        uniforme = " ".join("Esta frase tem exatamente sete palavras aqui." for _ in range(8))
        self.assertIn("ritmo-uniforme", tipos(uniforme))
        self.assertNotIn("ritmo-uniforme", tipos(TEXTO_HUMANO))


class TestRelatorio(unittest.TestCase):
    def test_informa_a_linha_e_o_trecho(self):
        achado = rt.revisar("Primeira linha normal.\nNo mundo atual tudo muda.")["achados"][0]
        self.assertEqual(achado["linha"], 2)
        self.assertIn("mundo atual", achado["trecho"].lower())
        self.assertTrue(achado["sugestao"])

    def test_marca_texto_acima_do_limite(self):
        self.assertTrue(rt.revisar("a" * 3001)["acima_do_limite"])
        self.assertFalse(rt.revisar("a" * 3000)["acima_do_limite"])

    def test_texto_vazio_nao_quebra(self):
        self.assertEqual(rt.revisar("")["total"], 0)


class TestLinhaDeComando(unittest.TestCase):
    def rodar(self, texto, *extra):
        with tempfile.TemporaryDirectory() as pasta:
            arquivo = os.path.join(pasta, "post.txt")
            Path(arquivo).write_text(texto, encoding="utf-8")
            saida = io.StringIO()
            with contextlib.redirect_stdout(saida):
                codigo = rt.main([arquivo, *extra])
        return codigo, json.loads(saida.getvalue())

    def test_devolve_json_e_codigo_zero(self):
        codigo, dados = self.rodar("No mundo atual tudo muda.")
        self.assertEqual(codigo, 0)
        self.assertGreater(dados["total"], 0)

    def test_falhar_sai_com_1_so_quando_acha_algo(self):
        self.assertEqual(self.rodar("No mundo atual tudo muda.", "--falhar")[0], 1)
        self.assertEqual(self.rodar(TEXTO_HUMANO, "--falhar")[0], 0)

    def test_arquivo_que_nao_existe(self):
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(rt.main(["nao-existe.txt"]), 2)


if __name__ == "__main__":
    unittest.main()
