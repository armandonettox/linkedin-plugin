"""Hook PreToolUse (Claude Code): confere o texto antes de criar, agendar ou publicar um post.

Le o JSON do evento na entrada padrao. Sai com codigo 2 (bloqueia) se o texto for vazio,
passar do limite ou parecer conter um segredo. Sem dependencias, so biblioteca padrao.
"""

import json
import re
import sys

LIMITE_TEXTO = 3000

# Padroes de credencial conhecidos
PADROES_SEGREDO = (
    re.compile(r"AQ[A-Za-z0-9_\-]{60,}"),
    re.compile(r"Bearer\s+[A-Za-z0-9._\-]{20,}"),
    re.compile(r"(?i)client_secret\s*[:=]\s*\S{8,}"),
)


def motivo_do_bloqueio(texto: str) -> str:
    """Devolve o motivo do bloqueio, ou texto vazio se o post pode seguir."""
    if not texto.strip():
        return "texto do post vazio"
    if len(texto) > LIMITE_TEXTO:
        return f"texto passa de {LIMITE_TEXTO} caracteres"
    for padrao in PADROES_SEGREDO:
        if padrao.search(texto):
            return "o texto parece conter uma credencial"
    return ""


def main() -> int:
    try:
        evento = json.load(sys.stdin)
    except json.JSONDecodeError:
        return 0
    entrada = evento.get("tool_input", {})
    # Ferramentas sem texto (agendar ou publicar um rascunho) nao tem o que conferir aqui
    if "text" not in entrada:
        return 0
    motivo = motivo_do_bloqueio(entrada["text"])
    if motivo:
        print(f"Bloqueado pelo hook do linkedin-plugin: {motivo}.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
