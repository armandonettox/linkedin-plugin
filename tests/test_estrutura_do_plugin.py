import json
import re
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
VARIAVEIS = (
    "LINKEDIN_MODE",
    "LINKEDIN_BACKEND",
    "LINKEDIN_ALLOW_BROWSER",
    "LINKEDIN_BROWSER_CHANNEL",
    "LINKEDIN_WEB_BASE_URL",
    "LINKEDIN_API_BASE_URL",
    "LINKEDIN_DATA_DIR",
    "LINKEDIN_CLIENT_ID",
    "LINKEDIN_CLIENT_SECRET",
    "LINKEDIN_AUTH_BASE_URL",
    "LINKEDIN_REDIRECT_PORT",
    "LINKEDIN_MEDIA_DIR",
    "LINKEDIN_API_VERSION",
    "LINKEDIN_TRANSPORT",
    "LINKEDIN_HTTP_HOST",
    "LINKEDIN_HTTP_PORT",
    "LINKEDIN_HTTP_ALLOWED_HOSTS",
    "LINKEDIN_LOGIN_VNC",
    "LINKEDIN_LOGIN_VNC_PORT",
)


class TestEstrutura(unittest.TestCase):
    def test_json_do_plugin_e_valido(self):
        for caminho in (
            ".claude-plugin/plugin.json",
            ".claude-plugin/marketplace.json",
            ".mcp.json",
            "hooks/hooks.json",
        ):
            with self.subTest(caminho=caminho):
                json.loads((RAIZ / caminho).read_text(encoding="utf-8"))

    def test_nome_da_skill_igual_ao_da_pasta(self):
        pastas = [p for p in (RAIZ / "skills").iterdir() if p.is_dir()]
        self.assertGreaterEqual(len(pastas), 4)
        for pasta in pastas:
            with self.subTest(skill=pasta.name):
                texto = (pasta / "SKILL.md").read_text(encoding="utf-8")
                achado = re.search(r"^name:\s*(\S+)\s*$", texto, re.MULTILINE)
                self.assertIsNotNone(achado)
                self.assertEqual(achado.group(1), pasta.name)

    def test_toda_skill_tem_motivacao(self):
        for pasta in (RAIZ / "skills").iterdir():
            if pasta.is_dir():
                with self.subTest(skill=pasta.name):
                    texto = (pasta / "SKILL.md").read_text(encoding="utf-8")
                    self.assertIn("## Motivacao", texto)

    def test_arquivos_citados_pela_skill_existem_dentro_dela(self):
        citado = re.compile(r"(?:references|scripts)/[\w.-]+\.(?:md|py|sh)")
        for pasta in (RAIZ / "skills").iterdir():
            if pasta.is_dir():
                texto = (pasta / "SKILL.md").read_text(encoding="utf-8")
                for caminho in set(citado.findall(texto)):
                    with self.subTest(skill=pasta.name, arquivo=caminho):
                        self.assertTrue((pasta / caminho).is_file())

    def test_variaveis_estao_nos_dois_readmes(self):
        for readme in ("README.md", "README.pt-BR.md"):
            texto = (RAIZ / readme).read_text(encoding="utf-8")
            for variavel in VARIAVEIS:
                with self.subTest(readme=readme, variavel=variavel):
                    self.assertIn(variavel, texto)

    def test_todas_as_variaveis_do_codigo_estao_documentadas(self):
        usadas = set()
        for arquivo in (RAIZ / "server").glob("*.py"):
            usadas |= set(re.findall(r"LINKEDIN_[A-Z_]+", arquivo.read_text(encoding="utf-8")))
        self.assertTrue(usadas <= set(VARIAVEIS), usadas - set(VARIAVEIS))

    def test_claude_md_so_aponta_para_agents_md(self):
        self.assertEqual((RAIZ / "CLAUDE.md").read_text(encoding="utf-8").strip(), "@AGENTS.md")

    def test_sem_emoji_nos_textos(self):
        faixas = ((0x1F300, 0x1FAFF), (0x2600, 0x27BF))
        emoji = re.compile("[" + "".join(f"{chr(a)}-{chr(b)}" for a, b in faixas) + "]")
        ignoradas = {".git", ".venv", "__pycache__"}
        for arquivo in RAIZ.rglob("*"):
            if arquivo.suffix in (".md", ".py", ".json") and not ignoradas & set(arquivo.parts):
                with self.subTest(arquivo=str(arquivo.relative_to(RAIZ))):
                    self.assertIsNone(emoji.search(arquivo.read_text(encoding="utf-8")))


if __name__ == "__main__":
    unittest.main()
