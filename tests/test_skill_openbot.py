"""Testes da skill que instala o plugin dentro do OpenBot: scripts, regras de seguranca e prompt do README."""

import re
import shutil
import subprocess
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
SKILL = RAIZ / "skills" / "instalar-no-openbot"
SCRIPTS = (SKILL / "scripts" / "instalar.sh", SKILL / "scripts" / "iniciar-servidor.sh")


class SkillOpenBotTest(unittest.TestCase):
    def test_scripts_existem_e_tem_sintaxe_valida(self):
        sh = shutil.which("sh")
        for script in SCRIPTS:
            with self.subTest(script=script.name):
                self.assertTrue(script.is_file())
                if sh:
                    resultado = subprocess.run([sh, "-n", str(script)], capture_output=True, text=True)
                    self.assertEqual(resultado.returncode, 0, resultado.stderr)

    def test_scripts_nao_definem_o_modo_de_publicacao(self):
        for script in SCRIPTS:
            with self.subTest(script=script.name):
                codigo = [l for l in script.read_text(encoding="utf-8").splitlines() if not l.lstrip().startswith("#")]
                self.assertFalse(any(re.search(r"LINKEDIN_MODE\s*=", l) for l in codigo))

    def test_instalacao_nao_usa_root_nem_o_sistema(self):
        codigo = [l for l in SCRIPTS[0].read_text(encoding="utf-8").splitlines() if not l.lstrip().startswith("#")]
        for proibido in ("sudo", "apt-get", "apt install", "pip install"):
            with self.subTest(comando=proibido):
                self.assertFalse(any(proibido in l and not l.lstrip().startswith("echo") for l in codigo))

    def test_wrapper_nao_deixa_o_xvfb_run_misturar_stderr_no_stdout(self):
        texto = SCRIPTS[1].read_text(encoding="utf-8")
        self.assertIn("exec 3>&2", texto)
        self.assertIn("2>&3", texto)

    def test_skill_cadastra_o_servidor_com_sh_e_nao_depende_do_bit_de_execucao(self):
        texto = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("com o comando `sh` e um unico argumento", texto)

    def test_readme_tem_o_prompt_que_aponta_para_a_skill(self):
        for readme in ("README.md", "README.pt-BR.md"):
            with self.subTest(readme=readme):
                texto = (RAIZ / readme).read_text(encoding="utf-8")
                self.assertIn("skills/instalar-no-openbot/SKILL.md", texto)
                self.assertIn("git pull --ff-only", texto)


if __name__ == "__main__":
    unittest.main()
