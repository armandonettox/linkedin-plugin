"""Diagnostico da instalacao do linkedin-plugin. Nao altera nada, so mostra o que encontrou."""

import os
import shutil
import sys
from pathlib import Path

MODOS = ("draft", "two-step", "direct")


def pasta_de_dados() -> Path:
    return Path(os.environ.get("LINKEDIN_DATA_DIR", Path.home() / ".linkedin-plugin"))


def main() -> int:
    problemas = 0
    if shutil.which("uv"):
        print("uv: encontrado")
    else:
        print("uv: NAO encontrado (instale em https://docs.astral.sh/uv/)")
        problemas += 1

    dados = pasta_de_dados()
    print(f"pasta de dados: {dados} ({'existe' if dados.exists() else 'ainda nao existe'})")

    if (dados / "token.json").exists():
        print("login: token encontrado")
    else:
        print("login: sem token (rode 'python auth.py login' no terminal)")
        problemas += 1

    modo = os.environ.get("LINKEDIN_MODE", "draft").strip().lower()
    if modo in MODOS:
        print(f"modo: {modo}")
    else:
        print(f"modo: valor desconhecido '{modo}', o servidor vai usar draft")

    return 1 if problemas else 0


if __name__ == "__main__":
    sys.exit(main())
