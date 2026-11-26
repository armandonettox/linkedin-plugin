import json
import subprocess
import sys
import unittest
from pathlib import Path

HOOK = Path(__file__).resolve().parent.parent / "hooks" / "pre_publish_guard.py"


def rodar_hook(evento: dict):
    return subprocess.run(
        [sys.executable, "-I", str(HOOK)],
        input=json.dumps(evento),
        capture_output=True,
        text=True,
        timeout=20,
    )


class TestHook(unittest.TestCase):
    def test_texto_normal_passa(self):
        resultado = rodar_hook({"tool_input": {"text": "Um post comum sobre dados."}})
        self.assertEqual(resultado.returncode, 0)

    def test_texto_vazio_bloqueia(self):
        resultado = rodar_hook({"tool_input": {"text": "   "}})
        self.assertEqual(resultado.returncode, 2)

    def test_texto_longo_demais_bloqueia(self):
        resultado = rodar_hook({"tool_input": {"text": "a" * 3001}})
        self.assertEqual(resultado.returncode, 2)

    def test_credencial_no_texto_bloqueia(self):
        resultado = rodar_hook({"tool_input": {"text": "meu token: Bearer abcdefghijklmnopqrstuvwxyz123456"}})
        self.assertEqual(resultado.returncode, 2)

    def test_ferramenta_sem_texto_passa(self):
        resultado = rodar_hook({"tool_input": {"draft_id": "abc"}})
        self.assertEqual(resultado.returncode, 0)

    def test_entrada_invalida_nao_quebra(self):
        resultado = subprocess.run(
            [sys.executable, "-I", str(HOOK)],
            input="isso nao e json",
            capture_output=True,
            text=True,
            timeout=20,
        )
        self.assertEqual(resultado.returncode, 0)


if __name__ == "__main__":
    unittest.main()
