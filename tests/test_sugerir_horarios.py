import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "server"))
sys.path.insert(0, str(RAIZ / "skills" / "planejar-conteudo-linkedin" / "scripts"))

import fila  # noqa: E402
import sugerir_horarios as sh  # noqa: E402

BRASILIA = sh.ler_fuso("-03:00")
# Segunda-feira, 10h em Brasilia
AGORA = datetime(2026, 12, 7, 13, 0, tzinfo=timezone.utc)


def gerar(**extra):
    opcoes = {
        "quantidade": 6,
        "dias": sh.ler_dias("ter,qui"),
        "janelas": sh.ler_janelas("08:30-09:30,17:30-18:30"),
        "fuso": BRASILIA,
        "agora": AGORA,
    }
    opcoes.update(extra)
    return sh.sugerir(**opcoes)


class TestSugestao(unittest.TestCase):
    def test_devolve_a_quantidade_pedida_em_dias_diferentes(self):
        resultado = gerar()
        self.assertEqual(len(resultado), 6)
        dias = [item["data"][:10] for item in resultado]
        self.assertEqual(len(set(dias)), 6)

    def test_so_usa_os_dias_escolhidos(self):
        for item in gerar():
            self.assertIn(item["dia"], ("terca", "quinta"))
            self.assertIn(datetime.fromisoformat(item["data"]).weekday(), (1, 3))

    def test_cada_horario_cai_dentro_de_uma_janela(self):
        for item in gerar(quantidade=20):
            quando = datetime.fromisoformat(item["data"])
            minuto = quando.hour * 60 + quando.minute
            dentro = (8 * 60 + 30 <= minuto <= 9 * 60 + 30) or (17 * 60 + 30 <= minuto <= 18 * 60 + 30)
            self.assertTrue(dentro, item["data"])

    def test_a_data_sai_com_o_fuso(self):
        for item in gerar():
            self.assertTrue(item["data"].endswith("-03:00"), item["data"])

    def test_alterna_as_janelas_e_varia_o_minuto(self):
        resultado = gerar(quantidade=8)
        horas = {datetime.fromisoformat(i["data"]).strftime("%H:%M") for i in resultado}
        self.assertGreater(len(horas), 3)
        manha = [datetime.fromisoformat(i["data"]).hour < 12 for i in resultado]
        self.assertEqual(manha[:4], [True, False, True, False])

    def test_e_repetivel(self):
        self.assertEqual(gerar(), gerar())

    def test_vem_em_ordem_crescente(self):
        datas = [datetime.fromisoformat(i["data"]) for i in gerar(quantidade=12)]
        self.assertEqual(datas, sorted(datas))


class TestFuturo(unittest.TestCase):
    def test_nunca_sugere_horario_que_ja_passou(self):
        # Terca 10h em Brasilia: a janela da manha de hoje ja passou
        terca = datetime(2026, 12, 8, 13, 0, tzinfo=timezone.utc)
        agora_local = terca.astimezone(BRASILIA)
        for item in gerar(agora=terca, quantidade=10):
            self.assertGreater(datetime.fromisoformat(item["data"]), agora_local)

    def test_exige_antecedencia_minima(self):
        # Terca 08:20 em Brasilia: a primeira janela comeca em 08:30, menos de 15 minutos adiante
        agora = datetime(2026, 12, 8, 11, 20, tzinfo=timezone.utc)
        primeiro = datetime.fromisoformat(gerar(agora=agora, janelas=sh.ler_janelas("08:30-08:35"))[0]["data"])
        self.assertGreater(primeiro, agora.astimezone(BRASILIA) + timedelta(minutes=sh.ANTECEDENCIA_MINUTOS))
        self.assertNotEqual(primeiro.date(), date(2026, 12, 8))

    def test_respeita_a_data_de_inicio(self):
        resultado = gerar(inicio=date(2027, 1, 4), quantidade=2)
        self.assertGreaterEqual(datetime.fromisoformat(resultado[0]["data"]).date(), date(2027, 1, 4))


class TestEntradaInvalida(unittest.TestCase):
    def test_recusa_valores_ruins(self):
        casos = (
            lambda: sh.ler_dias("segunda"),
            lambda: sh.ler_dias(""),
            lambda: sh.ler_janelas("9-10"),
            lambda: sh.ler_janelas("10:00-09:00"),
            lambda: sh.ler_janelas("25:00-26:00"),
            lambda: sh.ler_fuso("Marte/Base"),
            lambda: sh.ler_fuso("-30:00"),
            lambda: gerar(quantidade=0),
            lambda: gerar(quantidade=61),
        )
        for caso in casos:
            with self.assertRaises(ValueError):
                caso()

    def test_linha_de_comando_devolve_json_valido(self):
        saida = io.StringIO()
        with contextlib.redirect_stdout(saida):
            codigo = sh.main(["--quantidade", "3"])
        self.assertEqual(codigo, 0)
        self.assertEqual(len(json.loads(saida.getvalue())), 3)

    def test_linha_de_comando_com_erro_devolve_codigo_2(self):
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(sh.main(["--dias", "abc"]), 2)


class TestComAFila(unittest.TestCase):
    """Irmao dos testes acima: as datas sugeridas precisam ser aceitas de verdade pela fila."""

    def test_a_fila_aceita_as_datas_sugeridas(self):
        with tempfile.TemporaryDirectory() as pasta, mock.patch.dict(os.environ, {"LINKEDIN_DATA_DIR": pasta}):
            agora = datetime.now(timezone.utc)
            for item in sh.sugerir(3, sh.ler_dias("seg,ter,qua,qui,sex,sab,dom"), sh.ler_janelas("08:30-09:30"), BRASILIA, agora=agora):
                rascunho = fila.criar_rascunho("text", "texto de teste")
                agendado = fila.agendar(rascunho["id"], item["data"])
                self.assertEqual(agendado["draft_id"], rascunho["id"])

    def test_a_fila_recusa_data_no_passado(self):
        with tempfile.TemporaryDirectory() as pasta, mock.patch.dict(os.environ, {"LINKEDIN_DATA_DIR": pasta}):
            rascunho = fila.criar_rascunho("text", "texto de teste")
            with self.assertRaises(ValueError):
                fila.agendar(rascunho["id"], "2020-01-07T08:30:00-03:00")


if __name__ == "__main__":
    unittest.main()
